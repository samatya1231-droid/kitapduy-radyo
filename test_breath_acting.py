"""Offline acting, resume and stereo-splice checks for breath-aware readings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_breath
import radio_breath_plan as air
import radio_player
import radio_quality
import radio_sentence
import scene_rehearsal
from radio_rhythm import MS
from test_address import record
from test_breath_plan import LONG, frames, sample
import test_delivery
from test_knowledge import line, play
from test_sentence import dry
from test_startle import arrange


def solo(text=LONG, **fields):
    script = play([line("A", text, **fields)])
    script.update(breath_style=air.DYNAMIC, sentence_style=radio_sentence.STYLE)
    return script


def unpunctuated():
    script, rows, lines, base = sample()
    lines[0]["text"] = LONG.replace(",", "")
    script["breath_style"] = air.DYNAMIC
    marks = frames()
    marks[4][1], marks[5][0] = 2650*MS, 2840*MS
    rows[0]["_word_frames"] = marks
    return script, rows, lines, base


class BreathActing(unittest.TestCase):
    def test_one_shared_take_and_the_same_actor_releases_then_recovers(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            s, takes = scene_rehearsal.prepare("fener")
        take, = takes[0]["lines"]
        turns = take["turns"]
        source = scene_rehearsal._beacon()["scenes"][0]["lines"]
        lines = s["scenes"][0]["lines"]
        self.assertEqual([t["text"] for t in turns], [l["text"] for l in source])
        self.assertEqual([l.get("breath_reading") for l in lines], ["excited", None, "release", None, None, None])
        self.assertTrue(all(len(t["direction"]) <= 250 and "Yaşın ve aksanın" in t["direction"] for t in turns))
        self.assertLessEqual(len(take["text"]), 450)
        self.assertIn("Soluğun hafifçe sıklaşsın", turns[0]["direction"])
        self.assertIn("soluğunu gevşet", turns[2]["direction"])
        self.assertNotIn("sona doğru gevşe", turns[2]["direction"])
        self.assertIn("«vardığımızda» sonrası", turns[4]["direction"])
        for model in ("single", s["recording"]["model"]):
            again = pilot.recording_scenes(s, model)
            saved = [t for g in again[0]["lines"] for t in g.get("turns", [g])]
            self.assertEqual([t["direction"] for t in saved], [t["direction"] for t in turns])

    def test_writer_cannot_inject_a_directing_decision_and_legacy_is_unchanged(self):
        raw = scene_rehearsal._beacon()
        raw["scenes"][0]["lines"][1].update(breath_reading="urgent", _breathing="urgent")
        parsed = pilot_gemini._prepare_performances(raw)["scenes"][0]["lines"][1]
        self.assertFalse({"breath_reading", "_breathing"} & parsed.keys())
        s = solo(emotion="urgency")
        self.assertEqual(record(s)[0]["_breathing"], "urgent")
        s["breath_style"] = air.STYLE
        old = record(s)[0]
        self.assertNotIn("_breathing", old)
        del s["breath_style"]
        self.assertEqual(record(s)[0], old)

    def test_only_explicit_living_intent_not_topic_or_a_remembered_feeling(self):
        self.assertEqual(record(solo(direction="Rahatlayarak söyle."))[0]["_breathing"], "release")
        news = solo("Planımız sonunda gerçekten işe yarıyor!", phrase_intent="excited")
        self.assertEqual(record(news)[0]["_breathing"], "excited")
        for changes in (dict(text="Telaşla gelmiş ama artık çok rahatladığını söylüyor."),
                        dict(emotion="joy"), dict(emotion="neutral", phrase_intent="excited"),
                        dict(text="Planımız sonunda gerçekleşiyor!", phrase_intent="excited"),
                        dict(emotion="urgency", text="Çabuk!"), dict(emotion="relief", perspective="inner"),
                        dict(emotion="urgency", action_frame="reported"), dict(emotion="urgency", space="telephone"),
                        dict(emotion="relief", pause_ms=-60), dict(emotion="relief", subtext="worry"),
                        dict(emotion="urgency", physical_beat={"kind": "holding_tears"}),
                        dict(phrase_intent="excited", direction="Aynı tonda konuş."),
                        dict(phrase_intent="excited", direction="Sözünü kes."),
                        dict(emotion="urgency", direction="Tek nefeste söyle."),
                        dict(emotion="relief", direction="İç çekerek söyle.")):
            with self.subTest(changes=changes):
                self.assertNotIn("_breathing", record(solo(**changes))[0])
        for source in ("memory", "previous_scene", "comfort", "news", "exclamation"):
            beat = dict(source=source, stage="begin", emotion="urgency")
            self.assertIsNone(air.reading(line("A", LONG), {}, beat, ""))

    def test_temporal_anchor_must_be_unique_and_substantial(self):
        text = LONG.replace(",", "")
        for w in ("vardığımızda", "ulaştığında", "gittiğinizde", "döndüğümde"):
            t = line("A", text.replace("vardığımızda", w))
            self.assertIsNone(air.choose(t, "scene"))
            self.assertEqual(air.choose(t, "scene", natural=True).cut, 5)
        for phrase in ("vardığımızda da", "vardığımızda geldiğinde", "ulaşacağımızı", "vardığımızda mı"):
            t = line("A", text.replace("vardığımızda", phrase))
            self.assertIsNone(air.choose(t, "scene", natural=True))
        self.assertIsNone(air.choose(line("A", text, direction="Tek solukta söyle."), "scene", natural=True))

    def test_inferred_hinge_requires_verified_frames_and_preserves_samples(self):
        args = unpunctuated()
        row, = args[1]
        before = deepcopy(row["_word_frames"])
        output, _, gaps = arrange(*args)
        gap, = gaps
        self.assertEqual(gap.response, "breath_space")
        self.assertTrue(45 <= -gap.trim//MS <= 105)
        for (a, b), (u, v) in zip(before, row["_word_frames"], strict=True):
            np.testing.assert_array_equal(args[-1][a:b], output[u:v])
        for case in ("no-marks", "left-air", "right-air", "explicit", "other-cue"):
            args = unpunctuated()
            s, rows, lines, base = args
            if case == "no-marks":
                rows[0].pop("_word_frames")
            elif case == "explicit":
                lines[0]["direction"] = "Soluklanmadan devam et."
            elif case == "other-cue":
                rows[0]["physical_beat"] = {"kind": "winded"}
            else:
                base[2650*MS:2680*MS, int(case == "right-air")] = .0012
            self.assertFalse(arrange(*args)[2], case)

    def test_real_air_beside_an_excited_pause_survives_on_both_channels(self):
        for channel in (0, 1, None):
            s, rows, lines, base = dry("excited", 380)
            s["breath_style"] = air.DYNAMIC
            lines[0]["breath_reading"] = "excited"
            if channel is not None:
                base[2650*MS:2680*MS, channel] = .0015
            out, _, gaps = arrange(s, rows, lines, base)
            self.assertEqual(rows[0]["breath_reading"], "excited")
            if channel is None:
                self.assertEqual([g.response for g in gaps], ["phrase_rest"])
            else:
                self.assertFalse(gaps)
                np.testing.assert_array_equal(base, out)
        for kind in air.LABELS:
            audio, row = test_delivery.AirTests.signal()
            before = audio.copy()
            self.assertFalse(radio_breath.apply(audio, [dict(row, breath_reading=kind)]))
            np.testing.assert_array_equal(audio, before)

    def test_listening_cards_describe_direction_without_claiming_a_measured_change(self):
        rows = [dict(line=i, name="<Ece>", radio_start_ms=i*1000, radio_end_ms=i*1000+900,
                     breath_reading=kind) for i, kind in enumerate(air.LABELS, 1)]
        cards = "".join(radio_quality.breath_clips(rows+rows))
        self.assertEqual(cards.count("Oyunculuk yönergesi"), 3)
        self.assertIn("&lt;Ece&gt;", cards)
        self.assertIn('data-start="920" data-end="1900"', cards)
        with TemporaryDirectory() as folder:
            radio_player.player(Path(folder), {"title": "Deneme"}, rows, {}, 0)
            html = (Path(folder) / "dinle.html").read_text(encoding="utf8")
            for label in air.LABELS.values():
                self.assertIn(label, html)
