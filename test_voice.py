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

    def test_repeated_excited_drift_must_include_timbre_and_same_pitch_direction(self):
        lines = [dict(line(), _expressive=True), line("B"), line()]
        for index, (values, expected) in enumerate((
                ([(7.5, 3.56, True), (5.12, 3.13, True)], True),
                ([(7.5, 3.56, True), (-5.12, 3.13, True)], False),
                ([(7.5, 1.5, False), (5.12, 2., False)], False),
                ([(7.5, 3.56, True)], False))):
            retry = Mock(return_value=self.good)
            with patch.object(self.coach, "compare", side_effect=[
                    {self.key: values}, {self.key: [(0., 0., False)]*len(values)}]):
                result = self.coach.select(str(index), self.bad, lines, retry)
            self.assertEqual(retry.called, expected)
            self.assertEqual(result, self.good if expected else self.bad)

    def test_confirmed_joint_drift_keeps_the_same_pair(self):
        lines = [line(), line("B"), line()]
        gap = bytes(SR // 2)
        pcm = gap.join([self.bad, self.good, self.bad])
        replacement = gap.join([self.good] * 3)
        with patch.object(pilot, "speak_dialogue", return_value=replacement) as speak, patch.object(pilot, "verify"):
            self.assertEqual(pilot.choose_take(self.coach, "01", pcm, lines, {"A":"Orus", "B":"Charon"},
                                               "test", "qa", True), replacement)
            self.assertEqual([s["speaker"] for s in speak.call_args.args[0]], ["A", "B", "A"])

    def test_disguised_actor_does_not_spend_a_voice_retake(self):
        lines = [dict(line(), direction="Yaşlı adam kılığında sesini gizle."), line("B"), line()]
        retry = Mock()
        with patch.object(self.coach, "compare", return_value={self.key: [(6., 5., True)]*2}):
            self.assertEqual(self.coach.select("01", self.bad, lines, retry), self.bad)
        retry.assert_not_called()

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
        w = np.frombuffer(voice(155), "<i2").astype(float) / 32768
        m = {**self.ref, "pitch": 155, "level": -20}
        corrected, applied = match(w, m, self.ref)
        self.assertEqual(w.shape, corrected.shape)
        self.assertTrue(np.isfinite(corrected).all())
        self.assertAlmostEqual(np.mean(w * w), np.mean(corrected * corrected))
        self.assertTrue(-1.35 <= applied["semitones"] < -0.5)

        # `tahmini` skips PSOLA pitch correction (`correction` absent), while STILL receiving
        # scene perspective EQ, stereo placement, and room early reflections!
        pad_tail = np.zeros(SR // 5, dtype=float)
        stereo = np.stack([np.r_[w, pad_tail], np.r_[w, pad_tail]], 1)
        prev = stereo.copy()
        tahmini_row = dict(
            name="Deniz",
            mode="scene",
            ambience="room",
            boundary="tahmini",
            start_frame=0,
            end_frame=len(w),
            measure=m,
        )
        direct(stereo, [tahmini_row], {self.key: self.ref})
        self.assertNotIn("correction", tahmini_row)
        self.assertFalse(np.array_equal(stereo, prev))
        # Early reflections extend into the silent tail after `len(w)` and L != R (stereo width).
        self.assertGreater(float(np.max(np.abs(stereo[len(w) : len(w) + round(0.04 * SR)]))), 1e-4)
        self.assertGreater(float(np.max(np.abs(stereo[: len(w), 0] - stereo[: len(w), 1]))), 1e-4)

    def test_parselmouth_importerror_fallback(self):
        import sys
        import radio_tone

        w = np.frombuffer(voice(155), "<i2").astype(float) / 32768
        m = {**self.ref, "pitch": 155, "level": -20}
        radio_tone._PARSELMOUTH_WARNED = False
        with patch.dict(sys.modules, {"parselmouth": None, "parselmouth.praat": None}):
            self.assertIsNone(radio_tone.shift_pitch(w, -1.0))
            corrected, applied = match(w, m, self.ref)
            self.assertEqual(applied["semitones"], 0.0)
            self.assertEqual(corrected.shape, w.shape)
            self.assertTrue(np.isfinite(corrected).all())

    def test_narration_vs_scene_acoustic_separation_spaces_and_no_bleed(self):
        from radio_tone import SPACE_TAPS, resolve_space, shape_perspective

        # Multi-band test signal spanning sub-bass (45 Hz), proximity (150 Hz), presence (2800 Hz), air (9500 Hz).
        t = np.arange(SR * 2, dtype=np.float64) / SR
        broad = (
            0.20 * np.sin(2 * np.pi * 45 * t)
            + 0.25 * np.sin(2 * np.pi * 150 * t)
            + 0.20 * np.sin(2 * np.pi * 2800 * t)
            + 0.15 * np.sin(2 * np.pi * 9500 * t)
        )
        narr_eq = shape_perspective(broad, "narration")
        inner_eq = shape_perspective(broad, "inner")
        scene_eq = shape_perspective(broad, "scene", "wood_room")
        phone_eq = shape_perspective(broad, "scene", "telephone")
        np.testing.assert_allclose(narr_eq, inner_eq)

        def band_db(sig, target_hz):
            spec = np.abs(np.fft.rfft(sig)) / len(sig)
            freqs = np.fft.rfftfreq(len(sig), 1.0 / SR)
            idx = int(np.argmin(np.abs(freqs - target_hz)))
            return 20.0 * np.log10(float(spec[idx]) + 1e-12)

        # Narration: 75 Hz HPF (NO boost below 75 Hz -> 45 Hz attenuated >10 dB), warmer at 150 Hz vs 2800 Hz, +air at 9.5 kHz.
        self.assertLess(band_db(narr_eq, 45) - band_db(broad, 45), -10.0)
        self.assertGreater(band_db(narr_eq, 150) - band_db(broad, 150), 1.3)
        self.assertGreater(band_db(narr_eq, 9500) - band_db(broad, 9500), 0.7)

        # Scene: 120 Hz HPF pulls off close-mic (150 Hz much leaner than narration; 2800 Hz presence boosted >+1.1 dB).
        narr_warmth = (band_db(narr_eq, 150) - band_db(narr_eq, 2800)) - (
            band_db(scene_eq, 150) - band_db(scene_eq, 2800)
        )
        self.assertGreater(narr_warmth, 3.8)
        self.assertGreater(band_db(scene_eq, 2800) - band_db(broad, 2800), 1.1)

        # Telephone: 320-3300 Hz bandpass cuts both 150 Hz and 9500 Hz deeply.
        self.assertLess(band_db(phone_eq, 150) - band_db(broad, 150), -14.0)
        self.assertLess(band_db(phone_eq, 9500) - band_db(broad, 9500), -25.0)

        # Ambience -> space fallback mapping and all 5 distinct space profiles.
        self.assertEqual(resolve_space({"mode": "scene", "ambience": "room"}), "wood_room")
        self.assertEqual(resolve_space({"mode": "scene", "ambience": "station"}), "stone_corridor")
        self.assertEqual(resolve_space({"mode": "scene", "ambience": "rain"}), "exterior_open")
        self.assertEqual(resolve_space({"mode": "scene", "ambience": "harbor"}), "harbor_open")
        self.assertEqual(resolve_space({"mode": "narration", "space": "stone_corridor"}), "none")
        self.assertTrue(
            {"wood_room", "stone_corridor", "exterior_open", "harbor_open", "small_cabin", "telephone"}
            <= set(SPACE_TAPS)
        )

        # Compare `narration` (0% reflections, center pan) vs `ayrı` and `tahmini` `scene` lines + zero input bleed!
        burst = np.zeros(SR, dtype=np.float64)
        burst[: SR // 2] = broad[: SR // 2]
        # Narration row: 0% reflection tail in [SR//2 .. SR], L == R exactly.
        st_narr = np.stack([burst, burst], axis=1)
        direct(
            st_narr,
            [{"name": "Watson", "mode": "narration", "boundary": "tek", "start_frame": 0, "end_frame": SR // 2, "measure": None}],
            {},
        )
        np.testing.assert_allclose(st_narr[:, 0], st_narr[:, 1], atol=1e-12)
        self.assertEqual(float(np.max(np.abs(st_narr[SR // 2 :]))), 0.0)

        # Both `ayrı` and `tahmini` scene rows get distinct room reflections, and row 1's reflection tail
        # does NOT corrupt row 2's input signal before row 2 is processed!
        tail_energies = {}
        for space in ("wood_room", "stone_corridor", "exterior_open", "harbor_open", "small_cabin"):
            for boundary in ("ayrı", "tahmini"):
                st_scene = np.stack([burst, burst], axis=1)
                direct(
                    st_scene,
                    [
                        {
                            "name": "Holmes",
                            "mode": "scene",
                            "space": space,
                            "boundary": boundary,
                            "start_frame": 0,
                            "end_frame": SR // 2,
                            "measure": None,
                        }
                    ],
                    {},
                )
                tail_e = float(np.mean(st_scene[SR // 2 : SR // 2 + round(0.10 * SR)] ** 2))
                self.assertGreater(tail_e, 1e-8, (space, boundary))
                tail_energies[(space, boundary)] = tail_e
        self.assertGreater(tail_energies[("stone_corridor", "ayrı")], tail_energies[("exterior_open", "ayrı")] * 2.0)

        # Verify zero reflection bleed into adjacent row 2's read input (compare row 2 after silent row 1 vs loud row 1).
        seg2 = broad[: SR // 2]
        st_adjacent = np.zeros((SR + SR // 4, 2), dtype=np.float64)
        st_adjacent[: SR // 2] = np.stack([seg2, seg2], axis=1)  # Loud row 1 immediately touching row 2!
        st_adjacent[SR // 2 : SR] = np.stack([seg2, seg2], axis=1)
        st_isolated = np.zeros((SR + SR // 4, 2), dtype=np.float64)
        st_isolated[SR // 2 : SR] = np.stack([seg2, seg2], axis=1)
        rows_pair = [
            {"name": "Holmes", "mode": "scene", "space": "stone_corridor", "boundary": "ayrı", "start_frame": 0, "end_frame": SR // 2, "measure": None},
            {"name": "Watson", "mode": "narration", "boundary": "tek", "start_frame": SR // 2, "end_frame": SR, "measure": None},
        ]
        direct(st_adjacent, copy.deepcopy(rows_pair), {})
        direct(st_isolated, [copy.deepcopy(rows_pair[1])], {})
        # Past row 1's max 92 ms stone_corridor tap (at SR//2 + 0.12s .. SR), row 2 is bit-identical (zero re-reflected bleed!).
        check_start = SR // 2 + round(0.12 * SR)
        np.testing.assert_allclose(st_adjacent[check_start:SR], st_isolated[check_start:SR], atol=1e-10)


class MusicTests(unittest.TestCase):
    def test_long_exchange_has_no_empty_interval_between_themes(self):
        windows = [(0, 21, "intro"), (34.67, 9.5, "bridge"), (97.81, 17, "outro")]
        intervals = [(a, a + d) for a, d, *_ in windows + list(underscoring(windows, "seri"))]
        end = 0
        for a, b in sorted(intervals):
            self.assertLessEqual(a, end)
            end = max(end, b)
        self.assertAlmostEqual(end, 114.81)

    def test_no_music_is_still_available(self):
        source = np.ones((SR, 2), np.float32) * 0.03
        audio, offset, events = score(source, [], "kapali", "seri", 0)
        self.assertEqual((offset, events), (0, []))
        np.testing.assert_array_equal(audio, source)

    def test_lookahead_pause_swell_and_voice_pocket_midband_attenuation(self):
        from radio_studio import _apply_voice_pocket, speech_duck_envelope

        sig = np.zeros(SR * 11, dtype=np.float32)
        t2 = np.arange(SR * 2, dtype=np.float32) / SR
        # Line 1 (narration): 1.20s .. 3.20s
        sig[round(1.20 * SR) : round(3.20 * SR)] = 0.12 * np.sin(2 * np.pi * 135 * t2)
        # Micro-pause 340 ms (< 580 ms) -> Line 2 (narration): 3.54s .. 5.54s
        sig[round(3.54 * SR) : round(5.54 * SR)] = 0.12 * np.sin(2 * np.pi * 135 * t2)
        # Dramatic pause 640 ms (>= 600 ms) -> Line 3 (scene): 6.18s .. 8.18s
        sig[round(6.18 * SR) : round(8.18 * SR)] = 0.12 * np.sin(2 * np.pi * 155 * t2)
        # Dramatic scene pause 900 ms -> Line 4 (scene): 9.08s .. 10.28s
        t_short = np.arange(round(1.20 * SR), dtype=np.float32) / SR
        sig[round(9.08 * SR) : round(10.28 * SR)] = 0.12 * np.sin(2 * np.pi * 155 * t_short)

        rows = [
            {"start_ms": 1200, "end_ms": 3200, "mode": "narration"},
            {"start_ms": 3540, "end_ms": 5540, "mode": "narration"},
            {"start_ms": 6180, "end_ms": 8180, "mode": "scene"},
            {"start_ms": 9080, "end_ms": 10280, "mode": "scene"},
        ]
        env, pocket = speech_duck_envelope(sig, rows, lead_s=0.0, sr=SR)
        env_db = 20.0 * np.log10(np.maximum(1e-8, env))

        # 1. Lookahead: ducking MUST start ~120 ms BEFORE speech onset at 1.20s!
        pre_far_db = float(env_db[round(0.95 * SR)])  # 250 ms before speech
        pre_near_db = float(env_db[round(1.14 * SR)])  # 60 ms BEFORE speech onset
        at_onset_db = float(env_db[round(1.20 * SR)])  # exact speech onset
        self.assertLess(pre_near_db, pre_far_db - 4.0)
        self.assertLess(at_onset_db, -14.8)

        # 2. Active duck targets: -15.5 dB under narration, -18.0 dB under scene dialogue.
        narr_active_db = float(np.median(env_db[round(1.80 * SR) : round(2.80 * SR)]))
        scene_active_db = float(np.median(env_db[round(6.80 * SR) : round(7.80 * SR)]))
        self.assertAlmostEqual(narr_active_db, -15.5, delta=0.25)
        self.assertAlmostEqual(scene_active_db, -18.0, delta=0.25)

        # 3. Micro-gap (340 ms < 580 ms): held smooth, zero pumping (< 0.4 dB variation).
        micro_gap_peak = float(np.max(env_db[round(3.20 * SR) : round(3.54 * SR)]))
        self.assertLess(micro_gap_peak - narr_active_db, 0.4)

        # 4. Dramatic pauses (>= 600 ms): smoothly swell +6..+8 dB and duck back before next onset!
        swell_640 = float(np.max(env_db[round(5.54 * SR) : round(6.18 * SR)])) - narr_active_db
        swell_900 = float(np.max(env_db[round(8.18 * SR) : round(9.08 * SR)])) - scene_active_db
        self.assertTrue(6.0 <= swell_640 <= 8.0, f"640ms swell was {swell_640:.2f} dB")
        self.assertTrue(6.0 <= swell_900 <= 8.0, f"900ms swell was {swell_900:.2f} dB")
        self.assertLess(float(env_db[round(9.08 * SR)]), -17.0)  # already ducked again AT next onset!

        # 5. Voice-pocket mid-band attenuation (300-3200 Hz, -3.5 dB while speech is active).
        tm = np.arange(SR * 2, dtype=np.float32) / SR
        test_music = np.stack(
            [
                np.sin(2 * np.pi * 90 * tm) + np.sin(2 * np.pi * 1200 * tm) + np.sin(2 * np.pi * 6500 * tm),
            ]
            * 2,
            axis=1,
        ).astype(np.float32)
        pocketed = _apply_voice_pocket(test_music, np.ones(len(tm), dtype=np.float32), dip_db=-3.5)
        mid_slice = slice(SR // 4, SR + SR // 2)
        spec_orig = np.abs(np.fft.rfft(test_music[mid_slice, 0]))
        spec_pock = np.abs(np.fft.rfft(pocketed[mid_slice, 0]))
        freqs = np.fft.rfftfreq(len(test_music[mid_slice, 0]), 1.0 / SR)
        idx_90 = int(np.argmin(np.abs(freqs - 90.0)))
        idx_1200 = int(np.argmin(np.abs(freqs - 1200.0)))
        idx_6500 = int(np.argmin(np.abs(freqs - 6500.0)))
        self.assertAlmostEqual(float(20 * np.log10(spec_pock[idx_1200] / spec_orig[idx_1200])), -3.5, delta=0.35)
        self.assertAlmostEqual(float(20 * np.log10(spec_pock[idx_90] / spec_orig[idx_90])), 0.0, delta=0.25)
        self.assertAlmostEqual(float(20 * np.log10(spec_pock[idx_6500] / spec_orig[idx_6500])), 0.0, delta=0.25)
