import json
import unittest
from copy import deepcopy

import numpy as np

import radio_speech_check as speech
from radio_final import FinalCheck
from radio_quality import final_clips
from radio_review import plan
from radio_score import SR

MS = SR // 1000
TEXT = "Kapıda birini arıyor gibiydi."  # 12 syllables


def voice(n, interval, gain=.12):
    t = np.arange(interval * MS) / SR
    cycle = np.sin(2 * np.pi * 500 * t)
    env = .25 + .75 * np.sin(np.pi * t * 1000 / interval) ** 2
    return np.tile(cycle * env * gain, n).astype(np.float32)


def row(dry, i=1, a=0, **options):
    return {"line": i, "name": "Ada", "mode": "scene", "group": i,
            "start_frame": a, "end_frame": a+len(dry), "boundary": "tek", **options}


def scan(dry, text=TEXT, **options):
    return speech.audit([row(dry, **options)], [{"text": text}], dry, 0)


class SpeechCheck(unittest.TestCase):
    def test_punctuation_accents_and_pauses_do_not_change_articulation_rate(self):
        source = voice(12, 160)
        padded = np.r_[np.zeros(SR), source[:len(source)//2], np.zeros(SR*3),
                       source[len(source)//2:], np.zeros(SR//2)]
        for dry in (source, padded):
            info, hits = scan(dry, "ŞÜPHE, öfke… BİRİ, GÖRDÜ, üzülmüş.")
            self.assertFalse(hits)
            result, = info["measurements"]
            self.assertEqual(result["syllables"], 11)
            self.assertEqual(result["spoken_ms"], 1920)

    def test_short_silent_overlapping_and_unreadable_inputs_are_not_guessed(self):
        for dry, text, options in [(voice(6, 190), "Öyle mi?", {}),
                                   (voice(9, 200), "32. sokakta buluşalım.", {}),
                                   (np.zeros(SR*3), TEXT, {}), (voice(10, 100), TEXT, {"_overlap": True})]:
            self.assertEqual(scan(dry, text, **options), ({"measurements": [], "flagged": 0}, []))
        self.assertEqual(speech.audit([], [], None, 0)[1], [])

    def test_unapproved_rehearsal_only_returns_overall_estimate(self):
        pcm = (voice(12, 160)*32768).astype("<i2").tobytes()
        self.assertAlmostEqual(speech.rehearsal_rate(pcm, TEXT), 6.25)
        self.assertIsNone(speech.rehearsal_rate(bytes(2*SR), TEXT))

    def test_dense_indistinct_peaks_require_speed_evidence(self):
        info, hits = scan(voice(5, 240))
        self.assertEqual(hits[0]["kind"], "syllable_clarity")
        self.assertEqual(info["measurements"][0]["peaks"], 5)
        self.assertFalse(scan(voice(5, 480))[1])
        self.assertFalse(scan(voice(12, 110), _intentional=True)[1])
        self.assertEqual(scan(voice(12, 110))[1][0]["kind"], "speech_rate")

    def test_short_acceleration_in_otherwise_slow_phrase(self):
        dry = np.r_[voice(7, 200), voice(10, 90), voice(6, 200)]
        info, hits = scan(dry, TEXT + " " + TEXT)
        self.assertLess(info["measurements"][0]["syllables_per_second"], 7.5)
        self.assertEqual(hits[0]["kind"], "rapid_cluster")
        self.assertTrue(1400 < hits[0]["at_ms"] < 2300)

    def test_only_verified_times_can_identify_a_short_quiet_middle_word(self):
        dry = np.r_[voice(3, 200), voice(3, 70, .025), voice(6, 200)]
        clock = [(0, 6, 0, 600*MS, "word"), (7, 13, 600*MS, 810*MS, "word"),
                 (14, 20, 810*MS, 1410*MS, "word"), (21, 28, 1410*MS, 2010*MS, "word")]
        info, hits = scan(dry, _clock=clock)
        self.assertEqual(hits[0]["kind"], "weak_word")
        self.assertEqual(hits[0]["at_ms"], 705)
        self.assertEqual(info["flagged"], 1)
        for bad in ([], clock[1:], [(*e[:4], "speech") for e in clock],
                    [clock[0], (7, 13, 560*MS, 810*MS, "word"), *clock[2:]]):
            self.assertFalse(scan(dry, _clock=bad)[1])

    def test_different_actors_and_perspectives_do_not_share_speed_references(self):
        base, fast = voice(12, 180), voice(12, 125)
        rows, start = [], 0
        for i, sample in enumerate([base]*3+[fast]*3, 1):
            rows.append(row(sample, i, start))
            start += len(sample)
        rows[4]["name"] = "Can"
        rows[5]["mode"] = "narration"
        info, hits = speech.audit(rows, [{"text": TEXT}]*6, np.r_[np.tile(base, 3), np.tile(fast, 3)], 0)
        self.assertEqual([h["line"] for h in hits], [4])
        self.assertIn("reference_rate", info["measurements"][3])
        self.assertNotIn("reference_rate", info["measurements"][4])
        self.assertNotIn("reference_rate", info["measurements"][5])

    def test_uncertain_joint_boundary_only_flags_the_group(self):
        dry = voice(12, 100)
        rows = [row(dry[:SR//3], boundary="tahmini"),
                row(dry[SR//3:], 2, SR//3, boundary="tahmini", group=1, name="Can")]
        info, hits = speech.audit(rows, [{"text": "Kapıda birini"}, {"text": "arıyor gibiydi."}], dry, 1500)
        self.assertEqual(len(info["measurements"]), 1)
        self.assertEqual(info["measurements"][0]["method"], "group")
        self.assertIsNone(hits[0]["line"])
        self.assertEqual((hits[0]["first_line"], hits[0]["last_line"]), (1, 2))
        self.assertGreater(hits[0]["at_ms"], 1500)

    def test_final_review_uses_mp3_time_no_transcript_and_leaves_audio_alone(self):
        dry = voice(12, 110)
        original = dry.copy()
        stereo = np.column_stack((dry, dry))
        rows = [row(dry, radio_start_ms=2200, radio_end_ms=3520)]
        check = FinalCheck([{"text": TEXT}])
        check.dialogue(stereo, rows, dry)
        meta = check.finish(np.pad(stereo, ((2200*MS, 0), (0, 0))), deepcopy(rows), 2200, dry)
        self.assertTrue(np.array_equal(original, dry))
        self.assertEqual(meta["speech"]["flagged"], 1)
        hit = next(h for h in meta["findings"] if "syllables_per_second" in h)
        self.assertTrue(2200 < hit["at_ms"] < 3520)
        clips = plan(meta, rows, {})["clips"]
        self.assertTrue(any(c["start_ms"] <= hit["at_ms"] < c["end_ms"] for c in clips))
        page = final_clips(rows, {"final_check": meta, "master": {"LUFS": -16., "dBTP": -1.}}, {})
        self.assertIn("Konuşma hızı ve hece netliği", page)
        self.assertIn("Replik hızlarını karşılaştır", page)
        self.assertIn("1. replik · Ada", page)
        self.assertIn("9,1 hece/sn", page)
        self.assertNotIn("Kapıda", json.dumps(meta, ensure_ascii=False) + page)
