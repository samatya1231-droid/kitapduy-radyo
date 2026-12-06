import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler

import pilot_gemini as gemini


def success():
    return io.BytesIO(b'{"candidates":[{"finishReason":"STOP"}]}')


def failure(status, *, reason=None, retry=None, delay=None, quota_id=None):
    details = []
    if quota_id:
        details.append({"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": quota_id}]})
    if reason:
        details.append({"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason})
    if delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay})
    data = json.dumps({"error": {"message": "sensitive-provider-text", "details": details}}).encode()
    return HTTPError("https://example.invalid", status, "", {"Retry-After": retry} if retry else {},
                     io.BytesIO(data))


class GeminiKeysTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(gemini.os.environ, {
            "GEMINI_API_KEY": "first-test-key", "GEMINI_API_KEY_2": "first-test-key",
            "GEMINI_API_KEY_3": "backup-test-key",
        }, clear=True))
        self.enterContext(patch.object(gemini, "_unusable_keys", set()))
        self.http = self.enterContext(patch.object(gemini, "urlopen"))
        self.sleep = self.enterContext(patch.object(gemini.time, "sleep"))

    def keys_used(self):
        return [call.args[0].get_header("X-goog-api-key") for call in self.http.call_args_list]

    def test_speech_and_text_prefer_their_configured_keys(self):
        with patch.dict(gemini.os.environ, {"GEMINI_API_KEY_2": "second-test-key"}):
            self.http.side_effect = [success(), success(), success()]
            gemini.generate_content("model", {"generationConfig": {"responseModalities": ["AUDIO"]}})
            gemini.generate_content("model", {"generationConfig": {"responseMimeType": "application/json"}})
            gemini.generate_content("model", {"contents": [{"parts": [{"inlineData": {"mimeType": "audio/wav"}}]}]})
            self.assertEqual(self.keys_used(), ["first-test-key", "second-test-key", "second-test-key"])

    def test_redirect_drops_the_key(self):
        self.http.return_value = success()
        gemini.generate_content("model", {})
        original = self.http.call_args.args[0]
        self.assertEqual(original.get_header("X-goog-api-key"), "first-test-key")
        redirected = HTTPRedirectHandler().redirect_request(
            original, None, 302, "Found", {}, "https://example.invalid/redirect"
        )
        self.assertIsNone(redirected.get_header("X-goog-api-key"))

    def test_invalid_primary_uses_backup_and_remembers_failure(self):
        self.http.side_effect = [failure(400, reason="API_KEY_INVALID"), success(), success()]
        gemini.generate_content("model", {})
        gemini.generate_content("model", {})
        self.assertEqual(self.keys_used(), ["first-test-key", "backup-test-key", "backup-test-key"])

    def test_brief_throttle_retries_same_key_after_longer_hint(self):
        self.http.side_effect = [failure(429, retry="1", delay="5.5s"), success()]
        gemini.generate_content("model", {})
        self.sleep.assert_called_once_with(5.5)
        self.assertEqual(self.keys_used(), ["first-test-key", "first-test-key"])

    def test_long_or_unspecified_quota_and_access_denial_stop_without_rotation(self):
        for error in (failure(429, quota_id="RequestsPerDayPerProject"), failure(429, retry="180"), failure(403), failure(400)):
            with self.subTest(status=error.code):
                self.http.reset_mock()
                self.http.side_effect = error
                with self.assertRaises(RuntimeError) as raised:
                    gemini.generate_content("model", {})
                self.assertNotIn("sensitive-provider-text", str(raised.exception))
                self.assertEqual(self.keys_used(), ["first-test-key"])
        self.sleep.assert_not_called()

    def test_unknown_or_minute_limit_can_recover(self):
        for err, delay in [(failure(429), 60), (failure(429, retry="65", quota_id="RequestsPerMinute"), 65)]:
            self.http.reset_mock()
            self.sleep.reset_mock()
            self.http.side_effect = [err, success()]
            gemini.generate_content("model", {})
            self.sleep.assert_called_once_with(delay)
            self.assertEqual(self.keys_used(), ["first-test-key"] * 2)

    def test_all_credentials_invalid_stop_with_sanitized_message(self):
        self.http.side_effect = [failure(401), failure(400, reason="API_KEY_EXPIRED")]
        with self.assertRaises(RuntimeError) as raised:
            gemini.generate_content("model", {})
        self.assertEqual(self.keys_used(), ["first-test-key", "backup-test-key"])
        for value in ("first-test-key", "backup-test-key", "sensitive-provider-text"):
            self.assertNotIn(value, str(raised.exception))

    def test_service_outage_retries_are_bounded_on_same_key(self):
        self.http.side_effect = [failure(503), failure(503), failure(503)]
        with self.assertRaisesRegex(RuntimeError, "503"):
            gemini.generate_content("model", {})
        self.assertEqual(self.keys_used(), ["first-test-key"] * 3)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [2, 4])

    def test_script_survives_service_outage_then_timeout_on_same_key(self):
        self.http.side_effect = [failure(503), URLError(TimeoutError()), failure(503, retry="75"), success()]
        gemini.generate_content("model", {"generationConfig": {"responseMimeType": "application/json"}})
        self.assertEqual(self.keys_used(), ["first-test-key"] * 4)
        self.assertEqual([c.kwargs["timeout"] for c in self.http.call_args_list], [240] * 4)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [15, 30, 75])

    def test_script_stops_on_daily_quota_and_bounds_service_retries(self):
        payload = {"generationConfig": {"responseMimeType": "application/json"}}
        self.http.side_effect = failure(429, quota_id="RequestsPerDayPerProject")
        with self.assertRaisesRegex(RuntimeError, "günlük kota"):
            gemini.generate_content("model", payload)
        self.sleep.assert_not_called()
        self.http.reset_mock()
        self.http.side_effect = [failure(503) for _ in range(5)]
        with self.assertRaisesRegex(RuntimeError, "HTTP 503.*5 deneme"):
            gemini.generate_content("model", payload)
        self.assertEqual(self.keys_used(), ["first-test-key"] * 5)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [15, 30, 60, 120])
