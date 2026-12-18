import base64
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler

import check_models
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
        self.enterContext(patch.object(gemini, "_model_retry_at", {}))
        self.enterContext(patch.object(gemini, "_quota_models", set()))
        self.enterContext(patch.object(gemini, "_active_models", {}))
        self.http = self.enterContext(patch.object(gemini, "urlopen"))
        self.sleep = self.enterContext(patch.object(gemini.time, "sleep"))

    def keys_used(self):
        return [call.args[0].get_header("X-goog-api-key") for call in self.http.call_args_list]

    def models_used(self):
        return [call.args[0].full_url.split("/models/")[1].split(":")[0] for call in self.http.call_args_list]

    def test_daily_quota_replays_identical_dialogue_and_keeps_model_for_solo(self):
        pcm = bytes(64)
        part = {"inlineData": {"mimeType": "audio/l16", "data": base64.b64encode(pcm).decode()}}
        response = json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [part]}}]}).encode()
        self.http.side_effect = [failure(429, quota_id="RequestsPerDayPerProjectPerModel"),
                                 io.BytesIO(response), io.BytesIO(response)]
        turns = [{"speaker": "B", "text": "Geldin mi?", "direction": "Yavaş sor."},
                 {"speaker": "A", "text": "Evet.", "direction": "Sakin yanıtla."}]
        self.assertEqual(gemini.speak_dialogue(turns, gemini.VOICES), pcm)
        self.assertEqual(gemini.speak("Seni bekledim.", "Sakin.", "Kore"), pcm)
        first, second, solo = [call.args[0] for call in self.http.call_args_list]
        self.assertEqual(first.data, second.data)
        self.assertIn(b"Kore", solo.data)
        self.assertEqual(self.models_used(), [gemini.DEFAULT_TTS_MODEL] * 3)
        self.assertEqual(self.keys_used(), ["first-test-key", "backup-test-key", "backup-test-key"])
        self.sleep.assert_not_called()

    def test_all_daily_quotas_stop_and_do_not_retry_or_affect_transcription(self):
        payload = {"generationConfig": {"responseModalities": ["AUDIO"]}}
        expected = [gemini.DEFAULT_TTS_MODEL] * 2
        self.http.side_effect = [failure(429, quota_id="RequestsPerDay") for _ in expected] + [success()]
        for _ in range(2):
            with self.assertRaises(gemini.QuotaPause):
                gemini.generate_content(gemini.DEFAULT_TTS_MODEL, payload)
        gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, {})
        self.assertEqual(self.models_used(), [*expected, gemini.DEFAULT_TEXT_MODEL])
        self.assertEqual(self.keys_used()[:-1], ["first-test-key", "backup-test-key"])
        self.sleep.assert_not_called()

    def test_short_limits_wait_for_first_available_key_on_recorded_model(self):
        lite = "gemini-3.8-flash-lite-tts"
        self.http.side_effect = [failure(429, retry="32", quota_id="RequestsPerMinute"),
                                 failure(429, delay="5.5s", quota_id="RequestsPerMinute"), success()]
        with patch.object(gemini.time, "monotonic", return_value=10) as clock:
            self.sleep.side_effect = lambda seconds: setattr(clock, "return_value", clock.return_value + seconds)
            gemini.generate_content(lite, {"generationConfig": {"responseModalities": ["AUDIO"]}})
        self.assertEqual(self.models_used(), [lite] * 3)
        self.assertEqual(self.keys_used(), ["first-test-key", "backup-test-key", "backup-test-key"])
        self.sleep.assert_called_once_with(5.5)

    def test_four_key_order_and_voice_continuity_after_the_last_switch(self):
        env = dict(zip(gemini._KEY_NAMES, ("first", "second", "third", "fourth")))
        with patch.dict(gemini.os.environ, env, clear=True):
            self.http.side_effect = [failure(429, quota_id="RequestsPerDay") for _ in range(3)] + [
                success(), success()]
            with patch.object(gemini, "_pcm", return_value=b"bytes"):
                for _ in range(2):
                    gemini.speak("Notunu aldım.", "Sakin söyle.", "Charon")
            self.assertEqual(self.keys_used(), ["first", "second", "third", "fourth", "fourth"])
            self.assertEqual(self.models_used(), [gemini.DEFAULT_TTS_MODEL]*5)
            self.assertNotIn(gemini.PRO_TTS, self.models_used())
            for call in self.http.call_args_list:
                body = call.args[0].data.decode()
                self.assertIn("Notunu aldım.", body)
                self.assertIn("Charon", body)
                self.assertIn("Sakin söyle.", body)

    def test_exhaustion_pauses_instead_of_recasting_actor_on_another_model(self):
        env = dict(zip(gemini._KEY_NAMES, ("first", "second", "third", "fourth")))
        with patch.dict(gemini.os.environ, env, clear=True):
            self.http.side_effect = [failure(429, quota_id="RequestsPerDay") for _ in range(4)]
            for _ in range(2):
                with self.assertRaisesRegex(gemini.QuotaPause, "Sabit ses modeli"):
                    gemini.speak("Bugün yağmur var.", "Sakin.", "Charon")
        self.assertEqual(self.keys_used(), list(env.values()))
        self.assertEqual(self.models_used(), [gemini.DEFAULT_TTS_MODEL] * 4)
        self.assertEqual(len({c.args[0].data for c in self.http.call_args_list}), 1)
        self.sleep.assert_not_called()

    def test_six_slots_same_voice_and_transcript_order(self):
        values = ["sample"+str(i) for i in range(1,7)]
        env = dict(zip(gemini._KEY_NAMES, values, strict=True))
        with patch.dict(gemini.os.environ, env, clear=True):
            self.assertEqual([n for n,_ in gemini.configured_keys(audio=False)], [2,1,3,4,5,6])
            self.http.side_effect = [failure(429, quota_id="RequestsPerDay") for _ in range(5)] + [success()]
            with patch.object(gemini, "_pcm"):
                gemini.speak("Burası çok sessiz.", "Sakin.", "Charon")
            self.assertEqual(self.keys_used(), values)
            self.assertEqual(self.models_used(), [gemini.DEFAULT_TTS_MODEL]*6)
            self.assertEqual(len({c.args[0].data for c in self.http.call_args_list}), 1)
            gemini.os.environ["GEMINI_API_KEY_5"] = values[0]
            self.assertEqual([n for n,_ in gemini.configured_keys()], [1,2,3,4,6])

    def test_legacy_dialogue_uses_two_real_speaker_voices(self):
        self.http.side_effect = [failure(429, quota_id="RequestsPerDay"), success()]
        turns = [{"speaker": "B", "text": "Geldin mi?", "direction": "Yavaş sor."},
                 {"speaker": "A", "text": "Evet.", "direction": "Sakin yanıtla."}]
        with patch.object(gemini, "_pcm"):
            gemini.speak_dialogue(turns, gemini.VOICES, gemini.PREVIEW_TTS[1])
        self.assertEqual(self.models_used(), [gemini.PREVIEW_TTS[1]] * 2)
        req = json.loads(self.http.call_args.args[0].data)
        self.assertNotIn("speechMetadata", str(req))
        self.assertIn("B: Geldin mi?\nA: Evet.", req["contents"][0]["parts"][0]["text"])
        voices = req["generationConfig"]["speechConfig"]["multiSpeakerVoiceConfig"]["speakerVoiceConfigs"]
        self.assertEqual([v["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] for v in voices],
                         ["Kore", "Charon"])

    def test_transcription_uses_the_next_key_only_after_both_models(self):
        with patch.dict(gemini.os.environ, {"GEMINI_API_KEY_2": "transcript"}):
            self.http.side_effect = [failure(429, quota_id="RequestsPerDay") for _ in range(2)] + [success()]
            gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, {"contents": []}, transcription=True)
            self.assertEqual(self.keys_used(), ["transcript", "transcript", "first-test-key"])
            self.assertEqual(self.models_used(), [*gemini.TRANSCRIPT_MODELS, gemini.DEFAULT_TEXT_MODEL])

    def test_access_errors_never_trigger_a_model_switch(self):
        self.http.side_effect = failure(403)
        with self.assertRaisesRegex(RuntimeError, "403"):
            gemini.speak("Geldim.", "Sakin.", "Kore")
        self.assertEqual(self.models_used(), [gemini.DEFAULT_TTS_MODEL])

    def test_transcription_quota_is_separate_from_speech(self):
        self.http.side_effect = [failure(429, quota_id="RequestsPerDay"), success(), success()]
        gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, {"contents": []}, transcription=True)
        gemini.generate_content(gemini.DEFAULT_TTS_MODEL, {"generationConfig": {"responseModalities": ["AUDIO"]}})
        self.assertEqual(self.models_used(), [*gemini.TRANSCRIPT_MODELS, gemini.DEFAULT_TTS_MODEL])
        self.sleep.assert_not_called()

    def test_transcript_reviewer_recovers_after_temporary_failure(self):
        self.http.side_effect = [failure(503), success(), success(), success()]
        with patch.object(gemini.time, "monotonic", return_value=1) as clock:
            for second in (1, 8, 20):
                clock.return_value = second
                gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, {"contents": []}, transcription=True)
        review, fast = gemini.TRANSCRIPT_MODELS
        self.assertEqual(self.models_used(), [review, fast, fast, review])

    def test_transcript_timeout_uses_90s_cooldown_before_retrying_stalled_model(self):
        for err in (TimeoutError("timed out"), URLError(TimeoutError("timed out"))):
            with self.subTest(error=type(err).__name__):
                self.http.reset_mock()
                gemini._model_retry_at.clear()
                gemini._quota_models.clear()
                self.http.side_effect = [err, success(), success(), success(), success(), success()]
                with patch.object(gemini.time, "monotonic", return_value=1) as clock:
                    for second in (1, 20, 60, 89, 92):
                        clock.return_value = second
                        gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, {"contents": []}, transcription=True)
                review, fast = gemini.TRANSCRIPT_MODELS
                self.assertEqual(self.models_used(), [review, fast, fast, fast, fast, review])

    def test_transcription_uses_identical_audio_on_service_outage(self):
        self.http.side_effect = [failure(503), success()]
        payload = {"contents": [{"parts": [{"inlineData": {"mimeType": "audio/wav", "data": "YQ=="}}]}]}
        gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, payload, transcription=True)
        self.assertEqual(self.models_used(), list(gemini.TRANSCRIPT_MODELS))
        first, second = self.http.call_args_list
        self.assertEqual(first.args[0].data, second.args[0].data)
        self.sleep.assert_not_called()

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

    def test_three_distinct_keys_fall_back_in_role_order_to_third_key(self):
        env = {"GEMINI_API_KEY": "k1", "GEMINI_API_KEY_2": "k2", "GEMINI_API_KEY_3": "k3"}
        with patch.dict(gemini.os.environ, env, clear=True), patch.object(gemini, "_unusable_keys", set()):
            self.http.side_effect = [failure(401), failure(400, reason="API_KEY_INVALID"), success()]
            gemini.generate_content("model", {"generationConfig": {"responseModalities": ["AUDIO"]}})
            self.assertEqual(self.keys_used(), ["k1", "k2", "k3"])
        self.http.reset_mock()
        with patch.dict(gemini.os.environ, env, clear=True), patch.object(gemini, "_unusable_keys", set()):
            self.http.side_effect = [failure(401), failure(400, reason="API_KEY_EXPIRED"), success()]
            gemini.generate_content("model", {"contents": []})
            self.assertEqual(self.keys_used(), ["k2", "k1", "k3"])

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


