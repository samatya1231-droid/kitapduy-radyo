"""Controlled first sounds through the real studio and MP3 check, without model calls."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import radio_onset as onset
from radio_final import FinalCheck
from radio_quality import final_clips
from radio_studio import audio, export
from test_final import MS, row, stereo, tone


def speech(pad=90, **options):
    turn = row(**options)
    dry = tone()
    dry[:pad*MS] = 0
    dry[-100*MS:] = 0
    return turn, dry


def check(turn, dry, voice, mix, offset=0, edits=()):
    scan = FinalCheck()
    scan.dialogue(voice, [turn], dry, edits)
    programme = np.pad(mix, ((offset*MS, 0), (0, 0)))
    result = scan.finish(programme, [turn], offset, dry)
    json.dumps(result, allow_nan=False)
    return result


class FirstSound(unittest.TestCase):
    def test_quick_start_is_a_source_note_and_not_proof_of_lost_speech(self):
        turn, dry = speech(0)
        voice = stereo(dry)
        result = check(turn, dry, voice, voice*.22, 1357)
        opening, = result["onsets"]
        self.assertEqual((opening["status"], opening["at_ms"]), ("present", 1357))
        self.assertTrue(opening["immediate"])
        self.assertEqual([h["kind"] for h in result["findings"]], ["head"])
        markup = final_clips([turn], {"master": {"LUFS": -16., "dBTP": -2.}, "final_check": result}, {})
        self.assertIn("MP3 ile eşleşti", markup)
        self.assertIn('data-start="907" data-end="3157"', markup)

    def test_verified_preroll_is_checked_from_its_true_position(self):
        turn, dry = speech(78, start_frame=100*MS)
        voice = stereo(dry)
        edits = [{"target": {"line": 1, "start_ms": 0}, "preroll_ms": 22}]
        result = check(turn, dry, voice, voice, 175, edits)
        self.assertEqual(result["onsets"][0]["at_ms"], 253)
        self.assertFalse(result["findings"])
        missing = voice.copy()
        missing[:130*MS] = 0
        result = check(turn, dry, voice, missing, 175, edits)
        self.assertEqual(result["findings"][0]["kind"], "mix_loss")

    def test_early_loss_is_localized_before_or_after_music_and_survives_normalization(self):
        turn, dry = speech(40)
        voice = stereo(dry)
        reduced = voice.copy()
        reduced[40*MS:100*MS] *= .10
        for stem, mix, kind in ((reduced, reduced, "studio_loss"), (voice, reduced, "mix_loss")):
            result = check(turn, dry, stem, mix*.43, offset=1453)
            self.assertEqual(result["onsets"][0]["status"], kind)
            self.assertEqual(result["findings"][0], {"line": 1, "kind": kind, "at_ms": 1493})

    def test_a_different_sound_at_equal_level_does_not_count_as_a_matching_voice(self):
        turn, dry = speech()
        voice = stereo(dry)
        mix = voice.copy()
        mix[90*MS:170*MS] = stereo(tone(1500)[:80*MS])
        result = check(turn, dry, voice, mix)
        self.assertEqual(result["findings"][0]["kind"], "competition")
        # One short impulse on its own must not produce an alert.
        mix[110*MS:] = voice[110*MS:]
        self.assertEqual(check(turn, dry, voice, mix)["findings"], [])

    def test_nearby_cue_ducks_only_in_the_voice_band_and_only_at_the_entrance(self):
        turn, dry = speech()
        voice = stereo(dry)
        refs = onset.collect([turn], dry, voice)
        for layer in ("effects", "music"):
            bus = stereo(tone(880))
            bus[:, 1] *= -.75
            original = bus.copy()
            change, = onset.protect(refs, bus, layer)
            self.assertEqual(change["layer"], layer)
            self.assertTrue(0 < change["cut_db"] <= 3.)
            np.testing.assert_array_equal(bus[:65*MS], original[:65*MS])
            np.testing.assert_array_equal(bus[285*MS:], original[285*MS:])
            target = slice(90*MS, 210*MS)
            np.testing.assert_allclose(bus[target], original[target]*10**(-change["cut_db"]/20), atol=1e-8)
            np.testing.assert_array_equal(voice, stereo(dry))
        for bus in (stereo(tone(5000)), voice*.1, np.zeros_like(voice)):
            original = bus.copy()
            self.assertEqual(onset.protect(refs, bus, "effects"), [])
            np.testing.assert_array_equal(bus, original)

    def test_click_silence_uncertain_boundaries_and_intentional_delivery(self):
        turn, dry = speech(160)
        dry[12*MS] = .25
        voice = stereo(dry)
        self.assertEqual(onset.collect([turn], dry, voice)[1].start, 160*MS)
        for fields in ({"_overlap": True}, {"boundary": "tahmini"}, {"end_frame": 210*MS}):
            self.assertFalse(onset.collect([dict(turn, **fields)], dry, voice))
        self.assertFalse(onset.collect([turn], np.zeros_like(dry), voice))
        for fields in ({"mode": "inner"}, {"space": "telephone"}, {"_intentional": True}, {"_keep_air": True}):
            refs = onset.collect([dict(turn, **fields)], dry, voice)
            self.assertFalse(onset.protect(refs, voice.copy(), "music"))
        absent = check(turn, dry, voice, np.zeros_like(voice))
        self.assertEqual(absent["onsets"][0]["status"], "uncertain")

    def test_encoded_stereo_with_non_grid_offset_and_initial_fricative(self):
        turn, dry = speech(60)
        dry[60*MS:120*MS] = tone(6300)[:60*MS]*.3
        voice = stereo(dry)
        scan = FinalCheck()
        scan.dialogue(voice, [turn], dry)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"onset.mp3"
            export(path, np.pad(voice, ((273*MS, 0), (0, 0))))
            result = scan.finish(audio(path), [turn], 273, dry)
        self.assertEqual(result["onsets"][0]["status"], "present")
        self.assertFalse(result["findings"])
