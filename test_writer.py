import json
import os
import unittest
from unittest.mock import Mock, patch

import pilot_writer as writer


class WriterTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "test-only"}))
        self.conn = self.enterContext(patch.object(writer.http.client, "HTTPSConnection"))
        self.sleep = self.enterContext(patch.object(writer.time, "sleep"))
        self.args = ("openai/gpt-oss-120b", "Sahne yaz", "Öykü", {"type": "object"})

    def test_groq_receives_schema_and_retries_same_service(self):
        busy = Mock(status=429)
        busy.getheader.return_value = "21"
        success = Mock(status=200)
        success.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.conn.return_value.getresponse.side_effect = [busy, success]
        self.assertEqual(writer.request_json(*self.args), {})
        self.sleep.assert_called_once_with(21)
        for call in self.conn.call_args_list:
            self.assertEqual(call.args[0], "api.groq.com")
        request = self.conn.return_value.request.call_args
        self.assertEqual(request.args, ("POST", "/openai/v1/chat/completions"))
        payload = json.loads(request.kwargs["body"])
        config = payload["response_format"]["json_schema"]
        self.assertTrue(config["strict"])
        self.assertFalse(config["schema"]["additionalProperties"])
        self.assertEqual(payload["messages"][-1]["content"], "Öykü")

    def test_optional_cast_member_uses_nullable_strict_object(self):
        from pilot_gemini import _SCRIPT_SCHEMA
        schema = writer._strict_schema(_SCRIPT_SCHEMA)
        cast = schema["properties"]["cast"]
        self.assertEqual(cast["required"], ["A", "B", "C"])
        for slot in ("B", "C"):
            actor, missing = cast["properties"][slot]["anyOf"]
            self.assertFalse(actor["additionalProperties"])
            self.assertIn("voice_type", actor["required"])
            self.assertEqual(missing, {"type": "null"})

    def test_unfilled_roles_are_removed_before_casting(self):
        response = Mock(status=200)
        response.read.return_value = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"cast": {"A": {"name": "Watson"}, "B": None, "C": None}})}}]}).encode()
        self.conn.return_value.getresponse.return_value = response
        self.assertEqual(writer.request_json(*self.args)["cast"], {"A": {"name": "Watson"}})

    def test_provider_json_failure_retries_as_normal_chat_on_groq(self):
        rejected = Mock(status=400)
        rejected.read.return_value = b'{"error":{"code":"json_validate_failed"}}'
        success = Mock(status=200)
        success.read.return_value = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": "```json\n{\"title\":\"Mühür\"}\n```"}}]}).encode("utf-8")
        self.conn.return_value.getresponse.side_effect = [rejected, success]
        self.assertEqual(writer.request_json(*self.args), {"title": "Mühür"})
        a, b = [json.loads(c.kwargs["body"]) for c in self.conn.return_value.request.call_args_list]
        self.assertNotIn("response_format", b)
        self.assertEqual(a["messages"][-1], b["messages"][-1])
        self.assertIn('"type":"object"', b["messages"][0]["content"])

    def test_generic_bad_request_falls_back_once_without_disclosing_details(self):
        rejected = Mock(status=400)
        rejected.read.return_value = b'{"error":{"type":"invalid_request_error","message":"private"}}'
        rejected.getheader.side_effect = {"x-ratelimit-reset-tokens": "1m30s"}.get
        self.conn.return_value.getresponse.return_value = rejected
        with self.assertRaisesRegex(RuntimeError, "HTTP 400, invalid_request_error") as exc:
            writer.request_json(*self.args)
        self.assertNotIn("private", str(exc.exception))
        self.sleep.assert_called_once_with(90)
        a, b = [json.loads(c.kwargs["body"]) for c in self.conn.return_value.request.call_args_list]
        self.assertEqual(a["messages"][1], b["messages"][1])
        self.assertEqual(a["model"], b["model"])
        self.assertNotIn("response_format", b)
        self.assertNotIn("reasoning_effort", b)

    def test_access_error_is_not_retried_and_unsupported_effort_keeps_schema(self):
        blocked = Mock(status=400)
        blocked.read.return_value = b'{"error":{"message":"Organization restricted"}}'
        self.conn.return_value.getresponse.return_value = blocked
        with self.assertRaisesRegex(RuntimeError, "access_restricted"):
            writer.request_json(*self.args)
        self.sleep.assert_not_called()
        unsupported = Mock(status=400)
        unsupported.read.return_value = b'{"error":{"message":"reasoning_effort is unsupported"}}'
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.conn.return_value.getresponse.side_effect = [unsupported, ok]
        self.assertEqual(writer.request_json(*self.args), {})
        request = json.loads(self.conn.return_value.request.call_args.kwargs["body"])
        self.assertIn("response_format", request)
        self.assertNotIn("reasoning_effort", request)

    def test_large_request_lowers_budget_without_changing_story(self):
        success = Mock(status=200)
        success.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.conn.return_value.getresponse.side_effect = [Mock(status=413), success]
        self.assertEqual(writer.request_json(self.args[0], self.args[1], "öykü" * 3000, self.args[3]), {})
        a, b = [json.loads(c.kwargs["body"]) for c in self.conn.return_value.request.call_args_list]
        self.assertEqual((a["max_completion_tokens"], b["max_completion_tokens"]), (5500, 4500))
        self.assertEqual(a["messages"], b["messages"])
        self.assertEqual(a["reasoning_effort"], "low")

    def test_length_honors_reset_and_other_models_omit_reasoning(self):
        short = Mock(status=200)
        short.getheader.side_effect = {"x-ratelimit-reset-tokens": "1m30s"}.get
        short.read.return_value = b'{"choices":[{"finish_reason":"length"}]}'
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.conn.return_value.getresponse.side_effect = [short, ok]
        self.assertEqual(writer.request_json("another-model", *self.args[1:]), {})
        self.sleep.assert_called_once_with(90)
        self.assertNotIn("reasoning_effort", json.loads(self.conn.return_value.request.call_args.kwargs["body"]))

    def test_missing_key_and_redirect_do_not_send_story_elsewhere(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}), self.assertRaisesRegex(RuntimeError, "GROQ_API_KEY"):
            writer.request_json(*self.args)
        self.conn.assert_not_called()
        redirect = Mock(status=302)
        redirect.read.return_value = b""
        self.conn.return_value.getresponse.return_value = redirect
        with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
            writer.request_json(*self.args)
        self.conn.assert_called_once()
