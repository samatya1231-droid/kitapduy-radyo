"""Offline direction, studio and resume checks for responses to another actor."""
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_delivery
import radio_emotion
import radio_listener as listener
import radio_quality
from radio_rhythm import MS
from test_listening_reactions import arrange, exchange
from test_reply_mix import booth, turn


def scene(source="Son cümleyi sade ve kesin söyle.", *, gap=290, actor=None, emotion=None,
          statement="Ben o trene binmedim.", reply="Binmedin mi?", cue="Duyduğunu anlamaya çalış.",
          bridge=False, inside=False):
    audio, rows, lines, script = exchange(statement, reply, cue, gap=gap, inside=inside, bridge=bridge)
    lines[0]["direction"] = source
    if emotion:
        lines[1]["emotion"] = emotion
    if actor:
        script["cast"]["B"]["speech"]["surprise"] = actor
    script.update(response_style="responsive-v2", identity_style=radio_delivery.IDENTITY_STYLE)
    listener.prepare(script)
    radio_emotion.mark(rows, script)
    return audio, rows, lines, script


class HeardReplyTests(unittest.TestCase):
    def test_same_words_different_delivery_and_single_timing_decision(self):
        for source, kind, expected in [
                ("Son cümleyi sade ve kesin söyle.", "quiet_reveal", 145),
                ("Korkuyla söyle.", "urgent_reveal", 0)]:
            args = scene(source)
            audio, rows, lines, script = args
            self.assertEqual(lines[1]["listening"], kind)
            self.assertEqual([r["text"] for r in lines], [r["text"] for r in booth(script)])
            result, edits = arrange(*args)
            self.assertEqual(len(result)-len(audio), expected*MS)
            self.assertEqual(len(edits), int(expected > 0))
            timing = rows[1]["listening"]
            self.assertEqual(timing["recorded_gap_ms"], 290)
            self.assertEqual(timing["target_ms"], listener.BEATS[kind][1])
            self.assertEqual(timing.get("added_ms", 0), expected)
            self.assertTrue(rows[1]["_keep_air"])

    def test_actor_habits_and_aliases_are_local_to_each_book(self):
        for manner, expected in [("temkinli", "guarded_echo"), ("kolay irkilir", "startled_echo"),
                                 ("soğukkanlı", None)]:
            _, _, lines, data = scene(actor=manner)
            for slot, name, line in zip("AB", ("Leyla", "Umut"), lines):
                data["cast"].setdefault(slot, {})["name"] = line["character"] = name
            listener.prepare(data)
            self.assertEqual(lines[1].get("listening"), expected)
            if expected:
                self.assertIn(listener.CUES[expected], booth(data)[1]["direction"])

    def test_direction_stays_out_of_dialogue_and_solo_fallback(self):
        _, _, lines, data = scene(statement="Vapur döndü.", reply="Döndü mü?",
                                  cue="Duyduğunu anlamaya çalış, son kelime havada kalsın.")
        saved = deepcopy(data)
        listener.prepare(data)
        turns = booth(data)
        self.assertEqual(data, saved)
        cue = listener.CUES["quiet_reveal"]
        self.assertIn("son kelime havada kalsın.", turns[1]["direction"])
        self.assertIn("Tok ve berrak konuş.", turns[1]["direction"])
        self.assertIn("Yaşın ve aksanın aynı kalsın.", turns[1]["direction"])
        self.assertEqual(turns[1]["direction"].count(cue), 1)
        self.assertLessEqual(len(turns[1]["direction"]), 250)
        self.assertEqual(pilot.solo_direction(turns, 1, False), turns[1]["direction"])
        with patch.object(pilot_gemini, "generate_content") as send, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, {"A": "Charon", "B": "Kore"})
        parts = send.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [r["text"] for r in lines])
        self.assertNotIn(cue, parts[0]["speechMetadata"]["style"])
        self.assertIn(cue, parts[1]["speechMetadata"]["style"])

    def test_relief_or_reassurance_needs_evidence_on_both_sides(self):
        for first, statement, cue, reply, mood, expected in [
            ("Sakince söyle.", "Tehlike geçti.", "Rahatlayarak konuş.", "Çok şükür.", "relief", "release"),
            ("Sakince söyle.", "Tehlike geçmedi.", "Rahatla.", "Çok şükür.", "relief", None),
            ("Sakince söyle.", "Tehlike geçti mi?", "Rahatla.", "Çok şükür.", "relief", None),
            ("Sakince söyle.", "Tehlike geçti.", "Cevap ver.", "Biliyorum.", None, None),
            ("Korkuyla söyle.", "Çok korkuyorum.", "Güven ver.", "Yanındayım.", None, "reassure"),
            ("Ölçülü konuş.", "Çok korkuyorum.", "Güven ver.", "Yanındayım.", None, None),
            ("Korkuyla söyle.", "Çok korkuyorum.", "Alay ederek söyle.", "Yanındayım.", None, None),
        ]:
            args = scene(first, statement=statement, reply=reply, cue=cue, emotion=mood)
            _, rows, lines, script = args
            self.assertEqual(lines[1].get("listening"), expected, statement)
            if expected:
                self.assertIn(listener.CUES[expected], booth(script)[1]["direction"])
                arrange(*args)
                self.assertEqual(rows[1]["listening"]["kind"], expected)

    def test_routine_confirmation_and_ambiguous_audience_are_not_revelations(self):
        for changes in [{"direction": "Şaşkınlıkla teyit et."}, {"direction": "Hemen sor."},
                        {"text": "Bindin mi?"}, {"action_frame": "reported"}, {"emotion": "neutral"},
                        {"insight": {"kind": "recognize"}}, {"perspective": "inner"},
                        {"before": "knock"}, {"space": "telephone"}]:
            _, _, lines, script = scene()
            lines[1].update(changes)
            listener.prepare(script)
            self.assertNotIn("listening", lines[1], changes)
        _, _, lines, script = scene()
        script["scenes"][0]["lines"].append(turn("C"))
        listener.prepare(script)
        self.assertNotIn("listening", lines[1])

    def test_no_new_pause_on_a_breath_existing_rest_or_long_recorded_gap(self):
        for mode in ("other ear", "long", "inside", "music"):
            args = scene(gap=950 if mode == "long" else 260, inside=mode == "inside", bridge=mode == "music")
            dry, rows, _, data = args
            if mode == "other ear":
                dry[3000*MS:3005*MS, 1] = .08
            result, edits = arrange(*args)
            self.assertFalse(edits, mode)
            np.testing.assert_array_equal(dry, result)
            turns = booth(data)
            pcm = (dry[:, 0]*30000).astype("<i2").tobytes()
            self.assertEqual(pilot.tighten_dialogue_pauses(pcm, turns), pcm)
            if mode == "music":
                rows[1].update(start_ms=5000, end_ms=6000)
                self.assertAlmostEqual(listener.bridge_start(rows[1], 1., 11., 5.75), 7.12)

    def test_old_script_directions_and_timing_are_stable(self):
        _, _, lines, data = scene(gap=400)
        data["listening_style"] = listener.PREVIOUS_STYLE
        self.assertIsNone(listener.reading(data, lines[1]))
        listener.prepare(data)
        self.assertEqual(lines[1]["listening"], "disbelief")
        prior = booth(data)
        self.assertIn(listener.CUES["disbelief"], prior[1]["direction"])
        self.assertNotIn(listener.CUES["quiet_reveal"], prior[1]["direction"])
        new = deepcopy(data)
        new["listening_style"] = listener.STYLE
        listener.prepare(new)
        self.assertEqual(booth(new)[0], prior[0])
        self.assertEqual(prior, booth(data))

    def test_surprise_without_repeated_word_and_panel(self):
        args = scene(reply="Nasıl yani?", emotion="surprise", cue="Şaşkınlıkla sor.")
        _, rows, lines, data = args
        self.assertEqual(lines[1]["listening"], "quiet_reveal")
        self.assertIn(listener.CUES["quiet_reveal"], booth(data)[1]["direction"])
        arrange(*args)
        for r in rows:
            r.update(radio_start_ms=r["start_frame"]//MS, radio_end_ms=r["end_frame"]//MS)
        panel = "".join(radio_quality.listening_clips(rows, {}))
        self.assertIn("Sakin açıklama → şaşkınlık", panel)
        self.assertIn("540 ms", panel)
        self.assertIn("290 ms", panel)
        self.assertIn("145 ms", panel)
