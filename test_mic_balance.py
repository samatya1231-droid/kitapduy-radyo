"""Offline checks for microphone continuity. Use synthetic speech bands, not model calls."""

import json
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import radio_identity
import radio_mic_balance as mic
import radio_timbre
import radio_tone
from radio_score import SR


def reading(db, duration=6, *, highs_only=False):
    t = np.arange(SR * duration) / SR
    f = 2 * np.pi * 128 * t
    bass = np.sin(f) + 0.4 * np.sin(3 * f)
    gain = 10 ** (db / 20)
    treble = (
        0.14 * np.sin(24 * f) * (1 if highs_only else gain)
        + 0.13 * np.sin(43 * f) * gain
    )
    return 0.19 * (bass + treble) * (0.78 + 0.2 * np.cos(t * 6))


def row(n):
    return {
        "line": n + 1,
        "group": n + 1,
        "name": "Ece",
        "mode": "narration",
        "scene": 1,
        "words": 14,
        "boundary": "tek",
        "space": "wood_room",
        "start_frame": n * 6 * SR,
        "end_frame": (n + 1) * 6 * SR,
        "measure": {
            "pitch": 128,
            "level": -17,
            "silence_s": 0.2,
            "color": [5, 4, 0, -2, -3, -4],
        },
    }


def hit(i=1):
    return {"kind": "color", "anchor": i, "line": i + 1, "estimated": False}


class MicrophoneBalanceTests(TestCase):
    def setUp(self):
        self.rows = [row(0), row(1)]
        self.audio = [reading(4), reading(-4)]
        self.matches = [hit()]

    def render(self, eq=radio_tone._fft_eq):
        return mic.match(self.rows, self.matches, self.audio.__getitem__, eq)

    def test_both_directions_reduce_difference_without_pitch_timing_or_level_change(
        self,
    ):
        for direction in (1, -1):
            self.matches = [hit()]
            original = [x.copy() for x in self.audio]
            out = self.render()
            detail = self.matches[0]["mic_balance"]
            self.assertLess(detail["after_db"], detail["before_db"] - 3)
            self.assertLess(detail["eq_db"][0] * direction, 0)
            for i, x in enumerate(original):
                np.testing.assert_array_equal(self.audio[i], x)
                np.testing.assert_array_equal(out[i][[0, -1]], x[[0, -1]])
                self.assertEqual(len(out[i]), len(x))
                self.assertLess(
                    abs(radio_timbre.level(out[i]) - radio_timbre.level(x)), 0.46
                )
                self.assertEqual(np.argmax(abs(np.fft.rfft(out[i]))), 128 * 6)
                self.assertLess(abs(out[i]).max(), 0.96)
            self.audio.reverse()
            json.dumps(detail)

    def test_no_edit_on_intentional_changes_other_roles_or_uncertain_timing(self):
        for variant in (
            {"boundary": "tahmini"},
            {"name": "Mert"},
            {"scene": 2},
            {"space": "telephone"},
            {"mode": "scene"},
            {"projection": {"kind": "away"}},
            {"_disguise": True},
            {"motion": {"kind": "face_door"}},
            {"_overlap": True},
            {"voice_intent": "fear"},
            {"acting": {"stage": "peak"}},
            {"physical_beat": "run"},
            {"_projected": True},
            {"_intentional": True},
            {"ambient_voice": True},
            {"dialogue_contrast": {"pan": 0.2}},
        ):
            with self.subTest(variant=variant):
                self.rows[1] = {**row(1), **variant}
                self.assertFalse(self.render())
        self.rows[1] = row(1)
        self.matches[0]["estimated"] = True
        self.assertFalse(self.render())

    def test_isolated_hiss_short_takes_and_previously_matched_rows_are_left_alone(self):
        short_event = reading(0)
        short_event[:SR] += reading(15, 1)
        for a, b in (
            (short_event, reading(0)),
            (reading(8, highs_only=True), reading(-8, highs_only=True)),
            (reading(4, 3), reading(-4, 3)),
            (reading(0), reading(0.4)),
            (reading(0), np.zeros(6 * SR)),
        ):
            self.audio = [a, b]
            eq = Mock()
            self.render(eq)
            eq.assert_not_called()

    def test_rejects_both_if_one_filter_fails_or_nothing_improves(self):
        for bad in (
            lambda x, k, g: x,
            lambda x, k, g: np.full_like(x, np.nan),
            lambda x, k, g: np.zeros_like(x),
            lambda x, k, g: x[:-1],
        ):
            out = self.render(bad)
            self.assertNotIn("mic_balance", self.matches[0])
            for i in range(2):
                np.testing.assert_array_equal(out[i], self.audio[i])

    def test_chain_does_not_process_middle_twice(self):
        self.rows.append(row(2))
        self.audio.append(reading(4))
        self.matches.append(hit(2))
        self.render()
        self.assertIn("mic_balance", self.matches[0])
        self.assertNotIn("mic_balance", self.matches[1])

    def test_dialogue_follows_same_speaker_through_a_short_reply(self):
        self.rows.append(row(2))
        self.rows[1]["name"] = "Can"
        for r in self.rows:
            r["mode"] = "scene"
        lines = [{"text": "Biraz sonra gelir misin?"}] * 3
        with patch.object(radio_identity, "encoder", return_value=None):
            report = radio_identity.audit(
                np.concatenate([self.audio[0], reading(0), self.audio[1]]),
                self.rows,
                lines,
            )
        self.assertEqual(report["findings"], [{**hit(), "line": 3}])

    def test_studio_dry_only_and_reports_actual_improvement_before_deesser(self):
        joined = np.concatenate(self.audio)
        stereo = np.repeat(joined[:, None], 2, axis=1)
        old = stereo.copy()
        radio_tone.direct(old, self.rows, {}, dry=False, identity_checks=self.matches)
        self.assertNotIn("mic_balance", self.matches[0])
        gate = Mock()
        gate.process.side_effect = lambda x, r: x
        radio_tone.direct(
            stereo, self.rows, {}, dry=True, deesser=gate, identity_checks=self.matches
        )
        self.assertIn("mic_balance", self.matches[0])
        self.assertEqual(gate.process.call_count, 2)
        self.assertTrue(np.isfinite(stereo).all())
        self.assertLess(
            abs(
                radio_identity.brightness(stereo[: 6 * SR, 0])
                - radio_identity.brightness(stereo[6 * SR :, 0])
            ),
            4,
        )
