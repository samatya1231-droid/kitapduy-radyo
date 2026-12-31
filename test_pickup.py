"""No service calls. Synthetic audio exercises the actual word clock and cache."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_qa
import radio_pickup as pickup
import radio_rhythm
import radio_wordmarks
import scene_rehearsal as rehearsal


def plan(sample):
    with patch.dict(rehearsal.SCENES, sample=lambda: sample):
        return rehearsal.prepare("sample")


def performance(turns):
    marks, pcm = [], bytearray()
    tone = (4400*np.sin(np.arange(7200)*.05)).astype("<i2").tobytes()
    for turn in turns:
        for _ in radio_wordmarks.words(turn["text"]).split():
            marks.append([len(pcm)//2, len(pcm)//2+7200])
            pcm.extend(tone)
        pcm.extend(bytes(2*7200))
    return bytes(pcm), marks


class Direction(unittest.TestCase):
    def test_joint_dialogue_and_solo_repair_preserve_each_words_and_role(self):
        script, scenes = rehearsal.prepare("iki-iskele")
        self.assertEqual(script["scenes"][0]["pickups"], {"4": "worry"})
        takes = scenes[0]["lines"]
        self.assertEqual([t["speaker"] for t in takes], ["AB", "N", "AB"])
        actors = pickup.pair(*takes)
        self.assertEqual([t["speaker"] for t in actors], list("ABABA"))
        self.assertIn("Kaygını son heceye", actors[2]["direction"])
        self.assertIn("Kaygısını duy", actors[3]["direction"])
        self.assertNotIn("Anıdan", actors[3]["direction"])
        self.assertNotIn("Kaygı", takes[1]["direction"])
        with patch.object(pilot_gemini, "generate_content") as service, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(actors, script["recording"]["voices"])
            parts = service.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [t["text"] for t in script["scenes"][0]["lines"]
                                                    if t["speaker"] != "N"])
        self.assertEqual(parts[3]["speechMetadata"]["style"], actors[3]["direction"])
        script.pop("pickup_style")
        legacy = pilot.recording_scenes(script, script["recording"]["model"])[0]["lines"]
        self.assertIsNone(pickup.pair(*legacy))
        self.assertNotIn("Kaygısını duy", legacy[2]["turns"][0]["direction"])

    def test_first_person_aside_keeps_the_actor_out_of_the_dialogue_track(self):
        raw = rehearsal._two_piers()
        lines = raw["scenes"][0]["lines"]
        lines[2]["direction"] = "Gülümseyerek sor."
        lines[3].update(character="Elif", text="Gözlerimi Kerem'den kaçırdım.")
        script, plan_ = plan(raw)
        self.assertEqual(script["scenes"][0]["pickups"], {"4": "play"})
        left, insert, right = plan_[0]["lines"]
        self.assertIn("Şakasını sez", right["turns"][0]["direction"])
        self.assertEqual((insert["speaker"], insert["perspective"]), ("A", "narration"))
        self.assertNotIn(insert, pickup.pair(left, insert, right))

    def test_hard_cuts_and_non_live_speech(self):
        for index, changes in [
                (2, {"after": "knock"}), (2, {"pause_ms": 750}), (2, {"text": "Oradaydın."}),
                (3, {"text": "Ertesi sabah gözlerini açtı."}), (3, {"text": "Yüzüme baktı ve odadan çıktı."}),
                (3, {"text": "Yüzüme baktığını hatırladım."}), (3, {"text": "Uzun bir sessizlik oldu."}),
                (3, {"text": "Bir tren sesi duyuldu."}), (3, {"action_frame": "reported"}),
                (3, {"character": "Elif", "perspective": "inner"}),
                (4, {"before": "bell"}), (4, {"character": "Elif"}), (4, {"direction": "Bağırarak cevap ver."}),
                (4, {"action_frame": "reported"}), (4, {"text": "“Vapura bindim,” dedi."})]:
            with self.subTest(changes=changes):
                raw = rehearsal._two_piers()
                raw["scenes"][0]["lines"][index].update(changes)
                script, _ = plan(raw)
                self.assertNotIn("pickups", script["scenes"][0])

    def test_third_actor_long_take_or_ambiguous_pair(self):
        raw = rehearsal._two_piers()
        raw["cast"]["C"] = dict(raw["cast"]["A"], name="Derya")
        raw["scenes"][0]["lines"][0]["character"] = "Derya"
        self.assertNotIn("pickups", plan(raw)[0]["scenes"][0])
        left, aside, right = rehearsal.prepare("iki-iskele")[1][0]["lines"]
        a, b, c = left["turns"]
        self.assertIsNone(pickup.pair(dict(left, turns=[a, b, a, b, c]), aside, right))
        self.assertIsNone(pickup.pair(dict(c, text="a"*450), aside, right))
        self.assertIsNone(pickup.pair(c, aside, a))
        self.assertEqual(len(pickup.pair(c, aside, b)), 2)

    def test_do_not_replace_the_authors_long_or_specific_notes(self):
        script, scenes = rehearsal.prepare("iki-iskele")
        takes = scenes[0]["lines"]
        turns = pickup.pair(*takes)
        turns[2]["direction"] = "A"*250
        turns[3]["direction"] = "B"*250
        pickup.direct(takes, script["scenes"][0], script)
        pickup.freeze(script, scenes)
        self.assertNotIn("pickups", script["scenes"][0])
        self.assertEqual(turns[3]["direction"], "B"*250)


class Capture(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.state = Path(work.name)
        script, scenes = rehearsal.prepare("iki-iskele")
        self.engine = script["recording"]
        self.takes = scenes[0]["lines"]
        self.left, self.aside, self.right = self.takes
        self.pcm, self.marks = performance(pickup.pair(*self.takes))
        self.ready = self.enterContext(patch.object(pilot_qa, "timed_transcription_available", return_value=True))
        self.speak = self.enterContext(patch.object(pilot, "speak_dialogue", return_value=self.pcm))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("network")))

    def capture(self):
        return pilot._capture_pickup(self.state, 1, 1, *self.takes, self.engine["voices"],
                                     self.engine["model"], "asr", None)

    def test_no_audio_lost_and_each_word_clock_fits_its_clip(self):
        (a, ma), (b, mb) = pickup.split(self.pcm, self.marks, self.left, self.right)
        self.assertEqual(a+b, self.pcm)
        self.assertEqual(ma+[[x+len(a)//2, y+len(a)//2] for x, y in mb], self.marks)
        self.assertEqual(mb[0][0], len(a)//2-ma[-1][-1])

    def test_breath_at_the_cut_or_incomplete_timing_is_not_a_boundary(self):
        for marks in (None, [], self.marks[:-1], self.marks[::-1]):
            self.assertIsNone(pickup.split(self.pcm, marks, self.left, self.right))
        i = len(radio_wordmarks.words(self.left["text"]).split())
        marks = [p[:] for p in self.marks]
        mid = (marks[i-1][1]+marks[i][0])//2
        bad = bytearray(self.pcm)
        bad[mid*2:mid*2+400] = b"\x00\x03"*200
        self.assertIsNone(pickup.split(bad, marks, self.left, self.right))
        marks[i][0] = marks[i-1][1]+200
        self.assertIsNone(pickup.split(self.pcm, marks, self.left, self.right))

    def test_unavailable_stt_resumes_same_audio(self):
        with patch.object(pilot, "verify", side_effect=RuntimeError("geçici")):
            with self.assertRaisesRegex(RuntimeError, "geçici"):
                self.capture()
        self.assertFalse(list(self.state.glob("*.ok")))
        with patch.object(pilot, "verify", side_effect=[self.marks, None, None]):
            self.assertTrue(self.capture())
            self.assertFalse(self.capture())
        self.assertEqual(self.speak.call_count, 1)
        self.assertFalse(list(self.state.glob("*.pending")))
        for n, shot in ((1, self.left), (3, self.right)):
            path = self.state / f"01-{n:02d}.pcm"
            pcm = path.read_bytes()
            self.assertTrue(radio_wordmarks.read(path, pcm, shot["text"], 0, len(pcm)//2))
            self.assertTrue(path.with_suffix(".ok").exists())
        self.assertFalse((self.state/"01-02.pcm").exists())

    def test_failed_split_is_not_retried_or_approved(self):
        with patch.object(pilot, "verify", return_value=None):
            self.assertFalse(self.capture())
            self.assertFalse(self.capture())
        self.assertEqual(self.speak.call_count, 1)
        self.assertFalse(list(self.state.glob("*.ok")))
        self.assertFalse(list(self.state.glob("*.pcm")))

    def test_no_timing_service_or_existing_slot_skips_capture(self):
        self.ready.return_value = False
        self.assertFalse(self.capture())
        self.ready.return_value = True
        prior = self.state/"01-03.pcm"
        prior.write_bytes(b"prior")
        self.assertFalse(self.capture())
        self.assertEqual(prior.read_bytes(), b"prior")
        self.speak.assert_not_called()

    def test_real_production_can_resume_after_narrator_interruption(self):
        raw = pilot_gemini._prepare_performances(rehearsal._two_piers())
        target = self.state/"out"
        narrator, times = performance([self.aside])
        self.enterContext(patch.dict("os.environ", PILOT_REHEARSAL="", PILOT_ANNOUNCEMENTS="0",
                                     PILOT_TTS_MODEL=self.engine["model"]))
        self.enterContext(patch.object(pilot, "adapt", return_value=raw))
        self.enterContext(patch.object(pilot.CastStore, "load", return_value=(None, None)))
        self.enterContext(patch.object(pilot, "verify_take", side_effect=[self.marks, times]))
        self.enterContext(patch.object(pilot, "speak", side_effect=[RuntimeError("kesinti"), narrator]))
        render = self.enterContext(patch.object(pilot, "render"))
        with self.assertRaisesRegex(RuntimeError, "kesinti"):
            pilot.run("son-vapur.txt", 2, True, self.state, target, isolated=True)
        self.assertEqual(sorted(p.stem for p in self.state.glob("*.ok")), ["01-01", "01-03"])
        pilot.run("son-vapur.txt", 2, True, self.state, target, isolated=True, resume=True)
        self.assertEqual(self.speak.call_count, 1)
        self.assertEqual([t["speaker"] for t in render.call_args.args[0][0]["lines"]], ["AB", "N", "AB"])
        saved = json.loads((target/"senaryo.json").read_bytes())
        self.assertEqual(saved["scenes"][0]["pickups"], {"4": "worry"})


class Timing(unittest.TestCase):
    def test_pickup_pacing_spares_breath_and_legacy_silence(self):
        lines = [dict(text=text, direction="", pause_ms=260, speaker=actor, perspective=mode)
                 for text, actor, mode in (("Bekledin mi?", "A", "scene"), ("Elime baktı.", "N", "narration"),
                                           ("Evet.", "B", "scene"))]
        script = {"pickup_style": pickup.STYLE, "scenes": [{"lines": lines, "pickups": {"2": "worry"}}]}

        def run(enabled=True, breath=False):
            rows = [dict(line=i+1, scene=1, mode=t["perspective"], name=t["speaker"], group=i,
                         start_frame=i*30000, end_frame=i*30000+24000, before="none", after="none", during="none")
                    for i, t in enumerate(lines)]
            stereo = np.zeros((84000, 2))
            if breath:
                stereo[26000:27000, 1] = .02
            _, _, gaps = radio_rhythm.arrange(stereo, rows, lines, {"takes": []}, script=script if enabled else {})
            return [(g.response, round((g.right-g.left-g.trim)/24)) for g in gaps]

        self.assertEqual(run(), [("dialogue_insert", 510), ("dialogue_insert", 390)])
        self.assertEqual(run(False), [("narration", 1150)])
        self.assertEqual(run(breath=True), [("dialogue_insert", 390)])
