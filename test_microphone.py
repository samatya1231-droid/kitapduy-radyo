import json
import unittest

import numpy as np

import radio_context
import radio_motion as motion
import radio_quality
from radio_profiles import MOVEMENTS, valid_cue
from radio_studio import SR, score, find_speech_valleys
from test_motion import play, level
from test_radio_actions import setup


def staged(**line):
    rows, lines, voice = setup(["Tam zamanında geldiniz. Buyurun içeri."], seconds=4,
                               name="Deniz", boundary="tek", measure=None, group=1, words=5, space="wood_room")
    lines[0].update(line)
    rows[0]["during"] = line.get("during", "none")
    voice[:] = .1*np.sin(2*np.pi*220*np.arange(len(voice))/SR)
    voice[2*SR:round(2.4*SR)] = 0
    motion.plan(rows, lines, voice, find_speech_valleys)
    out, _, events = score(np.zeros((len(voice), 2), dtype=np.float32), rows, "kapali", "Test", 0, voice)
    return rows[0], out, events


class MicrophoneTests(unittest.TestCase):
    def test_next_room_survives_turns_until_named_approach_and_resets_on_cut(self):
        rows, stereo, _ = play([
            dict(name="Ece", direction="Yan odadan seslenerek sor."), dict(name="Ömer"),
            dict(name="Ece"), dict(name="Ömer", after="door_open"),
            dict(name="Ece", direction="Ömer'e yürüyerek yaklaş."), dict(name="Ece"),
            dict(name="Ece", scene=2)])
        initial = rows[0]["motion"]
        self.assertEqual(rows[2]["motion"]["kind"], "next_room")
        self.assertEqual(initial["target"], rows[2]["motion"]["origin"])
        self.assertNotIn("motion", rows[1])
        approach = rows[4]["motion"]
        self.assertEqual(approach["origin"], initial["target"])
        self.assertEqual(approach["toward"], "Ömer")
        self.assertTrue(approach["open"])
        self.assertEqual(rows[5]["motion"]["origin"], approach["target"])
        self.assertNotIn("motion", rows[6])
        self.assertGreater(level(stereo[10*SR:12*SR])-level(stereo[4*SR:6*SR]), 3)

    def test_named_listener_can_be_silent_or_not_the_last_speaker(self):
        rows, _, _ = play([dict(name="Can", direction="Ada'ya yaklaş."), dict(name="Ada", movement="right"),
                           dict(name="Oya"), dict(name="Can", direction="Ada'nın yanına yaklaş.")])
        self.assertEqual(rows[0]["motion"]["toward"], "Ada")
        route = rows[-1]["motion"]
        self.assertGreater(route["target"][0], .2)
        self.assertAlmostEqual(abs(route["target"][0]-rows[1]["motion"]["target"][0]), .14)
        self.assertEqual(motion.event(rows[-1], 0)["toward"], "Ada")
        rows, _, _ = play([dict(name="B"), dict(name="C"), dict(name="A", direction="Ona yaklaş.")])
        self.assertNotIn("toward", rows[-1]["motion"])

    def test_continuing_scene_preserves_door_state_but_other_room_starts_fresh(self):
        rows, lines, voice = setup(["Alo."]*5, seconds=1, name="D", space="wood_room")
        lines[0]["movement"] = "next_room"
        for row, scene in zip(rows, (1, 1, 2, 2, 3)):
            row["scene"] = scene
        rows[1].update(name="Ada", after="door_open")
        rows[2]["after"] = "door_close"
        motion.plan(rows, lines, voice, find_speech_valleys, continuous={2})
        self.assertTrue(rows[2]["motion"]["open"])
        self.assertFalse(rows[3]["motion"]["open"])
        self.assertNotIn("motion", rows[4])

    def test_door_filter_tracks_the_hinge_in_the_actual_speech_gap(self):
        for cue, sign in (("door_creak_open", -1), ("door_close", 1)):
            row, _, events = staged(movement="next_room", during=cue)
            move, sound = events
            self.assertEqual(move["door_ms"], sound["start_ms"])
            self.assertTrue(1980 < move["door_ms"] < 2100)
            curve = motion.obstruction(row, np.arange(4*SR))
            self.assertGreater(sign*(curve[-1]-curve[0]), .45)
            self.assertLess(abs(np.diff(curve)).max(), .001)
            json.dumps(events, allow_nan=False)

    def test_uncued_hinge_fallback_uses_same_time_as_filter(self):
        rows, stereo, dry = play([dict(movement="behind_door", during="door_open")])
        _, _, events = score(np.zeros_like(stereo), rows, "kapali", "Test", 0, dry)
        self.assertEqual(events[0]["door_ms"], events[1]["start_ms"])
        self.assertEqual(events[1]["aligned"], "fallback")

    def test_walk_starts_on_late_pause_and_stops_on_arrival(self):
        for phrase in ("Son cümlede", "İlk cümlede"):
            row, out, events = staged(direction=phrase + " kapıya yürüyerek yaklaş.", movement="to_door")
            move, steps = events
            self.assertEqual(steps["source"], "movement")
            self.assertEqual(steps["start_ms"], move["start_ms"])
            self.assertEqual(steps["end_ms"], move["end_ms"])
            if phrase.startswith("Son"):
                self.assertTrue(2100 < move["start_ms"] < 2300)
                self.assertFalse(out[:2*SR].any())
            else:
                self.assertTrue(2100 < move["end_ms"] < 2300)
                self.assertFalse(out[3*SR:].any())
            self.assertTrue(out.any())
            self.assertEqual(row["during"], "steps_wood")

    def test_pass_by_crosses_once_gets_closer_then_recedes_in_mono(self):
        for direction, side in (("Soldan sağa geçerken söyle.", 1), ("Sağdan sola geçerken söyle.", -1)):
            rows, out, _ = play([dict(direction=direction)])
            event = motion.event(rows[0], 0)
            self.assertEqual(event["movement"], "pass_by")
            self.assertLess(event["pan"][0]*side, 0)
            self.assertGreater(event["pan"][1]*side, 0)
            self.assertLess(event["closest_depth"], 0)
            self.assertTrue(950 < event["closest_ms"] < 1060)
            mono = out.mean(axis=1)
            mid = mono[SR-3000:SR+3000]
            for part in (mono[2200:8200], mono[-8200:-2200]):
                self.assertGreater(level(mid)-level(part), 2.5)
                self.assertEqual(np.argmax(abs(np.fft.rfft(part))), np.argmax(abs(np.fft.rfft(mid))))
            self.assertGreater(np.corrcoef(out.T)[0,1], .88)
            self.assertTrue(np.isfinite(out).all())

    def test_lean_only_changes_distance_temporarily_with_no_steps(self):
        rows, out, _ = play([dict(direction="Öne eğilip doğrul."), {}])
        m = rows[0]["motion"]
        self.assertEqual(m["kind"], "lean_in")
        self.assertEqual(m["origin"], m["target"])
        self.assertNotIn("motion", rows[1])
        self.assertEqual(rows[0]["during"], "none")
        early, middle, late = (out[a:a+4800].mean(axis=1) for a in (2600, SR-2400, 2*SR-7400))
        self.assertLess(abs(level(late)-level(early)), .6)
        self.assertTrue(1 < level(middle)-level(early) < 3.4)
        rows = play([dict(movement="to_door"), dict(movement="lean_in")])[0]
        self.assertGreater(motion.event(rows[1], 0)["closest_depth"], 0)

    def test_new_cues_do_not_move_narrator_witness_or_phone(self):
        for kind in ("lean_in", "pass_by"):
            self.assertIn(kind, MOVEMENTS)
            self.assertTrue(valid_cue("movement", kind))
            for case in (dict(mode="inner"), dict(mode="narration"), dict(space="telephone")):
                self.assertNotIn("motion", play([dict(movement=kind, **case)])[0][0])
        rows, lines, voice = setup(["Dün gece önümden geçti."], seconds=2, name="Ada", space="wood_room")
        lines[0]["movement"] = "pass_by"
        radio_context.apply({"scenes": [{"lines": lines}]}, rows, {})
        motion.plan(rows, lines, voice, find_speech_valleys)
        self.assertNotIn("motion", rows[0])
        for cue in ("Öne eğilme.", "Sanki önünden geçerken söyler gibi.", "Biraz yaklaşma."):
            self.assertNotIn("motion", play([dict(direction=cue)])[0][0])

    def test_distance_clip_uses_safe_name_and_master_clock(self):
        rows, _, _ = play([dict(name="A<B", movement="approach", direction="Ada'ya yaklaş."), dict(name="Ada")])
        event = motion.event(rows[0], SR)
        self.assertEqual(event["start_ms"], 1120)
        event["toward"] = "<Ada>"
        rows[0].update(radio_start_ms=1000, radio_end_ms=3000)
        page = "".join(radio_quality.movement_clips(rows, [event]))
        self.assertIn("&lt;Ada&gt;", page)
        self.assertNotIn("<Ada>", page)
