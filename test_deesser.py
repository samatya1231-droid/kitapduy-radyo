"""Repeatable, offline sibilance checks without using actor recordings."""

import unittest

import numpy as np

from radio_deesser import DeEsser, MS, SR
from radio_quality import cleanup_clips
import radio_tone


def fixture(low=6500, high=9200, rms=.15, duration=120):
    t = np.arange(SR)/SR
    voice = .135*np.sin(2*np.pi*200*t)+.05*np.sin(2*np.pi*1200*t)
    n = duration*MS
    f = np.fft.rfftfreq(n, 1/SR)
    raw = np.random.default_rng(91).normal(size=n)
    hiss = np.fft.irfft(np.fft.rfft(raw)*((low <= f) & (f <= high)))
    hiss *= rms/np.std(hiss)
    voice[400*MS:400*MS+n] += hiss
    return voice


def row(**options):
    values = dict(line=1, group=1, name="<İz>", mode="scene", start_frame=0,
                  end_frame=SR, boundary="tek", space="wood_room", measure=None, words=3)
    return {**values, **options}


def effect(text="Sesini duyuyorum."):
    return DeEsser([dict(text=text)])


class DeEsserTests(unittest.TestCase):
    def test_shelf_reduces_hiss_but_keeps_vowels_and_voiced_z(self):
        for letter, lo, hi, expected, limit in (("Ş", 3400, 4800, 2800, 3),
                                                ("s", 6800, 9000, 4400, 4),
                                                ("Z", 5900, 8700, 4400, 4)):
            with self.subTest(letter=letter):
                x = fixture(lo, hi)
                source = x.copy()
                fx = effect(letter)
                y = fx.process(x, row())
                edit, = fx.edits
                self.assertEqual(edit["shelf_hz"], expected)
                self.assertLessEqual(edit["cut_db"], limit)
                self.assertEqual(y.shape, x.shape)
                np.testing.assert_array_equal(x, source)
                np.testing.assert_array_equal(x[:380*MS], y[:380*MS])
                np.testing.assert_array_equal(x[540*MS:], y[540*MS:])
                spectra = abs(np.fft.rfft([x, y]))
                level = 10*np.log10((spectra[1, lo:hi]**2).sum()/(spectra[0, lo:hi]**2).sum())
                self.assertTrue(-limit-.01 < level < -1, level)
                np.testing.assert_allclose(spectra[0, [200, 1200]], spectra[1, [200, 1200]], rtol=1e-6)

    def test_reference_follows_speaker_level(self):
        x = fixture()
        y = effect().process(x, row())
        quiet = effect().process(.3*x, row(boundary="ayrı", mode="narration"))
        self.assertFalse(np.array_equal(x, y))
        np.testing.assert_allclose(.3*y, quiet, atol=1e-10)

    def test_no_normal_fricatives_air_clicks_tones_or_background(self):
        tone = fixture()
        tone[400*MS:520*MS] = .23*np.sin(2*np.pi*7000*np.arange(120*MS)/SR)
        air = fixture(500, 9500, .015, 200)
        unvoiced = fixture()
        unvoiced[:400*MS] = unvoiced[520*MS:] = 0
        for sound in (fixture(rms=.035), fixture(duration=12), fixture(duration=400),
                      tone, air, unvoiced, np.zeros(SR), fixture()[:MS*180]):
            fx = effect()
            self.assertIs(sound, fx.process(sound, row()))
            self.assertEqual(fx.edits, [])

    def test_preserve_ambiguous_and_intentional_performances(self):
        x = fixture()
        for veto in (dict(boundary="tahmini"), dict(_overlap=True), dict(_intentional=True),
                     dict(sound_reply=True), dict(physical_beat=True), dict(ambient_voice=True),
                     dict(space="telephone")):
            self.assertIs(x, effect().process(x, row(**veto)))
        self.assertIs(x, effect("Ece, kapıyı aç.").process(x, row()))

    def test_word_clock_veto_uses_edited_absolute_position(self):
        x = fixture()
        fx = effect("Kapı şimdi")
        marks = [(0, 4, SR, SR+600*MS, "word"), (5, 10, SR+620*MS, 2*SR, "word")]
        turn = row(start_frame=SR, end_frame=2*SR, _clock=marks)
        self.assertIs(fx.process(x, turn), x)
        fx = effect("Şimdi kapı")
        fx.process(x, turn)
        event, = fx.events(1350)
        self.assertTrue(2750 <= event["at_ms"] <= 2870)
        self.assertEqual(event["start_ms"]-fx.edits[0]["start_ms"], 1350)
        self.assertEqual(event["end_ms"]-fx.edits[0]["end_ms"], 1350)
        clip, = cleanup_clips([turn], [event, {"when": "declick"}], "deesser")
        self.assertIn("&lt;İz&gt;", clip)
        self.assertIn("Ünsüzü dinle", clip)
        self.assertIn(f'data-start="{event["at_ms"]-1500}"', clip)

    def test_room_processing_is_opt_in_and_skips_composite_audio(self):
        raw = np.repeat(fixture()[:, None], 2, axis=1)
        for dry in (True, False):
            with self.subTest(dry=dry):
                fx = effect()
                old, new = raw.copy(), raw.copy()
                radio_tone.direct(old, [row()], {}, dry=dry)
                radio_tone.direct(new, [row()], {}, dry=dry, deesser=fx)
                self.assertEqual(bool(fx.edits), dry)
                self.assertEqual(np.array_equal(old, new), not dry)

    def test_review_avoids_replaying_neighbouring_consonants(self):
        edits = [dict(when="deesser", line=1, cut_db=cut, at_ms=at)
                 for cut, at in [(1.3, 500), (3.6, 810), (2.5, 2900)]]
        first, second = cleanup_clips([row()], edits, "deesser")
        self.assertIn("3,6 dB", first)
        self.assertIn("2,5 dB", second)


if __name__ == "__main__":
    unittest.main()
