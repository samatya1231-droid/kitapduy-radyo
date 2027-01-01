"""Offline checks on the final dialogue clock, including music-only differences."""
import unittest
from unittest.mock import patch

import numpy as np

import radio_score
import radio_story_music as music
from radio_studio import score
from radio_score import SR
from test_story_music import production


class PianoDialogue(unittest.TestCase):
    def render(self, rows, voice, **opts):
        mix, lead, events = score(voice, rows, "dram", "İstasyon", 0, voice_mono=voice[:, 0],
                                  story_music=True, role_motifs=True, **opts)
        start = lead*SR//1000
        mix[start:start+len(voice)] -= voice
        self.assertTrue(np.isfinite(mix).all())
        return mix, events

    def test_both_narration_and_dialogue_have_room(self):
        rows, voice, _ = production(8, seconds=4)
        rows[0]["mode"] = rows[3]["mode"] = "narration"
        with patch.object(music, "_note", wraps=music._note) as instrument:
            track, events = self.render(rows, voice)
        self.assertEqual({c.args[1] for c in instrument.call_args_list}, {"piano"})
        self.assertEqual([e.get("variation") for e in events if e.get("instrument")], ["opening", "final"])
        self.assertGreater(np.std(track[:6*SR]), .0001)
        np.testing.assert_array_equal(track[8*SR:28*SR], 0)

    def test_explicit_final_return_waits_for_the_last_reply(self):
        rows, voice, _ = production(8, seconds=4)
        rows[5]["music_cue"] = "theme_enter"
        for continues in (True, False):
            track, events = self.render(rows, voice, continues=continues)
            entry, = [e for e in events if e.get("instrument")]
            self.assertEqual(entry["cue"], "theme_enter")
            self.assertEqual(entry["variation"], "unresolved" if continues else "final")
            self.assertGreater(entry["start_ms"], 33350)
            np.testing.assert_array_equal(track[:round(33.35*SR)], 0)
            self.assertGreater(np.std(track[-3*SR:]), .0001)
            self.assertLess(abs(track[-1]).max(), .0001)

    def test_no_new_music_when_suppressed_or_individually_scored(self):
        rows, voice, _ = production(6, seconds=4)
        rows[0]["music_cue"] = "cut_to_silence"
        mix, _ = self.render(rows, voice)
        np.testing.assert_array_equal(mix[2*SR:], 0)
        rows[0]["music_cue"] = "none"
        with patch.object(radio_score, "has_music_stems", return_value=True):
            _, events = self.render(rows, voice)
            self.assertFalse(any(e.get("instrument") for e in events))
        _, events = self.render(rows, voice, automatic_score=False)
        self.assertFalse(any(e.get("instrument") for e in events))
