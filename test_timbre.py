"""Character continuity without external voices, models, or API calls."""
import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
from pathlib import Path
import json

import radio_timbre as tone
import radio_tone
from radio_voice import profile, VoiceCoach
from test_voice import episode, line, voice
import numpy as np
from radio_score import SR
from radio_listen import analyze
from radio_timbre import align, register_shift
from radio_tone import shift_pitch
from radio_voice import difference


def sound(f, tilt=0):
    t = np.arange(SR*3)/SR
    rng = np.random.default_rng(24)
    x = sum(np.sin(2*np.pi*f*i*t + rng.uniform(-np.pi,np.pi))*
            (i/8)**tilt/i for i in range(1, 35))
    return x*.18/np.max(np.abs(x))


class CharacterSound(unittest.TestCase):
    def setUp(self):
        self.key = ("Ece", "scene")
        self.ref = analyze(sound(125), 7)
        self.refs = {self.key: self.ref}
        self.src = sound(125, .35)
        self.row = dict(line=4, name="Ece", mode="scene", words=7, boundary="tek", group=1,
                        start_frame=0, end_frame=len(self.src), start_ms=0, end_ms=3000)

    def test_conflicting_anchors_wait_for_agreement(self):
        outlier = analyze(sound(219), 7)
        second = analyze(sound(127), 7)
        self.assertIsNone(profile([outlier, self.ref]))
        self.assertIsNone(profile([outlier, self.ref]*2))
        for samples in ([outlier, self.ref, second], [self.ref, second, outlier]):
            ref = profile(samples)
            self.assertEqual(ref["samples"], 2)
            self.assertLess(abs(ref["pitch"]-126), .5)

    def test_unstable_reference_never_stored(self):
        with TemporaryDirectory() as tmp:
            coach = VoiceCoach(episode(1), Path(tmp))
            coach.learn(voice(122), [line()])
            coach.learn(voice(200), [line()])
            coach.learn(voice(124), [dict(line(), emotion="fear")])
            store = Mock()
            coach.persist(store)
            store.load.assert_not_called()
            coach.learn(voice(124), [line()])
            self.assertEqual(coach.reference(("Deniz", "scene"))["samples"], 2)

    def test_recheck_after_eq_without_pitch_correction(self):
        out, change = align(self.src, self.row, self.refs, shift_pitch)
        self.assertTrue(change["verified"])
        self.assertEqual(change["semitones"], 0)
        self.assertEqual(out.shape, self.src.shape)
        self.assertAlmostEqual(out.std(), self.src.std(), places=5)
        c1 = difference(self.ref, analyze(self.src, 7))[1]
        c2 = difference(self.ref, analyze(out, 7))[1]
        self.assertLess(c2, .8*c1)

    def test_skip_nonimprovements_and_wrong_roles(self):
        for row in (dict(self.row, mode="inner"), dict(self.row, words=2), dict(self.row, name="Deniz"),
                    dict(self.row, _overlap=True)):
            self.assertIs(align(self.src, row, self.refs, shift_pitch)[0], self.src)
        for bad in (self.src, self.src*3, self.src*np.nan, sound(135, .55)):
            with patch.object(tone, "equalize", return_value=bad):
                out, change = align(self.src, self.row, self.refs, shift_pitch)
            self.assertIs(out, self.src)
            self.assertIsNone(change)

    def test_expression_and_pitch_only_changes_are_not_flattened(self):
        self.assertEqual(register_shift(dict(self.ref, pitch=146, thirds=[145]*3), self.ref), 0.)
        src = sound(143, .35)
        m = analyze(src, 7, contour=True)
        self.assertLess(register_shift(m, self.ref), 0.)
        self.assertEqual(register_shift(dict(m, thirds=[119, 143, 164]), self.ref), 0.)
        for kwargs in (dict(acting=dict(stage="peak")), dict(acting=dict(emotion="anger")),
                       dict(response="admit"), dict(handoff="echo")):
            forbidden = Mock(side_effect=AssertionError)
            out, change = align(src, dict(self.row, **kwargs), self.refs, forbidden)
            self.assertTrue(change["protected"])
            self.assertLessEqual(max(map(abs, change["eq_db"])), .95)
            self.assertEqual(analyze(out, 7)["pitch"], m["pitch"])

    def test_bad_pitch_resynthesis_falls_back_to_eq(self):
        src = sound(143, .35)
        for bad in (None, src[:-1], np.zeros_like(src), src*np.nan, sound(113, .15)):
            out, change = align(src, self.row, self.refs, lambda *_:bad)
            self.assertEqual(change["semitones"], 0.)
            self.assertEqual(len(out), len(src))
            self.assertEqual(analyze(out, 7)["pitch"], analyze(src, 7)["pitch"])

    def test_high_opening_leaves_the_rest_of_the_narration_untouched(self):
        src = np.r_[sound(162, .28), np.zeros(SR//2), sound(125), sound(125)]
        ref = dict(self.ref, samples=3)
        # A known pitch move avoids depending on Praat for this test.
        def resynthesize(signal, step):
            return np.r_[sound(162*2**(step/12), .28), np.zeros(len(signal)-3*SR)]

        trial, step = tone.settle_opening(src, ref, resynthesize)
        self.assertTrue(-.9 <= step < 0)
        self.assertTrue(3*SR < len(trial) < 3.5*SR)
        np.testing.assert_array_equal(trial[-100:], src[len(trial)-100:len(trial)])
        self.assertIsNone(tone.settle_opening(src, ref, lambda segment, _: segment))
        self.assertIsNone(tone.settle_opening(src, self.ref, resynthesize))
        for unsafe in (np.tile(sound(162), 4),
                       np.r_[src[:int(3.5*SR)], sound(161), sound(162)]):
            self.assertIsNone(tone.settle_opening(unsafe, ref, Mock(side_effect=AssertionError)))

    def test_joint_take_needs_both_actors_and_clear_match(self):
        row = dict(self.row, boundary="tahmini", measure=analyze(self.src, 7))
        a = ("Deniz", "scene")
        for refs in (self.refs, {**self.refs, a:self.ref}):
            self.assertIsNone(align(self.src, row, refs, shift_pitch)[1])
        refs = {**self.refs, a:analyze(sound(220), 7)}
        out, change = align(self.src, row, refs, Mock(side_effect=AssertionError))
        edge = int(SR*.24)
        np.testing.assert_array_equal(out[:edge], self.src[:edge])
        np.testing.assert_array_equal(out[-edge:], self.src[-edge:])
        self.assertTrue(change["interior"])
        self.assertLessEqual(max(map(abs, change["eq_db"])), .65)
        event, = tone.events([dict(row, correction=change)], 1350)
        self.assertEqual(event["start_ms"], 1590)
        self.assertEqual(event["end_ms"], 4110)
        json.dumps(event)
        self.assertNotIn("eq_db", event)
        self.assertNotIn("name", event)
        # An unrelated third character must not stand in for the partner.
        stereo = np.column_stack([self.src, self.src])
        radio_tone.direct(stereo, [row], refs, dry=True)
        self.assertNotIn("correction", row)
