"""Speech and real shoe recordings share a sample clock. No inference calls."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import radio_distance as distance
import radio_environment
import radio_foley as foley
import radio_motion as motion
import radio_quality
from radio_studio import SR, score
from radio_tone import direct
from test_blocking import WALK, joint, script_for
from test_facing import stage


def scene(cue, **options):
    return dict(script_for(cue, **options), walking_style=distance.WALKING_STYLE)


def recorded(script):
    rows = stage(script, duration=6)
    foley.sync_walks(rows, "test")
    return rows


class WalkSyncTests(unittest.TestCase):
    def test_move_wait_then_return_to_listener(self):
        script = scene("Konuşurken pencereye doğru yavaşça yürür.", reply="Ona doğru birkaç adım at.")
        original = deepcopy(script)
        first, partner, back = recorded(script)
        self.assertEqual(script, original)
        self.assertEqual(first["motion"]["kind"], "to_window")
        self.assertNotIn("motion", partner)
        self.assertEqual(back["motion"]["toward"], partner["name"])
        self.assertEqual(first["motion"]["target"], back["motion"]["origin"])
        self.assertLess(back["motion"]["target"][1], back["motion"]["origin"][1])
        self.assertTrue(back["motion"]["contacts"])

    def test_same_destination_is_not_another_crossing(self):
        for cue in ("Pencerenin önüne usulca ilerle.", "Kapıya kadar hızla yürü."):
            first, _, again = recorded(scene(cue, reply=cue))
            self.assertIn("contacts", first["motion"])
            self.assertEqual(first["motion"]["target"], again["motion"]["target"])
            self.assertNotIn("_shoe_take", again)

    def test_attacks_drive_a_monotone_route_freezing_on_a_real_pause(self):
        for floor in ("wood", "stone", "carpet", "path"):
            rows = stage(scene(WALK), duration=6)
            row = rows[0]
            row["_walk"] = floor
            foley.sync_walks(rows, "salon")
            m = row["motion"]
            a, b = m["rest"]
            take, surface = row["_shoe_take"]
            self.assertEqual(surface, floor)
            start = m["end"] - len(take)
            self.assertFalse(np.any(take[a-start:b-start]))
            self.assertTrue(m["contacts"][0] < a < b < m["contacts"][-1])
            for frame in m["contacts"]:
                self.assertFalse(a <= frame < b)
                self.assertGreater(abs(take[frame-start]), .001)
            t = np.arange(6*SR)
            y = motion.travel_phase(m, t)
            self.assertEqual((y[0], y[-1]), (0., 1.))
            self.assertEqual(np.ptp(y[a:b+1]), 0.)
            self.assertGreaterEqual(np.diff(y).min(), -1e-12)
            self.assertLess(np.diff(y).max(), .00015)
            self.assertGreater(np.max(abs(y-motion.travel_phase(dict(m, contacts=[]), t))), .005)

    def test_different_gaits_reproducible_and_legacy_unchanged(self):
        def intervals(cue):
            row = recorded(scene(cue))[0]
            return np.diff(row["motion"]["contacts"])
        quick = intervals("Pencereye hızla yürü.")
        np.testing.assert_array_equal(quick, intervals("Pencereye hızla yürü."))
        self.assertLess(np.mean(quick), np.mean(intervals("Pencereye usulca yürü.")))
        self.assertNotIn("_shoe_take", recorded(script_for("Pencereye yürü."))[0])

    def test_no_walk_for_glance_memory_or_unverified_turn(self):
        for cue in ("Pencereye bak.", "Cama doğru yürüme.", "‘Pencereye yürü’ diye seslen.",
                    "Pencereye doğru yürür gibi konuş.", "Kapıya doğru yürüdüğünü hatırla."):
            self.assertNotIn("_shoe_take", recorded(scene(cue))[0])
        for option in ({"movement": "still"}, {"action_frame": "reported"}):
            self.assertNotIn("_shoe_take", recorded(scene("Pencereye doğru yürü.", **option))[0])
        for flags in ({"_omit_steps": True}, {"_counted": (3, SR)}, {"_directed_cues": ["during"]},
                      {"_overlap": True}, {"_directed_motion": True}, {"action_frame": "reported"}):
            rows = joint(scene("Pencereye yürü."), (1, 2), options={0: dict(during="steps_wood", **flags)})
            foley.sync_walks(rows, "test")
            self.assertNotIn("_shoe_take", rows[0])
        rows = joint(scene("Pencereye doğru usulca yürü."))
        foley.sync_walks(rows, "test")
        self.assertNotIn("_shoe_take", rows[0])

    def test_real_mix_uses_one_take_and_final_clock(self):
        rows = joint(scene("Sakin konuş.", movement="to_window"), (1, 2),
                     options={0: {"during": "steps_corridor"}})
        foley.sync_walks(rows, "test")
        r = rows[0]
        self.assertEqual(r["_shoe_take"][1], "stone")
        dry = np.zeros(18*SR, np.float32)
        with patch.object(foley, "actor_steps", side_effect=AssertionError("duplicate")):
            mix, _, events = score(np.column_stack([dry, dry]), rows, "kapali", "test", 0, voice_mono=dry)
        self.assertTrue(np.isfinite(mix).all())
        step, = [e for e in events if e["when"] == "during"]
        stamps = motion.event(r, 0)["footfalls_ms"]
        self.assertTrue(step["start_ms"] < stamps[0] < stamps[-1] < step["end_ms"])
        self.assertEqual(motion.event(r, SR)["footfalls_ms"], [p+1000 for p in stamps])
        json.dumps(events)
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        self.assertIn(f"{len(stamps)} adım", "".join(radio_quality.movement_clips(rows, events)))

    def test_voice_moves_in_stereo_and_recovers_in_mono(self):
        rows = recorded(scene("Pencereye doğru usulca yürü.", reply="Ona doğru yürü."))
        samples = .08*np.sin(2*np.pi*220*np.arange(18*SR)/SR)
        for r in rows:
            r.update(measure=None, words=5, group=r["line"])
        track = np.column_stack([samples, samples]).astype(np.float32)
        direct(track, rows, {}, dry=True)
        self.assertEqual(len(track), len(samples))
        def level(r, offset):
            a = r["start_frame"] + int(offset*SR)
            return np.mean(abs(track[a:a+SR//6]), axis=0)
        near, far, returned = level(rows[0], .10), level(rows[0], 5), level(rows[2], 5)
        self.assertGreater(near[0], near[1])
        self.assertGreater(far[1], far[0])
        self.assertGreater(near.mean(), 1.25*far.mean())
        self.assertGreater(returned.mean(), 1.25*far.mean())

    def test_soft_steps_in_shared_recording_require_measured_edges_and_no_overlap(self):
        rows = joint(scene("Pencereye yürü."), (1, 2))
        foley.sync_walks(rows, "test")
        voice = np.full(18*SR, .09, np.float32)
        for verified, floor, overlap, expected in ((True, "wood", False, 6.), (True, "carpet", False, 3.),
                                                   (False, "wood", False, 0.), (True, "wood", True, 0.)):
            event = dict(line=1, source="movement", surface=floor, cue="steps_wood", start_ms=200, end_ms=2200)
            rows[0]["motion"]["verified_edges"] = verified
            cues = [event, dict(event, start_ms=1500)] if overlap else [event]
            bus = np.full((len(voice), 2), .008, np.float32)
            radio_environment._balance(bus, voice, 0, rows, cues)
            self.assertEqual(event.get("detail_gain_db", 0.), expected)
