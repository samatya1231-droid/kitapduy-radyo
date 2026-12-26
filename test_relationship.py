"""Book-local, directional acting, including the studio path without live services."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_writer
import radio_address as address
import radio_episode
import radio_habits as habits
import radio_phrasing
import radio_quality
from radio_cast import bind_cast
from radio_rhythm import SR
from test_address import example, mix, record
from test_emotion import turn
from test_episode import plan, scene
from test_habits import play


def dialogue(relation="dost", form="samimi"):
    script, lines = example(form)
    script.update(relationship_style=habits.RELATION_STYLE, address_priority=address.PRIORITY,
                  rhythm_style=habits.RHYTHM_STYLE, trust_style=address.TRUST_STYLE)
    script["cast"]["A"]["speech"]["address"][0]["relation"] = relation
    return script, lines


class RelationshipTests(unittest.TestCase):
    def test_short_book_from_writer_to_assigned_voice(self):
        script, lines = dialogue("ebeveyn")
        for line in lines:
            line["direction"] = "Doğrudan söyle."
        draft = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "stories").mkdir()
            (root / "stories" / "kiyi.txt").write_text("Sabah gelirim.", "utf8")
            with (patch.object(pilot, "ROOT", root),
                  patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}),
                  patch.object(pilot_gemini, "request_json", return_value=draft) as writer,
                  patch.object(pilot, "speak", return_value=b"12") as tts,
                  patch.object(pilot, "verify"), patch.object(pilot, "render")):
                pilot.run("kiyi.txt", 2, False, root / "state", root / "out")
            built = json.loads((root / "out" / "senaryo.json").read_text("utf8"))
        self.assertEqual(writer.call_count, 1)
        self.assertIn("address.relation", writer.call_args.args[1])
        schema = pilot_writer._strict_schema(writer.call_args.args[3])
        item = schema["$defs"]["speech"]["properties"]["address"]["anyOf"][0]["items"]
        choices, empty = item["properties"]["relation"]["anyOf"]
        self.assertEqual(choices["enum"], list(habits.RELATIONS))
        self.assertEqual(empty, {"type": "null"})
        self.assertEqual(built["relationship_style"], habits.RELATION_STYLE)
        self.assertEqual(tts.call_count, 2)
        text, cue, voice, _ = tts.call_args.args
        self.assertEqual(text, "Sabah gelirim.")
        self.assertEqual(voice, built["recording"]["voices"]["A"])
        self.assertIn(address.READINGS["samimi", "ebeveyn"].cue, cue)

    def test_long_book_passes_relationship_to_each_scene_without_an_extra_request(self):
        outline = plan(4)
        contact = {"name": "Sema", "form": "samimi", "relation": "dost"}
        outline["cast"]["A"]["speech"] = {"address": [contact]}
        outline["cast"]["B"] = {"name": "Sema", "delivery": "Berrak söyle."}
        scenes = [scene(275) for _ in range(4)]
        for part in scenes:
            part["lines"][1]["character"] = "Sema"
        with TemporaryDirectory() as temp, patch.object(
                radio_episode, "request_json", side_effect=[outline, *scenes]) as writer:
            radio_episode.long_script("Öykü", 10, "model", "final", Path(temp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        self.assertIn("address.relation", writer.call_args_list[0].args[1])
        for call in writer.call_args_list[1:]:
            self.assertIn("Karşındakinden kuşkulan.", call.args[1])
            cast = json.loads(call.args[2])["plan"]["cast"]
            self.assertEqual(cast["A"]["speech"]["address"], [contact])

    def test_same_actor_different_people_keep_identity_text_and_levels_bounded(self):
        self.assertEqual({r for _, r in address.READINGS} - {"kuşku"}, set(habits.RELATIONS))
        gaps = {}
        for (form, relation), reading in address.READINGS.items():
            with self.subTest(form=form, relation=relation):
                script, lines = dialogue(relation, form)
                if relation == "kuşku":
                    lines[1]["direction"] = "Berrak söyle. Karşındakinden kuşkulan."
                original = deepcopy(script)
                result = record(script)[1]
                self.assertEqual(script, original)
                self.assertEqual(result["text"], "Sabah gelirim.")
                self.assertEqual(result["character"], "Deniz")
                self.assertIn("Ses rengini koru.", result["direction"])
                self.assertIn(reading.cue, result["direction"])
                self.assertNotIn(address.manner(form).cue, result["direction"])
                self.assertLessEqual(len(result["direction"]), 250)
                _, out, rows, _ = mix(script)
                row = rows[1]
                self.assertEqual(row["address"]["relation"], relation)
                gaps[form, relation] = row["address"]["gap_change_ms"]
                radio_phrasing.mark(rows, lines, out[:, 0], SR)
                samples = out[row["start_frame"]:row["end_frame"], 0]
                shaped = radio_phrasing.shape(samples, row, SR)
                self.assertEqual(row["phrasing"]["kind"], "address")
                self.assertEqual(len(shaped), len(samples))
                np.testing.assert_array_equal(shaped[samples == 0], samples[samples == 0])
                self.assertLessEqual(max(map(abs, reading.edges_db)), .75)
                self.assertLessEqual(abs(reading.wait_ms), 135)
        self.assertLess(gaps["samimi", "dost"], gaps["samimi", "ebeveyn"])
        self.assertLess(gaps["resmi", "ast"], gaps["resmi", "amir"])

    def test_directional_role_survives_alias_and_slot_changes_only_in_its_book(self):
        script, _ = dialogue("ebeveyn")
        script["cast"]["B"]["aliases"] = ["Kaptan"]
        first, roster = bind_cast(script, None, "model")
        self.assertNotIn("speech", first["cast"]["B"])
        again = play({"address": [{"name": "Deniz", "form": "şefkatli", "relation": "evlat"}]}, ("Kaptan", "Deniz"))
        again["cast"]["B"]["speech"] = {"address": [{"name": "Kaptan", "form": "samimi", "relation": "dost"}]}
        bound, _ = bind_cast(again, roster, "model")
        self.assertEqual(bound["cast"]["B"]["speech"], first["cast"]["A"]["speech"])
        self.assertEqual(bound["cast"]["A"]["speech"]["address"][0]["relation"], "evlat")
        self.assertEqual(bound["recording"]["voices"]["B"], first["recording"]["voices"]["A"])
        other, _ = bind_cast(play(None), None, "model")
        self.assertNotIn("speech", other["cast"]["A"])

    def test_new_observation_can_fill_an_old_card_without_changing_its_form(self):
        old, _ = example("mesafeli")
        old["cast"]["B"]["aliases"] = ["Kaptan"]
        _, roster = bind_cast(old, None, "model")
        script, _ = dialogue("ebeveyn")
        script["cast"]["A"]["speech"]["address"][0]["name"] = "Kaptan"
        habits.prepare(script["cast"], roster)
        self.assertEqual(script["cast"]["A"]["speech"]["address"],
                         [{"name": "Can", "form": "mesafeli", "relation": "ebeveyn"}])
        self.assertIn(address.manner("mesafeli").cue, record(script)[1]["direction"])
        self.assertNotIn("relation", mix(script)[2][1]["address"])

    def test_bad_or_conflicting_labels_fall_back_to_form(self):
        for bad in (None, ["dost"], "kuşku", "uydurma", {"role": "dost"}):
            script, _ = dialogue(bad)
            self.assertIn(address.manner("samimi").cue, record(script)[1]["direction"])
        script, _ = dialogue("ebeveyn")
        script["cast"]["B"]["aliases"] = ["Kaptan"]
        script["cast"]["A"]["speech"]["address"].append({"name": "Kaptan", "form": "samimi", "relation": "dost"})
        habits.prepare(script["cast"], None)
        self.assertEqual(script["cast"]["A"]["speech"]["address"], [{"name": "Can", "form": "samimi"}])

    def test_doubt_is_local_and_never_inferred_from_the_dialogue(self):
        script, lines = dialogue()
        before = deepcopy(script["cast"])
        lines[1]["direction"] = "Berrak söyle. Karşındakinden kuşkulan."
        self.assertIn(address.READINGS["mesafeli", "kuşku"].cue, record(script)[1]["direction"])
        self.assertEqual(mix(script)[2][1]["address"]["relation"], "kuşku")
        lines[1]["direction"] = "Berrak söyle. Haberden kuşkulan."
        self.assertNotIn("address", mix(script)[2][1])
        lines[1]["direction"] = "Berrak söyle. Karşındakinden kuşkulanma."
        self.assertNotIn("address", mix(script)[2][1])
        lines[1].update(direction="Berrak söyle. Yanıt ver.", text="Ondan kuşkulanıyordum.")
        self.assertEqual(mix(script)[2][1]["address"]["relation"], "dost")
        self.assertEqual(script["cast"], before)

    def test_group_requires_one_identifiable_listener(self):
        script, lines = dialogue()
        script["cast"]["C"] = {"name": "Ada", "aliases": ["Kaptan"], "delivery": "Açık söyle."}
        script["cast"]["A"]["speech"]["address"].append({"name": "Ada", "form": "resmi", "relation": "amir"})
        lines.append(turn("C", text="Bana uyar.", character="Ada"))
        self.assertIsNone(address.choose(*lines[:2], None, script, set("ABC")))
        lines[1]["text"] = "Kaptan, sabah gelirim."
        contact = address.choose(*lines[:2], None, script, set("ABC"))
        self.assertFalse(contact["reply"])
        self.assertEqual(contact["relation"], "amir")
        self.assertIn(address.performance(contact).cue, record(script)[1]["direction"])

    def test_priority_and_old_scripts(self):
        script, lines = dialogue()
        lines[1]["trust"] = {"name": "Can", "form": "temkinli"}
        self.assertIn(address.manner("temkinli").cue, record(script)[1]["direction"])
        del lines[1]["trust"]
        self.assertIsNone(address.choose(*lines, {"stage": "held"}, script, {"A", "B"}))
        for change in ({"direction": "Kırgınlığını duyur."}, {"direction": "Kılığını koru."},
                       {"emotion": "fear"}, {"perspective": "inner"}, {"action_frame": "reported"}):
            copy = deepcopy(script)
            copy["scenes"][0]["lines"][1].update(change)
            self.assertNotIn(address.READINGS["samimi", "dost"].cue, record(copy)[1]["direction"])
        del script["relationship_style"]
        self.assertIn(address.manner("samimi").cue, record(script)[1]["direction"])
        self.assertNotIn("relation", mix(script)[2][1]["address"])

    def test_listening_comparison_keeps_two_warm_readings_and_escapes_names(self):
        rows = [{"name": "Can", "radio_start_ms": 100}]
        for i, (name, relation) in enumerate((("Can", "dost"), ("<Ada>", "ebeveyn"), ("Can", "dost")), 1):
            rows.append({"name": "Deniz", "line": i, "radio_start_ms": i*2600,
                         "radio_end_ms": i*2600+2200,
                         "address": {"name": name, "form": "samimi", "reply": True, "relation": relation}})
        clips = list(radio_quality.address_clips(rows, {}))
        self.assertEqual(len(clips), 2)
        self.assertIn("samimi · dost", clips[0])
        self.assertIn("samimi · ebeveyn", clips[1])
        self.assertIn("&lt;Ada&gt;", clips[1])
