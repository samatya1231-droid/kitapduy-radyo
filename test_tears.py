"""Restrained tears are a transient performance cue, never a permanent voice trait."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_physical as body
import radio_quality
import radio_rehearsal
import scene_rehearsal
from test_address import record
from test_knowledge import line
from test_physical import marks, prepared


def staged(*scenes):
    script = prepared(*scenes)
    script["tears_style"] = body.TEARS_STYLE
    body.prepare(script)
    return script


def held(text="Anne.", **changes):
    return line("A", text, physical_state="holding_tears", **changes)


class RestraintTests(unittest.TestCase):
    def test_one_catch_then_release_with_same_voice_and_words(self):
        source = [held(), line("B", "Buradayım."), held("Ben iyiyim.", emotion="sorrow",
                                                       direction="Gözyaşlarını tut."), held("Gidelim.")]
        script = staged(source)
        snapshot = deepcopy(script)
        self.assertEqual(marks(script), ["onset", None, "recovery", None])
        turns = record(script)
        self.assertEqual([t["text"] for t in turns], [l["text"] for l in source])
        self.assertIn("bir an çok hafif", turns[0]["direction"])
        self.assertIn("ritmine", turns[2]["direction"])
        self.assertNotIn("Gözyaşlarını tut", turns[2]["direction"])
        self.assertEqual([bool(t.get("_held_tears")) for t in turns], [True, False, True, False])
        for turn in turns[::2]:
            self.assertTrue(turn["_expressive"])
            self.assertLessEqual(len(turn["direction"]), 250)
            self.assertIn("Yaşın ve aksanın aynı kalsın.", turn["direction"])
            self.assertFalse(radio_rehearsal.candidate(turn))
        body.prepare(script)
        self.assertEqual(script, snapshot)

    def test_count_only_intervening_words_and_stop_after_a_real_break(self):
        for length, expected in ((28, "recovery"), (29, None)):
            s = staged([held("Sana bunu nasıl söyleyebilirim ki? " * 7),
                        line("B", "Evet " * length), line("A", "Biraz bekle.")])
            self.assertEqual(marks(s), ["onset", None, expected])
            self.assertIn("İlk vurguda", record(s)[0]["direction"])
        for gap in (line("B", "Peki.", pause_ms=920), line("A", "Peki.", physical_state="steady"),
                    line("N", "Hava karardı.")):
            self.assertEqual(marks(staged([held(), gap, line("A", "Yine gel.")])), ["onset", None, None])
        self.assertEqual(marks(staged([held()], [line("A", "Buradayım.")])), ["onset", None])

    def test_acting_notes_not_dialogue_or_a_different_actor(self):
        for note in ("Ağlamamak için kendini tut.", "Ağlamanı güçlükle bastır.", "Göz yaşlarını tutmaya çalış."):
            self.assertEqual(marks(staged([line("A", "Kal.", direction=note)])), ["onset"])
        for turn in (line("A", "Gözyaşlarını tut."), line("A", "Çok özledim.", emotion="sorrow"),
                     line("A", "Bak.", direction="Ağlamamak için kendini tutan çocuğa seslen."),
                     line("A", "Bak.", direction="Onun gözyaşlarını gizle."),
                     held(direction="Sesin titremesin."), held(direction="Ağlamanı bastırma."),
                     held(perspective="narration"), held(action_frame="reported"), held(pause_ms=-100),
                     held(space="telephone"), held(direction="Bağır."), held(emotion="anger")):
            with self.subTest(turn=turn):
                self.assertEqual(marks(staged([turn])), [None])

    def test_joint_model_receives_per_speaker_style_and_review_pairs_only_that_actor(self):
        t = scene_rehearsal.turn
        scene = {"cast": {"A": {"name": "Deniz", "delivery": "Berrak konuş.", "voice_type": "female"},
                          "B": {"name": "Can", "delivery": "Tok konuş.", "voice_type": "male"}},
                 "title": "Dönüş", "scenes": [{"id": "oda", "ambience": "room", "lines": [
                     t("Deniz", "Biraz daha yanımda kal.", "Söyle.", physical_state="holding_tears"),
                     t("Can", "Peki.", "Cevap ver."), t("Deniz", "Teşekkür ederim.", "Söyle.")]}]}
        with patch.dict(scene_rehearsal.SCENES, {"prova": lambda: scene}):
            script, groups = scene_rehearsal.prepare("prova")
        turns = groups[0]["lines"][0]["turns"]
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
        parts = model.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], ["Biraz daha yanımda kal.", "Peki.", "Teşekkür ederim."])
        styles = [p["speechMetadata"]["style"] for p in parts]
        self.assertIn("İlk vurguda", styles[0])
        self.assertNotIn("titre", styles[1].lower())
        self.assertIn("Titremeyi tekrarlama", styles[2])
        lines = script["scenes"][0]["lines"]
        rows = [{"scene": 1, "line": i, "name": x["character"], "radio_start_ms": i*2000,
                     "radio_end_ms": i*2000+1200} for i, x in enumerate(lines, 1)]
        body.mark(script, rows, lines)
        clip, = radio_quality.physical_clips(rows, {})
        self.assertIn("İlk vurguda", clip)
        self.assertIn("Toparlanma", clip)
        self.assertNotIn('data-start="3820"', clip)
        self.assertNotIn("_intentional", rows[1])
        self.assertTrue(rows[0]["_keep_air"] and rows[2]["_keep_air"])
        turns[2].pop("_held_tears")
        body.freeze(script, groups)
        self.assertEqual(marks(script), ["onset", None, None])

    def test_keep_natural_pause_and_legacy_recordings(self):
        s = staged([held(pause_ms=150), line("B", "Kalırım.")])
        pcm = b"\x01\x01" * 8000
        with patch.object(pilot.radio_reaction, "may_pause", side_effect=AssertionError):
            self.assertIs(pilot.tighten_dialogue_pauses(pcm, record(s)), pcm)
        old = prepared([held()])
        self.assertIn(body.READINGS["holding_tears"].onset, record(old)[0]["direction"])
        self.assertNotIn("shape", old["scenes"][0]["lines"][0]["physical_beat"])
