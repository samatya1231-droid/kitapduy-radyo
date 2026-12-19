"""Directional cues must survive a stereo master and cancel in the mono fold-down."""
import unittest

import numpy as np

import radio_motion
import radio_quality
from radio_score import SR, place_source, apply_space_to_sfx
from test_motion import play


class SpatialTests(unittest.TestCase):
    def test_pan_sweep_preserves_mono_and_mirrors_the_ears(self):
        signal = np.random.default_rng(198).normal(0, .08, SR)
        pan = np.linspace(-.66, .66, SR)
        stereo = place_source(signal, pan)
        classic = place_source(signal, pan, directional=False)
        self.assertEqual(stereo.shape, (SR, 2))
        np.testing.assert_allclose(stereo.mean(1), classic.mean(1), atol=1e-12)
        np.testing.assert_allclose(stereo[:, ::-1], place_source(signal, -pan), atol=1e-12)
        np.testing.assert_array_equal(place_source(signal, 0)[:, 1], signal)
        np.testing.assert_array_equal(place_source(signal[:8], .2), place_source(signal[:8], .2, directional=False))
        with self.assertRaises(ValueError):
            place_source(signal, pan[:-1])

    def test_low_mid_arrives_earlier_and_treble_is_clearer_on_near_side(self):
        t = np.arange(SR)/SR
        signal = np.sin(2*np.pi*400*t) + .20*np.cos(2*np.pi*4700*t)
        stereo = place_source(signal, .40)
        freq = np.fft.rfft(stereo, axis=0)
        phase = np.angle(freq[400,1] / freq[400,0])
        lag_us = phase / (2*np.pi*400) * 1e6
        self.assertTrue(90 < lag_us < 200, lag_us)
        self.assertGreater(abs(freq[4700,1]/freq[4700,0]), abs(freq[400,1]/freq[400,0]))
        self.assertGreater(np.corrcoef(stereo.T)[0,1], .87)

    def test_steps_cross_the_listener_with_a_reverb_tail(self):
        take = np.random.default_rng(98).normal(0, .1, SR).astype(np.float32)
        route = np.linspace(-.48, .48, SR)
        sound = apply_space_to_sfx(take, "stone_corridor", route)
        self.assertGreater(len(sound), len(take))
        self.assertTrue(np.isfinite(sound).all())
        self.assertGreater(sound[:4000,0].std(), sound[:4000,1].std())
        self.assertLess(sound[-4800:-2600,0].std(), sound[-4800:-2600,1].std())
        np.testing.assert_array_equal(apply_space_to_sfx(take,"none",.26),
                                      place_source(take,.26,directional=False).astype(np.float32))

    def test_receding_steps_pick_up_at_rendered_endpoint_for_shared_take(self):
        rows, _, _ = play([dict(name="Ece"), dict(name="Ada", movement="to_door"),
                           dict(name="Ada", movement="away", boundary="tahmini"),
                           dict(name="Ece", after="running")])
        final_pan = radio_motion.event(rows[2], 0)["pan"][-1]
        self.assertAlmostEqual(rows[3]["_run_pan"], final_pan, places=3)
        self.assertLess(final_pan, rows[2]["motion"]["target"][0])

    def test_listen_button_uses_master_clock_and_follows_steps_not_next_scene(self):
        rows = [dict(line=1, name="A<B", scene=1, radio_start_ms=8100, radio_end_ms=10200),
                dict(line=2, name="C", scene=1, radio_start_ms=10480, radio_end_ms=12700)]
        events = [dict(line=1, when="movement", movement="away", start_ms=9400, end_ms=9980),
                  dict(line=2, when="during", cue="hurry", start_ms=12680, end_ms=14000)]
        html = "".join(radio_quality.movement_clips(rows, events))
        self.assertIn("A&lt;B", html)
        self.assertIn('data-start="7920" data-end="14120"', html)
        rows[1]["scene"] = 2
        self.assertIn('data-end="10380"', "".join(radio_quality.movement_clips(rows, events)))
        self.assertEqual(list(radio_quality.movement_clips(rows, [])), [])
