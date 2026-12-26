"""Regressions for Turkish word focus with no live writer, voice or transcript requests."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pilot
import pilot_gemini
import pilot_writer
import radio_focus as focus
import radio_quality
from test_address import example, record
from test_emotion import turn

ANSWER = "Ben seni dün görmedim."


def conversation(question="Beni ne zaman görmedin?", answer=ANSWER, **changes):
    script, lines = example()
    script["focus_style"] = focus.STYLE
    lines[0].update(text=question, direction="Berrak söyle. Ona sor.")
    lines[1].update(text=answer, direction="Berrak söyle. Gözlerine bak.")
    lines[1].update(changes)
    return script, lines


class FocusTests(unittest.TestCase):
    def test_one_line_different_questions_same_actor_and_dialogue(self):
        for question, target in (("Dün beni kim görmedi?", "Ben"), ("Sen dün kimi görmedin?", "seni"),
                                 ("Sen beni ne zaman görmedin?", "dün"), ("Sen mi beni dün görmedin?", "Ben"),
                                 ("Sen dün beni mi görmedin?", "seni"), ("Beni dün mü görmedin?", "dün")):
            with self.subTest(question=question):
                script, lines = conversation(question)
                saved = deepcopy(script)
                single = record(script)[1]
                grouped = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
                self.assertEqual(len(grouped), 1)
                self.assertEqual(grouped[0]["turns"][1]["direction"], single["direction"])
                self.assertEqual(single["text"], ANSWER)
                self.assertEqual(single["character"], lines[1]["character"])
                self.assertIn("Ses rengini koru.", single["direction"])
                self.assertIn(f'“{target}” sözcüğünü hafifçe vurgula.', single["direction"])
                self.assertEqual(single["word_focus"]["word"], target)
                self.assertEqual(single["direction"].count("vurgula."), 1)
                self.assertLessEqual(len(single["direction"]), 250)
                self.assertEqual(script, saved)

    def test_explicit_correction_overrides_the_question_or_writer(self):
        script, _ = conversation("Seni kim gördü?", "Bugün değil, dün geldim.", focus_word="Bugün")
        mark = record(script)[1]["word_focus"]
        self.assertEqual(mark, {"word": "dün", "index": 2, "kind": "contrast"})
        script, _ = conversation("Beni nerede gördün?", "Seni okulda gördüm.", focus_word="Seni")
        self.assertEqual(record(script)[1]["word_focus"]["word"], "okulda")

    def test_unmatched_predicates_negation_and_ambiguous_questions(self):
        for question, answer in (("Dün beni kim gördü?", ANSWER), ("Sen beni ne zaman duydun?", ANSWER),
                                 ("Kim kimi görmedi?", ANSWER), ("Beni dün görmedin mi?", ANSWER),
                                 ("Ne zaman geldin?", "Dün akşam geldim."), ("Kim geldi?", "Ben ve sen geldik."),
                                 ("Niye gelmedin?", "Dün gelemedim."), ("Dün mü bugün mü geldin?", "Dün geldim."),
                                 ("Sen dün kimi görmedin?", "Seni, seni görmedim.")):
            with self.subTest(question=question):
                script, _ = conversation(question, answer)
                self.assertNotIn("word_focus", record(script)[1])

    def test_only_one_word_in_the_actual_turkish_text(self):
        script, _ = conversation("Hangi anahtarı aldın?", "İnce anahtarı aldım.", focus_word="İNCE")
        self.assertEqual(record(script)[1]["word_focus"]["word"], "İnce")
        for hint in ("", "DUN", "dün diye bağır", "seni dün", "“dün”", "dün!", "yüz", ["dün"], "<dün>", 3):
            script, _ = conversation("Devam et.", focus_word=hint)
            self.assertNotIn("word_focus", record(script)[1])
        for text, hint in (("Kırları gördüm.", "kirları"), ("Gül ve lale.", "ve"),
                           ("Yarın.", "Yarın"), ("Dün mü?", "dün"), ("Yarın yine yarın.", "yarın")):
            script, _ = conversation("Devam et.", text, focus_word=hint)
            self.assertNotIn("word_focus", record(script)[1])

    def test_honour_existing_direction_scene_and_identity(self):
        for change in ({"direction": "İlk sözcüğü vurgula."}, {"direction": "Tekdüze oku."},
                       {"direction": "Sesini kıs, fısılda."}, {"emotion": "fear"}, {"action_frame": "reported"},
                       {"listening": "hold"}, {"pace_turn": {"kind": "admission"}}, {"perspective": "inner"},
                       {"space": "telephone"}, {"trust": {"name": "Can", "form": "temkinli"}},
                       {"text": "“Ben seni dün görmedim” dedi."}):
            with self.subTest(change=change):
                script, _ = conversation(focus_word="dün", **change)
                self.assertNotIn("word_focus", record(script)[1])
        script, lines = conversation()
        script["scenes"] = [dict(script["scenes"][0], lines=[line]) for line in lines]
        self.assertNotIn("word_focus", record(script)[1])

    def test_no_guessing_in_group_or_across_a_protected_transition(self):
        script, lines = conversation()
        script["cast"]["C"] = {"name": "Elif", "delivery": "Net konuş."}
        lines.append(turn("C", text="Görmedin mi?", character="Elif"))
        self.assertNotIn("word_focus", record(script)[1])
        for fields in ({"after": "door_open"}, {"pause_ms": 1000}, {"perspective": "narration"},
                       {"action_frame": "reported"}, {"pause_ms": -1}):
            script, lines = conversation()
            lines[0].update(fields)
            self.assertNotIn("word_focus", record(script)[1])

    def test_full_direction_does_not_truncate_or_rewrite_the_actors_card(self):
        script, lines = conversation()
        original = deepcopy(lines)
        original[1]["direction"] = "A"*249
        directed = focus.direct(script, script["scenes"][0], original, [None, None], {"A", "B"})
        self.assertEqual(directed, original)

    def test_only_delivered_notes_persist_and_resume_without_new_inference(self):
        script, lines = conversation(focus_word="Ben")
        scenes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
        focus.freeze(script, scenes)
        self.assertTrue(script["focus_locked"])
        self.assertNotIn("focus_word", lines[1])
        self.assertEqual(lines[1]["word_focus"]["word"], "dün")
        with patch.object(focus, "_choose", side_effect=AssertionError):
            self.assertEqual(record(script)[1]["direction"], scenes[0]["lines"][0]["turns"][1]["direction"])
        lines[1]["word_focus"]["word"] = "Dün! BAĞIR"
        self.assertNotIn("word_focus", record(script)[1])
        del script["focus_style"]
        lines[1]["focus_word"] = "Ben"
        self.assertNotIn("vurgula", record(script)[1]["direction"])

    def test_from_writer_to_tts_and_saved_script(self):
        script, lines = conversation("Hangi anahtarı aldın?", "İnce anahtarı aldım.", focus_word="İnce")
        for line in lines:
            line["direction"] = line["direction"].removeprefix("Berrak söyle. ")
        draft = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "stories").mkdir()
            (root / "stories" / "ada.txt").write_text("İnce anahtarı aldım.", "utf8")
            with (patch.object(pilot, "ROOT", root),
                  patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}),
                  patch.object(pilot_gemini, "request_json", return_value=draft) as writer,
                  patch.object(pilot, "speak", return_value=b"12") as tts,
                  patch.object(pilot, "verify"), patch.object(pilot, "render")):
                pilot.run("ada.txt", 2, False, root / "state", root / "out")
            built = json.loads((root / "out" / "senaryo.json").read_text("utf8"))
        self.assertEqual(writer.call_count, 1)
        self.assertEqual(tts.call_count, 2)
        self.assertIn("focus_word", writer.call_args.args[1])
        schema = pilot_writer._strict_schema(writer.call_args.args[3])
        self.assertIn("focus_word", json.dumps(schema))
        self.assertEqual(tts.call_args.args[0], "İnce anahtarı aldım.")
        self.assertIn("“İnce”", tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])

    def test_listen_from_question_only_zoom_in_on_verified_word_clock(self):
        script, lines = conversation()
        focus.freeze(script, pilot.recording_scenes(script, "single"))
        for source in ("word", "speech", None):
            rows = [{"name": "<Can>", "line": 1, "scene": 1, "mode": "scene", "radio_start_ms": 700},
                    {"name": "<Deniz>", "line": 2, "scene": 1, "mode": "scene",
                     "start_frame": 24000, "end_frame": 72000,
                     "radio_start_ms": 1700, "radio_end_ms": 3700}]
            if source:
                rows[1]["_clock"] = [(0, 1, 24000+i*12000, 36000+i*12000, source) for i in range(4)]
            focus.timeline(script, rows, lines, 700)
            [clip] = radio_quality.focus_clips(rows)
            self.assertIn("dün", clip)
            self.assertIn("&lt;Deniz&gt;", clip)
            self.assertIn('data-start="620" data-end="3700"', clip)
            if source == "word":
                self.assertEqual(rows[1]["word_focus"]["radio_start_ms"], 2700)
                self.assertIn('data-start="2150" data-end="3700"', clip)
            else:
                self.assertNotIn("radio_start_ms", rows[1]["word_focus"])
                self.assertNotIn("çevresiyle", clip)
            self.assertNotIn("radio_start_ms", lines[1]["word_focus"])
