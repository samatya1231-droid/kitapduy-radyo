"""Final listening tests with separate dialogue, score and delivered programme clocks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from radio_final import FinalCheck, MS, SR
from radio_quality import final_clips
import radio_review as review
from radio_studio import audio, export
from test_final import row, stereo, tone, read


def programme(signal):
    return np.pad(signal, ((1350*MS, 0), (0, 0)))


class FinalListeningTests(unittest.TestCase):
    def test_score_uses_final_gain_and_stereo_bands_not_effects_or_music_alone(self):
        dry = np.pad(tone()[1200:-1200], 1200)
        for hz, length, level, props, expected in [
                (800, 280, 1., {}, True), (800, 180, 1., {}, False),
                (800, 280, .2, {}, False), (2300, 280, 1., {}, False),
                (800, 280, 1., {"_overlap": True}, False),
                (800, 280, 1., {"boundary": "tahmini"}, False)]:
            with self.subTest(hz=hz, length=length, level=level, props=props):
                score = np.zeros((len(dry), 2), dtype=np.float32)
                score[SR:SR+length*MS] = tone(hz)[:length*MS, None]*[level, -level]
                check = FinalCheck()
                check.dialogue(stereo(dry))
                check.effects(np.zeros_like(score))
                check.music(score)
                result = check.finish(programme(stereo(dry)+score), [row(**props)], 1350, dry)
                if expected:
                    hit, = result["findings"]
                    self.assertEqual(hit, dict(kind="music", line=1, at_ms=2490,
                                               start_ms=2350, end_ms=2630, length_ms=280))
                    self.assertEqual(result["music_checked"], 1)
                else:
                    self.assertFalse(result["findings"])
        self.assertFalse(check.finish(programme(score), [row()], 1350, np.zeros_like(dry))["findings"])

    def test_quiet_inside_a_take_is_not_a_drop_or_a_directed_pause(self):
        x = np.pad(tone(length=5)[2400:-2400], 2400)
        x[SR:4*SR] = 0
        turn = row(end_frame=len(x), radio_end_ms=6350)
        hit, = read([turn.copy()], x)["findings"]
        self.assertEqual(hit, dict(kind="silence", line=1, start_ms=2350, end_ms=5350,
                                   at_ms=3850, length_ms=3000))
        for props in (dict(_holds=("loss", SR, 2*SR)), dict(music_cue="cut_to_silence"),
                      dict(rest=dict(start_ms=1900, duration_ms=500)),
                      dict(hesitation=dict(start_ms=1200, duration_ms=200)), dict(_overlap=True)):
            self.assertFalse(read([dict(turn, **props)], x)["findings"])
        scored = stereo(x)
        scored[SR:4*SR] = .4*stereo(tone(length=3))
        self.assertFalse(FinalCheck().finish(programme(scored), [turn], 1350, x)["findings"])

    def test_same_scene_gap_but_not_credits_transitions_effects_or_planned_wait(self):
        x = np.zeros(12*SR, np.float32)
        x[3*SR:4*SR] = x[7*SR:8*SR] = tone(length=1)
        a = row(start_frame=2*SR, end_frame=4*SR+2400, scene=1)
        b = row(2, start_frame=7*SR-2400, end_frame=9*SR, scene=1)
        for pause, props, count in [(200, {}, 1), (1200, {}, 0), (200, {"scene": 2}, 0),
                                    (200, {"before": "knock"}, 0), (200, {"_keep_air": True}, 0)]:
            result = FinalCheck([dict(pause_ms=pause), {}]).finish(stereo(x), [a, dict(b, **props)], 0, x)
            self.assertEqual(len(result["findings"]), count)
            if count:
                self.assertEqual(result["findings"][0]["at_ms"], 5500)

    def test_level_change_needs_two_independent_stable_references(self):
        def cast(levels, **options):
            rows = [row(i, _final_voice=dict(pitch=125., color=[0.]*6, level=db))
                    for i, db in enumerate(levels, 1)]
            rows[-1].update(options)
            return rows
        for levels, props in [([-18, -28], {}), ([-16, -24, -31], {}), ([-18, -18, -23], {}),
                              ([-18, -18, -27], {"group": 2}), ([-18, -18, -27], {"mode": "inner"}),
                              ([-18, -18, -27], {"motion": {"kind": "far"}}),
                              ([-18, -18, -27], {"_intentional": True})]:
            self.assertFalse(read(cast(levels, **props))["findings"])
        turns = cast([-18, -19, -27])
        check = read(turns)
        hit, = check["findings"]
        self.assertEqual((hit["kind"], hit["delta_db"], hit["line"]), ("voice_level", -8.5, 3))
        self.assertNotIn("color", json.dumps(check))
        queue = review.plan(check, turns, {})
        self.assertEqual([c["role"] for c in queue["clips"]], ["reference", "comparison"])
        self.assertEqual(queue["clips"][1]["at_ms"], 5350)


class ReviewQueueTests(unittest.TestCase):
    def test_adjacent_warnings_are_merged_and_long_silence_keeps_both_edges(self):
        turns = [row(), row(2)]
        check = dict(duration_ms=18000, findings=[
            dict(kind="mask", at_ms=1800, line=1), dict(kind="music", at_ms=2200, line=1),
            dict(kind="silence", line=2, at_ms=10000, start_ms=5000, end_ms=15000, length_ms=10000)])
        queue = review.plan(check, turns, {})
        first, left, right = queue["clips"]
        self.assertEqual(first["indices"], [0, 1])
        self.assertEqual([left["role"], right["role"]], ["gap_start", "gap_end"])
        self.assertLess(queue["duration_ms"], 9000)
        self.assertEqual(right["review_ms"], queue["duration_ms"]-right["end_ms"]+right["start_ms"])
        check.update(review=queue, isolated=True, edges_checked=2, compared_lines=0)
        page = final_clips(turns, dict(master=dict(LUFS=-16., dBTP=-2.), final_check=check), {})
        self.assertIn("Müzik ve konuşma", page)
        self.assertIn("Duraklama sonu", page)
        self.assertNotIn("son-dinleme.mp3", page)

    def test_portable_mp3_matches_playlist_without_overwriting_master_or_leaving_stale_copy(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder/"radyo.mp3"
            x = np.r_[tone(440, 3), tone(900, 3)]
            export(path, stereo(x))
            original = path.read_bytes()
            turns = [row(radio_start_ms=200, radio_end_ms=1800),
                     row(2, radio_start_ms=3400, radio_end_ms=5200)]
            check = dict(duration_ms=6000, findings=[
                dict(kind="voice", line=1, reference=2, at_ms=200)])
            review.prepare(folder, check, turns, {})
            playlist = check["review"]
            short = folder/playlist["file"]
            y = audio(short)[:, 0]
            self.assertEqual(len(y), playlist["duration_ms"]*MS)
            for clip, hz in zip(playlist["clips"], [900, 440], strict=True):
                a = (clip["review_ms"]+450)*MS
                self.assertEqual(np.argmax(abs(np.fft.rfft(y[a:a+SR]))), hz)
            self.assertEqual(path.read_bytes(), original)
            check["findings"] = []
            review.prepare(folder, check, turns, {})
            self.assertFalse(short.exists())
            self.assertEqual(check["review"], dict(clips=[], duration_ms=0))

    def test_reel_failure_leaves_interactive_review(self):
        with TemporaryDirectory() as tmp, patch.object(review, "_encode", side_effect=OSError):
            check = dict(duration_ms=3300, findings=[dict(kind="head", at_ms=1350, line=1)])
            review.prepare(Path(tmp), check, [row()], {})
            self.assertTrue(check["review"]["clips"])
            self.assertNotIn("file", check["review"])


if __name__ == "__main__":
    unittest.main()
