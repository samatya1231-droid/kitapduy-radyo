"""Cross-scene voice continuity without a network, cast-specific rules or saved vectors."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import radio_identity
from radio_listen import analyze
import radio_quality
import radio_scene_flow as flow
import radio_scene_voice
import radio_tone
from test_timbre import sound


OWN = np.array([1., 0.])
OTHER = np.array([0., 1.])


class Entries(unittest.TestCase):
    def test_rehearsals_share_cues_across_scenes_but_keep_dialogue_and_source(self):
        import pilot
        import scene_rehearsal

        script, _ = scene_rehearsal.prepare("kiyi-feneri")
        for title in ("son-masa", "son-dilim"):
            script["scenes"].extend(scene_rehearsal.prepare(title)[0]["scenes"])
        original = deepcopy(script)
        words = [t["text"] for sc in original["scenes"] for t in sc["lines"]]
        for model in ("gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview"):
            takes = pilot.recording_scenes(script, model)
            turns = [t for sc in takes for group in sc["lines"] for t in group.get("turns", [group])]
            self.assertEqual(words, [t["text"] for t in turns])
            self.assertEqual(script, original)
            self.assertTrue(all(len(t["direction"]) <= 250 for t in turns))
            self.assertGreaterEqual(sum("doğal ses perdenle" in t["direction"] for t in turns), 2)

    def test_returns_after_absence_with_same_cue_for_single_and_joint_takes(self):
        a = dict(speaker="A", character="Hande", direction="Cebine bak.", text="Saat kaç?")
        b = dict(a, speaker="B", character="Can")
        script = dict(scene_voice_style=flow.SCENE_VOICE,
                      scenes=[dict(lines=[a]), dict(lines=[b]), dict(lines=[a, a])])
        groups = deepcopy(script["scenes"])
        groups[2]["lines"] = [dict(turns=[a.copy(), a.copy()])]
        flow.carry_voices(script, groups)
        turns = groups[2]["lines"][0]["turns"]
        self.assertIn("doğal ses perdenle", turns[0]["direction"])
        self.assertEqual(turns[0], groups[0]["lines"][0])
        self.assertEqual(turns[1], a)
        self.assertEqual(groups[1]["lines"], [b])
        self.assertEqual(a["direction"], "Cebine bak.")

    def test_no_identity_reset_in_protected_roles_or_old_scripts(self):
        a = dict(speaker="A", character="Hande", direction="Bekle.")
        for change in [dict(character="Can"), dict(perspective="narration"), dict(space="telephone"),
                       dict(direction="İhtiyarın sesini taklit et."), dict(direction="Fısılda."),
                       dict(action_frame="reported"), dict(projection="away"), dict(physical_beat=True)]:
            with self.subTest(change=change):
                script = dict(scene_voice_style=flow.SCENE_VOICE,
                              scenes=[dict(lines=[a]), dict(lines=[dict(a, **change)])])
                groups = deepcopy(script["scenes"])
                flow.carry_voices(script, groups)
                self.assertEqual(groups, script["scenes"])
        groups = [dict(lines=[a]), dict(lines=[a])]
        flow.carry_voices(dict(scenes=groups), groups)
        self.assertEqual(a["direction"], "Bekle.")

    def test_narrator_cue_is_idempotent_and_respects_length(self):
        n = dict(speaker="N", direction="Doğrudan anlat.")
        script = dict(scene_voice_style=flow.SCENE_VOICE,
                      scenes=[dict(lines=[n]), dict(lines=[dict(n, direction="x"*240)])])
        groups = deepcopy(script["scenes"])
        for _ in range(2):
            flow.carry_voices(script, groups)
        self.assertEqual(groups[0]["lines"][0]["direction"].count("Doğal anlatım tonunla"), 1)
        self.assertEqual(groups[1], script["scenes"][1])


class Returns(unittest.TestCase):
    def setUp(self):
        self.stage([1, 1, 3], [sound(120), sound(121), sound(148, .35)])

    def stage(self, scenes, signals):
        self.script = dict(scenes=[{} for _ in range(max(scenes))])
        self.dry = np.concatenate(signals)
        self.stereo = np.column_stack([self.dry, self.dry])
        self.rows, self.lines = [], []
        pos = 0
        for i, (scene, w) in enumerate(zip(scenes, signals, strict=True), 1):
            end = pos+len(w)
            self.rows.append(dict(scene=scene, group=i, line=i, mode="scene", name="Ece",
                                  words=8, measure=analyze(w, 8), boundary="tek",
                                  start_frame=pos, end_frame=end, radio_start_ms=pos//24,
                                  radio_end_ms=end//24))
            self.lines.append(dict(speaker="A", direction="Sakin anlat.",
                                   text="Bunu bir gün hep birlikte yapacağımızı tahmin etmiştim."))
            pos = end

    def compare(self, *, vectors=None, enabled=True, locked=None, alerts=(), shift=radio_tone.shift_pitch):
        with patch.object(radio_identity, "vector", return_value=OWN, side_effect=vectors) as encoder:
            result = radio_scene_voice.apply(
                self.stereo, self.dry, self.rows, self.lines, self.script, locked or {},
                dict(enabled=enabled, findings=[]), shift, alerts=alerts)
            if not enabled:
                encoder.assert_not_called()
        self.assertNotIn("vector", json.dumps(result))
        return result

    def untouched(self):
        np.testing.assert_array_equal(self.stereo, np.column_stack([self.dry, self.dry]))

    def test_small_verified_change_keeps_edges_and_length(self):
        result = self.compare()
        self.assertEqual(result["adjusted"], [3])
        change = self.rows[-1]["correction"]
        self.assertEqual((change["anchor_scene"], change["reference"]), (1, "sahneler arası"))
        self.assertLessEqual(abs(change["semitones"]), .7)
        self.assertLessEqual(max(map(abs, change["eq_db"])), .9)
        self.assertLess(change["color_after"], change["color_before"])
        edge = self.rows[-1]["start_frame"]
        np.testing.assert_array_equal(self.stereo[:edge+1, 0], self.dry[:edge+1])
        np.testing.assert_array_equal(self.stereo[:, 0], self.stereo[:, 1])
        self.assertEqual(self.stereo[-1, 0], self.dry[-1])

    def test_one_agreeing_take_in_each_of_two_scenes(self):
        self.rows[1]["scene"] = 2
        result = self.compare()
        self.assertEqual(result["compared"], 2)
        self.assertEqual(result["adjusted"], [3])

    def test_actor_swap_within_otherwise_stable_scene_goes_to_review(self):
        self.stage([1, 1, 2, 2, 2], [sound(120), sound(121), sound(121), sound(148, .35), sound(120)])
        result = self.compare(vectors=[OWN]*4 + [OTHER])
        self.assertEqual(result["pairs"], [dict(anchor=1, line=4, status="review")])
        self.assertTrue(self.rows[3]["_review_voice"])
        self.assertFalse(self.rows[2].get("_review_voice"))
        self.untouched()

    def test_one_recording_cannot_teach_a_voice(self):
        self.rows[1]["group"] = 1
        self.assertFalse(self.compare()["adjusted"])
        self.untouched()

    def test_disagreeing_actors_with_matching_pitch_are_not_anchors(self):
        result = self.compare(vectors=[OWN, OTHER, OWN, OWN])
        self.assertFalse(result["adjusted"])
        self.untouched()

    def test_shift_toward_other_actor_only_offers_review(self):
        result = self.compare(vectors=[OWN, OWN, OTHER])
        self.assertEqual(result["pairs"], [dict(anchor=1, line=3, status="review")])
        self.assertTrue(self.rows[-1]["_review_voice"])
        self.untouched()

    def test_model_required_and_series_reference_wins(self):
        self.assertEqual(self.compare(enabled=False)["pairs"][0]["status"], "compare")
        self.assertFalse(self.compare(locked={("Ece", "scene"): self.rows[2]["measure"]})["adjusted"])
        self.untouched()

    def test_adverse_verification_discarded(self):
        self.assertFalse(self.compare(vectors=[OWN]*4 + [OTHER]*2)["adjusted"])
        self.untouched()

    def test_separate_roles_channel_and_unreliable_edges(self):
        original = self.rows[-1]
        for change in [dict(mode="narration"), dict(name="Hande"), dict(space="telephone"),
                       dict(_overlap=True), dict(_disguise=True), dict(_intentional=True),
                       dict(reply_alignment="uncertain"), dict(action_frame="reported"),
                       dict(correction={"verified": True}), dict(physical_beat="sigh")]:
            with self.subTest(change=change):
                self.rows[-1] = dict(original, **change)
                self.assertEqual(self.compare()["compared"], 0)
        self.rows[-1] = original
        self.assertEqual(self.compare(alerts=[dict(anchor=1, line=3)])["compared"], 0)
        self.lines[-1]["speaker"] = "B"
        self.assertEqual(self.compare()["compared"], 0)
        self.untouched()

    def test_intended_emotion_is_auditioned_only(self):
        self.lines[-1]["emotion"] = "fear"
        self.assertEqual(self.compare()["pairs"][0]["status"], "expression")
        self.untouched()

    def test_short_lines_pool_for_comparison_but_are_never_edited(self):
        self.stage([1, 1, 1, 2, 2, 2], [sound(f)[:24000] for f in [120]*3+[148]*3])
        for r in self.rows:
            r.update(words=2, boundary="ayrı")
        self.assertEqual(self.compare()["compared"], 1)
        self.untouched()

    def test_a_single_shift_is_not_hidden_by_scene_average(self):
        self.stage([1, 1, 2, 2, 2], [sound(120), sound(121), sound(121), sound(148, .35), sound(120)])
        self.assertEqual(self.compare()["adjusted"], [4])

    def test_review_has_two_playable_links_and_escapes_names(self):
        for row in self.rows:
            row["name"] = "Ece <rol>"
        result = self.compare(enabled=False)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"ses-kontrol.html"
            radio_quality.page(path, self.rows, dict(comparisons=[], pronunciation=[], scene_voice=result))
            html = path.read_text(encoding="utf8")
        self.assertIn("Ece &lt;rol&gt;", html)
        self.assertIn("Sahneleri art arda dinle", html)
        self.assertIn("1. sahne", html)
        self.assertIn("3. sahne", html)
