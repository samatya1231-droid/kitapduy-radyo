import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import radio_actions
import radio_context
import radio_foley
import radio_motion
import radio_props
import radio_quality
from radio_studio import SR, find_speech_valleys, score
from test_radio_actions import setup


def play(*parts, continuous=(), manual=None, plan=None, seconds=3, spatial=True):
    parts = [dict(text=p) if isinstance(p, str) else p for p in parts]
    rows, lines, voice = setup([p["text"] for p in parts], seconds=seconds, name="Deniz",
                               space="wood_room", boundary="tek", measure=None)
    for row, line, part in zip(rows, lines, parts, strict=True):
        row.update(part)
        row["group"] = row["line"]
        line.update(part)
        row.pop("_actions", None)
        if row["mode"] == "narration":
            line["speaker"] = "N"
        else:
            line["perspective"] = row["mode"]
    original = deepcopy(lines)
    radio_context.apply({"scenes": [{"lines": lines}]}, rows, manual)
    radio_actions.plan(rows, lines, voice, find_speech_valleys)
    radio_foley.apply(rows, lines, plan or {}, voice, find_speech_valleys, "Kıyı")
    radio_motion.plan(rows, lines, voice, find_speech_valleys, continuous=continuous)
    decisions = radio_props.plan(rows, lines, voice, find_speech_valleys, "Kıyı", plan or {},
                                 continuous=continuous, spatial=spatial)
    assert lines == original
    mix, _, events = score(np.zeros((len(voice), 2), np.float32), rows, "kapali", "Kıyı", 0, voice)
    json.dumps([events,decisions], allow_nan=False)
    return rows, decisions, [e for e in events if e.get("cue") or e.get("after")], mix


