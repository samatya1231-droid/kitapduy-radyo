import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pilot
import pilot_qa as qa
import radio_articulation as articulation
import scene_rehearsal


def turns(*texts):
    return [{"speaker": "AB"[i % 2], "text": text, "direction": "Karşındakine bak. Sakin konuş."}
            for i, text in enumerate(texts)]


class TurkishBoundaries(unittest.TestCase):
    def mismatch(self, text, heard):
        with self.assertRaises(qa.QualityMismatch) as caught:
            qa._compare_transcript(text, heard)
        return caught.exception

    def test_prevention_is_specific_and_limited_to_one_pair(self):
        for text, phrase in (("BENİ DE çağır.", "beni de"), ("Bak, ONU MU dedin?", "onu mu"),
                             ("O da geldi.", "o da"), ("SİZİ  DE bekleriz.", "sizi de"),
                             ("Ben de şunu da alayım.", "şunu da")):
            with self.subTest(text=text):
                note = articulation.cue(text)
                self.assertIn(f"«{phrase}»", note)
                self.assertLessEqual(note.count("derken"), 1)
                if phrase == "şunu da":
                    self.assertNotIn("ben de", note)
        for text in ("Bunda bir şey var.", "Oda boş.", "Seni denizde gördüm.",
                     "Bunu. Dağılın!", "Bunu, da demeden söyle.", "Onu muhtar aldı.", "Kitabını da ver."):
            self.assertEqual(articulation.cue(text), "")

    def test_rehearsal_uses_full_phrase_without_changing_cast_or_other_turns(self):
        script, scenes = scene_rehearsal.prepare("bos-sandalye")
        take, = scenes[0]["lines"]
        previous = dict(script)
        previous.pop("articulation_style")
        old = pilot.recording_scenes(previous, script["recording"]["model"])[0]["lines"][0]
        self.assertEqual(take["text"], old["text"])
        self.assertEqual(take["turns"][1:], old["turns"][1:])
        first = take["turns"][0]
        self.assertEqual(first["speaker"], old["turns"][0]["speaker"])
        self.assertIn("«bunu da»", first["direction"])
        self.assertNotIn("«bunu da»", old["turns"][0]["direction"])
        error = self.mismatch(take["text"], take["text"].replace("Bunu da", "Bunda"))
        self.assertEqual((error.expected_word, error.expected_span), ("bunu", "bunu da"))
        hint = pilot._joint_hint(take["turns"], error)
        retry = pilot._joint_retake_turns(take["turns"], hint)
        self.assertEqual(retry[1:], take["turns"][1:])
        self.assertEqual(first["text"], retry[0]["text"])
        self.assertNotEqual(first["direction"], retry[0]["direction"])
        for note in (first["direction"], retry[0]["direction"]):
            self.assertLessEqual(len(note), 250)
            self.assertEqual(note.count("«bunu da»"), 1)
            self.assertIn("«nu»", note)
            self.assertIn("Yaşın ve aksanın aynı kalsın.", note)
            self.assertNotIn("bunda", note)

    def test_shared_words_in_another_story_only_coach_the_right_actor(self):
        lines = turns("Seni de götüreceğim.", "Seni de bekliyorlar.")
        error = self.mismatch("Seni de götüreceğim. Seni de bekliyorlar.",
                              "Seni de götüreceğim. Sende bekliyorlar.")
        hint = pilot._joint_hint(lines, error)
        retry = pilot._joint_retake_turns(lines, hint)
        self.assertEqual(retry[0], lines[0])
        self.assertIn("«seni de»", retry[1]["direction"])
        self.assertIn("«ni»", retry[1]["direction"])

    def test_production_resumes_aimed_retry_without_revoking_good_audio(self):
        script = {
            "title": "İskele", "recording_format": "dialogue-v2",
            "cast": {"A": {"name": "Ali", "delivery": "Tok konuş.", "voice_type": "male"},
                     "B": {"name": "Ece", "delivery": "Sakin konuş.", "voice_type": "female"}},
            "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                {"speaker": "A", "character": "Ali", "perspective": "scene",
                 "text": "Seni de götüreceğim.", "direction": "Tok konuş. Yatıştır.",
                 "before": "none", "pause_ms": 120},
                {"speaker": "B", "character": "Ece", "perspective": "scene",
                 "text": "Seni de bekliyorlar.", "direction": "Sakin konuş. Uyar.",
                 "before": "none", "pause_ms": 200},
            ]}],
        }
        error = self.mismatch("Seni de götüreceğim. Seni de bekliyorlar.",
                              "Seni de götüreceğim. Sende bekliyorlar.")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories" / "iskele.txt").write_text("İskele.", encoding="utf-8")
            args = ("iskele.txt", 2, True, root / "state", root / "out")
            with patch.object(pilot, "ROOT", root), patch.object(pilot, "adapt", return_value=script), \
                    patch.object(pilot, "speak_dialogue",
                                 side_effect=[bytes(40), RuntimeError("kesinti"), bytes(60)]) as speak, \
                    patch.object(pilot, "verify", side_effect=[error, None]), \
                    patch.object(pilot, "render", return_value=root / "out" / "pilot.mp3"):
                with self.assertRaisesRegex(RuntimeError, "kesinti"):
                    pilot.run(*args, isolated=True)
                self.assertFalse((root / "state" / "01-01.ok").exists())
                pilot.run(*args, isolated=True)
                pilot.run(*args, isolated=True)
            first, retry, resumed = [call.args[0] for call in speak.call_args_list]
            self.assertEqual(retry, resumed)
            self.assertEqual(retry[0], first[0])
            self.assertIn("«seni de»", first[1]["direction"])
            self.assertNotEqual(retry[1]["direction"], first[1]["direction"])
            self.assertIn("«ni» hecesini tamamla", retry[1]["direction"])
            self.assertEqual((root / "state" / "01-01.pcm").read_bytes(), bytes(60))

    def test_deleted_short_word_uses_context_in_solo_and_joint(self):
        lines = turns("Geldi mi?", "Gelmedi ki.")
        single = self.mismatch("Gelmedi ki.", "Gelmedi.")
        joint = self.mismatch("Geldi mi? Gelmedi ki.", "Geldi mi? Gelmedi.")
        self.assertIn("«gelmedi ki»", pilot.solo_direction(lines, 1, True, single))
        retry = pilot._joint_retake_turns(lines, pilot._joint_hint(lines, joint))
        self.assertEqual(retry[0], lines[0])
        self.assertIn("«gelmedi ki»", retry[1]["direction"])
        single = self.mismatch("Onu mu gördün?", "Onu gördün?")
        self.assertIn("«onu mu»", pilot.retake_direction("Doğal sor.", single, text="Onu mu gördün?"))

    def test_no_foreign_words_from_cross_turn_errors_or_old_markers(self):
        lines = turns("Onu.", "De bakalım.")
        error = self.mismatch("Onu. De bakalım.", "Onda bakalım.")
        self.assertFalse(pilot._joint_hint(lines, error))
        for marker in ("onu de", "1:onu", "başka", ""):
            for line in pilot._joint_retake_turns(lines, marker):
                self.assertNotIn("«", line["direction"])
        self.assertIn("«onu»", pilot._joint_retake_turns(lines, "onu")[0]["direction"])

    def test_retake_targets_unvoiced_start_and_merged_name_without_passing_them(self):
        one = self.mismatch("Deli miyim?", "Teli miyim?")
        note = pilot.retake_direction("Dingin konuş.", one, text="Deli miyim?")
        self.assertIn("«deli» başındaki «d»", note)
        self.assertNotIn("teli", note)
        line = "Belki Cem de biner."
        two = self.mismatch(line, "Bekleyeceğim de biner.")
        note = pilot.retake_direction("Kırgın ama gülümseyerek. " * 10, two, text=line)
        self.assertIn("«belki cem»", note)
        self.assertIn("küçücük dur", note)
        self.assertLessEqual(len(note), 250)

    def test_failed_initial_vowel_boundary_preserves_entire_spoken_text(self):
        sentence = "Bavulu al da içeri gel, Cem."
        mismatch = self.mismatch(sentence, "Pavlu aldı içeri gel, Cem.")
        self.assertEqual(pilot.retake_text(sentence, mismatch), "Bavulu, al da içeri gel, Cem.")
        self.assertEqual(pilot.retake_text(sentence, None), sentence)
        for other in ("Bavulu getir.", "Bavulu, al.", "Başka biri.", sentence.ljust(450)):
            self.assertEqual(pilot.retake_text(other, mismatch), other)
        late = self.mismatch(sentence, "Bavulu el da içeri gel, Cem.")
        self.assertEqual(pilot.retake_text(sentence, late), sentence)

    def test_full_first_person_question_can_lose_a_space_but_never_a_sound(self):
        for word, particle in (("deli", "miyim"), ("haklı", "mıyım"), ("yorgun", "muyum"),
                               ("özgür", "müyüm")):
            qa._compare_transcript(f"{word} {particle}?", word+particle)
        for heard in ("Deliyim", "Teli miyim", "Deli mi", "Deli misin", "Delimıyım"):
            self.mismatch("Deli miyim", heard)
        self.mismatch("Ben de", "Bende")

    def test_brother_contraction_preserves_person_number_and_adjacent_words(self):
        for a, b in (("Ağabeyim biliyordu.", "Abim biliyordu."), ("Ağabey", "Abi"),
                     ("Ağabeyin", "Abin"), ("Ağabeyimiz", "Abimiz"),
                     ("Ağabeyiniz", "Abiniz"), ("Ağabeyler", "Abiler"),
                     ("Ağabeyimin sesini duydum.", "Abimin sesini duydum."),
                     ("ağabeyimle", "abimle"), ("Ağabeyime", "Abime"),
                     ("ağabeyinizden", "abinizden")):
            qa._compare_transcript(a, b)
            qa._compare_transcript(b, a)
        for a, b in (("Ağabeyim", "Abin"), ("Ağabeyim", "Abi"), ("Ağabeyler", "Abi"),
                     ("Ağabeyim de geldi.", "Abim geldi."), ("Ağabeyim", "Babim"),
                     ("Ağabeyi", "Abisi"), ("Ağabeyimin", "Abinin"),
                     ("Ağabeyimle", "Abime"), ("Ağabeyime", "Abim"),
                     ("Ağabeyimin sesini duydum", "Abimin sesini duymadım")):
            self.mismatch(a, b)

    def test_only_match_the_spoken_half_hour_with_the_correct_case(self):
        for expected, heard in (("Saat dokuz buçukta.", "Saat 09.30’da."),
                                ("Dokuz buçukta gel.", "9:30da gel."),
                                ("On iki buçuktan sonra.", "12:30'dan sonra."),
                                ("Saat on bir buçuk.", "Saat 11:30.")):
            qa._compare_transcript(expected, heard)
        for heard in ("09.30", "9:30'dan", "9:31'de", "10:30'da", "21:30'da",
                      "09,30'da", "9:30'da mı", "09.30.2026"):
            self.mismatch("Dokuz buçukta", heard)

    def test_strict_word_check_distinguishes_negation_and_merged_speech(self):
        for expected, heard in (("Belki de unutmuyordur.", "Belki de unutuyordur."),
                                ("O da güzel.", "Oda güzel."), ("Şunu da al.", "Şunda al."),
                                ("Ben de evdeyim.", "Bende evdeyim."), ("Geldi mi?", "Geldi.")):
            with self.subTest(expected=expected):
                self.mismatch(expected, heard)
                qa._compare_transcript(expected, expected)

    def test_both_transcripts_reject_merge_without_feeding_the_script_to_asr(self):
        for provider in ("groq", "gemini"):
            with self.subTest(provider=provider), patch.object(qa, "_check_pcm"), \
                    patch.object(qa, "_transcript", return_value=("Bunda sakla.", provider)), \
                    patch.object(qa, "_gemini_transcript", return_value="Bunda sakla.") as second:
                with self.assertRaises(qa.QualityMismatch) as caught:
                    qa.verify(b"\x00\x00" * 300, "Bunu da sakla.", "model", second_opinion=True)
                self.assertTrue(second.call_args.kwargs["review"])
                self.assertNotIn("Bunu da", str(second.call_args))
                self.assertEqual(caught.exception.expected_span, "bunu da")
