"""A contradiction only pays off when the same actor heard and held back the first time."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_writer
import radio_episode
import radio_perception as sense
import radio_quality
import radio_rhythm
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import record
from test_cadence import pair
from test_episode import plan, scene as draft
from test_privacy import prepare


def source(**changes):
    raw = scene._blue_envelope()
    raw["scenes"][0]["lines"][3].update(changes)
    return raw


class ChallengeTests(unittest.TestCase):
    def test_joint_take_replay_and_actual_speech(self):
        script, stages = scene.prepare("mavi-zarf")
        take, = stages[0]["lines"]
        turns = take["turns"]
        engine = script["recording"]
        self.assertEqual(pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]), stages)
        with (patch.object(pilot_gemini, "generate_content") as api,
              patch.object(pilot_gemini, "_pcm", return_value=b"")):
            pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [t["text"] for t in source()["scenes"][0]["lines"]])
        self.assertEqual([p["speechMetadata"]["speaker"] for p in parts], list("BABABA"))
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_challenge")], [3])
        self.assertTrue(all(len(t["direction"]) <= 250 and "Ses rengini koru" in t["direction"] for t in turns))
        self.assertEqual(turns[3]["perception"], dict(source=3, kind="challenge", delay=2, claim=1,
                                                      played=True, setup="hidden_doubt"))
        self.assertIn(sense.CHALLENGES["challenge"].cue, parts[3]["speechMetadata"]["style"])
        self.assertNotIn("zarf", parts[3]["speechMetadata"]["style"])
        self.assertEqual(record(script)[3]["direction"], turns[3]["direction"])
        self.assertFalse(script.get("trust_end") or script.get("knowledge_end"))

    def test_delayed_statement_case_suffix_and_polite_setup(self):
        raw = source(text="Oysa zarfı ben getirdim.")
        lines = raw["scenes"][0]["lines"]
        lines[1]["text"] = "Peki, devam edin."
        lines[3:] = [scene.turn("Ece", "Başka?", "Gözlerine bak."),
                     scene.turn("Murat", "Sonra eve yürüdüm.", "Sade anlat."), lines[3]]
        script = prepare(raw)
        last = record(script)[5]
        self.assertEqual(last["perception"], dict(source=5, kind="counterfact", claim=1, delay=4,
                                                 played=True, setup="polite_doubt"))
        self.assertIn(sense.CHALLENGES["counterfact"].cue, last["direction"])

    def test_no_unearned_confrontation(self):
        for i, changes in ((0, dict(text="Mavi dosya bütün gece cebimdeydi.")),
                           (1, dict(notices="miss")), (1, dict(notices=None)),
                           (2, dict(perspective="inner")), (2, dict(action_frame="reported")),
                           (2, dict(during="knock")), (2, dict(pause_ms=600)),
                           (3, dict(text="Mavi zarf burada.")), (3, dict(text="Çanta neden burada?")),
                           (3, dict(contradiction_word="gece yarısı")), (3, dict(contradiction_word=None)),
                           (3, dict(contradiction_word=[])), (3, dict(contradiction_word="benim")),
                           (3, dict(contradiction_word="信封紙")), (3, dict(contradiction_word="zarf!")),
                           (3, dict(text="“Zarf neden sende?”")), (3, dict(direction="Alay et.")),
                           (3, dict(direction="Hemen cevap ver.")), (3, dict(space="telephone")),
                           (3, dict(action_frame="reported")), (3, dict(knowledge=dict(event="ask", topic="zarf")))):
            with self.subTest(i=i, changes=changes):
                raw = source()
                raw["scenes"][0]["lines"][i].update(changes)
                s = prepare(raw)
                self.assertNotIn("_challenge", record(s)[3])
                self.assertNotIn((s["scenes"][0]["lines"][3].get("perception") or {}).get("kind"), sense.CHALLENGES)

    def test_scene_cut_or_third_party_breaks_the_chain(self):
        raw = source()
        room = raw["scenes"][0]
        raw["scenes"].append(dict(room, id="next", lines=room["lines"][2:]))
        room["lines"] = room["lines"][:2]
        self.assertFalse(any(t.get("_challenge") for t in record(prepare(raw))))
        raw = source()
        raw["cast"]["C"] = dict(name="Ali", delivery="Net söyle.", voice_type="male")
        raw["scenes"][0]["lines"][2]["character"] = "Ali"
        prepared = pilot_gemini._prepare_performances(raw)
        prepared.update(subtext_style=pilot.radio_subtext.STYLE, perception_style=sense.STYLE,
                        hidden_doubt_style=sense.DOUBT_STYLE, challenge_style=sense.CHALLENGE_STYLE)
        sense.prepare(prepared, planner=pilot.radio_tension.plan)
        self.assertNotIn("perception", prepared["scenes"][0]["lines"][3])

    def test_direction_overflow_and_old_replays(self):
        for i in (1, 3):
            raw = source()
            raw["scenes"][0]["lines"][i]["direction"] = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
            s = prepare(raw)
            reply = s["scenes"][0]["lines"][3]
            self.assertNotIn("_challenge", record(s)[3])
            self.assertIsNone(sense.reading(reply, s, studio=True))
        raw = source(_challenge="counterfact", perception={"kind": "counterfact", "played": True})
        clean = pilot_gemini._prepare_performances(raw)["scenes"][0]["lines"][3]
        self.assertNotIn("_challenge", clean)
        self.assertNotIn("perception", clean)
        s = prepare(source())
        del s["challenge_style"]
        self.assertNotIn("_challenge", record(s)[3])
        self.assertIn("_hidden_doubt", record(s)[1])

    def test_review_card_includes_the_claim_and_the_whole_question(self):
        s = prepare(source())
        rows = [dict(line=n, scene=1, name=t["character"], radio_start_ms=n*2000, radio_end_ms=n*2000+1800,
                     perception=t.get("perception")) for n, t in enumerate(s["scenes"][0]["lines"], 1)]
        cards = list(radio_quality.perception_clips(rows, {}))
        self.assertEqual(len(cards), 2)
        self.assertIn('data-start="1920" data-end="9800">İlk sözden yüzleşmeye kadar dinle', cards[1])

    def test_stereo_timing_preserves_speech_and_existing_silences(self):
        for case, ms, added in (("clean", 240, 90), ("limit", 350, 55), ("long", 600, 0),
                                ("breath", 240, 0), ("unplayed", 240, 0), ("uncertain", 240, 0)):
            base, rows, lines, _ = pair(gap=ms)
            for row in rows:
                row["boundary"] = "tek"
            rows[1]["perception"] = dict(kind="challenge", source=1, played=case != "unplayed")
            if case == "breath":
                base[SR-25:SR+25, 1] = .05
            if case == "uncertain":
                rows[1]["reply_alignment"] = "uncertain"
            gaps = []
            radio_rhythm._doubt_pauses(base, rows, lines, gaps)
            result = radio_rhythm.shorten(base, gaps)
            self.assertEqual(len(result)-len(base), added*MS)
            np.testing.assert_array_equal(base[base.any(axis=1)], result[result.any(axis=1)])

    def test_writer_schemas_and_each_scene_of_a_long_episode(self):
        self.assertIn("contradiction_word", pilot_gemini.PHYSICAL_GUIDE)
        self.assertIn("contradiction_word", json.dumps(pilot_writer._strict_schema(pilot_gemini._SCRIPT_SCHEMA)))
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *[draft(275) for _ in range(4)]]) as writer:
            radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call in writer.call_args_list[1:]:
            self.assertIn("contradiction_word", call.args[1])
            self.assertIn("contradiction_word", json.dumps(call.args[3]))
