"""An unfinished goodbye belongs to this actor, not all goodbyes in the book."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_perception
import radio_quality
import radio_rethink as rt
import radio_tension
import scene_rehearsal
from radio_rhythm import MS
from test_address import record
from test_knowledge import history, line, play
from test_perception import stage
from test_rethink import freeze, mix, script, take


def staged(text="Sana bir şey söyleyecektim… Hoşça kal.", cue=rt.FAREWELL_NOTE, **fields):
    s = script(text, cue, **fields)
    s.update(farewell_style=rt.FAREWELL_STYLE, redirect_style=rt.REDIRECT_STYLE)
    return s


class UnfinishedFarewell(unittest.TestCase):
    def test_platform_two_ways_of_saying_goodbye_and_resume(self):
        s, groups = scene_rehearsal.prepare("peron")
        group, = groups[0]["lines"]
        turns = group["turns"]
        lines = s["scenes"][0]["lines"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in lines])
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertEqual([i for i,t in enumerate(turns) if "_rethink" in t], [4, 5])
        self.assertEqual(turns[4]["_rethink"], dict(kind="farewell", after_word=4, target_ms=390))
        self.assertEqual(turns[5]["_rethink"], dict(kind="held_farewell", after_word=4, target_ms=0))
        restored = record(json.loads(json.dumps(s)))
        for turn, saved in zip(turns[4:], restored[4:], strict=True):
            self.assertNotIn(rt.FAREWELL_NOTE, turn["direction"])
            self.assertIn("Yaşın ve aksanın aynı kalsın.", turn["direction"])
            self.assertEqual(turn["direction"], saved["direction"])
            self.assertLessEqual(len(turn["direction"]), 250)
            self.assertTrue(turn["_expressive"])
        self.assertFalse(any(l.get("insight") or l.get("hesitation_after") for l in lines))

    def test_only_clear_withdrawal_or_writer_evidence(self):
        for text, cue, expected in [
                ("Ben sana… Neyse, görüşürüz.", "Yalın söyle.", 2),
                ("Size söylemem gereken… İyi yolculuklar.", "Sade söyle.", 3),
                ("Bir şey diyecektim — Hoşça kalın.", "Sakin konuş.", 3),
                ("Seni… Hoşça kal.", rt.FAREWELL_NOTE, 1),
                ("Ben aslında... Yolun açık olsun.", rt.FAREWELL_NOTE, 2)]:
            with self.subTest(text=text):
                t = record(staged(text, cue))[0]
                self.assertEqual(t["text"], text)
                self.assertEqual(t["_rethink"]["kind"], "farewell")
                self.assertEqual(t["_rethink"]["after_word"], expected)
        for text in ("Görüşürüz.", "Hoşça kal.", "Hoşça kalın.", "Elveda.", "Kendinize iyi bakın."):
            self.assertNotIn("_rethink", record(staged(text, "Sıcak söyle."))[0])
            self.assertEqual(record(staged(text))[0]["_rethink"]["kind"], "held_farewell")

    def test_no_automatic_confession_or_guess_from_punctuation(self):
        for text in ("Yarın… Hoşça kal.", "Seni seviyorum… Hoşça kal.", "Ben aslında… geliyorum.",
                     "Sana bir şey söyleyecektim… Hoşça kal dedi.", "Sana bir şey söyleyecektim…",
                     "“Kendine iyi bak.”", "Hoşça kal mı?", "Kendine iyi bak, yoksa hastalanırsın.",
                     "Ben… ben sana… Elveda.", "Yine görüşürüz sanma.", "Hoşça kal, yabancı."):
            t = record(staged(text))[0]
            self.assertNotIn((t.get("_rethink") or {}).get("kind"), rt.FAREWELLS, text)
            self.assertNotIn(rt.FAREWELL_NOTE, t["direction"])
        self.assertNotIn("_rethink", record(staged("Ben sana… Hoşça kal.", "Sade söyle."))[0])

    def test_protected_lines_cast_and_existing_projects(self):
        for field in ({"perspective": "inner"}, {"action_frame": "reported"}, {"during": "knock"},
                      {"space": "telephone"}, {"emotion": "anger"}, {"pause_ms": -50},
                      {"subtext": "deception"}, {"word_reaction": "hurt"}):
            self.assertNotIn("_rethink", record(staged(**field))[0], field)
        for cue in ("Alayla söyle.", "Tek nefeste söyle.", "Hemen söyle.", "Sözünü tamamla.", "Fısılda."):
            self.assertNotIn("_rethink", record(staged(cue=rt.FAREWELL_NOTE+" "+cue))[0], cue)
        old = staged(cue="Sade söyle.")
        del old["farewell_style"]
        freeze(old)
        old["farewell_style"] = rt.FAREWELL_STYLE
        self.assertNotIn("_rethink", record(old)[0])
        self.assertEqual(record(staged(cue=rt.FAREWELL_NOTE+" Bir an dur."))[0]["direction"].count("dur."), 1)
        for habit, pace, target, instruction in [("çekinir", "ölçülü", 425, "çekinerek"),
                                                 ("yatıştırır", "atik", 360, "güven vererek")]:
            s = staged()
            s["cast"] = {"A": {"name": "Ada", "delivery": "Net konuş.",
                               "speech": {"conflict": habit, "pace": pace}}}
            t = record(s)[0]
            self.assertIn(instruction, t["direction"])
            self.assertEqual(t["_rethink"]["target_ms"], target)

    def test_unsaid_information_is_not_learned_even_if_the_writer_marks_it(self):
        for words in ("Sana söylemem gereken… Hoşça kal.", "Hoşça kal."):
            lines = [line("B", words, "reveal", direction=rt.FAREWELL_NOTE), line("A", "Anladım.", "learn")]
            s = play(lines)
            s["farewell_style"] = rt.FAREWELL_STYLE
            marks, end = pilot.radio_knowledge.track(s, history("known"))
            self.assertEqual(marks, [None, None])
            self.assertEqual(end, history("known"))

    def test_listener_hears_only_an_actual_start(self):
        for words, heard in [("Sana bir şey söyleyecektim… Kendine iyi bak.", True), ("Hoşça kal.", False)]:
            a = line("B", words, direction=rt.FAREWELL_NOTE)
            b = line("A", "Ne diyecektin?", direction="Sakin sor.")
            s = stage([a, b])
            s.update(farewell_style=rt.FAREWELL_STYLE, rethink_style=rt.STYLE,
                     redirect_style=rt.REDIRECT_STYLE, unsaid_style=radio_perception.UNSAID_STYLE)
            radio_perception.prepare(s, planner=radio_tension.plan)
            scenes = pilot.recording_scenes(s, "single")
            rt.freeze(s, scenes)
            radio_perception.freeze(s, scenes)
            self.assertEqual(bool((b.get("perception") or {}).get("played")), heard)

    def test_one_measured_break_no_edit_to_inhale_or_short_goodbye(self):
        for case in ("measured", "inhale", "missing", "short"):
            with self.subTest(case=case):
                s = staged("Ben sana… Hoşça kal." if case != "short" else "Hoşça kal.")
                freeze(s)
                _, row, base = take(200, boundary="tahmini", marked=False)
                if case != "missing":
                    row["_word_frames"] = [[0, 280*MS], [300*MS, 690*MS],
                                           [910*MS, 1300*MS], [1320*MS, 2170*MS]]
                if case == "inhale":
                    base[780*MS:830*MS, 1] = .018
                if case == "short":
                    row["_word_frames"] = [[0, 690*MS], [910*MS, 2170*MS]]
                original = base.copy()
                out, _, gaps, _ = mix(s, row, base)
                self.assertEqual(len(gaps), int(case == "measured"))
                self.assertEqual(len(out)-len(base), (90 if case == "measured" else 0)*MS)
                np.testing.assert_array_equal(out[out != 0], original[original != 0])
                if case != "measured":
                    np.testing.assert_array_equal(out, original)

    def test_audition_pairs_only_the_same_scene(self):
        r = dict(name="Ada", line=1, scene=1, mode="scene", radio_start_ms=500, radio_end_ms=2500,
                 rethink=dict(kind="farewell", status="directed"))
        answer = dict(name="Ege", line=2, scene=1, mode="scene", radio_start_ms=3000, radio_end_ms=5100)
        rows = [r, answer]
        old = deepcopy(rows)
        html = "".join(radio_quality.rethink_clips(rows))
        self.assertIn('data-end="5100">Veda ve cevabı dinle', html)
        self.assertEqual(rows, old)
        answer["scene"] = 2
        self.assertNotIn("Veda ve cevabı", "".join(radio_quality.rethink_clips(rows)))
