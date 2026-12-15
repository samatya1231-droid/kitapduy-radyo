"""Offline integration check; no API key or paid request is used."""
import json
import math
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pilot
from pilot_qa import QualityMismatch, verify


class PilotTest(unittest.TestCase):
    def test_full_preview_stops_before_gap_and_clips_studio_script(self):
        lines = [{"speaker": "A", "text": text, "direction": "Bekle.", "before": "none", "pause_ms": 50}
                 for text in ("Bir.", "İki.", "Üç.")]
        script = {"title": "Deneme", "scenes": [{"id": "one", "ambience": "room", "lines": lines}]}
        with tempfile.TemporaryDirectory() as tmp:
            state, out = Path(tmp) / "state", Path(tmp) / "out"
            args = ("son-vapur.txt", 2, False, state, out)
            with patch.object(pilot, "adapt", return_value=script), patch.object(pilot, "verify"), \
                    patch.object(pilot, "speak", side_effect=[b"12" * (91 * 24000), b"34", RuntimeError("kesinti")]):
                with self.assertRaisesRegex(RuntimeError, "kesinti"):
                    pilot.run(*args)
            saved = {p.name: p.read_bytes() for p in state.iterdir()}

            def mix(scenes, folder, target):
                self.assertEqual(len(scenes[0]["lines"]), 2)
                path = target / "pilot.mp3"
                path.write_bytes(b"preview")
                return path

            def studio(folder, *_):
                clipped = json.loads((folder / "senaryo.json").read_text(encoding="utf8"))
                self.assertEqual(clipped["scenes"][0]["lines"], lines[:2])
                (folder / "radyo.mp3").write_bytes(b"studio")

            with patch.object(pilot, "speak", side_effect=AssertionError), patch.object(
                    pilot, "render", side_effect=mix), patch("radio_studio.render_studio", side_effect=studio):
                pilot.run(*args, full_preview=True)
            self.assertEqual((out / "onizleme-studyo.mp3").read_bytes(), b"studio")
            self.assertEqual((out / "onizleme.mp3").read_bytes(), b"preview")
            self.assertEqual({p.name: p.read_bytes() for p in state.iterdir()}, saved)

    def test_build_and_resume(self):
        lines = [
            {"speaker": "A", "text": "Bu ses de ne?", "direction": "merakla",
             "before": "bell", "pause_ms": 200},
            {"speaker": "B", "text": "Son vapur.", "direction": "sakin",
             "before": "paper", "pause_ms": 300},
        ]
        script = {"title": "Teknik deneme", "scenes": [{"id": "pier", "ambience": "rain", "lines": lines}]}
        tone = b"".join(struct.pack("<h", round(5000 * math.sin(i / 15))) for i in range(24000))
        with tempfile.TemporaryDirectory() as tmp:
            state, out = Path(tmp) / "state", Path(tmp) / "out"
            with patch.object(pilot, "adapt", return_value=script) as adapt, patch.object(
                    pilot, "speak", side_effect=[tone, RuntimeError("geçici servis hatası")]) as speak:
                with self.assertRaisesRegex(RuntimeError, "geçici servis"):
                    pilot.run("son-vapur.txt", 2, False, state, out)
                self.assertEqual(speak.call_count, 2)
                adapt.assert_called_once()
            with patch.object(pilot, "adapt", side_effect=AssertionError("Önizleme senaryo üretti")), patch.object(
                    pilot, "speak", side_effect=AssertionError("Önizleme ses üretti")):
                preview = pilot.run("son-vapur.txt", 2, False, state, out, preview=True)
                self.assertEqual(preview.name, "onizleme.mp3")
                self.assertGreater(preview.stat().st_size, 1000)
                self.assertFalse((out / "pilot.mp3").exists())
                self.assertFalse((state / "01-02.ok").exists())
            with patch.object(pilot, "adapt", side_effect=AssertionError("senaryo hazır")), patch.object(
                    pilot, "speak", return_value=tone) as speak:
                mp3 = pilot.run("son-vapur.txt", 2, False, state, out)
                speak.assert_called_once()
                self.assertEqual(speak.call_args.args[0], "Son vapur.")
            data = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(mp3)
            ]))["streams"][0]
            self.assertEqual((data["codec_name"], data["channels"]), ("mp3", 2))
            self.assertGreater(float(data["duration"]), 2.5)
            self.assertEqual(json.loads((out / "senaryo.json").read_text(encoding="utf-8")), script)

    def test_resume_uses_cast_and_model_from_first_session(self):
        script = {"title": "İskele", "recording_format": "dialogue-v2", "cast": {
            "B": {"name": "Kemal", "delivery": "Tereddütle dinle."},
            "A": {"name": "Derya", "delivery": "Aceleci başla."}}, "scenes": [
            {"id": "pier", "ambience": "harbor", "lines": [
                {"speaker": "B", "character": "Kemal", "text": "Kim o?", "direction": "Tereddütle dinle. Sakin.",
                 "before": "none", "pause_ms": 100},
                {"speaker": "A", "character": "Derya", "text": "Benim.", "direction": "Aceleci başla. Bekle.",
                 "before": "none", "pause_ms": 500},
            ]}]}
        model = "gemini-3.8-flash-tts"
        with tempfile.TemporaryDirectory() as tmp:
            state, out = Path(tmp) / "state", Path(tmp) / "out"
            with patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": model}), patch.object(
                    pilot, "adapt", return_value=script), patch.object(
                    pilot, "speak_dialogue", side_effect=RuntimeError("kesinti")):
                with self.assertRaisesRegex(RuntimeError, "kesinti"):
                    pilot.run("son-vapur.txt", 2, False, state, out)
            with patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "other"}), patch.dict(
                    pilot.VOICES, {"B": "Changed"}), patch.object(pilot, "verify"), patch.object(
                    pilot, "speak_dialogue", return_value=bytes(40)) as record, patch.object(pilot, "render"):
                pilot.run("son-vapur.txt", 2, False, state, out, resume=True)
                self.assertEqual(record.call_args.args[1]["B"], "Charon")
                self.assertEqual(record.call_args.args[2], model)

    def test_audio_and_input_checks(self):
        with self.assertRaises(QualityMismatch):
            verify(bytes(48000), "Bu ses sessiz.", "test", transcribe=False)
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            pilot.run("../pilot.py", 3, False, Path(tmp), Path(tmp))


if __name__ == "__main__":
    unittest.main()
