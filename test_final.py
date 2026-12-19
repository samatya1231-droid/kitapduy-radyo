import json
import unittest
from copy import deepcopy
from html.parser import HTMLParser

import numpy as np

from radio_final import FinalCheck
from radio_quality import final_clips
from radio_score import SR

MS = SR // 1000


def row(n=1, **kwargs):
    a = (n-1)*2
    return dict(dict(line=n, name="Deniz", mode="scene", boundary="tek", group=n,
                     start_frame=a*SR, end_frame=(a+2)*SR,
                     radio_start_ms=a*1000+1350, radio_end_ms=a*1000+3350), **kwargs)


def tone(hz=750, length=2):
    return np.sin(np.arange(SR*length)*hz*2*np.pi/SR).astype(np.float32)*.12


def stereo(signal):
    return np.column_stack((signal, signal))


def copy_with_lead(signal):
    return stereo(np.pad(signal, (1350*MS, 0)))


def read(rows=None, dry=None, fx=None):
    rows = rows or [row()]
    if dry is None:
        dry = np.tile(np.pad(tone()[1200:-1200],1200),len(rows))
    check = FinalCheck()
    check.dialogue(stereo(dry))
    if fx is not None:
        check.effects(fx)
    return check.finish(copy_with_lead(dry+(fx.mean(axis=1) if fx is not None else 0)),
                        rows, 1350, dry)


class ListenerTests(unittest.TestCase):
    def test_real_level_jump_but_not_single_click_or_regular_emphasis_after_a_pause(self):
        signal = tone(length=6)
        signal[SR*3:SR*4] = 0
        signal[4*SR:4*SR+2400] *= 3.5
        signal[2*SR] = .95
        clean = FinalCheck().finish(stereo(signal), [], 0, None)
        self.assertEqual(clean["findings"], [])
        signal[5*SR:5*SR+9600] *= 6
        result = FinalCheck().finish(stereo(signal), [], 0, None)
        self.assertFalse(result["isolated"])
        jump, = result["findings"]
        self.assertEqual(jump["kind"], "jump")
        self.assertTrue(5000 <= jump["at_ms"] < 5400)
        self.assertGreater(jump["rise_db"], 10)

    def test_hot_edges_require_known_unshared_boundaries(self):
        source = tone()
        original = source.copy()
        result = read(dry=source)
        self.assertEqual([(x["kind"], x["at_ms"]) for x in result["findings"]],
                         [("head", 1350), ("tail", 3350)])
        np.testing.assert_array_equal(source, original)
        for attrs in [dict(boundary="tahmini"), dict(_overlap=True)]:
            self.assertFalse(read([row(**attrs)], source)["findings"])
        source[:600] = 0
        source[-600:] = 0
        self.assertFalse(read(dry=source)["findings"])

    def test_encoded_gap_vs_source_and_natural_pause_with_non_grid_lead(self):
        dry = np.pad(tone()[1200:-1200],1200)
        dry[600*MS:800*MS] = 0
        mp3 = copy_with_lead(dry)
        mp3[2350*MS:2470*MS] = 0
        once, = FinalCheck().finish(mp3, [row()], 1350, dry)["findings"]
        self.assertEqual(once, dict(kind="dropout", at_ms=2350, line=1, length_ms=120))
        result = FinalCheck().finish(mp3[:2800*MS], [row()], 1350, dry)
        self.assertEqual(result["findings"][-1]["kind"], "truncated")
        self.assertEqual(result["findings"][-1]["at_ms"], 2800)

    def test_only_sustained_competing_energy_in_the_same_band_is_flagged(self):
        for hz, frames, scale, warn in [(800, 240, 1, True), (800, 240, .2, False),
                                        (800, 60, 1, False), (140, 360, 1, False),
                                        (2900, 240, 1, False)]:
            with self.subTest(hz=hz, frames=frames, scale=scale):
                fx = np.zeros((SR*2, 2), np.float32)
                # Opposite polarity in the two channels must not hide the effect.
                fx[SR:SR+frames*MS] = tone(hz)[:frames*MS,None] * [scale,-scale]
                before = fx.copy()
                result = read(fx=fx)
                np.testing.assert_array_equal(before, fx)
                if warn:
                    self.assertEqual(result["findings"], [dict(kind="mask", line=1,
                                     at_ms=2470, length_ms=240)])
                else:
                    self.assertFalse(result["findings"])

    def test_timbre_change_needs_independent_same_role_baseline_and_pitch(self):
        def take(n, pitch, color, **kwargs):
            return row(n, _final_voice=dict(pitch=pitch, color=[color]*6), **kwargs)
        def cast():
            return [take(1,120,0),take(2,121,.1)]
        rows = cast()+[take(3,159,5)]
        result = read(rows)
        self.assertNotIn("_final_voice", json.dumps(rows))
        self.assertNotIn("color", json.dumps(result))
        hit, = result["findings"]
        self.assertEqual((hit["kind"], hit["line"], hit["at_ms"]), ("voice",3,5350))
        self.assertIn(hit["reference"], (1,2))
        for props in [dict(mode="narration"),dict(name="Onur"),dict(_intentional=True),
                      dict(acting=dict(stage="peak")),dict(_overlap=True),dict(boundary="tahmini"),
                      dict(space="telephone")]:
            self.assertFalse(read(cast()+[take(3,159,5,**props)])["findings"])
        self.assertFalse(read(cast()+[take(3,159,.2)])["findings"])
        self.assertFalse(read([take(1,120,0),take(2,120,0,group=1),take(3,159,5)])["findings"])

    def test_preview_buttons_use_final_clock_and_never_include_private_content(self):
        class Clips(HTMLParser):
            def handle_starttag(self, tag, attrs):
                data = dict(attrs)
                if tag == "button" and "data-start" in data:
                    spans.append((int(data["data-start"]),int(data["data-end"])))

        spans = []
        rows = [row(name="<script>undesired</script>")]
        result = read(deepcopy(rows), tone())
        report = dict(master=dict(LUFS=-16, dBTP=-2), final_check=result)
        html = final_clips(rows, report, {})
        self.assertNotIn("undesired", html)
        self.assertIn("İşaretleri sırayla dinle", html)
        Clips().feed(html)
        self.assertEqual(len(spans),3)
        for start, end in spans:
            self.assertTrue(0 <= start < end <= 3350)
        self.assertEqual(spans[1][1], 3350)
        report["final_check"] = FinalCheck().finish(stereo(tone()), [], 0, None)
        self.assertIn("Ayrı konuşma kanalı yok", final_clips([], report, {}))

    def test_no_warnings_from_short_stubs_or_digital_silence(self):
        for n in [0, 1, SR//100, 2*SR+3]:
            x = np.zeros(n, np.float32)
            self.assertFalse(FinalCheck().finish(stereo(x),[],0,None)["findings"])
