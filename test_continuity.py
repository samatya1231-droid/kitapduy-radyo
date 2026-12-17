import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_qa
import radio_emotion as acting
import radio_pronunciation as pronunciation
import radio_quality as quality
import radio_tone
from radio_score import SR
from test_emotion import turn


def exchange():
    a = {
        "ambience": "room",
        "space": "wood_room",
        "lines": [
            turn("A", emotion="worry"),
            turn("B", text="Yarın mı?", emotion="anger"),
        ],
    }
    b = {
        "ambience": "room",
        "space": "wood_room",
        "lines": [turn("A", text="Bilmiyorum."), turn("B")],
    }
    return {
        "scenes": [a, b],
        "recording_format": "dialogue-v2",
        "take_policy": pilot.TAKE_POLICY,
    }


class Continuity(unittest.TestCase):
    def test_dialogue_bridge_per_actor_and_cached_prompts(self):
        script = exchange()
        original = deepcopy(script)
        beats = list(acting.story_beats(script))
        self.assertEqual(
            [(b["emotion"], b["source"]) for b in beats[1]],
            [("worry", "previous_scene"), ("anger", "previous_scene")],
        )
        old = pilot.recording_scenes(
            dict(script, emotion_style="scene-v1"), "gemini-3.8-flash-tts"
        )
        new = pilot.recording_scenes(
            dict(script, emotion_style="dialogue-v2"), "gemini-3.8-flash-tts"
        )
        self.assertEqual(old[1]["lines"][0]["text"], new[1]["lines"][0]["text"])
        self.assertNotIn("Kaygı", old[1]["lines"][0]["turns"][0]["direction"])
        self.assertIn("Kaygı sürüyor", new[1]["lines"][0]["turns"][0]["direction"])
        self.assertEqual(script, original)

    def test_reset_location_time_report_and_identity(self):
        for edits in [{"space": "exterior_open"}, {"continues": False}]:
            script = exchange()
            script["scenes"][1].update(edits)
            self.assertEqual(list(acting.story_beats(script))[1], [None, None])
        for changes in [
            {"text": "Ertesi gün geldim."},
            {"action_frame": "reported"},
            {"perspective": "inner"},
            {"character": "Yeni kişi"},
            {"emotion": "neutral"},
        ]:
            script = exchange()
            script["scenes"][1]["continues"] = True
            script["scenes"][1]["lines"][0].update(changes)
            self.assertIsNone(list(acting.story_beats(script))[1][0], changes)

    def test_explicit_link_after_change_of_location(self):
        script = exchange()
        script["scenes"][1].update(space="stone_corridor", continues=True)
        self.assertEqual(list(acting.story_beats(script))[1][0]["emotion"], "worry")
        script["scenes"][0]["lines"].insert(1, turn("A", emotion="relief"))
        self.assertIsNone(list(acting.story_beats(script))[1][0])

    def test_expressive_or_overlapping_lines_do_not_shift_anchor(self):
        rows = [
            {
                "name": "A",
                "mode": "scene",
                "words": 5,
                "boundary": "tek",
                "measure": {
                    "pitch": p,
                    "color": [1.0] * 6,
                    "level": -15,
                    "silence_s": 0.3,
                },
            }
            for p in (105, 109, 200, 180)
        ]
        rows[2]["acting"] = {"stage": "peak"}
        rows[3]["_overlap"] = True
        ref = radio_tone.local_references(rows)["A", "scene"]
        self.assertEqual(ref["pitch"], 107)
        wave = np.sin(np.arange(SR) * 0.03)
        with patch.object(radio_tone, "shift_pitch") as shift:
            _, change = radio_tone.match(
                wave, {"pitch": 130, "color": [3.0] * 6}, ref, protect_delivery=True
            )
            self.assertEqual(change["semitones"], 0)
            shift.assert_not_called()

    def test_different_perspectives_never_compared_and_page_escapes(self):
        rows = [
            {
                "line": i + 1,
                "group": i + 1,
                "name": "<Ada>",
                "boundary": "tek",
                "mode": mode,
                "scene": 1,
                "start_ms": i * 3000,
                "end_ms": i * 3000 + 2000,
                "radio_start_ms": i * 3000 + 500,
                "radio_end_ms": i * 3000 + 2500,
                "words": 5,
                "measure": {
                    "color": [v] * 6,
                    "pitch": p,
                    "level": -18,
                    "silence_s": 0.2,
                },
            }
            for i, (mode, v, p) in enumerate(
                [("scene", 1.0, 100), ("narration", 2.0, 105), ("scene", 5.0, 130)]
            )
        ]
        report = {
            "listen": [],
            "pronunciation": [
                {"line": 2, "start_ms": 1100, "state": "listen", "word": "güneş"}
            ],
        }
        quality.audit(report, rows, {("<Ada>", "scene"): rows[0]["measure"]})
        self.assertEqual(
            report["comparisons"],
            [{"anchor": 1, "line": 3, "alert": True, "estimated": False}],
        )
        self.assertEqual([e["line"] for e in report["listen"]], [2, 3])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "player.html"
            quality.page(path, rows, report)
            html = path.read_text(encoding="utf8")
            self.assertIn("&lt;Ada&gt;", html)
            self.assertNotIn("<Ada>", html)
            self.assertNotIn("güneş", html)
            self.assertIn('data-start="3740"', html)
            self.assertIn("Dinleme notları", html)
            self.assertIn("Ş sesini kontrol et.", html)
            self.assertIn('data-start="6420"', html.split("Türkçe söyleyiş")[0])

    def test_notes_follow_the_mix_and_do_not_expose_script(self):
        report = {"comparisons": [], "pronunciation": [], "listen": [
            {"line": 1, "start_ms": 200, "notes": ["Hızlı konuşma.", "<gizli>"]},
        ]}
        rows = [{"name": "Ada", "line": 1, "radio_start_ms": 2400, "radio_end_ms": 4700}]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "player.html"
            quality.page(path, rows, report)
            html = path.read_text(encoding="utf8")
            self.assertIn('data-start="2320" data-end="4700"', html)
            self.assertIn("Sözcük sonları", html)
            self.assertNotIn("gizli", html)
            report["listen"] = []
            quality.page(path, rows, report)
            self.assertNotIn("Dinleme notları", path.read_text(encoding="utf8"))


