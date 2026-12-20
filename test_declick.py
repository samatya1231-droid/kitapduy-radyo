"""Offline fixtures with known speech, air, pause and impulse positions."""

import unittest

import numpy as np

import radio_declick as dc
from radio_quality import declick_clips


MS = dc.MS


def fixture():
    t = np.arange(2000*MS)
    voice = .16*np.sin(2*np.pi*210*t/24000)
    voice[600*MS:1350*MS] = np.random.default_rng(42).normal(0, .00025, 750*MS)
    row = dict(line=4, name="<Ada>", start_frame=0, end_frame=len(t), boundary="tek",
               mode="scene", space="room")
    return np.repeat(voice[:, None], 2, axis=1), row


def tick(data, ms):
    wave = np.random.default_rng(51).normal(0, .018, 2*MS)
    data[ms*MS:(ms+2)*MS] += wave[:, None]


class DeclickTests(unittest.TestCase):
    def test_double_tick_does_not_trim_pause_or_lower_sound_between_ticks(self):
        data, row = fixture()
        row.update(listening={"kind": "hold"}, _keep_air=True)
        tick(data, 900)
        tick(data, 928)
        before = data.copy()
        change, = dc.apply(data, [row], [{}])
        self.assertEqual(change["count"], 2)
        self.assertEqual(change["at_ms"], 900)
        self.assertEqual(change["cut_db"], 16)
        for a, b in [(0, 893), (909, 921), (937, 2000)]:
            np.testing.assert_array_equal(before[a*MS:b*MS], data[a*MS:b*MS])
        for t in [900, 928]:
            span = slice(t*MS, (t+2)*MS)
            np.testing.assert_allclose(data[span], before[span]*10**(-16/20))
        self.assertFalse(dc.apply(data, [row], [{}]))

    def test_single_sample_spike_and_stereo_balance(self):
        data, row = fixture()
        data[900*MS] = [.4, .9]
        change, = dc.apply(data, [row], [{}])
        self.assertEqual(change["count"], 1)
        self.assertLess(data[900*MS, 1], .01)
        self.assertAlmostEqual(data[900*MS, 0]/data[900*MS, 1], 4/9)
        self.assertTrue(np.isfinite(data).all())

    def unchanged(self, data, row, **line):
        before = data.copy()
        self.assertEqual(dc.apply(data, [row], [line]), [])
        np.testing.assert_array_equal(before, data)

    def test_acting_and_overlaps_are_protected(self):
        data, row = fixture()
        tick(data, 904)
        for veto in (dict(boundary="tahmini"), dict(_overlap=True), dict(space="telephone"),
                     dict(mode="inner"), dict(physical_beat=True), dict(_intentional=True),
                     dict(listening={"kind": "swallow"}), dict(sound_reply=True)):
            with self.subTest(veto=veto):
                self.unchanged(data, dict(row, **veto))
        for cue in ("Söz arasında yutkun.", "İç çekerek cevap ver.", "Dudaklarını şapırdat.",
                    "Öksürerek devam et.", "Boğazını temizle.", "Kısaca nefes al."):
            self.unchanged(data, row, direction=cue)

    def test_line_edges_word_onsets_and_speech(self):
        for ms in (12, 450, 618, 1290, 1970):
            data, row = fixture()
            tick(data, ms)
            self.unchanged(data, row)
        data, row = fixture()
        data[:] = 0
        tick(data, 880)
        self.unchanged(data, row)

    def test_sibilants_air_and_soft_tones(self):
        data, row = fixture()
        rng = np.random.default_rng(9)
        data[840*MS:1040*MS, 1] = rng.normal(0, .006, 200*MS)
        tick(data, 900)
        self.unchanged(data, row)
        data, row = fixture()
        data[820*MS:856*MS] = rng.normal(0, .024, (36*MS, 1))
        data[1100*MS:1106*MS] = .025*np.sin(2*np.pi*400*np.arange(6*MS)/24000)[:, None]
        self.unchanged(data, row)

    def test_verified_absolute_clock_and_master_offsets(self):
        data, row = fixture()
        tick(data, 920)
        data = np.pad(data, ((750*MS, 0), (0, 0)))
        row.update(start_frame=750*MS, end_frame=len(data), boundary="ayrı",
                   _clock=[(0, 3, 1700*MS, 1890*MS, "word")])
        self.unchanged(data, row)
        row["_clock"] = [(0, 3, 1200*MS, 1330*MS, "word")]
        changes = dc.apply(data, [row], [{}])
        event, = dc.events(changes, 1350)
        self.assertEqual((changes[0]["at_ms"], event["at_ms"]), (1670, 3020))
        self.assertEqual(event["start_ms"], 3013)
        self.assertLess(event["end_ms"], 3035)
        card, = declick_clips([row], [event])
        self.assertIn("&lt;Ada&gt;", card)
        self.assertIn('data-start="1520" data-end="4720"', card)
        self.assertIn("00:03,020", card)
        self.assertFalse(list(declick_clips([row], [{"when": "breath"}])))


if __name__ == "__main__":
    unittest.main()
