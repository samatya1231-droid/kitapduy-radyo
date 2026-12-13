import base64
import hashlib
import io
import json
import math
import sys
import unittest
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pilot
from pilot import (VOICES, _performance_note, clear_delivery, narration_direction, recording_scenes,
                   recover_exchange, solo_direction, tighten_dialogue_pauses, valid_script)
from pilot_gemini import DEFAULT_TTS_MODEL, speak_dialogue
from pilot_mix import SAMPLE_RATE, _dialogue_bounds
from pilot_qa import QualityMismatch, _compare_transcript
from radio_cast import CastStore, persist_cast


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

    def test_valid_script_negative_pause_and_recording_scenes_splits_overlap(self):
        def make_script(pause_ms):
            return {
                "title": "Karşılık",
                "recording_format": "dialogue-v2",
                "take_policy": pilot.TAKE_POLICY,
                "scenes": [{
                    "id": "scene-01",
                    "ambience": "room",
                    "lines": [
                        {"speaker": "A", "perspective": "scene", "text": "Valla görmedik.",
                         "direction": "Telaşla savun.", "before": "none", "pause_ms": pause_ms},
                        {"speaker": "B", "perspective": "scene", "text": "Görmedik!",
                         "direction": "Sözünü kes.", "before": "none", "pause_ms": 200},
                    ],
                }],
            }

        for ok_pause in (-250, -120, 0, 1500):
            valid_script(make_script(ok_pause))
        for bad_pause in (-251, 1501, 2500, True):
            with self.assertRaises(ValueError):
                valid_script(make_script(bad_pause))

        # Negative pause_ms must keep consecutive lines in separate takes so pilot_mix can overlap them.
        takes = recording_scenes(make_script(-180), DEFAULT_TTS_MODEL)[0]["lines"]
        self.assertEqual(len(takes), 2)
        self.assertEqual(takes[0]["pause_ms"], -180)
        self.assertNotIn("turns", takes[0])

    def test_tighten_dialogue_pauses_trims_long_dead_valleys_and_preserves_breaths(self):
        def sine_pcm(amp, ms, freq=260):
            frames = round(SAMPLE_RATE * ms / 1000)
            vals = array("h", (round(amp * math.sin(2 * math.pi * freq * i / SAMPLE_RATE)) for i in range(frames)))
            if sys.byteorder != "little":
                vals.byteswap()
            return vals.tobytes()

        speech_a = sine_pcm(9000, 400, freq=220)
        speech_b = sine_pcm(8500, 400, freq=340)
        dead_680 = bytes(round(SAMPLE_RATE * 0.680) * 2)
        turns_fast = [
            {"speaker": "A", "pause_ms": 120, "text": "Valla görmedik."},
            {"speaker": "B", "pause_ms": 650, "text": "Görmedik!"},
        ]

        # 1) Long internal silence valley (>=420 ms, < -44 dBFS) is trimmed cleanly to 200 ms.
        raw = speech_a + dead_680 + speech_b
        tightened = tighten_dialogue_pauses(raw, turns_fast)
        self.assertEqual(len(tightened) // 2, round(SAMPLE_RATE * (0.400 + 0.200 + 0.400)))
        self.assertEqual(tightened[:len(speech_a)], speech_a)
        self.assertEqual(tightened[-len(speech_b):], speech_b)

        # 2) Low room-floor valley crossfades smoothly with zero clipping or jump.
        floor_680 = sine_pcm(30, 680, freq=90)  # well below -44 dBFS (RMS ~21 < 206.75)
        tightened_floor = tighten_dialogue_pauses(speech_a + floor_680 + speech_b, turns_fast)
        self.assertEqual(len(tightened_floor) // 2, round(SAMPLE_RATE * 1.000))
        out_samples = array("h", tightened_floor)
        if sys.byteorder != "little":
            out_samples.byteswap()
        self.assertLessEqual(max(abs(x) for x in out_samples), 32767)

        # 3) An audible breath inside a 500 ms gap breaks the quiet run (<420 ms) and is preserved untouched.
        breath = sine_pcm(450, 120, freq=180)  # ~-37 dBFS RMS (~318 > 206.75)
        gap_with_breath = bytes(round(SAMPLE_RATE * 0.190) * 2) + breath + bytes(round(SAMPLE_RATE * 0.190) * 2)
        raw_breath = speech_a + gap_with_breath + speech_b
        self.assertEqual(tighten_dialogue_pauses(raw_breath, turns_fast), raw_breath)

        # 4) If any internal turn asks for pause_ms > 250, do not touch the dramatic pause.
        turns_dramatic = [
            {"speaker": "A", "pause_ms": 300, "text": "Bekle."},
            {"speaker": "B", "pause_ms": 100, "text": "Neden?"},
        ]
        self.assertEqual(tighten_dialogue_pauses(raw, turns_dramatic), raw)

        # 5) Leading and trailing dead silence are never trimmed by internal valley tightening.
        edges = dead_680 + speech_a + dead_680
        self.assertEqual(tighten_dialogue_pauses(edges, turns_fast), edges)

        # 6) Integrated check: pilot.run() applies tighten_dialogue_pauses after verified speak_dialogue.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories" / "banter.txt").write_text("Kısa diyalog.", encoding="utf-8")
            state, out = root / "state", root / "out"
            script = {
                "title": "Atışma",
                "recording_format": "dialogue-v2",
                "cast": {
                    "A": {"name": "Ali", "delivery": "Hızlı konuş.", "voice_type": "male"},
                    "B": {"name": "Ece", "delivery": "Keskin konuş.", "voice_type": "female"},
                },
                "scenes": [{
                    "id": "scene-01",
                    "ambience": "room",
                    "lines": [
                        {"speaker": "A", "character": "Ali", "perspective": "scene",
                         "text": "Valla görmedik.", "direction": "Hızlı konuş. Savun.",
                         "before": "none", "pause_ms": 120},
                        {"speaker": "B", "character": "Ece", "perspective": "scene",
                         "text": "Görmedik!", "direction": "Keskin konuş. İtiraz et.",
                         "before": "none", "pause_ms": 400},
                    ],
                }],
            }
            with patch.object(pilot, "ROOT", root), \
                    patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": DEFAULT_TTS_MODEL}), \
                    patch.object(pilot, "adapt", return_value=script), \
                    patch.object(pilot, "speak_dialogue", return_value=raw), \
                    patch.object(pilot, "verify"), \
                    patch.object(pilot, "render", return_value=out / "pilot.mp3"):
                pilot.run("banter.txt", 2, False, state, out, isolated=True)
            saved_pcm = (state / "01-01.pcm").read_bytes()
            self.assertEqual(saved_pcm, tightened)
            receipt = (state / "01-01.ok").read_text(encoding="ascii")
            self.assertTrue(receipt.endswith(hashlib.sha256(saved_pcm).hexdigest()))

    def test_warm_noir_narration_direction_and_projected_note(self):
        short_line = {
            "speaker": "B", "perspective": "narration", "text": "O gece yağmur dinmedi.",
            "direction": "Alçak sesle fısılda. Kendi kendine hatırla.",
        }
        note = narration_direction(short_line)
        self.assertLessEqual(len(note), 250)
        self.assertNotIn("fısılda", note)
        self.assertNotIn("Cümle sonlarını net bitir", note)
        self.assertIn("Mikrofona yakın", note)
        self.assertIn("dinleyiciye", note)
        self.assertIn("sıcak", note)
        self.assertIn("dolgun", note)
        self.assertIn("doğal nefes", note)
        self.assertIn("duygu kırılımı", note)
        self.assertIn("normal konuşma gücünde", note)
        self.assertIn("Kendi kendine hatırla.", note)

        long_line = {
            "speaker": "B", "perspective": "narration", "text": "Uzun bir hatıra.",
            "direction": "Olgun, tok, rahat ve anlaşılır konuş. Doğal hızını koru. "
                         "Londra'daki dedikoduya duyduğun kızgınlığı belli et. "
                         "İzni anarken rahatla. Son cümleyi açık, kararlı bir tonda bitir.",
        }
        long_note = narration_direction(long_line)
        self.assertLessEqual(len(long_note), 250)
        self.assertIn("Mikrofona yakın", long_note)
        self.assertIn("Olgun, tok", long_note)
        self.assertIn("Son cümleyi açık, kararlı", long_note)

        projected_note = _performance_note(short_line, None, projected=True)
        self.assertLessEqual(len(projected_note), 250)
        self.assertNotIn("fısılda", projected_note)
        self.assertNotIn("Cümle sonlarını net bitir", projected_note)
        self.assertIn("Mikrofona yakın", projected_note)
        self.assertIn("doğal nefes", projected_note)

    def test_isolated_run_preserves_shared_series_cast_and_continuity(self):
        pcm = array("h", (round(5000 * math.sin(2 * math.pi * 220 * i / SAMPLE_RATE))
                          for i in range(SAMPLE_RATE // 2)))
        if sys.byteorder != "little":
            pcm.byteswap()
        pcm_bytes = pcm.tobytes()

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories" / "dizi.txt").write_text("Gece yarısı.", encoding="utf-8")
            script = {
                "title": "Gece",
                "recording_format": "dialogue-v2",
                "continuity": "Anahtar masada kaldı.",
                "cast": {
                    "A": {"name": "Kemal", "delivery": "Sakin konuş.", "voice_type": "male"},
                },
                "scenes": [{
                    "id": "scene-01",
                    "ambience": "room",
                    "lines": [
                        {"speaker": "A", "character": "Kemal", "perspective": "scene",
                         "text": "Kim var orada?", "direction": "Sakin konuş. Kapıya dön.",
                         "before": "none", "pause_ms": 200},
                    ],
                }],
            }
            # 1) Fresh series: isolated=True never creates kadrolar/dizi.json or calls store.commit.
            state1, out1 = root / "state1", root / "out1"
            with patch.object(pilot, "ROOT", root), \
                    patch.object(pilot, "adapt", return_value=json.loads(json.dumps(script))), \
                    patch.object(pilot, "speak", return_value=pcm_bytes), \
                    patch.object(pilot, "verify"), \
                    patch.object(CastStore, "commit", side_effect=AssertionError("commit called")) as commit:
                mp3 = pilot.run("dizi.txt", 2, False, state1, out1, isolated=True)
                commit.assert_not_called()
            self.assertTrue(mp3.is_file())
            self.assertTrue((out1 / "dry_voices.flac").is_file())
            self.assertFalse((root / "kadrolar" / "dizi.json").exists())

            # 2) Existing series roster: isolated=True reads existing voices without mutating continuity/profiles.
            store = CastStore(root, "dizi")
            persist_cast(store, json.loads(json.dumps(script)), DEFAULT_TTS_MODEL, store.load(), recorded=False)
            roster_before = (root / "kadrolar" / "dizi.json").read_text(encoding="utf-8")
            state2, out2 = root / "state2", root / "out2"
            with patch.object(pilot, "ROOT", root), \
                    patch.object(pilot, "adapt", return_value=json.loads(json.dumps(script))), \
                    patch.object(pilot, "speak", return_value=pcm_bytes) as speak_call, \
                    patch.object(pilot, "verify"), \
                    patch.object(CastStore, "commit", side_effect=AssertionError("commit called")) as commit:
                pilot.run("dizi.txt", 2, True, state2, out2, isolated=True)
                commit.assert_not_called()
                self.assertEqual(speak_call.call_args.args[2], "Orus")
            self.assertEqual((root / "kadrolar" / "dizi.json").read_text(encoding="utf-8"), roster_before)
