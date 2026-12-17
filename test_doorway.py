"""Offline checks with a different cast, real step recordings and measured acoustic contrasts."""
import unittest
from unittest.mock import Mock

import numpy as np

import radio_context
import radio_door
import radio_motion
from radio_studio import SR, find_speech_valleys, score
from test_motion import play
from test_radio_actions import setup


class RoomTravel(unittest.TestCase):
    def test_enter_then_leave_same_speaker_across_dialogue(self):
        rows, stereo, _ = play([
            dict(name="Aylin", direction="Koridordan içeri girerken konuş."),
            dict(name="Efe"), dict(name="Aylin", direction="Odadan çıkarken seslen."),
            dict(name="Efe"), dict(name="Aylin"),
            dict(name="Aylin", scene=2)])
        self.assertEqual([(r.get("motion") or {}).get("kind") for r in rows],
                         ["enter_room", None, "leave_room", None, "next_room", None])
        first, _, third, _, far, near = np.split(stereo.mean(axis=1), 6)
        def bands(y):
            spectrum = abs(np.fft.rfft(y))
            return spectrum[round(3850*len(y)/SR)] / spectrum[round(220*len(y)/SR)]
        for path in (first, third[::-1]):
            start, end = path[2400:7200], path[-7200:-2400]
            self.assertGreater(np.std(end), 1.25*np.std(start))
            self.assertGreater(bands(end), 1.45*bands(start))
        self.assertLess(bands(far), .78*bands(near))
        self.assertTrue(np.isfinite(stereo).all())

    def test_walk_uses_real_floor_and_follows_the_voice(self):
        rows, out, dry = play([dict(direction="Mermerde yürüyerek yaklaş.", space="stone_corridor")])
        self.assertEqual(rows[0]["during"], "steps_corridor")
        mix, _, events = score(np.zeros_like(out), rows, "kapali", "Gece", 0, dry)
        self.assertEqual([e["when"] for e in events], ["movement", "during"])
        self.assertEqual(events[1]["source"], "movement")
        self.assertEqual(events[1]["surface"], "stone")
        self.assertGreater(np.std(mix[:, 0]), np.std(mix[:, 1]))
        self.assertLess(np.max(np.abs(mix)), .1)
        rows, _, _ = play([dict(direction="Yürüyerek yaklaş.", during="keys")])
        self.assertEqual(rows[0]["during"], "keys")

    def test_continuing_footsteps_and_distance(self):
        for kind, offset in [("away", 2*SR), ("enter_room", -SR)]:
            row = play([dict(movement=kind)])[0][0]
            samples = .05*np.sin(np.arange(SR)*.8)
            stereo = radio_motion.walking_sound(samples, row, "wood_room", offset)[:SR]
            self.assertGreater(np.std(stereo[:,0]), np.std(stereo[:,1]))
            early, late = np.std(stereo[:SR//5]), np.std(stereo[-SR//5:])
            self.assertTrue(early > late if kind == "away" else late > early)

    def test_no_movement_on_report_inner_voice_or_command(self):
        rows, lines, dry = setup(["Dün gece odadan çıktım."], seconds=2, name="Aylin", space="wood_room")
        lines[0].update(movement="leave_room", direction="Koridora yürüyerek çık.")
        script = {"scenes":[{"lines":lines}]}
        radio_context.apply(script, rows, {})
        radio_motion.plan(rows, lines, dry, find_speech_valleys)
        self.assertEqual(rows[0]["action_frame"], "reported")
        self.assertNotIn("motion", rows[0])
        self.assertEqual(rows[0]["during"], "none")
        for part in [dict(text="Koridordan içeri gir!"), dict(direction="İçeri girer gibi yap."),
                     dict(mode="inner", movement="enter_room"), dict(space="telephone", movement="enter_room"),
                     dict(direction="Yan odadan seslenme."), dict(movement="next_room", space="exterior_open")]:
            self.assertNotIn("motion", play([part])[0][0])
        self.assertEqual(play([dict(direction="Yan odadan cevap ver.")])[0][0]["motion"]["kind"], "next_room")


class DoorSound(unittest.TestCase):
    def setUp(self):
        self.bed = np.full(6*SR, .006, dtype=np.float32)
        self.mix = np.zeros((7*SR, 2), np.float32)
        self.row = dict(scene=1, line=1, space="wood_room", ambience="rain", start_frame=0)
        self.events = [dict(line=1, cue="open", start_ms=2000),
                       dict(line=1, after="door_close", start_ms=4000)]

    def test_uses_actual_cue_times_music_offset_and_the_existing_rain(self):
        render = Mock(side_effect=AssertionError("rain already playing"))
        radio_door.expose(self.mix, self.bed, [self.row], self.events, SR, render)
        self.assertFalse(self.mix[:2*SR].any())
        self.assertFalse(self.mix[5*SR:].any())
        self.assertGreater(self.mix[3*SR,0], self.mix[3*SR,1])
        self.assertTrue(self.events[-1]["closed"])
        self.assertEqual(self.events[-1]["end_ms"], 4080)
        self.assertLess(np.abs(np.diff(self.mix[:,0])).max(), 1e-4)

    def test_never_invents_weather_or_opens_a_locked_door(self):
        for change in [dict(ambience="room"), dict(action_frame="reported"), dict(mode="inner"),
                       dict(space="telephone"),dict(space="exterior_open"),dict(_overlap=True)]:
            radio_door.expose(self.mix, self.bed, [dict(self.row, **change)], self.events, 0, None)
        for cue in ("door_urgent", "knock", "latch", "door_close", "book_open", "drawer_open"):
            radio_door.expose(self.mix, self.bed, [self.row], [dict(line=1,cue=cue,start_ms=1000)], 0, None)
        self.assertFalse(self.mix.any())

    def test_known_adjacent_exterior_stops_at_cut(self):
        rows = [dict(self.row, ambience="room"),
                dict(scene=2,line=2,space="harbor_open",ambience="harbor",start_frame=3*SR)]
        source = Mock(side_effect=lambda locations: np.ones(locations[0][1], dtype=np.float32)*.01)
        radio_door.expose(self.mix, self.bed, rows, self.events, 0, source)
        self.assertEqual(self.events[-1]["ambience"], "harbor")
        self.assertEqual(source.call_count, 1)
        self.assertTrue(self.mix[2*SR:3*SR].any())
        self.assertFalse(self.mix[3*SR:].any())

    def test_studio_door_cues_drive_opening_and_closing(self):
        rows, _, dry = setup(["Gel.", "Geldim."], seconds=3, space="wood_room", ambience="rain")
        rows[0]["during"] = "door_open"
        rows[1]["during"] = "door_close"
        mix, _, events = score(np.zeros((len(dry),2)), rows, "kapali", "Ev", 0, dry, self.bed)
        self.assertTrue(np.isfinite(mix).all())
        door = [e for e in events if e.get("when")=="doorway"]
        self.assertEqual(len(door),1)
        self.assertTrue(door[0]["closed"])
        self.assertEqual(door[0]["start_ms"],events[0]["start_ms"]+65)
