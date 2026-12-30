"""A change of subject isn't evidence that both people have made up."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_emotion
import radio_habits
import radio_hurt
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_smalltalk as talk
import radio_tension
import scene_rehearsal as scene
from test_lingering import timeline
from test_privacy import prepare, record
from test_rhythm import dialogue


def example(*changes):
    sample = scene._lemon()
    for i, change in changes:
        sample["scenes"][0]["lines"][i].update(change)
    return prepare(sample)


def parts(script):
    return [(t.get("smalltalk") or {}).get("kind") for s in script["scenes"] for t in s["lines"]]


class SmallTalkTests(unittest.TestCase):
    def test_two_tones_one_take_and_exact_replay(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, takes = scene.prepare("limon")
            take, = takes[0]["lines"]
            turns = take["turns"]
            self.assertEqual(takes, pilot.recording_scenes(json.loads(json.dumps(script)),
                                                           script["recording"]["model"]))
        for guide in (radio_habits.WRITE, radio_habits.PLAN):
            self.assertIn("Konuyu değiştirip ortamı yumuşat.", guide)
        self.assertEqual(parts(script), [None, None, "offer", "distant", "space", "open"])
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in scene._lemon()["scenes"][0]["lines"]])
        self.assertEqual([t["speaker"] for t in turns], list("BABABA"))
        for t in turns[2:]:
            direction = t["direction"]
            self.assertIn("Ses rengini koru", direction)
            self.assertIn(talk.READINGS[t["_smalltalk"]["kind"]].cue, direction)
            self.assertNotIn("Son sözü biraz daha rahat", direction)
            self.assertLessEqual(len(direction), 250)
        self.assertIn("«sen de»", turns[-1]["direction"])
        self.assertEqual(len(radio_hurt.prepare(deepcopy(script))), 1)

    def test_distinct_reactions_to_the_same_offer(self):
        for text, cue, response in (
                ("İstemem.", "Yakınlığa karşılık ver.", "distant"),
                ("Kalsın.", "Başını çevir.", "distant"),
                ("Olur.", "Gözlerine bak.", "careful"),
                ("Çok teşekkür ederim.", "Yakınlığa karşılık ver.", "careful"),
                ("Sen de otur, beraber içelim.", "Ona dön.", "open")):
            with self.subTest(text=text):
                script = example((3, dict(text=text, direction=cue)))
                self.assertEqual(parts(script)[3], response)
                self.assertEqual(parts(script)[4] == "space", response == "distant")

    def test_both_have_to_reciprocate(self):
        invite = (3, dict(text="Sen de otur, beraber içelim.", direction="Yakınlığa karşılık ver."))
        answer = (4, dict(text="Olur, ben de bir bardak alayım.", direction="Yakınlığa karşılık ver."))
        self.assertEqual(parts(example(invite, answer))[2:5], ["offer", "open", "meet"])
        self.assertNotIn("meet", parts(example(answer)))
        self.assertNotIn("meet", parts(example(invite, (4, dict(text="Olmaz, beraber içmeyelim.",
                                                                 direction="Yakınlığa karşılık ver.")))))
        self.assertNotIn("meet", parts(example(invite, (4, dict(text="Ben de bir bardak alayım.",
                                                                 direction="Alay ederek söyle.")))))

    def test_unrelated_subject_and_cast_use_the_same_path(self):
        sample = scene._lemon()
        for actor in sample["cast"].values():
            actor["name"] = {"Murat": "Cem", "Ece": "Elif"}[actor["name"]]
        lines = sample["scenes"][0]["lines"]
        for t in lines:
            t["character"] = {"Murat": "Cem", "Ece": "Elif"}[t["character"]]
        for line, text in zip(lines[2:], ("Defteri getireyim mi?", "Kalsın.", "Rafa koyuyorum.",
                                          "İstersen birlikte bakarız."), strict=True):
            line["text"] = text
        script = prepare(sample)
        self.assertEqual(parts(script)[2:], ["offer", "distant", "space", "open"])
        self.assertEqual(record(script)[4]["text"], "Rafa koyuyorum.")

    def test_checked_anger_remains_part_of_the_same_exchange(self):
        sample = scene._lemon()
        lines = sample["scenes"][0]["lines"]
        lines.insert(2, scene.turn("Murat", "Hâlâ kızgınım. Ne olduğunu anlamak istiyorum.",
                                   "Kırıldığını fark et.", emotion="anger"))
        lines.insert(3, scene.turn("Ece", "Şimdi konuşmak istemiyorum.", "Cevabını uzatma."))
        script = prepare(sample)
        self.assertTrue(record(script)[2].get("_checked_anger"))
        self.assertEqual(parts(script)[4:], ["offer", "distant", "space", "open"])
        self.assertEqual(script["scenes"][0]["lines"][-1]["smalltalk"]["origin"], 1)

    def test_no_argument_no_offer_or_protected_direction(self):
        for i, change in ((0, dict(emotion="neutral")), (1, dict(perspective="inner")),
                          (1, dict(pause_ms=820)), (1, dict(text="Özrünü kabul ediyorum.")),
                          (2, dict(direction="Sıradan bir soru sor.")), (2, dict(before="knock")),
                          (2, dict(emotion="fear")), (2, dict(direction="Alay ederek söyle.")),
                          (2, dict(text="Bunu unutmadım!")), (2, dict(action_frame="reported"))):
            with self.subTest(change=change):
                script = example((i, change))
                self.assertFalse(any(parts(script)))
                self.assertNotIn("Konuyu değiştirip ortamı yumuşat.", record(script)[2]["direction"])

    def test_no_spill_to_third_voice_new_room_or_new_conflict(self):
        for change in (dict(emotion="anger"), dict(pause_ms=-50), dict(space="street"),
                       dict(action_frame="reported"), dict(text="Beni yalnız bırak."),
                       dict(text="Özür dilerim."), dict(direction="Uzun bir duraklama yap.")):
            with self.subTest(change=change):
                script = example((3, change))
                self.assertFalse(any(parts(script)[3:]))
        sample = scene._lemon()
        sample["cast"]["C"] = dict(sample["cast"]["A"], name="Ayşe")
        sample["scenes"][0]["lines"][3]["character"] = "Ayşe"
        self.assertFalse(any(parts(prepare(sample))))
        sample = scene._lemon()
        first = sample["scenes"][0]
        sample["scenes"].append(dict(first, id="veranda", lines=first["lines"][3:], continues=True))
        first["lines"] = first["lines"][:3]
        self.assertFalse(any(parts(prepare(sample))[3:]))

    def test_only_a_recorded_and_aligned_exchange_can_guide_the_mix(self):
        script = example()
        for attr in (dict(_overlap=True), dict(reply_alignment="uncertain"), dict(name="Ayşe"),
                     dict(action_frame="reported"), dict(_intentional=True)):
            rows = timeline(script)
            rows[3].update(attr)
            talk.mark(script, rows)
            self.assertEqual(rows[2]["acting"]["smalltalk"], "offer")
            self.assertFalse(any((r.get("acting") or {}).get("smalltalk") for r in rows[3:]))
        del script["scenes"][0]["lines"][2]["smalltalk"]
        self.assertFalse(any(t.get("_smalltalk") for t in record(script)))
        rows = timeline(script)
        talk.mark(script, rows)
        self.assertFalse(any((r.get("acting") or {}).get("smalltalk") for r in rows))

    def test_mixing_preserves_the_break_and_marks_the_actual_speaker(self):
        script = example()
        lines = script["scenes"][0]["lines"]
        stereo, rows, _, meta = dialogue(*(t["text"] for t in lines))
        for row, line in zip(rows, lines, strict=True):
            row["name"] = line["character"]
        radio_emotion.mark(rows, script, planner=radio_tension.plan)
        talk.mark(script, rows)
        out, _, gaps = radio_rhythm.arrange(stereo, rows, lines, meta, script=script)
        np.testing.assert_array_equal(out[out.any(axis=1)], stereo[stereo.any(axis=1)])
        self.assertTrue(all(g.line < 3 for g in gaps))
        radio_phrasing.mark(rows, lines, out[:, 0], radio_rhythm.SR)
        for row in rows[2:]:
            self.assertEqual(row["_phrasing"][0], "tension")
        self.assertGreater(rows[3]["acting"]["strength"], rows[5]["acting"]["strength"])
        for r in rows:
            r.update(radio_start_ms=r["start_ms"]+500, radio_end_ms=r["end_ms"]+500)
        clip, = radio_quality.tension_clips(rows)
        self.assertIn("Ece — Mesafesini koruyor", clip)
        self.assertIn("Murat — Mesafeyi sezince üstelemiyor", clip)
        self.assertIn(f'data-end="{rows[-1]["radio_end_ms"]}"', clip)

    def test_old_versions_and_untrusted_metadata(self):
        sample = scene._lemon()
        sample["smalltalk_locked"] = True
        sample["scenes"][0]["lines"][0].update(smalltalk={"kind": "meet"}, _smalltalk="meet")
        cleaned = pilot_gemini._prepare_performances(sample)
        self.assertNotIn("smalltalk_locked", cleaned)
        self.assertNotIn("smalltalk", cleaned["scenes"][0]["lines"][0])
        self.assertNotIn("_smalltalk", cleaned["scenes"][0]["lines"][0])
        script = example()
        del script["smalltalk_style"]
        self.assertFalse(any(t.get("_smalltalk") for t in record(script)))
        rows = timeline(script)
        talk.mark(script, rows)
        self.assertNotIn("smalltalk", rows[2]["acting"])


if __name__ == "__main__":
    unittest.main()
