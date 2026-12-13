"""Exercise the same daily job transitions without any provider calls."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily
import pilot
import pilot_gemini as gemini
from pilot_writer import QuotaPause
from radio_cast import ProjectState, bind_cast
from test_provider_keys import failure


def scene():
    def line(who, mode, text, how):
        return dict(character=who, perspective=mode, text=text, direction=how, pause_ms=350, before="none")
    return {"cast": {"A": {"name": "Holmes", "delivery": "Kısa konuş."},
                     "B": {"name": "Watson", "delivery": "Yalın konuş."}},
            "title": "İz", "scenes": [{"id": "ilk", "ambience": "room", "lines": [
                line("Watson", "narration", "Kapıya geldiğimde hava kararmıştı.", "Bir anıyı paylaş."),
                line("Holmes", "scene", "Geç kaldın.", "Sitem et."),
                line("Watson", "scene", "Yol kapalıydı.", "Kendini savun."),
                line("Watson", "inner", "Neden bu kadar gergindi?", "Çekinerek düşün.")]}]}


class DailyTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "stories").mkdir()
        self.story = self.root / "stories/roman.txt"
        self.story.write_text("Bir gece.\n=== BÖLÜM ===\nErtesi gün.", encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {k: "" for k in
                          ("PILOT_CAST_TOKEN", "PILOT_CAST_BRANCH", "GITHUB_STEP_SUMMARY", "PILOT_TTS_MODEL")}))
        self.enterContext(patch.object(pilot, "ROOT", self.root))
        self.enterContext(patch.object(daily, "STATE", self.root / "state"))
        self.enterContext(patch.object(daily, "OUTPUT", self.root / "out"))
        self.store = ProjectState(self.root, daily.QUEUE, daily.validate, "test")
        self.opts = dict(STORY="roman.txt", SPLIT="true", MINUTES="2", EPISODE="1", NARRATOR="Watson")

    def prepare(self, action, day=1):
        return daily.prepare(self.store, action, self.opts, f"2026-12-{day:02d}", str(200 + day))

    def test_no_opt_in_no_run_and_no_duplicate_or_skipped_days(self):
        self.assertIsNone(self.prepare("schedule"))
        job = self.prepare("Başlat")
        self.assertIsNone(self.prepare("schedule"))
        with self.assertRaises(ValueError):
            self.prepare("Başlat")
        daily.finish(self.store, job, "quota", False, True)
        next_job = self.prepare("schedule", 2)
        self.assertEqual((next_job["episode"], next_job["checkpoint"]), (1, True))
        daily.finish(self.store, next_job, "ready", True, False)
        self.assertIsNone(self.prepare("schedule", 2))
        last = self.prepare("schedule", 3)
        self.assertEqual((last["episode"], last["checkpoint"]), (2, False))
        daily.finish(self.store, last, "ready", True, False)
        self.assertIsNone(self.prepare("schedule", 4))
        self.assertEqual(self.store.load()[0]["status"], "done")

    def test_only_manual_resume_of_failed_episode_can_retry_today(self):
        first = self.prepare("Başlat")
        daily.finish(self.store, first, "error", False, False)
        self.assertIsNone(self.prepare("schedule"))
        retry = self.prepare("Sürdür")
        self.assertEqual((retry["episode"], retry["session"]), (1, first["session"]))
        daily.finish(self.store, retry, "quota", False, True)
        self.prepare("Duraklat")
        self.assertIsNone(self.prepare("Sürdür"))
        self.assertIsNone(self.prepare("schedule"))
        tomorrow = self.prepare("schedule", 2)
        self.assertTrue(tomorrow["checkpoint"])
        daily.finish(self.store, tomorrow, "ready", True, False)
        self.prepare("Duraklat", 2)
        self.assertIsNone(self.prepare("Sürdür", 2))
        self.assertEqual(self.prepare("schedule", 3)["episode"], 2)

    def test_missing_upload_or_checkpoint_never_resynthesizes_approved_work(self):
        job = self.prepare("Başlat")
        daily.finish(self.store, job, "ready", False, True)
        self.assertIsNone(self.prepare("schedule", 2))
        job = self.prepare("Sürdür", 2)
        self.assertEqual(job["episode"], 1)
        with patch.object(pilot, "run") as run, self.assertRaisesRegex(RuntimeError, "ara kayıt"):
            daily.produce(job)
        run.assert_not_called()

    def test_pause_and_source_change_block_automatic_production(self):
        self.prepare("Başlat")
        self.prepare("Duraklat")
        self.assertIsNone(self.prepare("schedule", 2))
        self.story.write_text("Değişti.", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "sınırları"):
            self.prepare("Sürdür", 2)
        self.assertEqual(self.store.load()[0]["status"], "paused")
        self.prepare("Kapat", 3)
        self.assertIsNone(self.prepare("schedule", 4))

    def test_stale_finish_cannot_advance_a_paused_series(self):
        first = self.prepare("Başlat")
        self.prepare("Duraklat")
        with self.assertRaisesRegex(RuntimeError, "değişmiş"):
            daily.finish(self.store, first, "ready", True, False)

    def test_voice_quota_restores_first_person_and_separate_takes_next_day(self):
        job = self.prepare("Başlat")
        def render(scenes, state, output):
            (output / "pilot.mp3").write_bytes(b"offline")
        with patch.object(gemini, "request_json", return_value=scene()) as writer, \
                patch.object(pilot, "speak", return_value=b"12") as solo, \
                patch.object(pilot, "speak_dialogue", side_effect=[QuotaPause("429"), b"34"]) as pair, \
                patch.object(pilot, "verify"), patch.object(pilot, "render", side_effect=render):
            self.assertEqual(daily.produce(job), "quota")
            self.assertEqual(solo.call_count, 1)
            daily.finish(self.store, job, "quota", False, True)
            self.assertEqual(daily.produce(self.prepare("schedule", 2)), "ready")
            writer.assert_called_once()
            self.assertIn("Watson", writer.call_args.args[1])
            self.assertEqual(solo.call_count, 2)
            self.assertEqual(pair.call_count, 2)
            self.assertEqual(solo.call_args_list[0].args[2], pair.call_args.args[1]["B"])
            self.assertIn("dinleyiciye", solo.call_args_list[0].args[1])
            self.assertIn("karşındaki", pair.call_args.args[0][0]["direction"])
            self.assertIn("karşılık ver", pair.call_args.args[0][1]["direction"])
            self.assertIn("kendine", solo.call_args_list[1].args[1].lower())
            script = json.loads((daily.OUTPUT / "senaryo.json").read_text(encoding="utf8"))
            self.assertEqual(script["narrated_by"], "Watson")
            self.assertEqual(script["episode"]["ending"], "Devamı var")

    def test_narrator_is_checked_before_speech_and_keeps_his_voice_after_slot_swap(self):
        wrong = scene()
        wrong["scenes"][0]["lines"][0]["character"] = "Anlatıcı"
        with patch.object(gemini, "request_json", side_effect=[wrong, scene()]) as writer:
            script = gemini.adapt("Öykü", 2, narrator="Watson")
        self.assertEqual(writer.call_count, 2)
        original, cast = bind_cast(script, None, gemini.DEFAULT_TTS_MODEL)
        new = scene()
        new["cast"]["A"], new["cast"]["B"] = new["cast"]["B"], new["cast"]["A"]
        changed, _ = bind_cast(gemini._prepare_performances(new), cast, "other")
        self.assertEqual(original["recording"]["voices"]["B"], changed["recording"]["voices"]["A"])

    def test_grouping_respects_effects_perspective_and_legacy_receipts(self):
        script = gemini._prepare_performances(scene())
        def takes():
            return pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)[0]["lines"]
        self.assertEqual(len(takes()), 4)
        script["take_policy"] = "scene-v1"
        start = copy.deepcopy(script)
        self.assertEqual([line["speaker"] for line in takes()], ["B", "AB", "B"])
        self.assertEqual(script, start)
        for index, key, value in ((1, "pause_ms", 450), (2, "before", "paper"), (1, "perspective", "inner")):
            with patch.dict(script["scenes"][0]["lines"][index], {key: value}):
                self.assertEqual(len(takes()), 4)

    def test_gemini_exhaustion_yields_typed_quota_and_distinguishes_other_errors(self):
        payload = {"generationConfig": {"responseModalities": ["AUDIO"]}}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake"}), \
                patch.object(gemini, "_model_retry_at", {}), patch.object(gemini, "_quota_models", set()), \
                patch.object(gemini, "_active_models", {}), patch.object(gemini, "urlopen") as http:
            http.side_effect = [failure(429, quota_id="PerDay")]
            with self.assertRaises(QuotaPause):
                gemini.generate_content(gemini.DEFAULT_TTS_MODEL, payload)
            self.assertEqual(http.call_count, 1)
            http.side_effect = failure(403)
            with self.assertRaisesRegex(RuntimeError, "403") as exc:
                gemini.generate_content(gemini.DEFAULT_TEXT_MODEL, {})
            self.assertNotIsInstance(exc.exception, QuotaPause)

    def test_active_quota_resume_only_on_a_new_day(self):
        job = self.prepare("Başlat")
        daily.finish(self.store, job, "quota", False, True)
        self.assertIsNone(self.prepare("Sürdür"))
        resumed = self.prepare("Sürdür", 2)
        self.assertEqual(resumed["episode"], 1)
        self.assertTrue(resumed["checkpoint"])
        self.assertIsNone(self.prepare("schedule", 2))

    def test_produce_forwards_isolated_flag_to_pilot_run(self):
        job = self.prepare("Başlat")

        def fake_run(*args, **kwargs):
            daily.OUTPUT.mkdir(parents=True, exist_ok=True)
            (daily.OUTPUT / "pilot.mp3").write_bytes(b"ok")
            (daily.OUTPUT / "senaryo.json").write_text("{}", encoding="utf-8")

        with patch.object(pilot, "run", side_effect=fake_run) as run:
            self.assertEqual(daily.produce(job), "ready")
            self.assertFalse(run.call_args.kwargs["isolated"])
            self.assertEqual(daily.produce({**job, "isolated": True}), "ready")
            self.assertTrue(run.call_args.kwargs["isolated"])
