import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pilot
import radio_episode as episode
from pilot_gemini import FINAL_ENDING, SERIAL_ENDING


BOOK = "Mühür kırıldı.\n=== BÖLÜM ===\nMektup açıldı."


def scene(word_count):
    # Small individual lines, with enough total spoken material for a long scene.
    return {"ambience": "room", "lines": [
        {"character": "Elif", "text": "ses " * min(30, word_count - i),
         "before": "none", "pause_ms": 200, "direction": "Karşılık bekle."}
        for i in range(0, word_count, 30)]}


def plan(count):
    return {"title": "Mühür", "cast": {"A": {"name": "Elif", "delivery": "Sakin konuş."}},
            "beats": [f"{i + 1}. olay" for i in range(count)]}


class EpisodeTests(unittest.TestCase):
    def test_source_boundary_and_auto_or_explicit_ending(self):
        first, continues = episode.select_episode(BOOK.replace("\n", "\r\n"), 1, 15, "Otomatik")
        self.assertTrue(continues)
        self.assertEqual(json.loads(first)["uyarlanacak_metin"], "Mühür kırıldı.")
        self.assertEqual(json.loads(first)["sonraki_bölümün_başı"], "Mektup açıldı.")
        last, continues = episode.select_episode(BOOK, 2, 20, "Otomatik")
        self.assertFalse(continues)
        self.assertEqual(json.loads(last)["önceki_bölümün_sonu"], "Mühür kırıldı.")
        self.assertEqual(episode.select_episode(" Oyun. ", 1, 3, "Devamı var"), ("Oyun.", True))
        self.assertFalse(episode.select_episode(BOOK, 1, 15, "Final")[1])
        for book, number in [(BOOK, 0), (BOOK, 3), ("=== BÖLÜM ===\nboş", 1), ("a" * 64001, 1)]:
            with self.assertRaises(ValueError):
                episode.select_episode(book, number, 20, "Otomatik")

    def test_both_long_durations_resume_before_spending_speech_quota(self):
        for minutes, count in ((15, 5), (20, 6)):
            with self.subTest(minutes=minutes), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "stories").mkdir()
                (root / "stories" / "kitap.txt").write_text(BOOK, encoding="utf-8")
                state, out = root / "state", root / "output"
                words = round(minutes * 110 / count)
                args = ("kitap.txt", minutes, False, state, out)
                with patch.object(pilot, "ROOT", root), patch.object(
                        episode, "request_json", side_effect=[plan(count), scene(words), RuntimeError("kota")]
                        ) as write, patch.object(pilot, "speak") as speak:
                    with self.assertRaisesRegex(RuntimeError, "kota"):
                        pilot.run(*args)
                    self.assertIn(SERIAL_ENDING, write.call_args_list[0].args[1])
                    self.assertNotIn(SERIAL_ENDING, write.call_args.args[1])
                    self.assertIsInstance(json.loads(write.call_args.args[2])["kaynak"], dict)
                    speak.assert_not_called()
                with patch.object(pilot, "ROOT", root), patch.object(
                        episode, "request_json", side_effect=[scene(words) for _ in range(count - 1)]
                        ) as write, patch.object(pilot, "speak", return_value=b"12"), patch.object(
                        pilot, "verify"), patch.object(pilot, "render"):
                    pilot.run(*args, resume=True)
                self.assertEqual(write.call_count, count - 1)
                script = json.loads((out / "senaryo.json").read_text(encoding="utf-8"))
                self.assertEqual(len(script["scenes"]), count)
                self.assertEqual(script["episode"], {"number": 1, "target_minutes": minutes, "ending": "Devamı var"})
                self.assertEqual(len(list(state.glob("*.ok"))), count * len(scene(words)["lines"]))
                with patch.object(pilot, "ROOT", root), self.assertRaisesRegex(ValueError, "senaryo bulunamadı"):
                    pilot.run(*args, episode=2, resume=True)

    def test_too_short_scene_rewritten_before_recording(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                episode, "request_json", side_effect=[plan(5), scene(10), scene(20), scene(25)]) as write:
            draft = Path(tmp) / "draft.json"
            with self.assertRaisesRegex(ValueError, "1. sahne"):
                episode.long_script("Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script)
            self.assertIn("10 sözcük", write.call_args.args[1])
            self.assertIn("düzeltilecek_replikler", json.loads(write.call_args.args[2]))
            self.assertIn(FINAL_ENDING, write.call_args_list[0].args[1])
            self.assertEqual(json.loads(draft.read_text(encoding="utf-8"))["scenes"], [])

    def test_short_finale_fits_duration_of_whole_episode(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            saved = [scene(n) for n in (355, 340, 343, 329)]
            episode.save_draft(draft, plan(5), saved)
            with patch.object(episode, "request_json", return_value=scene(207)) as write:
                script = episode.long_script("Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script)
            write.assert_called_once()
            self.assertEqual(len(script["scenes"]), 5)

    def test_groq_continues_a_partially_written_gemini_episode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state"
            state.mkdir()
            (root / "stories").mkdir()
            (root / "stories" / "kitap.txt").write_text("Öykü", encoding="utf-8")
            previous = plan(5)
            saved = [scene(330), scene(330)]
            for i, item in enumerate(saved, 1):
                item["id"] = f"scene-{i:02d}"
                episode._prepare_performances({"cast": previous["cast"], "scenes": [item]})
            legacy = pilot.identity("script-v1", "Öykü", 15, "old-text")
            episode.save_draft(state / (legacy + ".draft.json"), previous, saved)
            with patch.object(pilot, "ROOT", root), patch.dict(
                    pilot.os.environ, {"PILOT_TEXT_MODEL": "old-text", "PILOT_SCRIPT_MODEL": "groq-model"}), patch.object(
                    episode, "request_json", side_effect=[scene(330) for _ in range(3)]) as writer, patch.object(
                    pilot, "speak", side_effect=RuntimeError("stop at audio")):
                with self.assertRaisesRegex(RuntimeError, "stop at audio"):
                    pilot.run("kitap.txt", 15, False, state, root / "out", resume=True)
            self.assertEqual([call.args[0] for call in writer.call_args_list], ["groq-model"] * 3)
            self.assertEqual(json.loads((root / "out/senaryo.json").read_text(encoding="utf-8"))["scenes"][:2], saved)
