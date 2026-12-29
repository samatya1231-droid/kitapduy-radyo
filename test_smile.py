"""Check the acting plan and mix without requesting a live voice."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_breath
import radio_habits
import radio_identity
import radio_phrasing
import radio_player
import radio_quality
import radio_smile as smile
import radio_timbre
import radio_voice
import scene_rehearsal
import test_delivery
from test_address import record
from test_knowledge import line, play
from test_natural_replies import SMILE, reading
from test_pacing import recording, mix
from radio_rhythm import SR


def solo(kind="held", text="Şu küçücük şey işe yaradı.", **fields):
    s = play([line("A", text, smile_hint=kind, **fields)])
    s.update(smile_style=smile.STYLE, speech_style=radio_habits.STYLE)
    return s


class SpokenSmile(unittest.TestCase):
    def test_three_distinct_expressions_one_unchanged_take(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene_rehearsal.prepare("papyon")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        original = scene_rehearsal._bow_tie()["scenes"][0]["lines"]
        lines = script["scenes"][0]["lines"]
        self.assertEqual([l.get("smile_reading") for l in lines], ["warm", None, "fleeting", None, None, "held"])
        self.assertTrue(all("Yaşın ve aksanın" in t["direction"] and len(t["direction"]) <= 250 for t in turns))
        for i in (0, 2, 5):
            self.assertIn(smile.CUES[lines[i]["smile_hint"]], turns[i]["direction"])
            self.assertTrue(turns[i]["_expressive"])
        with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                patch.object(pilot_gemini, "_pcm", return_value=b""):
            pilot_gemini.speak_dialogue(turns, script["recording"]["voices"], script["recording"]["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [l["text"] for l in original])
        self.assertEqual([p["speechMetadata"]["style"] for p in parts], [t["direction"] for t in turns])
        self.assertEqual([t["direction"] for t in turns], [t["direction"] for t in record(script)])
        self.assertEqual(pilot.recording_scenes(script, script["recording"]["model"]), scenes)

    def test_writer_can_only_suggest_a_valid_present_expression(self):
        self.assertIn(smile.GUIDE, radio_habits.PLAN)
        self.assertIn(smile.GUIDE, radio_habits.WRITE)
        self.assertEqual(set(pilot_gemini._LINE_FIELDS["smile_hint"]["enum"]), set(smile.LABELS))
        s = scene_rehearsal._bow_tie()
        first, second, third = s["scenes"][0]["lines"][:3]
        first.update(smile_hint=["warm"], smile_reading="held", _smile="held")
        second.update(smile_hint="other")
        third["action_frame"] = "reported"
        parsed = pilot_gemini._prepare_performances(s)["scenes"][0]["lines"]
        for t in parsed[:3]:
            self.assertFalse({"_smile", "smile_hint", "smile_reading"} & t.keys())
        s = scene_rehearsal._bow_tie()
        s["scenes"][0]["space"] = "telephone"
        self.assertFalse(any(t.get("smile_hint") for t in pilot_gemini._prepare_performances(s)["scenes"][0]["lines"]))

    def test_no_guess_from_words_no_override_of_dramatic_intention(self):
        for change in (dict(kind=None, text="Gülmemek için kendimi zor tuttum."), dict(emotion="neutral"),
                       dict(direction="Gülümsemeden devam et."), dict(direction="Alayla sor."),
                       dict(direction="Acıyla söyle."), dict(direction="Gülüşünü taklit et."),
                       dict(direction="Yas tutuyor."), dict(direction="Sözünü kes."), dict(direction="Fısılda."),
                       dict(text="Biraz bekle…"), dict(text="“Biraz bekle” dedi."), dict(text="Olur."),
                       dict(perspective="inner"), dict(action_frame="reported"), dict(space="telephone"),
                       dict(emotion="anger"), dict(emotion="sorrow"), dict(subtext="jealousy"),
                       dict(hurt={"phase": "onset"}), dict(phrase_intent="excited"), dict(pause_ms=-10),
                       dict(rapport={"stage": "reserved"}), dict(physical_beat={"kind": "holding_tears"})):
            with self.subTest(change=change):
                self.assertNotIn("_smile", record(solo(**change))[0])
        s = play([line("A", "Bu sabah babamı kaybettim.", emotion="sorrow"),
                  line("B", "Bunu hiç bilmiyordum.", smile_hint="fleeting")])
        s["smile_style"] = smile.STYLE
        self.assertNotIn("_smile", record(s)[1])

    def test_existing_listener_and_voice_card_win_over_a_second_cue(self):
        s, lines, *_ = reading(SMILE)
        s["smile_style"] = smile.STYLE
        lines[1]["smile_hint"] = "fleeting"
        t = record(s)[1]
        self.assertIn(pilot.radio_listener.CUES["smile_reply"], t["direction"])
        self.assertNotIn("_smile", t)
        s = solo(direction="Sözcük sonlarını açık söyle.")
        s["cast"]["A"]["speech"] = {"humor": "kuru mizah"}
        t = record(s)[0]
        self.assertIn(smile._RESERVED["held"], t["direction"])
        self.assertIn("Sözcük sonlarını açık söyle.", t["direction"])
        s["cast"]["A"]["speech"] = {"humor": "kuru mizahı sevmez"}
        self.assertIn(smile.CUES["held"], record(s)[0]["direction"])
        s["scenes"][0]["lines"][0]["direction"] = (
            "Konserin yerini ona tarif et. O sokakta birlikte kaldığınız evi tarif ederken pencerenin "
            "kenarındaki eski fotoğrafı göster. Son kelimeyi dikkatle söyle.")
        t = record(s)[0]
        self.assertNotIn("_smile", t)
        self.assertIn("Son kelimeyi dikkatle söyle.", t["direction"])
        self.assertLessEqual(len(t["direction"]), 250)

    def test_frequency_and_resume_do_not_change_the_source(self):
        s = play([line("A", "Bu ilk fotoğrafımız.", smile_hint="warm"),
                  line("B", "Fotoğrafı nereden buldun?", smile_hint="held"),
                  line("A", "En üst çekmecedeydi.", smile_hint="warm")])
        s["smile_style"] = smile.STYLE
        before = deepcopy(s)
        self.assertEqual([t.get("_smile") for t in record(s)], ["warm", None, None])
        self.assertEqual(s, before)
        s.pop("smile_style")
        old = record(s)
        for t in s["scenes"][0]["lines"]:
            t.pop("smile_hint")
        self.assertEqual(record(s), old)

    def test_only_final_direction_reaches_the_mix_and_protects_the_actors_air(self):
        s = solo()
        scenes = pilot.recording_scenes(s, "single")
        lines = s["scenes"][0]["lines"]
        smile.freeze(s, scenes)
        self.assertEqual(lines[0]["smile_reading"], "held")
        audio, row = test_delivery.AirTests.signal()
        before = audio.copy()
        smile.mark(s, [row], lines)
        self.assertTrue(radio_timbre.expressive(row))
        self.assertTrue(radio_identity.protected(lines[0]))
        self.assertTrue(radio_voice.emotional_take(lines[0]))
        radio_phrasing.mark([row], lines, audio[:, 0], SR)
        self.assertNotIn("_phrasing", row)
        self.assertFalse(radio_breath.apply(audio, [row]))
        np.testing.assert_array_equal(before, audio)
        for change in ({"_overlap": True}, {"reply_alignment": "uncertain"}, {"mode": "narration"}):
            other = dict(line=1, mode="scene")
            other.update(change)
            smile.mark(s, [other], lines)
            self.assertNotIn("smile_reading", other)
        scenes[0]["lines"][0]["direction"] = "Yeniden düşün."
        smile.freeze(s, scenes)
        self.assertNotIn("smile_reading", lines[0])

    def test_held_laugh_does_not_trigger_generic_pause_trimming(self):
        data = recording([line("A", "Bunu nerede buldun?", pause_ms=250),
                          line("B", "Kedinin yatağında buldum.", smile_hint="held")],
                         640, smile_style=smile.STYLE)
        s, lines, rows, *_ = data
        smile.freeze(s, pilot.recording_scenes(s, "single"))
        smile.mark(s, rows, lines)
        self.assertEqual(rows[1]["smile_reading"], "held")
        self.assertEqual(mix(data), [])

    def test_listen_with_partner_never_crosses_a_scene_boundary(self):
        rows = [dict(line=i, mode="scene", scene=1, name=name, radio_start_ms=i*1000, radio_end_ms=i*1000+800)
                for i, name in enumerate(("Can", "<Ada>"), 1)]
        rows[1]["smile_reading"] = "fleeting"
        cards = "".join(radio_quality.smile_clips(rows))
        self.assertIn("&lt;Ada&gt;", cards)
        self.assertIn('data-start="920" data-end="2800"', cards)
        self.assertIn('data-start="1920" data-end="2800"', cards)
        rows[0]["scene"] = 2
        self.assertNotIn("Önceki sözle", "".join(radio_quality.smile_clips(rows)))
        with TemporaryDirectory() as folder:
            radio_player.player(Path(folder), {"title": "Prova"}, rows, {}, 0)
            self.assertIn(smile.LABELS["fleeting"], (Path(folder) / "dinle.html").read_text(encoding="utf8"))
