"""Actor-local temporary states, dry stem protection and offline recording checks."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_breath
import radio_genre
import radio_physical as body
import radio_quality
import radio_rehearsal
import radio_rhythm
import radio_timbre
import test_delivery
from radio_rhythm import MS
from test_address import record
from test_knowledge import line, play
from test_rhythm import dialogue


def prepared(*scenes):
    script = play(*scenes)
    script.update(physical_style=body.STYLE, genre_style=radio_genre.STYLE, theme="komedi")
    body.prepare(script)
    return script


def example(kind):
    return prepared([line("A", "Soruşturma bitince seni arayacağım.", physical_state=kind),
                     line("B", "Burada kalırım."),
                     line("A", "Beni şu köşede bekle."), line("B", "Peki."), line("A", "Görüşürüz.")])


def marks(script):
    return [t.get("physical_beat", {}).get("stage") for sc in script["scenes"] for t in sc["lines"]]


class PhysicalTests(unittest.TestCase):
    def test_same_actor_recovers_once_with_identity_text_and_diction_intact(self):
        for kind, reading in body.READINGS.items():
            script = example(kind)
            snapshot = deepcopy(script)
            self.assertEqual(marks(script), ["onset", None, "recovery", None, None])
            first, other, next_turn, _, last = record(script)
            self.assertEqual(script, snapshot)
            self.assertEqual(first["text"], "Soruşturma bitince seni arayacağım.")
            self.assertIn("Ş sesini net söyle.", first["direction"])
            self.assertIn(reading.onset, first["direction"])
            self.assertIn(reading.recovery, next_turn["direction"])
            self.assertNotIn(reading.onset, other["direction"])
            self.assertNotIn(reading.recovery, last["direction"])
            for t in (first, next_turn):
                self.assertIn("Berrak söyle.", t["direction"])
                self.assertIn("Yaşın ve aksanın aynı kalsın.", t["direction"])
                self.assertLessEqual(len(t["direction"]), 250)
                self.assertTrue(t["_expressive"])
                self.assertFalse(radio_rehearsal.candidate(t))
            body.prepare(script)
            self.assertEqual(script, snapshot)

    def test_joint_recording_passes_style_only_to_its_speaker(self):
        script = example("winded")
        take = pilot.recording_scenes(script, pilot_gemini.DEFAULT_TTS_MODEL)[0]["lines"][0]
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(take["turns"], pilot_gemini.VOICES)
        model.assert_called_once()
        parts = model.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([part["text"] for part in parts], [t["text"] for t in script["scenes"][0]["lines"]])
        for i, part in enumerate(parts):
            style = part["speechMetadata"]["style"]
            self.assertEqual(body.READINGS["winded"].onset in style, i == 0)
            self.assertEqual(body.READINGS["winded"].recovery in style, i == 2)

    def test_only_local_acting_notes_trigger_a_fallback(self):
        for cue, kind in [("Nefes nefese cevap ver.", "winded"), ("Uykudan yeni uyandın.", "waking"),
                          ("Gözyaşlarını tut.", "holding_tears")]:
            script = prepared([line("A", "Bana bak.", direction=cue)])
            self.assertIn(body.READINGS[kind].onset, record(script)[0]["direction"])
        script = prepared([line("A", "Çocuk nefes nefese kapıya geldi."),
                           line("B", "Uykudan yeni uyandın."), line("A", "Gözyaşlarını tut.")])
        self.assertEqual(marks(script), [None]*3)

    def test_do_not_apply_to_reports_asides_or_contradictory_notes(self):
        for change in ({"speaker": "N"}, {"perspective": "narration"}, {"perspective": "inner"},
                       {"action_frame": "reported"}, {"text": "Dün gece buraya koştum."},
                       {"text": "“Nefesim kesildi” dedi."}, {"space": "telephone"},
                       {"direction": "Nefes nefese olmadan konuş."}, {"direction": "Tek nefeste söyle."},
                       {"direction": "Yeni uyanmış gibi konuş."}, {"emotion": "neutral"}, {"pause_ms": -100}):
            with self.subTest(change=change):
                actor = line("A", "Buradayım.", physical_state="winded")
                self.assertEqual(marks(prepared([{**actor, **change}])), [None])

    def test_someone_else_is_out_of_breath_or_waking_up(self):
        for note in ("Nefes nefese gelen adama seslen.", "Yeni uyanmış arkadaşına sor.",
                     "Koştuğunu soluk soluğa kalışını anlatırken hatırla."):
            script = prepared([line("B", "Sana ne oldu?", direction=note)])
            self.assertEqual(marks(script), [None])
        script = prepared([line("B", "Dur!", pause_ms=-100), line("A", "Söyle.", physical_state="winded")])
        self.assertEqual(marks(script), [None, None])

    def test_resets_at_boundaries_long_exchanges_and_explicit_release(self):
        for middle in ([line("N", "Yol boştu.")], [line("A", "İyiyim.", physical_state="steady")],
                       [line("B", "Bir saat sonra geldim.", action_frame="reported")],
                       [line("B", "Bekle.", pause_ms=1300)],
                       [line("B", "Gerekirse beklerim. " * 16)],
                       [line("B", "Bir."), line("C", "İki."), line("B", "Üç.")]):
            start = line("A", "Geç kaldım.", physical_state="winded")
            script = prepared([start, *middle, line("A", "Gidelim.")])
            self.assertEqual(marks(script), ["onset"] + [None]*(len(middle)+1))
        script = prepared([line("A", "Efendim.", physical_state="waking")], [line("A", "Buradayım.")])
        self.assertEqual(marks(script), ["onset", None])

    def test_two_actors_can_recover_independently(self):
        script = prepared([line("A", "Çabuk.", physical_state="winded"),
                           line("C", "Efendim.", physical_state="waking"),
                           line("A", "Kalk artık."), line("C", "Geliyorum.")])
        self.assertEqual([(t["physical_beat"]["kind"], t["physical_beat"]["source"])
                          for t in script["scenes"][0]["lines"]],
                         [("winded", 1), ("waking", 2), ("winded", 1), ("waking", 2)])

    def test_old_recordings_and_malformed_tags_are_safe(self):
        script = example("waking")
        del script["physical_style"]
        before = record(script)
        for t in script["scenes"][0]["lines"]:
            t.pop("physical_beat", None)
            t.pop("physical_state", None)
        # Only the four recording inputs (words, direction, actor, voice) affect a take.
        for old, clean in zip(before, record(script), strict=True):
            for key in ("text", "direction", "speaker", "character"):
                self.assertEqual(old[key], clean[key])
        script["scenes"][0]["lines"][0].update(physical_state=["unknown"], physical_beat={"kind": "waking"})
        pilot_gemini._prepare_performances(script)
        self.assertNotIn("physical_state", script["scenes"][0]["lines"][0])
        self.assertNotIn("physical_beat", script["scenes"][0]["lines"][0])

    def test_no_added_breath_or_suppression_of_recorded_air(self):
        audio, row = test_delivery.AirTests.signal()
        before = audio.copy()
        script = prepared([line("A", "Yetiştim.", physical_state="winded")])
        body.mark(script, [row], script["scenes"][0]["lines"])
        self.assertTrue(radio_timbre.expressive(row))
        self.assertFalse(radio_breath.apply(audio, [row]))
        np.testing.assert_array_equal(audio, before)
        self.assertTrue(radio_breath.apply(audio, [test_delivery.AirTests.signal()[1]]))

    def test_keep_part_of_real_pause_and_veto_a_breath_on_either_channel(self):
        for kind, reading in body.READINGS.items():
            for channel in (None, 0, 1):
                script = prepared([line("A", "Buraya gel."), line("B", "Geldim.", physical_state=kind)])
                lines = script["scenes"][0]["lines"]
                audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
                body.mark(script, rows, lines)
                if channel is not None:
                    audio[960*MS:1040*MS, channel] = .023
                out, _, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
                if channel is None:
                    self.assertEqual(gaps[0].trim, (600-reading.pause_ms)*MS)
                    np.testing.assert_array_equal(out[out != 0], audio[audio != 0])
                else:
                    np.testing.assert_array_equal(out, audio)

    def test_review_links_same_actor_only(self):
        script = example("holding_tears")
        lines = script["scenes"][0]["lines"]
        rows = [{"scene": 1, "line": i, "name": t["character"], "radio_start_ms": 2000*i,
                 "radio_end_ms": 2000*i+980} for i, t in enumerate(lines, 1)]
        body.mark(script, rows, lines)
        clip, = radio_quality.physical_clips(rows, {})
        self.assertIn("Deniz · Ağlamasını tutuyor", clip)
        self.assertIn('data-start="1820"', clip)
        self.assertIn('data-start="5820"', clip)
        self.assertEqual(clip.count("data-start"), 2)
