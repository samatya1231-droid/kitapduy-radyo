import contextlib
import io
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import scene_rehearsal as scene


class SceneRehearsal(unittest.TestCase):
    def test_family_drama_has_one_take_a_protest_and_a_discovery(self):
        script, scenes = scene.prepare("bos-sandalye")
        self.assertEqual(script["title"], "Boş Sandalye")
        self.assertEqual(script["theme"], "dram")
        self.assertEqual(scenes[0]["scene_tone"], "dram")
        lines = script["scenes"][0]["lines"]
        take, = scenes[0]["lines"]
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual(take["before"], "paper")
        self.assertEqual([t["speaker"] for t in take["turns"]], list("ABABAB"))
        self.assertEqual([t["text"] for t in take["turns"]], [l["text"] for l in lines])
        self.assertEqual(lines[3]["pace_turn"], {"kind": "build", "from_line": 1})
        self.assertEqual(lines[4]["insight"]["listener"], "Emre")
        self.assertEqual(lines[5]["insight"]["kind"], "discover")
        self.assertEqual(lines[5]["pace_turn"]["kind"], "reveal")
        directions = [t["direction"] for t in take["turns"]]
        self.assertTrue(all(len(d) <= 250 for d in directions))
        self.assertTrue(all("Son vurguyu sıcak bırak" not in d for d in directions[1:4]))
        self.assertIn("sesini yükseltmeden", directions[3])
        self.assertIn("şaşkınlıktan sonra", directions[5])
        self.assertIn("Bileti isterken", directions[5])
        self.assertEqual(scene.prepare()[0]["title"], "Kapıdaki")

    def test_family_plan_is_offline_and_creates_no_files(self):
        with TemporaryDirectory() as tmp, patch("socket.create_connection", side_effect=AssertionError), \
                contextlib.redirect_stdout(io.StringIO()):
            output = Path(tmp) / "family"
            scene.rehearse(output, scene="bos-sandalye")
            self.assertFalse(output.exists())

    def test_same_event_two_reactions_mask_and_probe(self):
        script, takes = scene.prepare()
        lines = script["scenes"][0]["lines"]
        self.assertEqual(lines[0]["sound_beat"]["manner"], "temkinli")
        self.assertEqual(lines[1]["sound_reply"]["manner"], "kolay irkilir")
        self.assertEqual(lines[3]["undertone"], "fear")
        self.assertEqual(lines[3]["hesitation_after"], 1)
        self.assertEqual(lines[4]["perception"], {"kind": "probe", "source": 4})
        take, = takes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in lines])
        for row, cue in zip(turns[:5], ("Önce dinle", "ürküntünün izi", "Elindeki", "bir an çekin", "kuşkuyla sor"),
                            strict=True):
            self.assertIn(cue, row["direction"])
        self.assertTrue(all(len(t["direction"]) <= 250 for t in turns))
        self.assertIn("üç hecesini", turns[0]["direction"])
        self.assertIn("Tereddüdü ritimde", turns[3]["direction"])
        self.assertIn("aceleye getirme", turns[4]["direction"])
        self.assertEqual(sum(t["before"] == "knock" for t in turns), 1)

    def test_no_external_calls_or_files_by_default(self):
        with TemporaryDirectory() as tmp, patch("socket.create_connection", side_effect=AssertionError), \
                contextlib.redirect_stdout(io.StringIO()):
            target = Path(tmp) / "preview"
            scene.rehearse(target)
            self.assertFalse(target.exists())

    def test_one_synthesis_no_retry_on_bad_words(self):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                patch.object(scene.pilot_gemini, "speak_dialogue", return_value=b"\x10\x00"*480) as synth, \
                patch.object(scene.pilot_qa, "verify", side_effect=[None, RuntimeError("döküm")]) as check, \
                patch.object(scene.pilot_mix, "render") as render, \
                patch.object(scene.radio_studio, "render_studio") as mix:
            render.return_value = Path(tmp) / "sample.mp3"
            render.return_value.write_bytes(b"review")
            with self.assertRaisesRegex(RuntimeError, "döküm"):
                scene.rehearse(Path(tmp) / "preview", live=True)
            synth.assert_called_once()
            self.assertTrue(check.call_args.kwargs["second_opinion"])
            self.assertTrue(check.call_args.kwargs["transcribe"])
            render.assert_called_once()
            mix.assert_not_called()
            target = Path(tmp) / "preview"
            self.assertEqual({p.name for p in target.iterdir()},
                             {"kontrol-bekleyen-ses.wav", "kontrol-bekleyen-prova.mp3"})
            self.assertEqual((target / "kontrol-bekleyen-prova.mp3").read_bytes(), b"review")
            with wave.open(str(target / "kontrol-bekleyen-ses.wav"), "rb") as recording:
                self.assertEqual(recording.getparams()[:3], (1, 2, 24000))
                self.assertEqual(recording.readframes(480), synth.return_value)
