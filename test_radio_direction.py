import base64
import unittest
from unittest.mock import patch

import pilot_gemini as gemini
import pilot


class DirectionTests(unittest.TestCase):
    def test_narration_ignores_whisper_cues_but_dialogue_and_cached_takes_keep_them(self):
        line = dict(speaker="A", perspective="narration", text="Bir sır vereceğim.",
                    direction="Alçak sesle fısılda. Son sözcüğü vurgula.", before="none", pause_ms=230)
        script = dict(take_policy="scene-v2", scenes=[dict(lines=[line])])
        def delivered():
            return pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)[0]["lines"][0]
        self.assertIn("fısılda", delivered()["direction"])
        script["take_policy"] = pilot.TAKE_POLICY
        self.assertNotIn("fısılda", delivered()["direction"])
        self.assertIn("Son sözcüğü vurgula.", delivered()["direction"])
        self.assertEqual(delivered()["text"], line["text"])
        line["perspective"] = "scene"
        self.assertIn("fısılda", delivered()["direction"])

    def test_performance_carries_intent_across_perspectives_and_answers(self):
        lines = [dict(speaker=actor, perspective=mode, text=text,
                      direction="Dingin. Kararsızlığını hissettir.", pause_ms=160, before="none")
                 for actor, mode, text in (("B","narration","Dün gece kapıdaydım."),
                                           ("A","scene","Beni neden bekledin?"),
                                           ("B","scene","Döneceğini biliyordum."),
                                           ("B","inner","Öyle mi?"),
                                           ("B","narration","O zaman anladım."))]
        made = pilot.directed_lines(lines, responsive=True)
        self.assertEqual([v["text"] for v in made], [v["text"] for v in lines])
        for old, new in zip(lines, made):
            self.assertTrue(new["direction"].startswith(old["direction"]))
            self.assertIn("Ses rengini koru", new["direction"])
            self.assertLessEqual(len(new["direction"]), 250)
        self.assertIn("dinleyiciye", made[0]["direction"])
        self.assertIn("o ana dön", made[1]["direction"])
        self.assertIn("Soruyu", made[2]["direction"])
        self.assertNotIn("bekledin", made[2]["direction"])
        self.assertIn("kendine", made[3]["direction"])
        self.assertIn("paylaş", made[4]["direction"])
        self.assertEqual([v["pause_ms"] for v in made], [320, 160, 320, 320, 160])
        self.assertTrue(all(v["pause_ms"] == 160 for v in lines))
        lines[0]["direction"] = "A" * 249
        self.assertEqual(pilot.directed_lines(lines, responsive=True)[0]["direction"], "A" * 249)

    def test_cached_scene_policy_keeps_old_direction_and_cue_boundaries(self):
        lines = [dict(text="Burada mısın?", direction="Dingin.", speaker="B", pause_ms=150,
                      before="none", perspective="scene")]
        script = dict(take_policy="scene-v1", scenes=[dict(lines=lines)])
        old = pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)
        self.assertEqual(old[0]["lines"][0]["direction"], "Karşındaki kişiye anlık tepki ver. Dingin.")
        script["take_policy"] = pilot.TAKE_POLICY
        new = pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)
        self.assertIn("Ses rengini koru", new[0]["lines"][0]["direction"])

    def test_one_adaptation_supplies_actor_continuity_to_separate_tts_calls(self):
        cast = {"A": {"name": "Bekçi", "delivery": "Kelimelerin arasını açık bırak."},
                "B": {"name": "İsimsiz yolcu", "delivery": "Söze süratle gir."}}
        script = {"title": "İskele", "cast": cast, "scenes": [
            {"lines": [{"character": "Bekçi", "text": "Sen miydin?", "direction": "Ayak sesine şaşır."},
                       {"character": "İsimsiz yolcu", "text": "Bekledin mi?", "direction": "Vakit kazanmaya çalış."}]},
            {"lines": [{"character": "Bekçi", "text": "Yürüyelim.", "direction": "Çabuk karar ver."}]},
        ]}
        audio = {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "audio/l16;rate=24000", "data": base64.b64encode(bytes(8)).decode(),
        }}]}}]}
        with patch.object(gemini, "request_json", return_value=script) as writer, patch.object(
                gemini, "generate_content", return_value=audio) as call:
            result = gemini.adapt("Kaynak öykü", 2)
            first, other = result["scenes"][0]["lines"]
            last = result["scenes"][1]["lines"][0]
            self.assertEqual([line["speaker"] for line in (first, other, last)], ["A", "B", "A"])
            writer.assert_called_once()
            call.assert_not_called()
            self.assertEqual(first["text"], script["scenes"][0]["lines"][0]["text"])
            self.assertEqual(first["direction"], "Kelimelerin arasını açık bırak. Ayak sesine şaşır.")
            self.assertEqual(other["direction"], "Söze süratle gir. Vakit kazanmaya çalış.")
            self.assertEqual(last["direction"], "Kelimelerin arasını açık bırak. Çabuk karar ver.")
            gemini.speak(last["text"], last["direction"], "Kore")
            part = call.call_args.args[1]["contents"][0]["parts"][0]
            self.assertEqual(part, {"text": "Yürüyelim.", "speechMetadata": {"style": last["direction"]}})

    def test_monologue_and_direction_budget(self):
        intention = "Gözünü kapayarak " + "biraz " * 24 + "bekle."
        narrator_intention = "Yağmurlu iskelenin serinliğini " + "yavaş " * 22 + "duyur."
        script = {"cast": {"A": {"name": "Yolcu", "delivery": "Konuşurken cümlenin sonuna doğru yavaşla."}},
                  "scenes": [{"lines": [{"character": "Yolcu", "direction": intention},
                                        {"character": "Anlatıcı", "direction": narrator_intention}]}]}
        first, narrator = gemini._prepare_performances(script)["scenes"][0]["lines"]
        self.assertEqual(first["direction"], script["cast"]["A"]["delivery"] + " " + intention)
        self.assertLessEqual(len(first["direction"]), 250)
        self.assertTrue(narrator["direction"].startswith(gemini.NARRATOR_DELIVERY))
        self.assertTrue(narrator["direction"].endswith(narrator_intention))
        self.assertLessEqual(len(narrator["direction"]), 250)

    def test_narrator_voice_and_acting_guide_separate_narration_from_dialogue(self):
        self.assertEqual(gemini.VOICES["N"], "Schedar")
        self.assertEqual(len(set(gemini.VOICES.values())), 3)
        guide = gemini.acting_guide(3, "İki sahne kur.", 36, gemini.FINAL_ENDING)
        self.assertIn("N için Schedar", guide)
        self.assertIn("olayın havasına göre şekil alır", guide)
        self.assertIn("sahne içindeki karakterlerin tonunu", guide)
        self.assertIn("görsel sahne tasviri yazma", guide)
        self.assertIn("asla kopyalama", guide)
        self.assertIn("ses efekti ekleme", guide)

    def test_direction_copying_or_prefixing_baseline_delivery_is_rejected(self):
        for role, line_dir in (
            ("Yolcu", "Sakin konuş."),
            ("Yolcu", "  SAKİN KONUŞ  "),
            ("Yolcu", "Sakin konuş. Yavaşça sor."),
            ("Anlatıcı", gemini.NARRATOR_DELIVERY),
            ("Anlatıcı", gemini.NARRATOR_DELIVERY + " Yavaş anlat."),
        ):
            script = {"cast": {"A": {"name": "Yolcu", "delivery": "Sakin konuş."}},
                      "scenes": [{"lines": [{"character": role, "direction": line_dir}]}]}
            with self.subTest(role=role, line_dir=line_dir), self.assertRaisesRegex(ValueError, "temel söyleyişi tekrar"):
                gemini._prepare_performances(script)

    def test_adapt_retries_on_direction_copy_repetition_and_schema_validation(self):
        bad_copy = {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                    "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                        {"character": "Derya", "text": "Geldin mi?", "direction": "Aceleci başla.",
                         "before": "none", "pause_ms": 200}]}]}
        bad_repeat = {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                      "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                          {"character": "Derya", "text": "Geldin mi?", "direction": "Sözleri hızlı uzat.",
                           "before": "none", "pause_ms": 200},
                          {"character": "Derya", "text": "Neredeydin?", "direction": "Sözleri hızlı uzat.",
                           "before": "none", "pause_ms": 200}]}]}
        bad_pause = {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                     "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                         {"character": "Derya", "text": "Geldin mi?", "direction": "Şaşkınlıkla sor.",
                          "before": "none", "pause_ms": 2500}]}]}
        def make_good():
            return {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                    "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                        {"character": "Derya", "text": "Geldin mi?", "direction": "Şaşkınlıkla sor.",
                         "before": "none", "pause_ms": 200},
                        {"character": "Derya", "text": "Neredeydin?", "direction": "Rahatlayarak yumuşa.",
                         "before": "none", "pause_ms": 300}]}]}
        import pilot
        with patch.object(gemini, "request_json", side_effect=[bad_copy, bad_repeat, make_good()]) as writer:
            result = gemini.adapt("Öykü", 2, validate=lambda s: pilot.valid_script(s, 2))
        self.assertEqual(writer.call_count, 3)
        self.assertIn("temel söyleyişi tekrar", writer.call_args_list[1].args[1])
        self.assertIn("Derya repliklerinde aynı direction tekrarlanıyor", writer.call_args_list[2].args[1])
        self.assertEqual(result["scenes"][0]["lines"][0]["direction"], "Aceleci başla. Şaşkınlıkla sor.")

        with patch.object(gemini, "request_json", side_effect=[bad_pause, make_good()]) as writer:
            gemini.adapt("Öykü", 2, validate=lambda s: pilot.valid_script(s, 2))
        self.assertEqual(writer.call_count, 2)
        self.assertIn("senaryo alanları geçersiz", writer.call_args_list[1].args[1])

        with patch.object(gemini, "request_json", side_effect=[bad_copy, bad_copy, bad_copy]) as writer:
            with self.assertRaisesRegex(ValueError, "temel söyleyişi tekrar"):
                gemini.adapt("Öykü", 2)
        self.assertEqual(writer.call_count, 3)

    def test_missing_actor_is_rejected(self):
        script = {"cast": {"A": {"name": "Çırak", "delivery": "Ölçerek konuş."}},
                  "scenes": [{"lines": [{"character": "Usta", "direction": "Bekle."}]}]}
        with self.assertRaisesRegex(ValueError, "oyuncusu"):
            gemini._prepare_performances(script)

    def test_two_actors_cannot_claim_the_same_character(self):
        actor = {"name": "Kemal", "delivery": "Sakin konuş."}
        with self.assertRaisesRegex(ValueError, "benzersiz"):
            gemini._prepare_performances({"cast": {"A": actor, "B": dict(actor)}, "scenes": []})
