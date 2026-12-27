"""Distance, orientation and doorway timing on the dry studio track."""

from copy import deepcopy
import unittest

import numpy as np

import radio_distance as distance
import radio_motion as motion
import radio_soundscape
import radio_tone
from radio_studio import SR, find_speech_valleys
from test_distance import mix
from test_facing import line, pair, play, stage
from test_radio_actions import setup
from test_stage_movement import prepare


def active(script):
    script["spatial_style"] = distance.SPATIAL_STYLE
    return prepare(script)


def doorway(kind, opens, hinge):
    cue = "door_open" if opens else "door_close"
    s = active(pair("Seslen.", movement=kind, during=cue))
    s["scenes"][0]["adjoining_space"] = "stone_corridor"
    s["environment_style"] = radio_soundscape.ENVIRONMENT_STYLE
    rows, _, voice = setup(["Gel.", "Peki."], seconds=6, space="wood_room", boundary="tek")
    for row, t in zip(rows, s["scenes"][0]["lines"], strict=True):
        row.update(name=t["character"], during=t.get("during", "none"))
    rows[0]["_during_frame"] = round(hinge*SR)
    distance.stage(s, rows, voice, find_speech_valleys, set())
    return rows[0]


class PerspectiveTests(unittest.TestCase):
    def test_real_walk_finishes_inside_long_speech_and_keeps_the_mark(self):
        durations = []
        for note in ("Hızla yürü.", "Yürü.", "Ağır ağır yürü."):
            s = active(play(line("A", "Oraya gidiyorum.", direction=note, movement="away"),
                            line("B", "Peki."), line("A", "İşte burası.")))
            a, b, c = stage(s, duration=10)
            m = a["motion"]
            durations.append(m["end"]-m["start"])
            self.assertTrue(a.get("_stride"))
            self.assertNotIn("motion", b)
            self.assertEqual(m["target"], c["motion"]["origin"])
            self.assertLess(m["end"], 6*SR)
            at_rest = motion.curve(a, np.array([m["end"], 9*SR]))
            for part in at_rest:
                self.assertEqual(part[0], part[1])
            event = motion.event(a, SR)
            self.assertEqual(event["end_ms"], round((m["end"]+SR)*1000/SR))
        self.assertLess(durations[0], durations[1])
        self.assertLess(durations[1], durations[2])

    def test_last_word_and_single_step_never_create_an_early_walk(self):
        a, _ = stage(active(pair("Son sözde uzaklaş.", movement="away")), duration=9)
        self.assertGreater(a["motion"]["start"], 5*SR)
        a, _ = stage(active(pair("Bir adım yaklaş.", movement="approach")), duration=8)
        self.assertLessEqual(a["motion"]["end"]-a["motion"]["start"], 1.06*SR)
        self.assertFalse(a.get("_walk"))

    def test_late_opening_earlier_closing_and_reflections_share_one_clock(self):
        for kind in ("enter_room", "leave_room"):
            for opens, hinge in [(True, 4.25), (False, 1.75)]:
                r = doorway(kind, opens, hinge)
                m = r["motion"]
                self.assertEqual(m["door_frame"], round(SR*hinge))
                self.assertGreater(m["end"], m["start"])
                if opens:
                    self.assertGreaterEqual(m["start"], m["door_frame"])
                else:
                    self.assertLessEqual(m["end"], m["door_frame"])
                t = np.arange(6*SR)
                depth = motion.curve(r, t)[1]
                self.assertLess(np.max(abs(np.diff(depth))), .001)
                np.testing.assert_allclose(depth[:m["start"]], m["origin"][1])
                np.testing.assert_allclose(depth[m["end"]:], m["target"][1])
                (room, here), (other, there) = radio_tone._room_sends(np.ones(len(t)), "wood_room", m, t)
                self.assertEqual((room, other), ("wood_room", "stone_corridor"))
                np.testing.assert_allclose(here+there, 1.)
                self.assertEqual((there[0], there[-1]), (1., 0.) if kind == "enter_room" else (0., 1.))

    def test_hinge_at_cut_never_sweeps_across_the_last_syllable(self):
        for opens, hinge in [(True, 5.95), (False, .04)]:
            row = doorway("enter_room", opens, hinge)
            t = np.arange(6*SR)
            m = row["motion"]
            self.assertTrue(0 <= m["start"] <= m["end"] <= 6*SR)
            self.assertEqual(np.ptp(motion.curve(row, t)[1]), 0.)
            np.testing.assert_allclose(motion.room_fraction(m, t), float(opens))

    def test_head_can_turn_but_must_not_swap_sides_or_move_the_feet(self):
        for cue in ("Başını Can'a çevir.", "Pencereye bak.", "Arkanı dön."):
            r = stage(active(pair(cue)))[0]
            frames = np.arange(3*SR)
            feet = motion.curve(r, frames)
            voice = motion.voice_curve(r, frames)
            self.assertTrue(np.all(voice[0] < 0), cue)
            self.assertGreater(np.ptp(voice[2]), .25, cue)
            self.assertLessEqual(np.ptp(voice[0]), .086)
            self.assertEqual(np.ptp(feet[0]), 0.)
            self.assertFalse(r.get("_walk"))

    def test_pass_by_crosses_once_and_preserves_mono_speech(self):
        rows, stereo = mix(active(pair("Soldan sağa geç.", movement="pass_by")))
        y = stereo[:2*SR]
        self.assertTrue(np.isfinite(y).all())
        x = motion.voice_curve(rows[0], np.arange(len(y)))[0]
        self.assertEqual(np.count_nonzero(np.diff(np.signbit(x))), 1)
        self.assertGreater(np.linalg.norm(y[:SR//4, 0]), np.linalg.norm(y[:SR//4, 1]))
        self.assertGreater(np.linalg.norm(y[-SR//4:, 1]), np.linalg.norm(y[-SR//4:, 0]))
        mono = y.mean(axis=1)
        self.assertEqual(np.argmax(abs(np.fft.rfft(mono))), 440)
        self.assertGreater(np.linalg.norm(mono[SR:SR+SR//5]), 1.35*np.linalg.norm(mono[-SR//5:]))

    def test_fold_down_preserves_pitch_and_supports_turning_back(self):
        for kind in ("approach", "away", "turn_away", "enter_room", "leave_room"):
            _, stereo = mix(active(pair("Söyle.", movement=kind)))
            self.assertEqual(stereo.shape, (4*SR, 2))
            mono = stereo[:2*SR].mean(axis=1)
            self.assertEqual(np.argmax(abs(np.fft.rfft(mono))), 440)
            start, end = np.linalg.norm(mono[1800:5800]), np.linalg.norm(mono[-5800:-1800])
            ratio = end/start if kind in ("approach", "enter_room") else start/end
            self.assertGreater(ratio, 1.15)
            self.assertLess(ratio, 3.5)

    def test_unreliable_marks_and_legacy_plan_keep_the_previous_mix(self):
        s = prepare(pair("Uzaklaş.", movement="away"))
        before = deepcopy(s)
        self.assertNotIn("spatial", stage(s)[0]["motion"])
        self.assertEqual(s, before)
        for fields in (dict(boundary="tahmini"), dict(overlap=True)):
            old = stage(s, **fields)
            new = stage(active(deepcopy(s)), **fields)
            self.assertEqual(old[0].get("motion"), new[0].get("motion"))
        for attrs in (dict(perspective="inner"), dict(action_frame="reported"), dict(space="telephone")):
            r = stage(active(pair("Uzaklaş.", movement="away", **attrs)))[0]
            self.assertNotIn("spatial", r.get("motion", {}))