class Pronunciation(unittest.TestCase):
    @staticmethod
    def sample(freq):
        # Two sibilants /s/ then /ş/ or /s/ in a single synthetic word.
        t = np.arange(SR) / SR
        sig = 0.18 * np.sin(2 * np.pi * 150 * t)
        for start, f in ((0, 7900), (0.4, freq)):
            i = (t >= start) & (t < start + 0.08)
            sig[i] = 0.14 * np.sin(2 * np.pi * f * t[i])
        return sig

    def test_sibilants_and_review_window(self):
        row = {"boundary": "tek", "line": 1, "start_frame": 0, "end_frame": SR}
        text = [{"text": "Soruşturma"}]
        before = pronunciation.check(self.sample(8300), [row], text)
        after = pronunciation.check(self.sample(3000), [row], text)
        self.assertEqual(len(before), 1)
        self.assertEqual(after, [])
        self.assertEqual(before[0]["word"], "soruşturma")
        self.assertEqual(pronunciation.summarize(before, after, []), [])
        edit = [{"target": {"line": 1, "start_ms": 305, "end_ms": 510}}]
        self.assertEqual(
            pronunciation.summarize(before, after, edit)[0]["state"], "rechecked"
        )
        self.assertEqual(
            pronunciation.summarize(before, before, edit)[0]["state"], "listen"
        )

    def test_skip_ambiguous_audio(self):
        for values in [{"boundary": "tahmini"}, {"boundary": "tek", "_overlap": True}]:
            self.assertFalse(
                pronunciation.check(
                    self.sample(8300), [values], [{"text": "Soruşturma"}]
                )
            )
        self.assertFalse(pronunciation.suspects(np.zeros(SR), "Soruşturma"))
        self.assertFalse(pronunciation.suspects(self.sample(8100), "Soru sorar."))
        self.assertFalse(pronunciation.suspects(self.sample(8100), "Soruşturma 35."))

    def test_sentence_initial_sibilant_requires_a_pause(self):
        self.assertFalse(pronunciation.suspects(self.sample(8300), "Biri. Şimdi."))
        signal = self.sample(8300)
        signal[int(0.26 * SR) : int(0.40 * SR)] = 0
        self.assertEqual(
            pronunciation.suspects(signal, "Biri. Şimdi.")[0]["word"], "şimdi"
        )

    def test_actor_sample_ends_in_a_breath(self):
        row = {"line": 2, "radio_start_ms": 1200, "radio_end_ms": 12000}
        self.assertEqual(
            quality.clip_end(row, 1120, 5400, {2: [300, 5000, 6150]}), 6200
        )
        self.assertEqual(quality.clip_end(row, 1120, 5400, {}), 12000)

    def test_listening_clock_follows_studio_bridge_not_original_take(self):
        from radio_studio import listening_pauses

        voice = np.full(10 * SR, 0.15)
        voice[7 * SR : 7 * SR + SR // 2] = 0
        row = {
            "line": 3,
            "start_frame": SR,
            "end_frame": 9 * SR,
            "radio_start_ms": 3350,
            "radio_end_ms": 11350,
        }
        cuts = listening_pauses([row], voice, 1350)
        self.assertAlmostEqual(quality.clip_end(row, 3270, 5400, cuts), 8600, delta=20)

    def test_known_letter_difference_guides_retake_without_accepting_bad_text(self):
        for word, wrong, letter in [
            ("koştu", "kostu", "ş"),
            ("ışık", "işık", "ı"),
            ("göl", "gol", "ö"),
            ("çağ", "cağ", "ç"),
            ("gün", "gun", "ü"),
            ("bağ", "bag", "ğ"),
        ]:
            with self.assertRaises(pilot_qa.QualityMismatch) as problem:
                pilot_qa._compare_transcript(word, wrong)
            cue = pilot.retake_direction("Sakin konuş.", problem.exception)
            self.assertIn(f"«{letter}» sesini", cue)
            self.assertNotIn(f"«{wrong}»", cue)
            self.assertLessEqual(len(cue), 250)
