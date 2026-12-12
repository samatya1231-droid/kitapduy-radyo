"""Offline measurements of the encoded master, using small synthetic performances."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from array import array
import tempfile
import unittest

from pilot_mix import SAMPLE_RATE, _room_track, _read_cue, _cast_gains, render


def tone(path, level, seconds=2):
    values = array("h", (round(32767 * level * math.sin(2 * math.pi * 210 * i / SAMPLE_RATE))
                         for i in range(round(seconds * SAMPLE_RATE))))
    if sys.byteorder != "little":
        values.byteswap()
    path.write_bytes(values.tobytes())


class MixTest(unittest.TestCase):
    def test_harbor_has_swell_and_exact_scene_length(self):
        with tempfile.TemporaryFile("w+b") as bed:
            _room_track(shutil.which("ffmpeg"), bed, [("harbor", 10 * SAMPLE_RATE)])
            self.assertEqual(bed.tell(), 10 * SAMPLE_RATE * 2)
            bed.seek(0)
            samples = array("h", bed.read())
            if sys.byteorder != "little":
                samples.byteswap()
            powers = [sum(x*x for x in samples[i*SAMPLE_RATE:(i+1)*SAMPLE_RATE]) for i in range(1, 9)]
            self.assertGreater(10 * math.log10(max(powers)/min(powers)), 4)

    def test_same_room_is_continuous_and_location_change_keeps_exact_time(self):
        def track(locations):
            with tempfile.TemporaryFile("w+b") as bed:
                _room_track(shutil.which("ffmpeg"), bed, locations)
                self.assertEqual(bed.tell(), sum(n for _, n in locations)*2)
                bed.seek(0)
                return bed.read()
        n = 8 * SAMPLE_RATE + 911
        self.assertEqual(track([("room", n), ("room", n)]), track([("room", 2*n)]))
        mixed = track([("room", n), ("station", n), ("none", n), ("rain", 4*n)])
        self.assertTrue(any(mixed[2*n-800:2*n+800]))
        self.assertFalse(any(mixed[5*n-800:5*n+800]))
        with self.assertRaises(ValueError):
            track([("../test", n)])

    def test_edited_foley_has_headroom_and_room_for_speech(self):
        from pilot_mix import CUE_TAIL
        for name, tail in CUE_TAIL.items():
            values = array("h", _read_cue(name))
            if sys.byteorder != "little":
                values.byteswap()
            self.assertGreater(len(values), tail*SAMPLE_RATE)
            self.assertGreater(max(map(abs, values)), 2200)
            self.assertLess(max(map(abs, values)), 7400)
            self.assertLess(abs(values[-1]), 5)

    def test_role_gain_reduces_mismatch_without_flattening_quiet_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"lines": [{"speaker": role} for role in ("A", "B", "A")]}]
            tone(d / "01-01.pcm", .24)
            tone(d / "01-02.pcm", .04)
            tone(d / "01-03.pcm", .024, seconds=1)
            gains = _cast_gains(scenes, d)
            original_gap = 20 * math.log10(.24 / .04)
            final_gap = original_gap + 20 * math.log10(gains["A"] / gains["B"])
            self.assertLess(final_gap, original_gap - 6)
            self.assertGreater(final_gap, 0)

    def test_same_gain_for_an_actor_alone_and_in_conversation(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            lines = [{"speaker": "AB", "turns": [{"speaker": "B"}, {"speaker": "A"}]},
                     {"speaker": "B"}, {"speaker": "A"}, {"speaker": "N"}]
            for index, level in enumerate((.12, .05, .25, .04), 1):
                tone(d / f"01-{index:02d}.pcm", level, seconds=.2)
            gains = _cast_gains([{"lines": lines}], d)
            self.assertEqual(gains["B"], gains["AB"])
            self.assertEqual(gains["A"], gains["AB"])
            self.assertNotEqual(gains["N"], gains["AB"])

    def test_encoded_master_and_rain_during_dialogue(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"ambience": "rain", "lines": [
                {"speaker": "A", "before": "none", "pause_ms": 1400},
                {"speaker": "B", "before": "bell", "pause_ms": 400},
            ]}]
            tone(d / "01-01.pcm", .25, seconds=3)
            tone(d / "01-02.pcm", .16, seconds=3)
            mix = render(scenes, d, d)
            ff = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(mix)]
            report = subprocess.run([*ff, "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                                    capture_output=True, text=True, check=True).stderr
            stats = json.loads(report[report.rindex("{"):report.rindex("}")+1])
            self.assertAlmostEqual(float(stats["input_i"]), -16, delta=1)
            self.assertLessEqual(float(stats["input_tp"]), -1)

            # Above 3.5 kHz the synthetic voice contributes essentially no energy.
            # Compare the same rain at steady speech level and after the release.
            raw = subprocess.check_output([*ff, "-v", "error", "-af",
                "highpass=f=3500:p=2,highpass=f=3500:p=2", "-ac", "1", "-ar", "12000",
                "-f", "f32le", "pipe:1"])
            signal = array("f", raw)
            if sys.byteorder != "little":
                signal.byteswap()
            def energy(start, end):
                window = signal[round(start*12000):round(end*12000)]
                return sum(x*x for x in window) / len(window)
            duck_db = 10 * math.log10(energy(1.5, 2.5) / energy(3.95, 4.55))
            self.assertLess(duck_db, -2)
            self.assertGreater(duck_db, -12)

    def test_actor_remains_recognizable_while_switching_perspective(self):
        def dual_tone(path, seconds=2):
            values = array("h", (
                round(32767 * 0.14 * (
                    math.sin(2 * math.pi * 190 * i / SAMPLE_RATE)
                    + math.sin(2 * math.pi * 2800 * i / SAMPLE_RATE)
                ))
                for i in range(round(seconds * SAMPLE_RATE))
            ))
            if sys.byteorder != "little":
                values.byteswap()
            path.write_bytes(values.tobytes())

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"ambience": "none", "lines": [
                {"speaker": "B", "perspective": "narration", "before": "none", "pause_ms": 500},
                {"speaker": "B", "perspective": "scene", "before": "none", "pause_ms": 200},
            ]}]
            dual_tone(d / "01-01.pcm", seconds=2)
            dual_tone(d / "01-02.pcm", seconds=2)
            mix = render(scenes, d, d)
            ff = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(mix)]

            def band_power(freq, start, end):
                raw = subprocess.check_output([
                    *ff, "-v", "error", "-af", f"bandpass=f={freq}:width_type=q:w=4",
                    "-ac", "1", "-ar", "12000", "-f", "f32le", "pipe:1",
                ])
                sig = array("f", raw)
                if sys.byteorder != "little":
                    sig.byteswap()
                window = sig[round(start * 12000):round(end * 12000)]
                return sum(x * x for x in window) / len(window)

            # Narrator plays ~0.25s..2.25s, character plays ~2.75s..4.75s.
            narr_ratio = band_power(190, 0.7, 1.8) / band_power(2800, 0.7, 1.8)
            char_ratio = band_power(190, 3.2, 4.3) / band_power(2800, 3.2, 4.3)
            # Direct address is slightly warmer, with no dramatic jump in timbre.
            warmth = 10 * math.log10(narr_ratio / char_ratio)
            self.assertGreater(warmth, 0.3)
            self.assertLess(warmth, 1.5)

    def test_single_stem_scenes_and_shared_ab_take_render_cleanly(self):
        for label, lines in (
            ("narrator-only", [{"speaker": "N", "before": "footsteps", "pause_ms": 300}]),
            ("character-only", [{"speaker": "AB", "turns": [{"speaker": "A"}, {"speaker": "B"}],
                                 "before": "none", "pause_ms": 300}]),
        ):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp)
                tone(d / "01-01.pcm", 0.2, seconds=2)
                mix = render([{"ambience": "harbor", "lines": lines}], d, d)
                info = json.loads(subprocess.check_output([
                    "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(mix)
                ]))["streams"][0]
                self.assertEqual((info["codec_name"], info["channels"]), ("mp3", 2))
                self.assertGreater(float(info["duration"]), 2.5)


if __name__ == "__main__":
    unittest.main()
