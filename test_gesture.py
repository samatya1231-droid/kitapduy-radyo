"""Offline actor-local gesture and final MP3 clock tests."""
import unittest
from unittest.mock import patch

import numpy as np

import radio_foley
import radio_gesture as gesture
import radio_physical
import radio_quality
import radio_studio
from radio_score import SR


def turn(text="Seni burada bekliyordum.", *, name="Ali", mode="scene", direction="", scene=1, **attrs):
    row = dict(name=name, mode=mode, scene=scene, action_frame="present", space="wood_room",
               boundary="tek", before="none", during="none", after="none", _seat=.22)
    row.update(attrs)
    return row, dict(text=text, direction=direction, speaker=name)


def stage(*pairs, script=None, plan=None, linked=(), silence=True):
    if script is None:
        script = dict(title="Öykü", gesture_style=radio_physical.GESTURE_STYLE)
    rows, lines = map(list, zip(*pairs))
    voice = np.full(3*len(rows)*SR, .08, np.float32)
    for i, row in enumerate(rows):
        a = i*3*SR
        row.update(start_frame=a, end_frame=a+3*SR, line=i+1)
        if silence:
            voice[a+SR:a+2*SR] = 0
    gesture.plan(script, rows, lines, voice, radio_studio.find_speech_valleys, plan or {}, linked)
    return rows, voice


def render(rows, voice):
    events = []
    mix = np.zeros((len(voice)+SR, 2), np.float32)
    for r in rows:
        radio_foley.mix_details(mix, voice, r, r["space"], SR, events)
    return mix, events


