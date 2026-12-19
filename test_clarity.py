import unittest
from unittest.mock import patch

import numpy as np

import radio_clarity
import radio_quality
from radio_score import SR
from radio_studio import score


def tone(hz, seconds=1, level=.06):
    return level * np.sin(2 * np.pi * hz * np.arange(round(seconds * SR)) / SR)


def place(x):
    return np.column_stack((x, .45*x)).astype(np.float32)


class ClarityTests(unittest.TestCase):
    def test_only_competing_band_moves_and_stereo_is_linked(self):
        voice = tone(2300)
        bus = place(tone(2300) + tone(110) + tone(5800))
        source = bus.copy()
        event = dict(when="during", cue="newsprint", start_ms=0, end_ms=1000)
        radio_clarity.protect(bus, voice, 0, [event])
        def amplitude(x, hz):
            return abs(np.fft.rfft(x[SR//4:3*SR//4, 0])[hz//2])
        for hz in (110, 5800):
            self.assertAlmostEqual(amplitude(bus, hz)/amplitude(source, hz), 1, delta=.003)
        self.assertAlmostEqual(20*np.log10(amplitude(bus,2300)/amplitude(source,2300)), -5.5, delta=.04)
        self.assertEqual(event["clarity"]["band"], "presence")
        np.testing.assert_allclose(bus[:, 1], .45*bus[:, 0], atol=3e-8)

    def test_quiet_consonants_trigger_but_noncompeting_sound_and_pauses_do_not(self):
        guide = tone(5000, 2, level=.008)
        guide[:SR//2] = 0
        guide[SR:] = 0
        bus = place(tone(5100, 2))
        original = bus.copy()
        radio_clarity.protect(bus, guide, 0, [])
        self.assertLess(bus[15500:19500].std(), .65*original[15500:19500].std())
        np.testing.assert_array_equal(bus[:10000], original[:10000])
        np.testing.assert_array_equal(bus[SR+3000:], original[SR+3000:])
        for v in (np.zeros(2*SR), tone(620, 2), tone(5200, 2, level=.00015)):
            bus = original.copy()
            radio_clarity.protect(bus, v, 0, [])
            np.testing.assert_array_equal(bus, original)

    def test_no_gain_pumping_at_processing_seam_or_silence_before_hit(self):
        guide = tone(1800, 4.013)
        guide[2*SR-20:2*SR+330] = 0
        bus = place(tone(1800, 4.013))
        bus[:SR] = 0
        longer = bus.copy()
        radio_clarity.protect(bus, guide, 0, [])
        with patch.object(radio_clarity, "_BLOCK", 600):
            radio_clarity.protect(longer, guide, 0, [])
        np.testing.assert_allclose(bus, longer, atol=1e-7)
        self.assertFalse(np.any(bus[:SR]))
        self.assertTrue(np.isfinite(bus).all())

    def test_opening_cue_uses_real_clock_including_lead_and_leaves_voices_intact(self):
        guide = tone(2250, 2)
        speech = place(guide)
        clean = speech.copy()
        hit = place(tone(2300, .3))
        rows = [dict(line=1, name="Oyuncu", scene=1, before="paper", _pre_fx=(SR//2, hit),
                     start_ms=520, end_ms=1750, mode="scene")]
        result, _, events = score(speech, rows, "kapali", "deneme", 0, voice_mono=guide)
        np.testing.assert_array_equal(speech, clean)
        np.testing.assert_array_equal(result[:SR//2], clean[:SR//2])
        np.testing.assert_array_equal(result[SR:], clean[SR:])
        self.assertLess((result-clean)[SR//2:SR//2+len(hit)].std(), .66*hit.std())
        self.assertEqual(events[0]["start_ms"], 500)
        self.assertIn("clarity", events[0])
        lead = round(1.35 * SR)
        padded = np.pad(hit, ((lead, 0), (0, 0)), constant_values=.022)
        event = dict(after="keys", start_ms=1350, end_ms=1650)
        radio_clarity.protect(padded, guide, lead, [event])
        self.assertTrue(np.all(padded[:lead] == np.float32(.022)))
        self.assertTrue(1350 <= event["clarity"]["at_ms"] < 1650)

    def test_clip_is_assigned_to_the_person_speaking_over_the_tail(self):
        rows = [dict(line=1, name="A", radio_start_ms=100, radio_end_ms=1400),
                dict(line=2, name="B<C", radio_start_ms=1610, radio_end_ms=4500)]
        mark = dict(at_ms=1740, band="body", cut_db=2.1)
        event = dict(line=1, after="door_close", clarity=mark)
        clips = list(radio_quality.clarity_clips(rows, [event, event], {}))
        self.assertEqual(len(clips), 1)
        self.assertIn("B&lt;C", clips[0])
        self.assertIn('data-start="1430" data-end="4500"', clips[0])
        self.assertEqual(list(radio_quality.clarity_clips(rows, [], {})), [])
