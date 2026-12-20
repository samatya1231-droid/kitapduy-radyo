"""Regression tests for listening, dialogue timing and post-distance levels."""

from copy import deepcopy
import unittest

import numpy as np

import radio_breath
import radio_emotion
import radio_listener as listener
import radio_phrasing
import radio_quality
import radio_reply_mix as mix
import radio_rhythm
from radio_score import SR
from radio_rhythm import MS
from test_emotion import turn
from test_impulse import booth, play
from test_radio_actions import setup


def script(*lines):
    result = play(*lines)
    result["listening_style"] = listener.STYLE
    listener.prepare(result)
    return result


def sample(*, inside=False, delta=5., gap=160):
    lines = [turn("A", text="Sen kime sorardın?", pause_ms=150),
             turn("B", "Cevabın kolaylığına şaşır.", "Onu en iyi tanıyana, elbette.")]
    data = script(*lines)
    rows, _, sig = setup([t["text"] for t in lines], seconds=3, boundary="tek", space="wood_room")
    for i, row in enumerate(rows):
        row.update(group=i+1, name=lines[i]["character"])
    sig[:] = .10*np.sin(2*np.pi*215*np.arange(len(sig))/SR)
    sig[3*SR:] *= 10**(delta/20)
    sig[3*SR-gap*MS//2:3*SR+gap*MS//2] = 0
    if inside:
        sig[3450*MS:3950*MS] = 0
    stereo = np.column_stack((sig, sig*.92))
    radio_emotion.mark(rows, data)
    meta = {"takes": [dict(start=r["start_frame"], end=r["end_frame"]) for r in rows]}
    return stereo, rows, lines, data, meta


class ListeningTests(unittest.TestCase):
    def test_actor_directed_once_without_new_words_or_new_take(self):
        for cue, kind in (("Şaşkınlıkla bak.", "hold"), ("Kaygıyla yutkun.", "swallow"),
                          ("Cevabı tart.", "consider"), ("Endişeyle güçlükle konuş.", "swallow")):
            a, b = turn("A", text="Ne buldun?"), turn("B", cue, "Bir şey yok.")
            data = script(a, b)
            self.assertEqual(b.get("listening"), kind, cue)
            original = deepcopy(data)
            result = booth(data)
            self.assertEqual([t["text"] for t in result], [a["text"], b["text"]])
            self.assertIn(listener.CUES[kind], result[1]["direction"])
            self.assertNotIn(listener.CUES[kind], result[0]["direction"])
            self.assertLessEqual(len(result[1]["direction"]), 250)
            self.assertTrue(result[1]["_expressive"])
            listener.prepare(data)
            self.assertEqual(data, original)

    def test_protected_actions_and_speech_do_not_trigger(self):
        for changes in ({"direction": "Yutkunma."}, {"direction": "Sanki yutkun."},
                        {"direction": "Şaşırma."}, {"direction": "Hemen cevap ver. Şaşır."},
                        {"text": "“Yarın” dedi."}, {"action_frame": "reported"},
                        {"before": "knock"}, {"physical_beat": {"kind": "winded"}},
                        {"perspective": "inner"}, {"space": "telephone"}, {"emotion": "neutral"},
                        {"pause_ms": -30}, {"direction": "Tane tane söyle.", "text": "Yutkun."}):
            b = {**turn("B", "Kaygıyla yutkun.", "Nereye?"), **changes}
            script(turn("A"), b)
            self.assertNotIn("listening", b, changes)
        for a in (turn("N"), turn("B"), turn("A", pause_ms=-90), turn("A", pause_ms=720),
                  turn("A", perspective="narration"), turn("A", action_frame="reported")):
            b = turn("B", "Soluğunu tut.")
            script(a, b)
            self.assertNotIn("listening", b, a)

    def test_address_and_character_habit_override_generic_guess(self):
        b = turn("B", "Şaşır.")
        data = script(turn("A"), b, turn("C"))
        self.assertNotIn("listening", b)
        data["scenes"][0]["lines"][0]["text"] = "B, sen de duydun mu?"
        listener.prepare(data)
        self.assertEqual(b.get("listening"), "hold")
        data["cast"]["B"]["speech"]["surprise"] = "soğukkanlı"
        listener.prepare(data)
        self.assertNotIn("listening", b)

    def test_sparse_directions_per_person_and_scene(self):
        lines = [turn("A"), turn("B", "Yutkun."), turn("A", "Şaşır."), turn("B"),
                 turn("A"), turn("B", "Yutkun."), turn("A"), turn("B", "Cevabı tart.")]
        script(*lines)
        self.assertEqual([t.get("listening") for t in lines if t.get("listening")], ["swallow", "consider"])

    def test_legacy_receipts_and_mix(self):
        x, rows, lines, js, meta = sample(inside=True)
        del js["listening_style"]
        self.assertNotIn(listener.CUES["hold"], booth(js)[1]["direction"])
        _, _, gaps = radio_rhythm.arrange(x, rows, lines, meta, script=js)
        self.assertTrue(any(g.trim < 0 for g in gaps))
        self.assertNotIn("listening", rows[1])

    def test_already_hesitating_actor_gets_no_second_wait_or_onset_boost(self):
        x, rows, lines, js, meta = sample(inside=True)
        old = x.copy()
        result, _, gaps = radio_rhythm.arrange(x, rows, lines, meta, script=js)
        self.assertFalse(gaps)
        np.testing.assert_array_equal(old, result)
        r = rows[1]
        self.assertEqual(r["listening"]["recorded_rest_ms"], 500)
        radio_phrasing.mark(rows, lines, result[:, 0], SR)
        self.assertFalse(radio_breath.apply(result, rows))
        radio_phrasing.shape(result[3*SR:, 0], r, SR)
        self.assertEqual(r["phrasing"]["parts"][0][-1], 0)

    def test_at_most_one_small_rest_keeps_every_sample_and_clock(self):
        x, rows, lines, js, meta = sample()
        result, updated, gaps = radio_rhythm.arrange(x, rows, lines, meta, script=js)
        gap, = gaps
        self.assertEqual(gap.response, "listening")
        self.assertTrue(60 <= -gap.trim/MS <= 145)
        self.assertEqual(rows[1]["listening"]["added_ms"], -gap.trim/MS)
        self.assertEqual(updated["takes"][1]["end"], len(result))
        np.testing.assert_array_equal(x[x[:,0] != 0], result[result[:,0] != 0])
        event, = mix.events(rows, 1350)
        self.assertEqual(event["start_ms"], rows[1]["start_ms"]+1350)

    def test_protect_breath_on_second_channel_and_verified_word(self):
        for mark in ("breath", "word"):
            x, rows, lines, js, meta = sample()
            if mark == "breath":
                x[3*SR-220:3*SR+220, 1] = .012
            else:
                rows[1]["_word_frames"] = [(0, 160*MS)]
            old = x.copy()
            result, _, gaps = radio_rhythm.arrange(x, rows, lines, meta, script=js)
            self.assertFalse(gaps)
            np.testing.assert_array_equal(old, result)

    def test_balance_both_channels_and_preserve_soft_ending(self):
        x, rows, lines, _, _ = sample(inside=True)
        x[5*SR:] *= .4
        old = x.copy()
        mix.balance(x, rows, lines)
        gain = rows[1]["reply_balance"]["gain_db"]
        self.assertTrue(-3.6 <= gain < -2)
        np.testing.assert_array_equal(old[:3*SR], x[:3*SR])
        np.testing.assert_array_equal(old[-SR//2:], x[-SR//2:])
        for at in (3300*MS, 4200*MS):
            np.testing.assert_allclose(x[at:at+50*MS], old[at:at+50*MS]*10**(gain/20), atol=1e-4)
        np.testing.assert_allclose(x[:,1], x[:,0]*.92, atol=1e-6)
        after = x.copy()
        mix.balance(x, rows, lines)
        np.testing.assert_array_equal(x, after)

    def test_do_not_chase_quiet_deliberate_or_uncertain_turns(self):
        for changes in ({"group": 1}, {"mode": "inner"}, {"space": "telephone"}, {"_overlap": True},
                        {"boundary": "tahmini"}, {"response": "retort"}, {"acting": {"emotion": "anger"}},
                        {"_intentional": True}, {"scene": 2}, {"action_frame": "reported"}):
            x, rows, lines, _, _ = sample()
            rows[1].update(changes)
            old = x.copy()
            mix.balance(x, rows, lines)
            np.testing.assert_array_equal(x, old)
        for delta, cue in ((-5, ""), (1, ""), (5, "Yüksek sesle söyle."), (5, "Bağır.")):
            x, rows, lines, _, _ = sample(delta=delta)
            lines[1]["direction"] = cue
            mix.balance(x, rows, lines)
            self.assertNotIn("reply_balance", rows[1])

    def test_review_displays_measured_edits_without_asserting_a_swallow(self):
        x, rows, lines, js, meta = sample(inside=True)
        radio_rhythm.arrange(x, rows, lines, meta, script=js)
        mix.balance(x, rows, lines)
        rows[0]["name"] = "<A>"
        for row in rows:
            row.update(radio_start_ms=row["start_ms"]+1350, radio_end_ms=row["end_ms"]+1350)
        html = "".join(radio_quality.listening_clips(rows, {}))
        for label in ("&lt;A&gt;", "Oyunculuk notu", "500 ms", "dB", 'data-start="1350"'):
            self.assertIn(label, html)
        self.assertNotIn("<A>", html)