class CheckModelsTest(unittest.TestCase):
    def _mock_metadata(self, *, fail_key=None, openrouter_ok=True):
        calls = []

        def fake(slot, host, path, header):
            calls.append((slot, host, path, header))
            if host == "generativelanguage.googleapis.com":
                if header.get("x-goog-api-key") == fail_key:
                    return {}
                model = path.rsplit("/", 1)[-1]
                return {"name": "models/" + model}
            if host == "api.groq.com":
                return {"data": [
                    {"id": "openai/gpt-oss-120b", "active": True},
                    {"id": "whisper-large-v3", "active": True},
                    {"id": "whisper-large-v3-turbo", "active": True},
                ]}
            if host == "openrouter.ai":
                return {"data": {"label": "ok"}} if openrouter_ok else {}
            return {}

        return calls, fake

    def test_checks_third_gemini_key_and_optional_openrouter_key(self):
        calls, fake = self._mock_metadata()
        env = {
            "GEMINI_API_KEY": "g-1", "GEMINI_API_KEY_2": "g-2", "GEMINI_API_KEY_3": "AQ.third-key",
            "GROQ_API_KEY": "gsk_new", "OPENROUTER_API_KEY": "sk-or-v1-test",
        }
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake):
            check_models.main()
        gemini_keys = [header["x-goog-api-key"] for _, host, _, header in calls
                       if host == "generativelanguage.googleapis.com"]
        self.assertIn("g-1", gemini_keys)
        self.assertIn("g-2", gemini_keys)
        self.assertIn("AQ.third-key", gemini_keys)
        or_calls = [item for item in calls if item[1] == "openrouter.ai"]
        self.assertEqual(len(or_calls), 1)
        self.assertEqual(or_calls[0][2], "/api/v1/key")

    def test_only_third_gemini_key_works_and_openrouter_is_optional(self):
        calls, fake = self._mock_metadata()
        env = {"GEMINI_API_KEY_3": "AQ.only-key", "GROQ_API_KEY": "gsk_new"}
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake):
            check_models.main()
        gemini_keys = [header["x-goog-api-key"] for _, host, _, header in calls
                       if host == "generativelanguage.googleapis.com"]
        self.assertEqual(gemini_keys, ["AQ.only-key"] * (1 + len(gemini.TRANSCRIPT_MODELS)))
        self.assertFalse(any(host == "openrouter.ai" for _, host, _, _ in calls))

    def test_groq_diagnostic_never_logs_provider_text(self):
        with patch("check_models.http.client.HTTPSConnection") as connection, patch("sys.stdout", new_callable=io.StringIO) as output:
            response = connection.return_value.getresponse.return_value
            response.status = 400
            response.read.return_value = b'{"error":{"code":"organization_restricted","message":"private content"}}'
            self.assertEqual(check_models.metadata("Groq", "api.groq.com", "/openai/v1/models", {}), {})
            self.assertIn("kuruluş erişimi kısıtlı", output.getvalue())
            self.assertNotIn("private content", output.getvalue())

    def test_invalid_third_gemini_or_openrouter_key_fails_check(self):
        for env, kwargs in (
            ({"GEMINI_API_KEY": "g-1", "GEMINI_API_KEY_3": "AQ.bad", "GROQ_API_KEY": "gsk_new"},
             {"fail_key": "AQ.bad"}),
            ({"GEMINI_API_KEY": "g-1", "GROQ_API_KEY": "gsk_new", "OPENROUTER_API_KEY": "sk-or-bad"},
             {"openrouter_ok": False}),
        ):
            _, fake = self._mock_metadata(**kwargs)
            with self.subTest(env=list(env)), patch.dict(check_models.os.environ, env, clear=True), patch.object(
                    check_models, "metadata", side_effect=fake):
                with self.assertRaises(SystemExit) as raised:
                    check_models.main()
                self.assertEqual(raised.exception.code, 1)
