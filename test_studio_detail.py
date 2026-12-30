"""Editorial listening checks, with no external API calls or episode audio."""
import hashlib
import json
import unittest
from unittest.mock import patch

import numpy as np

import radio_announcer as ann
import radio_diction as diction
import radio_foley as foley
import radio_joint as joint
import radio_rhythm as rhythm
import radio_studio as studio
import radio_timbre as timbre
from radio_score import SR

MS = SR // 1000


def tone(ms, freq=200):
    return .08*np.sin(2*np.pi*freq*np.arange(ms*MS)/SR)


def silence(ms):
    return np.zeros(ms*MS)


class Closing(unittest.TestCase):
    info = dict(intro="KitapDuy Radyo Tiyatrosu sunar.", outro="Son. KitapDuy Radyo Tiyatrosu.")

    def ident(self, gap, freq=200):
        return np.concatenate([silence(240), tone(295, freq), silence(gap), tone(270, 800),
                               silence(225), tone(700, 420), silence(130)])

    def test_reuse_only_brand_and_keep_next_word_and_length(self):
        opening = self.ident(115)
        closing = np.r_[silence(130), tone(650), self.ident(330)]
        old = closing.copy()
        new, report = ann.join_signoff(opening, closing, self.info)
        self.assertEqual(len(new), len(old))
        self.assertEqual(report["kept_ms"], 40)
        np.testing.assert_array_equal(closing, old)
        np.testing.assert_array_equal(new[:850*MS], old[:850*MS])
        k = report["removed_ms"]*MS
        np.testing.assert_array_equal(new[-830*MS-k:-k], old[-830*MS:])
        np.testing.assert_array_equal(opening, self.ident(115))

    def test_skip_short_gap_ambiguous_missing_or_unrelated_words(self):
        pre = np.r_[silence(130), tone(650)]
        for tail in [self.ident(165), self.ident(300, 3400), silence(400),
                     np.r_[self.ident(300), self.ident(350)]]:
            original = np.r_[pre, tail]
            new, report = ann.join_signoff(self.ident(100), original, self.info)
            self.assertIsNone(report)
            self.assertIs(new, original)


class AudibleAction(unittest.TestCase):
    def setUp(self):
        self.row = dict(start_frame=0, end_frame=12*SR, during="steps_wood", scene=1, line=1)

    def test_steps_follow_count_not_paragraph_length(self):
        for word, count in [("Bir", 1), ("Üç", 3)]:
            row = self.row.copy()
            foley.walk_plan(row, dict(text=f"{word} adım attım. Duvardaki resme baktım."))
            start, sound, steps, floor = foley.measured_walk(row, "test", 0, 12*SR)
            self.assertEqual((steps, floor), (count, "wood"))
            self.assertGreaterEqual(start, 0)
            self.assertLess(start+len(sound), 2*SR)
            self.assertGreater(np.max(abs(sound)), .01)

    def test_no_loop_for_denial_report_or_insufficient_time(self):
        for text, opts in [("Bir adım bile atmadım.", {}),
                           ("İki adım attı.", dict(action_frame="reported")),
                           ("Dört adım attım.", dict(end_frame=SR))]:
            row = {**self.row, **opts}
            foley.walk_plan(row, dict(text=text))
            self.assertTrue(row.get("_omit_steps"))

    def test_latch_at_verb_not_last_sentence(self):
        row = dict(self.row, during="door_close", _clock=[(0, 27, 0, SR, 0), (28, 50, SR, 2*SR, 1)])
        foley.scripted_anchor(row, dict(text="Kapıyı arkamızdan kapattı. Eve göz attım."))
        self.assertEqual(row["_during_frame"], round(.94*SR))


