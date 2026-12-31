"""Offline tests for Turkish QA normalization, expressive acting safety, and second opinion."""
import base64
import io
import os
import unittest
import wave
from contextlib import redirect_stdout
from unittest.mock import patch

import pilot_qa as qa


class TurkishNormalizationAndExpressiveQATest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "test-only"}))
        self.enterContext(patch.object(qa, "_groq_retry_at", 0.0))
        self.https = self.enterContext(patch.object(qa.http.client, "HTTPSConnection"))
        self.gemini = self.enterContext(patch.object(qa, "generate_content"))
        self.pcm = b"\x00\x10\x00\xf0" * 12000
        self.response = self.https.return_value.getresponse.return_value
        self.response.status = 200

    def _hearing(self, words):
        return {"candidates": [{"content": {"parts": [{"text": words}]}}]}

    def test_inflected_number_at_sentence_end_does_not_merge_ordinal(self):
        self.assertEqual(
            qa._words("1903'te. Bölüm başlar."),
            ["bin", "dokuz", "yüz", "üçte", "bölüm", "başlar"],
        )
        self.assertEqual(
            qa._words("1903'te. Gün doğdu."),
            ["bin", "dokuz", "yüz", "üçte", "gün", "doğdu"],
        )
        self.assertEqual(
            qa._words("1903'te. Yıl sonu geldi."),
            ["bin", "dokuz", "yüz", "üçte", "yıl", "sonu", "geldi"],
        )
        self.assertEqual(
            qa._words("2004'ün. Sayfa açıldı."),
            ["iki", "bin", "dördün", "sayfa", "açıldı"],
        )
        self.assertEqual(
            qa._words("2004'ten. Cilt bitti."),
            ["iki", "bin", "dörtten", "cilt", "bitti"],
        )
        self.assertEqual(
            qa._words("1903'te. 2. Bölüm başlar."),
            ["bin", "dokuz", "yüz", "üçte", "ikinci", "bölüm", "başlar"],
        )
        qa._compare_transcript("Bin dokuz yüz üçte. Bölüm başlar.", "1903'te. Bölüm başlar.")
        qa._compare_transcript("1903'te. Bölüm başlar.", "Bin dokuz yüz üçte. Bölüm başlar.")
        qa._compare_transcript("İkinci bölüm başlar.", "2. Bölüm başlar.")
        with self.assertRaises(qa.QualityMismatch):
            qa._compare_transcript("Bin dokuz yüz üçte. Bölüm başlar.", "1903'ten. Bölüm başlar.")

    def test_turkish_clitics_ise_ile_idi_imis_match_safely(self):
        valid_pairs = [
            # consonant + ise
            ("gelmiş ise", "gelmişse"),
            ("var ise", "varsa"),
            ("yok ise", "yoksa"),
            ("değil ise", "değilse"),
            ("o ise", "oysa"),
            # ile (vowel + consonant)
            ("köpeği ile", "köpeğiyle"),
            ("kalem ile", "kalemle"),
            ("eli ile", "eliyle"),
            ("araba ile", "arabayla"),
            ("telefon ile", "telefonla"),
            # idi (vowel, voiced consonant, voiceless fstkçşhp consonant)
            ("orada idi", "oradaydı"),
            ("açık idi", "açıktı"),
            ("var idi", "vardı"),
            ("yok idi", "yoktu"),
            ("gelmiş idi", "gelmişti"),
            ("gün idi", "gündü"),
            # imiş (vowel + consonant)
            ("gelmiş imiş", "gelmişmiş"),
            ("hazır imiş", "hazırmış"),
            ("orada imiş", "oradaymış"),
            ("yok imiş", "yokmuş"),
            ("gün imiş", "günmüş"),
        ]
        for separate, joined in valid_pairs:
            with self.subTest(separate=separate, joined=joined):
                qa._compare_transcript(separate, joined)
                qa._compare_transcript(joined, separate)

        invalid_pairs = [
            ("orada idi", "oradaymış"),
            ("açık idi", "açık"),
            ("var ise", "yoksa"),
            ("kalem ile", "kalem"),
            ("o ile", "oyla"),
            ("unutmuyor idi", "unutuyordu"),
            ("gelmiş ise", "gelmişti"),
        ]
        for expected, heard in invalid_pairs:
            with self.subTest(expected=expected, heard=heard):
                with self.assertRaises(qa.QualityMismatch):
                    qa._compare_transcript(expected, heard)

    def test_targeted_stutter_tolerance_and_strict_pronoun_safety(self):
        # Scripted stutters tolerate STT variations on the exact stuttered root word.
        for heard in (
            "Papağan konuşuyor!",
            "P-papağan konuşuyor!",
            "Pa-papağan konuşuyor!",
            "P... p... papağan konuşuyor!",
            "P... p-p-papağan konuşuyor!",
        ):
            with self.subTest(heard=heard):
                qa._compare_transcript("P... p-p-papağan konuşuyor!", heard)

        qa._compare_transcript("İ... i-i-inanamıyorum!", "İnanamıyorum!")
        qa._compare_transcript("I... ı-ı-ısrar etme.", "Israr etme.")
        qa._compare_transcript("B-b-ben bilmiyorum.", "Ben bilmiyorum.")
        qa._compare_transcript("P... p-p-papağan ise", "Papağansa")

        # Unscripted TTS stutters on normal words must still fail.
        with self.assertRaises(qa.QualityMismatch):
            qa._compare_transcript("Papağan konuşuyor!", "P... p-p-papağan konuşuyor!")
        # Dropping the stuttered root word must fail.
        with self.assertRaises(qa.QualityMismatch):
            qa._compare_transcript("P... p-p-papağan konuşuyor!", "Konuşuyor!")

        # Normal short pronouns/conjunctions before words with matching prefix must NEVER collapse.
        for expected, heard in (
            ("O odada bekledi.", "Odada bekledi."),
            ("Bu burası değil.", "Burası değil."),
            ("Ne neden geldin?", "Neden geldin?"),
            ("Ve verdi.", "Verdi."),
            ("O... odada bekledi.", "Odada bekledi."),
            ("Bu... burası değil.", "Burası değil."),
        ):
            with self.subTest(expected=expected, heard=heard):
                with self.assertRaises(qa.QualityMismatch):
                    qa._compare_transcript(expected, heard)

    def test_closed_vocable_tolerance_and_strict_bounds(self):
        # 1-2 closed-set vocable omissions/insertions/swaps allowed when non-vocable core is non-empty.
        qa._compare_transcript("Hıh... Eğer böyle devam edersen giderim.", "Eğer böyle devam edersen giderim.")
        qa._compare_transcript("Eğer böyle devam edersen giderim.", "Hmm, eğer böyle devam edersen giderim.")
        qa._compare_transcript("Hıh... Eğer böyle devam edersen giderim.", "Hah, eğer böyle devam edersen giderim.")
        qa._compare_transcript("Ah! Yine mi sen, of!", "Yine mi sen!")
        qa._compare_transcript("Şşş, sessiz ol.", "Sessiz ol.")
        qa._compare_transcript("Hıh... P... p-p-papağan mı?", "Papağan mı?")
        qa._compare_transcript("Ah!", "Ah!")

        # Single-word / all-vocable swap MUST FAIL.
        for expected, heard in (
            ("Ah!", "Hıh!"),
            ("Ah, oh!", "Hıh!"),
            # Bounded to <= 2 vocable edits (hallucinations rejected).
            ("Eğer gidersen.", "Hmm hıh of eğer gidersen."),
            ("Ah of hıh eğer gidersen.", "Eğer gidersen."),
            # Non-vocable filler word must never be tolerated.
            ("Eğer gidersen.", "Evet eğer gidersen."),
        ):
            with self.subTest(expected=expected, heard=heard):
                with self.assertRaises(qa.QualityMismatch):
                    qa._compare_transcript(expected, heard)

    def test_uyuyakal_spacing_preserves_letters_and_suffixes(self):
        qa._compare_transcript("Uyuyakaldı herhalde.", "Uyuya kaldı herhalde.")
        qa._compare_transcript("Uyuya kalmışım.", "Uyuyakalmışım.")
        for heard in ("Uykuya kaldı", "Uyuya kalmadı", "Uyuya kaldım", "Kaldı", "Uyuya"):
            with self.subTest(heard=heard), self.assertRaises(qa.QualityMismatch):
                qa._compare_transcript("Uyuyakaldı", heard)

    def test_strict_safety_invariants_negation_da_de_and_mismatch_metadata(self):
        # Default QualityMismatch backward compatibility.
        plain = qa.QualityMismatch("eksik")
        self.assertEqual((plain.expected_word, plain.heard_word), ("", ""))

        # Negation drop must fail and expose targeted mismatch words.
        with self.assertRaises(qa.QualityMismatch) as exc:
            qa._compare_transcript("Belki de unutmuyordur.", "Belki de unutuyordur.")
        self.assertEqual(exc.exception.expected_word, "unutmuyordur")
        self.assertEqual(exc.exception.heard_word, "unutuyordur")

        # Even with a leading vocable difference, the core negation mismatch is reported.
        with self.assertRaises(qa.QualityMismatch) as exc:
            qa._compare_transcript("Hıh... Belki de unutmuyordur.", "Belki de unutuyordur.")
        self.assertEqual(exc.exception.expected_word, "unutmuyordur")
        self.assertEqual(exc.exception.heard_word, "unutuyordur")

        # da/de meaning flip must fail.
        with self.assertRaises(qa.QualityMismatch) as exc:
            qa._compare_transcript("O da boş", "Oda boş")
        self.assertEqual(exc.exception.expected_word, "o")
        self.assertEqual(exc.exception.heard_word, "oda")

        # Deletion sets heard_word="" and insertion sets expected_word="".
        with self.assertRaises(qa.QualityMismatch) as exc:
            qa._compare_transcript("O odada bekledi.", "Odada bekledi.")
        self.assertEqual((exc.exception.expected_word, exc.exception.heard_word), ("o", ""))

        with self.assertRaises(qa.QualityMismatch) as exc:
            qa._compare_transcript("Geldim.", "Ben geldim.")
        self.assertEqual((exc.exception.expected_word, exc.exception.heard_word), ("", "ben"))

        with self.assertRaises(qa.QualityMismatch) as exc:
            qa._compare_transcript("Geldim.", "[SES YOK]")
        self.assertEqual((exc.exception.expected_word, exc.exception.heard_word), ("", ""))

    def test_gemini_transcript_prompt_suppresses_non_speech_sounds(self):
        self.gemini.return_value = self._hearing("Hazırım.")
        qa._gemini_transcript(b"wav", qa.DEFAULT_TEXT_MODEL, review=False)
        qa._gemini_transcript(b"wav", qa.DEFAULT_TEXT_MODEL, review=True)
        first_prompt = self.gemini.call_args_list[0].args[1]["contents"][0]["parts"][0]["text"]
        review_prompt = self.gemini.call_args_list[1].args[1]["contents"][0]["parts"][0]["text"]
        expected_clause = "Nefes alma, iç çekme ve kısa boğaz/gülüş seslerini yazıya geçirme."
        self.assertIn(expected_clause, first_prompt)
        self.assertIn(expected_clause, review_prompt)
        self.assertNotEqual(first_prompt, review_prompt)

    def test_silence_report_changes_only_the_recognition_copy(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.gemini.side_effect = [self._hearing("[SES YOK]"), self._hearing("Notunu aldım")]
            qa.verify(self.pcm, "Notunu aldım", qa.DEFAULT_TEXT_MODEL, second_opinion=True)
        a, b = self.gemini.call_args_list
        for call, start, end in [(a, 0, 0), (b, 7200, 10800)]:
            parts = call.args[1]["contents"][0]["parts"]
            self.assertNotIn("Notunu aldım", parts[0]["text"])
            with wave.open(io.BytesIO(base64.b64decode(parts[1]["inlineData"]["data"]))) as f:
                self.assertEqual(f.readframes(f.getnframes()), bytes(2*start)+self.pcm+bytes(2*end))

    def test_second_opinion_uses_alternate_gemini_model_when_groq_unavailable(self):
        # 1. No Groq key (gemini_only=False): primary uses DEFAULT_TEXT_MODEL, second uses TRANSCRIPT_MODELS[1].
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.gemini.side_effect = [self._hearing("Noktuna aldın"), self._hearing("Notunu aldım")]
            with redirect_stdout(io.StringIO()):
                qa.verify(self.pcm, "Notunu aldım", qa.DEFAULT_TEXT_MODEL, second_opinion=True)
        a, b = self.gemini.call_args_list
        self.assertEqual((a.args[0], b.args[0]), (qa.DEFAULT_TEXT_MODEL, qa.TRANSCRIPT_MODELS[1]))
        self.assertNotEqual(a.args[0], b.args[0])
        self.assertNotEqual(
            a.args[1]["contents"][0]["parts"][0]["text"],
            b.args[1]["contents"][0]["parts"][0]["text"],
        )

        # 2. Groq HTTP 503 fallback (gemini_only=False): second opinion uses alternate Gemini model,
        # and a real negation mismatch still raises QualityMismatch with targeted metadata.
        self.gemini.reset_mock()
        self.response.status = 503
        self.gemini.side_effect = [self._hearing("Belki de unutuyordur."), self._hearing("Belki de unutuyordur.")]
        with redirect_stdout(io.StringIO()), self.assertRaises(qa.QualityMismatch) as exc:
            qa.verify(self.pcm, "Belki de unutmuyordur.", qa.DEFAULT_TEXT_MODEL, second_opinion=True)
        self.assertEqual(exc.exception.expected_word, "unutmuyordur")
        self.assertEqual(exc.exception.heard_word, "unutuyordur")
        c, d = self.gemini.call_args_list
        self.assertEqual((c.args[0], d.args[0]), (qa.DEFAULT_TEXT_MODEL, qa.TRANSCRIPT_MODELS[1]))

        # 3. Starting on TRANSCRIPT_MODELS[1] flips to DEFAULT_TEXT_MODEL for second opinion.
        self.gemini.reset_mock()
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.gemini.side_effect = [self._hearing("Noktuna aldın"), self._hearing("Notunu aldım")]
            with redirect_stdout(io.StringIO()):
                qa.verify(self.pcm, "Notunu aldım", qa.TRANSCRIPT_MODELS[1], second_opinion=True)
        e, f = self.gemini.call_args_list
        self.assertEqual((e.args[0], f.args[0]), (qa.TRANSCRIPT_MODELS[1], qa.DEFAULT_TEXT_MODEL))


if __name__ == "__main__":
    unittest.main()