class GestureTests(unittest.TestCase):
    def test_invitation_is_silent_then_the_other_actor_sits(self):
        rows, voice = stage(turn(name="Deniz", _seat=-.23),
                            turn("Otursana. Ne olur otur.", direction="Koltuğa otur."),
                            turn("Karşıma oturdu. Ne diyecektim?", mode="narration"))
        mix, events = render(rows, voice)
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual((event["actor"], event["line"], event["gesture"]), ("Deniz", 3, "sit"))
        self.assertEqual(event["pan"], [-.23, -.23])
        self.assertGreater(mix[:, 0].std(), mix[:, 1].std())
        self.assertFalse(mix[:7*SR].any())

    def test_gesture_is_placed_on_the_spoken_verb_and_stays_out_of_next_line(self):
        row = turn("Sonra yakamı kaldırıp eve yürüdüm.", mode="narration",
                   _clock=[(0, 5, 0, 3000, "word"), (6, 12, 3000, 9000, "word"),
                           (13, 21, 9000, SR, "word")])
        rows, voice = stage(row)
        mix, events = render(rows, voice)
        event, = events
        self.assertEqual((event["timing"], event["word_index"]), ("word", 3))
        self.assertEqual(event["word_end_ms"], 2000)
        self.assertAlmostEqual(event["start_ms"], 1895, delta=24)
        self.assertTrue(event["start_ms"] < event["word_end_ms"] < event["end_ms"] < 4000)
        self.assertTrue(np.isfinite(mix).all())
        self.assertIn("Giysi hareketi", "".join(radio_quality.gesture_clips(events)))
        self.assertFalse(list(radio_quality.timed_clips(events)))

    def test_staging_without_spoken_action_uses_a_real_pause(self):
        for direction, kind in [("Ceketini düzelt.", "adjust"), ("Koltuktan doğrul.", "rise"),
                                ("Koltuktan kalkarken sor.", "rise"), ("Sandalyeye usulca otur.", "sit"),
                                ("Ceketinin kollarını düzelt.", "adjust")]:
            with self.subTest(direction=direction):
                rows, voice = stage(turn(direction=direction))
                original = voice.copy()
                mix, events = render(rows, voice)
                self.assertEqual(events[0]["gesture"], kind)
                self.assertGreaterEqual(events[0]["start_ms"], 2000)
                self.assertLessEqual(events[0]["end_ms"], 3000)
                np.testing.assert_array_equal(voice, original)
                self.assertGreater(np.abs(mix).max(), .01)
                self.assertLess(np.abs(mix).max(), .16)
        rows, _ = stage(turn(direction="Ceketini düzelt."), silence=False)
        self.assertNotIn("_gesture", rows[0])

    def test_does_not_interpret_a_memory_question_negation_or_suggestion_as_action(self):
        for text in ("Dün koltuğa oturdum.", "Sanki karşıma oturdu.", "Koltuğa oturdu mu?",
                     "Ceketini düzeltmedi.", "Koltuğa oturmasını istedim.", "Karşıma otur.",
                     "Sandalyeden kalktı diye duydum.", "O koltuk üç yıldır boştu.",
                     "Koltuğa oturup hemen koltuktan kalktı.", "Sırtını doğrultmanın rahatlığı.",
                     "Koltuğa oturduğunu hayal ettim.", "Kolunu düzeltti.", "“Karşıma oturdu.”"):
            with self.subTest(text=text):
                rows, _ = stage(turn(text, mode="narration"))
                self.assertNotIn("_gesture", rows[0])

    def test_legacy_ambiguous_actions_and_explicit_effects_take_priority(self):
        for field in [dict(action_frame="reported"), dict(boundary="tahmini"), dict(_overlap=True),
                      dict(mode="inner"), dict(space="telephone"), dict(space="exterior_open"),
                      dict(during="chair_sit"), dict(after="chair"), dict(_actions=[("latch", 0, 1)]),
                      dict(_window=True), dict(_walk="wood"), dict(_directed_cues=["during"]),
                      dict(_details=[("cloth", 100)])]:
            with self.subTest(field=field):
                rows, _ = stage(turn(direction="Koltuğa otur.", **field))
                self.assertNotIn("_gesture", rows[0])
        for options in [dict(script={}), dict(plan={"effects": [{"cue": "cloth", "line": 1, "distance": "skip"}]})]:
            rows, _ = stage(turn(direction="Ceketini düzelt."), **options)
            self.assertNotIn("_details", rows[0])

    def test_actor_can_sit_again_after_standing_and_after_a_cut(self):
        rows, voice = stage(turn(direction="Koltuğa otur."), turn(direction="Sandalyeye otur.", scene=2),
                            turn(direction="Koltuktan kalk.", scene=2), turn(direction="Koltuğa otur.", scene=2),
                            turn(direction="Koltuğa otur.", scene=3), linked={2})
        _, events = render(rows, voice)
        self.assertEqual([e["line"] for e in events], [1, 3, 4, 5])
        self.assertEqual([e["gesture"] for e in events], ["sit", "rise", "sit", "sit"])

    def test_names_and_seats_do_not_leak_between_actors(self):
        rows, voice = stage(turn(name="Ece", direction="Koltuğa otur.", _seat=-.21),
                            turn(name="Murat", dialogue_contrast={"pan": .34}),
                            turn("Murat sandalyeye oturdu.", name="Ece", mode="narration"),
                            turn("Ece koltuktan kalktı.", name="Anlatıcı", mode="narration"))
        _, events = render(rows, voice)
        self.assertEqual([(e["actor"], e["pan"][0]) for e in events],
                         [("Ece", -.21), ("Murat", .34), ("Ece", -.21)])
        rows, voice = stage(turn(), turn(name="Ece"), turn(name="Murat"),
                            turn("Karşıma oturdu.", mode="narration"))
        event, = render(rows, voice)[1]
        self.assertIsNone(event["actor"])
        self.assertEqual(event["pan"], [0., 0.])

    def test_synthetic_rerenders_are_deterministic_without_mutating_library(self):
        saved = radio_foley.read_sample("cloth", 1).copy()
        for i in range(12):
            for kind in ("sit", "rise", "adjust"):
                clip = gesture._sound(kind, i, False)
                self.assertLessEqual(np.abs(clip).max(), .10001)
                self.assertLess(len(clip), SR)
                self.assertTrue(np.isfinite(clip).all())
                np.testing.assert_array_equal(clip, gesture._sound(kind, i, False))
        np.testing.assert_array_equal(saved, radio_foley.read_sample("cloth", 1))

    def test_unavailable_sound_never_fails_an_episode(self):
        with patch.object(radio_foley, "read_sample", side_effect=OSError):
            rows, _ = stage(turn(direction="Koltuktan kalk."))
            self.assertNotIn("_gesture", rows[0])
