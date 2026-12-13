"""Offline regression checks for cast matching, bounded retakes and the radio bed."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

import pilot
from pilot_writer import QuotaPause
from radio_cast import CastStore
from radio_score import SR
from radio_studio import score, underscoring
from radio_tone import direct, match
from radio_voice import VoiceCoach, drift, measurements, read_profiles, role


def line(slot="A"):
    return dict(speaker=slot, character={"A": "Deniz", "B": "Can"}[slot], direction="Olgun konuş.",
                pause_ms=140, text="Burada ne arıyorsun sen?", before="none", perspective="scene")


def episode(n):
    return {"recording_format": "dialogue-v2", "take_policy": pilot.TAKE_POLICY,
            "recording": {"model": "test", "voices": {"A": "Orus", "B": "Charon"}},
            "scenes": [{"lines": [line("AB"[i % 2]) for i in range(n)]}]}


def voice(f, bright=False):
    t = np.arange(SR * 3) / SR
    y = np.sin(2*np.pi*f*t) + .18*np.sin(4*np.pi*f*t)
    if bright:
        y += .5*np.sin(2*np.pi*11*f*t) + .35*np.sin(2*np.pi*16*f*t)
    return (y*4600).astype("<i2").tobytes()


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.coach = VoiceCoach(episode(2), self.path)
        self.lines = [line()]
        self.good, self.bad = voice(125), voice(202, True)
        self.coach.learn(self.good, self.lines)
        self.coach.learn(voice(126), self.lines)
        self.key = role(self.lines[0])
        self.ref = self.coach.reference(self.key)
        self.assertIsNotNone(self.ref)

    def test_register_and_actor_are_separate_and_pitch_alone_is_allowed(self):
        self.assertIsNone(self.coach.reference(("Deniz", "narration")))
        self.assertIsNone(self.coach.reference(("Can", "scene")))
        self.assertFalse(drift(self.ref, {**self.ref, "pitch": 185}))
        self.assertTrue(drift(self.ref, measurements(self.bad, self.lines)[0][1]))
        self.coach.learn(self.bad, self.lines)
        self.assertEqual(self.ref, self.coach.reference(self.key))

    def test_frozen_reference_follows_name_voice_and_model_across_slots(self):
        store = CastStore(self.path, "Orman")
        roster = {"model": "test", "narrator": "Kore", "actors": [
            {"name": "Deniz", "voice": "Orus", "delivery": "Net konuş."}]}
        self.assertTrue(store.commit(roster, None))
        self.coach.persist(store)
        data = store.load()[0]["voice_profiles"]
        changed = episode(1)
        changed["scenes"][0]["lines"][0]["speaker"] = "B"
        changed["recording"]["voices"]["B"] = "Orus"
        self.assertEqual(read_profiles(changed, data), {self.key: self.ref})
        wrong = copy.deepcopy(changed)
        wrong["recording"]["model"] = "other"
        self.assertEqual(read_profiles(wrong, data), {})
        changed["scenes"][0]["lines"][0]["character"] = "Can"
        self.assertEqual(read_profiles(changed, data), {})

    def test_only_verified_closer_replacement_can_win(self):
        args = (self.bad, self.lines, {"A": "Orus"}, "test", "qa", True)
        with patch.object(pilot, "speak", return_value=self.good) as speak, patch.object(pilot, "verify") as verify:
            chosen = pilot.choose_take(self.coach, "01", *args)
            self.assertEqual(chosen, self.good)
            self.assertEqual(speak.call_args.args[2:], ("Orus", "test"))
            self.assertTrue(verify.call_args.kwargs["second_opinion"])
            verify.side_effect = pilot.QualityMismatch("eksik")
            self.assertEqual(pilot.choose_take(self.coach, "02", *args), self.bad)

    def test_quota_failure_keeps_first_and_limits_survive_resume(self):
        retry = Mock(side_effect=QuotaPause("429"))
        for slot in ("01", "01", "02", "03"):
            self.assertEqual(self.coach.select(slot, self.bad, self.lines, retry), self.bad)
        self.assertEqual(retry.call_count, 2)
        restored = VoiceCoach(episode(1), self.path)
        restored.refs[self.key] = self.ref
        self.assertEqual(restored.select("04", self.bad, self.lines, retry), self.bad)
        self.assertEqual(retry.call_count, 2)

    def test_joint_measurement_does_not_learn_or_retry_from_one_estimate(self):
        lines = [line(), line("B")]
        pcm = self.bad + bytes(SR) + self.good
        self.coach.learn(pcm, lines)
        self.assertEqual(self.ref, self.coach.reference(self.key))
        self.assertIsNone(self.coach.reference(role(lines[1])))
        retry = Mock()
        self.assertEqual(self.coach.select("01", pcm, lines, retry), pcm)
        retry.assert_not_called()

    def test_confirmed_joint_drift_keeps_the_same_pair(self):
        lines = [line(), line("B"), line()]
        gap = bytes(SR // 2)
        pcm = gap.join([self.bad, self.good, self.bad])
        replacement = gap.join([self.good] * 3)
        with patch.object(pilot, "speak_dialogue", return_value=replacement) as speak, patch.object(pilot, "verify"):
            self.assertEqual(pilot.choose_take(self.coach, "01", pcm, lines, {"A":"Orus", "B":"Charon"},
                                               "test", "qa", True), replacement)
            self.assertEqual([s["speaker"] for s in speak.call_args.args[0]], ["A", "B", "A"])

    def test_grouping_preserves_old_sessions_and_dramatic_cues(self):
        script = episode(7)

        def sizes():
            return [len(x.get("turns", [x])) for x in pilot.recording_scenes(
                script, pilot.DEFAULT_TTS_MODEL)[0]["lines"]]
        self.assertEqual(sizes(), [5, 2])
        script["take_policy"] = "scene-v4"
        self.assertEqual(sizes(), [4, 3])
        script = episode(12)
        self.assertEqual(sizes(), [6, 6])
        script = episode(6)
        self.assertEqual(sizes(), [6])
        for field, val in (("before", "bell"), ("pause_ms", 650), ("after", "clock"),
                           ("perspective", "narration"), ("text", "a" * 430)):
            with patch.dict(script["scenes"][0]["lines"][2], {field:val}):
                self.assertEqual(sum(sizes()), 6)
                self.assertLess(max(sizes()), 6)

    def test_gentle_studio_correction_keeps_duration_and_ignores_uncertain_cuts(self):
        w = np.frombuffer(voice(155), "<i2").astype(float)/32768
        m = {**self.ref, "pitch": 155, "level": -20}
        corrected, applied = match(w, m, self.ref)
        self.assertEqual(w.shape, corrected.shape)
        self.assertTrue(np.isfinite(corrected).all())
        self.assertAlmostEqual(np.mean(w*w), np.mean(corrected*corrected))
        self.assertTrue(-1.35 <= applied["semitones"] < -.5)
        stereo = np.stack([w, w], 1)
        prev = stereo.copy()
        direct(stereo, [dict(name="Deniz", mode="scene", boundary="tahmini", measure=m)],
               {self.key: self.ref})
        np.testing.assert_array_equal(stereo, prev)


class MusicTests(unittest.TestCase):
    def test_long_exchange_has_no_empty_interval_between_themes(self):
        windows = [(0, 21, "intro"), (34.67, 9.5, "bridge"), (97.81, 17, "outro")]
        intervals = [(a, a+d) for a, d, *_ in windows + list(underscoring(windows, "seri"))]
        end = 0
        for a, b in sorted(intervals):
            self.assertLessEqual(a, end)
            end = max(end, b)
        self.assertAlmostEqual(end, 114.81)

    def test_no_music_is_still_available(self):
        source = np.ones((SR, 2), np.float32)*.03
        audio, offset, events = score(source, [], "kapali", "seri", 0)
        self.assertEqual((offset, events), (0, []))
        np.testing.assert_array_equal(audio, source)