class Dialogue(unittest.TestCase):
    def test_attack_requires_both_recordings_and_the_same_actor(self):
        track = np.concatenate([tone(800), tone(800, 700)])
        rows = [dict(name="A", mode="scene", start_frame=i*800*MS, end_frame=(i+1)*800*MS)
                for i in range(2)]
        lines = [dict(text="Durdum."), dict(text="Dur. Bekle.")]
        def note(i):
            clip = track[i*800*MS:(i*800+150)*MS]
            return dict(line=i+1, start_ms=0, end_ms=150, text=lines[i]["text"],
                        hash=hashlib.sha256(np.rint(clip*32768).astype("<i2").tobytes()).hexdigest())
        edit = dict(source=note(0), target=note(1), word="Dur", fade_ms=24, gain=1.)
        with patch("pathlib.Path.read_text", return_value=json.dumps([edit])):
            x = np.column_stack([track, track])
            for i in (0, 1):
                alternate = x.copy()
                alternate[800*i*MS+64] = 0.
                self.assertFalse(diction.reviewed_onsets(alternate, rows, lines))
            rows[1]["name"] = "B"
            self.assertFalse(diction.reviewed_onsets(x, rows, lines))
            rows[1]["name"] = "A"
            self.assertTrue(diction.reviewed_onsets(x, rows, lines))
            np.testing.assert_array_equal(x[810*MS:900*MS, 0], track[10*MS:100*MS])
            np.testing.assert_array_equal(x[950*MS:, 0], track[950*MS:])

    def test_competing_pause_is_advisory_and_requires_unmarked_speech(self):
        signal = np.r_[tone(1200), silence(230), tone(900), silence(680), tone(2100)]
        rows = [dict(name=n, line=i, group=1, boundary="tahmini", start_frame=a, end_frame=b)
                for i,n,a,b in [(1,"A",0,1320*MS), (2,"B",1320*MS,len(signal))]]
        lines = [dict(text="Nerede kaldın sen?")]*2
        self.assertEqual([s["line"] for s in joint.suspect_seams(rows, lines, signal)], [2])
        self.assertEqual(rows[1]["start_frame"], 1320*MS)
        self.assertFalse(list(joint.suspect_seams(rows, lines, signal*0)))
        rows[0]["boundary"] = "ayrı"
        self.assertFalse(list(joint.suspect_seams(rows, lines, signal)))

    def test_answer_space_preserves_speech_and_fast_exchanges(self):
        voice = np.r_[tone(1000), silence(240), tone(1000)]
        base = np.column_stack((voice, voice))
        rows = [dict(name=n, mode="scene", scene=1, group=1, line=i, boundary="ayrı",
                     start_frame=a, end_frame=b)
                for i,n,a,b in [(1,"A",0,SR), (2,"B",1240*MS,len(voice))]]
        for pause, expect in [(240, True), (70, False), (610, False)]:
            lines = [dict(text="Bana neden haber vermedin?", pause_ms=pause),
                     dict(text="Seni o halde görünce ne yapacağımı bilemedim.")]
            gaps = []
            rhythm._consider_answer(base, rows, lines, gaps)
            self.assertEqual(bool(gaps), expect)
            if gaps:
                y = rhythm.shorten(base, gaps)
                self.assertTrue(len(base) < len(y) <= len(base)+180*MS)
                np.testing.assert_array_equal(y[:SR], base[:SR])
                np.testing.assert_array_equal(y[-SR:], base[-SR:])

        rows[1]["group"] = 2
        lines[0]["pause_ms"] = 240
        gaps = []
        rhythm._consider_answer(base, rows, lines, gaps)
        self.assertFalse(gaps)

    def test_listening_notes_cannot_cross_recordings(self):
        dry = np.r_[tone(1400), silence(200), tone(1400)]
        digest = hashlib.sha256(np.rint(dry*32768).astype("<i2").tobytes()).hexdigest()
        for change in [True, False]:
            take = dict(start=0, end=len(dry), count=2)
            row = dict(line=1, start_frame=0, end_frame=len(dry))
            audio = dry.copy()
            if change:
                audio[100] = .4
            notes = dict(test=[dict(line=1, take=1, pcm=digest, cuts_ms=[1500], step=-1.)])
            with patch("pathlib.Path.read_text", return_value=json.dumps(notes)):
                timbre.reviewed_register([row], audio, "test")
                studio.reviewed_turns(dict(takes=[take], script_sha256="test"), audio)
            self.assertEqual("bounds" in take, not change)
            self.assertEqual("_review_shift" in row, not change)
