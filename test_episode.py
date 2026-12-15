import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pilot
import pilot_writer
import radio_episode as episode
from pilot_gemini import FINAL_ENDING, SERIAL_ENDING, _SCENE_REQUIRED


BOOK = "Mühür kırıldı.\n=== BÖLÜM ===\nMektup açıldı."


def scene(word_count, *, character="Elif", perspective="scene"):
    # Small individual lines, with enough total spoken material for a long scene.
    return {"ambience": "room", "lines": [
        {"character": character, "perspective": perspective, "text": "ses " * min(30, word_count - i),
         "before": "none", "pause_ms": 200, "direction": f"Niyet {idx + 1} ile karşılık bekle."}
        for idx, i in enumerate(range(0, word_count, 30))]}


def plan(count):
    return {"title": "Mühür", "cast": {"A": {"name": "Elif", "delivery": "Sakin konuş."}},
            "beats": [f"{i + 1}. olay" for i in range(count)]}


class EpisodeTests(unittest.TestCase):
    def test_auto_chapters_preserve_all_text_and_endings(self):
        first = "BİRİNCİ BÖLÜM\n" + "Gece oldu. " * 150
        second = "İKİNCİ BÖLÜM\n" + "Güneş doğdu. " * 175
        book = first + "\r\n   " + second
        parts = episode.source_sections(book, 2, auto_split=True)
        self.assertEqual(parts, [first.strip(), second.strip()])
        for n in (1, 2):
            raw, more = episode.select_episode(book, n, 2, "Otomatik", auto_split=True)
            self.assertEqual(json.loads(raw)["uyarlanacak_metin"], parts[n - 1])
            self.assertEqual(more, n == 1)
        self.assertEqual(episode.select_episode(book, 1, 2, "Otomatik")[1], False)
        with self.assertRaisesRegex(ValueError, "2 bölüm"):
            episode.select_episode(book, 3, 2, "Otomatik", auto_split=True)

    def test_large_unmarked_novel_partitions_at_sentences_without_loss(self):
        book = " ".join(f"Dr. Selim {n}. sokağa yürüdü." for n in range(6000))
        for minutes in episode.DURATIONS:
            parts = episode.source_sections(book, minutes, auto_split=True)
            self.assertGreater(len(parts), 1)
            self.assertEqual(" ".join(parts), book)
            for part in parts:
                self.assertLessEqual(len(part), episode.source_limit(minutes))
                self.assertTrue(part.startswith("Dr. Selim ") and part.endswith("yürüdü."))

    def test_manual_dividers_take_precedence_and_invalid_source_fails(self):
        a, b = "Yola çıktı. " * 350, "Ulaştı."
        book = a + "\n=== BÖLÜM ===\n" + b
        self.assertEqual(episode.source_sections(book, 2, auto_split=True), [a.strip(), b])
        for bad in ("", "  ", "=== BÖLÜM ===\nson", "a" * 64001):
            with self.assertRaises(ValueError):
                episode.source_sections(bad, 15, auto_split=True)

    def test_plan_only_cli_writes_counts_without_source_or_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = root / "summary.md"
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GROQ_", "GEMINI_", "PILOT_"))}
            env.update(PILOT_AUTO_SPLIT="true", GITHUB_STEP_SUMMARY=str(summary))
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(pilot.__file__).resolve()),
                                     "--plan-only", "--story", "son-vapur.txt", "--minutes", "2"],
                                    env=env, cwd=root, capture_output=True, check=True, encoding="utf-8")
            report = summary.read_text(encoding="utf-8")
            self.assertIn("1 bölüm", report)
            self.assertIn("Final", report)
            self.assertNotIn("Derya", result.stdout + report)
            self.assertEqual(list(root.iterdir()), [summary])

    def test_automatic_and_legacy_resume_keep_original_source(self):
        for automatic in (True, False):
            with self.subTest(automatic=automatic), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "stories").mkdir()
                book = "Hava karardı. " * 350
                (root / "stories" / "roman.txt").write_text(book, encoding="utf-8")
                state, out = root / "state", root / "out"
                script = {"title": "Akşam", "scenes": [{"id": "giriş", "ambience": "room", "lines": [
                    {"speaker": "A", "text": "Geç kaldık.", "direction": "Fısılda.",
                     "before": "none", "pause_ms": 200}]}]}
                args = ("roman.txt", 2, False, state, out)
                with patch.object(pilot, "ROOT", root), patch.object(pilot, "adapt", return_value=script) as writer, \
                        patch.object(pilot, "speak", side_effect=[RuntimeError("kesinti"), b"12"]), \
                        patch.object(pilot, "verify"), patch.object(pilot, "render"):
                    with self.assertRaisesRegex(RuntimeError, "kesinti"):
                        pilot.run(*args, auto_split=automatic)
                    if automatic:
                        selected = json.loads(writer.call_args.args[0])
                        self.assertLess(len(selected["uyarlanacak_metin"]), len(book) - 1)
                        self.assertEqual(writer.call_args.args[3], SERIAL_ENDING)
                    else:
                        self.assertEqual(writer.call_args.args[0], book.strip())
                        (state / "source-mode.txt").unlink()  # Simulate a pre-split cache.
                    pilot.run(*args, resume=True, auto_split=not automatic)
                    writer.assert_called_once()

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

    def test_workflow_durations_match_cli(self):
        options = str([str(m) for m in episode.DURATIONS])
        for name in ("radyo.yml", "gunluk.yml"):
            workflow = (pilot.ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertIn("options: " + options, workflow.split("      dakika:\n")[1].split("      bolum:\n")[0])

    def test_long_durations_resume_before_spending_speech_quota(self):
        for minutes, count in ((10, 4), (15, 5), (20, 6)):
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

    def test_named_narrator_on_resume_keeps_approved_scenes_and_cast(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            outline = plan(4)
            outline["cast"]["B"] = {"name": "Ali", "delivery": "Kararlı konuş."}
            first = scene(218, perspective="narration")
            first["id"] = "ilk"
            episode._prepare_performances({"cast": outline["cast"], "scenes": [first]})
            episode.save_draft(draft, outline, [first])
            wrong = scene(290, character="Ali", perspective="narration")
            generic = scene(290, character="Anlatıcı", perspective="narration")
            with patch.object(episode, "request_json", side_effect=[wrong, generic, scene(290), scene(290)]) as ask:
                script = episode.long_script("Metin", 10, "model", SERIAL_ENDING, draft,
                                             pilot.valid_script, narrator="Elif")
            self.assertEqual(script["scenes"][0], first)
            self.assertEqual(ask.call_count, 4)
            self.assertEqual(wrong["lines"][0]["character"], "Ali")
            self.assertEqual(script["scenes"][1]["lines"][0]["speaker"], "A")
            guide = ask.call_args_list[0].args[1]
            self.assertIn('character="Elif"', guide)
            self.assertNotIn('character="Anlatıcı"', guide)
            props = ask.call_args.args[3]["properties"]["lines"]["items"]["properties"]
            self.assertEqual(props["character"]["enum"], ["Elif", "Ali"])
            self.assertNotIn("enum", episode._SCENE_FIELDS["lines"]["items"]["properties"]["character"])

    def test_short_final_scene_uses_remaining_episode_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            responses = [plan(4), scene(218), scene(213), scene(226), scene(234), scene(350)]
            with patch.object(episode, "request_json", side_effect=responses) as ask:
                result = episode.long_script("Metin", 10, "model", SERIAL_ENDING, draft, pilot.valid_script)
            self.assertEqual(len(result["scenes"]), 4)
            self.assertIn("en az 293", ask.call_args.args[1])
            self.assertIn("137 sözcük daha ekle", ask.call_args.args[1])
            fields = pilot_writer._strict_schema(ask.call_args.args[3])["properties"]["lines"]
            self.assertEqual((fields["minItems"], fields["maxItems"]), (26, 32))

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
            with patch.object(episode, "request_json", return_value=scene(127)) as write:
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

    def test_long_script_matches_turkish_dotted_and_dotless_i_narrators(self):
        for cast_name, narrator in (
            ("İsmail", "ismail"),
            ("İSMAİL", "İsmail"),
            ("Işık", "ışık"),
            ("IŞIK", "Işık"),
            ("İlker", "ilker"),
        ):
            with self.subTest(cast_name=cast_name, narrator=narrator), tempfile.TemporaryDirectory() as tmp:
                draft = Path(tmp) / "draft.json"
                outline = {
                    "title": "Kıyı",
                    "theme": "dram",
                    "cast": {"A": {"name": cast_name, "delivery": "Sakin konuş."}},
                    "beats": [f"{i + 1}. olay" for i in range(5)],
                }
                scenes = [scene(330, character=cast_name, perspective="narration") for _ in range(5)]
                with patch.object(episode, "request_json", side_effect=[outline, *scenes]):
                    script = episode.long_script(
                        "Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script, narrator=narrator
                    )
                self.assertEqual(script["theme"], "dram")
                self.assertEqual(len(script["scenes"]), 5)

        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            outline = {
                "title": "Kıyı",
                "cast": {"A": {"name": "İsmail", "delivery": "Sakin konuş."}},
                "beats": [f"{i + 1}. olay" for i in range(5)],
            }
            with patch.object(episode, "request_json", return_value=outline):
                with self.assertRaisesRegex(ValueError, "anlatıcı"):
                    episode.long_script(
                        "Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script, narrator="Işık"
                    )

    def test_long_script_rejects_repeated_directions_and_retries(self):
        monotone = {"ambience": "room", "lines": [
            {"character": "Elif", "text": "ses " * 30,
             "before": "none", "pause_ms": 200, "direction": "Karşılık bekle."}
            for _ in range(11)]}
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            with patch.object(
                episode, "request_json", side_effect=[plan(5), monotone, scene(330), *(scene(330) for _ in range(4))]
            ) as write:
                script = episode.long_script("Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script)
            self.assertEqual(len(script["scenes"]), 5)
            self.assertIn("aynı direction tekrarlanıyor", write.call_args_list[2].args[1])

        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            with patch.object(episode, "request_json", side_effect=[plan(5), monotone, monotone, monotone]):
                with self.assertRaisesRegex(ValueError, "direction"):
                    episode.long_script("Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script)

    def test_long_script_validates_plan_theme_before_saving_draft(self):
        for bad_theme in ("rock", "", None, 42):
            with self.subTest(bad_theme=bad_theme), tempfile.TemporaryDirectory() as tmp:
                draft = Path(tmp) / "draft.json"
                bad_plan = {**plan(5), "theme": bad_theme}
                with patch.object(episode, "request_json", return_value=bad_plan):
                    with self.assertRaisesRegex(ValueError, "teması geçersiz"):
                        episode.long_script("Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script)
                self.assertFalse(draft.exists())

    def test_long_script_scene_schema_keeps_space_and_music_mode_optional_nullable(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.json"
            nullable_scene = {**scene(330), "space": None, "music_mode": None}
            responses = [plan(5), nullable_scene, *(scene(330) for _ in range(4))]
            with patch.object(episode, "request_json", side_effect=responses) as write:
                script = episode.long_script("Metin", 15, "model", FINAL_ENDING, draft, pilot.valid_script)
            scene_schema = write.call_args_list[1].args[3]
            self.assertEqual(scene_schema["required"], _SCENE_REQUIRED)
            self.assertNotIn("space", scene_schema["required"])
            self.assertNotIn("music_mode", scene_schema["required"])
            strict = pilot_writer._strict_schema(scene_schema)["properties"]
            for field in ("space", "music_mode"):
                self.assertIn({"type": "null"}, strict[field]["anyOf"])
            for field in ("id", "ambience", "lines"):
                self.assertNotIn("anyOf", strict[field])
            self.assertNotIn("space", script["scenes"][0])
            self.assertNotIn("music_mode", script["scenes"][0])

    def test_scene_sources_prefers_turkish_transitions_and_dividers_within_window(self):
        filler = "Oda sessizdi, masadaki saat ağır ağır ilerliyordu. "

        # 1) Ornamental dividers (***, ---, ===) inside ±25% beat an exact-midpoint plain paragraph.
        for divider in ("***", "---", "==="):
            with self.subTest(divider=divider):
                p1 = filler * 5  # Plain break right near midpoint (~45%), divider at ~58% (within ±25% of 50%).
                p2 = filler * 2
                p3 = "Masada mühürlü zarf bekliyordu. " + filler * 4
                text = f"{p1}\n\n{p2}\n\n{divider}\n\n{p3}"
                slices = episode.scene_sources(text, 2)
                self.assertEqual("".join(s["uyarlanacak_metin"] for s in slices), text)
                self.assertTrue(slices[1]["uyarlanacak_metin"].startswith("Masada mühürlü zarf"))
                self.assertTrue(0.35 * len(text) <= len(slices[0]["uyarlanacak_metin"]) <= 0.65 * len(text))

        # 2) Turkish time/location paragraph openings (including dotted İ in "İçeri girdiğinde") beat plain breaks.
        s1_a = "Komiser dosyayı kapatıp pencereden yağmura baktı. " * 4
        s1_b = "Koridorda tek tük ayak sesleri uzaklaştı. " * 2
        s2_a = "Ertesi sabah limanda sis henüz dağılmamıştı. " + ("Martılar iskelede dönüyordu. " * 4)
        s2_b = "Rıhtımdaki fener solukça yanmaya devam etti. " * 2
        s3_a = "İçeri girdiğinde masanın üstünde yalnız bir anahtar vardı. " + ("Saat tam dokuzu vurdu. " * 6)
        story = f"{s1_a}\n\n{s1_b}\n\n{s2_a}\n\n{s2_b}\n\n{s3_a}"
        slices = episode.scene_sources(story, 3)
        self.assertEqual("".join(s["uyarlanacak_metin"] for s in slices), story)
        self.assertTrue(slices[1]["uyarlanacak_metin"].startswith("Ertesi sabah"))
        self.assertTrue(slices[2]["uyarlanacak_metin"].startswith("İçeri girdiğinde"))

        # 3) All key Turkish transition openers trigger preference over plain breaks within ±25%.
        for opener in (
            "O akşam",
            "Bir saat sonra",
            "Kapının önünde",
            "Merdivenleri",
            "Odaya",
            "Sokakta",
            "Sonra",
            "Ertesi gün",
        ):
            with self.subTest(opener=opener):
                a = filler * 5
                b = filler * 2  # Plain break right near 50%
                c = f"{opener} beklenen işaret nihayet duyuldu. " + filler * 5
                txt = f"{a}\n\n{b}\n\n{c}"
                parts = episode.scene_sources(txt, 2)
                self.assertEqual("".join(p["uyarlanacak_metin"] for p in parts), txt)
                self.assertTrue(parts[1]["uyarlanacak_metin"].startswith(opener))

        # 4) Transitions far outside ±25% never starve scene budgets.
        early = "Ertesi sabah erkenden uyandım. "
        body = "\n\n".join(filler * 4 for _ in range(8))
        unbalanced_text = f"Giriş cümlesi bitti.\n\n***\n\n{early}{body}"
        balanced = episode.scene_sources(unbalanced_text, 2)
        self.assertEqual("".join(p["uyarlanacak_metin"] for p in balanced), unbalanced_text)
        self.assertGreater(len(balanced[0]["uyarlanacak_metin"]), len(unbalanced_text) * 0.35)
        self.assertLess(len(balanced[0]["uyarlanacak_metin"]), len(unbalanced_text) * 0.65)
