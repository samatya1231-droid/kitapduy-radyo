"""Follow a changing conversation from the actor's direction to the studio."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pilot
import pilot_mix
import radio_attunement
import radio_influence as influence
import radio_memory
import radio_outburst
import radio_studio
import scene_rehearsal
from test_tension import booth, plan, sample, turn
from test_turns import tone


def exchange(habit="kendini savunur", calm=True):
    data = sample("Beni neden dinlemedin!", "Benim de söyleyeceklerim var.",
                  "Sen niye böyle yaptın!", "Kendimi anlatacağım.", "Anlat bakalım.",
                  "Buradan başlayalım.", "Peki, anlat.", "Öyle yapalım.", habit=habit)
    data.update(outburst_style=radio_outburst.STYLE, attunement_style=radio_attunement.STYLE,
                memory_style=radio_memory.STYLE, scene_emotion_style=radio_memory.SCENE_STYLE,
                influence_style=influence.STYLE)
    lines = data["scenes"][0]["lines"]
    lines[2]["emotion"] = lines[4]["emotion"] = "anger"
    if calm:
        lines[5].update(direction="Onu yatıştır.", text="Seni dinliyorum.")
    return data


def roles(data):
    scene, = data["scenes"]
    return {i: key for i, (key, _, _) in influence.choices(data, scene, plan(data)).items()}


def rehearsal():
    data = scene_rehearsal._empty_chair()
    data["cast"]["B"]["speech"]["conflict"] = "kendini savunur"
    lines = exchange()["scenes"][0]["lines"]
    for line in lines:
        line["character"] = data["cast"][line["speaker"]]["name"]
    data["scenes"][0]["lines"] = lines
    return data


class InfluenceTests(unittest.TestCase):
    def test_pressure_rises_in_character_without_changing_the_first_reaction(self):
        for habit, first, second in (("kendini savunur", "defend", "stand"), ("çekinir", "flinch", "brace"),
                                     ("yatıştırır", "soothe", "anchor"), (None, "guarded", "firm")):
            with self.subTest(habit=habit):
                data = exchange(habit, calm=False)
                old = booth(dict(data, influence_style=None))
                directed = booth(data)
                self.assertEqual(directed[:3], old[:3])
                self.assertEqual(roles(data), {3: first, 5: second})
                self.assertLess(influence.READINGS[first].strength, influence.READINGS[second].strength)
                self.assertEqual([t["text"] for t in directed], [t["text"] for t in old])
                for i, key in ((3, first), (5, second)):
                    self.assertEqual(directed[i]["_influence"], key)
                    self.assertTrue(directed[i]["_expressive"])
                    cue = directed[i]["direction"]
                    self.assertEqual(cue.count(influence.READINGS[key].cue), 1)
                    self.assertIn("Tok ve berrak konuş.", cue)
                    self.assertIn("Son sözü tart.", cue)
                    self.assertLessEqual(len(cue), 250)

    def test_reassurance_changes_the_angry_actors_next_two_own_answers(self):
        data = exchange()
        self.assertEqual(roles(data), {3: "defend", 5: "anchor", 6: "ease", 8: "recover"})
        lines = data["scenes"][0]["lines"]
        del lines[1:5]
        self.assertEqual(roles(data), {2: "ease", 4: "recover"})
        for text in ("Sana inanmıyorum.", "Bana sakin ol deme.", "Yalan söylüyorsun.", "Beni rahat bırak.",
                     "Sana bir daha güvenmeyeceğim."):
            with self.subTest(text=text):
                lines[2].update(text=text)
                self.assertEqual(roles(data), {})

    def test_natural_reassurance_needs_matching_delivery(self):
        for text in ("Seni çok iyi anlıyorum.", "Ben yanındayım.", "Sizin yanınızdayım.", "Bunu birlikte çözeriz."):
            with self.subTest(text=text):
                data = exchange()
                answer = data["scenes"][0]["lines"][5]
                answer.update(text=text)
                self.assertEqual(roles(data).get(6), "ease")
                answer.update(direction="Ölçülü konuş.")
                self.assertNotIn(6, roles(data))

    def test_ambiguous_help_does_not_force_reconciliation(self):
        for changes in ({"direction": "Alayla söyle."}, {"text": "Seni anlıyorum ama yalan söyledin."},
                        {"text": "Sakin olma!"}, {"text": "Seni dinliyorum?"}, {"emotion": "neutral"},
                        {"text": "Özür dilerim."}, {"direction": "Yatıştırma, alay et."},
                        {"text": "Seni dinliyorum sanma."}, {"text": "Seni dinliyorum, ne saçmalıyorsun."}):
            with self.subTest(changes=changes):
                data = exchange()
                data["scenes"][0]["lines"][5].update(changes)
                self.assertEqual(roles(data), {3: "defend"})

    def test_pressure_requires_contiguous_direct_audible_speech(self):
        for changes in ({"action_frame": "reported"}, {"space": "telephone"}, {"perspective": "inner"},
                        {"emotion": "relief"}, {"direction": "Öfkeni belli etme."},
                        {"text": "Bana yalan söyledi!"}, {"pause_ms": 730}, {"after": "door_close"},
                        {"emotion_hold": True}, {"pause_ms": -75}):
            with self.subTest(changes=changes):
                data = exchange(calm=False)
                data["scenes"][0]["lines"][2].update(changes)
                self.assertEqual(roles(data), {})
        for actor in ("N", "C"):
            data = exchange(calm=False)
            data["scenes"][0]["lines"].insert(2, turn(actor, character="Zeynep"))
            self.assertNotIn(4, roles(data))

    def test_only_delivered_directions_are_saved_and_resume_is_stable(self):
        data = exchange()
        lines = data["scenes"][0]["lines"]
        lines[3]["direction"] = ("Karşındakinin tam karşısında dur ve pencerenin önündeki masaya bak. "
                                 "İlk cümleden sonra sağ elini masaya doğru uzat. Sonunda ona doğru dön.")
        self.assertEqual(roles(data)[3], "defend")
        lines[3]["influence"] = "stand"
        takes = pilot.recording_scenes(data, "single")
        influence.freeze(data, takes)
        self.assertNotIn("influence", lines[3])
        self.assertEqual(lines[6]["influence"], "ease")
        self.assertEqual([t["direction"] for t in takes[0]["lines"]],
                         [t["direction"] for t in pilot.recording_scenes(data, "single")[0]["lines"]])
        data.pop("influence_style")
        self.assertEqual(roles(data), {})
        self.assertFalse(any(t.get("_influence") for t in booth(data)))

    def test_stale_marks_and_overlaps_do_not_trigger_a_second_performance(self):
        data = exchange()
        influence.freeze(data, pilot.recording_scenes(data, "single"))
        data["scenes"][0]["lines"][3]["influence"] = "flinch"
        rows = [dict(line=n, acting=b, mode="scene") for n, b in enumerate(plan(data), 1)]
        rows[4]["_overlap"] = True
        influence.mark(data, rows)
        self.assertFalse(any((r.get("acting") or {}).get("influence") for r in rows))

    def test_rehearsal_and_final_mix_identify_the_actor_and_reply(self):
        with patch.dict(scene_rehearsal.SCENES, {"test": rehearsal}):
            script, takes = scene_rehearsal.prepare("test")
        lines = script["scenes"][0]["lines"]
        self.assertEqual(lines[6]["listening"], "take_in")
        keys = {i: t["influence"] for i, t in enumerate(lines) if t.get("influence")}
        self.assertEqual(keys, {3: "defend", 5: "anchor", 6: "ease", 8: "recover"})
        singles = pilot.recording_scenes(script, "single")
        self.assertEqual([t["direction"] for group in takes[0]["lines"] for t in group.get("turns", [group])],
                         [t["direction"] for t in singles[0]["lines"]])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            radio_studio.write(folder/"senaryo.json", script)
            for i in range(1, len(lines)+1):
                (folder/f"01-{i:02d}.pcm").write_bytes(tone(1300, .14, hz=180+i%2*45))
            pilot_mix.render(singles, folder, folder)
            radio_studio.render_studio(folder, theme="kapali")
            result = json.loads((folder/"zamanlama.json").read_bytes())
            rows = result["lines"]
            for i, key in keys.items():
                self.assertEqual(rows[i]["acting"]["influence"], key)
                self.assertEqual(rows[i]["acting"]["origin"], 1)
                self.assertEqual(rows[i]["phrasing"]["kind"], "tension")
                self.assertTrue(any(e.get("influence") == key for e in result["events"]))
            self.assertEqual(rows[6]["acting"]["from_line"], 6)
            self.assertEqual(rows[8]["acting"]["from_line"], 6)
            self.assertLess(rows[8]["acting"]["strength"], rows[6]["acting"]["strength"])
            self.assertEqual(rows[6]["listening"]["kind"], "take_in")
            label = influence.READINGS["recover"].label
            self.assertIn("Duru — "+label, (folder/"ses-kontrol.html").read_text("utf8"))
            self.assertIn(label, (folder/"dinle.html").read_text("utf8"))
