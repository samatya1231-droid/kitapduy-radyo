"""Offline regression tests for a character's voice under emotional strain."""
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

import numpy as np

import pilot
import radio_delivery as delivery
import radio_listen
import radio_timbre as tone
import radio_tone
from radio_voice import difference, emotional_take
from test_address import record
from test_knowledge import line, play
from test_timbre import sound


class Intention(unittest.TestCase):
    def test_identity_follows_actor_in_solo_and_joint_without_new_takes(self):
        for feeling, cue in (("fear", "nefeste"), ("anger", "vurguyla"), ("surprise", "ilk vurguda")):
            with self.subTest(feeling=feeling):
                lines = [line("A", "Bak, kapı yine açık kalmış.", emotion=feeling),
                         line("B", "Gördüm, şimdi ben kapatırım.", emotion="neutral")]
                script = play(lines)
                old = deepcopy(script)
                self.assertNotIn(cue, record(script)[0]["direction"])
                script["identity_style"] = delivery.IDENTITY_STYLE
                actor = record(script)[0]
                self.assertTrue(emotional_take(actor))
                self.assertTrue(actor["direction"].startswith(script["cast"]["A"]["delivery"]))
                self.assertIn(cue, actor["direction"])
                self.assertIn("Yaşın ve aksanın aynı kalsın.", actor["direction"])
                self.assertLessEqual(len(actor["direction"]), 250)
                script["recording_format"] = "dialogue-v2"
                group, = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
                self.assertEqual([t["text"] for t in group["turns"]], [t["text"] for t in lines])
                self.assertIn(cue, group["turns"][0]["direction"])
                self.assertEqual(lines, old["scenes"][0]["lines"])

    def test_mask_and_recovery_do_not_replay_the_peak(self):
        self.assertEqual(delivery.voice_intent({}, dict(stage="held", emotion="anger")), "hidden")
        self.assertEqual(delivery.voice_intent({}, dict(stage="release", emotion="fear")), "recovery")
        self.assertEqual(delivery.voice_intent(dict(undertone="fear"), None), "hidden")
        self.assertIsNone(delivery.voice_intent(dict(text="Öfke ve korku hakkında konuştuk."), None))
        self.assertTrue(all(len(s) <= len(delivery._VOICE) for s in delivery._INFLECTION.values()))
        voice = delivery._INFLECTION["anger"]
        long = ["a"*180, voice, "Ş sesini net söyle."]
        self.assertEqual(delivery._direction(long, voice), " ".join(long))

    def test_deliberate_changes_and_reported_actions_have_priority(self):
        for extra in (dict(direction="Fısıldayarak sor."), dict(action_frame="reported"),
                      dict(perspective="inner"), dict(space="telephone")):
            original = line("A", "Beni duyabiliyor musun?", emotion="anger", **extra)
            actor = delivery.stable(original, original, {"identity_style": delivery.IDENTITY_STYLE}, None)
            self.assertNotIn("Öfkeyi vurguyla", actor["direction"])
            self.assertTrue(actor["_expressive"])


class Matching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.once = sound(125)
        cls.emotional = sound(142, .35)
        cls.calm = dict(name="Sevgi", scene=1, mode="scene", space="wood_room", boundary="tek",
                        words=7, group=1, line=1, measure=radio_listen.analyze(cls.once, 7),
                        start_frame=0, end_frame=len(cls.once), start_ms=0, end_ms=3000)
        cls.reply = dict(cls.calm, group=2, line=2, voice_intent="fear", start_ms=3000, end_ms=6000,
                         start_frame=len(cls.once), end_frame=len(cls.once)*2,
                         measure=radio_listen.analyze(cls.emotional, 7))

    def test_same_scene_only_nonpersistent_and_no_pitch_move(self):
        for intent in ("fear", "anger", "surprise", "hidden", "probe", "recovery"):
            rows = [self.calm.copy(), dict(self.reply, voice_intent=intent)]
            guide = tone.scene_guides(rows, {})[2]
            self.assertIs(guide, rows[0])
            self.assertEqual(radio_tone.local_references(rows), {})
            forbidden = Mock(side_effect=AssertionError)
            out, change = tone.align(self.emotional, rows[1], {}, forbidden, guide=guide)
            self.assertTrue(change["verified"] and change["protected"])
            self.assertLessEqual(max(map(abs, change["eq_db"])), .85)
            self.assertEqual(len(out), len(self.emotional))
            before, after = [radio_listen.analyze(x, 7, contour=True) for x in (self.emotional, out)]
            self.assertEqual(before["thirds"], after["thirds"])
            self.assertLess(difference(guide["measure"], after)[1], difference(guide["measure"], before)[1])
            forbidden.assert_not_called()

    def test_scene_guide_cannot_replace_the_cast_or_guess_a_speaker(self):
        get = tone.scene_guides
        rows = [self.calm, self.reply]
        self.assertFalse(get(rows, {("Sevgi", "scene"): self.calm["measure"]}))
        self.assertFalse(get(rows + [dict(self.calm, line=3)], {}))
        self.assertFalse(get(rows + [dict(self.reply, name="Başka", line=3)], {}))
        self.assertFalse(get([self.calm, dict(self.reply, voice_intent=None)], {}))
        for change in (dict(name="Farklı"), dict(scene=2), dict(mode="narration"), dict(_overlap=True),
                       dict(boundary="tahmini"), dict(_intentional=True), dict(_projected=True),
                       dict(space="telephone"), dict(words=2), dict(measure=None)):
            self.assertFalse(get([dict(self.calm, **change), self.reply], {}), change)
            self.assertFalse(get([self.calm, dict(self.reply, **change)], {}), change)

    def test_expressive_opening_does_not_become_the_ordinary_comparison(self):
        rows = [dict(self.reply, line=1), dict(self.calm, line=2)]
        result = radio_listen.review(rows)
        self.assertEqual(result["references"], {"Sevgi": 2})
        self.assertEqual(rows[0]["comparison"], "karşılaştırıldı")

    def test_reject_better_average_if_a_phrase_changes_register(self):
        measured = dict(self.reply["measure"], thirds=[142., 142., 142.])
        changed = dict(self.calm["measure"], pitch=measured["pitch"], thirds=[142., 154., 142.])
        with patch.object(tone, "analyze", side_effect=[measured, changed]):
            out, change = tone.align(self.emotional, self.reply, {}, Mock(side_effect=AssertionError),
                                     guide=self.calm)
        self.assertIsNone(change)
        self.assertIs(out, self.emotional)

    def test_studio_logs_temporary_source_but_does_not_return_a_profile(self):
        rows = [self.calm.copy(), self.reply.copy()]
        base = np.repeat(np.r_[self.once, self.emotional][:, None], 2, axis=1)
        with patch.object(radio_tone, "shift_pitch", side_effect=AssertionError):
            self.assertEqual(radio_tone.direct(base, rows, {}, dry=True), [])
        self.assertEqual(rows[1]["correction"]["reference"], "sahne")
        self.assertEqual(rows[1]["correction"]["anchor_line"], 1)
        self.assertNotIn("correction", rows[0])
        self.assertTrue(np.isfinite(base).all())
