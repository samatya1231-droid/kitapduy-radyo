"""A glance belongs to the voice, not to shoes, props or the actor's next mark."""
import unittest
from copy import deepcopy

import numpy as np

import radio_distance as distance
import radio_motion as motion
import radio_quality
from radio_studio import SR, find_speech_valleys
from test_distance import kinds, mix, script_of
from test_knowledge import line
from test_radio_actions import setup


def play(*lines):
    script = script_of(list(lines))
    script["facing_style"] = distance.FACING_STYLE
    distance.prepare(script)
    return script


def pair(direction, **kwargs):
    return play(line("A", "Nereye gidelim?", direction=direction, **kwargs), line("B", "Kıyıya."))


def stage(script, *, duration=3, boundary="tek", overlap=False):
    lines = script["scenes"][0]["lines"]
    rows, _, voice = setup([t["text"] for t in lines], seconds=duration, space="wood_room", boundary=boundary)
    for row, t in zip(rows, lines):
        row.update(name=t["character"], mode=t["perspective"], space=t.get("space", "wood_room"),
                   action_frame=t.get("action_frame", "present"), _overlap=overlap)
    voice[:] = .08*np.sin(2*np.pi*220*np.arange(len(voice))/SR)
    for a, b in ((.5, .8), (1.88, 2.12)):
        voice[round(a*SR):round(b*SR)] = 0.
    distance.stage(script, rows, voice, find_speech_valleys, set())
    return rows


