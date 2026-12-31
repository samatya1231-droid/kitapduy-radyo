"""Local checks for actor continuity. No external voices or network required."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import radio_register as register
import radio_scene_flow as flow
import radio_tone
import scene_rehearsal
from radio_listen import analyze
from test_timbre import sound


class RoleInstructions(unittest.TestCase):
    def test_same_words_and_gesture_across_solo_and_joint(self):
        script, plan = scene_rehearsal.prepare("kapidaki-cizgi")
        line = plan[0]["lines"][1]["turns"][1]
        self.assertIn("Kendi ses aralığında kal", line["direction"])
        self.assertIn("Merakın son söze doğru kaygıya dönsün.", line["direction"])
        solo = pilot.recording_scenes(script, "single")[0]["lines"][4]
        self.assertEqual(solo["direction"], line["direction"])
        del script["register_style"]
        old = pilot.recording_scenes(script, "single")[0]["lines"][4]
        self.assertEqual(line["text"], old["text"])
        self.assertNotIn("Kendi ses aralığında kal", old["direction"])

    def test_deliberate_voices_and_direction_budget(self):
        voice = pilot.radio_delivery._VOICE
        for fields in (dict(direction="Yaşlı adamı taklit et."), dict(projection={"kind": "call"}),
                       dict(direction="Fısıldayarak söyle."), dict(perspective="narration"),
                       dict(direction=voice + "a"*(250-len(voice)))):
            line = {"speaker": "A", "direction": voice, "emotion": "fear", **fields}
            result = dict(line)
            flow.keep_voice([result], {}, {"register_style": flow.REGISTER}, [line], [None])
            self.assertEqual(line, result)


class SplitDialogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pieces = [np.pad(sound(p, tilt), (3000, 3000))
                  for p, tilt in [(217, 0), (103, 0), (221, 0), (120, 0), (164, .45)]]
        cls.raw = np.concatenate(pieces)
        n = len(pieces[0])
        cls.rows = [dict(name=name, line=i+1, group=1 if i < 3 else 2, words=9, scene=1,
                         space="wood_room", mode="scene", boundary="tahmini", measure=analyze(w, 9),
                         start_frame=n*i, end_frame=n*(i+1))
                    for i, (name, w) in enumerate(zip(["Ada", "Can", "Ada", "Can", "Ada"], pieces))]
        cls.script = dict(scene_flow_style=flow.STYLE, scenes=[
            {"lines": [{} for _ in pieces], "scene_flow": {"5": {"kind": "pivot", "across": True}}}])
        cls.own = np.array([1., 0.])
        cls.rival = np.array([0., 1.])

    def setUp(self):
        self.lines = deepcopy(self.rows)
        self.stereo = np.column_stack([self.raw, self.raw])
        self.vectors = [self.own, self.rival, self.own, self.rival, self.own, self.own]
        self.audit = dict(enabled=True, findings=[])

    def apply(self, shift=radio_tone.shift_pitch, refs=None, script=None, **kwargs):
        with patch.object(register.radio_identity, "vector", side_effect=self.vectors):
            return register.apply(self.stereo, self.raw, self.lines, script or self.script,
                                  refs or {}, self.audit, shift, **kwargs)

    def test_only_eligible_line_changes_and_is_verified(self):
        action, = self.apply()
        self.assertEqual(action["anchors"], [1, 3])
        self.assertEqual(action["line"], 5)
        self.assertLess(action["color_after"], action["color_before"])
        self.assertLessEqual(abs(action["semitones"]), 1.35)
        self.assertNotIn("vectors", action)
        a = self.lines[-1]["start_frame"]
        np.testing.assert_array_equal(self.stereo[:a, 0], self.raw[:a])
        np.testing.assert_array_equal(self.stereo[:, 0], self.stereo[:, 1])
        self.assertFalse(np.array_equal(self.stereo[a:, 0], self.raw[a:]))
        self.assertFalse(self.apply())

    def test_no_resynthesis_falls_back_to_checked_eq(self):
        action, = self.apply(shift=lambda w, step: None)
        self.assertEqual(action["semitones"], 0)
        self.assertLess(action["color_after"], action["color_before"])

    def test_timeline_includes_corrections_without_written_stage_note(self):
        script = deepcopy(self.script)
        script["scenes"][0].pop("scene_flow")
        self.lines[4]["voice_intent"] = "hidden"
        self.assertTrue(self.apply(script=script))
        item, = flow.review(self.lines, script)["examples"]
        self.assertEqual((item["anchor"], item["line"], item["kind"]), (3, 5, "ground"))
        self.assertTrue(item["estimated"])
        self.assertIsNone(item["dry_shift"])

    def test_no_correction_when_actor_is_uncertain_before_or_after(self):
        for i in range(6):
            vectors = list(self.vectors)
            self.vectors[i] = self.own if i in (1, 3) else self.rival
            self.vectors.append(self.rival)
            self.assertFalse(self.apply())
            self.vectors = vectors
        self.vectors[1] = None
        self.assertFalse(self.apply())
        np.testing.assert_array_equal(self.stereo[:, 0], self.raw)

    def test_do_not_guess_through_a_seam_or_override_cast(self):
        self.assertFalse(self.apply(alerts=[{"anchor": 1, "line": 2}]))
        self.assertFalse(self.apply(refs={("Ada", "scene"): self.lines[1]["measure"]}))
        self.assertFalse(self.apply(script=dict(scenes=self.script["scenes"])))
        self.assertFalse(self.apply(script=dict(scene_flow_style=flow.STYLE, scenes=[
            dict(lines=[{}, {}]), dict(lines=[{}, {}, {}], scene_flow={"3": {"kind": "pivot"}})])))
        self.audit["enabled"] = False
        self.assertFalse(self.apply())
        self.audit["enabled"] = True
        self.assertFalse(self.apply(script=dict(scene_flow_style=flow.STYLE, scenes=[dict(lines=[{}]*5)])))
        self.raw = self.raw.copy()
        self.raw[self.lines[4]["start_frame"]-300] = .1
        self.assertFalse(self.apply())

    def test_reject_different_rooms_interruptions_and_character_changes(self):
        for override in (dict(name="Yiğit"), dict(mode="narration"), dict(space="telephone"),
                         dict(space="station"), dict(_projected=True), dict(_overlap=True),
                         dict(_intentional=True), dict(action_frame="reported"), dict(words=2)):
            self.lines = deepcopy(self.rows)
            self.lines[3].update(override)
            self.assertFalse(self.apply())
        self.lines = deepcopy(self.rows)
        self.lines[2]["measure"] = self.lines[3]["measure"]
        self.assertFalse(self.apply())

    def test_a_changed_pitch_or_one_stressed_word_is_not_enough(self):
        base = self.lines[0]["measure"]
        other = self.lines[4]["measure"]
        self.assertEqual(register._step(dict(other, thirds=[160, 220, 166]), base), 0)
        self.assertEqual(register._step(dict(other, thirds=[166]*3, color=base["color"]), base), 0)
        self.assertEqual(register._step(dict(other, thirds=[165]*3, pitch=210), base), 0)
