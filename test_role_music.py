import unittest

import numpy as np

import radio_dynamics as music
from radio_score import SR


def demo(*, series="Ada", actor="Deniz", silent=False, mute=False, scene="theme", cue="none"):
    rows = [dict(name=actor, mode="scene", scene=1, line=i+1, music_mode=scene,
                 music_cue=cue if not i else "none", start_frame=3*i*SR, end_frame=(3*i+3)*SR)
            for i in range(2)]
    t = np.arange(6*SR)/SR
    tone = .06*(np.sin(2*np.pi*220*t)+.45*np.sin(2*np.pi*330*t))
    bed = np.column_stack((tone, tone)).astype(np.float32)
    if silent:
        bed[:] = 0
    baseline = bed.copy()
    gate = np.zeros(len(tone)) if mute else np.ones(len(tone))
    events = []
    music.role_music(bed, rows, series, "dram", 0, gate, events, ())
    return events, bed-baseline


class RoleMusic(unittest.TestCase):
    def test_deterministic_actor_and_series_contour(self):
        events, clip = demo()
        e, = events
        self.assertEqual((e["cue"],e["actor"]), ("role_motif","Deniz"))
        self.assertTrue(.002 < np.std(clip) < .025)
        self.assertFalse(clip[3*SR:].any())
        np.testing.assert_array_equal(clip, demo()[1])
        for changed in (demo(actor="Ada")[1],demo(series="Kıyı")[1]):
            self.assertGreater(np.linalg.norm(clip-changed), .1)

    def test_keep_music_cuts_and_intentional_silence(self):
        for opts in (dict(silent=True),dict(mute=True),dict(scene="none"),dict(cue="cut_to_silence")):
            events, clip = demo(**opts)
            self.assertFalse(events)
            self.assertFalse(clip.any())

    def test_play_on_actual_chord(self):
        t = np.arange(2*SR)/SR
        tone = np.sin(2*np.pi*220*t)+.45*np.sin(2*np.pi*330*t)
        chord = music._chord(np.column_stack([tone,tone]))
        self.assertEqual({note%12 for note in chord}, {9,4})

    def test_real_listener_pause_dips_only_the_local_music(self):
        music_bus = np.ones((3*SR, 2), np.float32)
        reaction = dict(listener_beat="withhold", start_ms=1000, end_ms=1200)
        music.leave_room_for_listener(music_bus, [reaction])
        self.assertAlmostEqual(float(music_bus[SR,0]), .60)
        self.assertTrue(np.all(music_bus[:SR//2]==1) and np.all(music_bus[2*SR:]==1))
        quiet = np.zeros_like(music_bus)
        music.leave_room_for_listener(quiet, [reaction])
        self.assertFalse(quiet.any())
