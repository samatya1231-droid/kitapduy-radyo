"""Offline musical identity tests with real orchestral notes and isolated dialogue."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import radio_cinema
import radio_dynamics
import radio_genre
import radio_quality
import radio_score
import radio_story_music as music
import radio_studio
from radio_score import SR
from test_radio_actions import setup


def production(count=4, seconds=8, *, lead=0):
    rows, _, voice = setup(["Buradayım."]*count, seconds=seconds, space="wood_room",
                           boundary="tek", name="Elif", music_mode="theme")
    for i, row in enumerate(rows):
        row.update(group=i+1, name=("Elif", "Kerem")[i%2])
    t = np.arange(len(voice)+lead)/SR
    mono = (.055*np.sin(2*np.pi*195*t)).astype(np.float32)
    return rows, np.column_stack((mono, mono)), np.ones(len(t), np.float32)


def render(rows, bed, gate, *, series="kadrolar/birinci.json", lead=0, events=(), moments=(),
           genre="dram", continues=False, presenter=False):
    result = bed.copy()
    events = list(events)
    music.arrange(result, rows, series, genre, lead, gate, events, moments,
                  continues=continues, presenter=presenter)
    return result, [e for e in events if e.get("cue") == "story_motif"]


class StoryScore(unittest.TestCase):
    def test_one_book_one_call_even_when_a_new_speaker_opens_the_next_episode(self):
        rows, bed, gate = production()
        a, ea = render(rows, bed, gate, continues=True)
        b, eb = render(rows, bed, gate, continues=False)
        np.testing.assert_array_equal(a[:8*SR], b[:8*SR])
        self.assertEqual([e["variation"] for e in ea], ["opening", "unresolved"])
        self.assertEqual([e["variation"] for e in eb], ["opening", "final"])
        self.assertGreater(np.std(a[-5*SR:]-b[-5*SR:]), .001)
        self.assertEqual(len({e["theme_id"] for e in ea+eb}), 1)
        rows[0]["name"] = "Meryem"
        rows[0]["score_theme"] = "korku"
        c, ec = render(rows, bed, gate)
        self.assertEqual(ea[0]["theme_id"], ec[0]["theme_id"])
        self.assertEqual(ec[0]["colour"], "danger")
        self.assertFalse(np.array_equal(a[:5*SR], c[:5*SR]))

    def test_different_books_same_genre_different_music_repeatable_mono(self):
        rows, bed, gate = production(1)
        baseline, marks = render(rows, bed, gate)
        again, events = render(rows, bed, gate)
        self.assertEqual(marks, events)
        np.testing.assert_array_equal(again, baseline)
        different, events = render(rows, bed, gate, series="kadrolar/diger.json")
        self.assertNotEqual(marks[0]["theme_id"], events[0]["theme_id"])
        self.assertGreater(np.std((baseline-different).mean(axis=1)), .01)
        self.assertLess(np.std(baseline), 1.13*np.std(bed))
        self.assertTrue(np.isfinite(baseline).all())

    def test_instruments_and_all_genres(self):
        bank = radio_score._decode_stem_file(music.BANK)[:, 0].reshape(15, 4*SR)
        self.assertTrue(np.all(np.std(bank, axis=1) > .003))
        self.assertEqual(set(music.COLOUR), set(radio_genre.DIRECTIONS))
        for genre, colour in music.COLOUR.items():
            theme = music.identity("a/kitap", genre)
            self.assertEqual(len(theme.notes), 5)
            clip = music.phrase(bank, theme, colour, 5*SR, actor="Ece")
            self.assertTrue(np.isfinite(clip).all())
            self.assertLess(float(abs(clip).max()), 1.)
            self.assertAlmostEqual(np.std(clip), radio_score.TARGET_RMS, places=4)
            self.assertGreater(np.std(clip.mean(axis=1)), .9*np.std(clip))
            self.assertLess(np.max(np.abs(clip[[0,-1]])), .0002)

    def test_emotional_turns_keep_identity_without_announcing_a_secret(self):
        rows, bed, gate = production(9)
        rows[1]["acting"] = dict(emotion="fear", stage="held")
        self.assertEqual(music._colour(rows[1], "dram"), "intimate")
        rows[2].update(_tone="inquiry")
        rows[4].update(acting=dict(emotion="fear", stage="rise"))
        rows[6].update(acting=dict(emotion="relief", stage="release"))
        _, marks = render(rows, bed, gate)
        self.assertEqual([e["variation"] for e in marks], ["opening","question","danger","relief","final"])
        self.assertEqual(len({e["theme_id"] for e in marks}), 1)
        for before, after in zip(marks, marks[1:]):
            self.assertGreaterEqual(after["start_ms"]-before["end_ms"], 5000)

    def test_cuts_user_music_and_voice_protection(self):
        for values in (dict(music_mode="none"), dict(music_cue="sting_reveal"), dict(_holds=True),
                       dict(music_cue="cut_to_silence"), dict(_overlap=True), dict(reply_alignment="uncertain"),
                       dict(space="telephone"), dict(response="admit")):
            rows, bed, gate = production(1)
            rows[0].update(values)
            result, marks = render(rows, bed, gate)
            self.assertFalse(marks)
            np.testing.assert_array_equal(bed, result)
        rows, bed, gate = production(1)
        for kw in (dict(moments=[radio_cinema.Moment(1, "turn", 3*SR, 4*SR, 5*SR, True)]),
                   dict(events=[dict(when="music", cue="sting_reveal", start_ms=3000, end_ms=4500)])):
            self.assertFalse(render(rows, bed, gate, **kw)[1])
        self.assertFalse(render(rows, bed, gate, genre="kapali")[1])
        self.assertFalse(render(rows, bed*0, gate)[1])
        gate[4*SR:5*SR] = 0
        self.assertFalse(render(rows, bed, gate)[1])

    def test_never_play_across_a_forced_cut_or_a_composed_rest(self):
        rows, bed, gate = production(6)
        rows[1]["music_cue"] = "cut_to_silence"
        rows[4]["music_cue"] = "theme_enter"
        out, marks = render(rows, bed, gate)
        self.assertEqual(len(marks), 2)
        np.testing.assert_array_equal(out[8*SR:40*SR], bed[8*SR:40*SR])
        rows, bed, gate = production(5)
        bed[2*SR:13*SR] = 0
        result, marks = render(rows, bed, gate)
        self.assertGreaterEqual(marks[0]["start_ms"], 13000)
        self.assertFalse(result[2*SR:13*SR].any())

    def test_presenter_and_manual_stems_are_untouched(self):
        rows, bed, gate = production(4, lead=4*SR)
        rows[-1]["end_frame"] -= 2*SR
        mix, events = render(rows, bed, gate, lead=4*SR, presenter=True)
        self.assertTrue(events)
        np.testing.assert_array_equal(mix[:4*SR], bed[:4*SR])
        np.testing.assert_array_equal(mix[-2*SR:], bed[-2*SR:])
        with tempfile.TemporaryDirectory() as d, patch.object(radio_score, "MUSIC_DIR", Path(d)):
            (Path(d)/"dram").mkdir()
            (Path(d)/"dram"/"theme.wav").touch()
            self.assertFalse(render(rows, bed, gate)[1])
        with patch.object(music, "BANK", Path("missing-bank.flac")):
            self.assertFalse(render(rows, bed, gate)[1])

    def test_acting_and_role_do_not_stack_competing_tunes(self):
        rows, bed, gate = production(2)
        for r in rows:
            r.update(name="Elif")
        out, events = render(rows, bed, gate)
        self.assertTrue(events)
        self.assertTrue(radio_dynamics.reserved(events, 0, 2*SR))
        self.assertFalse(radio_dynamics.reserved(events, 0, 2*SR, allow_story=True))
        radio_dynamics.role_music(out, rows, "Oyun", "dram", 0, gate, events, ())
        self.assertFalse(any(e["cue"] == "role_motif" for e in events))
        quiet = out.copy()
        radio_dynamics.leave_room_for_listener(quiet, events+[dict(when="silent_action", start_ms=900, end_ms=1400)])
        self.assertLess(np.std(quiet[SR:SR+300]), np.std(out[SR:SR+300]))

    def test_studio_version_and_report_use_final_clock(self):
        rows, voice, _ = production(1)
        rows[0]["name"] = "<Elif>"
        with patch.object(radio_studio, "_render_mode_bed", return_value=np.full((13*SR,2), .05, np.float32)):
            def run(active):
                return radio_studio.score(voice, rows, "dram", "Eser", 0,
                                          voice_mono=voice[:,0], story_music=active)
            before, lead, old = run(False)
            after, same, events = run(True)
        self.assertEqual(lead, same)
        self.assertFalse(any(e.get("cue") == "story_motif" for e in old))
        self.assertGreater(np.std(before-after), .001)
        marks = [e for e in events if e.get("cue") == "story_motif"]
        self.assertEqual(len(marks), 1)
        rows[0]["radio_end_ms"] = 8000+lead
        page = "".join(radio_quality.music_clips(rows, marks))
        self.assertIn("Temayı dinle", page)
        self.assertIn("&lt;Elif&gt;", page)
        self.assertNotIn("<Elif>", page)
