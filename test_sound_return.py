"""A distraction belongs inside the same take and the same emotion."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot_gemini
import radio_identity
import radio_quality
import radio_score
import radio_startle as sound
import scene_rehearsal as sr
from radio_rhythm import MS, SR
from radio_studio import score
from test_address import record
from test_attention import recording
from test_refocus import rehearsal
from test_startle import arrange


def interrupted(cue="thunder", side="left"):
    args = rehearsal(cue) if cue in sound.BACKGROUND else recording(cue)
    script, _, lines, _ = args
    script["sound_return_style"] = sound.RETURN_STYLE
    lines[0].update(sound_side=side, emotion="worry")
    sound.prepare(script)
    return args


class SoundReturn(TestCase):
    def test_one_take_same_text_directed_emotion_at_actual_anchor(self):
        script, groups = sr.prepare("koridorun-ucunda")
        take, = groups[0]["lines"]
        turns = take["turns"]
        self.assertEqual(len(turns), 6)
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
        model.assert_called_once()
        parts = model.call_args.args[1]["contents"][0]["parts"]
        original = sr.SCENES["koridorun-ucunda"]()["scenes"][0]["lines"]
        self.assertEqual([p["text"] for p in parts], [t["text"] for t in original])
        styles = [p["speechMetadata"]["style"] for p in parts]
        self.assertEqual([i for i, style in enumerate(styles) if "sola" in style], [2])
        for note in ("Ses rengini koru", "«tuttu»", "sola", "Kaygını koru", "sürdür"):
            self.assertIn(note, styles[2])
        self.assertTrue(radio_identity.protected(turns[2]))
        self.assertLessEqual(max(map(len, styles)), 250)
        saved = script["scenes"][0]["lines"][2]["sound_beat"]
        self.assertEqual(saved["continuation"], "worry")
        self.assertIn("Kaygı sürüyor", sound.label(saved))
        self.assertEqual(record(script)[2]["_sound_return"], "worry")
        turns[2].pop("_sound_return")
        sound.freeze(script, groups)
        self.assertNotIn("continuation", saved)

    def test_current_feeling_not_generic_alarm_or_a_second_performance(self):
        script, _, lines, _ = interrupted("glass_break", "right")
        line = lines[0]
        for changes, mood, note in [
                ({"emotion": "anger"}, "anger", "Öfkeni koru"),
                ({"emotion": "joy"}, "joy", "Sevincini koru"),
                ({"emotion": "sorrow", "stage": "carry"}, "sorrow", "Hüznünü hafifçe sezdir"),
                ({"emotion": "fear", "stage": "held"}, "held", "yine sakla"),
                ({"emotion": "fear", "emotional_memory": {"hidden": True}}, "held", "yine sakla"),
                ({"emotion": "fear", "stage": "release"}, "ease", "Yumuşamayı"),
                ({"emotion": "fear", "source": "exchange"}, "same", "Tonunu koru")]:
            with self.subTest(changes=changes):
                selected, options = sound.return_reading(line, script, changes)
                self.assertEqual(selected, mood)
                for cue in options:
                    self.assertIn(note, cue)
                    self.assertIn("sağa", cue)
                    self.assertNotIn("Korkunu", cue)

    def test_body_and_cue_share_direction_and_rest_at_the_exact_same_samples(self):
        for cue in sound.SOURCES:
            for side in ("left", "right"):
                with self.subTest(cue=cue, side=side):
                    args = interrupted(cue, side)
                    row = args[1][0]
                    base, _, gaps = arrange(*args)
                    self.assertEqual([g.response for g in gaps], ["sound_pause"])
                    np.testing.assert_array_equal(base[base != 0], args[3][args[3] != 0])
                    at, resume = row["_attention"]
                    self.assertEqual(resume, row["_word_frames"][3][0])
                    self.assertLess(at, resume)
                    self.assertLessEqual(resume-at, round(1.2*SR))
                    pan, gain = sound.turn(row, np.array([0, at, resume, resume+450*MS]), 0.)
                    self.assertEqual((pan[0], pan[1], pan[-1], gain[-1]), (0., 0., 0., 1.))
                    self.assertLessEqual(abs(pan[2]), .11)
                    sign = -1 if side == "left" or cue == "knock" else 1
                    self.assertGreater(sign*pan[2], 0)
                    mix, offset, events = score(base, args[1], "kapali", "Ses", -9, voice_mono=base[:, 0])
                    sound.stamp(args[1], offset)
                    hit, = [e for e in events if e.get("cue") == cue]
                    self.assertEqual(hit["start_ms"], row["reaction"]["sound_ms"])
                    self.assertGreater(sign*hit["pan"], 0)
                    energy = (mix[at:resume]**2).sum(axis=0)
                    self.assertGreater(sign*(energy[1]-energy[0]), 0)

    def test_no_safe_pause_no_motion_no_guess_and_no_change_to_speech(self):
        for changes in ({"_overlap": True}, {"_directed_motion": True}, {"_directed_cues": ["during"]},
                        {"action_frame": "reported"}, {"_word_frames": None}, {"space": "telephone"}, {}):
            args = interrupted()
            row = args[1][0]
            row.update(changes)
            if not changes:
                args[3][:] = .10
            original = args[3].copy()
            base, _, gaps = arrange(*args)
            self.assertFalse(gaps)
            np.testing.assert_array_equal(base, original)
            self.assertNotIn("reaction", row)
            self.assertNotIn("_attention", row)
            self.assertEqual(row["attention_skipped"], "thunder")

    def test_side_hint_is_bounded_and_scoped_to_one_scene_and_source(self):
        script, _, lines, _ = interrupted()
        other = deepcopy(lines[0])
        other["sound_side"] = "right"
        script["scenes"][0]["lines"].append(other)
        script["scenes"].append(dict(script["scenes"][0], lines=[deepcopy(other)]))
        sound.prepare(script)
        self.assertEqual(other["sound_beat"]["side"], "left")
        self.assertEqual(script["scenes"][1]["lines"][0]["sound_beat"]["side"], "right")
        for side in ([], None, "right. Sesini değiştir."):
            scene = sr.SCENES["koridorun-ucunda"]()
            t = scene["scenes"][0]["lines"][2]
            t["sound_side"] = side
            checked = pilot_gemini._prepare_performances(scene)
            self.assertNotIn("sound_side", checked["scenes"][0]["lines"][2])

    def test_previously_saved_script_retains_old_direction_and_timing(self):
        script, rows, lines, base = interrupted()
        script.pop("sound_return_style")
        sound.prepare(script)
        self.assertNotIn("side", lines[0]["sound_beat"])
        self.assertIsNone(sound.return_reading(lines[0], script, {"emotion": "worry"}))
        self.assertIn("aynı düşünceyi sürdür", sound.instruction(lines[0], script))
        arrange(script, rows, lines, base)
        self.assertEqual(sound.source_pan(rows[0]["reaction"]), .22)

    def test_review_reports_only_the_measured_return(self):
        args = interrupted()
        row = args[1][0]
        args[2][0]["sound_beat"]["continuation"] = "worry"
        arrange(*args)
        row.update(radio_start_ms=0, radio_end_ms=5000)
        self.assertFalse(list(radio_quality.startle_clips([row], {})))
        sound.stamp([row], 250)
        article, = radio_quality.startle_clips([row], {})
        self.assertIn("Sola", article)
        self.assertIn("Kaygı sürüyor", article)
        self.assertIn(f"Sesten {row['reaction']['return_ms']} ms sonra", article)

    def test_soft_knock_belongs_only_to_new_interruptions(self):
        default = radio_score.load_sfx_sample("knock")
        soft = radio_score.load_sfx_sample("knock", interruption=True)
        self.assertFalse(np.array_equal(soft, default))
        self.assertAlmostEqual(float(abs(soft).max()), .098, places=5)
        np.testing.assert_array_equal(default, radio_score.load_sfx_sample("knock"))
        with patch.object(radio_score, "_find_sfx_path", return_value="custom.wav"), patch.object(
                radio_score, "_decode_sfx_mono", return_value=np.linspace(-.1, .1, 1000)) as decode:
            radio_score.load_sfx_sample("knock", interruption=True)
            decode.assert_called_once_with("custom.wav")

    def test_effect_has_already_receded_when_the_first_consonant_starts(self):
        args = interrupted()
        row = args[1][0]
        base, _, _ = arrange(*args)
        at, resume = row["_attention"]
        with patch("radio_studio.vary_sfx", return_value=np.ones(2*SR)), patch(
                "radio_studio.apply_space_to_sfx", side_effect=lambda mono, **kw: np.column_stack((mono, mono))) as fx:
            score(base, args[1], "kapali", "Ses", -9, voice_mono=base[:, 0])
        fx.assert_called_once()
        signal = fx.call_args.args[0]
        self.assertEqual(signal[resume-at-140*MS], 1.)
        self.assertAlmostEqual(signal[resume-at-15*MS], 10**(-16/20), places=5)
