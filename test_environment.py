"""Movement, room acoustics and MP3 clock on isolated synthetic signals."""
import unittest
from unittest.mock import patch

import numpy as np

import pilot_gemini
import radio_distance
import radio_motion
import radio_quality
import radio_soundscape as sound
import radio_space
import radio_studio as studio
import radio_tone
from test_window import SR, line, production, render, scene


def stage(*scenes, legacy=False, overrides=None):
    script, rows, locations = production(*scenes)
    script.update(distance_style=radio_distance.STYLE, movement_style=radio_distance.MOVEMENT_STYLE)
    if not legacy:
        script["environment_style"] = sound.ENVIRONMENT_STYLE
    lines = [item for sc in scenes for item in sc["lines"]]
    for i, (row, item) in enumerate(zip(rows, lines, strict=True)):
        row.update(name=item["speaker"], boundary="tek", action_frame=item.get("action_frame", "present"),
                   radio_start_ms=3000*i+2000, radio_end_ms=3000*i+4000)
        row.update((overrides or {}).get(i, {}))
    voice = np.full(sum(n for _, n in locations), .1, dtype=np.float32)
    radio_distance.stage(script, rows, voice, studio.find_speech_valleys, radio_distance.links(script))
    return script, rows, locations


def walk(speaker="A"):
    return dict(line(direction="Pencereye yürü."), speaker=speaker)


def back(speaker="A"):
    return dict(line(direction="Pencereden uzaklaş."), speaker=speaker)


