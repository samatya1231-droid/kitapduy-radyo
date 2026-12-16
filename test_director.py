import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import radio_director as director
import radio_foley as fx
from radio_studio import SR, find_speech_valleys, score
from test_radio_actions import setup


def suggestion(cue="drawer_open", quote="Çektim", **changes):
    return {"effects": [dict({"line": 2, "cue": cue, "quote": quote, "distance": "near"}, **changes)]}


def stage(texts, **kwargs):
    rows, lines, voice = setup(texts, **kwargs)
    return rows, lines, voice, {"scenes": [{"lines": lines}]}


class DirectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.rows, self.lines, self.voice, self.script = stage(["Şu çekmeceye bak.", "Çektim, rayları gıcırdadı."])

    def apply(self, script, rows, lines, voice, extra=None):
        plan = director.validated(extra or {}, director.script_lines(script))
        fx.apply(rows, lines, plan, voice, find_speech_valleys, "series")

    def test_groq_can_resolve_previous_object_and_reuse_without_request(self):
        with patch.dict(os.environ, RADIO_DIRECTOR="groq", GROQ_API_KEY="test"), \
                patch.object(director, "ask", return_value=suggestion()) as ask:
            director.prepare(self.script, self.folder)
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(ask.call_args[0][0][0]["text"], self.lines[0]["text"])
        data = (self.folder / director.PLAN).read_text()
        self.assertNotIn("quote", data)
        self.assertNotIn("test", data)
        plan = director.load(self.script, self.folder)
        fx.apply(self.rows, self.lines, plan, self.voice, find_speech_valleys, "series")
        self.assertNotIn("_details", self.rows[0])
        self.assertEqual(self.rows[1]["_details"][0][0], "drawer_open")
        self.assertEqual(self.rows[1]["_details"][0][-1], "groq")
        self.lines[1]["text"] = "Hayır."
        self.assertFalse(director.load(self.script, self.folder))

    def test_does_not_send_by_default_and_stops_on_quota(self):
        with patch.dict(os.environ, GROQ_API_KEY="test", RADIO_DIRECTOR="local"), \
                patch.object(director, "ask", side_effect=ValueError("HTTP 429")) as ask:
            director.prepare(self.script, self.folder)
            ask.assert_not_called()
            with patch.dict(os.environ, RADIO_DIRECTOR="groq"):
                director.prepare({"scenes": self.script["scenes"] * 40}, self.folder)
            self.assertEqual(ask.call_count, 1)
        self.assertFalse((self.folder / director.PLAN).exists())

    def test_groq_plain_json_accepts_fences_and_hides_error_body(self):
        with patch.object(director.http.client, "HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            message = {"content": "```json\n" + json.dumps(suggestion()) + "\n```"}
            response.read.return_value = json.dumps({"choices": [{"message": message}]}).encode()
            self.assertEqual(director.ask([], "test"), suggestion())
            self.assertNotIn("response_format", json.loads(connection.return_value.request.call_args.kwargs["body"]))
            response.status = 400
            response.read.return_value = b'{"error":{"code":"json_validate_failed","message":"private"}}'
            with self.assertRaisesRegex(ValueError, "^HTTP 400 json_validate_failed$"):
                director.ask([], "test")

    def test_qwen_uses_local_model_and_never_inherits_secrets(self):
        env = dict(RADIO_DIRECTOR="qwen", RADIO_MODEL_DIR=str(self.folder),
                   GROQ_API_KEY="private", GEMINI_API_KEY="private", GITHUB_TOKEN="private")
        with patch.dict(os.environ, **env), patch.object(director, "ask", side_effect=AssertionError), \
                patch.object(director.subprocess, "run") as runner:
            runner.return_value.returncode = 0
            runner.return_value.stdout = json.dumps({"effects": [
                {"id": 2, "cue": "drawer_open", "distance": "near"}]}).encode()
            director.prepare(self.script, self.folder)
            self.assertFalse(set(runner.call_args.kwargs["env"]) & set(env))
            self.assertNotIn("private", repr(runner.call_args))
        plan = director.load(self.script, self.folder)
        self.assertEqual(plan["engine"], "qwen")
        fx.apply(self.rows, self.lines, plan, self.voice, find_speech_valleys, "series")
        self.assertEqual(self.rows[1]["_details"][0][-1], "qwen")

    def test_numeric_links_only_accept_a_real_clause(self):
        _, _, _, script = stage(["Hayır. Merdiveni çıktı. Kapıya yöneldi."])
        lines = director.script_lines(script)
        table, links = director.segments(lines)
        self.assertEqual(table[1]["hint"], "board")
        request = director.restore_ids({"effects": [
            {"id": n, "cue": "board", "distance": "away", "quote": "wrong"} for n in [2, 94, None]]}, links)
        result = director.validated(request, lines)
        self.assertEqual(len(result["effects"]), 1)
        self.assertEqual(result["effects"][0]["start"], 6)

    def test_missing_local_runtime_does_not_call_any_provider(self):
        with patch.dict(os.environ, RADIO_DIRECTOR="qwen", RADIO_MODEL_DIR=""), \
                patch.object(director, "ask", side_effect=AssertionError), \
                patch.object(director, "offline", side_effect=AssertionError):
            director.prepare(self.script, self.folder)
        self.assertFalse((self.folder / director.PLAN).exists())

    def test_no_untrusted_path_no_unspoken_or_imagined_motion(self):
        for obj in (suggestion("../../private"), suggestion(quote="Baktım"), suggestion(line=88),
                    suggestion(distance="loud"), suggestion(cue=[]), suggestion(line=True)):
            self.assertFalse(director.validated(obj, director.script_lines(self.script))["effects"])
        for text in ["Çekmeceyi açmadım.", "Çekmeceyi açmayı düşündüm.", "Çekmeceyi açtı mı?",
                     "Çekmeceyi açsaydım.", "Sanki çekmeceyi açtı.", "Belki de çekmeceyi açtı."]:
            rows, lines, voice, script = stage(["İçerisi sessizdi.", text])
            self.apply(script, rows, lines, voice, suggestion(quote="çekmeceyi"))
            self.assertNotIn("_details", rows[1], text)

    def test_existing_during_and_scripted_cues_win(self):
        for slot in ("during", "after"):
            rows, lines, voice, script = stage(["Odaya girdi.", "Çekmeceyi açtı."], **{slot: "drawer_wood"})
            self.apply(script, rows, lines, voice, suggestion(quote="Çekmeceyi açtı"))
            self.assertNotIn("_details", rows[1])

    def test_repeated_actions_have_stable_different_variants(self):
        variants = []
        for _ in range(2):
            rows, lines, voice, script = stage(["Kapıyı açtı.", "Sessizlik.", "Kapıyı açtı."])
            self.apply(script, rows, lines, voice)
            variants.append([r["_details"][0][3] for r in [rows[0], rows[2]]])
        self.assertNotEqual(*variants[0])
        self.assertEqual(*variants)

    def test_steps_and_crowd_render_when_music_is_off(self):
        rows, lines, voice, script = stage(["Merdiveni çıktı.", "Kaldırımda bir kalabalık toplanmıştı."])
        self.apply(script, rows, lines, voice)
        mix, lead, events = score(np.zeros((len(voice), 2), np.float32), rows, "kapali", "series", 0, voice)
        self.assertEqual(lead, 0)
        self.assertEqual([ev["cue"] for ev in events], ["board", "crowd"])
        self.assertTrue(0 < np.max(abs(mix)) < .64)
        self.assertTrue(events[0]["end_ms"] < events[1]["start_ms"])
        self.assertLessEqual(events[-1]["end_ms"], 12000)

    def test_all_indexed_recordings_are_usable(self):
        for cue, recordings in director.INDEX.items():
            for i, _ in enumerate(recordings):
                sample = fx.read_sample(cue, i)
                self.assertGreater(len(sample), 1000)
                self.assertTrue(.001 < np.std(sample) < .05)
                self.assertLess(np.max(abs(sample)), .35)
