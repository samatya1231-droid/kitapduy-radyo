import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import pilot_writer as writer


class WriterTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "GROQ_API_KEY": "test-only",
            "OPENROUTER_API_KEY": "",
            "OPENROUTER_API_KEY_2": "",
            "PILOT_SCRIPT_PROVIDER": "",
            "PILOT_OPENROUTER_MODEL": "",
            "PILOT_SCRIPT_MODEL": "",
            "PILOT_REASONING_EFFORT": "",
        }))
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

    def test_sparse_scene_uses_real_fields_and_restores_acting_and_foley(self):
        from pilot_gemini import _SCRIPT_SCHEMA
        scene = _SCRIPT_SCHEMA["properties"]["scenes"]["items"]
        before = json.dumps(scene)
        fields = scene["properties"]["lines"]["items"]
        result = {"lines": [{"text": "Ben gördüm.", "notes": [
            {"action_frame": "reported"}, {"silent_beat": {"actor": "Ada", "kind": "release"}}]},
                            {"text": "Sen mi?", "notes": []}]}
        response = Mock(status=200)
        response.read.return_value = json.dumps({"choices": [{"finish_reason": "stop",
            "message": {"content": json.dumps(result)}}]}).encode()
        self.conn.return_value.getresponse.return_value = response
        got = writer.request_json(*self.args[:3], scene)
        self.assertEqual(got["lines"], [{"text": "Ben gördüm.", "action_frame": "reported",
                         "silent_beat": {"actor": "Ada", "kind": "release"}}, {"text": "Sen mi?"}])
        sent = json.loads(self.conn.return_value.request.call_args.kwargs["body"])
        spec = sent["response_format"]["json_schema"]["schema"]["properties"]["lines"]["items"]
        self.assertEqual(set(spec["required"]), set(fields["required"]) | {"notes"})
        choices = spec["properties"]["notes"]["items"]["anyOf"]
        self.assertEqual({c["required"][0] for c in choices},
                         set(fields["properties"]) - set(fields["required"]))
        self.assertTrue(all(c["additionalProperties"] is False for c in choices))
        self.assertIn('"notes":[]', sent["messages"][0]["content"])
        self.assertEqual(json.dumps(scene), before)

    def test_optional_marks_cannot_replace_text_or_inject_extra_fields(self):
        for notes in ("x", [{"text": "Değiştir"}], [{"other": 1}], [{}, {}],
                      [{"emotion": "joy"}, {"emotion": "joy"}], [{"emotion": "joy", "text": "x"}]):
            with self.subTest(notes=notes), self.assertRaises(ValueError):
                writer._restore_scene({"lines": [{"text": "Asıl", "notes": notes}]}, {"emotion"})

    def test_optional_cast_member_uses_nullable_strict_object(self):
        from pilot_gemini import CAST_SLOTS, _SCRIPT_SCHEMA
        schema = writer._strict_schema(_SCRIPT_SCHEMA)
        cast = schema["properties"]["cast"]
        self.assertEqual(cast["required"], list(CAST_SLOTS))
        for slot in CAST_SLOTS[1:]:
            actor, missing = cast["properties"][slot]["anyOf"]
            self.assertFalse(actor["additionalProperties"])
            self.assertIn("voice_type", actor["required"])
            self.assertEqual(missing, {"type": "null"})
            for opt in ("archetype", "vocal_persona"):
                self.assertEqual(actor["properties"][opt]["anyOf"][1], {"type": "null"})
        scene = schema["properties"]["scenes"]["items"]
        for opt in ("space", "music_mode"):
            self.assertEqual(scene["properties"][opt]["anyOf"][1], {"type": "null"})
        line = scene["properties"]["lines"]["items"]
        for opt in ("during", "music_cue"):
            self.assertEqual(line["properties"][opt]["anyOf"][1], {"type": "null"})

    def test_unfilled_roles_are_removed_before_casting(self):
        response = Mock(status=200)
        response.read.return_value = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"cast": {
                "A": {"name": "Watson"}, "B": None, "C": None,
                "D": {"name": "Lestrade"}, "E": None, "F": None,
            }})}}]}).encode()
        self.conn.return_value.getresponse.return_value = response
        self.assertEqual(writer.request_json(*self.args)["cast"],
                         {"A": {"name": "Watson"}, "D": {"name": "Lestrade"}})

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
        self.assertEqual(a["reasoning_effort"], "medium")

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

    def test_openrouter_second_key_after_auth_credit_or_quota_failure(self):
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        for status in (401, 402, 429):
            with self.subTest(status=status), patch.dict(os.environ, {
                    "PILOT_SCRIPT_PROVIDER": "openrouter", "OPENROUTER_API_KEY": "private-first",
                    "OPENROUTER_API_KEY_2": "private-backup"}):
                self.conn.reset_mock()
                first = Mock(status=status)
                first.getheader.return_value = "3600"
                first.read.return_value = b"private-error"
                self.conn.return_value.getresponse.side_effect = [first, ok]
                log = io.StringIO()
                with redirect_stdout(log):
                    self.assertEqual(writer.request_json(*self.args), {})
                self.assertNotIn("private", log.getvalue())
                calls = self.conn.return_value.request.call_args_list
                self.assertEqual([call.kwargs["headers"]["Authorization"] for call in calls],
                                 ["Bearer private-first", "Bearer private-backup"])
                self.assertEqual(calls[0].kwargs["body"], calls[1].kwargs["body"])

    def test_openrouter_backup_works_alone_and_duplicates_are_ignored(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY_2": "backup", "GROQ_API_KEY": ""}), \
                patch.object(writer, "_request_provider", return_value={}) as request:
            self.assertEqual(writer.request_json(*self.args), {})
            self.assertEqual(request.call_args.args[2], "backup")
            os.environ["OPENROUTER_API_KEY"] = " backup "
            self.assertEqual(writer.openrouter_keys(), ["backup"])

    def test_openrouter_does_not_switch_for_policy_block_or_invalid_output(self):
        with patch.dict(os.environ, {"PILOT_SCRIPT_PROVIDER": "openrouter",
                                     "OPENROUTER_API_KEY": "first", "OPENROUTER_API_KEY_2": "backup"}):
            for status in (403, 200):
                self.conn.reset_mock()
                rejected = Mock(status=status)
                rejected.read.return_value = b"invalid"
                self.conn.return_value.getresponse.return_value = rejected
                with self.assertRaises(RuntimeError):
                    writer.request_json(*self.args)
                self.conn.assert_called_once()

    def test_openrouter_fallback_on_organization_restricted(self):
        blocked = Mock(status=400)
        blocked.read.return_value = b'{"error":{"code":"organization_restricted","message":"secret-org-detail"}}'
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"title\\":\\"Yedek\\"}"}}]}'
        self.conn.return_value.getresponse.side_effect = [blocked, ok]
        output = io.StringIO()
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-test-key"}), redirect_stdout(output):
            result = writer.request_json(*self.args)
        self.assertEqual(result, {"title": "Yedek"})
        self.sleep.assert_not_called()
        self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["api.groq.com", "openrouter.ai"])
        first, second = self.conn.return_value.request.call_args_list
        self.assertEqual(first.args, ("POST", "/openai/v1/chat/completions"))
        self.assertEqual(second.args, ("POST", "/api/v1/chat/completions"))
        self.assertEqual(second.kwargs["headers"]["Authorization"], "Bearer or-test-key")
        self.assertEqual(second.kwargs["headers"]["HTTP-Referer"], "https://github.com/samatya1231-droid/kitapduy-radyo")
        self.assertEqual(second.kwargs["headers"]["X-Title"], "KitapDuy Radyo")
        self.assertEqual(json.loads(second.kwargs["body"])["model"], "openai/gpt-oss-120b")
        logged = output.getvalue()
        for sensitive in ("secret-org-detail", "test-only", "or-test-key"):
            self.assertNotIn(sensitive, logged)

    def test_openrouter_fallback_on_auth_and_exhausted_retries_but_not_redirect(self):
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"ok\\":true}"}}]}'
        for status in (401, 403):
            with self.subTest(status=status):
                self.conn.reset_mock()
                self.sleep.reset_mock()
                denied = Mock(status=status)
                denied.read.return_value = b"raw-forbidden-text"
                self.conn.return_value.getresponse.side_effect = [denied, ok]
                with patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-test-key"}):
                    self.assertEqual(writer.request_json(*self.args), {"ok": True})
                self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["api.groq.com", "openrouter.ai"])
                self.sleep.assert_not_called()

        self.conn.reset_mock()
        self.sleep.reset_mock()
        outage = Mock(status=503)
        self.conn.return_value.getresponse.side_effect = [outage, outage, outage, outage, ok]
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-test-key"}):
            self.assertEqual(writer.request_json(*self.args), {"ok": True})
        self.assertEqual([c.args[0] for c in self.conn.call_args_list],
                         ["api.groq.com"] * 4 + ["openrouter.ai"])

        self.conn.reset_mock()
        self.sleep.reset_mock()
        redirect = Mock(status=302)
        redirect.read.return_value = b""
        self.conn.return_value.getresponse.side_effect = None
        self.conn.return_value.getresponse.return_value = redirect
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-test-key"}), self.assertRaisesRegex(RuntimeError, "HTTP 302"):
            writer.request_json(*self.args)
        self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["api.groq.com"])

    def test_missing_groq_uses_openrouter_directly_with_default_or_override_model(self):
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.conn.return_value.getresponse.return_value = ok
        with patch.dict(os.environ, {"GROQ_API_KEY": "", "OPENROUTER_API_KEY": "or-only"}):
            self.assertEqual(writer.request_json("llama-3.3-70b-versatile", *self.args[1:]), {})
        self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["openrouter.ai"])
        payload = json.loads(self.conn.return_value.request.call_args.kwargs["body"])
        self.assertEqual(payload["model"], "openai/gpt-oss-120b")
        self.assertEqual(payload["reasoning_effort"], "medium")

        self.conn.reset_mock()
        with patch.dict(os.environ, {
            "GROQ_API_KEY": "",
            "OPENROUTER_API_KEY": "or-only",
            "PILOT_OPENROUTER_MODEL": "google/gemini-2.5-pro",
        }):
            self.assertEqual(writer.request_json(*self.args), {})
        payload = json.loads(self.conn.return_value.request.call_args.kwargs["body"])
        self.assertEqual(payload["model"], "google/gemini-2.5-pro")
        self.assertNotIn("reasoning_effort", payload)

    def test_explicit_openrouter_provider_skips_groq_and_accepts_qualified_script_model(self):
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{\\"scene\\":1}"}}]}'
        self.conn.return_value.getresponse.return_value = ok
        with patch.dict(os.environ, {
            "GROQ_API_KEY": "groq-ignored",
            "OPENROUTER_API_KEY": "or-primary",
            "PILOT_SCRIPT_PROVIDER": "openrouter",
            "PILOT_SCRIPT_MODEL": "anthropic/claude-sonnet-4",
        }):
            self.assertEqual(writer.request_json(*self.args), {"scene": 1})
        self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["openrouter.ai"])
        payload = json.loads(self.conn.return_value.request.call_args.kwargs["body"])
        self.assertEqual(payload["model"], "anthropic/claude-sonnet-4")

        self.conn.reset_mock()
        with patch.dict(os.environ, {
            "GROQ_API_KEY": "groq-ignored",
            "OPENROUTER_API_KEY": "",
            "PILOT_SCRIPT_PROVIDER": "openrouter",
        }), self.assertRaisesRegex(RuntimeError, "OPENROUTER_API_KEY"):
            writer.request_json(*self.args)
        self.conn.assert_not_called()

    def test_groq_only_isolation_when_openrouter_unset_or_provider_forced_groq(self):
        blocked = Mock(status=400)
        blocked.read.return_value = b'{"error":{"code":"organization_restricted","message":"restricted"}}'
        self.conn.return_value.getresponse.return_value = blocked
        with self.assertRaisesRegex(RuntimeError, "organization_restricted"):
            writer.request_json(*self.args)
        self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["api.groq.com"])

        self.conn.reset_mock()
        with patch.dict(os.environ, {
            "OPENROUTER_API_KEY": "or-unused",
            "PILOT_SCRIPT_PROVIDER": "groq",
        }), self.assertRaisesRegex(RuntimeError, "organization_restricted"):
            writer.request_json(*self.args)
        self.assertEqual([c.args[0] for c in self.conn.call_args_list], ["api.groq.com"])

    def test_openrouter_strict_schema_falls_back_to_plain_json_and_fence_extraction(self):
        reject_strict = Mock(status=400)
        reject_strict.read.return_value = (
            b'{"error":{"code":400,"message":"Provider returned error",'
            b'"metadata":{"raw":"json_schema structured output unsupported; secret-or-leak"}}}'
        )
        reject_json_obj = Mock(status=404)
        reject_json_obj.read.return_value = (
            b'{"error":{"code":404,"message":"No endpoints found that can handle the requested parameters"}}'
        )
        fenced_ok = Mock(status=200)
        fenced_ok.read.return_value = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "content": "İşte yanıt:\n```json\n{\"title\":\"Son Vapur\"}\n```\n"}}]}).encode("utf-8")
        self.conn.return_value.getresponse.side_effect = [reject_strict, reject_json_obj, fenced_ok]
        output = io.StringIO()
        with patch.dict(os.environ, {
            "OPENROUTER_API_KEY": "or-schema-key",
            "PILOT_SCRIPT_PROVIDER": "openrouter",
        }), redirect_stdout(output):
            result = writer.request_json(*self.args)
        self.assertEqual(result, {"title": "Son Vapur"})
        p1, p2, p3 = [json.loads(c.kwargs["body"]) for c in self.conn.return_value.request.call_args_list]
        self.assertEqual(p1["response_format"]["type"], "json_schema")
        self.assertEqual(p2["response_format"], {"type": "json_object"})
        self.assertNotIn("response_format", p3)
        self.assertIn('"type":"object"', p2["messages"][0]["content"])
        self.assertNotIn("secret-or-leak", output.getvalue())
        self.assertNotIn("or-schema-key", output.getvalue())

    def test_reasoning_effort_stepdown_on_length_and_env_override(self):
        short = Mock(status=200)
        short.read.return_value = b'{"choices":[{"finish_reason":"length"}]}'
        ok = Mock(status=200)
        ok.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}'
        self.conn.return_value.getresponse.side_effect = [short, ok]
        self.assertEqual(writer.request_json(*self.args), {})
        a, b = [json.loads(c.kwargs["body"]) for c in self.conn.return_value.request.call_args_list]
        self.assertEqual(a["reasoning_effort"], "medium")
        self.assertEqual(b["reasoning_effort"], "low")
        self.assertGreater(b["max_completion_tokens"], a["max_completion_tokens"])

        self.conn.reset_mock()
        self.conn.return_value.getresponse.side_effect = None
        self.conn.return_value.getresponse.return_value = ok
        with patch.dict(os.environ, {"PILOT_REASONING_EFFORT": "off"}):
            self.assertEqual(writer.request_json(*self.args), {})
        self.assertNotIn("reasoning_effort", json.loads(self.conn.return_value.request.call_args.kwargs["body"]))
