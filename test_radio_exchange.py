import base64
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pilot import VOICES, clear_delivery, recording_scenes, recover_exchange, solo_direction
from pilot_gemini import DEFAULT_TTS_MODEL, speak_dialogue
from pilot_mix import _dialogue_bounds
from pilot_qa import QualityMismatch, _compare_transcript


class ExchangeTest(unittest.TestCase):
    def setUp(self):
        self.first = dict(speaker="B", text="Gidelim mi?", direction="Sessizce sor.", before="bell", pause_ms=120)
        self.second = dict(speaker="A", text="Bir dakika.", direction="Onu durdur.", before="none", pause_ms=450)
        self.script = {"recording_format": "dialogue-v1", "scenes": [{"lines": [self.first, self.second]}]}

    def takes(self):
        return recording_scenes(self.script, DEFAULT_TTS_MODEL)[0]["lines"]

    def test_pair_shares_context_and_keeps_cue_and_exit_pause(self):
        take, = self.takes()
        self.assertEqual((take["before"], take["pause_ms"], take["text"]), ("bell", 450, "Gidelim mi? Bir dakika."))
        data = {"inlineData": {"mimeType": "audio/l16;rate=24000", "data": base64.b64encode(bytes(8)).decode()}}
        with patch("pilot_gemini.generate_content", return_value={"candidates":[{"content":{"parts":[data]}}]}) as call:
            self.assertEqual(speak_dialogue(take["turns"], VOICES), bytes(8))
        payload = call.call_args.args[1]
        message, = payload["contents"]
        self.assertEqual([p["text"] for p in message["parts"]], ["Gidelim mi?", "Bir dakika."])
        speakers = payload["generationConfig"]["speechConfig"]["multiSpeakerVoiceConfig"]["speakerVoiceConfigs"]
        self.assertEqual([(s["speaker"], s["voiceConfig"]["voice"]) for s in speakers],
                         [("A","Kore"), ("B","Charon")])

    def test_returning_speaker_shares_take_until_a_dramatic_boundary(self):
        self.second["pause_ms"] = 220
        third = {**self.first, "before": "none", "text": "Peki."}
        self.script["scenes"][0]["lines"].append(third)
        self.assertEqual(len(self.takes()), 2)  # Older resumed productions retain their layout.
        self.script["recording_format"] = "dialogue-v2"
        take, = self.takes()
        with patch("pilot_gemini.generate_content") as call, patch("pilot_gemini._pcm"):
            speak_dialogue(take["turns"], VOICES)
        parts = call.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["speechMetadata"]["speaker"] for p in parts], ["B", "A", "B"])
        for changed, field, value in ((third, "before", "paper"), (self.second, "pause_ms", 300),
                                      (third, "speaker", "N"), (third, "text", "a" * 450)):
            with patch.dict(changed, {field: value}):
                self.assertEqual(len(self.takes()[0]["turns"]), 2)
                self.assertEqual(self.takes()[1], third)

    def test_keep_original_perf_for_existing_or_separated_turns(self):
        for line, field, value in [(self.first,"pause_ms",650), (self.second,"before","paper"),
                                   (self.first,"speaker","N"), (self.second,"speaker","B")]:
            with patch.dict(line, {field:value}):
                self.assertEqual(self.takes(), [self.first,self.second])
        del self.script["recording_format"]
        self.assertEqual(self.takes(), [self.first,self.second])

    def test_only_edge_padding_trimmed(self):
        silence = bytes(480 * 50)
        breath = (25).to_bytes(2, "little") * 2400
        middle = breath + silence + breath
        pcm = silence + middle + silence
        start, end = _dialogue_bounds(io.BytesIO(pcm), len(pcm))
        self.assertEqual(pcm[start:end], bytes(480 * 8) + middle + bytes(480 * 12))

    def test_separate_recovery_reuses_approved_actor(self):
        pcm = bytes([150, 0]) * 2400
        third = {**self.first, "text": "Peki."}
        with TemporaryDirectory() as tmp, patch("pilot.speak", side_effect=[pcm, RuntimeError("kota"), pcm, pcm]) as speak, patch("pilot.verify") as verify:
            args = ([self.first, self.second, third], "01-01", "signature", Path(tmp), DEFAULT_TTS_MODEL, "test", True, VOICES)
            with self.assertRaisesRegex(RuntimeError, "kota"):
                recover_exchange(*args)
            self.assertEqual(recover_exchange(*args), pcm + bytes(48*120) + pcm + bytes(48*450) + pcm)
            self.assertEqual([c.args[0] for c in speak.call_args_list], ["Gidelim mi?", "Bir dakika.", "Bir dakika.", "Peki."])
            self.assertEqual(verify.call_count, 3)

    def test_split_retakes_only_rejected_line_and_stops_after_two_attempts(self):
        pcm = bytes([150, 0]) * 2400
        with TemporaryDirectory() as tmp, patch("pilot.speak", return_value=pcm) as speak, patch("pilot.verify") as check:
            args = ([self.first, self.second], "03-03", "sig", Path(tmp), DEFAULT_TTS_MODEL, "test", True, VOICES)
            check.side_effect = [None, QualityMismatch("a"), QualityMismatch("b")]
            with self.assertRaisesRegex(QualityMismatch, "b"):
                recover_exchange(*args)
            self.assertEqual(len(list(Path(tmp).glob("*.ok"))), 1)
            check.side_effect = [QualityMismatch("c"), None]
            recover_exchange(*args)
            self.assertEqual([call.args[0] for call in speak.call_args_list], ["Gidelim mi?"] + ["Bir dakika."] * 4)
            self.assertNotEqual(speak.call_args_list[1].args[1], speak.call_args_list[2].args[1])
            self.assertEqual(speak.call_args_list[1].args[2:], speak.call_args_list[2].args[2:])
            self.assertTrue(all(call.kwargs["second_opinion"] for call in check.call_args_list))
            self.assertEqual(len(list(Path(tmp).glob("*.ok"))), 2)

    def test_short_reply_keeps_the_previous_reference_without_weakening_qa(self):
        turns = [{**self.first, "text": "Bir köpeği ne kadar iyi tanırsın?"},
                 {**self.second, "text": "Hangi köpeği?", "direction": "Şaşır. " * 35}]
        note = solo_direction(turns, 1, retry=False)
        clearer = solo_direction(turns, 1, retry=True)
        self.assertIn("«köpeği»", note)
        self.assertIn("«ö»", clearer)
        self.assertLessEqual(max(len(note), len(clearer)), 250)
        self.assertEqual(turns[1]["text"], "Hangi köpeği?")
        with self.assertRaises(QualityMismatch):
            _compare_transcript(turns[1]["text"], "Hangi küpeyi?")
        self.assertEqual(solo_direction(turns, 0, retry=False), turns[0]["direction"])

    def test_retake_keeps_baseline_and_fits_voice_request(self):
        for direction in ("Sakin konuş. " + "Heyecanlan. " * 19, "A" * 250):
            note = clear_delivery(direction)
            self.assertLessEqual(len(note), 250)
            self.assertTrue(note.startswith(direction[:12]))
            self.assertIn("net söyle", note)

    def test_stt_outage_retains_unapproved_audio_for_recheck(self):
        pcm = bytes([150, 0]) * 2400
        with TemporaryDirectory() as tmp, patch("pilot.speak", return_value=pcm) as speak, patch("pilot.verify") as check:
            args = ([self.first, self.second], "04-02", "signature", Path(tmp), DEFAULT_TTS_MODEL, "test", True, VOICES)
            check.side_effect = [RuntimeError("STT 503"), None, None]
            with self.assertRaisesRegex(RuntimeError, "503"):
                recover_exchange(*args)
            self.assertFalse(list(Path(tmp).glob("*.ok")))
            self.assertEqual(len(list(Path(tmp).glob("*.pending"))), 1)
            recover_exchange(*args)
            self.assertEqual(check.call_count, 3)
            self.assertEqual(speak.call_count, 2)
            self.assertFalse(list(Path(tmp).glob("*.pending")))
