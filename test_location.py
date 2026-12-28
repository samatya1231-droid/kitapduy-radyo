"""Check the listener's perspective in both a location mix and a pending take."""
import unittest
from unittest.mock import patch

import numpy as np

import radio_shared_room
import radio_soundscape as world
import radio_studio as studio
import scene_rehearsal
from radio_score import SR


def example():
    s, _ = scene_rehearsal.prepare("bu-kez-ben")
    return s


def recording():
    # Six turns with a distinct internal pause in the apology.
    def voiced(ms, hz):
        t = np.arange(ms*24)/SR
        return .12*np.sin(2*np.pi*hz*t)*np.minimum(1., np.minimum(t, t[-1]-t)*50)

    clips = [voiced(ms, f) for ms, f in [(1200, 220), (1020, 145), (920, 215), (940, 147),
                                         (660, 142), (2120, 225), (1310, 143)]]
    return bytes(2*24*530).join((c*32768).astype("<i2").tobytes() for c in clips)


class LocationTests(unittest.TestCase):
    def test_directions_protect_special_delivery_and_limit(self):
        scene = {"space": "exterior_open", "ambience": "station"}
        turn = dict(direction="Sesi koru.", speaker="A", text="Yine burada.")
        coached = world.in_place(turn, turn, scene)
        self.assertIn("Peronda", coached["direction"])
        self.assertEqual(coached["text"], turn["text"])
        self.assertIn("Odada", world.in_place(turn, turn, {"ambience": "room"})["direction"])
        for exception in [dict(space="telephone"), dict(perspective="inner"), dict(speaker="N"),
                          dict(projection={"kind": "away"}), dict(ambient_state="crowd"),
                          dict(action_frame="reported"), dict(movement="approach"), dict(direction="x"*246)]:
            t = {**turn, **exception}
            self.assertIs(world.in_place(t, t, scene), t)

    def test_only_confirmed_stationary_voices_are_placed(self):
        row = dict(mode="scene", boundary="tek", _seat=-.17, group=1, space="wood_room")
        for flags in [dict(_overlap=True), dict(_attention=True), dict(motion={"kind": "far"}),
                      dict(_directed_motion=True), dict(mode="narration"), dict(space="telephone"),
                      dict(reply_alignment="uncertain")]:
            r = dict(row, **flags)
            radio_shared_room.position([r], studio.resolve_space)
            self.assertNotIn("location_mic", r)
        pair = [dict(row, boundary="tahmini"), dict(row, boundary="tahmini", _seat=.17)]
        radio_shared_room.position(pair, studio.resolve_space)
        self.assertFalse(any(t.get("location_mic") for t in pair))
        pair[1]["_dialogue_pause"] = True
        radio_shared_room.position(pair, studio.resolve_space)
        self.assertEqual(pair[0]["location_mic"]["space"], "wood_room")
        self.assertEqual(pair[0]["location_mic"], pair[1]["location_mic"])

    def test_background_does_not_surge_in_a_short_exchange(self):
        hop = SR//50
        rows = [dict(scene=1, name=str(i), start_frame=i*SR, end_frame=(i+1)*SR,
                     group=1, location_mic={"space": "exterior_open"}) for i in range(2)]
        active = np.ones(100, dtype=bool)
        active[37:68] = False
        depth = np.full(100, -3.8)
        radio_shared_room.bridge(active, depth, rows, hop)
        self.assertTrue(active[37:68].all())
        self.assertEqual(rows[1]["location_mic"]["bridge_ms"], 620)
        self.assertLess(depth.max(), -3.)
        active[37:68] = False
        rows[1]["scene"] = 2
        radio_shared_room.bridge(active, depth, rows, hop)
        self.assertFalse(active[37:68].any())

    def test_platform_is_local_stereo_and_continues_across_cuts(self):
        n = 28*SR
        mix = np.zeros((n, 2), np.float32)
        scenes = [{"space": s} for s in ("stone_corridor", "exterior_open", "exterior_open", "wood_room")]
        locations = [("station", SR), ("station", 13*SR), ("station", 13*SR), ("room", SR)]
        gain = np.ones(n, np.float32)
        studio._platform_air(mix, locations, scenes, [], gain)
        np.testing.assert_array_equal(mix[:SR], 0)
        np.testing.assert_array_equal(mix[-SR:], 0)
        np.testing.assert_array_equal(gain, 1.)
        self.assertGreater(np.std(mix[:, 0]-mix[:, 1]), .001)
        self.assertLess(abs(mix).max(), .12)
        for t in (14*SR, 24*SR):
            self.assertGreater(np.std(mix[t-800:t+800]), .002)
            self.assertLess(np.max(abs(mix[t]-mix[t-1])), .02)

    def test_no_extra_assets_on_legacy_or_indoor_mixes(self):
        s = example()
        old = dict(s, location_style=None)
        t = np.zeros((SR, 2), np.float32)
        with patch.object(studio, "audio", side_effect=AssertionError("outdoor audio")):
            studio._mix_dry_scene_world(t, old, {"takes": []}, [], t[:, 0])
            s["scenes"][0]["space"] = "wood_room"
            studio._mix_dry_scene_world(t, s, {"takes": []}, [], t[:, 0])

    def test_pending_preview_keeps_every_frame_and_voice_sides(self):
        pcm = recording()
        s = example()
        stereo = scene_rehearsal.location_preview(s, pcm)
        self.assertEqual(len(stereo), len(pcm)//2+2*SR)
        self.assertTrue(np.all(np.isfinite(stereo)))
        self.assertGreater(np.std(stereo[SR//2:SR]), .001)
        for start, side in [(1.1, 0), (2.85, 1), (4.45, 0)]:
            levels = np.std(stereo[round(SR*start):round(SR*(start+.5))], axis=0)
            self.assertGreater(levels[side], levels[1-side])
        self.assertGreater(np.corrcoef(stereo.T)[0, 1], .85)
        self.assertIsNone(scene_rehearsal.location_preview(s, bytes(len(pcm))))
        s["scenes"][0]["lines"][1]["before"] = "knock"
        self.assertIsNone(scene_rehearsal.location_preview(s, pcm))

    def test_indoor_and_outdoor_returns_keep_the_same_safety_ceiling(self):
        for space in ("small_cabin", "wood_room", "stone_corridor", "exterior_open", "harbor_open"):
            signal = .15*np.sin(2*np.pi*155*np.arange(SR)/SR)
            stereo = np.column_stack([signal, signal])
            row = dict(line=1, scene=1, group=1, mode="scene", name="A", boundary="tek",
                       space=space, start_frame=0, end_frame=SR, _seat=.17, measure={}, words=2,
                       ambience="station", _limit_room=True)
            radio_shared_room.position([row], studio.resolve_space)
            studio.direct(stereo, [row], {}, dry=True)
            self.assertLessEqual(row["room_return"]["relative_db"], -18.)
            self.assertGreater(np.std(stereo.mean(axis=1)), .05)
