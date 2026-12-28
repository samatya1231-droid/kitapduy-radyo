"""A personal apology has an addressee and an unresolved ending."""
import json
import unittest

import numpy as np

import radio_exchange
import radio_quality
import radio_rethink as rt
import radio_rhythm
import scene_rehearsal
from radio_rhythm import MS
from test_address import record
from test_cadence import pair
from test_knowledge import line, play
from test_rethink import freeze


def project(*scenes):
    return dict(play(*scenes), rethink_style=rt.STYLE, apology_style=rt.APOLOGY_STYLE,
                turn_style=radio_exchange.STYLE)


def own():
    return line("A", "Sana haksızlık ettim.", direction=rt.FAULT_NOTE)


class Apology(unittest.TestCase):
    def test_shared_take_and_restored_solo_give_the_actor_the_same_notes(self):
        script, scenes = scene_rehearsal.prepare("bir-cumle")
        take, = scenes[0]["lines"]
        self.assertLessEqual(len(take["text"]), 450)
        turns = take["turns"]
        lines = script["scenes"][0]["lines"]
        self.assertEqual(script["cast"], scene_rehearsal.prepare("yillar-sonra")[0]["cast"])
        self.assertEqual([t["text"] for t in turns], [l["text"] for l in lines])
        self.assertEqual(turns[0]["text"], "Bir cümle yeterdi, Kerem.")
        self.assertIn("son hecesi net", turns[0]["direction"])
        self.assertTrue(all(len(t["direction"]) <= 250 for t in turns))
        self.assertEqual([t.get("_rethink", {}).get("kind") for t in turns],
                         [None, "own_fault", None, "halting_apology", None, None])
        self.assertEqual(lines[3]["rethink"], dict(kind="halting_apology", after_word=1,
                                                  target_ms=340, listener="Elif"))
        restored = record(json.loads(json.dumps(script)))
        for i in (1, 3):
            t = turns[i]
            self.assertTrue(t["_expressive"])
            self.assertIn("Yaşın ve aksanın aynı kalsın.", t["direction"])
            self.assertLessEqual(len(t["direction"]), 250)
            self.assertEqual(t["direction"], restored[i]["direction"])
            self.assertEqual(t["_rethink"], restored[i]["_rethink"])
            self.assertNotIn(rt.APOLOGY_NOTE, t["direction"])
            self.assertNotIn(rt.FAULT_NOTE, t["direction"])
        self.assertFalse(lines[4].get("trust_change") or lines[4].get("hurt"))

    def test_mistake_and_request_in_one_line(self):
        for text, cut in [("Seni kırdım. Özür dilerim.", 2), ("Can, seni yalnız bıraktım. Beni affet.", 4),
                          ("Çok pişmanım. Lütfen beni bağışla.", 2), ("Size yalan söyledim. Sizden özür dilerim.", 3)]:
            s = project([line("A", text), line("B", "Bana biraz zaman ver.")])
            a, b = record(s)
            self.assertEqual(a["_rethink"], dict(kind="halting_apology", after_word=cut,
                                                  target_ms=340, listener="Can"))
            self.assertEqual(a["text"], text)
            self.assertNotIn("_rethink", b)
            del s["apology_style"]
            self.assertNotIn("_rethink", record(s)[0])

    def test_hesitation_and_simple_apology_need_support(self):
        for text, kind in [("Özür dilerim.", "apology"), ("Ben… Beni affet.", "halting_apology")]:
            other = line("B", "Biliyorum.")
            sorry = line("A", text)
            s = project([own(), other, sorry])
            self.assertEqual(record(s)[2]["_rethink"]["kind"], kind)
            for scenes in [([other, sorry],), ([own(), other], [sorry, other]),
                           ([own(), other, line("A", "Söyle."), other, sorry],),
                           ([own(), line("N", "Ertesi sabah."), sorry, other],)]:
                final_scene = record(project(*scenes))[-len(scenes[-1]):]
                self.assertNotIn("_rethink", final_scene[scenes[-1].index(sorry)])
            sorry["direction"] = rt.APOLOGY_NOTE
            self.assertEqual(record(project([other, sorry]))[1]["_rethink"]["kind"], kind)

    def test_reason_stays_connected_and_a_question_needs_prior_responsibility(self):
        for phrase in ("Seni kırdığım için özür dilerim.", "Sana yalan söylediğim için beni affet.",
                       "Söylediklerim için sizden özür dilerim."):
            s = project([line("A", phrase), line("B", "Biliyorum.")])
            self.assertEqual(record(s)[0]["_rethink"]["target_ms"], 0)
        request = line("A", "Beni affedebilir misin?")
        s = project([own(), line("B", "Biliyorum."), request])
        self.assertEqual(record(s)[2]["_rethink"]["kind"], "apology")
        self.assertNotIn("_rethink", record(project([request, line("B", "Biliyorum.")]))[0])

    def test_keep_ambiguity_negation_and_directorial_priority(self):
        for text in ("Üzgünüm.", "Affet beni diye yalvardı.", "Seni kırmadım. Özür dilerim.",
                     "Özür dilerim ama sen başlattın.", "Seni kırdım mı?", "Seni kırdıysam özür dilerim.",
                     "Seni kırdım. Özür dilemiyorum.", "Seni kırdım. Özür dilerim, Ada.", "Pişman değilim.",
                     "Beni affeder misin?", "Özür dilerim, saat kaç?", "“Seni kırdım. Özür dilerim.”"):
            s = project([line("A", text, direction=rt.APOLOGY_NOTE), line("B", "Anladım.")])
            self.assertNotIn("_rethink", record(s)[0], text)
        for extra in (dict(direction="Alayla söyle."), dict(direction="Hemen söyle."), dict(pause_ms=-10),
                      dict(direction="Sesini yükseltip bağır."), dict(perspective="inner"),
                      dict(action_frame="reported"), dict(space="telephone"), dict(emotion="anger"),
                      dict(subtext="deception"), dict(after="paper"), dict(trust_change="lost")):
            s = project([line("A", "Seni kırdım. Özür dilerim.", **extra), line("B", "Anladım.")])
            self.assertNotIn("_rethink", record(s)[0], extra)

    def test_never_transfer_an_apology_or_a_saved_marker_to_another_person(self):
        s = project([line("A", "Can, seni kırdım.", direction=rt.FAULT_NOTE),
                     line("B", "Deniz, konuşalım."), line("A", "Özür dilerim, Ada."), line("C", "Olur.")])
        self.assertNotIn(2, rt.recalls(s, s["scenes"][0]))
        self.assertEqual(rt.recalls(s, s["scenes"][0])[0].listener, "Can")
        s = project([own(), line("B", "Biliyorum."), line("A", "Özür dilerim.")])
        freeze(s)
        s["scenes"][0]["lines"][2]["rethink"]["listener"] = "Ada"
        self.assertNotIn("_rethink", record(s)[2])

    def test_protect_shared_performance_and_pad_only_short_measured_silence(self):
        for gap, separate, breath, extra in [(260, True, False, 105), (620, True, False, 0),
                                             (260, True, True, 0), (800, False, False, 0), (260, False, False, 0)]:
            lines = [line("B", "Özür dilerim.", direction=rt.APOLOGY_NOTE), line("A", "Seni dinliyorum.")]
            s = project(lines)
            freeze(s)
            base, rows, _, meta = pair(*(t["text"] for t in lines), gap=gap)
            for i, r in enumerate(rows):
                r["name"] = lines[i]["character"]
                if separate:
                    r.update(boundary="tek", group=i+1)
            if breath:
                base[980*MS:1010*MS, 1] = .012
            original = base.copy()
            out, _, gaps = radio_rhythm.arrange(base, rows, lines, meta, script=s)
            self.assertEqual(len(out)-len(base), extra*MS)
            self.assertEqual([g.response for g in gaps], ["after_apology"] if extra else [])
            np.testing.assert_array_equal(out[out != 0], original[original != 0])
            self.assertNotIn("from_line", rows[0]["rethink"])

    def test_listen_to_the_actual_addressee_only(self):
        a = dict(name="Deniz", scene=1, line=1, mode="scene", radio_start_ms=500, radio_end_ms=2100,
                 rethink=dict(kind="apology", status="directed", listener="Can"))
        b = dict(name="Can", scene=1, line=2, mode="scene", radio_start_ms=2620, radio_end_ms=4200)
        self.assertIn('data-end="4200">Özrü ve cevabı dinle', "".join(radio_quality.rethink_clips([a, b])))
        for change in (dict(name="Ada"), dict(mode="narration"), dict(scene=2), dict(action_frame="reported")):
            self.assertNotIn("Özrü ve cevabı", "".join(radio_quality.rethink_clips([a, dict(b, **change)])))
