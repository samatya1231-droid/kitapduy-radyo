"""Offline tests for within-line rhythm in single and shared performances."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_focus
import radio_habits
import radio_player
import radio_quality
import radio_rhythm
import radio_sentence as sentence
import scene_rehearsal
from radio_rhythm import MS
from test_address import record
from test_breath_plan import LONG, frames, sample
from test_knowledge import line, play
from test_startle import arrange


def solo(kind="reveal", text=LONG, **kwargs):
    source = line("A", text, phrase_intent=kind, **kwargs)
    script = play([source])
    script.update(sentence_style=sentence.STYLE, focus_style=radio_focus.STYLE)
    return script


def dry(kind, gap):
    s, rows, lines, base = sample(gap, speaker="A")
    s["sentence_style"] = sentence.STYLE
    lines[0].update(text=LONG.replace("Sahildeki eski", "Eski taş"),
                    phrase_intent=kind, sentence_rhythm={"kind": kind, "cut": 5})
    marks = frames()
    marks[4][1] = 2650*MS
    for pair in marks[5:]:
        pair[:] = [v+(gap-200)*MS for v in pair]
    rows[0]["_word_frames"] = marks
    return s, rows, lines, base


class SentenceRhythm(unittest.TestCase):
    def test_three_readings_one_take_and_unchanged_speech(self):
        s, takes = scene_rehearsal.prepare("ilk-bilet")
        take, = takes[0]["lines"]
        source = scene_rehearsal._first_ticket()["scenes"][0]["lines"]
        lines = s["scenes"][0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns], [l["text"] for l in source])
        self.assertEqual([l.get("sentence_rhythm", {}).get("kind") for l in lines],
                         ["reveal", None, "excited", None, "persuade", None])
        for idx, clue in ((0, "biraz yavaşla"), (2, "hafifçe hızlan"), (4, "“onun”")):
            t = turns[idx]
            self.assertIn(clue, t["direction"])
            self.assertIn("Yaşın ve aksanın", t["direction"])
            self.assertLessEqual(len(t["direction"]), 250)
        self.assertIn("«nu» hecesi", turns[4]["direction"])
        self.assertEqual(lines[4]["word_focus"], {"kind": "script", "index": 5, "word": "onun"})
        self.assertNotIn("focus_word", lines[4])
        with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                patch.object(pilot_gemini, "_pcm", return_value=b""):
            pilot_gemini.speak_dialogue(turns, s["recording"]["voices"], s["recording"]["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [l["text"] for l in source])
        self.assertEqual([p["speechMetadata"]["style"] for p in parts], [t["direction"] for t in turns])
        for model in ("single", s["recording"]["model"]):
            resumed = pilot.recording_scenes(s, model)
            restored = [t for g in resumed[0]["lines"] for t in g.get("turns", [g])]
            self.assertEqual([t["direction"] for t in turns], [t["direction"] for t in restored])

    def test_guidance_for_short_and_long_books_and_input_validation(self):
        self.assertIn(sentence.GUIDE, radio_habits.WRITE)
        self.assertIn(sentence.GUIDE, radio_habits.PLAN)
        self.assertEqual(set(pilot_gemini._LINE_FIELDS["phrase_intent"]["enum"]), set(sentence.LABELS))
        s = scene_rehearsal._first_ticket()
        first, question, third = s["scenes"][0]["lines"][:3]
        first.update(phrase_intent=["excited"], _sentence={"kind": "excited"}, sentence_rhythm={"cut": 2})
        question.update(phrase_intent="unknown")
        third.pop("phrase_intent")
        third["direction"] = "Heyecanla söyle."
        parsed = pilot_gemini._prepare_performances(s)["scenes"][0]["lines"]
        self.assertFalse({"phrase_intent", "_sentence", "sentence_rhythm"} & parsed[0].keys())
        self.assertNotIn("phrase_intent", parsed[1])
        self.assertEqual(parsed[2]["phrase_intent"], "excited")

    def test_no_literal_emotion_guess_and_no_override(self):
        for changes in (dict(perspective="inner"), dict(direction="Aynı tonda konuş."),
                        dict(direction="Yavaş konuş."), dict(direction="Sözünü kes."),
                        dict(direction="Fısılda."), dict(direction="Heyecanını gizle."),
                        dict(space="telephone"), dict(action_frame="reported"), dict(pause_ms=-40),
                        dict(subtext="worry"), dict(emotion="neutral"), dict(emotion="fear"),
                        dict(physical_beat={"kind": "holding_tears"}), dict(reply_intent="routine"),
                        dict(text="Heyecan güzel bir şey, çocuklar onu hemen hisseder.", kind=None),
                        dict(text="İlk ışıkta çıkalım, dedi ve gitti."),
                        dict(text="Elma, armut, portakal ve muz aldım."),
                        dict(text="Hayır, bunu sen söyle.")):
            with self.subTest(changes=changes):
                self.assertNotIn("_sentence", record(solo(**changes))[0])

    def test_focus_is_unique_and_belongs_to_the_reason(self):
        text = "Bana bir gün ver, yarın bütün borcu öderim."
        for hint in ("yarın", "YARIN", "borcu"):
            t = record(solo("persuade", text, focus_word=hint))[0]
            self.assertEqual(t["_sentence"]["cut"], 4)
            self.assertEqual(t["direction"].count(t["word_focus"]["word"]), 1)
        for hint in ("gün", "sonra", "yarın öderim", "bir", None):
            turn = record(solo("persuade", text, focus_word=hint))[0]
            self.assertNotIn("_sentence", turn)
            self.assertNotIn("word_focus", turn)
        self.assertNotIn("_sentence", record(solo("persuade", text.replace("gün", "yarın"),
                                                 focus_word="yarın"))[0])

    def test_pace_and_old_version(self):
        s = solo("excited")
        s["cast"]["A"]["speech"] = {"pace": "atik"}
        self.assertIn("sıkıştırmadan", record(s)[0]["direction"])
        s.pop("sentence_style")
        legacy = deepcopy(s)
        legacy["scenes"][0]["lines"][0].pop("phrase_intent")
        self.assertEqual(record(s)[0]["direction"], record(legacy)[0]["direction"])

    def test_only_verified_silence_is_edited_and_word_times_move_together(self):
        for kind, pause, change in (("reveal", 180, 85), ("excited", 380, -90)):
            script, rows, lines, base = dry(kind, pause)
            before = deepcopy(rows[0]["_word_frames"])
            output, meta, gaps = arrange(script, rows, lines, base)
            self.assertEqual([(g.response, -g.trim//MS) for g in gaps], [("phrase_rest", change)])
            self.assertEqual(len(output), len(base)+change*MS)
            self.assertEqual(meta["takes"][0]["end"], len(output))
            self.assertEqual(rows[0]["sentence_rhythm"]["change_ms"], change)
            for i, ((a, b), (u, v)) in enumerate(zip(before, rows[0]["_word_frames"], strict=True)):
                self.assertEqual(u-a, 0 if i < 5 else change*MS)
                np.testing.assert_array_equal(base[a:b], output[u:v])
            self.assertEqual(next(radio_rhythm.events(gaps, 0))["when"], "clause_gap")

    def test_no_double_edit_no_clipping_and_no_guessed_timestamps(self):
        for case in ("missing", "crossing", "right", "both", "overlap", "effect", "protected", "adequate", "dense"):
            with self.subTest(case=case):
                args = dry("excited", 380) if case == "dense" else dry("reveal", 305 if case == "adequate" else 180)
                s, rows, lines, base = args
                if case == "dense":
                    lines[0]["text"] = LONG
                elif case == "missing":
                    rows[0].pop("_word_frames")
                elif case == "crossing":
                    rows[0]["_word_frames"][4][1] = 2700*MS
                elif case == "right":
                    base[2730*MS:2740*MS, 1] = .03
                elif case == "both":
                    base[2730*MS:2740*MS] = .03
                elif case == "overlap":
                    rows[0]["_overlap"] = True
                elif case == "effect":
                    rows[0]["during"] = "bell"
                elif case == "protected":
                    rows[0]["_keep_air"] = True
                output, _, gaps = arrange(*args)
                self.assertFalse(gaps)
                np.testing.assert_array_equal(output, base)

    def test_review_distinguishes_direction_from_measured_edits(self):
        rows = [dict(line=i, name="<Deniz>", radio_start_ms=i*1000, radio_end_ms=i*1000+900,
                     sentence_rhythm={"kind": kind}) for i, kind in enumerate(sentence.LABELS, 1)]
        rows[0]["sentence_rhythm"]["change_ms"] = 80
        cards = "".join(radio_quality.sentence_clips(rows))
        self.assertIn("&lt;Deniz&gt;", cards)
        self.assertEqual(cards.count("Cümleyi dinle"), 3)
        self.assertEqual(cards.count("+80 ms"), 1)
        self.assertIn('data-start="920" data-end="1900"', cards)
        with TemporaryDirectory() as folder:
            radio_player.player(Path(folder), {"title": "Deneme"}, rows, {}, 0)
            html = (Path(folder) / "dinle.html").read_text(encoding="utf8")
            for label in sentence.LABELS.values():
                self.assertIn(label, html)