class Props(unittest.TestCase):
    def test_three_gestures_in_one_sentence_keep_their_order(self):
        _, _, events, _ = play("Gazeteyi elime alıp sayfayı çevirdim ve masaya bıraktım.", seconds=5)
        self.assertEqual([e["action"] for e in events], ["take","turn","set"])
        for old, new in zip(events, events[1:]):
            self.assertLess(old["end_ms"],new["start_ms"])

    def test_page_reference_after_handoff_requires_the_right_holder(self):
        _, notes, events, _ = play("Gazeteyi alıp Can'a verdim.", "Sayfayı çevirdim.",
                                   dict(name="Can",text="Sayfasını çevirdim."))
        self.assertEqual(notes[2]["status"], "other_holder")
        self.assertEqual([e["actor"] for e in events], ["Deniz", "Deniz", "Can"])

    def test_director_skip_and_an_unrelated_effect_are_respected(self):
        _, notes, events, _ = play("Kitabı açtım.", dict(text="Gazeteyi elime aldım.",during="knock"),
                                   plan={"effects":[dict(line=1,cue="book_open",distance="skip",start=0,end=12)]})
        self.assertEqual([e["cue"] for e in events],["knock"])
        self.assertEqual([d["status"] for d in notes],["reserved","reserved"])

    def test_turn_and_put_down_in_one_clause_are_different_nonoverlapping_sounds(self):
        _, decisions, events, mix = play("Gazetenin o sayfasını çevirip bir kenara koydum.")
        self.assertEqual([e["cue"] for e in events], ["page_turn", "paper_set"])
        self.assertLess(events[0]["end_ms"], events[1]["start_ms"])
        self.assertEqual([d["holder"] for d in decisions], ["Deniz",None])
        self.assertTrue(mix[:2*SR].any() and mix[2*SR:].any())
        self.assertTrue(np.isfinite(mix).all())

    def test_handoff_follows_the_actors_and_suppresses_the_old_holder(self):
        rows, decisions, events, mix = play("Gazeteyi elime aldım.", "Gazeteyi Ece'ye verdim.",
                                           "Gazeteyi katladım.", dict(name="Ece",text="Sayfayı çevirdim."),
                                           dict(name="Ece",text="Masaya koydum."))
        self.assertEqual([e["cue"] for e in events], ["newsprint","paper_pass","page_turn","paper_set"])
        self.assertEqual(decisions[1]["holder"], "Ece")
        self.assertEqual(decisions[2]["status"], "other_holder")
        self.assertEqual(events[1]["pan"], [rows[0]["_seat"],rows[3]["_seat"]])
        self.assertEqual(events[2]["actor"], "Ece")
        self.assertFalse(mix[6*SR:9*SR].any())
        left, right = np.std(mix[:3*SR],axis=0)
        self.assertGreater(left,right)
        left, right = np.std(mix[9*SR:12*SR],axis=0)
        self.assertGreater(right,left)

    def test_narrator_can_name_the_hands_without_taking_possession(self):
        narration = dict(mode="narration",name="Anlatıcı")
        _, notes, events, _ = play(dict(narration,text="Deniz defteri aldı."), "Bakalım.",
                                   dict(narration,text="Deniz defteri Ada’ya uzattı."),
                                   dict(name="Ada",text="Defteri masaya bıraktım."))
        self.assertEqual([n["holder"] for n in notes], ["Deniz","Ada",None])
        self.assertEqual(events[1]["recipient"], "Ada")
        self.assertEqual(events[2]["cue"], "book_set")

    def test_no_second_take_or_open_but_two_page_turns_are_allowed(self):
        _, notes, events, _ = play("Kitabı aldım.", "Kitabı elime aldım.", "Kitabı açtım.", "Kitabı açtım.",
                                   "Sayfayı çevirdim.", "Sayfayı çevirdim.", "Kitabı kapattım.",
                                   "Sayfayı çevirdim.", "Kitabı masaya koydum.", "Kitabı masaya koydum.")
        self.assertEqual([e["cue"] for e in events], ["book_lift","book_open","leaf","leaf","book_close","book_set"])
        self.assertEqual([n["status"] for n in notes if n["status"]!="mixed"],["held","open","closed","placed"])

    def test_ambiguous_references_do_not_transfer_possession(self):
        _, decisions, _, _ = play("Gazeteyi aldım.", "Kitabı aldım.", "Onu masaya koydum.",
                                  "Gazeteyi ona verdim.", dict(name="Can",text="Peki."), dict(name="Ece",text="Evet."))
        self.assertEqual([d["action"] for d in decisions], ["take","take"])

    def test_different_objects_use_distinct_contacts(self):
        _, notes, events, _ = play("Fincanı sehpaya bıraktım.", "Anahtarı masaya koydum.",
                                   "Kitabı masaya koydum.", "Mektubu masaya koydum.", "Gazeteyi şöyle bir kenara ittim.")
        self.assertEqual([d["item"] for d in notes], ["cup","keys","book","letter","newspaper"])
        self.assertEqual([e["cue"] for e in events], ["glass_set","keys_set","book_set","paper_set","paper_slide"])

    def test_no_speculation_about_requested_or_remembered_actions(self):
        _, notes, events, _ = play("Gazeteyi açmadım.", "Gazeteyi açtım mı?", "Gazeteyi al.",
                                   "Gazetenin fiyatı değişmiş.", "Kitabı okumayı bıraktım.",
                                   dict(text="Gazeteyi elime aldım.", action_frame="reported"),
                                   dict(text="Kitabı açtım.", mode="inner"))
        self.assertFalse(notes)
        self.assertFalse(events)

    def test_explicit_sound_is_not_stacked_or_removed(self):
        manual = {"episodes":{"1":{"events":[dict(scene=1,line=2,during="paper")]}}}
        _, notes, events, _ = play("Gazeteyi aldım.",dict(text="Gazeteyi aldım.",during="paper"),manual=manual)
        self.assertEqual([e["cue"] for e in events], ["newsprint","paper"])
        self.assertEqual(notes[1]["status"], "held")
        rows, _, _, _ = play(dict(text="Gazeteyi aldım.",before="paper"),
                             manual={"episodes":{"1":{"events":[dict(scene=1,line=1,before="paper")]}}})
        self.assertNotIn("_before",rows[0])
        self.assertNotIn("_actions",rows[0])

    def test_cut_resets_ownership_while_a_continuous_exchange_keeps_it(self):
        _, notes, _, _ = play("Gazeteyi aldım.",dict(scene=2,text="Gazeteyi aldım."),
                              dict(scene=2,mode="narration",text="Ertesi sabah yağmur yağdı."),
                              dict(scene=2,text="Gazeteyi aldım."),dict(scene=3,text="Gazeteyi aldım."),continuous={2})
        self.assertEqual([d["status"] for d in notes],["mixed","held","mixed","mixed"])

    def test_missing_prop_sample_retains_the_original_effect(self):
        with patch.object(radio_props, "_sound", side_effect=OSError):
            _, notes, events, _ = play("Gazeteyi elime aldım.")
        self.assertEqual(notes[0]["status"], "unavailable")
        self.assertEqual([e["cue"] for e in events],["newsprint"])

    def test_listening_card_escapes_both_names(self):
        result = "".join(radio_quality.prop_clips([dict(actor="<Can>",recipient="A&B",action="pass",
                                                         prop="book",start_ms=1800,end_ms=2160)]))
        self.assertIn("&lt;Can&gt; → A&amp;B",result)
        self.assertIn('data-start="400"',result)
        self.assertNotIn("<Can>",result)
