"""Offline coverage of the Son Vapur run that failed before the first TTS request."""

import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import pilot
import pilot_gemini as gemini
import pilot_writer as writer
from radio_cast import bind_cast, cast_hint
from radio_episode import select_episode

ROOT = Path(__file__).resolve().parent


def draft(count):
    slots = {"A": {"name": "Derya", "delivery": "Hızla konuş.", "voice_type": "female"},
             "B": {"name": "Kemal", "delivery": "Sakin konuş.", "voice_type": "male"}}
    lines = []
    for i, actor in enumerate(["Anlatıcı", "Derya", "Kemal", "Derya", "Kemal"]):
        lines.append({"character": actor, "text": " ".join(["vapur"] * (count // 5 + (i < count % 5))),
                      "direction": f"{i+1}. tepkiyi tart.", "perspective": "scene" if i else "narration",
                      "before": "none", "after": "none", "pause_ms": 160})
    return {"title": "Son Vapur", "cast": slots, "scenes": [
        {"id": "scene-01", "ambience": "harbor", "lines": lines[:3]},
        {"id": "scene-02", "ambience": "rain", "lines": lines[3:]}]}


def reply(result, finish="stop"):
    response = Mock(status=200)
    response.getheader.return_value = None
    response.read.return_value = json.dumps({"choices": [
        {"finish_reason": finish, "message": {"content": json.dumps(result)}}]}).encode()
    return response


class DraftRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.roster = json.loads((ROOT / "kadrolar/son-vapur.json").read_text(encoding="utf8"))
        self.story, _ = select_episode((ROOT / "stories/son-vapur.txt").read_text(encoding="utf-8-sig"),
                                       1, 2, "Otomatik", auto_split=True)
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "test", "OPENROUTER_API_KEY": "test",
                                                "PILOT_SCRIPT_PROVIDER": "auto", "PILOT_TWO_STAGE": "",
                                                "PILOT_REASONING_EFFORT": "", "PILOT_OPENROUTER_MODEL": ""}))
        self.http = self.enterContext(patch.object(writer.http.client, "HTTPSConnection"))
        self.enterContext(patch.object(writer.time, "sleep"))

    def adapt(self):
        return gemini.adapt(self.story, 2, roster=self.roster, cast_context=cast_hint(self.roster),
                            validate=lambda s: pilot.valid_script(s, 2))

    def test_restricted_then_short_then_existing_cast_with_long_directions(self):
        blocked = Mock(status=400)
        blocked.read.return_value = b'{"error":{"code":"organization_restricted"}}'
        fixed = draft(185)
        fixed["cast"]["A"]["delivery"] = "Aceleyi hissettir " * 8
        fixed["cast"]["C"] = {"name": "Anlatıcı", "delivery": "Yakından anlat."}
        self.http.return_value.getresponse.side_effect = [
            blocked, reply({}, "length"), reply(draft(131)), reply(fixed), reply(draft(185))]
        script = self.adapt()
        calls = self.http.call_args_list
        self.assertEqual([c.args[0] for c in calls], ["api.groq.com"] + ["openrouter.ai"]*3)
        bodies = [json.loads(c.kwargs["body"]) for c in self.http.return_value.request.call_args_list]
        self.assertIn("139–280", bodies[0]["messages"][0]["content"])
        self.assertIn("131 sözcük", bodies[-1]["messages"][0]["content"])
        self.assertEqual(bodies[1]["reasoning_effort"], "low")
        fields = bodies[1]["response_format"]["json_schema"]["schema"]["properties"]["cast"]["properties"]
        self.assertEqual(fields["A"]["properties"]["delivery"]["maxLength"], 65)
        result, _ = bind_cast(script, self.roster, "other-model")
        self.assertEqual(result["recording"]["voices"], {"A": "Kore", "B": "Charon", "N": "Schedar"})
        self.assertEqual(script["cast"]["A"]["delivery"], self.roster["actors"][0]["delivery"])
        self.assertEqual(script["scenes"][0]["lines"][0]["speaker"], "N")
        texts = lambda s: [l["text"] for scene in s["scenes"] for l in scene["lines"]]
        self.assertEqual(texts(result), texts(fixed))
        self.adapt()
        self.assertEqual(self.http.call_args.args[0], "api.groq.com")

    def test_reserved_narrator_in_slot_a_preserves_distinct_actors(self):
        script = draft(180)
        script["cast"]["C"] = script["cast"]["A"]
        script["cast"]["A"] = {"name": "Anlatıcı", "delivery": "Yumuşak."}
        gemini.normalize_draft_cast(script, self.roster)
        gemini._prepare_performances(script)
        self.assertEqual([l["speaker"] for l in script["scenes"][0]["lines"]], ["N", "C", "A"])

    def test_duplicate_labels_remain_errors_and_feedback_keeps_both_constraints(self):
        bad = draft(180)
        bad["cast"]["B"]["name"] = "DERYA"
        with patch.object(gemini, "request_json", side_effect=[draft(131), bad, draft(180)]) as request:
            self.adapt()
        guide = request.call_args.args[1]
        self.assertIn("131 sözcük", guide)
        self.assertIn("A ve B aynı kişi", guide)
        self.assertNotIn("65 karakter olmalı", guide)

    def test_new_actor_preserves_complete_direction_or_requests_repair(self):
        script = draft(180)
        role = script["cast"]["B"]
        role["delivery"] = "Sakin konuş. " + "uzun " * 21
        gemini.normalize_draft_cast(script, None)
        self.assertEqual(role["delivery"], "Sakin konuş.")
        role["delivery"] = "a" * 66
        gemini.normalize_draft_cast(script, None)
        with self.assertRaisesRegex(ValueError, "B oyuncusunun delivery alanı 66"):
            gemini._prepare_performances(script)
