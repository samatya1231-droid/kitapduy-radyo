"""A reply should change only when the same speaker has heard the correction."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np
import pilot
import pilot_gemini
import radio_misread as repair
import radio_quality
import radio_rhythm
import scene_rehearsal as scene
from test_address import record
from test_cadence import pair

HURT = ["Bir telefon bekledim, Kerem.", "Niye kızıyorsun? Elimden geleni yaptım.",
        "Kızmadım. Kırıldım.", "Ben seni kızgın sandım. Keşke arasaydım."]
FEAR = ["Dönmeyeceksin sandım.", "Bana niye kızıyorsun?",
        "Kızgın değilim. Çok korktum.", "Korktuğunu anlamadım. Buradayım artık."]
WORRY = ["Gece boyunca kapıyı dinledim.", "Beni neden suçluyorsun?",
         "Seni suçlamıyorum. Merak ettim.", "Seni yanlış anladım. Gel, otur."]
DISTANCE = ["İyi, sen bilirsin.", "Neden bu kadar soğuksun?",
            "Senden vazgeçmedim. Sadece korkuyorum.", "Seni yanlış anlamışım. İstersen birlikte gideriz."]


def example(texts):
    s = scene._birthday()
    cues = ["Sade söyle.", "Ona dönüp karşılık ver.", "Kelimeyi tart.", "Ona bakarak konuş."]
    s["scenes"][0]["lines"] = [scene.turn(("Elif", "Kerem")[i % 2], text, cues[i])
                              for i, text in enumerate(texts)]
    with patch.dict(scene.SCENES, example=lambda: s):
        return scene.prepare("example")[0]


def production(s, guard="kendini savunur"):
    s.pop("tone_repairs_locked", None)
    s.update(reply_style=pilot.radio_reaction.REPLY_STYLE, attunement_style=pilot.radio_attunement.STYLE,
             rhythm_style=pilot.radio_habits.RHYTHM_STYLE)
    s["cast"]["B"]["speech"] = {"pace": "ölçülü", "conflict": guard}
    return record(s)


def timeline(s):
    return [dict(mode="scene", name=t["character"], scene=1, line=i+1, radio_start_ms=1000*i,
                 radio_end_ms=1000*i+820) for i, t in enumerate(s["scenes"][0]["lines"])]


class Misreading(unittest.TestCase):
    def test_delayed_recognition_is_in_both_joint_and_recovered_dialogue(self):
        s, scenes = scene.prepare("ayin-kaci")
        take, = scenes[0]["lines"]
        ts = take["turns"]
        self.assertEqual(len(ts), 6)
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual([t["text"] for t in ts], [t["text"] for t in scene._birthday()["scenes"][0]["lines"]])
        self.assertIn("Sana kızdığını san", ts[1]["direction"])
        self.assertIn("ilk izlenimindesin", ts[3]["direction"])
        self.assertIn("incindiğin", ts[4]["direction"])
        self.assertIn("Kırıldığını şimdi duy", ts[5]["direction"])
        self.assertNotIn("Kırıldığını şimdi duy", ts[3]["direction"])
        self.assertEqual(ts[5]["_tone_repair"]["span"], 6)
        self.assertEqual(ts[5]["_tone_repair"]["kind"], "hurt_anger")
        self.assertFalse(any("_pair_option" in t for t in ts))
        recovered = record(json.loads(json.dumps(s)))
        for before, after in zip(ts, recovered, strict=True):
            self.assertLessEqual(len(after["direction"]), 250)
            self.assertEqual(before["direction"], after["direction"])
            self.assertIn("Yaşın ve aksanın aynı kalsın.", after["direction"])

    def test_explicit_dialogue_needs_no_tag_with_full_book_settings(self):
        for texts, key in [(HURT, "hurt_anger"), (FEAR, "fear_anger"), (WORRY, "worry_blame"),
                           (DISTANCE, "fear_distance")]:
            with self.subTest(key=key):
                ts = production(example(texts))
                self.assertEqual(ts[-1]["_tone_repair"]["kind"], key)
                self.assertIn("kendini savun", ts[1]["direction"])
                self.assertIn(repair.READINGS[key].reply, ts[-1]["direction"])
                self.assertEqual([t["text"] for t in ts], texts)
                self.assertFalse(any(t.get("_reply_shape") for t in ts))

    def test_the_profile_changes_the_first_reaction(self):
        for trait, phrase in [("çekinir", "çekinerek gir"), ("yatıştırır", "yatıştırmaya çalış")]:
            ts = production(example(HURT), trait)
            self.assertIn(phrase, ts[1]["direction"])
            self.assertNotIn("kendini savun", ts[1]["direction"])
            self.assertIn("sertliği bırak", ts[-1]["direction"])

    def test_a_writer_can_flag_an_implicit_defence_but_not_invent_the_exchange(self):
        s = example(["Haber bekledim.", "Başka ne yapabilirdim?", "Kızmadım. Çok korktum.", "Bir dakika…"])
        self.assertNotIn("_tone_repair", production(s)[-1])
        lines = s["scenes"][0]["lines"]
        lines[-1]["reply_intent"] = "misread"
        self.assertEqual(production(s)[-1]["_tone_repair"]["kind"], "fear_anger")
        lines[2]["text"] = "Hayır. Çok korktum."
        self.assertNotIn("_tone_repair", production(s)[-1])

    def test_no_discovery_without_matching_words_and_evidence(self):
        s, _ = scene.prepare("ayin-kaci")
        for i, text in [(1, "Bugün salı mı?"), (4, "Kızmadım, Kerem."), (4, "Kızgınım ve kırıldım."),
                        (4, "Kızmadım. Kırıldım sanma."), (4, "Kızmadım. Belki acıkmışımdır."),
                        (5, "İnanmıyorum."), (5, "Seni yanlış anlamadım."), (3, "Seni yanlış anladım.")]:
            with self.subTest(text=text):
                test = deepcopy(s)
                test["scenes"][0]["lines"][i]["text"] = text
                self.assertFalse(any(t.get("_tone_repair") for t in production(test)))
        self.assertNotIn("_tone_repair", record(example(HURT[:-1]+["Çay ister misin?"]))[-1])

    def test_a_cut_a_new_partner_or_an_explicit_direction_cancels_the_whole_reading(self):
        s, _ = scene.prepare("ayin-kaci")
        for i, changes in [(1, {"action_frame": "reported"}), (2, {"speaker": "N", "perspective": "narration"}),
                           (0, {"perspective": "inner"}), (2, {"speaker": "B"}), (3, {"space": "telephone"}),
                           (2, {"pause_ms": 950}), (4, {"after": "knock"}), (3, {"emotion": "neutral"}),
                           (5, {"direction": "Alay ederek söyle."}), (5, {"direction": "Fısıldayarak söyle."}),
                           (4, {"direction": "Sözlerini özenle seçerek odanın öbür ucundaki arkadaşına dön, "
                                             "onu dikkatle dinledikten sonra düşünceni yavaşça ve net anlat."})]:
            with self.subTest(changes=changes):
                copy = deepcopy(s)
                copy["scenes"][0]["lines"][i].update(changes)
                ts = record(copy)
                self.assertFalse(any("_pair_option" in t or "_tone_repair" in t for t in ts))
                self.assertNotIn("Sana kızdığını san", ts[1]["direction"])
        s["scenes"][0]["lines"][2]["speaker"] = "C"
        self.assertEqual(repair.choices(s, s["scenes"][0], s["scenes"][0]["lines"], {"A", "B", "C"}), [])

    def test_writer_cannot_supply_internal_decisions_or_change_old_recordings(self):
        s = scene._birthday()
        s.update(tone_repairs_locked=True)
        s["scenes"][0]["lines"][-1].update(tone_repair={"kind": "fear_anger"}, _tone_repair={"kind": "hurt_anger"})
        s = pilot_gemini._prepare_performances(s)
        self.assertNotIn("tone_repairs_locked", s)
        line = s["scenes"][0]["lines"][-1]
        self.assertFalse({"tone_repair", "_tone_repair"} & line.keys())
        self.assertEqual(line["reply_intent"], "misread")
        self.assertIn("reply_intent=misread", pilot_gemini.acting_guide(2, "İki sahne.", 32, "final"))
        s, _ = scene.prepare("ayin-kaci")
        s["scenes"][0]["lines"][-1]["tone_repair"]["actor"] = "C"
        self.assertNotIn("_tone_repair", record(s)[-1])
        rows = timeline(s)
        repair.mark(s, rows)
        self.assertNotIn("tone_repair", rows[-1])
        s = example(HURT)
        del s["tone_repair_style"]
        self.assertNotIn("_tone_repair", record(s)[-1])

    def test_listen_to_the_whole_exchange_only_when_it_is_preserved(self):
        s, _ = scene.prepare("ayin-kaci")
        rows = timeline(s)
        repair.mark(s, rows)
        self.assertEqual(rows[-1]["tone_repair"]["from_line"], 5)
        clip, = radio_quality.repair_clips(rows)
        self.assertIn('data-start="0" data-end="5820"', clip)
        self.assertIn("Kırgınlığı öfke sandı", clip)
        self.assertNotIn("Sen de unuttun", clip)
        for key, value in [("_overlap", True), ("reply_alignment", "uncertain"), ("mode", "inner")]:
            rows = timeline(s)
            rows[2][key] = value
            repair.mark(s, rows)
            self.assertFalse(list(radio_quality.repair_clips(rows)))

    def test_recognition_pause_keeps_stereo_breaths_and_a_short_reaction_intact(self):
        s = example(HURT)
        full = timeline(s)
        repair.mark(s, full)
        for gap, breath in [(980, False), (980, True), (350, False)]:
            base, rows, _, meta = pair(*HURT[-2:], gap=gap)
            lines = s["scenes"][0]["lines"][-2:]
            script = dict(s, scenes=[dict(s["scenes"][0], lines=lines)])
            for i, row in enumerate(rows):
                row.update(name=lines[i]["character"], boundary="tek", group=i+1)
            rows[1]["tone_repair"] = dict(full[-1]["tone_repair"], from_line=1)
            if breath:
                base[990*radio_rhythm.MS:1000*radio_rhythm.MS, 1] = .009
            old = base.copy()
            result, _, gaps = radio_rhythm.arrange(base, rows, lines, meta, script=script)
            if breath or gap < 500:
                self.assertFalse(gaps)
            else:
                self.assertEqual([g.response for g in gaps], ["emotion_repair_hurt_anger"])
                self.assertGreater(gap-gaps[0].trim/radio_rhythm.MS, 590)
            np.testing.assert_array_equal(old[old != 0], result[result != 0])
