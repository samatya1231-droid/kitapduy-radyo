"""No network, paid voices or model download needed for the cast checks."""

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

import pilot
import radio_identity as rid
import radio_rehearsal
from radio_score import SR
from radio_voice import VoiceCoach, role
from test_voice import episode, voice

X, Y, Z = np.eye(3)
NEAR = 0.65 * X + np.sqrt(1 - 0.65**2) * Y


def turn(actor):
    return {
        "character": actor,
        "speaker": actor,
        "text": "Hadi artık eve dönelim.",
        "direction": "Doğal konuş.",
    }


def marks(pcm, n=12):
    step = len(pcm) // (2 * n)
    return [[i * step, (i + 1) * step] for i in range(n)]


def stamp(pcm):
    return hashlib.sha256(pcm).digest()


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(rid, "encoder", return_value=object()))
        self.coach = VoiceCoach(episode(2), self.state)
        self.extract = self.enterContext(patch.object(self.coach.cast_check, "extract"))
        self.a, self.b = turn("A"), turn("B")
        self.lines = [self.a, self.b, self.a]
        self.good, self.first = voice(125), voice(126)

    def test_references_are_local_deduplicated_and_need_a_majority(self):
        self.extract.return_value = X
        for _ in range(3):
            self.coach.learn(self.first, [self.a])
        bank = self.coach.cast_check.samples[role(self.a)]
        self.assertEqual(len(bank), 1)
        self.assertIsNone(rid.anchor(list(bank.values())))
        self.coach.learn(self.good, [dict(self.a, direction="İhtiyarın sesini koru.")])
        self.coach.learn(self.good, [dict(self.a, emotion="fear")])
        self.coach.learn(self.good, self.lines)
        self.assertEqual(len(bank), 1)
        self.assertIsNone(rid.anchor([X, Y]))
        np.testing.assert_allclose(rid.anchor([X, X, Y]), X)
        self.assertFalse(VoiceCoach(episode(2), self.state).cast_check.samples)

    def test_replay_and_rejected_cast_do_not_train_the_voice_profile(self):
        self.extract.return_value = X
        self.coach.learn(self.first, [self.a])
        self.coach.learn(self.first, [self.a])
        key = role(self.a)
        self.assertIsNone(self.coach.reference(key))
        self.coach.learn(self.good, [self.a])
        self.assertIn(key, self.coach.cast_check.fixed)
        self.extract.return_value = Y
        self.coach.learn(voice(127), [self.a])
        self.assertEqual(2, len(self.coach.samples[key]))
        self.assertEqual(2, len(self.coach.cast_check.samples[key]))

    def test_rival_needs_matching_mode_and_both_references(self):
        key = role(self.a)
        self.assertIsNone(rid.clash(key, Y, {key: X, ("B", "narration"): Y}))
        self.assertIsNone(rid.clash(key, Y, {role(self.b): Y}))
        self.assertIsNone(rid.clash(key, NEAR, {key: X, role(self.b): Y}))
        self.assertEqual(rid.clash(key, Y, {key: X, role(self.b): Y}), role(self.b))

    def test_one_switched_voice_can_be_replaced_without_pitch_drift(self):
        check = self.coach.cast_check
        for line, v in ((self.a, X), (self.b, Y)):
            for pcm in (self.first, self.good):
                self.extract.return_value = v
                self.coach.learn(pcm, [line])
        self.assertEqual(len(check.samples), 2)
        self.extract.side_effect = [Y, X]
        retry = Mock(return_value=self.good)
        result = self.coach.select("take", voice(127), [self.a], retry)
        retry.assert_called_once_with({role(self.a)})
        self.assertEqual(result, self.good)
        self.extract.side_effect = [Y, Z]
        self.assertEqual(
            self.coach.select("other", self.first, [self.a], retry), self.first
        )

    def test_first_confirmed_pair_ignores_outlier_and_does_not_follow_drift(self):
        bank = self.coach.cast_check
        key = role(self.a)
        self.extract.side_effect = [Z, X, NEAR, Y]
        for i in range(4):
            bank.learn(key, voice(120 + i))
        first, other = bank.fixed[key]
        np.testing.assert_allclose(first, X)
        np.testing.assert_allclose(other, NEAR)
        self.assertIsNone(rid.first_pair([X, Y, Z]))
        self.assertFalse(rid.off_voice(Y, bank.fixed[key], None))

    def test_confirmed_pair_survives_when_later_samples_lack_consensus(self):
        vectors = list(np.eye(6))
        vectors.insert(1, vectors[0].copy())
        self.assertIsNone(rid.anchor(vectors))
        np.testing.assert_allclose(rid.reference(vectors, vectors[:2]), vectors[0])
        self.assertIsNone(rid.reference(vectors[1:], None))

    def test_own_voice_drift_without_rival_requires_clear_recovery(self):
        key = role(self.a)
        self.extract.return_value = X
        for sample in [self.first, self.good]:
            self.coach.cast_check.learn(key, sample)
        for i, (candidate, expected) in enumerate([(0.40, False), (0.78, True)]):
            original = voice(128+i)
            alternate = voice(134+i)
            self.extract.side_effect = [Y, candidate*X + np.sqrt(1-candidate**2)*Y]
            record = Mock(return_value=alternate)
            result = self.coach.select(str(i), original, [self.a], record)
            record.assert_called_once_with({key})
            self.assertEqual(result, alternate if expected else original)
        self.extract.side_effect = None
        self.extract.return_value = Y
        record = Mock()
        self.assertEqual(self.coach.select("limit", original, [self.a], record), original)
        record.assert_not_called()

    def test_unconfirmed_and_other_perspectives_never_retake(self):
        bank = self.coach.cast_check
        self.extract.return_value = X
        bank.learn(role(self.a), self.first)
        record = Mock()
        self.extract.return_value = Z
        self.coach.select("early", voice(131), [self.a], record)
        self.extract.return_value = X
        bank.learn(role(self.a), self.good)
        self.extract.return_value = Z
        for turn in (dict(self.a, perspective="narration"), dict(self.a, emotion="fear"),
                     dict(self.a, _held_tears=True, _expressive=True), dict(self.a, text="Öyle mi?")):
            self.coach.select("protected", voice(132), [turn], record)
        record.assert_not_called()

    def test_word_clock_can_confirm_one_solo_but_not_start_a_cast(self):
        first, second = voice(130), voice(131)
        pcm = first + second
        self.extract.return_value = X
        frames = marks(pcm, 8)
        self.coach.learn(pcm, self.lines[:2], marks=frames)
        self.assertFalse(self.coach.cast_check.samples)
        self.coach.cast_check.learn(role(self.a), self.good)
        self.coach.learn(pcm, self.lines[:2], marks=frames[:-1])
        self.assertFalse(self.coach.cast_check.fixed)
        self.coach.learn(pcm, self.lines[:2], marks=frames)
        self.assertEqual(set(self.coach.cast_check.fixed), {role(self.a)})
        self.assertFalse(self.coach.samples)

    def test_resume_rebuilds_pair_and_rejects_overlapping_spans(self):
        path = self.state / "02-04.pcm"
        pcm = self.first + self.good
        path.write_bytes(pcm)
        self.extract.return_value = X
        size = len(self.first)//2
        for overlap in [1,0]:
            path.with_suffix(".spans").write_text(json.dumps({
                "sha256": hashlib.sha256(pcm).hexdigest(),
                "frames": [[0,size],[size-overlap,len(pcm)//2]]}))
            self.coach.restore(path, [self.a, self.a])
            self.assertEqual(bool(self.coach.cast_check.fixed), not overlap)

    def test_studio_compares_drift_with_earliest_confirmed_reading(self):
        rows = [dict(group=i, name="Ada", mode="scene", words=5, scene=1, boundary="tek",
                     start_frame=i*3*SR, end_frame=(i+1)*3*SR) for i in range(4)]
        signal = np.frombuffer(self.good*4, "<i2") / 32768
        with patch.object(rid, "vector", side_effect=[Z, X, X, Y]):
            result = rid.audit(signal, rows, [self.a]*4)
        self.assertEqual(result["findings"], [
            dict(kind="drift", anchor=2, line=4, estimated=False)])

    def test_uncertain_or_malformed_and_disguised_joint_never_trigger(self):
        pcm = self.first * 3
        retry = Mock()
        for frames in (None, [[10, 4]], marks(pcm)[:-1]):
            self.coach.select(
                "take", pcm, self.lines, retry, timing={stamp(pcm): frames}
            )
        self.extract.assert_not_called()
        self.extract.return_value = X
        for key in (
            {"direction": "Yaşlı kitapçı kılığında."},
            {"emotion": "surprise"},
            {"_expressive": True},
        ):
            lines = [self.a, dict(self.b, **key), self.a]
            self.coach.select(
                "take", pcm, lines, retry, timing={stamp(pcm): marks(pcm)}
            )
        retry.assert_not_called()

    def test_joint_retake_uses_its_own_word_clock_and_checks_both_roles(self):
        first, good = self.first * 3, self.good * 3
        voices = {"A": "Charon", "B": "Orus"}
        with (
            patch.object(pilot, "speak_dialogue", return_value=good) as speak,
            patch.object(pilot, "verify", side_effect=[None, marks(good)]) as verify,
        ):
            for idx, expected in enumerate((first, good)):
                self.extract.side_effect = [X, NEAR, X, X, Y, X]
                timing = {stamp(first): marks(first)}
                chosen = pilot.choose_take(
                    self.coach,
                    str(idx),
                    first,
                    self.lines,
                    voices,
                    "m",
                    "qa",
                    True,
                    timing=timing,
                )
                self.assertEqual(chosen, expected)
                self.assertTrue(verify.call_args.kwargs["second_opinion"])
                self.assertEqual(speak.call_args.args[1], voices)
                self.assertTrue(
                    all(
                        "Karşındakinin" in u["direction"]
                        for u in speak.call_args.args[0]
                    )
                )
            self.extract.side_effect = [X, NEAR, X]
            self.assertEqual(
                self.coach.select(
                    "last",
                    first,
                    self.lines,
                    speak,
                    timing={stamp(first): marks(first)},
                ),
                first,
            )
            self.assertEqual(speak.call_count, 2)

    def test_no_retry_on_one_similar_response_and_no_worse_partner(self):
        keys = [role(t) for t in self.lines]
        refs = {role(self.b): NEAR}
        self.assertFalse(rid.pair_risks(keys, [X, NEAR, Z]))
        original = rid.Evidence(keys, [X, NEAR, X], refs)
        self.assertFalse(original.accepts(rid.Evidence(keys, [X, Z, X], refs)))
        self.assertFalse(original.accepts(rid.Evidence(keys, [X, None, X], refs)))

    def test_dry_audit_marks_estimates_without_exporting_vectors(self):
        rows = [
            {
                "group": 1,
                "name": u["character"],
                "mode": "scene",
                "words": 4,
                "scene": 1,
                "boundary": "tahmini",
                "start_frame": i * 3 * SR,
                "end_frame": (i + 1) * 3 * SR,
            }
            for i, u in enumerate(self.lines)
        ]
        x = np.frombuffer(self.good * 3, "<i2") / 32768
        with patch.object(rid, "vector", side_effect=[X, NEAR, X]):
            report = rid.audit(x, rows, self.lines)
        self.assertEqual(report["references"], 0)
        self.assertEqual(
            report["findings"],
            [{"kind": "pair", "anchor": 1, "line": 2, "estimated": True}],
        )
        self.assertNotIn("vector", json.dumps(report))
        rows[1]["_overlap"] = True
        with patch.object(rid, "vector", return_value=X):
            self.assertFalse(rid.audit(x, rows, self.lines)["findings"])

    def test_long_color_change_even_without_model_and_no_cross_scene_warning(self):
        rows = [
            {
                "name": "A",
                "mode": "narration",
                "words": 14,
                "scene": 1,
                "boundary": "tek",
                "start_frame": i * 9 * SR,
                "end_frame": (i + 1) * 9 * SR,
            }
            for i in range(2)
        ]
        x = np.frombuffer(voice(200, True) * 3 + voice(200) * 3, "<i2") / 32768
        with patch.object(rid, "encoder", return_value=None):
            result = rid.audit(x, rows, [self.a] * 2)
            self.assertFalse(result["enabled"])
            self.assertEqual(result["findings"][0]["kind"], "color")
            rows[1]["scene"] = 2
            self.assertFalse(rid.audit(x, rows, [self.a] * 2)["findings"])

    def test_encoder_clock_and_short_silence(self):
        self.assertIsNone(rid.vector(np.zeros(SR * 5)))
        t = np.arange(3 * SR) / SR
        result = rid.resample(np.sin(2 * np.pi * 220 * t))
        self.assertEqual(len(result), 48000)
        self.assertEqual(np.argmax(np.abs(np.fft.rfft(result))), 660)
        self.assertLess(np.std(rid.resample(np.sin(2 * np.pi * 10000 * t))), 0.01)

    def test_only_matching_passed_rehearsals_restore_without_api_calls(self):
        script = episode(1)
        script["cast"] = {"A": {"delivery": "Sıcak bir sesle konuş."}}
        line = dict(script["scenes"][0]["lines"][0], text=radio_rehearsal.PROBES[0])
        name, mode = role(line)
        cue = radio_rehearsal._probe_direction(script, "A", mode)
        pcm = radio_rehearsal._probe(
            self.state,
            0,
            line,
            cue,
            "Orus",
            "test",
            "qa",
            Mock(return_value=self.good),
            Mock(),
            pilot.save,
        )
        self.extract.return_value = X
        radio_rehearsal.restore_cast(script, self.coach, self.state)
        self.assertIn(stamp(pcm), self.coach.cast_check.samples[name, mode])
        self.coach.cast_check.samples.clear()
        self.coach.recording["model"] = "other"
        radio_rehearsal.restore_cast(script, self.coach, self.state)
        self.assertFalse(self.coach.cast_check.samples)
        self.coach.recording["model"] = "test"
        next(self.state.glob("*.status")).write_text("reject:old")
        radio_rehearsal.restore_cast(script, self.coach, self.state)
        self.assertFalse(self.coach.cast_check.samples)

    def test_studio_disguise_comparison_does_not_create_a_normal_voice_profile(self):
        rows = [
            {
                "group": i,
                "name": "Ece",
                "mode": "scene",
                "words": 5,
                "scene": 1,
                "boundary": "tek",
                "measure": {"pitch": p},
                "start_frame": i * 3 * SR,
                "end_frame": (i + 1) * 3 * SR,
            }
            for i, p in enumerate([160, 215])
        ]
        lines = [dict(self.a, direction="Bir başkasının sesini taklit et.")] * 2
        x = np.frombuffer(self.good * 2, "<i2") / 32768
        with patch.object(rid, "vector", side_effect=[X, Y]):
            report = rid.audit(x, rows, lines)
        self.assertEqual(report["references"], 0)
        self.assertEqual(
            report["findings"],
            [{"kind": "mask", "anchor": 1, "line": 2, "estimated": False}],
        )
