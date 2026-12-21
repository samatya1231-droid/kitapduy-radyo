"""Offline P/B tests. The clean voice and injected air pulse are independently known."""

import unittest

import numpy as np

import radio_declick
import radio_deplosive as dp
from radio_deplosive import MS, SR
from radio_quality import cleanup_clips


def voice(hz=120):
    t = np.arange(SR)/SR
    x = .13*np.sin(2*np.pi*hz*t) + .07*np.sin(2*np.pi*hz*3*t)
    x[300*MS:490*MS] = 0.
    return x


def add_blast(x, at=468, amp=.34):
    t = np.arange(90*MS)/SR
    pop = np.sin(2*np.pi*(32+110*t)*t) + .4*np.sin(2*np.pi*61*t)
    pop *= (1-np.exp(-t/.005))*np.exp(-t/.027)
    x[at*MS:at*MS+len(t)] += amp*pop/max(abs(pop))
    return x


def row(**options):
    values = dict(start_frame=0, end_frame=SR, line=1, name="<Ada>", mode="scene",
                  boundary="tek", space="room")
    return {**values, **options}


def process(x, text="Bir kapı.", **options):
    data = np.stack([x, x], axis=1)
    edits = dp.apply(data, [row(**options)], [dict(text=text)])
    np.testing.assert_array_equal(data[:, 0], data[:, 1])
    return data[:, 0], edits


class DePlosiveTests(unittest.TestCase):
    def unchanged(self, x, **options):
        y, edits = process(x, **options)
        self.assertFalse(edits)
        np.testing.assert_array_equal(x, y)

    def test_only_the_low_burst_changes_and_no_new_peak(self):
        for hz, word in [(120, "Baba"), (212, "Peki")]:
            with self.subTest(hz=hz):
                clean = voice(hz)
                t = np.arange(28*MS)/SR
                clean[481*MS:509*MS] += .08*np.sin(2*np.pi*2800*t)*np.hanning(len(t))
                x = add_blast(clean.copy())
                y, edits = process(x, text=word, measure={"pitch": hz})
                edit, = edits
                self.assertLessEqual(edit["cut_db"], 10.)
                self.assertTrue(460 <= edit["at_ms"] <= 510)
                self.assertLess(np.linalg.norm(y-clean), np.linalg.norm(x-clean)*.55)
                self.assertLessEqual(abs(y).max(), abs(x).max())
                self.assertEqual(len(x), len(y))
                a, b = edit["start_ms"]*MS, edit["end_ms"]*MS
                np.testing.assert_array_equal(x[:a+1], y[:a+1])
                np.testing.assert_array_equal(x[b-1:], y[b-1:])
                before, after = np.fft.rfft([x, y])[:, 2800]
                self.assertLess(abs(before-after)/abs(before), .001)

    def test_clean_deep_voices_hum_and_short_clicks(self):
        for hz in (72, 82, 100, 135, 220):
            self.unchanged(voice(hz), measure={"pitch": hz})
        x = voice()
        x[470*MS] = .65
        self.unchanged(x)
        self.unchanged(voice()+.2*np.sin(2*np.pi*50*np.arange(SR)/SR))
        self.unchanged(add_blast(voice(), amp=.02))
        self.unchanged(add_blast(np.zeros(SR)))
        self.unchanged(np.zeros(210*MS))

    def test_speech_must_follow_the_burst(self):
        x = add_blast(voice())
        x[360*MS:900*MS] = 0
        self.unchanged(add_blast(x, 420))

    def test_no_processing_on_deliberate_or_ambiguous_sounds(self):
        x = add_blast(voice())
        for veto in (dict(mode="scene", boundary="tahmini"), dict(_overlap=True),
                     dict(physical_beat=True), dict(sound_reply=True), dict(space="telephone"),
                     dict(_intentional=True), dict(ambient_voice=True), dict(measure={"pitch": 62}),
                     dict(text="Hemen gel.")):
            with self.subTest(veto=veto):
                self.unchanged(x, **veto)
        stereo = np.column_stack([x, x*.9])
        before = stereo.copy()
        self.assertFalse(dp.apply(stereo, [row()], [{"text": "Peki."}]))
        np.testing.assert_array_equal(stereo, before)

    def test_verified_word_and_master_clock(self):
        x = np.r_[np.zeros(SR), add_blast(voice())]
        opts = dict(start_frame=SR, end_frame=2*SR, boundary="ayrı", mode="narration",
                    _clock=[(0, 3, SR, SR+270*MS, "word"), (4, 7, SR+430*MS, 2*SR, "word")])
        self.unchanged(x, text="Bir oda.", **opts)
        _, edits = process(x, text="Gel bak.", **opts)
        event, = radio_declick.events(edits, 1350)
        for key in ("at_ms", "start_ms", "end_ms"):
            self.assertEqual(event[key], edits[0][key]+1350)
        self.assertTrue(2810 <= event["at_ms"] <= 2860)
        card, = cleanup_clips([row()], [event, {"when": "breath"}], "deplosive")
        self.assertIn("&lt;Ada&gt;", card)
        self.assertIn("Bas düzeltmesini dinle", card)
        self.assertIn(f'data-start="{event["at_ms"]-1500}"', card)


if __name__ == "__main__":
    unittest.main()
