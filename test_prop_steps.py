"""Exercise the actor, room, prop tracker and actual rendered effects without TTS."""
import re
import unittest
from unittest.mock import patch

import numpy as np

import radio_foley
import radio_prop_steps as steps
import radio_props
import radio_quality
from radio_space import DOOR_SIDE
from radio_wordmarks import words
from test_props import play


def timed(text):
    clock = [(w.start(), w.end(), 12000*(i+1), 12000*(i+1)+9600, "word")
             for i, w in enumerate(re.finditer(r"\S+", words(text)))]
    return dict(text=text, _clock=clock)


class Handling(unittest.TestCase):
    def test_keys_and_door_one_sentence_with_a_real_clip_for_each_verb(self):
        text = "Anahtarı cebimden çıkardım, kilide soktum, çevirdim ve kapıyı açtım."
        _, notes, events, mix = play(timed(text), seconds=6)
        self.assertEqual([e["cue"] for e in events], ["pocket_keys", "key_insert", "key_turn", "open"])
        self.assertEqual([e["word_index"] for e in events], [3, 5, 6, 9])
        for e in events:
            self.assertEqual(e["timing"], "word")
            self.assertTrue(e["word_start_ms"] <= e["start_ms"] <= e["word_end_ms"])
            self.assertGreater(np.max(abs(mix[24*e["start_ms"]:24*e["end_ms"]])), .02)
        self.assertTrue(all(a["end_ms"] < b["start_ms"] for a, b in zip(events, events[1:])))
        self.assertEqual([n["place"] for n in notes], ["pocket", "lock", "lock"])
        self.assertEqual(events[1]["pan"], [DOOR_SIDE]*2)
        self.assertEqual(events[2]["pan"], events[1]["pan"])
        self.assertTrue(np.all(np.isfinite(mix)))
        self.assertLess(np.max(abs(mix)), .5)

    def test_across_lines_prevent_repeats_and_impossible_pocket(self):
        _, notes, events, _ = play("Cebimden anahtarı çıkardım.", "Kilide taktım.", "Çevirdim.",
                                   "Anahtarı çevirdim.", "Anahtarı cebime koydum.",
                                   "Anahtarı kilitten çekip cebime koydum.", "Anahtarı kilide soktum.")
        self.assertEqual([e["action"] for e in events], ["unpack", "insert", "twist", "remove", "pocket"])
        self.assertEqual([n["status"] for n in notes if n["status"] != "mixed"],
                         ["turned", "inserted", "pocketed"])
        self.assertEqual({e["sequence"] for e in events}, {1})

    def test_narration_and_handoff_keep_the_correct_actor(self):
        _, notes, events, _ = play("Anahtarı cebimden çıkarıp Can'a verdim.", "Anahtarı kilide soktum.",
                                   dict(name="Anlatıcı", mode="narration",
                                        text="Can anahtarı kilide takıp çevirdi."),
                                   dict(name="Can", text="Kilitten çektim."))
        self.assertEqual(notes[2]["status"], "other_holder")
        self.assertEqual([(e["action"], e["actor"]) for e in events],
                         [("unpack", "Deniz"), ("pass", "Deniz"), ("insert", "Can"),
                          ("twist", "Can"), ("remove", "Can")])

    def test_do_not_synthesize_missing_steps(self):
        _, _, events, _ = play("Anahtarı cebimden çıkardım.", "Kapıyı açtım.")
        self.assertEqual([e["cue"] for e in events], ["pocket_keys", "open"])
        for other in [dict(name="Ada", text="Çevirdim."), dict(text="Çevirdim.", scene=2),
                      "Sayfayı çevirdim.", "Başımı çevirdim.", "Kapının kolunu çevirdim."]:
            self.assertNotIn("twist", [e.get("action") for e in play("Anahtarı kilide soktum.", other)[2]])
        self.assertFalse(play("Kilide soktum.", "Çevirdim.", "İçinden çıkardım.")[2])

    def test_offstage_orders_and_negations_are_quiet(self):
        for line in ("Anahtarı kilide sok.", "Zarfı aç!", "Anahtarı kilide soktum mu?",
                     "Anahtarı kilide sokup çevirmedim.", "Mektubu zarftan çıkarmadım.",
                     "Mektubu açmadım.", "Anahtarı kilide soktuğumu hayal ettim.",
                     "Dün anahtarı kilide soktum.", "Anahtarı kilide soktum diye bağırdı.",
                     "“Zarfı açtım,” diye fısıldadı.", "Anahtarı kilide sokacağım.",
                     dict(text="Zarfı açtım.", mode="inner"), dict(text="Zarfı açtım.", action_frame="reported"),
                     dict(text="Mektubu açtım.", reply_alignment="uncertain"),
                     dict(text="Anahtarı çevirdim.", space="telephone")):
            with self.subTest(line=line):
                self.assertFalse(play(line)[2])

    def test_staged_action_and_manual_reservations(self):
        _, _, sounds, _ = play(dict(text="Bütün gece buradaydım.", direction="Anahtarı kilide sok."),
                               dict(text="Şimdi içeri girebiliriz.", direction="Anahtarı çevir."))
        self.assertEqual([e["cue"] for e in sounds], ["key_insert", "key_turn"])
        self.assertTrue(all(e["staged"] for e in sounds))
        text = "Anahtarı kilide soktum."
        self.assertEqual(len(play(dict(text=text, direction="Anahtarı kilide sok."))[2]), 1)
        self.assertFalse(play(text, plan={"effects": [dict(line=1, cue="lock", distance="skip",
                                                           start=0, end=8)]})[2])
        self.assertFalse(any(e.get("prop") for e in play(dict(text=text, during="lock_click"))[2]))

    def test_envelope_and_letter_with_fold_and_rest(self):
        _, notes, events, _ = play("Zarfı elime aldım.", "Zarfı açtım.", "İçinden mektubu çıkardım.",
                                   "Katlarını açtım.", "Katlayıp ahşap masaya bıraktım.")
        self.assertEqual([e["cue"] for e in events], ["envelope_lift", "envelope_open", "letter_draw",
                                                       "letter_unfold", "paper_fold", "paper_set"])
        self.assertEqual(notes[-1]["material"], "wood")
        self.assertIsNone(notes[-1]["holder"])
        self.assertIn("Hareketleri birlikte dinle", "".join(radio_quality.sequence_clips(events)))
        self.assertIn("Zarftan çıkarma", "".join(radio_quality.prop_clips(events)))
        self.assertFalse(list(radio_quality.sequence_clips(events[:1])))

    def test_new_envelope_and_return_to_folded_paper(self):
        _, notes, events, _ = play("Zarfı açtım.", "Zarfı açtım.", "Mektubu zarftan çıkardım.",
                                   "Mektubu açtım.", "Mektubu açtım.", "Mektubu katladım.",
                                   "Mektubu açtım.", "Başka bir zarfı açtım.")
        self.assertEqual([e["action"] for e in events],
                         ["unseal", "extract", "unfold", "fold", "unfold", "unseal"])
        self.assertNotEqual(events[0]["sequence"], events[-1]["sequence"])
        self.assertEqual([n["status"] for n in notes if n["status"] != "mixed"], ["opened", "open"])

    def test_word_clock_without_text_or_missing_audio_has_no_side_effect(self):
        _, _, ev, _ = play("Anahtarı kilide soktum.", spatial=False)
        self.assertFalse(ev)
        with patch.object(radio_foley, "read_sample", side_effect=OSError("missing clip")):
            _, notes, events, _ = play("Zarfı açtım.")
        self.assertEqual(notes[0]["status"], "unavailable")
        self.assertFalse(events)
        self.assertFalse(list(radio_props._actions(dict(name="Deniz"), {"text": "Anahtarı kilide soktum."},
                                                   {}, {}, spatial=True, phases=False)))

    def test_clip_identity_and_effort(self):
        for action, key in steps.SOUNDS.items():
            self.assertIn(key, radio_foley.INDEX)
            if action == "envelope":
                continue
            _, sample = radio_props._sound("keys" if action in steps.LOCK else "letter", action, 1)
            self.assertGreater(len(sample), 2400)
            self.assertLess(max(abs(sample)), .35)
        quiet = play("Anahtarı kilide usulca soktum.")[3]
        loud = play("Anahtarı kilide sertçe soktum.")[3]
        self.assertGreater(np.linalg.norm(quiet), .02)
        self.assertGreater(np.linalg.norm(loud), np.linalg.norm(quiet)*1.4)
