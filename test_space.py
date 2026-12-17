import unittest

import numpy as np

import radio_foley
import radio_motion
import radio_rhythm
import radio_space
from radio_score import SR
from radio_studio import find_speech_valleys, score
from test_motion import play
from test_radio_actions import setup


class RoomTests(unittest.TestCase):
    def test_indoor_return_is_deterministic_and_falls_away(self):
        dry = np.zeros(SR // 2)
        dry[0] = 1
        levels = {}
        for space in (
            "stone_corridor",
            "wood_room",
            "small_cabin",
            "exterior_open",
            "telephone",
            "none",
        ):
            out = np.zeros((SR, 2))
            radio_space.reflect(out, 0, dry, space)
            if space not in radio_space.ROOMS:
                self.assertFalse(out.any())
                continue
            first = round(radio_space.ROOMS[space][0] * SR / 1000)
            self.assertFalse(out[:first].any())
            self.assertGreater(
                np.linalg.norm(out[first : first + 2400]),
                np.linalg.norm(out[first + 2400 :]),
            )
            self.assertLess(np.linalg.norm(out[:, 0]), 0.15)
            levels[space] = np.linalg.norm(out[3000:])
            again = np.zeros_like(out)
            radio_space.reflect(again, 0, dry, space)
            np.testing.assert_array_equal(again, out)
        self.assertGreater(levels["stone_corridor"], levels["wood_room"] * 2)
        self.assertGreater(levels["wood_room"], levels["small_cabin"])

    def test_door_direction_is_local_and_loses_highs(self):
        rows, out, _ = play([{"direction": "Kapının arkasından seslen."}, {}])
        self.assertEqual(rows[0]["motion"]["kind"], "behind_door")
        self.assertNotIn("motion", rows[1])
        a, b = np.split(out.mean(axis=1), 2)

        def balance(y):
            spec = np.abs(np.fft.rfft(y))
            return spec[7700] / spec[440]

        self.assertLess(balance(a), balance(b) * 0.75)
        self.assertNotIn(
            "motion", play([{"text": "Kapının arkasından seslendi."}])[0][0]
        )
        self.assertNotIn(
            "motion", play([{"direction": "Kapının ötesine seslenme."}])[0][0]
        )
        self.assertNotIn(
            "motion", play([{"mode": "narration", "movement": "behind_door"}])[0][0]
        )

    def test_runner_returns_to_original_side_after_checking_door(self):
        rows, audio, _ = play(
            [
                {"name": "A", "before": "knock"},
                {"name": "B", "movement": "to_door"},
                {"name": "B", "movement": "away"},
                {"name": "A", "after": "running"},
            ]
        )
        self.assertLess(rows[1]["motion"]["target"][0], 0)
        self.assertGreater(rows[2]["motion"]["target"][0], 0)
        self.assertEqual(rows[3]["_run_pan"], rows[2]["motion"]["target"][0])
        self.assertTrue(np.isfinite(audio).all())
        mono, x = radio_space.recede(np.ones(SR, np.float32), rows[3]["_run_pan"], 0.66)
        self.assertTrue(np.all(np.diff(x) >= 0))
        self.assertLess(np.std(np.diff(mono)), 0.01)
        self.assertLess(mono[-20], mono[5])

    def test_same_place_holds_position_and_reported_steps_do_not_move_witness(self):
        rows, lines, signal = setup(
            ["Bir dakika.", "Geldim.", "Geri çekildi."], seconds=2, name="A"
        )
        lines[0]["movement"] = "right"
        rows[1]["scene"] = rows[2]["scene"] = 2
        rows[2]["action_frame"] = "reported"
        lines[2]["direction"] = "Uzaklaşarak anlat."
        radio_motion.plan(rows, lines, signal, find_speech_valleys, continuous={2})
        self.assertEqual(rows[0]["motion"]["target"], rows[1]["motion"]["origin"])
        self.assertEqual(rows[1]["motion"]["target"], rows[2]["motion"]["target"])

    def test_outdoor_entry_needs_a_real_surface_and_an_authored_walk(self):
        for txt, cue, space, expected in (
            ("Kaldırımda bekledim.", "footsteps", "exterior_open", True),
            ("Kaldırımda değildim.", "footsteps", "exterior_open", False),
            ("Kaldırımda bekledim.", "none", "exterior_open", False),
            ("Kaldırımda bekledim.", "footsteps", "wood_room", False),
        ):
            rows, _, _ = setup([txt], before=cue, space=space)
            self.assertEqual(rows[0].get("_pavement", False), expected)
        steps = radio_foley.sidewalk(35760, "book", 26)
        self.assertEqual(len(steps), 35760)
        self.assertLess(np.max(abs(steps)), 0.2)
        self.assertGreater(np.std(steps[24000:]), np.std(steps[:10000]))
        np.testing.assert_array_equal(steps, radio_foley.sidewalk(35760, "book", 26))

    def test_wait_before_second_knock_only_in_available_silence(self):
        rows, lines, signal = setup(["Kilitli.", "Aç!"], seconds=3, name="A", group=1)
        rows[0]["end_frame"] = 2 * SR
        rows[1].update(before="knock", group=2, name="B")
        signal[: 2 * SR] = 0.12
        signal[3 * SR :] = -0.09
        base = np.stack([signal] * 2, axis=1)
        meta = {
            "takes": [{"start": 0, "end": 2 * SR}, {"start": 3 * SR, "end": 6 * SR}]
        }
        voiced = signal.copy()
        voiced[2 * SR + 300] = 0.03
        self.assertFalse(radio_rhythm.identify(rows, lines, voiced))
        rows[0]["action_frame"] = "reported"
        self.assertFalse(radio_rhythm.identify(rows, lines, signal))
        rows[0]["action_frame"] = "present"
        extended, updated, gaps = radio_rhythm.arrange(base, rows, lines, meta)
        self.assertEqual(gaps[0].response, "suspense")
        self.assertEqual(len(extended) - len(base), round(0.63 * SR))
        np.testing.assert_array_equal(extended[-3 * SR :], base[-3 * SR :])
        self.assertEqual(rows[1]["start_frame"], updated["takes"][1]["start"])
        radio_space.holds(rows, gaps)
        kind, a, b = rows[1]["_holds"]
        self.assertEqual(kind, "waiting")
        self.assertEqual(b - a, round(0.64 * SR))

    def test_silence_only_attenuates_background(self):
        rows, _, signal = setup(["Birden herkes sustu."], seconds=3)
        rows[0]["_turns"] = [{"kind": "stillness", "at": SR, "choice": "pause"}]
        radio_space.holds(rows, [])
        bed = np.ones((len(signal), 2))
        radio_space.quieten(bed, rows)
        self.assertTrue(0.1 < bed[SR * 3 // 2, 0] < 0.3)
        self.assertEqual(bed[0, 0], 1.0)
        self.assertEqual(bed[-1, 1], 1.0)
        speech = np.full_like(bed, 0.10)
        got, _, events = score(speech, rows, "kapali", "test", 0, signal)
        np.testing.assert_array_equal(got, speech)
        self.assertEqual([e["when"] for e in events], ["quiet"])
