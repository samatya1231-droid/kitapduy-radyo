import unittest
from copy import deepcopy

import numpy as np

import radio_motion as motion
from radio_profiles import apply_production_cues, validate_production_settings
from radio_studio import SR, find_speech_valleys, score
from radio_tone import direct
from test_radio_actions import setup


def play(parts):
    rows, lines, signal = setup([x.get("text", "Buradayım.") for x in parts], seconds=2)
    for r, line, part in zip(rows, lines, parts):
        line.update(part)
        r.update(name=part.get("name", "Holmes"), measure=None, boundary="tek", words=4,
                 space="wood_room")
        for k in ("scene", "space", "mode", "after", "during", "boundary"):
            if k in part:
                r[k] = part[k]
    t = np.arange(len(signal))/SR
    signal[:] = .12*np.sin(2*np.pi*220*t) + .035*np.cos(2*np.pi*3850*t)
    original = deepcopy(lines)
    motion.plan(rows, lines, signal, find_speech_valleys)
    assert lines == original
    out = np.stack([signal, signal], axis=1)
    direct(out, rows, {})
    return rows, out, signal


def level(x):
    return 20*np.log10(np.std(x)+1e-12)


class ActorMotion(unittest.TestCase):
    def test_reverse_reply_order_does_not_swap_actor_sides(self):
        rows, _, _ = play([dict(name="Ada"), dict(name="Ali"),
                           dict(scene=2, name="Ali"), dict(scene=2, name="Ada")])
        self.assertEqual(rows[0]["_seat"], rows[3]["_seat"])
        self.assertEqual(rows[1]["_seat"], rows[2]["_seat"])
        self.assertLess(rows[2]["_seat"] * rows[3]["_seat"], 0)

    def test_new_speaker_does_not_take_a_returning_voice_position(self):
        rows, _, _ = play([dict(name="Ada", movement="right"), dict(name="Ali"),
                           dict(scene=2, name="Ece"), dict(scene=2, name="Ada"),
                           dict(scene=2, name="Ali")])
        self.assertEqual(rows[0]["_seat"], rows[3]["_seat"])
        self.assertEqual(rows[1]["_seat"], rows[4]["_seat"])
        self.assertEqual(len({r["_seat"] for r in rows[2:]}), 3)
        self.assertNotIn("motion", rows[3])

    def test_walk_away_and_approach_keep_mono_and_pitch(self):
        for kind, direction in (("away", -1), ("approach", 1)):
            rows, out, dry = play([dict(movement=kind)])
            mono = out.mean(axis=1)
            head, tail = mono[4000:10000], mono[-10000:-4000]
            change = (level(tail) - level(head))*direction
            self.assertTrue(1.6 < change < 5, (kind, change))
            self.assertEqual(len(mono), len(dry))
            for region in [head, tail]:
                self.assertEqual(np.argmax(abs(np.fft.rfft(region))), 55)
            self.assertGreater(np.corrcoef(out.T)[0,1], .93)
            self.assertTrue(np.isfinite(out).all())

    def test_pose_continues_after_reply_but_resets_across_scenes(self):
        rows, _, _ = play([dict(movement="right"), dict(name="Watson"), {},
                           dict(direction="Watson'a dönerek söyle."), dict(scene=2)])
        self.assertEqual(rows[2]["motion"]["origin"], rows[0]["motion"]["target"])
        self.assertEqual(rows[3]["motion"]["kind"], "turn")
        self.assertLess(rows[3]["motion"]["target"][0], rows[2]["motion"]["target"][0])
        self.assertNotIn("motion", rows[4])

    def test_dialogue_address_and_no_false_moves(self):
        rows, out, _ = play([dict(before="knock"), dict(name="Hizmetçi"),
                              dict(text="Uyumuştur. Şu kapıyı sen bir denesene."),
                              dict(name="Hizmetçi", direction="Son anda harekete geç."),
                              dict(text="Çabuk! Ne duruyorsun?", after="running")])
        self.assertEqual(rows[0]["motion"]["kind"], "face_door")
        self.assertEqual(rows[2]["motion"]["kind"], "turn")
        self.assertEqual(rows[4]["_run_pan"], rows[3]["motion"]["target"][0])
        self.assertEqual(rows[4]["motion"]["kind"], "turn")
        for line in [dict(text="Kapıya git!"), dict(text="Merdiveni çıktı."),
                     dict(direction="Uzaklaşır gibi yap."), dict(direction="Yerinde kal. Kapıya dön."),
                     dict(movement="still", before="knock"), dict(movement="invalid"),
                     dict(movement="away", space="telephone")]:
            self.assertNotIn("motion", play([line])[0][0])

    def test_narration_and_thought_are_centered_even_while_remembering_a_walk(self):
        for mode in ("narration","inner"):
            rows, audio, _ = play([dict(text="Yanına geliyorum.", movement="left", during="steps", mode=mode)])
            self.assertNotIn("motion", rows[0])
            np.testing.assert_array_equal(audio[:,0], audio[:,1])

    def test_scripted_motion_and_footsteps_travel_together(self):
        rows, audio, dry = play([dict(movement="right", during="steps_corridor")])
        mix, _, events = score(np.zeros_like(audio), rows, "kapali", "demo", 0, dry)
        self.assertEqual([e["when"] for e in events], ["movement", "during"])
        for stereo in (mix, audio):
            self.assertGreater(np.std(stereo[-12000:,1]), np.std(stereo[-12000:,0]))
            self.assertLess(np.std(stereo[3000:9000,1]), np.std(stereo[3000:9000,0]))
        self.assertLessEqual(events[0]["end_ms"], 2000)
        self.assertTrue(np.array_equal(audio,play([dict(movement="right", during="steps_corridor")])[1]))

    def test_turn_prefers_a_real_pause(self):
        dry = np.full(2*SR, .1)
        dry[SR:SR+4800] = 0
        a,b = motion.window(dry,"turn",.52,find_speech_valleys)
        self.assertAlmostEqual((a+b)/(2*SR), 1.1, places=2)

    def test_approximate_boundaries_reduce_motion(self):
        exact = play([dict(movement="away")])[0][0]
        joint = play([dict(movement="away", boundary="tahmini")])[0][0]
        t = np.array([2*SR])
        self.assertLess(motion.curve(joint,t)[1][0], motion.curve(exact,t)[1][0])

    def test_production_note_can_override_without_editing_words(self):
        cue = dict(scene=1,line=1,movement="to_door",text="Haydi.")
        cfg = dict(episodes={"1":{"events":[cue]}})
        script = {"scenes":[{"lines":[dict(text="Haydi.")]}]}
        apply_production_cues(script,validate_production_settings(cfg))
        self.assertEqual(script["scenes"][0]["lines"][0],dict(text="Haydi.",movement="to_door"))
        for bad in ["not_a_move", "after", {}, None]:
            cue["movement"] = bad
            with self.assertRaises(ValueError):
                validate_production_settings(cfg)
