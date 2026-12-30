"""Offline tests for the optional Turkish Groq transcription backend."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

import check_models
import pilot_qa as qa


class GroqTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "test-only"}))
        self.enterContext(patch.object(qa, "_groq_retry_at", 0.0))
        self.enterContext(patch.dict(qa._groq_formats, {}, clear=True))
        self.https = self.enterContext(patch.object(qa.http.client, "HTTPSConnection"))
        self.gemini = self.enterContext(patch.object(qa, "generate_content"))
        self.pcm = b"\x00\x10\x00\xf0" * 12000
        self.text = "Beni bu iskelede bekle."
        self.response = self.https.return_value.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = json.dumps({"text": self.text}).encode()
        self.gemini.return_value = {"candidates": [{"content": {"parts": [{"text": self.text}]}}]}

    def test_sends_only_audio_to_turkish_transcription_endpoint(self):
        qa.verify(self.pcm, self.text, "test")
        self.https.assert_called_once_with("api.groq.com", timeout=45)
        call = self.https.return_value.request.call_args
        self.assertEqual(call.args, ("POST", "/openai/v1/audio/transcriptions"))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer test-only")
        content_type = call.kwargs["headers"]["Content-Type"].encode()
        form = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type + b"\r\n\r\n" + call.kwargs["body"])
        fields = {part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
                  for part in form.iter_parts()}
        self.assertEqual(set(fields), {"language", "model", "file", "response_format", "timestamp_granularities[]"})
        self.assertEqual(fields["response_format"], b"verbose_json")
        self.assertEqual(fields["timestamp_granularities[]"], b"word")
        self.assertEqual(fields["model"], b"whisper-large-v3")
        self.assertEqual(fields["language"], b"tr")
        self.assertEqual(fields["file"][:4], b"RIFF")
        self.assertTrue(fields["file"].endswith(self.pcm))
        self.gemini.assert_not_called()

    def test_only_approved_exact_word_sequence_gets_timing_in_same_request(self):
        marks = [dict(word=w, start=i*.25, end=(i+1)*.25) for i,w in enumerate(self.text.split())]
        self.response.read.return_value = json.dumps({"text": self.text, "words": marks}).encode()
        self.assertEqual(qa.verify(self.pcm, self.text, "test"),
                         [[0,6000],[6000,12000],[12000,18000],[18000,24000]])
        self.https.return_value.request.assert_called_once()
        self.gemini.assert_not_called()
        marks[1]["word"] = "başka"
        self.response.read.return_value = json.dumps({"text": self.text, "words": marks}).encode()
        self.assertIsNone(qa.verify(self.pcm, self.text, "test"))

    def test_rejected_read_cannot_lend_its_word_times_to_a_second_opinion(self):
        marks = [dict(word=w, start=i*.25, end=(i+1)*.25) for i,w in enumerate(self.text.split())]
        self.response.read.return_value = json.dumps({"text": "Dışarı çık.", "words": marks}).encode()
        self.assertIsNone(qa.verify(self.pcm, self.text, "test", second_opinion=True))
        self.gemini.assert_called_once()

    def test_absent_key_and_technical_mode(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            qa.verify(self.pcm, self.text, "test")
        self.gemini.assert_called_once()
        qa.verify(self.pcm, self.text, "test", transcribe=False)
        self.https.assert_not_called()
        self.gemini.assert_called_once()

    def test_backend_errors_fall_back_without_echoing_response(self):
        for status in (400, 401, 403, 429, 503):
            with self.subTest(status=status), patch.object(qa, "_groq_retry_at", 0.0):
                self.https.reset_mock()
                self.gemini.reset_mock()
                self.response.status = status
                self.response.read.return_value = b"untrusted error body"
                output = io.StringIO()
                with redirect_stdout(output):
                    qa.verify(self.pcm, self.text, "test")
                    qa.verify(self.pcm, self.text, "test")
                self.assertEqual(self.gemini.call_count, 2)
                self.https.assert_called_once()
                if status == 400:
                    self.response.read.assert_called_once_with(4097)
                else:
                    self.response.read.assert_not_called()
                self.assertNotIn("test-only", output.getvalue())
                self.assertNotIn("untrusted error body", output.getvalue())

    def test_bad_request_has_only_a_safe_category(self):
        for detail, reason in (("unsupported timestamp_granularities[]", "kelime zamanları"),
                               ("model_decommissioned", "model kullanım dışı"),
                               ("cannot decode file", "ses dosyası")):
            self.response.status = 400
            self.response.read.return_value = json.dumps(
                {"error": {"message": "private test-only " + detail}}).encode()
            with self.assertRaises(qa._GroqUnavailable) as result:
                qa._groq_transcript(b"", "test-only")
            self.assertEqual(str(result.exception), "HTTP 400 / " + reason)

    def _bad_then_good(self, message, text=None):
        error = self.https.return_value.getresponse.return_value
        error.status = 400
        error.read.return_value = json.dumps({"error": {"message": message}}).encode()
        from unittest.mock import Mock
        good = Mock(status=200)
        good.read.return_value = json.dumps({"text": text or self.text, "words": [
            dict(word=w, start=i*.25, end=(i+1)*.25) for i,w in enumerate(self.text.split())]}).encode()
        self.https.return_value.getresponse.side_effect = [error, good, good]

    def test_timestamp_rejection_keeps_word_check_and_remembers_compatible_format(self):
        self._bad_then_good("invalid timestamp_granularities")
        for _ in range(2):
            self.assertIsNone(qa.verify(self.pcm, self.text, "test"))
        first, retry, later = self.https.return_value.request.call_args_list
        self.assertIn(b"verbose_json", first.kwargs["body"])
        for call in retry, later:
            self.assertNotIn(b"timestamp_granularities", call.kwargs["body"])
            self.assertIn(self.pcm, call.kwargs["body"])
        self.gemini.assert_not_called()

    def test_model_rejection_uses_turbo_with_word_times(self):
        self._bad_then_good("model_decommissioned")
        self.assertEqual(len(qa.verify(self.pcm, self.text, "test")), 4)
        body = self.https.return_value.request.call_args.kwargs["body"]
        self.assertIn(b"whisper-large-v3-turbo", body)
        self.assertIn(b"timestamp_granularities", body)
        self.gemini.assert_not_called()

    def test_turbo_cannot_be_its_own_second_opinion(self):
        self._bad_then_good("model_decommissioned", "Başka bir şey.")
        self.gemini.side_effect = RuntimeError("unavailable")
        with self.assertRaises(qa.QualityMismatch):
            qa.verify(self.pcm, self.text, "test", second_opinion=True)
        self.assertEqual(self.https.call_count, 2)

    def test_account_error_never_triggers_variant_retries(self):
        self._bad_then_good("organization restricted, model disabled")
        qa.verify(self.pcm, self.text, "test")
        self.https.assert_called_once()
        self.gemini.assert_called_once()
        self.assertFalse(qa._groq_formats)

    def test_invalid_response_uses_fallback_but_quality_mismatch_does_not(self):
        self.response.read.return_value = b"invalid"
        with redirect_stdout(io.StringIO()):
            qa.verify(self.pcm, self.text, "test")
        self.gemini.assert_called_once()
        self.gemini.reset_mock()
        for transcript in ("Beni bekle.", ""):
            with self.subTest(transcript=transcript), patch.object(qa, "_groq_retry_at", 0.0):
                self.response.read.return_value = json.dumps({"text": transcript}).encode()
                with self.assertRaises(qa.QualityMismatch):
                    qa.verify(self.pcm, self.text, "test")
        self.gemini.assert_not_called()

    def test_redirect_is_not_followed(self):
        self.response.status = 307
        with self.assertRaisesRegex(RuntimeError, "HTTP 307"):
            qa.verify(self.pcm, self.text, "test")
        self.https.assert_called_once()
        self.https.return_value.request.assert_called_once()
        self.gemini.assert_not_called()

    def test_same_audio_checked_independently_on_misheard_vapur(self):
        self.response.read.return_value = json.dumps({"text": "Ovopur."}).encode()
        self.gemini.return_value = {"candidates": [{"content": {"parts": [{"text": "O vapur."}]}}]}
        with patch.object(qa, "_gemini_transcript", wraps=qa._gemini_transcript) as second:
            qa.verify(self.pcm, "O vapur", "test", second_opinion=True)
            second.assert_called_once()
            self.assertTrue(second.call_args.args[0].endswith(self.pcm))
        self.assertNotIn("O vapur", str(self.gemini.call_args.args[1]))
        self.gemini.return_value = {"candidates": [{"content": {"parts": [{"text": "Ovopur."}]}}]}
        with self.assertRaises(qa.QualityMismatch):
            qa.verify(self.pcm, "O vapur", "test", second_opinion=True)

    def test_negation_and_unavailable_second_check_are_never_accepted(self):
        self.response.read.return_value = json.dumps({"text": "Belki de unutuyordur."}).encode()
        self.gemini.return_value = {"candidates": [{"content": {"parts": [{"text": "Belki de unutuyordur."}]}}]}
        for failure in (None, RuntimeError("HTTP 429")):
            self.gemini.side_effect = failure
            with self.assertRaises(qa.QualityMismatch):
                qa.verify(self.pcm, "Belki de unutmuyordur.", "test", second_opinion=True)

    def test_groq_returns_after_temporary_rate_limit(self):
        self.response.status = 429
        with patch.object(qa.time, "monotonic", return_value=100) as clock:
            qa.verify(self.pcm, self.text, "test")
            self.response.status = 200
            clock.return_value = 159
            qa.verify(self.pcm, self.text, "test")
            clock.return_value = 160
            qa.verify(self.pcm, self.text, "test")
        self.assertEqual(self.gemini.call_count, 2)
        self.assertEqual(self.https.call_count, 2)

    def test_gemini_outage_uses_turbo_on_same_audio_only(self):
        self.response.read.side_effect = [json.dumps({"text": phrase}).encode()
                                          for phrase in ("O bu değil mi?", "O vapur bu değil mi?")]
        self.gemini.side_effect = RuntimeError("HTTP 503")
        qa.verify(self.pcm, "O vapur bu değil mi?", "test", second_opinion=True)
        requests = self.https.return_value.request.call_args_list
        self.assertEqual(len(requests), 2)
        self.assertIn(b"whisper-large-v3-turbo", requests[1].kwargs["body"])
        for call in requests:
            self.assertIn(self.pcm, call.kwargs["body"])
            self.assertNotIn(b"vapur", call.kwargs["body"])

    def test_prepared_recording_blind_review_uses_same_audio_and_preserves_negation(self):
        def hearing(words):
            return {"candidates": [{"content": {"parts": [{"text": words}]}}]}
        token = qa.gemini_only.set(True)
        self.addCleanup(qa.gemini_only.reset, token)
        self.gemini.side_effect = [hearing("Noktuna aldın"), hearing("Notunu aldım")]
        qa.verify(self.pcm, "Notunu aldım", qa.DEFAULT_TEXT_MODEL, second_opinion=True)
        a, b = self.gemini.call_args_list
        self.assertEqual((a.args[0], b.args[0]), (qa.TRANSCRIPT_MODELS[1], qa.DEFAULT_TEXT_MODEL))
        prompt, audio = a.args[1]["contents"][0]["parts"]
        prompt2, audio2 = b.args[1]["contents"][0]["parts"]
        self.assertEqual(audio, audio2)
        self.assertNotEqual(prompt, prompt2)
        self.assertNotIn("notunu", str((prompt,prompt2)).lower())
        self.https.assert_not_called()
        self.gemini.side_effect = [hearing("Unutuyordur"), hearing("Unutuyordur")]
        with self.assertRaises(qa.QualityMismatch):
            qa.verify(self.pcm, "Unutmuyordur", qa.DEFAULT_TEXT_MODEL, second_opinion=True)

    def test_conditional_allows_exact_contraction_without_losing_suffixes(self):
        for short, long in [("Ya köpeğiyse?", "Ya köpeği ise?"), ("Kapıysa", "Kapı ise")]:
            qa._compare_transcript(short, long)
            qa._compare_transcript(long, short)
        for wrong in ("Ya köpeği?", "Ya köpek ise?", "Ya köpeğiydi?", "Ya köpeği değilse?",
                      "Ya köpeği ise ise?", "Ya köpeğiyse o?"):
            with self.assertRaises(qa.QualityMismatch):
                qa._compare_transcript("Ya köpeğiyse?", wrong)
        with self.assertRaises(qa.QualityMismatch):
            qa._compare_transcript("Belki de unutmuyordur.", "Belki de unutuyordur.")

    def test_only_bracketed_silence_is_metadata(self):
        token = qa.gemini_only.set(True)
        self.addCleanup(qa.gemini_only.reset, token)
        for transcript, correct in (("[SES YOK] Notunu aldım. [SES YOK]", True),
                                    ("Notunu aldım. Ses yok.", False),
                                    ("Notunu [SES YOK]", False), ("[SES YOK]", False)):
            with self.subTest(transcript=transcript):
                self.gemini.return_value = {"candidates": [{"content": {"parts": [{"text": transcript}]}}]}
                if correct:
                    qa.verify(self.pcm, "Notunu aldım", "test")
                else:
                    with self.assertRaises(qa.QualityMismatch):
                        qa.verify(self.pcm, "Notunu aldım", "test")

    def test_inflected_years_keep_the_suffix_and_exact_number(self):
        phrase = "Bin dokuz yüz üçün eylül ayıydı."
        for heard in ("1903'ün", "1903’ün", "1903ün"):
            qa._compare_transcript(phrase, heard + " eylül ayıydı.")
        qa._compare_transcript("İki bin dördün", "2004'ün")
        qa._compare_transcript("Bin dokuz yüz üçte", "1903'te")
        for heard in ("1903", "1904'ün", "1903'ten", "01903'ün", "1903'ün son"):
            with self.assertRaises(qa.QualityMismatch):
                qa._compare_transcript(phrase, heard + " eylül ayıydı.")
        with self.assertRaises(qa.QualityMismatch):
            qa._compare_transcript("Birinci sınıf", "1'in sınıf")

    def test_turkish_numbers_match_without_a_second_request(self):
        self.response.read.return_value = json.dumps({"text": "32 yıldır son vapur."}).encode()
        qa.verify(self.pcm, "Otuz iki yıldır son vapur.", "test", second_opinion=True)
        self.gemini.assert_not_called()
        for text, heard in (("İkinci zil", "2. zil"), ("Yüz dördüncü kat", "104. kat"),
                            ("Bin dokuz yüz on dokuz", "1919"), ("Yüzde üç", "%3"),
                            ("Sıfır", "0"), ("Bir milyon iki bin bir", "1002001"),
                            ("Yaşım otuz iki.", "Yaşım 32.")):
            qa._compare_transcript(text, heard)
        for text, heard in (("Otuz iki yıldır", "33 yıldır"), ("İki zil", "2. zil"),
                            ("Otuz iki", "-32"), ("Otuz iki", "032"), ("Otuz iki", "3,2")):
            with self.assertRaises(qa.QualityMismatch):
                qa._compare_transcript(text, heard)


class OpenRouterModelsAndWorkflowTest(unittest.TestCase):
    def _mock_metadata(self, *, or_models=None, groq_models=None):
        calls = []
        or_list = [{"id": name} for name in (or_models if or_models is not None else ["openai/gpt-oss-120b"])]
        groq_list = [{"id": name, "active": True} for name in (
            groq_models if groq_models is not None else ["openai/gpt-oss-120b", "whisper-large-v3", "whisper-large-v3-turbo"]
        )]

        def fake(slot, host, path, header):
            calls.append((slot, host, path, header))
            if host == "generativelanguage.googleapis.com":
                return {"name": "models/" + path.rsplit("/", 1)[-1]}
            if host == "api.groq.com":
                return {"data": groq_list}
            if host == "openrouter.ai":
                if path == "/api/v1/key":
                    return {"data": {"label": "ok"}}
                if path == "/api/v1/models":
                    return {"data": or_list}
            return {}

        return calls, fake

    def test_check_models_supports_openrouter_without_groq_key(self):
        calls, fake = self._mock_metadata(or_models=["openai/gpt-oss-120b"])
        env = {"GEMINI_API_KEY": "g-1", "OPENROUTER_API_KEY": "or-key"}
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake), redirect_stdout(io.StringIO()):
            check_models.main()
        or_paths = [path for _, host, path, _ in calls if host == "openrouter.ai"]
        self.assertEqual(or_paths, ["/api/v1/key", "/api/v1/models"])
        self.assertFalse(any(host == "api.groq.com" for _, host, _, _ in calls))

    def test_check_models_verifies_explicit_openrouter_model_and_fails_when_absent(self):
        calls, fake = self._mock_metadata(or_models=["anthropic/claude-sonnet-4"])
        env = {
            "GEMINI_API_KEY": "g-1",
            "GROQ_API_KEY": "gsk-restricted",
            "OPENROUTER_API_KEY": "or-key",
            "PILOT_SCRIPT_PROVIDER": "openrouter",
            "PILOT_OPENROUTER_MODEL": "anthropic/claude-sonnet-4",
        }
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake), redirect_stdout(io.StringIO()):
            check_models.main()
        self.assertIn(("OpenRouter model listesi", "openrouter.ai", "/api/v1/models", {"Authorization": "Bearer or-key"}), calls)

        _, fake_missing = self._mock_metadata(or_models=["openai/gpt-oss-120b"])
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake_missing), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                check_models.main()
        self.assertEqual(exc.exception.code, 1)

    def test_check_models_falls_back_to_openrouter_model_when_groq_writer_unavailable(self):
        calls, fake = self._mock_metadata(
            groq_models=["whisper-large-v3", "whisper-large-v3-turbo"],
            or_models=["openai/gpt-oss-120b"],
        )
        env = {"GEMINI_API_KEY": "g-1", "GROQ_API_KEY": "gsk-ok", "OPENROUTER_API_KEY": "or-key"}
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake), redirect_stdout(io.StringIO()):
            check_models.main()
        or_paths = [path for _, host, path, _ in calls if host == "openrouter.ai"]
        self.assertEqual(or_paths, ["/api/v1/key", "/api/v1/models"])

    def test_each_openrouter_key_is_checked_but_model_catalog_only_once(self):
        calls, fake = self._mock_metadata()
        env = {"GEMINI_API_KEY": "g-1", "OPENROUTER_API_KEY": "first", "OPENROUTER_API_KEY_2": "backup"}
        with patch.dict(check_models.os.environ, env, clear=True), patch.object(
                check_models, "metadata", side_effect=fake), redirect_stdout(io.StringIO()):
            check_models.main()
        self.assertEqual([(p, h["Authorization"]) for _, host, p, h in calls if host == "openrouter.ai"],
                         [("/api/v1/key", "Bearer first"), ("/api/v1/key", "Bearer backup"),
                          ("/api/v1/models", "Bearer first")])

    def test_requirements_and_workflow_plumbing(self):
        root = Path(__file__).resolve().parent
        reqs = (root / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("numpy==2.3.5", reqs)
        self.assertIn("praat-parselmouth==0.4.7", reqs)
        for name in ("radyo.yml", "gunluk.yml", "studyo.yml"):
            text = (root / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertIn("--no-cache-dir -r requirements.txt", text, name)
            self.assertNotIn("numpy==2.3.5", text, name)
            self.assertNotIn("praat-parselmouth==0.4.7", text, name)
            self.assertIn("output/dry_voices.flac", text, name)
        for name in ("radyo.yml", "gunluk.yml"):
            text = (root / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertIn("OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}", text, name)
            self.assertEqual(text.count("OPENROUTER_API_KEY_2: ${{ secrets.OPENROUTER_API_KEY_2 }}"),
                             text.count("OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}"), name)
            self.assertIn("PILOT_OPENROUTER_MODEL: ${{ vars.PILOT_OPENROUTER_MODEL }}", text, name)
            self.assertIn("PILOT_SCRIPT_PROVIDER: ${{ vars.PILOT_SCRIPT_PROVIDER }}", text, name)
