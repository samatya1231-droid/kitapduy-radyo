"""Scene changes on real beds, isolated music and the encoded programme clock."""
import unittest
from unittest.mock import patch

import numpy as np

import radio_final
import radio_genre
import radio_quality
import radio_studio as studio
import radio_transitions as changes
from radio_score import SR
from test_story_music import production

MS = SR // 1000


def conversation():
    rows, track, _ = production(count=2, seconds=4)
    rows[0].update(end_frame=3*SR, end_ms=3000, ambience="room")
    rows[1].update(scene=2, ambience="rain", music_mode="drone")
    track[3*SR:4*SR] = 0
    places = [("room", 3750*MS), ("rain", 4250*MS)]
    return rows, track, places


class SceneChangeTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.track, self.places = conversation()
        self.scenes = [dict(ambience=bed) for bed, _ in self.places]

    def plan(self):
        return changes.plan(self.places, self.scenes, self.rows, self.track[:, 0])

    def test_quiet_not_an_arbitrary_point_under_the_next_speaker(self):
        c, = self.plan()
        self.assertTrue(3*SR < c.start < c.focus < c.end < 4*SR)
        self.assertEqual(c.cut, 3750*MS)
        self.assertEqual((c.scene, c.line, c.old, c.new), (2, 2, "room", "rain"))
        self.track[3*SR+SR//3:3*SR+SR//2] = .015
        self.assertFalse(self.plan())

    def test_continuation_silence_and_director_actions_take_priority(self):
        self.scenes[1]["continues"] = True
        self.assertFalse(self.plan())
        self.scenes[1].clear()
        for idx, key, val in [(0, "after", "steps"), (1, "before", "door"),
                              (1, "music_cue", "cut_to_silence"), (0, "mode", "inner"),
                              (1, "space", "telephone"), (0, "action_frame", "reported"),
                              (1, "_holds", [1]), (0, "_overlap", True), (1, "_window", True)]:
            with self.subTest(key=key), patch.dict(self.rows[idx], {key: val}):
                self.assertFalse(self.plan())
        self.rows[1]["music_mode"] = "none"
        self.assertFalse(self.plan()[0].music)
        for name in ("room", "none"):
            self.places[1] = (name, 4250*MS)
            self.assertFalse(self.plan())

    def test_short_gap_and_crowded_middle_scene(self):
        self.rows[0]["end_frame"] = 3650*MS
        self.track[3*SR:3650*MS] = .04
        self.assertFalse(self.plan())
        rows = [dict(scene=i, line=i, start_frame=a*MS, end_frame=b*MS)
                for i, (a, b) in enumerate(((0, 1700), (2250, 2300), (3150, 4000)), 1)]
        locations = [("room", 2*SR), ("rain", 900*MS), ("harbor", 1100*MS)]
        first, second = changes.plan(locations, [{}, {}, {}], rows, np.zeros(4*SR))
        self.assertLessEqual(first.end, second.start)
        self.assertEqual(len(studio._render_ambience_mono(locations, (first, second))), 4*SR)

    def test_real_ambience_changes_only_in_the_gap_and_retains_all_samples(self):
        c, = self.plan()
        room = studio._render_ambience_mono([("room", 8*SR)])
        bed = studio._render_ambience_mono(self.places, (c,))
        self.assertEqual(len(bed), len(self.track))
        np.testing.assert_array_equal(bed[:c.start], room[:c.start])
        self.assertGreater(bed[4*SR:5*SR].std(), 3*bed[2*SR:3*SR].std())
        self.assertTrue(np.isfinite(bed).all())
        self.assertGreater(bed[-SR:].std(), .005)

    def test_studio_uses_versioned_plan_only_on_new_scripts(self):
        script = {"scenes": self.scenes}
        meta = {"takes": [dict(scene=r["scene"], start=r["start_frame"], end=r["end_frame"])
                          for r in self.rows]}
        plans = []
        def render():
            return studio._mix_dry_scene_world(self.track.copy(), script, meta, self.rows,
                                                self.track[:,0], changes=plans)
        old = render()
        self.assertFalse(plans)
        script["transition_style"] = radio_genre.TRANSITION_STYLE
        new = render()
        self.assertEqual(plans, self.plan())
        self.assertEqual(len(new), len(old))
        self.assertGreater(np.std(new-old), .001)

    def test_music_recovers_smoothly_and_never_lifts_a_rest(self):
        lead = SR
        c, = self.plan()
        bus = np.ones((10*SR, 2), np.float32)
        bus[lead+c.focus:lead+c.focus+100] = 0.
        original = bus.copy()
        for event in ("sting_bridge", "cut_to_silence", "role_motif"):
            marks = [dict(when="music", cue=event, start_ms=4200, end_ms=4350)]
            self.assertFalse(changes.release(bus, [c], lead, marks))
            np.testing.assert_array_equal(bus, original)
        self.assertEqual(changes.release(bus, [c], lead, []), {2: 4.5})
        self.assertTrue(np.all(bus <= original))
        self.assertAlmostEqual(bus[lead+c.focus+100,0], 10**(-4.5/20), places=5)
        self.assertLess(np.abs(np.diff((original-bus)[:lead+c.focus, 0])).max(), .001)
        self.assertLess(np.abs(np.diff(bus[lead+c.end:, 0])).max(), .001)
        np.testing.assert_array_equal(bus[lead+c.end+SR:], original[lead+c.end+SR:])

    def test_automatic_beds_blend_directly_without_exposing_a_third_score(self):
        def mode(theme, series, kind, duration, variation):
            return np.full((round(SR*duration),2), .01, np.float32)
        def under(theme, series, kind, duration, *args, **kw):
            return np.full((round(SR*duration),2), .3, np.float32)
        def render(**options):
            return studio.score(self.track, self.rows, "dram", "Hikâye", 0, self.track[:,0],
                                changes=self.plan(), **options)
        with patch.object(studio, "_render_mode_bed", side_effect=mode), patch.object(studio, "motif", side_effect=under):
            raw, offset, _ = render(automatic_score=False)
            clean, same, events = render()
            with patch.object(studio._rs, "has_music_stems", return_value=True):
                manual, _, _ = render()
        self.assertEqual(offset, same)
        np.testing.assert_array_equal(manual, raw)
        change, = [e for e in events if e.get("when") == "scene_change"]
        self.assertEqual(change["focus_ms"], offset + round(self.plan()[0].focus/MS))
        self.assertEqual(change["music_dip_db"], 4.5)
        at = (offset+3750)*MS
        self.assertGreater(np.std(raw[at-2400:at+2400]), np.std(clean[at-2400:at+2400])*5)

    def test_master_clock_mono_warning_and_listening_link(self):
        def inspect(x):
            check = radio_final.FinalCheck()
            check.scene_changes = changes.markers(self.plan(), SR, {})
            return check.finish(x, [], 0, None)
        mp3 = np.full((9*SR, 2), .01, np.float32)
        master = inspect(mp3)
        c, = master["scene_changes"]
        self.assertFalse(c["warnings"])
        html = "".join(radio_quality.scene_clips(master))
        self.assertIn("Oda → Yağmur", html)
        self.assertIn(f'data-start="{c["start_ms"]-2800}"', html)
        mp3[4*SR:5*SR, 1] *= -1
        mp3[4500*MS:4700*MS] *= 6
        self.assertEqual(inspect(mp3)["scene_changes"][0]["warnings"], ["mono", "swell"])
        self.assertEqual(inspect(mp3[:4*SR])["scene_changes"][0]["warnings"], ["short"])

    def test_voice_entrance_after_music_still_flags_a_real_peak(self):
        dry = np.full(3*SR, .09, np.float32)
        mp3 = np.full((4*SR, 2), .04, np.float32)
        mp3[SR:] = .15
        at = slice(SR+120*MS, SR+280*MS)
        mp3[at] = .32
        def jumps():
            result = radio_final.FinalCheck().finish(mp3, [], 1000, dry)
            return [h for h in result["findings"] if h["kind"] == "jump"]
        self.assertFalse(jumps())
        mp3[at] = .8
        self.assertTrue(jumps())