class WindowDistanceTests(unittest.TestCase):
    def test_rain_follows_the_actual_steps_and_returns_to_the_same_take(self):
        data = stage(scene(walk(), line(direction="Başını çevir."), back()))
        original = np.full(9*SR, .01, dtype=np.float32)
        bed, changes, fx = render(data, original)
        self.assertFalse(fx.any())
        self.assertEqual([(e["when"], e["state"]) for e in changes],
                         [("window_distance", "near"), ("window_distance", "away")])
        for event in changes:
            motion = radio_motion.event(data[1][event["line"]-1], SR)
            for field in ("start_ms", "end_ms"):
                self.assertEqual(event[field], motion[field])
        np.testing.assert_array_equal(bed[:SR], original[:SR])
        last = data[1][-1]
        stop = last["start_frame"] + last["motion"]["end"]
        np.testing.assert_array_equal(bed[stop:], original[stop:])
        self.assertTrue(np.all(np.diff(bed[SR:3*SR]) >= 0))
        self.assertTrue(np.all(np.diff(bed[7*SR:]) <= 0))
        self.assertGreater(bed[4*SR], 1.25*original[4*SR])
        self.assertLess(abs(np.diff(bed)).max(), .00001)
        clips = "".join(radio_quality.window_clips(changes))
        self.assertIn("Pencereye yaklaşırken", clips)
        self.assertIn("Pencereden uzaklaşırken", clips)

    def test_first_arrival_and_last_departure_across_linked_scenes(self):
        data = stage(scene(walk(), back("B"), walk("B")),
                     scene(back(), back("B"), continues=True))
        bed, changes, _ = render(data)
        self.assertEqual([e["line"] for e in changes], [1, 5])
        self.assertAlmostEqual(bed[3*SR], bed[12*SR])
        data = stage(scene(walk()), scene(back(), continues=False))
        bed, changes, _ = render(data)
        self.assertEqual(len(changes), 1)
        self.assertAlmostEqual(bed[4*SR], .01)

    def test_street_does_not_need_a_handle_or_a_new_loop(self):
        data = stage(scene(walk(), line(), back(), line(), ambience="room", outside="street"))
        loop = np.full(3*SR, .01, np.float32)
        with patch.object(sound, "_crowd", return_value=loop) as source:
            bed, changes, fx = render(data)
        source.assert_called_once_with(True)
        self.assertEqual([e["outside"] for e in changes], ["street", "street"])
        self.assertFalse(fx.any())
        self.assertGreater(bed[4*SR], bed[SR])
        self.assertAlmostEqual(bed[SR], bed[11*SR])

    def test_matching_street_does_not_attenuate_existing_rain(self):
        data = stage(scene(walk(), line(), back(), line(), outside="street"))
        with patch.object(sound, "_crowd", return_value=np.zeros(3*SR, np.float32)):
            bed, changes, _ = render(data)
        self.assertEqual(changes[0]["outside"], "rain_street")
        self.assertAlmostEqual(bed[SR], .01)
        self.assertAlmostEqual(bed[4*SR], .0136)
        self.assertAlmostEqual(bed[11*SR], .01)

    def test_opening_the_window_is_an_independent_action(self):
        data = stage(scene(walk(), line(window="open"), back(), line(window="close")))
        bed, changes, _ = render(data)
        self.assertEqual([e["state"] for e in changes], ["near", "open", "away", "close"])
        self.assertGreater(bed[6*SR], bed[9*SR])
        self.assertGreater(bed[9*SR], bed[3*SR])
        self.assertAlmostEqual(bed[SR], bed[-SR//2])

    def test_no_sound_from_a_look_report_uncertain_mark_or_unknown_street(self):
        for data in [stage(scene(walk()), legacy=True), stage(scene(walk(), ambience="room")),
                     stage(scene(walk(), space="exterior_open")),
                     stage(scene(line(direction="Pencereye bak.", movement="to_window"))),
                     stage(scene(line(direction="Pencereye yürüme.", movement="to_window"))),
                     stage(scene(line("Pencereye yürü ve bana haber ver."))),
                     stage(scene(dict(walk(), action_frame="reported"))),
                     stage(scene(dict(walk(), perspective="inner"))),
                     stage(scene(walk()), overrides={0: {"boundary": "tahmini"}}),
                     stage(scene(walk()), overrides={0: {"_overlap": True}})]:
            with self.subTest(line=data[0]["scenes"][0]["lines"][0]):
                bed, changes, fx = render(data)
                self.assertFalse(changes)
                self.assertFalse(fx.any())
                self.assertTrue(np.all(bed == np.float32(.01)))

    def test_narrated_time_jump_clears_the_listener_position(self):
        cut = line("Ertesi sabah yeniden buluştuk.", perspective="narration")
        data = stage(scene(walk(), cut, back()))
        bed, changes, _ = render(data)
        self.assertEqual([e["line"] for e in changes], [1, 2])
        self.assertAlmostEqual(bed[6*SR], .01)


class AdjacentRoomTests(unittest.TestCase):
    def test_writer_accepts_only_supported_interiors(self):
        from test_episode import plan
        from test_episode import scene as example

        for space in ("stone_corridor", "telephone", ["unknown"]):
            raw = dict(plan(1), scenes=[dict(example(40), id="s1", adjoining_space=space)])
            sc = pilot_gemini._prepare_performances(raw)["scenes"][0]
            self.assertEqual(sc.get("adjoining_space"), space if space == "stone_corridor" else None)
        self.assertIn("adjoining_space", sound.WINDOW_GUIDE)
        self.assertEqual(pilot_gemini._SCENE_FIELDS["adjoining_space"]["enum"], list(sound.INTERIORS))

    def test_only_the_crossing_actor_changes_room_and_can_return(self):
        _, rows, _ = stage(scene(line(direction="Odadan çık."), dict(line(), speaker="B"),
                                 adjoining_space="stone_corridor"),
                           scene(line(), line(direction="Koridordan içeri gir."), line(), continues=True))
        moves = [radio_motion.event(r, SR) for r in rows if r.get("motion")]
        changed = [m for m in moves if m.get("adjoining_space") == "stone_corridor"]
        self.assertEqual([(m["line"], m["movement"]) for m in changed],
                         [(1, "leave_room"), (3, "next_room"), (4, "enter_room")])
        self.assertIn("Taş koridor", "".join(radio_quality.movement_clips(rows, moves)))

    def test_reflections_share_one_source_and_wait_for_the_door(self):
        frames = np.arange(SR)
        source = np.ones(SR)
        for kind in ("leave_room", "enter_room"):
            move = {"kind": kind, "start": 0, "end": SR, "adjoining_space": "small_cabin"}
            sends = dict(radio_tone._room_sends(source, "wood_room", move, frames))
            adjacent = sends["small_cabin"]
            np.testing.assert_allclose(sends["wood_room"]+adjacent, source)
            self.assertLess(np.abs(np.diff(adjacent)).max(), .001)
            self.assertEqual(adjacent[0], float(kind == "enter_room"))
            self.assertEqual(adjacent[-1], float(kind == "leave_room"))
        move.update(door_frame=SR//2, opens=True, open=False)
        self.assertTrue(np.all(radio_motion.room_fraction(move, frames[:SR//2]) == 1.))

    def test_real_reflections_change_without_pitch_change(self):
        from test_shared_room import conversation

        x, rows = conversation()
        rows[0]["motion"] = {"kind": "leave_room", "start": 0, "end": SR, "origin": (-.17, 0., 0.),
                                 "target": (-.32, .90, .46), "adjoining_space": "stone_corridor", "source": "script"}
        with patch.object(radio_space, "reflect", wraps=radio_space.reflect) as reflect:
            radio_tone.direct(x, rows, {}, dry=True)
        self.assertEqual([c.args[3] for c in reflect.call_args_list], ["wood_room", "stone_corridor", "wood_room"])
        first, second = [c.args[2] for c in reflect.call_args_list[:2]]
        self.assertGreater(np.linalg.norm(first[:SR//3]), 10*np.linalg.norm(second[:SR//3]))
        self.assertGreater(np.linalg.norm(second[-SR//12:]), 10*np.linalg.norm(first[-SR//12:]))
        self.assertTrue(np.isfinite(x).all())
        self.assertEqual([np.argmax(abs(np.fft.rfft(t.mean(axis=1)))) for t in np.split(x, 2)], [165, 225])

    def test_no_unplanned_acoustic_or_leak_into_new_room(self):
        leave = line(movement="leave_room")
        corridor = scene(leave, adjoining_space="stone_corridor")
        for data in [stage(corridor, legacy=True), stage(scene(leave)),
                     stage(scene(leave, adjoining_space="wood_room")),
                     stage(corridor, overrides={0: {"boundary": "tahmini"}}),
                     stage(scene(line(movement="behind_door"), adjoining_space="stone_corridor")),
                     stage(corridor, scene(leave, continues=False))]:
            self.assertNotIn("adjoining_space", data[1][-1].get("motion", {}))
