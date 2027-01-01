"""Exercise checked-in daily scripts with no live provider or repository calls."""
import base64
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily
import pilot
import pilot_gemini
import pilot_qa
from pilot_writer import QuotaPause
from radio_cast import ProjectState


class NarrationEdit(unittest.TestCase):
    def test_narration_is_versioned_idempotent_and_cannot_replace_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "oyun.txt"
            note = dict(adaptation="v1", episode=1, scene=1, line=1, character="Aslı",
                        original="Önce.", replacement="Sonra.")
            source.with_suffix(".duzeltme.json").write_text(json.dumps(note), encoding="utf-8")
            line = dict(character="Aslı", perspective="narration", text="Önce.")
            script = dict(adaptation="v0", scenes=[dict(lines=[line])])
            with patch.object(pilot, "ROOT", root), patch.object(pilot, "valid_script"), \
                 patch.object(pilot, "recording_scenes", side_effect=lambda s, _: s["scenes"]):
                def edit():
                    pilot.revise_narration(script, source, 3, 1, root, "model")
                with self.assertRaises(ValueError):
                    edit()
                script["adaptation"] = "v1"
                approved = root / "01-01.ok"
                approved.touch()
                with self.assertRaises(ValueError):
                    edit()
                self.assertEqual(line["text"], "Önce.")
                approved.unlink()
                edit()
                approved.touch()
                edit()
                self.assertEqual(line["text"], "Sonra.")


class PreparedTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.story = "sherlocl1.bölüm.txt"
        self.adaptation = self.root / Path(self.story).with_suffix(".radio.json")
        shutil.copyfile(pilot.ROOT / self.adaptation.name, self.adaptation)
        notes = Path(self.story).with_suffix(".yorum.json")
        shutil.copyfile(pilot.ROOT / notes, self.root / notes)
        for directory in ("stories", "kadrolar"):
            shutil.copytree(pilot.ROOT / directory, self.root / directory)
        self.enterContext(patch.dict(os.environ, {"PILOT_CAST_TOKEN": "", "PILOT_CAST_BRANCH": "",
                          "GITHUB_STEP_SUMMARY": "", "GROQ_API_KEY": "test", "PILOT_SCRIPT_MODEL": ""}))
        self.enterContext(patch.object(pilot, "ROOT", self.root))
        self.enterContext(patch.object(daily, "STATE", self.root / "state"))
        self.enterContext(patch.object(daily, "OUTPUT", self.root / "out"))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("offline")))
        self.store = ProjectState(self.root, daily.QUEUE, daily.validate, "test")
        self.opts = dict(STORY=self.story, SPLIT="true", MINUTES="2", EPISODE="1", NARRATOR="Watson")

    def start(self):
        return daily.prepare(self.store, "Başlat", self.opts, "2026-12-12", "333")

    def test_single_pilot_matches_only_the_reviewed_episode_and_plan(self):
        name = "sherlock holmes boş ev.txt"
        source = Path(daily.__file__).parent / Path(name).with_suffix(".radio.json")
        shutil.copyfile(source, self.root / source.name)
        def match(number, minutes=10):
            return daily.match_pilot(name, minutes, True, number, "Watson", "", "Otomatik", daily.STATE)
        script = match(1)
        self.assertEqual(len(script["scenes"]), 4)
        lines = [line for s in script["scenes"] for line in s["lines"]]
        self.assertTrue(950 <= sum(len(l["text"].split()) for l in lines) <= 1250)
        self.assertEqual({l["character"] for l in lines if l["perspective"] == "narration"}, {"Watson"})
        self.assertIsNone(match(2))
        self.assertIsNone(match(1, 5))
        self.assertIsNone(daily.prepared_episode(dict(story=name, episode=1)))

    def test_new_recording_projects_narration_and_keeps_character_and_dialogue(self):
        job = self.start()
        script = daily.prepared_episode(job)
        script["take_policy"] = pilot.TAKE_POLICY
        prior = [line["text"] for scene in script["scenes"] for line in scene["lines"]]
        pilot.apply_studio_notes(script, Path(self.story), 1)
        scenes = pilot.recording_scenes(script, pilot.DEFAULT_TTS_MODEL)
        turns = [line for scene in scenes for take in scene["lines"] for line in take.get("turns", [take])]
        self.assertEqual(prior, [line["text"] for line in turns])
        self.assertEqual({l["speaker"] for l in turns if l["character"] == "Watson"}, {"B"})
        for line in turns:
            self.assertLessEqual(len(line["direction"]), 250)
            self.assertNotRegex(line["direction"], r"alçak ses|sır ver|sesini kıs|fısılt")
            if line["perspective"] == "narration":
                self.assertIn("normal konuşma gücünde", line["direction"])
                self.assertIn("Olgun, tok", line["direction"])
        script["adaptation"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "eşleşmiyor"):
            pilot.apply_studio_notes(script, Path(self.story), 1)

    def test_isolated_retake_preserves_release_and_never_opens_next_episode(self):
        def request(action, run_id, day="2026-12-13"):
            return daily.prepare(self.store, action, self.opts, day, run_id)
        first = self.start()
        daily.finish(self.store, first, "ready", True, False)
        with self.assertRaises(ValueError):
            request(daily.RETAKE, "334")
        request("Duraklat", "335")
        original = self.store.load()[0]
        job = request(daily.RETAKE, "336")
        self.assertEqual((job["episode"], job["session"], job["checkpoint"]), (1, "336", False))
        self.assertTrue(job["isolated"])
        self.assertEqual(daily.prepared_episode(job), daily.prepared_episode(first))
        daily.finish(self.store, job, "quota", False, True)
        # Same-day schedule cron must not re-run a quota-paused retake (same or new run_id).
        self.assertIsNone(request("schedule", "336"))
        self.assertIsNone(request("schedule", "337"))
        # Next-day schedule cron resumes the checkpointed retake cleanly.
        resumed = request("schedule", "337", day="2026-12-14")
        self.assertEqual((resumed["session"], resumed["episode"], resumed["checkpoint"]), ("336", 1, True))
        with self.assertRaises(RuntimeError):
            daily.finish(self.store, job, "ready", True, False)
        daily.finish(self.store, resumed, "ready", True, False)
        self.assertIsNone(request("schedule", "338", day="2026-12-15"))
        saved = self.store.load()[0]
        self.assertEqual(saved.pop("retake")["artifact_run"], "337")
        self.assertEqual(saved, original)
        fresh = request(daily.RETAKE, "339", day="2026-12-14")
        self.assertEqual((fresh["session"], fresh["checkpoint"]), ("339", False))
        daily.finish(self.store, fresh, "quota", False, True)
        # Intentional manual retake on the same day is still allowed while schedule stays guarded.
        self.assertIsNone(request("schedule", "340", day="2026-12-14"))
        manual_resume = request(daily.RETAKE, "340", day="2026-12-14")
        self.assertEqual((manual_resume["session"], manual_resume["checkpoint"]), ("339", True))
        daily.finish(self.store, manual_resume, "quota", False, True)
        request("Duraklat", "341", day="2026-12-14")
        self.assertIsNone(request("schedule", "342", day="2026-12-15"))

    def test_isolated_retake_produce_passes_isolated_and_does_not_mutate_cast_files(self):
        first = self.start()
        daily.finish(self.store, first, "ready", True, False)
        daily.prepare(self.store, "Duraklat", self.opts, "2026-12-13", "334")
        job = daily.prepare(self.store, daily.RETAKE, self.opts, "2026-12-13", "335")
        cast_before = {p: p.read_bytes() for p in (self.root / "kadrolar").glob("*.json")}

        def render(scenes, state, out):
            (out / "pilot.mp3").write_bytes(b"offline")

        with patch.object(pilot, "run", wraps=pilot.run) as run, \
                patch.object(pilot, "persist_cast", side_effect=AssertionError("mutated cast")), \
                patch.object(pilot, "speak", return_value=b"01"), \
                patch.object(pilot, "speak_dialogue", return_value=b"23"), \
                patch.object(pilot, "verify"), patch.object(pilot, "render", side_effect=render):
            self.assertEqual(daily.produce(job), "ready")
        self.assertTrue(run.call_args.kwargs["isolated"])
        cast_after = {p: p.read_bytes() for p in (self.root / "kadrolar").glob("*.json")}
        self.assertEqual(cast_after, cast_before)

    def test_isolated_retake_requires_the_previously_locked_script(self):
        first = self.start()
        daily.finish(self.store, first, "ready", True, False)
        daily.prepare(self.store, "Duraklat", self.opts, "2026-12-13", "334")
        self.adaptation.write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "değişti"):
            daily.prepare(self.store, daily.RETAKE, self.opts, "2026-12-13", "335")
        self.assertNotIn("retake", self.store.load()[0])

    def test_source_and_cast_boundaries_for_all_four_episodes(self):
        first = self.start()
        self.assertEqual(first["count"], 4)
        for number in range(1, 5):
            script = daily.prepared_episode(dict(first, episode=number))
            self.assertEqual(script["adaptation"], first["adaptation"])
            self.assertEqual("C" in script["cast"], number >= 3)
            lines = [l for s in script["scenes"] for l in s["lines"]]
            self.assertTrue(190 <= sum(len(l["text"].split()) for l in lines) <= 240)
            self.assertEqual({l["character"] for l in lines if l["perspective"] == "narration"}, {"Watson"})
            self.assertTrue(any(l["character"] == "Watson" and l["perspective"] == "scene" for l in lines))
            script["take_policy"] = "scene-v1"
            for scene in pilot.recording_scenes(script, pilot.DEFAULT_TTS_MODEL):
                for take in scene["lines"]:
                    if "turns" in take:
                        self.assertEqual(len({l["speaker"] for l in take["turns"]}), 2)
                        self.assertTrue(all(l["perspective"] == "scene" for l in take["turns"]))
        self.assertIsNone(daily.prepared_episode(dict(first, story="son-vapur.txt", adaptation=None)))
        self.assertIsNone(daily.prepared_episode(dict(first, minutes=3, adaptation=None)))
        with self.assertRaisesRegex(ValueError, "planı"):
            daily.prepared_episode(dict(first, plan="0" * 64))
        self.adaptation.write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "değişti"):
            daily.prepared_episode(first)
        self.adaptation.unlink()
        with self.assertRaisesRegex(ValueError, "eksik"):
            daily.prepared_episode(first)

    def test_third_actor_pair_preserves_identity_and_limits(self):
        lines = [dict(speaker=s, text="Ses", direction="Dur.") for s in ("C", "A", "C")]
        voices = {"A": "Kore", "B": "Charon", "C": "Orus"}
        chunk = {"inlineData": {"mimeType": "audio/l16", "data": base64.b64encode(bytes(16)).decode()}}
        with patch.object(pilot_gemini, "generate_content",
                          return_value={"candidates": [{"content": {"parts": [chunk]}}]}) as call:
            pilot_gemini.speak_dialogue(lines, voices)
            cfg = call.call_args.args[1]["generationConfig"]["speechConfig"]["multiSpeakerVoiceConfig"]
            self.assertEqual([(v["speaker"], v["voiceConfig"]["voice"]) for v in cfg["speakerVoiceConfigs"]],
                             [("A", "Kore"), ("C", "Orus")])
            with self.assertRaises(ValueError):
                pilot_gemini.speak_dialogue(lines + [dict(lines[0], speaker="B")], voices)

    def test_preview_isolated_retake_is_read_only_and_uses_no_keys(self):
        first = self.start()
        daily.finish(self.store, first, "ready", True, False)
        daily.prepare(self.store, "Duraklat", self.opts, "2026-12-13", "334")
        with self.assertRaisesRegex(ValueError, "ara kayıt"):
            daily.prepare(self.store, daily.PREVIEW, {}, "2026-12-13", "335")
        job = daily.prepare(self.store, daily.RETAKE, self.opts, "2026-12-13", "336")
        with patch.object(pilot, "speak", side_effect=[b"01", QuotaPause("429")]), patch.object(pilot, "verify"):
            self.assertEqual(daily.produce(job), "quota")
        daily.finish(self.store, job, "quota", False, True)
        saved = self.store.load()
        before = {p: p.read_bytes() for p in daily.STATE.iterdir()}
        preview = daily.prepare(self.store, daily.PREVIEW, {}, "2026-12-13", "337")
        self.assertEqual((preview["episode"], preview["session"]), (1, "336"))
        with self.assertRaisesRegex(ValueError, "üretilemez"):
            daily.produce(preview)
        with patch.object(pilot, "render_preview", return_value="preview") as render, \
                patch.object(pilot, "speak", side_effect=AssertionError("TTS")), \
                patch.object(pilot, "verify", side_effect=AssertionError("STT")):
            self.assertEqual(daily.preview(preview), "preview")
            self.assertEqual(len(render.call_args.args[0][0]["lines"]), 1)
        self.assertEqual(self.store.load(), saved)
        self.assertEqual({p: p.read_bytes() for p in daily.STATE.iterdir()}, before)

    def test_missed_word_keeps_pair_for_one_more_take_even_after_quota_pause(self):
        first = self.start()
        heard = []

        def check(pcm, *args, **kwargs):
            if pcm == b"miss":
                raise pilot.QualityMismatch("eksik")

        def pair(turns, *args):
            heard.append(turns)
            if len(heard) == 1:
                return b"miss"
            if len(heard) == 2:
                raise QuotaPause("429")
            return b"pair"

        def render(scenes, state, out):
            (out / "pilot.mp3").write_bytes(b"offline")

        with patch.object(pilot, "speak", return_value=b"ok"), patch.object(pilot, "verify", side_effect=check), \
                patch.object(pilot, "speak_dialogue", side_effect=pair), patch.object(pilot, "render", side_effect=render), \
                patch.object(pilot, "recover_exchange", side_effect=AssertionError("unnecessary split")):
            self.assertEqual(daily.produce(first), "quota")
            daily.finish(self.store, first, "quota", False, True)
            job = daily.prepare(self.store, "schedule", {}, "2026-12-13", "334")
            self.assertEqual(daily.produce(job), "ready")
        self.assertNotEqual(heard[0][0]["direction"], heard[1][0]["direction"])
        self.assertEqual(heard[1], heard[2])
        self.assertEqual([l["text"] for l in heard[0]], [l["text"] for l in heard[2]])

    def test_quota_and_resume_avoid_groq_and_keep_approved_recording(self):
        def render(scenes, state, out):
            (out / "pilot.mp3").write_bytes(b"offline")
        def verify(*args, **kwargs):
            self.assertTrue(kwargs["transcribe"])
            self.assertEqual(pilot_qa._transcript(b"sound", "model"), ("test", "gemini"))
        first = self.start()
        with patch.object(pilot, "adapt", side_effect=AssertionError("writer")), \
                patch.object(pilot_qa, "_groq_transcript", side_effect=AssertionError("Groq STT")), \
                patch.object(pilot_qa, "_gemini_transcript", return_value="test"), \
                patch.object(pilot, "speak", return_value=b"01") as speak, \
                patch.object(pilot, "speak_dialogue", return_value=b"23"), \
                patch.object(pilot, "verify", side_effect=verify), patch.object(pilot, "render", side_effect=render):
            speak.side_effect = [b"01", QuotaPause("429")]
            self.assertEqual(daily.produce(first), "quota")
            self.assertFalse(pilot_qa.gemini_only.get())
            first_text = speak.call_args_list[0].args[0]
            daily.finish(self.store, first, "quota", False, True)
            job = daily.prepare(self.store, "schedule", {}, "2026-12-13", "334")
            speak.side_effect = None
            with patch.dict(os.environ, {"PILOT_SCRIPT_MODEL": "changed"}):
                self.assertEqual(daily.produce(job), "ready")
            self.assertEqual(sum(c.args[0] == first_text for c in speak.call_args_list), 1)
            self.assertFalse(pilot_qa.gemini_only.get())
            data = json.loads((daily.OUTPUT / "senaryo.json").read_text(encoding="utf8"))
            self.assertEqual(data["narrated_by"], "Watson")
            self.assertEqual(data["recording"]["voices"]["A"], "Orus")
            self.assertEqual(data["recording"]["voices"]["B"], "Charon")
            self.assertEqual(data["episode"]["number"], 1)
            daily.finish(self.store, job, "ready", True, False)
            self.assertEqual(self.store.load()[0]["episode"], 2)
