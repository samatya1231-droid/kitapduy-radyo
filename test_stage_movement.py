"""Exercise the same physical cues in the booth, stereo studio and mono fold-down."""
import unittest
from copy import deepcopy

import numpy as np

import radio_distance as distance
import radio_foley
import radio_motion as motion
import radio_quality
from radio_studio import SR, score
from test_distance import kinds, mix
from test_facing import line, pair, play, stage
from test_motion import level


def prepare(script):
    script["movement_style"] = distance.MOVEMENT_STYLE
    distance.prepare(script)
    return script


class StageMovementTests(unittest.TestCase):
    def test_walk_to_window_then_turn_at_listener_without_moving_feet(self):
        script = prepare(play(line("A", "Buradan görüyor musun?",
                                   direction="Pencereye yürüyüp son soruda başını Can'a çevir."),
                              line("B", "Evet."), line("A", "Tamam.")))
        original = deepcopy(script)
        row, reply, later = stage(script)
        self.assertEqual(script, original)
        self.assertEqual(kinds(script), ["away", "call", "far"])
        move = row["motion"]
        self.assertEqual(move["kind"], "to_window")
        self.assertEqual(move["facing"]["toward"], "Can")
        self.assertEqual(move["end"], move["facing"]["start"])
        self.assertEqual(move["target"], later["motion"]["origin"])
        self.assertNotIn("facing", later["motion"])
        self.assertEqual((row["during"], reply["during"], later["during"]), ("steps_wood", "none", "none"))
        t = np.arange(move["end"], 3*SR)
        feet = motion.curve(row, t)
        head = motion.voice_curve(row, t)
        np.testing.assert_array_equal(feet[1], head[1])
        self.assertEqual(np.ptp(feet[0]), 0.)
        self.assertGreater(np.ptp(head[0]), .02)
        self.assertLess(head[2][-1], feet[2][-1])

    def test_looking_is_not_walking_and_keeps_character_side(self):
        for cue, focus in [("Son sözde bakışı rafa yönelt.", "raf"),
                           ("Bir an başını pencereye çevir.", "pencere"),
                           ("Arkanı dönerek konuş.", "arka")]:
            row = stage(prepare(pair(cue)))[0]
            row["dialogue_contrast"] = {"pan": -.32, "tilt_db": -1.4}
            self.assertEqual(row["during"], "none")
            self.assertEqual(row["motion"]["origin"], row["motion"]["target"])
            x, _, axis = motion.voice_curve(row, np.arange(3*SR))
            self.assertAlmostEqual(x[0], -.32)
            self.assertTrue(np.all(x < 0.))
            self.assertLess(np.max(np.abs(np.diff(x))), .001)
            self.assertGreater(axis.max(), .6)
            if focus == "pencere":
                self.assertAlmostEqual(x[-1], x[0])
            event = motion.event(row, SR)
            self.assertEqual(event["facing"]["toward"], focus)
            self.assertTrue(event["facing"]["object"])
            row.update(radio_start_ms=1000, radio_end_ms=4000)
            self.assertIn(focus, "".join(radio_quality.movement_clips([row], [event])))

    def test_bending_then_straightening_preserves_pitch_and_changes_mono_level(self):
        rows, stereo = mix(prepare(pair("Eğilerek aceleyle özür dile.")))
        m = rows[0]["motion"]
        self.assertEqual(m["kind"], "bend")
        self.assertEqual(rows[0]["during"], "none")
        self.assertEqual(m["origin"], m["target"])
        mono = stereo[:2*SR].mean(axis=1)
        down = mono[15000:19800]
        upright = mono[42000:46800]
        self.assertGreater(level(upright)-level(down), 1.)
        for part in (down, upright):
            self.assertEqual(np.argmax(abs(np.fft.rfft(part)))*SR/len(part), 220.)
        self.assertTrue(np.isfinite(stereo).all())

    def test_one_actor_approaches_another_by_alias(self):
        script = play(line("A", "Duyuyor musun?", direction="Ece'ye doğru yürüyüp yaklaş."),
                      line("B", "Evet."), line("C", "Duyuyorum."))
        script["cast"]["C"]["aliases"] = ["Ece"]
        prepare(script)
        rows = stage(script)
        self.assertEqual(rows[0]["motion"]["toward"], "Ada")
        self.assertEqual(rows[0]["projection"]["listener"], "Ada")
        self.assertEqual(rows[0]["during"], "steps_wood")
        self.assertEqual(stage(prepare(pair("Ona bir adım yaklaş.")))[0]["during"], "none")
        script["scenes"][0]["lines"][0]["direction"] = "Ona doğru yürüyüp yaklaş."
        self.assertNotIn("motion", stage(prepare(script))[0])

    def test_no_script_reinterpretation_or_unwanted_step(self):
        self.assertNotIn("motion", stage(pair("Pencereye yürüyüp konuş."))[0])
        for cue in ("Yere eğilme.", "Sanki pencereye yürüyormuş gibi konuş.", "Pencereye yürüme.",
                    "Arkanı dönme.", "Başını rafa çevirme.", "‘Pencereye git’ diye seslen.",
                    "Pencereye bak. Sonra masaya bak.", "Sözü tart."):
            script = pair(cue)
            script["scenes"][0]["lines"][0]["text"] = "Pencereye yürü. Arkanı dön."
            self.assertNotIn("motion", stage(prepare(script))[0], cue)
        for opts in (dict(perspective="inner"), dict(perspective="narration"), dict(space="telephone"),
                     dict(movement="still"), dict(action_frame="reported"), dict(space="exterior_open")):
            self.assertNotIn("motion", stage(prepare(pair("Pencereye yürü.", **opts)))[0])
        for opts in (dict(overlap=True), dict(boundary="tahmini")):
            self.assertNotIn("motion", stage(prepare(pair("Son sözde başını rafa çevir.")), **opts)[0])

    def test_walk_has_a_bounded_non_looping_route_with_synchronised_steps(self):
        rows = stage(prepare(pair("Pencereye yürü.")), duration=8)
        row = rows[0]
        m = row["motion"]
        self.assertLessEqual(m["end"]-m["start"], round(3.65*SR))
        frames = m["end"]-m["start"]
        audio, surface = radio_foley.actor_steps(row, "yol", frames)
        self.assertEqual(surface, "wood")
        np.testing.assert_array_equal(audio, radio_foley.actor_steps(row, "yol", frames)[0])
        self.assertFalse(np.any(audio[:SR//12]))
        self.assertFalse(np.any(audio[-SR//13:]))
        self.assertFalse(np.array_equal(audio[:SR], audio[2*SR:3*SR]))
        _, _, events = score(np.zeros((16*SR, 2), np.float32), rows, "kapali", "yol", 0,
                             voice_mono=np.zeros(16*SR, np.float32))
        step, = [e for e in events if e.get("when") == "during"]
        self.assertEqual(step["end_ms"], round(m["end"]*1000/SR))
        self.assertEqual(step["surface"], surface)