class FacingTests(unittest.TestCase):
    def test_last_question_turns_on_breath_without_delaying_walk(self):
        script = pair("Kapıya doğru yürü. Son sözde başını Can’a çevir.")
        before = deepcopy(script)
        row, reply = stage(script)
        self.assertEqual(kinds(script), ["away", "call"])
        self.assertEqual(script, before)
        m = row["motion"]
        self.assertEqual((m["kind"], row["during"]), ("to_door", "steps_wood"))
        self.assertEqual(m["start"], round(.06*3*SR))
        f = m["facing"]
        self.assertEqual(f["toward"], "Can")
        self.assertAlmostEqual((f["start"]+f["end"])/(2*SR), 2., delta=.025)
        self.assertGreater(m["end"], f["end"])
        self.assertNotIn("motion", reply)
        self.assertEqual(reply["projection"]["kind"], "call")

    def test_feet_ignore_glance_and_next_line_keeps_body_position(self):
        script = play(line("A", "Buradayım.", direction="Kapıya yürürken son soruda başını Can'a çevir."),
                      line("B", "Evet."), line("A", "Bekliyorum."))
        row, _, later = stage(script)
        m = row["motion"]
        self.assertEqual(later["motion"]["origin"], m["target"])
        self.assertNotIn("facing", later["motion"])
        frames = np.arange(3*SR)
        x, depth, off = motion.curve(row, frames)
        vx, vd, vo = motion.voice_curve(row, frames)
        np.testing.assert_array_equal(vd, depth)
        np.testing.assert_array_equal(vx[:SR], x[:SR])
        self.assertGreater(vx[-1]-x[-1], .17)
        self.assertLess(vo[-1], off[-1])
        self.assertLess(max(abs(np.diff(vx))), .001)
        walking = deepcopy(row)
        del walking["motion"]["facing"]
        noise = np.random.default_rng(4).normal(0, .1, len(frames))
        np.testing.assert_array_equal(motion.walking_sound(noise, row, "wood_room"),
                                      motion.walking_sound(noise, walking, "wood_room"))

    def test_stationary_glance_returns_without_steps(self):
        row = stage(pair("Bir an başını muhatabına çevir."))[0]
        m = row["motion"]
        self.assertEqual((m["kind"], row["during"]), ("turn", "none"))
        self.assertEqual(m["origin"], m["target"])
        pan, depth, _ = motion.voice_curve(row, np.array([0, m["facing"]["end"], 3*SR-1]))
        self.assertGreater(pan[1], pan[0])
        self.assertAlmostEqual(pan[0], pan[2])
        np.testing.assert_array_equal(depth, np.zeros(3))

    def test_sequence_arrives_before_the_turn(self):
        row = stage(pair("Kapıya yürüyüp Can'a dönerek cevap ver."))[0]
        self.assertEqual(row["during"], "steps_wood")
        self.assertEqual(row["motion"]["end"], row["motion"]["facing"]["start"])

    def test_short_direction_can_name_a_listener_while_walking(self):
        for cue in ("Kapıya yürürken Can'a dön.", "Kapıya yürü. Son sözde Can’a dön.",
                    "Kapıya yürü. Omzunun üzerinden Can'a bak.", "Kapıya yürü. Ona dön."):
            row = stage(pair(cue))[0]
            self.assertEqual(row["motion"]["kind"], "to_door")
            self.assertEqual(row["motion"]["facing"]["toward"], "Can", cue)

    def test_approach_one_person_while_looking_at_another(self):
        script = play(line("A", "Hazır mısın?", direction="Can'a yaklaş. Son sözde Ada'ya dön."),
                      line("B", "Bir dakika."), line("C", "Hazırım."))
        move = stage(script)[0]["motion"]
        self.assertEqual((move["kind"], move["toward"], move["facing"]["toward"]), ("approach", "Can", "Ada"))

    def test_three_people_alias_and_current_position(self):
        script = play(line("C", "Hazırım.", movement="far"),
                      line("B", "Sorabilirsin."), line("A", "Geldin mi?", direction="Başını Ece'ye çevir."))
        script["cast"]["C"]["aliases"] = ["Ece"]
        rows = stage(script)
        f = rows[2]["motion"]["facing"]
        self.assertEqual(f["toward"], "Ada")
        self.assertEqual((f["listener_pan"], f["listener_depth"]), rows[0]["motion"]["target"][:2])
        for cue in ("Başını çevir.", "Başını Ada'ya çevir. Başını Can'a çevir."):
            script["scenes"][0]["lines"][2]["direction"] = cue
            self.assertNotIn("motion", stage(script)[-1])

    def test_no_guess_from_dialogue_unseen_listener_and_vetoes(self):
        for cue in ("Başını dışarıya çevir.", "Başını Haydar'a çevir.", "Başını Can'a çevirme.",
                    "Pencereye dönüp cevap ver.", "Haydar'a dön.", "Arkaya dönerek konuş.",
                    "Başını çevirir gibi yap.", "Can'a dönüp cevap ver ama fısılda.", "Sözü tart."):
            script = pair(cue)
            script["scenes"][0]["lines"][0]["text"] = "Başını Can'a çevir."
            self.assertNotIn("motion", stage(script)[0], cue)
        for fields in (dict(movement="still"), dict(space="telephone"), dict(perspective="narration"),
                       dict(perspective="inner"), dict(action_frame="reported")):
            self.assertNotIn("motion", stage(pair("Başını Can'a çevir.", **fields))[0], fields)
        cue = "Başını Can'a çevir."
        for opts in (dict(overlap=True), dict(boundary="tahmini")):
            self.assertNotIn("motion", stage(pair(cue), **opts)[0])
        rows, _, voice = setup(["Dur.", "Peki."], seconds=1, space="wood_room", boundary="tek")
        rows[0].update(name="Deniz", end_frame=SR//2)
        rows[1].update(name="Can")
        distance.stage(pair(cue), rows, voice, find_speech_valleys, set())
        self.assertNotIn("motion", rows[0])
        for text in ("“Koş!” dedi.", "Ada, gel.", "Hepiniz dinleyin."):
            script = play(line("A", text, direction=cue), line("B", "Peki."), line("C", "Tamam."))
            self.assertNotIn("motion", stage(script)[0], text)
        script = play(line("B", "Peki.", movement="next_room"), line("A", "Bekle.", direction=cue))
        self.assertNotIn("motion", stage(script)[1])

    def test_no_new_projection_if_listener_already_at_door(self):
        script = play(line("B", "Buradayım.", movement="to_door"),
                      line("A", "Geliyorum.", movement="to_door"))
        self.assertEqual(kinds(script), ["away", None])

    def test_old_version_and_manual_position_win(self):
        cue = "Kapıya yürü. Son soruda başını Can'a çevir."
        old = script_of([line("A", "Gidelim mi?", direction=cue), line("B", "Kıyıya.")])
        self.assertNotIn("facing", stage(old)[0]["motion"])
        self.assertIsNone(kinds(old)[0])
        settings = {"episodes": {"1": {"events": [{"scene": 1, "line": 1, "movement": "near"}]}}}
        rows, _ = mix(pair(cue), settings)
        self.assertEqual(rows[0]["motion"]["kind"], "near")
        self.assertNotIn("facing", rows[0]["motion"])

    def test_stereo_turn_preserves_duration_and_mono_pitch(self):
        _, stereo = mix(pair("Kapıya yürü. Son soruda başını Can'a çevir."))
        _, control = mix(pair("Kapıya yürü."))
        self.assertEqual(stereo.shape, control.shape)
        # The reflection limiter measures the whole line. Require its effect
        # before the turn to stay below -80 dBFS. The dry path is tested exactly.
        np.testing.assert_allclose(stereo[:SR], control[:SR], atol=1e-4, rtol=0)
        section = slice(round(1.75*SR), round(1.95*SR))
        def balance(samples):
            left, right = np.mean(samples[section]**2, axis=0)
            return 10*np.log10(right/left)
        self.assertGreater(balance(stereo), balance(control)+.5)
        for signal in (stereo, control):
            mono = signal[section].mean(axis=1)
            self.assertEqual(np.argmax(abs(np.fft.rfft(mono)))*SR/len(mono), 220)
            self.assertTrue(np.isfinite(signal).all())

    def test_event_uses_master_clock_and_listener_is_escaped(self):
        row = stage(pair("Başını Can'a çevir."))[0]
        row.update(start_frame=SR, radio_start_ms=1500, radio_end_ms=4500)
        event = motion.event(row, SR//2)
        turn = event["facing"]
        self.assertEqual(turn["start_ms"], 1500+round(row["motion"]["facing"]["start"]*1000/SR))
        self.assertGreater(turn["pan"][1], turn["pan"][0])
        turn["toward"] = "<Can>"
        clip = "".join(radio_quality.movement_clips([row], [event]))
        self.assertIn("&lt;Can&gt;", clip)
        self.assertNotIn("<Can>", clip)
