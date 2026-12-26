"""Protect ordinary handoffs and verify the last sound on the delivered clock."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import radio_alignment
import radio_endings
import radio_onset
import radio_rhythm
from radio_final import FinalCheck
from radio_quality import final_clips
from radio_studio import audio, export
from test_final import MS, row, stereo, tone
from test_rhythm import dialogue


def pair(gap=80):
    base, rows, lines, meta = dialogue("Orada bekliyorum.", "Yarın buluşuruz.")
    for item in rows:
        item.update(boundary="ayrı")
    base[:] = tone()[:, None]
    base[(1000-gap//2)*MS:(1000+gap//2)*MS] = 0
    base[:100*MS] = 0
    base[-100*MS:] = 0
    return base, rows, lines, meta


def check(dry, stem, mix, rows, lines=(), offset=253):
    scan = FinalCheck(lines)
    scan.dialogue(stem, rows, dry)
    encoded = np.pad(mix, ((offset*MS, 0), (0, 0)))
    result = scan.finish(encoded, rows, offset, dry)
    json.dumps(result, allow_nan=False)
    return result


class LastWord(unittest.TestCase):
    def test_spacing_in_real_quiet_only_and_remap_takes_and_marks(self):
        base, rows, lines, meta = pair()
        rows[0]["_word_frames"] = [[100*MS, 480*MS], [500*MS, 960*MS]]
        rows[1]["_word_frames"] = [[40*MS, 340*MS], [360*MS, 900*MS]]
        old = base.copy()
        out, updated, gaps = radio_rhythm.arrange(base, rows, lines, meta)
        gap, = gaps
        self.assertEqual((gap.response, gap.trim), ("word_space", -80*MS))
        self.assertEqual(updated["takes"][0]["end"], 2080*MS)
        self.assertEqual(rows[1]["start_frame"] + rows[1]["_word_frames"][0][0], 1120*MS)
        np.testing.assert_array_equal(base, old)
        np.testing.assert_array_equal(out[:960*MS], old[:960*MS])
        np.testing.assert_array_equal(out[1120*MS:], old[1040*MS:])
        report = check(out[:, 0], out, out, rows, lines)
        self.assertEqual(report["endings"][0]["reply_gap_ms"], 160)
        self.assertEqual(report["endings"][0]["added_ms"], 80)
        self.assertFalse(report["findings"])
        html = final_clips(rows, {"master": {"LUFS": -16., "dBTP": -2.}, "final_check": report}, {})
        self.assertIn("80 ms eklendi", html)
        self.assertIn("Cevap arası 160 ms", html)

    def test_never_move_other_channel_breath_marked_word_or_directed_interruption(self):
        for changes in ({"boundary": "tahmini"}, {"_overlap": True}, {"space": "telephone"},
                        {"_intentional": True}, {"handoff": "pickup"}, {"_keep_air": True},
                        {"before": "knock"}, {"_word_frames": [[0, 200*MS]]}):
            base, rows, lines, meta = pair()
            rows[1].update(changes)
            self.assertFalse(radio_rhythm.arrange(base, rows, lines, meta)[2], changes)
        base, rows, lines, meta = pair()
        base[999*MS, 1] = .006
        self.assertFalse(radio_rhythm.arrange(base, rows, lines, meta)[2])
        for note in ("Sözünü kes.", "Hemen cevap ver."):
            base, rows, lines, meta = pair()
            lines[1]["direction"] = note
            self.assertFalse(list(radio_endings.spacing(base, rows, lines, [], radio_rhythm.quiet_at)))
            result = check(base[:, 0], base, base, rows, lines)
            self.assertTrue(result["endings"][0]["directed"])
            self.assertFalse(result["findings"])

    def test_warn_when_quiet_is_too_short_to_edit_and_leave_good_turn_alone(self):
        for gap in (40, 220):
            base, rows, lines, meta = pair(gap)
            self.assertFalse(radio_rhythm.arrange(base, rows, lines, meta)[2])
            result = check(base[:, 0], base, base, rows, lines)
            self.assertEqual(result["endings"][0]["reply_gap_ms"], gap)
            self.assertEqual([x["kind"] for x in result["findings"]], ["early_reply"] if gap == 40 else [])

    def test_true_tail_after_padding_detects_loss_and_competition(self):
        dry = tone()
        dry[:100*MS] = dry[-240*MS:] = 0
        voice = stereo(dry)
        for kind in ("end_mix_loss", "end_studio_loss", "end_competition"):
            mix = voice.copy()
            mix[1700*MS:1760*MS] = stereo(tone(1550)[:60*MS]) if kind == "end_competition" else 0
            result = check(dry, mix if kind == "end_studio_loss" else voice, mix*.6, [row()])
            self.assertIn(kind, [hit["kind"] for hit in result["findings"]])
            self.assertEqual(result["endings"][0]["at_ms"], 2013)
            self.assertEqual(result["onsets"][0]["status"], "present")

    def test_last_word_speed_uses_verified_timing_and_context_only(self):
        dry = tone()
        lines = [{"text": "Yarın sabah burada bekliyorum."}]
        marks = [[a*MS,b*MS] for a,b in [(50,400),(460,840),(900,1450),(1740,1900)]]
        dry[:50*MS] = dry[-100*MS:] = 0
        item = row(_word_frames=marks)
        radio_alignment.prepare([item], lines, dry)
        result = check(dry, stereo(dry), stereo(dry), [item], lines)
        self.assertEqual(result["endings"][0]["rushed_ms"], 160)
        self.assertEqual(result["findings"][0]["kind"], "rushed_word")
        for protected in ({"response": "urgent"}, {"_intentional": True}, {"space": "telephone"}):
            self.assertIsNone(radio_endings.rushed_word(dict(item, **protected), lines[0], 1900*MS))
        item["_clock"] = [(*v[:4], "speech") for v in item["_clock"]]
        self.assertIsNone(radio_endings.rushed_word(item, lines[0], 1900*MS))

    def test_masked_end_lower_only_backing_then_check_real_mp3(self):
        dry = tone()
        dry[:100*MS] = dry[-80*MS:] = 0
        voice = stereo(dry)
        scan = FinalCheck()
        rows = [row()]
        scan.dialogue(voice, rows, dry)
        music = np.zeros_like(voice)
        music[1800*MS:1920*MS] = stereo(tone(800)[:120*MS])
        original = music.copy()
        scan.protect_edges(music, "music")
        self.assertFalse(scan.opening_changes)
        self.assertEqual(scan.ending_changes[0]["cut_db"], 3.)
        self.assertLess(np.max(abs(music)), np.max(abs(original)))
        np.testing.assert_array_equal(music[:1725*MS], original[:1725*MS])
        np.testing.assert_array_equal(music[1945*MS:], original[1945*MS:])
        np.testing.assert_array_equal(voice, stereo(dry))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"ends.mp3"
            export(path, np.pad(voice+music, ((217*MS, 0), (0, 0))))
            result = scan.finish(audio(path), rows, 217, dry)
        self.assertEqual(result["endings"][0]["at_ms"], 2137)
        self.assertEqual(result["endings"][0]["status"], "present")
        self.assertEqual(result["ending_protection"], scan.ending_changes)

    def test_skip_untrusted_seams_and_long_breath_after_verified_word(self):
        dry = tone()
        for opts in ({"_overlap": True}, {"boundary": "tahmini"}, {"end_frame": 180*MS},
                     {"_clock": [(0, 4, 400*MS, 1200*MS, "word")]}):
            self.assertFalse(radio_onset.collect([row(**opts)], dry, stereo(dry), ending=True))

    def test_soft_suffix_can_be_protected_but_not_a_breath_or_a_cut_in(self):
        dry = tone()
        dry[-120*MS:] *= .08
        stem = stereo(dry)
        fx = stereo(tone(850))*.35
        scan = FinalCheck()
        scan.dialogue(stem, [row()], dry)
        scan.protect_edges(fx, "effects")
        self.assertEqual(scan.ending_changes[0]["cut_db"], 4.5)
        np.testing.assert_array_equal(stem, stereo(dry))
        base, rows, _, _ = pair(60)
        scan.dialogue(base, rows, base[:, 0])
        self.assertFalse(scan.endings[1].protect)
        scan.dialogue(stem, [row(_intentional=True)], dry)
        scan.protect_edges(fx, "effects")
        self.assertFalse(scan.ending_changes)
