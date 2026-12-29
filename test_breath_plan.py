import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import radio_breath_plan as breathing
import radio_delivery
import radio_rhythm
from radio_rhythm import MS, SR
from test_address import record
from test_knowledge import line, play
from test_radio_actions import setup
from test_startle import arrange

LONG = "Sahildeki eski balıkçı kulübesine vardığımızda, evin bütün pencereleri birden aydınlandı."
TURN = ("Çok zaman önce evimize bu tepeden bakmıştık ama gördüğümüz manzaranın "
        "nasıl değiştiğini şimdi anlayabiliyorum.")


def sample(pause=190, speaker="N"):
    text = line(speaker, LONG)
    script = play([text])
    script["breath_style"] = breathing.STYLE
    rows, _, voice = setup([LONG], seconds=5, group=1, name="Ada", boundary="tek",
                           mode="narration" if speaker == "N" else "scene")
    voice[:] = .12*np.sin(2*np.pi*410*np.arange(len(voice))/SR)
    voice[2650*MS:(2650+pause)*MS] = 0
    return script, rows, [text], np.column_stack((voice, voice))


def frames():
    return [[i*480*MS, (i*480+470)*MS] for i in range(5)] + [
        [(2850+i*390)*MS, (2850+i*390+360)*MS] for i in range(5)]


class BreathPlan(unittest.TestCase):
    def test_both_narration_and_dialogue_keep_words_identity_and_cached_directions(self):
        for speaker in ("A", "N"):
            script, *_ = sample(speaker=speaker)
            legacy = deepcopy(script)
            del legacy["breath_style"]
            previous = record(legacy)[0]
            first = record(script)[0]
            self.assertEqual(first["text"], LONG)
            self.assertEqual(first["speaker"], previous["speaker"])
            self.assertTrue(first["direction"].startswith(previous["direction"].split(".")[0]))
            self.assertIn("«vardığımızda» sonrası kısa bir nefes payı bırak.", first["direction"])
            self.assertFalse(radio_delivery.intentional(first["direction"]))
            self.assertLessEqual(len(first["direction"]), 250)
            self.assertNotIn("nefes payı", previous["direction"])
            self.assertEqual(record(legacy)[0], previous)

    def test_fresh_book_uses_its_own_series_and_the_current_directions(self):
        script = {
            "title": "Kıyı", "recording_format": "dialogue-v2",
            "cast": {"A": {"name": "Ada", "delivery": "Sıcak konuş.", "voice_type": "female"}},
            "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                {"speaker": "A", "character": "Ada", "perspective": "scene", "text": LONG,
                 "direction": "Sıcak konuş. Eve dönmenin huzuruyla anlat.",
                 "before": "none", "pause_ms": 220}]}],
        }
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories" / "kiyi.txt").write_text(LONG, encoding="utf-8")
            with patch.object(pilot, "ROOT", root), patch.object(pilot, "adapt", return_value=script), \
                    patch.object(pilot, "speak", return_value=bytes(100)) as speak, \
                    patch.object(pilot, "verify", return_value=None), patch.object(pilot, "render"):
                pilot.run("kiyi.txt", 2, True, root / "state", root / "out", isolated=True)
            saved = json.loads((root / "out" / "senaryo.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["series_cast"], "kadrolar/kiyi.json")
            self.assertEqual(saved["breath_style"], breathing.DYNAMIC)
            self.assertEqual(saved["articulation_style"], pilot.radio_articulation.STYLE)
            self.assertEqual(saved["cast"]["A"]["name"], "Ada")
            self.assertEqual(speak.call_args.args[0], LONG)
            self.assertIn("nefes payı", speak.call_args.args[1])

    def test_prefers_clause_boundaries_without_imposing_pauses_on_every_comma(self):
        self.assertIn("«ama» öncesi", breathing.direction(line("A", TURN), "scene"))
        self.assertIsNone(breathing.choose(line("A", "Evet, elbette."), "scene"))
        self.assertIsNone(breathing.choose(line("A", "İsimlerimiz, elbiselerimiz, kalemlerimiz, "
                                               "kitaplarımız, kâğıtlarımız, önlüklerimiz bir aradaydı."), "scene"))
        self.assertIsNone(breathing.choose(line("A", LONG.replace(", evin", ", de evin")), "scene"))
        self.assertEqual(breathing.direction(line("A", LONG), "inner"), "")
        self.assertEqual(breathing.direction(line("A", LONG, direction="Tek nefeste söyle."), "scene"), "")
        long = TURN.replace(" ama ", " ve ")
        self.assertIn("Düşünce geçişinde", breathing.direction(line("A", long), "scene"))
        self.assertIsNone(breathing.choose(line("A", long), "scene"))

    def test_changes_only_existing_silence_and_updates_clocks(self):
        for who, extra in (("N", 105), ("A", 94)):
            args = sample(speaker=who)
            row = args[1][0]
            audio = args[-1].copy()
            out, meta, gaps = arrange(*args)
            self.assertEqual([g.response for g in gaps], ["breath_space"])
            self.assertEqual(row["breath_space"], {"start_ms": 2650, "duration_ms": 190+extra,
                                                   "added_ms": extra})
            self.assertEqual(meta["takes"][0]["end"], len(out))
            self.assertEqual(row["end_frame"], len(out))
            np.testing.assert_array_equal(audio[audio != 0], out[out != 0])
            self.assertEqual(len(out), len(audio)+extra*MS)
            event, = radio_rhythm.events(gaps, 1250)
            self.assertEqual((event["when"], event["start_ms"], event["end_ms"]),
                             ("clause_gap", 3900, 4090+extra))

    def test_no_splice_without_an_unambiguous_break(self):
        for pause in (0, 80, 300, 500):
            self.assertFalse(arrange(*sample(pause))[2])
        for key in ("_intentional", "_overlap", "physical_beat", "_keep_air"):
            args = sample()
            args[1][0][key] = True
            self.assertFalse(arrange(*args)[2], key)
        for which in ("old", "off-center", "breathing", "click", "timing", "effect", "fast"):
            args = sample()
            script, rows, lines, base = args
            if which == "old":
                del script["breath_style"]
            if which == "off-center":
                base[:] = np.roll(base, SR, axis=0)
            if which == "breathing":
                base[2680*MS:2820*MS, 1] = .005
            if which == "click":
                base[2740*MS, 1] = .02
            if which == "timing":
                rows[0]["_word_frames"] = [[10, 11]]
            if which == "effect":
                rows[0]["during"] = "footsteps"
            if which == "fast":
                lines[0]["direction"] = "Bir çırpıda söyle."
            self.assertFalse(arrange(*args)[2], which)

    def test_verified_words_are_required_for_joint_takes_and_follow_the_shift(self):
        args = sample()
        row = args[1][0]
        row["boundary"] = "tahmini"
        self.assertFalse(arrange(*args)[2])
        row["_word_frames"] = frames()
        row["_word_frames"][4][1] = 2640*MS
        original = deepcopy(row["_word_frames"])
        _, _, gaps = arrange(*args)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(row["_word_frames"][:5], original[:5])
        for after, before in zip(row["_word_frames"][5:], original[5:], strict=True):
            self.assertEqual(after, [n+105*MS for n in before])
        args = sample()
        args[1][0]["_word_frames"] = frames()
        args[1][0]["_word_frames"][4][1] = 2710*MS
        self.assertFalse(arrange(*args)[2])
