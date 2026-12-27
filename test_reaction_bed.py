"""Retimed dialogue, ambience and music only. No external services or music assets."""

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import radio_cinema as cinema
import radio_listener
import radio_player
import radio_quality
import radio_rhythm
import radio_studio
import scene_rehearsal
from radio_rhythm import MS, SR
from test_admission_pause import scene
from test_personal import dialogue


def arranged(data):
    script, lines, rows, audio, meta = data
    stereo, _, _ = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
    for row in rows:
        row.update(music_mode="drone", radio_start_ms=row["start_ms"]+1350,
                   radio_end_ms=row["end_ms"]+1350)
    return rows, stereo


def plan(rows, stereo, **kwargs):
    moments = []
    cinema.reactions(rows, stereo, moments, **kwargs)
    return moments


def bed(theme, series, kind, duration_s, variation=0):
    return np.full((round(duration_s*SR), 2), .025, np.float32)


class ReactionBedTests(unittest.TestCase):
    def test_reply_follows_the_edited_take_without_touching_a_sample(self):
        rows, stereo = arranged(dialogue())
        saved = stereo.copy()
        beat, = plan(rows, stereo)
        self.assertEqual(beat.reason, "hurt_close")
        info = rows[1]["listening"]
        self.assertEqual(info["added_ms"], 145)
        self.assertAlmostEqual((beat.reply-beat.focus)/MS, info["recorded_gap_ms"]+145, delta=6)
        self.assertFalse(list(cinema.markers([beat], 0)))
        np.testing.assert_array_equal(stereo, saved)
        script, _ = scene_rehearsal.prepare("bos-sandalye")
        self.assertEqual(script["reaction_bed_style"], radio_listener.REACTION_STYLE)

    def test_ambient_and_music_lifts_cancel_without_stereo_shift_or_new_sound(self):
        rows, stereo = arranged(dialogue(gap=720))
        beat, = plan(rows, stereo)
        lead = 1350*MS
        a, b = lead+beat.focus, lead+beat.reply
        voice = np.pad(stereo[:, 0], (lead, SR))
        duck, _ = radio_studio.speech_duck_envelope(voice, rows, lead_s=1.35)
        baseline = 10**(-18/20)
        self.assertGreater(duck[a:b].max(), 1.5*baseline)
        music = np.ones((len(voice), 2), np.float32)
        music[:, 1] *= -.5
        music[a+30*MS:a+80*MS] = 0
        original = music.copy()
        cinema.shape(music, [beat], lead=lead, music=True, duck=duck)
        np.testing.assert_array_equal(music[:lead+beat.start], original[:lead+beat.start])
        np.testing.assert_array_equal(music[lead+beat.end:], original[lead+beat.end:])
        np.testing.assert_array_equal(music[:, 1], -.5*music[:, 0])
        np.testing.assert_array_equal(music[original == 0], 0)
        final = music[:, 0]*duck
        self.assertAlmostEqual(final[a:b].max()/baseline, 10**(-6/20), places=5)
        self.assertGreater(final[lead+beat.release], final[a:b].max())
        self.assertLess(final[lead+beat.release], baseline)
        room = np.ones(len(stereo), np.float32)
        cinema.shape(room, [beat], duck=room.copy())
        self.assertAlmostEqual(room[beat.focus], 10**((-3.8-3.5)/20), places=5)
        self.assertGreater(room.min(), 0.)
        self.assertLess(np.max(np.abs(np.diff(room))), .001)
        self.assertTrue(np.all(np.diff(room[beat.release:]) >= 0.))
        event, = cinema.markers([beat], lead)
        self.assertEqual(event["layers"], ["music", "ambience"])
        self.assertEqual(event["reply_ms"], round(b/MS))
        self.assertLess(event["reply_ms"], event["release_ms"])
        self.assertIn("Cevaba yer açan sessizlik", next(radio_quality.cinema_clips(rows, [event], {})))

    def test_no_guessing_across_words_channels_cuts_or_other_staging(self):
        rows, stereo = arranged(dialogue(gap=450))
        for change in ({"scene": 2}, {"space": "telephone"}, {"name": rows[0]["name"]},
                       {"mode": "inner"}, {"_overlap": True}, {"action_frame": "reported"},
                       {"_holds": ("waiting", 0, SR)}, {"_turns": [{"kind": "clue"}]},
                       {"_intentional": True}, {"during": "paper"}, {"before": "knock"},
                       {"music_cue": "sting_reveal"}, {"listening": {"from_line": 0, "kind": "receive"}},
                       {"_word_frames": [[0, 400*MS]]}, {"group": 1, "boundary": "tahmini"}):
            with self.subTest(change=change):
                self.assertFalse(plan([rows[0], dict(rows[1], **change)], stereo))
        cut = dict(rows[0], line=0, music_cue="cut_to_silence")
        self.assertFalse(plan([cut, *rows], stereo))
        occupied = [cinema.Moment(1, "anticipation", 0, SR//2, SR, True)]
        cinema.reactions(rows, stereo, occupied)
        self.assertEqual(len(occupied), 1)
        split = (rows[0]["end_frame"]+rows[1]["start_frame"])//2
        stereo[split-30*MS:split+30*MS, 1] = .04
        self.assertFalse(plan(rows, stereo))

    def test_selective_and_spaced_not_every_question_or_every_turn(self):
        rows, stereo = arranged(dialogue(gap=400))
        for kind in ("moved", "support", "reassure", "news_calm", "consider", "hurt_firm", None):
            rows[1]["listening"]["kind"] = kind
            self.assertFalse(plan(rows, stereo))
        for kind in ("receive", "disbelief", "quiet_reveal", "news_startle"):
            rows[1]["listening"]["kind"] = kind
            self.assertEqual(plan(rows, stereo)[0].reason, kind)
        second = deepcopy(rows)
        for row in second:
            row.update(line=row["line"]+2, start_frame=row["start_frame"]+len(stereo),
                       end_frame=row["end_frame"]+len(stereo))
        second[1]["listening"]["from_line"] = 3
        twice = np.vstack((stereo, stereo))
        self.assertEqual(len(plan(rows+second, twice)), 1)

    def test_bounded_recovery_after_short_reply_and_inside_a_monologue(self):
        rows, stereo = arranged(dialogue(gap=400))
        after = dict(rows[0], line=3, start_frame=3200*MS, end_frame=4*SR)
        more = np.pad(stereo, ((0, 8*SR), (0, 0)))
        beat, = plan([*rows, after], more)
        self.assertEqual(beat.release, rows[1]["end_frame"])
        self.assertEqual(beat.end, beat.release+900*MS)
        after.update(scene=2)
        beat, = plan([*rows, after], more)
        self.assertLessEqual(beat.end, rows[1]["end_frame"])
        rows[1]["end_frame"] = len(more)
        more[len(stereo):] = .1
        beat, = plan(rows, more)
        self.assertLessEqual(beat.end-beat.reply, 3200*MS)

    def test_muted_music_keeps_only_a_real_room_and_its_marker(self):
        rows, stereo = arranged(dialogue(gap=450))
        for row in rows:
            row["music_mode"] = "none"
        moments = plan(rows, stereo)
        quiet = np.zeros(len(stereo))
        bus = np.ones_like(stereo)
        cinema.shape(bus, moments, music=True)
        cinema.shape(quiet, moments)
        np.testing.assert_array_equal(bus, 1.)
        self.assertFalse(list(cinema.markers(moments, 0)))
        cinema.shape(np.ones_like(quiet), moments)
        _, offset, events = radio_studio.score(stereo, rows, "kapali", "Test", 0,
                                               voice_mono=stereo[:, 0], moments=moments)
        self.assertEqual(offset, 0)
        marker, = [e for e in events if e.get("when") == "cinema"]
        self.assertEqual(marker["layers"], ["ambience"])

    def test_grave_admission_uses_one_fade_and_only_one_timeline_marker(self):
        data = scene(gap=760)
        rows, stereo = arranged(data)
        moments = plan(rows, stereo)
        beat, = moments
        self.assertEqual((beat.focus, beat.reply), rows[1]["_admission_window"])
        with (patch.object(radio_studio, "motif", bed), patch.object(radio_studio, "_render_mode_bed", bed)):
            _, offset, events = radio_studio.score(stereo, rows, "dram", "Test", 0,
                                                   voice_mono=stereo[:, 0], moments=moments)
        self.assertNotIn("after_admission", [e.get("cue") for e in events])
        marker, = [e for e in events if e.get("when") == "cinema"]
        self.assertEqual(marker["layers"], ["music"])
        self.assertEqual(marker["focus_ms"], offset+round(beat.focus/MS))
        rows[0]["radio_end_ms"] = marker["focus_ms"]
        rows[1]["radio_start_ms"] = marker["reply_ms"]
        with TemporaryDirectory() as folder:
            radio_player.player(Path(folder), dict(data[0], title="Test"), rows, {}, offset, events=events)
            page = (Path(folder)/"dinle.html").read_text(encoding="utf8")
        self.assertEqual(page.count("tl-item tl-dip"), 1)
        self.assertNotIn("tl-item tl-swell", page)
