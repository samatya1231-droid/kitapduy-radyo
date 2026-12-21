"""Offline checks for first reactions, protected audio and closing music."""
import unittest
from copy import deepcopy

import numpy as np

import radio_chamber
import radio_emotion
import radio_listener as listener
import radio_rhythm
from radio_rhythm import MS, SR
from test_reply_mix import booth, sample, script, turn


def exchange(statement="O kuyuya hiç düşmedim.", question="Düşmedin mi?",
             cue="Duyduğunu anlamaya çalış.", gap=250, inside=False, bridge=False):
    first = turn("A", text=statement, pause_ms=180)
    second = turn("B", cue, question)
    if bridge:
        second["music_cue"] = "sting_bridge"
    data = script(first, second)
    audio, rows, _, _, _ = sample(inside=inside, gap=gap)
    for row, line in zip(rows, (first, second)):
        row.update(group=1, name=line["character"], boundary="tahmini",
                   music_cue=line.get("music_cue", "none"))
        row.pop("acting", None)
    radio_emotion.mark(rows, data)
    return audio, rows, [first, second], data


def arrange(audio, rows, lines, data):
    meta = dict(takes=[dict(start=0, end=len(audio))])
    result, timings, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=data)
    np.testing.assert_array_equal(audio[audio.any(axis=1)], result[result.any(axis=1)])
    assert timings["takes"][-1]["end"] == len(result) == rows[-1]["end_frame"]
    return result, gaps


class ListeningReactions(unittest.TestCase):
    def test_heard_question_keeps_the_words_and_voice(self):
        for statement, question in (("Kendim seçtim.", "Seçtin mi?"),
                                    ("GİTMEDİM.", "GİTMEDİN Mİ?"), ("Yüz yıl önce.", "Önce mi?")):
            _, _, lines, data = exchange(statement, question)
            self.assertEqual(lines[1].get("listening"), "disbelief", statement)
            old = deepcopy(data)
            listener.prepare(data)
            result = booth(data)
            self.assertEqual(data, old)
            self.assertEqual([a["text"] for a in result], [statement, question])
            self.assertNotIn(listener.CUES["disbelief"], result[0]["direction"])
            self.assertIn(listener.CUES["disbelief"], result[1]["direction"])
            self.assertLessEqual(len(result[1]["direction"]), 250)

    def test_do_not_infer_from_confirmation_negation_or_a_visual_reaction(self):
        for statement, answer, cue in [
                ("Olan oldu.", "Öldü mü?", "Duyduğunu anlamaya çalış."),
                ("Gelmedim.", "Geldin mi?", "Duyduğunu anlamaya çalış."),
                ("Gelmedim.", "Gelmedin mi?", "Sadece teyit et."),
                ("Gelmedim.", "Gelmedin mi?", "Hemen sor."),
                ("Geldim.", "Geldin mi?", "Kitabın adına şaşırıp sor."),
                ("Geldim.", "Geldin mi?", "Manzaraya şaşır."),
                ("Baban oldu.", "Emin misin?", "Cevap ver."),
                ("“Baban öldü” dedi.", "Emin misin?", "Cevap ver.")]:
            self.assertNotIn("listening", exchange(statement, answer, cue)[2][1], cue)

    def test_composure_and_scene_override_actor_reaction(self):
        for mode in ("cool", "reported", "effect", "music", "another_scene", "phone", "overlap"):
            _, _, lines, data = exchange()
            if mode == "cool":
                data["cast"]["B"]["speech"]["surprise"] = "soğukkanlı"
            elif mode == "reported":
                lines[0]["action_frame"] = "reported"
            elif mode == "effect":
                lines[1]["before"] = "knock"
            elif mode == "music":
                lines[1]["music_cue"] = "sting_reveal"
            elif mode == "another_scene":
                lines[1]["music_cue"] = "sting_bridge"
                data["scenes"].append(dict(lines=[turn("A")]))
            elif mode == "phone":
                lines[1]["space"] = "telephone"
            else:
                lines[0]["pause_ms"] = -60
            listener.prepare(data)
            self.assertNotIn("listening", lines[1], mode)

    def test_one_breath_direction_and_one_pause_for_news(self):
        args = exchange("Babanı kaybettik.", "Bu nasıl olur?", "İlk sözü güçlükle söyle.")
        _, rows, lines, data = args
        self.assertEqual(lines[1]["listening"], "receive")
        self.assertEqual(booth(data)[1]["direction"].lower().count("nefes"), 1)
        _, gaps = arrange(*args)
        gap, = gaps
        self.assertEqual(gap.response, "listening")
        self.assertEqual(rows[1]["listening"]["added_ms"], 145)

    def test_joint_take_counts_real_hesitation_and_protects_both_channels(self):
        for guard in ("short", "enough", "inside", "breath", "word", "left", "different_groups"):
            args = exchange(gap=250 if guard in ("short", "inside") else 620, inside=guard == "inside")
            audio, rows, _, _ = args
            if guard == "breath":
                audio[3*SR:3*SR+80, 1] = .014
            if guard == "left":
                rows[0]["_word_frames"] = [(0, 2900*MS)]
            if guard == "word":
                rows[1]["_word_frames"] = [(120*MS, 800*MS)]
            if guard == "different_groups":
                rows[1]["group"] = 2
                self.assertIsNone(rows[1].get("listening"))
                radio_rhythm.arrange(audio, rows, args[2], dict(takes=[]), script=args[3])
                self.assertNotIn("listening", rows[1])
                continue
            result, gaps = arrange(*args)
            if guard == "short":
                self.assertEqual([g.trim for g in gaps], [-145*MS])
            else:
                self.assertFalse(gaps, guard)
                np.testing.assert_array_equal(audio, result)
            if guard == "inside":
                self.assertEqual(rows[1]["listening"]["recorded_rest_ms"], 500)
            if guard == "enough":
                self.assertEqual(rows[1]["listening"]["recorded_gap_ms"], 620)

    def test_final_bridge_waits_for_the_question_only_if_there_is_time(self):
        args = exchange(gap=750, bridge=True)
        _, rows, _, _ = args
        _, gaps = arrange(*args)
        self.assertFalse(gaps)
        last = rows[-1]
        last.update(start_ms=5000, end_ms=6000)
        self.assertEqual(listener.bridge_start(last, 1., 8., 5.75), 5.75)
        self.assertAlmostEqual(listener.bridge_start(last, 1., 11., 5.75), 7.12)
        bus = np.zeros((11*SR, 2), np.float32)
        events = []
        radio_chamber.arrange(bus, rows, 1., events)
        cue, = [e for e in events if e.get("cue") == "sting_bridge"]
        self.assertEqual(cue["start_ms"], 7120)
        self.assertTrue(np.any(bus[8*SR:]))
        self.assertTrue(np.any(bus[2*SR:4*SR]))
        self.assertFalse(np.any(bus[6*SR:7*SR]))

    def test_saved_v1_uses_only_legacy_cues(self):
        audio, rows, lines, data = exchange(bridge=True)
        data["listening_style"] = listener.LEGACY_STYLE
        self.assertIsNone(listener.reading(data, lines[1]))
        self.assertEqual(listener.reading(data, {"listening": "hold"}), "hold")
        listener.prepare(data)
        self.assertNotIn("listening", lines[1])
        self.assertNotIn(listener.CUES["disbelief"], booth(data)[1]["direction"])
        result, gaps = arrange(audio, rows, lines, data)
        self.assertFalse(gaps)
        self.assertNotIn("listening", rows[1])
        np.testing.assert_array_equal(audio, result)
