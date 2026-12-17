"""Offline measurements of the encoded master, using small synthetic performances."""
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from array import array
import tempfile
import unittest
from unittest.mock import patch

from pilot_mix import SAMPLE_RATE, _room_track, _read_cue, _cast_gains, _dialogue_bounds, render


def tone(path, level, seconds=2, freq=210):
    values = array("h", (round(32767 * level * math.sin(2 * math.pi * freq * i / SAMPLE_RATE))
                         for i in range(round(seconds * SAMPLE_RATE))))
    if sys.byteorder != "little":
        values.byteswap()
    path.write_bytes(values.tobytes())


def decode_s16le(path):
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
    ])
    samples = array("h", raw)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


class MixTest(unittest.TestCase):
    def test_mix_timeout_reuses_stems_and_retries_only_once(self):
        from pilot_mix import _mix_pass
        cmd = ["ffmpeg", "-i", "stem.pcm", "pilot.mp3"]
        timeout = subprocess.TimeoutExpired(cmd, 30)
        with patch("pilot_mix.subprocess.run", side_effect=[timeout, "ok"]) as run:
            self.assertEqual(_mix_pass(cmd, 9, check=True), "ok")
            self.assertEqual(run.call_args_list[0].kwargs["timeout"], 30)
            run.assert_called_with(["ffmpeg", "-y", "-filter_complex_threads", "1", *cmd[1:]],
                                   timeout=60, check=True)
        with patch("pilot_mix.subprocess.run", side_effect=timeout) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                _mix_pass(cmd, 1200, check=True)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.kwargs["timeout"], 1200)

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

    def test_dry_voices_flac_is_lossless_and_aligned_without_ambience_or_fx(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"ambience": "rain", "lines": [
                {"speaker": "N", "perspective": "narration", "before": "none", "pause_ms": 300},
                {"speaker": "A", "perspective": "scene", "before": "bell", "pause_ms": 200},
            ]}]
            tone(d / "01-01.pcm", 0.22, seconds=1.0, freq=190)
            tone(d / "01-02.pcm", 0.22, seconds=1.0, freq=330)
            mix = render(scenes, d, d)
            dry = d / "dry_voices.flac"
            self.assertTrue(dry.is_file())
            dry_info = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(dry)
            ]))["streams"][0]
            self.assertEqual((dry_info["codec_name"], dry_info["channels"], int(dry_info["sample_rate"])),
                             ("flac", 1, SAMPLE_RATE))
            self.assertEqual(dry_info.get("sample_fmt"), "s16")

            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["dry_voices_sha256"], hashlib.sha256(dry.read_bytes()).hexdigest())
            self.assertEqual(len(meta["takes"]), 2)
            samples = decode_s16le(dry)

            mp3_info = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(mix)
            ]))["streams"][0]
            self.assertAlmostEqual(len(samples) / SAMPLE_RATE, float(mp3_info["duration"]), delta=0.06)

            t1, t2 = meta["takes"]
            for take in (t1, t2):
                self.assertEqual(take["start_ms"], round(1000 * take["start"] / SAMPLE_RATE))
                self.assertEqual(take["end_ms"], round(1000 * take["end"] / SAMPLE_RATE))
            # Outside spoken spans (including rain bed and bell cue lead) must be exact digital silence.
            self.assertEqual(max(abs(x) for x in samples[:t1["start"]]), 0)
            self.assertEqual(max(abs(x) for x in samples[t1["end"]:t2["start"]]), 0)
            self.assertEqual(max(abs(x) for x in samples[t2["end"]:]), 0)
            # Inside spoken spans, both narrator and dialogue stems are present and clean.
            self.assertGreater(max(abs(x) for x in samples[t1["start"]:t1["end"]]), 4000)
            self.assertGreater(max(abs(x) for x in samples[t2["start"]:t2["end"]]), 4000)

    def test_negative_pause_overlap_for_different_speakers_and_same_speaker_clamp(self):
        # 1) Different speakers overlap by exact abs(pause_ms) with -2 dB tail duck and no clipping.
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"ambience": "none", "lines": [
                {"speaker": "A", "before": "none", "pause_ms": -200},
                {"speaker": "B", "before": "none", "pause_ms": 200},
            ]}]
            tone(d / "01-01.pcm", 0.72, seconds=1.0, freq=220)
            tone(d / "01-02.pcm", 0.72, seconds=1.0, freq=510)
            render(scenes, d, d)
            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf-8"))
            t1, t2 = meta["takes"]
            overlap = 200 * SAMPLE_RATE // 1000
            self.assertEqual(t2["start"], t1["end"] - overlap)
            self.assertEqual(t2["start_ms"], t1["end_ms"] - 200)
            samples = decode_s16le(d / "dry_voices.flac")
            expected_frames = SAMPLE_RATE // 4 + 2 * SAMPLE_RATE - overlap + (200 * SAMPLE_RATE // 1000) + SAMPLE_RATE // 4
            self.assertEqual(len(samples), expected_frames)
            self.assertLessEqual(max(abs(x) for x in samples), 32767)

        # 2) Directly verify the gentle -2 dB fade on the overlapped tail of the interrupted line.
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"ambience": "none", "lines": [
                {"speaker": "A", "before": "none", "pause_ms": -200},
                {"speaker": "B", "before": "none", "pause_ms": 200},
            ]}]
            tone(d / "01-01.pcm", 0.30, seconds=1.0, freq=220)
            # Nearly silent interrupting line (just above _dialogue_bounds threshold) to isolate A's faded tail.
            tone(d / "01-02.pcm", 0.001, seconds=1.0, freq=510)
            render(scenes, d, d)
            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf-8"))
            t1, t2 = meta["takes"]
            samples = decode_s16le(d / "dry_voices.flac")
            def rms(a, b):
                seg = samples[a:b]
                return math.sqrt(sum(x * x for x in seg) / len(seg))
            body_rms = rms(t1["start"] + 4800, t2["start"] - 2400)
            tail_rms = rms(t2["start"] + 720, t1["end"] - 480)
            tail_db = 20 * math.log10(tail_rms / body_rms)
            self.assertAlmostEqual(tail_db, -2.0, delta=0.35)

        # 3) Same speaker or end-of-scene negative pause_ms clamps cleanly to 0 (no overlap).
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            scenes = [{"ambience": "none", "lines": [
                {"speaker": "A", "before": "none", "pause_ms": -200},
                {"speaker": "A", "before": "none", "pause_ms": -250},
            ]}]
            tone(d / "01-01.pcm", 0.25, seconds=0.6)
            tone(d / "01-02.pcm", 0.25, seconds=0.6)
            render(scenes, d, d)
            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf-8"))
            t1, t2 = meta["takes"]
            self.assertEqual(t2["start"], t1["end"])
            self.assertEqual(t2["start_ms"], t1["end_ms"])
            samples = decode_s16le(d / "dry_voices.flac")
            self.assertEqual(len(samples), SAMPLE_RATE // 4 + 2 * round(0.6 * SAMPLE_RATE) + SAMPLE_RATE // 4)

        # 4) Out-of-range or boolean pause_ms is rejected.
        for bad in (-251, 5001, True):
            with tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp)
                tone(d / "01-01.pcm", 0.2, seconds=0.3)
                with self.assertRaises(ValueError):
                    render([{"ambience": "none", "lines": [{"speaker": "A", "before": "none", "pause_ms": bad}]}], d, d)

    def test_tight_pause_bounds_keeps_20ms_margin_and_smooth_edge_fades(self):
        pad = bytes(480 * 10)  # 100 ms dead silence on each side
        speech = array("h", (round(32767 * 0.25 * math.sin(2 * math.pi * 240 * i / SAMPLE_RATE))
                             for i in range(SAMPLE_RATE // 2)))
        if sys.byteorder != "little":
            speech.byteswap()
        pcm = pad + speech.tobytes() + pad
        # Default bounds leave 100 ms pads (<220 ms threshold), while tight bounds trim to 20 ms (2 blocks).
        self.assertEqual(_dialogue_bounds(io.BytesIO(pcm), len(pcm)), (0, len(pcm)))
        start, end = _dialogue_bounds(io.BytesIO(pcm), len(pcm), lead_tight=True, tail_tight=True)
        self.assertEqual((start, len(pcm) - end), (480 * 8, 480 * 8))

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "01-01.pcm").write_bytes(pcm)
            (d / "01-02.pcm").write_bytes(pcm)
            scenes = [{"ambience": "none", "lines": [
                {"speaker": "A", "before": "none", "pause_ms": 40},
                {"speaker": "B", "before": "none", "pause_ms": 300},
            ]}]
            render(scenes, d, d)
            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf-8"))
            t1, t2 = meta["takes"]
            # Line 1 trimmed trailing 80 ms, Line 2 trimmed leading 80 ms: gap between active speech is 20+40+20 = 80 ms.
            self.assertEqual(t1["end"] - t1["start"], len(speech) + (10 + 2) * 240)
            self.assertEqual(t2["end"] - t2["start"], len(speech) + (2 + 10) * 240)
            samples = decode_s16le(d / "dry_voices.flac")
            self.assertEqual(samples[t2["start"]], 0)
            self.assertEqual(samples[t1["end"] - 1], 0)

    def test_cast_gains_keeps_solo_c_independent_of_ab_shared_bucket(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            lines = [
                {"speaker": "AB", "turns": [{"speaker": "A"}, {"speaker": "B"}]},
                {"speaker": "A"},
                {"speaker": "B"},
                {"speaker": "C"},
                {"speaker": "N"},
            ]
            for index, level in enumerate((0.24, 0.22, 0.26, 0.03, 0.12), 1):
                tone(d / f"01-{index:02d}.pcm", level, seconds=0.2)
            gains = _cast_gains([{"lines": lines}], d)
            self.assertEqual(gains["A"], gains["AB"])
            self.assertEqual(gains["B"], gains["AB"])
            self.assertNotEqual(gains["C"], gains["AB"])
            self.assertGreater(gains["C"], gains["AB"])

        # Conversely, when A and C share a turns take, solo B stays independent.
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            lines = [
                {"speaker": "AB", "turns": [{"speaker": "A"}, {"speaker": "C"}]},
                {"speaker": "B"},
                {"speaker": "N"},
            ]
            for index, level in enumerate((0.24, 0.03, 0.12), 1):
                tone(d / f"01-{index:02d}.pcm", level, seconds=0.2)
            gains = _cast_gains([{"lines": lines}], d)
            self.assertEqual(gains["A"], gains["AB"])
            self.assertEqual(gains["C"], gains["AB"])
            self.assertNotEqual(gains["B"], gains["AB"])
            self.assertGreater(gains["B"], gains["AB"])


if __name__ == "__main__":
    unittest.main()
