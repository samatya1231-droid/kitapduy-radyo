import base64
import unittest
from unittest.mock import patch

import pilot_gemini as gemini


class DirectionTests(unittest.TestCase):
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
        self.assertEqual(gemini.VOICES["N"], "Gacrux")
        self.assertEqual(len(set(gemini.VOICES.values())), 3)
        guide = gemini.acting_guide(3, "İki sahne kur.", 36, gemini.FINAL_ENDING)
        self.assertIn("N için Gacrux", guide)
        self.assertIn("olayın havasına göre şekil alır", guide)
        self.assertIn("sahne içindeki karakterlerin tonunu", guide)
        self.assertIn("görsel sahne tasviri yazma", guide)

    def test_missing_actor_is_rejected(self):
        script = {"cast": {"A": {"name": "Çırak", "delivery": "Ölçerek konuş."}},
                  "scenes": [{"lines": [{"character": "Usta", "direction": "Bekle."}]}]}
        with self.assertRaisesRegex(ValueError, "oyuncusu"):
            gemini._prepare_performances(script)

    def test_two_actors_cannot_claim_the_same_character(self):
        actor = {"name": "Kemal", "delivery": "Sakin konuş."}
        with self.assertRaisesRegex(ValueError, "benzersiz"):
            gemini._prepare_performances({"cast": {"A": actor, "B": dict(actor)}, "scenes": []})
