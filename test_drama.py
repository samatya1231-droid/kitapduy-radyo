import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

import numpy as np

import radio_drama as drama
import radio_actions as actions
import radio_director as director
import radio_foley as foley
import radio_chamber as music
import radio_staging as stage
from test_radio_actions import setup
from radio_studio import SR, find_speech_valleys


def direct(texts, plan=None, **kwargs):
    rows, lines, voice = setup(texts, **kwargs)
    report = stage.interpret({"scenes": [dict(lines=lines)]}, rows, lines, plan or {}, voice, find_speech_valleys)
    foley.apply(rows, lines, plan or {}, voice, find_speech_valleys, "test")
    stage.stage_period(rows, lines)
    return rows, lines, voice, report


class Direction(unittest.TestCase):
    def test_period_from_book_opening_without_reading_unrelated_files(self):
        story = {"series_cast": "kadrolar/öykü.json", "scenes": [{"lines": [{"text": "Geldik."}]}]}
        with TemporaryDirectory() as folder, patch.object(drama, "STORIES", Path(folder)):
            (Path(folder) / "öykü.txt").write_text("1894 baharında Londra'daydım.", encoding="utf8")
            self.assertEqual(drama.period(story), "horse_age")
            for origin in ("kadrolar/../öykü.json", "kadrolar/alt/öykü.json", "kadrolar\\öykü.json"):
                self.assertEqual(drama.period(dict(story, series_cast=origin)), "unknown")
            story["scenes"][0]["lines"][0]["text"] = "Cep telefonum çaldı."
            self.assertEqual(drama.period(story), "modern")

    def test_contextual_readings_with_constrained_output(self):
        script = {"scenes": [dict(space="wood_room", lines=[
            dict(text="Merdiveni çıktı. Birden fark ettim.", speaker="Doktor")])]}
        lines = director.script_lines(script)
        result = {"reads": {"S1": "inquiry", "F1": "away", "T2": "deduction",
                            "S2": "danger", "T1": "question"}, "effects": []}
        with patch.object(director.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = json.dumps(result).encode()
            plan = director.validated(director.offline(lines, ".", 1, "horse_age"), lines)
        command = run.call_args.args[0]
        self.assertIn("root ::=", command[command.index("--grammar")+1])
        for context in ("horse_age", "Doktor", "wood_room"):
            self.assertIn(context, command[-1])
        self.assertEqual(plan["scenes"], [{"scene": 1, "tone": "inquiry"}])
        self.assertEqual(plan["effects"][0]["distance"], "away")
        self.assertEqual(plan["turns"], [dict(line=1, kind="discovery", phrase="birden fark ettim", choice="deduction")])

    def test_context_and_author_veto(self):
        exterior = dict(space="exterior_open")
        text = "Kaldırımda bir kalabalık toplanmıştı."
        for p in ("modern", "unknown"):
            self.assertNotIn("_setting", direct([text], {"period": p}, **exterior)[0][0])
        historic = {"period": "horse_age"}
        for settings in (dict(during="page_single"), dict(music_cue="cut_to_silence"), dict(space="wood_room")):
            self.assertNotIn("_setting", direct([text], historic, **{**exterior, **settings})[0][0])
        rows, _, voice, _ = direct([text, text], historic, **exterior)
        self.assertEqual(rows[0]["_setting"][0], "carriage")
        self.assertNotIn("_setting", rows[1])
        mix = np.zeros((len(voice), 2), dtype=np.float32)
        events = []
        stage.render(mix, rows[0], voice, 0, events)
        self.assertGreater(np.max(abs(mix)), .001)
        self.assertFalse(np.any(mix[6*SR:]))
        self.assertEqual(events[0]["source"], "period")

    def test_no_motor_or_switch_in_period_and_no_hypothetical_gesture(self):
        rows, *_ = direct(["Işığı açtım.", "Sanki birden fark ettim."], dict(period="horse_age"))
        self.assertNotIn("_details", rows[0])
        self.assertNotIn("_turns", rows[1])
        self.assertEqual(direct(["Işığı açtım."])[0][0]["_details"][0][0], "switch")

    def test_clock_harness_and_motion_veto(self):
        skip = dict(line=3, cue="board", distance="skip", start=0, end=len("merdiveni cikti"))
        rows, *_ = direct(["Muayenehanemde oturuyordum.", "Arabacılar bekliyordu.", "Merdiveni çıktı."],
                          dict(period="horse_age", effects=[skip]), mode="narration")
        self.assertEqual([r["_setting"][0] for r in rows[:2]], ["pendulum", "harness"])
        self.assertNotIn("_details", rows[2])

    def test_question_leaves_speech_clear_and_cut_is_binding(self):
        line = "Önce çok uzun bir süre pencereden aşağı baktım. İyi de, nasıl çıkmıştı?"
        rows, _, voice, _ = direct([line]*3, seconds=12, music_mode="tension")
        rows[1]["music_cue"] = "cut_to_silence"
        bus = np.zeros((len(voice), 2), dtype=np.float32)
        events = []
        music.arrange(bus, rows, 0, events)
        motif = [e for e in events if e.get("piece") == "question"]
        self.assertEqual(len(motif), 1)
        at = rows[0]["_turns"][0]["at"]
        self.assertLess(motif[0]["end_ms"], at * 1000 / SR)
        self.assertTrue(np.any(bus[:at]))
        self.assertFalse(np.any(bus[at:]))

    def test_model_chooses_silence_instead_of_an_accent(self):
        plan = dict(engine="qwen", turns=[dict(line=1, phrase="birden fark ettim", choice="pause")])
        rows, _, voice, report = direct(["Birden fark ettim. Anahtar onun elindeydi."], plan)
        bus = np.ones((len(voice), 2), dtype=np.float32)
        events = []
        music.react(bus, rows, 0, len(voice)/SR, events)
        self.assertEqual(report["turns"], 1)
        self.assertEqual([e["cue"] for e in events], ["pause"])
        self.assertEqual(events[0]["source"], "qwen")
        self.assertEqual(np.min(bus), 0.)
        self.assertEqual(bus[-1, 0], 1.)

    def test_colliding_books_are_one_beat(self):
        rows, *_ = direct(["İhtiyara çarptım. Kitaplar kaldırıma saçıldı."])
        self.assertEqual(len(rows[0]["_turns"]), 1)
        self.assertEqual(rows[0]["_turns"][0]["at"], rows[0]["_actions"][0][1])

    def test_falling_books_respect_last_word_and_next_voice(self):
        rows, _, dry = setup(["Birden döndüm ve bütün kitaplar kaldırıma saçıldı."], seconds=2, after="pages_rapid")
        row = rows[0]
        mix = np.zeros((len(dry)+2*SR, 2), np.float32)
        dry[-SR//2:] = .15
        events = []
        actions.mix_actions(mix, dry, row, "exterior_open", 0, events)
        self.assertEqual(events[0]["when"], "after")
        self.assertTrue(np.any(mix[len(dry):]))
        self.assertFalse(np.any(mix[:len(dry)]))
        for buf, voice in ((mix, np.pad(dry, (0, SR), constant_values=.1)), (mix[:len(dry)], dry)):
            events = []
            actions.mix_actions(buf, voice, row, "exterior_open", 0, events)
            self.assertEqual(events[0]["when"], "during")
