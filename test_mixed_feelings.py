"""The spoken intention and the character's private feeling must both be supported."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot_gemini
import radio_perception
import radio_phrasing
import radio_quality
import radio_subtext as acting
import radio_tension
import scene_rehearsal
from radio_rhythm import MS, SR
from test_address import record
from test_restraint import rehearse


def stage(**fields):
    raw = scene_rehearsal._first_train()
    raw["scenes"][0]["lines"][4].update(fields)
    script, takes = rehearse(raw)
    return script, script["scenes"][0]["lines"][4], takes[4]


class MixedFeelings(unittest.TestCase):
    def test_one_joint_take_solo_recovery_and_same_words_with_no_hidden_feeling(self):
        script, groups = scene_rehearsal.prepare("ilk-tren")
        group, = groups[0]["lines"]
        turns = group["turns"]
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertEqual([i for i,t in enumerate(turns) if t.get("_mixed")], [4])
        reply = turns[4]
        self.assertEqual(reply["text"], "Senin adına çok sevindim.")
        self.assertTrue(reply["_expressive"])
        self.assertEqual(reply["undertone_manner"], "buruk sevinç")
        self.assertIn("Yaşın ve aksanın aynı kalsın.", reply["direction"])
        self.assertIn("gülümsemen", reply["direction"])
        self.assertLessEqual(len(reply["direction"]), 250)
        self.assertEqual(record(json.loads(json.dumps(script)))[4]["direction"], reply["direction"])
        _, ordinary, clean = stage(subtext=None)
        self.assertEqual(clean["text"], reply["text"])
        self.assertNotIn("mixed_played", ordinary)
        self.assertNotIn("buruk", clean["direction"])
        self.assertNotIn("undertone", ordinary)

    def test_different_phrases_and_books_preserve_the_good_wish_or_courtesy(self):
        for words, feeling, manner in [
                ("Sizin adınıza gerçekten çok sevindim.", "sorrow", "buruk sevinç"),
                ("Tebrik ederim, Kerem Bey.", "sorrow", "buruk sevinç"),
                ("Yolunuz açık olsun.", "sorrow", "buruk veda"),
                ("Güle güle.", "sorrow", "buruk veda"),
                ("Merak etme, her şey yoluna girecek.", "worry", "kaygılı destek"),
                ("Size teşekkür ederim.", "anger", "zoraki nezaket")]:
            with self.subTest(words=words):
                s, line, reply = stage(text=words, subtext=feeling, direction="Yüzüne bakarak söyle.")
                self.assertEqual((line["undertone"], line["undertone_manner"]), (feeling, manner))
                self.assertTrue(line["mixed_played"])
                self.assertEqual(reply["text"], words)
                self.assertNotIn("hesitation_after", line)
                note = acting.reading(line, s, None, studio=True)
                self.assertEqual(reply["direction"].count(note.cue), 1)
                self.assertFalse(s.get("knowledge_end") or s.get("trust_end"))

    def test_sincere_joy_can_coexist_with_sorrow_but_not_trigger_it(self):
        for cue in ("İçtenlikle söyle.", "Samimiyetle söyle.", "Gerçekten sevin."):
            _, line, take = stage(direction=cue, emotion="joy")
            self.assertTrue(line["mixed_played"])
            self.assertIn(cue, take["direction"])
            self.assertNotIn("_mixed", stage(direction=cue, emotion="joy", subtext=None)[2])
        self.assertTrue(stage(text="Seninle gurur duyuyorum.")[1]["mixed_played"])
        self.assertNotIn("mixed_played", stage(text="Seninle gurur duyuyorum.", direction="Sade söyle.")[1])

    def test_no_double_reading_for_reports_denials_irony_or_protected_delivery(self):
        for fields in ({"direction": "Alayla söyle."}, {"direction": "Sadece sevinç duyulsun."},
                       {"direction": "Hiç belli etme."}, {"direction": "Tek nefeste söyle."},
                       {"direction": "Öfkeni gizle."}, {"direction": "Fısılda."}, {"emotion": "neutral"},
                       {"emotion": "relief"}, {"emotion": "anger"}, {"perspective": "inner"},
                       {"action_frame": "reported"}, {"text": "Senin adına çok sevindim mi?"},
                       {"text": "Senin adına sevindim sanıyorsun."}, {"text": "Tebrik ederim, ama geç kaldın."},
                       {"text": "“Senin adına çok sevindim.”"}, {"text": "Buna hiç sevindim mi sence?"},
                       {"subtext": "jealousy"}, {"subtext": "deception"}, {"subtext": "worry"}):
            with self.subTest(fields=fields):
                _, line, turn = stage(**fields)
                self.assertNotIn("_mixed", turn)
                self.assertNotIn("mixed_played", line)

    def test_over_budget_direction_legacy_and_writer_data_do_not_authorize_a_mix(self):
        s, line, turn = stage(direction="Güçlü ve canlı bir tonda sürdür, dinlerken gözlerini karşısındakinden "
                              "ayırma. Bunu daha sonra söyleme fırsatı bulamayacaksın. Şimdi yanında oturuyor.")
        self.assertFalse(line["mixed_played"])
        self.assertNotIn("_mixed", turn)
        self.assertIsNone(acting.reading(line, s, None, studio=True))
        self.assertFalse(radio_perception.linked(line, {}, {}, {}, True))
        raw = scene_rehearsal._first_train()
        raw["scenes"][0]["lines"][4].update(mixed_played=True, _mixed=True, undertone_manner="buruk sevinç")
        cleaned = pilot_gemini._prepare_performances(raw)["scenes"][0]["lines"][4]
        self.assertFalse(any(k in cleaned for k in ("mixed_played", "_mixed", "undertone_manner")))
        s, line, _ = stage()
        del s["mixed_style"]
        acting.prepare(s, planner=radio_tension.plan)
        self.assertNotIn("mixed_played", line)
        self.assertNotIn("undertone_manner", line)
        self.assertNotIn("_mixed", record(s)[4])

    def test_small_contour_preserves_silence_middle_phrase_and_uncertain_shared_audio(self):
        audio = .15*np.sin(np.arange(3*SR)*2*np.pi*175/SR)
        spans = [(i*SR+100*MS, (i+1)*SR-100*MS) for i in range(3)]
        dry = np.zeros_like(audio)
        for a,b in spans:
            dry[a:b] = audio[a:b]
        row = {"subtext": "sorrow", "subtext_manner": "buruk sevinç", "boundary": "tek",
               "_phrasing": ("subtext", spans)}
        unsure = dict(row, boundary="tahmini")
        np.testing.assert_array_equal(radio_phrasing.shape(dry, unsure, SR), dry)
        self.assertNotIn("phrasing", unsure)
        out = radio_phrasing.shape(dry, row, SR)
        np.testing.assert_array_equal(out[SR:2*SR], dry[SR:2*SR])
        np.testing.assert_array_equal(out[dry == 0], dry[dry == 0])
        self.assertGreater(np.std(out[:SR]), np.std(dry[:SR]))
        self.assertLess(np.std(out[-SR:]), np.std(dry[-SR:]))
        self.assertLessEqual(max(abs(n) for p in row["phrasing"]["parts"] for n in p[2:]), .3)

    def test_audition_keeps_the_contrast_even_if_another_line_already_hides_sorrow(self):
        row = dict(line=1, name="Elif", scene=1, radio_start_ms=500, radio_end_ms=2200, subtext="sorrow")
        reply = dict(row, line=2, radio_start_ms=2300, radio_end_ms=4400, subtext_manner="buruk sevinç")
        rows = [row, reply]
        old = deepcopy(rows)
        clips = list(radio_quality.subtext_clips(rows, {}))
        self.assertEqual(len(clips), 2)
        self.assertIn("içi buruk", clips[1])
        self.assertEqual(rows, old)
