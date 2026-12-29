"""Studio repair uses only a local recording and must leave actors intact."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from radio_final import FinalCheck, MS, SR
from radio_quality import final_clips
from radio_repair import master
from radio_studio import audio, export
from test_final import row, stereo, tone


def scene(factor=4., length=300, boundary="tek", overlap=False, offset=0):
    rows = [row(boundary=boundary, _overlap=overlap, radio_start_ms=offset,
                radio_end_ms=offset+2000)]
    dry = np.zeros(10*SR, np.float32)
    dry[1200:2*SR-1200] = tone()[1200:-1200]
    fx = np.zeros((len(dry),2),np.float32)
    fx[SR:SR+length*MS] = stereo(tone(800)[:length*MS])
    # Keep the original channels distinct for the cancellation test.
    fx[:, 1] *= -.8
    mix = stereo(dry) + fx
    mix[2*SR:] = stereo(tone(450,8))
    mix[6*SR:6*SR+300*MS] *= factor
    check = FinalCheck()
    check.dialogue(stereo(dry))
    check.effects(fx, rows)
    return np.pad(mix, ((offset*MS,0),(0,0))), check, rows, dry, fx


class RepairTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"radyo.mp3"
        self.renders = []

    def save(self, path, signal):
        self.renders.append(signal.copy())
        path.write_bytes(bytes([len(self.renders)]))
        return {"LUFS": -16., "dBTP": -2.}

    def load(self, path):
        return self.renders[path.read_bytes()[0]-1]

    def run_check(self, data, offset=0, encode=None, decode=None):
        mix, check, rows, dry, _ = data
        original = mix.copy()
        result = master(self.path, mix, check, rows, offset, dry, encode or self.save, decode or self.load)
        np.testing.assert_array_equal(original, mix)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        return result

    def test_measured_joint_ending_only_lowers_the_isolated_music(self):
        from test_joint import dialogue
        dry, rows, lines = dialogue()
        check = FinalCheck(lines)
        voice = stereo(dry)
        check.dialogue(voice, rows, dry)
        music = np.zeros_like(voice)
        music[730*MS:800*MS] = 2.25*stereo(tone(1550)[:70*MS])
        check.music(music)
        _, result = self.run_check((music+voice,check,rows,dry,None))
        edit, = result["adjustments"]
        self.assertEqual(edit["kind"],"end_competition")
        self.assertEqual(result["endings"][0]["status"],"present")
        np.testing.assert_allclose(self.renders[-1],voice+music*10**(-edit["cut_db"]/20),atol=5.e-8)

    def test_offset_real_mp3_reopened_and_verified_with_both_corrections(self):
        data = scene(offset=1350)
        encodes = []
        def encode(path, signal):
            encodes.append(path)
            return export(path, signal)

        levels, report = self.run_check(data, 1350, encode, audio)
        self.assertEqual(len(encodes),2)
        self.assertEqual(len(audio(self.path)),len(data[0]))
        self.assertEqual(report["repair_status"],"verified")
        self.assertEqual(report["findings"],[])
        mask, jump = report["adjustments"]
        self.assertEqual(mask["kind"], "mask")
        self.assertEqual(mask["at_ms"],2500)
        self.assertEqual(jump["kind"], "jump")
        self.assertTrue(7350 <= jump["at_ms"] <= 7650)
        self.assertLessEqual(jump["cut_db"],3.)
        markup = final_clips(data[2], dict(master=levels, final_check=report), {})
        self.assertIn("2 ayar doğrulandı",markup)
        self.assertIn("Efekt ·",markup)
        self.assertIn("Ani yükseliş ·",markup)

    def test_only_effect_is_lowered_and_edges_are_smooth(self):
        data = scene(factor=1.)
        _, report = self.run_check(data)
        hit, = report["adjustments"]
        before, after = self.renders
        a, b = hit["start_ms"]*MS, hit["end_ms"]*MS
        np.testing.assert_array_equal(before[:a+1], after[:a+1])
        np.testing.assert_array_equal(before[b-1:], after[b-1:])
        voice = stereo(data[3])
        span = slice(SR,SR+300*MS)
        gain = 10**(-hit["cut_db"]/20)
        self.assertTrue(0 < hit["cut_db"] <= 4.5)
        np.testing.assert_allclose(after[span]-voice[span],data[-1][span]*gain,atol=3.e-8)
        self.assertEqual(self.path.read_bytes(), b"\x02")

    def test_ambiguous_long_or_overlapping_turns_do_not_trigger_a_remix(self):
        for options in [dict(boundary="tahmini"),dict(overlap=True),dict(length=1680),
                        dict(length=60)]:
            with self.subTest(options=options):
                self.renders.clear()
                _, report = self.run_check(scene(factor=1.,**options))
                self.assertEqual(len(self.renders),1)
                self.assertFalse(report["adjustments"])

    def test_natural_emphasis_breath_no_stem_and_voice_notes_are_preserved(self):
        for mode in ("dialogue","breath","wet"):
            self.renders.clear()
            data = list(scene(length=0))
            if mode == "dialogue":
                data[2].append(row(2,start_frame=5*SR,end_frame=7*SR))
            if mode == "breath":
                data[3][6*SR:6*SR+300] = .02
            if mode == "wet":
                data[3] = None
            _, report = self.run_check(data)
            self.assertEqual(len(self.renders),1)
            self.assertIn("jump",[x["kind"] for x in report["findings"]])

    def test_recheck_preserves_unrelated_review_items(self):
        data = scene(factor=1.)
        data[3][:1200] = tone()[:1200]
        _, result = self.run_check(data)
        self.assertEqual(result["repair_status"],"verified")
        self.assertEqual([x["kind"] for x in result["findings"]],["head"])

    def test_unchanged_encoded_effect_cannot_be_claimed_as_a_fix(self):
        _, result = self.run_check(scene(factor=1.), decode=lambda path: self.renders[0])
        self.assertEqual(result["repair_status"],"retained")
        self.assertEqual(self.path.read_bytes(),b"\x01")

    def test_reject_failed_export_wrong_length_louder_peak_new_or_unresolved_warning(self):
        for problem in ("encoder","short","peak","loudness","new","unresolved"):
            with self.subTest(problem=problem):
                self.renders.clear()
                def encode(path, signal):
                    info = self.save(path,signal)
                    if path == self.path:
                        return info
                    if problem == "encoder":
                        raise OSError("test")
                    if problem == "peak":
                        info["dBTP"] = -.5
                    if problem == "loudness":
                        info["LUFS"] = -13.
                    if problem == "new":
                        self.renders[-1][SR//2:SR] = 0
                    if problem == "unresolved":
                        self.renders[-1] = self.renders[0]
                    if problem == "short":
                        self.renders[-1] = self.renders[-1][:-1]
                    return info

                levels, report = self.run_check(scene(),encode=encode)
                self.assertEqual(report["repair_status"],"retained")
                self.assertEqual(levels,dict(LUFS=-16.,dBTP=-2.))
                self.assertEqual(report["adjustments"],[])
                self.assertEqual([h["kind"] for h in report["findings"]],["mask","jump"])
                self.assertEqual(self.path.read_bytes(),b"\x01")
                self.assertIn("İlk miks",final_clips([row()],dict(master=levels,final_check=report),{}))
