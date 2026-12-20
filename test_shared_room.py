"""Common microphone tests using isolated input signals, never live voices."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import radio_distance
import radio_quality
import radio_shared_room as room
import radio_space
import radio_studio
import radio_tone as tone
from radio_score import SR
from test_radio_actions import setup

MS = SR//1000


def conversation(n=2, space="wood_room"):
    rows, _, samples = setup(["Bekliyorum."]*n, seconds=1, boundary="tek", measure=None,
                             words=4, space=space, ambience="room")
    for i, r in enumerate(rows):
        r.update(name="AB"[i % 2], group=i+1, _seat=(-.17, .17)[i % 2])
        w = np.arange(SR)/SR
        hz = (165, 225)[i % 2]
        samples[i*SR:(i+1)*SR] = .14*np.sin(2*np.pi*hz*w)+.035*np.sin(2*np.pi*3*hz*w)
    return np.repeat(samples[:, None], 2, axis=1), rows


def plan(x, rows, links=()):
    return room.plan(x, rows, tone.resolve_space, links)


class CommonRoomTests(unittest.TestCase):
    def test_one_calibration_per_conversation_no_copied_voice_or_new_pitch(self):
        x, rows = conversation(3)
        original = x.copy()
        self.assertEqual(plan(x, rows), 1)
        np.testing.assert_array_equal(x, original)
        self.assertEqual(len({r["shared_room"]["return_scale"] for r in rows}), 1)
        with patch.object(radio_space, "reflect", wraps=radio_space.reflect) as reflect:
            tone.direct(x, rows, {}, dry=True)
        self.assertEqual(len(reflect.call_args_list), 3)
        self.assertTrue(all(c.kwargs["shared_scale"] == rows[0]["shared_room"]["return_scale"]
                            for c in reflect.call_args_list))
        self.assertTrue(np.isfinite(x).all())
        self.assertFalse(np.array_equal(x, original))
        for i, chunk in enumerate(np.split(x, 3)):
            self.assertEqual(np.argmax(abs(np.fft.rfft(chunk.mean(axis=1)))), (165, 225)[i % 2])
            self.assertEqual(np.argmax(np.mean(chunk**2, axis=0)), i % 2)
        self.assertEqual(x.shape, original.shape)

    def test_repeatable_and_one_actor_cannot_set_the_room_by_speaking_longer(self):
        x, rows = conversation()
        plan(x, rows)
        expected = rows[0]["shared_room"]
        x, rows = conversation(3)
        x[-SR:] *= .41
        plan(x, rows)
        self.assertEqual(rows[-1]["shared_room"], expected)
        second = x.copy()
        tone.direct(x, rows, {}, dry=True)
        tone.direct(second, rows, {}, dry=True)
        np.testing.assert_array_equal(x, second)

    def test_not_for_an_existing_joint_take_solo_telephone_narration_or_uncertain_cut(self):
        for change in ({"group": 1}, {"name": "A"}, {"mode": "narration"}, {"mode": "inner"},
                       {"boundary": "tahmini"}, {"space": "telephone"}, {"space": "none"},
                       {"ambience": "rain"}, {"ambient_state": "crowd"}, {"_overlap": True},
                       {"_intentional": True}, {"motion": {"kind": "behind_door"}},
                       {"motion": {"kind": "enter_room"}}, {"motion": {"kind": "next_room"}},
                       {"start_frame": 2*SR, "end_frame": 3*SR}):
            x, rows = conversation()
            rows[1].update(change)
            self.assertEqual(plan(x, rows), 0, change)
            self.assertFalse(any("shared_room" in r for r in rows))
        for space in ("harbor_open", "exterior_open", "telephone"):
            self.assertEqual(plan(*conversation(space=space)), 0)
        x, rows = conversation()
        x[SR:] = 0
        self.assertEqual(plan(x, rows), 0)

    def test_space_and_scene_boundaries_and_explicit_continuation(self):
        x, rows = conversation(4)
        for r in rows[2:]:
            r["scene"] = 2
        self.assertEqual(plan(x, rows), 2)
        self.assertEqual([r["shared_room"]["first_line"] for r in rows], [1, 1, 3, 3])
        self.assertEqual(plan(x, rows, {2}), 1)
        self.assertEqual(rows[-1]["shared_room"]["first_line"], 1)
        for r in rows[2:]:
            r["space"] = "stone_corridor"
        self.assertEqual(plan(x, rows, {2}), 2)
        self.assertNotEqual(rows[1]["shared_room"]["space"], rows[2]["shared_room"]["space"])
        self.assertEqual(len(list(room.events(rows, 0))), 2)

    def test_cross_take_tail_survives_but_does_not_bleed_into_another_scene(self):
        x, rows = conversation(3)
        rows[2].update(mode="narration")
        x[SR:SR+180*MS] = 0
        x[2*SR:] = 0
        self.assertEqual(plan(x, rows), 1)
        tone.direct(x, rows, {}, dry=True)
        self.assertGreater(np.max(abs(x[SR:SR+55*MS])), .0001)
        self.assertFalse(x[2*SR:].any())

    def test_mic_keeps_explicit_positions_and_a_walk_is_monotonic(self):
        x, rows = conversation()
        plan(x, rows)
        r = rows[0]
        path = np.linspace(-.35, .95, 3*SR)
        d = room.microphone(r, path)
        self.assertTrue(np.all(np.diff(d) > 0))
        self.assertAlmostEqual(d[0], path[0])
        self.assertAlmostEqual(d[-1], path[-1])
        self.assertGreater(room.microphone(r, 0.), .05)
        for move in ("near", "far"):
            r["motion"] = {"kind": move}
            np.testing.assert_array_equal(room.microphone(r, path), path)
        r.update(motion={"kind": "to_door"}, _directed_motion=True)
        np.testing.assert_array_equal(room.microphone(r, path), path)

    def test_speech_sidechain_holds_room_without_filling_the_voice_stem(self):
        x, rows = conversation()
        x[800*MS:1200*MS] = 0
        before = x.copy()
        plan(x, rows)
        meta = {"takes": [{"scene": 1, "start": r["start_frame"], "end": r["end_frame"]} for r in rows]}
        script = {"scenes": [{"ambience": "room"}]}
        with patch.object(radio_studio, "_render_ambience_mono", return_value=np.full(len(x), .003)):
            old = radio_studio._mix_dry_scene_world(x.copy(), script, meta, rows, x[:,0])
            script["room_style"] = radio_distance.ROOM_STYLE
            new = radio_studio._mix_dry_scene_world(x.copy(), script, meta, rows, x[:,0])
        self.assertGreater(old[1190*MS], new[1190*MS]*1.25)
        self.assertGreater(new.min(), 0)
        self.assertEqual(rows[1]["shared_room"]["bridge_ms"], 400)
        np.testing.assert_array_equal(x, before)

    def test_protected_silence_room_change_and_existing_sound_are_not_filled(self):
        for protect in ({"_holds": ("loss", 0, SR)}, {"before": "knock"}, {"music_cue": "reveal"},
                        {"reaction": {"kind": "bell"}}, {"rest": {"kind": "loss"}}, {}):
            x, rows = conversation()
            plan(x, rows)
            rows[1].update(protect)
            active = np.ones(100, bool)
            if protect:
                active[40:60] = False
            else:
                active[30:70] = False
            target = np.full(100, -3.8)
            expected = active.copy()
            room.bridge(active, target, rows, 20*MS)
            np.testing.assert_array_equal(expected, active)
            self.assertNotIn("bridge_ms", rows[1]["shared_room"])

    def test_report_uses_master_clock_and_safe_names(self):
        x, rows = conversation()
        plan(x, rows)
        rows[0].update(name="<Veli>")
        for r in rows:
            r.update(radio_start_ms=r["start_ms"]+1350, radio_end_ms=r["end_ms"]+1350)
        rows[1]["shared_room"]["bridge_ms"] = 480
        event, = room.events(rows, 1350)
        self.assertEqual((event["from_line"], event["line"], event["start_ms"]), (1, 2, 2350))
        html = "".join(radio_quality.listening_clips(rows, {}))
        self.assertIn("&lt;Veli&gt;", html)
        self.assertIn("480 ms", html)
        self.assertIn("Ahşap oda", html)
        self.assertIn('data-start="1350"', html)

    def test_dry_only_and_old_mix_unchanged(self):
        x, rows = conversation()
        other = x.copy()
        old = deepcopy(rows)
        plan(x, rows)
        tone.direct(x, rows, {}, dry=False)
        tone.direct(other, old, {}, dry=False)
        np.testing.assert_array_equal(x, other)
