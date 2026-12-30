"""Offline safety checks for shared dry dialogue and short cast auditions."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

import radio_dialogue_levels as levels
import radio_identity as identity
from radio_score import SR


def sample(volumes=(.22, .09, .23, .08)):
    parts, rows, lines = [], [], []
    wave = np.sin(np.arange(SR)*2*np.pi*230/SR)
    for i, volume in enumerate(volumes):
        mono = np.pad(wave * volume, SR//5)
        parts.append(np.column_stack((mono, mono*.8)))
        rows.append(dict(name="AB"[i%2], scene=1, mode="scene", line=i+1, words=5, group=1,
                         start_frame=i*len(mono), end_frame=(i+1)*len(mono),
                         boundary="tahmini", _dialogue_pause=bool(i)))
        lines.append(dict(direction="Sakin konuş."))
    return np.vstack(parts).astype(np.float32), rows, lines


class LevelTests(unittest.TestCase):
    def test_shared_takes_get_one_bounded_trim_without_changing_space_or_timing(self):
        x, rows, lines = sample()
        old = x.copy()
        report = levels.apply(x, rows, lines)
        self.assertEqual(report["adjusted"], 4)
        self.assertEqual([v["gain_db"] for v in report["changes"]], [-1.8, 1.8, -1.8, 1.8])
        for item, r in zip(report["changes"], rows):
            sl = slice(r["start_frame"], r["end_frame"])
            np.testing.assert_allclose(x[sl], old[sl]*10**(item["gain_db"]/20), atol=1e-7)
        self.assertTrue(np.array_equal(x == 0, old == 0))

    def test_quiet_is_not_sufficient_without_alignment(self):
        x, rows, lines = sample()
        for r in rows:
            r.pop("_dialogue_pause")
        old = x.copy()
        self.assertEqual(levels.apply(x, rows, lines)["measured"], 0)
        np.testing.assert_array_equal(x, old)
        for r in rows:
            r["_word_frames"] = [[SR//5, 6*SR//5]]
        self.assertEqual(levels.apply(x, rows, lines)["adjusted"], 4)

    def test_overlap_projection_and_acted_changes_are_preserved(self):
        for key, value in (("_overlap", True), ("_intentional", True), ("_projected", True),
                           ("voice_intent", "hidden"), ("mode", "narration"), ("space", "telephone"),
                           ("reply_alignment", "uncertain"), ("acting", {"stage": "peak"})):
            with self.subTest(key=key):
                x, rows, lines = sample()
                rows[1][key] = value
                old = x.copy()
                levels.apply(x, rows, lines)
                a, b = rows[1]["start_frame"], rows[1]["end_frame"]
                np.testing.assert_array_equal(x[a:b], old[a:b])
        for direction in ("Kısık sesle konuş.", "Fısılda.", "Haykır."):
            x, rows, lines = sample()
            lines[0]["direction"] = direction
            self.assertNotIn(1, [v["line"] for v in levels.apply(x, rows, lines)["changes"]])

    def test_speech_in_either_channel_blocks_both_sides_even_with_marks(self):
        x, rows, lines = sample()
        edge = rows[1]["start_frame"]
        x[edge-40:edge+40, 1] = .2
        for row in rows:
            row["_word_frames"] = [[SR//5, 6*SR//5]]
        old = x.copy()
        levels.apply(x, rows, lines)
        np.testing.assert_array_equal(x[:rows[1]["end_frame"]], old[:rows[1]["end_frame"]])

    def test_solo_different_scenes_near_equal_and_silent_audio_are_untouched(self):
        for change in ("solo", "scene", "near", "silence", "same_actor"):
            x, rows, lines = sample((.16, .15) if change == "near" else (.22, .09))
            if change == "solo":
                rows[1]["group"] = 2
            if change == "scene":
                rows[1]["scene"] = 2
            if change == "silence":
                x[:] = 0.
            if change == "same_actor":
                rows[1]["name"] = "A"
            old = x.copy()
            self.assertEqual(levels.apply(x, rows, lines)["adjusted"], 0)
            np.testing.assert_array_equal(x, old)

    def test_headroom_and_short_reply(self):
        x, rows, lines = sample((.39, .14))
        rows[1]["words"] = 1
        report = levels.apply(x, rows, lines)
        self.assertEqual(report["changes"][-1]["gain_db"], .8)
        x, rows, lines = sample((.39, .14))
        x[-SR] = .935
        levels.apply(x, rows, lines)
        self.assertLessEqual(float(abs(x).max()), .94)

    def test_short_dialogue_is_only_an_advisory_no_vectors_or_profile(self):
        x, rows, lines = sample()
        with patch.object(identity, "vector", return_value=np.array([1., 0.])) as vector:
            check = identity.short_dialogue(x[:, 0], rows, lines)
            self.assertEqual(vector.call_count, 2)
            self.assertEqual(check, [{"anchor": 1, "line": 2, "review": True}])
            self.assertNotIn("vector", json.dumps(check))
            rows[1]["_dialogue_pause"] = False
            self.assertEqual(identity.short_dialogue(x[:, 0], rows, lines), [])
            rows[1]["_dialogue_pause"] = True
            rows[1]["_overlap"] = True
            self.assertEqual(identity.short_dialogue(x[:, 0], rows, lines), [])

    def test_model_is_prepared_in_all_studio_paths(self):
        root = Path(__file__).parent / ".github/workflows"
        for path in ("oyunculuk", "radyo", "gunluk", "studyo"):
            self.assertIn("bash scripts/voice-model.sh", (root / f"{path}.yml").read_text(encoding="utf8"))
