"""Offline checks for acting direction, measured pauses and the listening page."""
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_breath
import radio_delivery
import radio_emotion
import radio_exchange
import radio_impulse as impulse
import radio_phrasing
import radio_quality
import radio_rhythm
from radio_rhythm import MS, SR
from test_cadence import pair
from test_emotion import turn
from test_emotional_arc import script


def play(*lines, anger="keskin"):
    return dict(script(*lines), turn_style=radio_exchange.STYLE, voice_style=radio_delivery.STYLE,
                impulse_style=impulse.STYLE,
                cast={"B": {"name": "B", "delivery": "Tok ve berrak konuş.", "speech": {"anger": anger}}})


def booth(data):
    result = pilot.recording_scenes(data, "gemini-3.8-flash-tts")
    return [row for take in result[0]["lines"] for row in take.get("turns", [take])]


def sample(mood="surprise", gap=210, anger="keskin"):
    data = pair("Ben söyledim.", "Bunu biliyordun! Beni kandırdın.", gap=gap)
    _, rows, lines, _ = data
    lines[1]["emotion"] = mood
    js = play(*lines, anger=anger)
    radio_emotion.mark(rows, js)
    return data, js


class ImpulseTests(unittest.TestCase):
    def test_bad_news_in_new_scripts_only_and_no_spoken_directions(self):
        data = play(turn("A", text="Babanızı kaybettik."), turn("B", text="Bir hata olmalı."),
                    turn("A", text="Çok üzgünüm."), turn("B", text="Bana bir dakika ver."))
        original = deepcopy(data)
        old = deepcopy(data)
        del old["impulse_style"]
        previous = booth(old)
        current = booth(data)
        self.assertEqual(data, original)
        self.assertEqual(booth(old), previous)
        self.assertEqual([t["text"] for t in current], [t["text"] for t in previous])
        self.assertNotIn(impulse.CUES["loss"], str(previous))
        self.assertIn(impulse.CUES["loss"], current[1]["direction"])
        self.assertNotIn(impulse.CUES["loss"], current[3]["direction"])
        self.assertTrue(current[1]["direction"].startswith("Tok ve berrak konuş."))
        self.assertNotIn("Duyduğunu sindir", current[1]["direction"])

    def test_ordinary_sadness_and_unclear_listener_are_not_loss(self):
        for text in ("Dün babanızı kaybettik mi?", "Babanız oldu.", "Anahtarı kaybettik.",
                     "“Babanızı kaybettik.”", "Babanız ölmedi."):
            data = play(turn("A", text=text), turn("B", emotion="sorrow"))
            self.assertNotIn(impulse.CUES["loss"], str(booth(data)))
        data = play(turn("A", text="Annen vefat etti."), turn("B", emotion="sorrow"), turn("C"))
        self.assertNotIn(impulse.CUES["loss"], str(booth(data)))

    def test_directed_bad_news_and_reported_events(self):
        data = play(turn("A", text="Ev tamamen yandı."), turn("B", "Kötü haberi sindir.", "Evimiz..."))
        self.assertIn(impulse.CUES["loss"], booth(data)[1]["direction"])
        data["scenes"][0]["lines"][0]["text"] = "O gece evimiz yanmıştı."
        self.assertNotIn(impulse.CUES["loss"], str(booth(data)))

    def test_surprise_does_not_require_a_question_or_repeat_with_memory(self):
        data = play(turn("A"), turn("B", "Şaşkınlıkla karşıla.", "Bu imkânsız!"),
                    turn("A"), turn("B"))
        turns = booth(data)
        self.assertIn(impulse.CUES["surprise"], turns[1]["direction"])
        self.assertNotIn(impulse.CUES["surprise"], turns[3]["direction"])
        self.assertNotIn(impulse.CUES["surprise"], str(booth(play(
            turn("A"), turn("B", text="Şaşkınlıkla karşıladı.")))))

    def test_anger_is_specific_to_the_character_and_keeps_diction(self):
        for habit, key in [("keskin", "sharp"), ("tutuk", "halting"), ("telaşlı", "rush"),
                           ("kontrollü", "restrained"), (None, "brisk")]:
            data = play(turn("A"), turn("B", "Karşındakine dön. " * 10,
                                        "Soruşturma bitti!", emotion="anger"), anger=habit)
            data["diction_style"] = "tr-v1"
            reply = booth(data)[1]
            self.assertEqual(reply["text"], "Soruşturma bitti!")
            self.assertIn(impulse.CUES[key], reply["direction"])
            self.assertIn("Ş sesini net söyle.", reply["direction"])
            self.assertLessEqual(len(reply["direction"]), 250)

    def test_action_script_and_timing_veto(self):
        for left, right in [({"perspective": "narration"}, {}), ({"action_frame": "reported"}, {}),
                            ({}, {"action_frame": "reported"}), ({"pause_ms": -90}, {}),
                            ({"pause_ms": 720}, {}), ({"after": "knock"}, {}),
                            ({}, {"before": "steps"}), ({}, {"perspective": "inner"}),
                            ({}, {"direction": "Şaşkınlığını gizle."}), ({}, {"direction": "Sözünü kes."}),
                            ({}, {"direction": "Tek nefeste söyle."}), ({}, {"direction": "Hemen cevap ver."})]:
            a, b = turn("A", **left), turn("B", emotion="surprise", **right)
            self.assertNotIn(impulse.CUES["surprise"], str(booth(play(a, b))), (left, right))

    def test_pause_is_measured_not_accumulated_and_speech_is_untouched(self):
        data, js = sample()
        src, rows, _, _ = data
        output, meta, gaps = radio_rhythm.arrange(*data, script=js)
        gap, = gaps
        self.assertEqual((gap.response, rows[1]["impulse"]), ("shock", "surprise"))
        self.assertTrue(85 <= rows[1]["reply_change_ms"] <= 350)
        self.assertEqual(len(output), meta["takes"][0]["end"])
        np.testing.assert_array_equal(src[src[:,0]!=0], output[output[:,0]!=0])
        data, js = sample(gap=700)
        self.assertIs(radio_rhythm.arrange(*data, script=js)[0], data[0])

    def test_anger_does_not_always_speed_up(self):
        for habit, sign in (("keskin", -1), ("kontrollü", 1)):
            data, js = sample("anger", gap=295, anger=habit)
            radio_rhythm.arrange(*data, script=js)
            self.assertGreater(data[1][1]["reply_change_ms"]*sign, 0)

    def test_breath_on_either_channel_and_overlaps_survive(self):
        for channel in (0, 1, None):
            data, js = sample()
            src, rows, _, _ = data
            if channel is None:
                rows[1]["_overlap"] = True
            else:
                src[SR-30*MS:SR+30*MS, channel] = .017
            self.assertIs(radio_rhythm.arrange(*data, script=js)[0], src)
            if channel is None:
                self.assertNotIn("impulse", rows[1])

    def test_only_timed_sentence_break_and_silence_may_be_tightened(self):
        for reason in ("valid", "no timing", "breath", "estimate"):
            data, js = sample("anger", gap=200)
            src, rows, _, _ = data
            row = rows[1]
            row["boundary"] = "tahmini" if reason == "estimate" else "tek"
            if reason != "no timing":
                row["_word_frames"] = [[a*MS,b*MS] for a,b in [(120,180),(190,300),(700,810),(820,920)]]
            src[SR+300*MS:SR+700*MS] = 0
            if reason == "breath":
                src[SR+400*MS:SR+460*MS,1] = .01
            out, _, gaps = radio_rhythm.arrange(*data, script=js)
            if reason == "valid":
                self.assertEqual(row["clause_change_ms"], -105)
                self.assertEqual(row["_word_frames"][2][0], 595*MS)
                self.assertEqual(next(radio_rhythm.events(gaps, 900))["when"], "clause_gap")
                np.testing.assert_array_equal(src[src[:,0]!=0], out[out[:,0]!=0])
            else:
                self.assertIs(out, src, reason)

    def test_phrase_shaping_does_not_double_emphasis_or_generate_air(self):
        data, js = sample()
        _, rows, lines, _ = data
        out, _, _ = radio_rhythm.arrange(*data, script=js)
        radio_phrasing.mark(rows, lines, out[:,0], SR)
        self.assertFalse(radio_breath.apply(out, rows))
        row = rows[1]
        dry = out[row["start_frame"]:,0]
        shaped = radio_phrasing.shape(dry, row, SR)
        self.assertEqual(row["phrasing"]["kind"], "surprised")
        self.assertFalse(shaped[dry == 0].any())
        self.assertFalse(np.array_equal(dry, shaped))

    def test_listening_card_uses_final_time_and_escapes_names(self):
        rows = [{"line": 1, "radio_start_ms": 2100, "radio_end_ms": 3400},
                {"line": 2, "name": "<Ada>", "impulse": "surprise", "radio_start_ms": 3800,
                 "radio_end_ms": 5500, "reply_change_ms": 155}]
        card, = radio_quality.impulse_clips(rows, {})
        self.assertIn('data-start="2020" data-end="5500"', card)
        self.assertIn("Şaşkınlık", card)
        self.assertIn("+155 ms", card)
        self.assertIn("&lt;Ada&gt;", card)
        self.assertNotIn("<Ada>", card)
