"""A character who knows can evade a question without disclosing anything."""

import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_context
import radio_emotion
import radio_habits
import radio_knowledge as info
import radio_pause
import radio_perception as sense
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_subtext as acting
import radio_tension
import scene_rehearsal
from radio_rhythm import MS, SR
from test_address import mix, record
from test_hidden_pause import dry
from test_knowledge import TOPIC, history, line, play
from test_radio_actions import setup


def exchange(text="Bilmiyorum. Bana hiç sormadı.", **kwargs):
    return [line("A", "Mektubu kim yazdı?", "ask", direction="Sor."),
            line("B", text, direction="Cevap ver.", subtext="deception", **kwargs)]


def direct(*scenes, state="known", modern=True):
    s = play(*scenes)
    s.update(subtext_style=acting.STYLE, hesitation_style=acting.HESITATION_STYLE,
             knowledge_start=history(state) if state else [])
    if modern:
        s.update(conceal_style=info.CONCEAL_STYLE, relationship_style=radio_habits.RELATION_STYLE)
    acting.prepare(s)
    info.prepare(s)
    acting.prepare_hesitations(s)
    info.freeze(s, pilot.recording_scenes(s, "single"))
    return s


def follow_up(question="Öyleyse anahtar neden sende?", *, denial=None, **extra):
    turns = exchange() if denial is None else denial
    reaction = line("A", question, direction="Sor.")
    turns.append(dict(reaction, **extra))
    script = direct(turns)
    script["perception_style"] = sense.STYLE
    sense.prepare(script, planner=radio_tension.plan)
    scenes = pilot.recording_scenes(script, "single")
    sense.freeze(script, scenes)
    return script, turns[-1], scenes[0]["lines"][-1]


class HearingTests(unittest.TestCase):
    def test_same_listener_only_and_no_new_fact_or_loss_of_trust(self):
        for text, extra in (("Öyleyse anahtar neden sende?", {}),
                            ("O zaman bu bileti nasıl buldun?", {}),
                            ("O hâlde bunu nereden biliyorsun?", {}),
                            ("Neden duraksadın?", {}), ("Emin misin?", {}),
                            ("İmza sana mı ait?", {"notices": "probe"})):
            with self.subTest(text=text):
                script, question, take = follow_up(text, **extra)
                self.assertEqual(question["perception"], {"kind": sense.HEARD_DENIAL, "source": 2, "played": True})
                self.assertEqual(take["text"], text)
                self.assertIn(sense.READINGS[sense.HEARD_DENIAL].cue, take["direction"])
                self.assertNotIn(TOPIC, take["direction"])
                self.assertNotIn("trust_end", script)
                self.assertEqual({x["name"]: x["state"] for x in script["knowledge_end"]},
                                 {"Can": "known", "Deniz": "asked"})

    def test_unrelated_questions_opt_out_and_other_intentions(self):
        for change in ({"question": "Öyleyse tren ne zaman kalkıyor?"}, {"notices": "miss"},
                       {"direction": "Hemen sor."}, {"direction": "Sesini yükselt, hesap sor."},
                       {"direction": "Sözüne inan.", "notices": "probe"}, {"direction": "Önce bekle."},
                       {"direction": "Kuşkulanmadan sor."}, {"direction": "Konuyu değiştir."},
                       {"emotion": "anger"}, {"space": "telephone"}, {"pause_ms": -100},
                       {"before": "knock"}, {"perspective": "inner"}, {"action_frame": "reported"},
                       {"question": "“Öyleyse anahtar neden sende?” diye sordu."},
                       {"question": "Asla!", "notices": "probe"}):
            with self.subTest(change=change):
                _, question, take = follow_up(**change)
                self.assertNotIn("perception", question)
                self.assertNotIn("_heard_denial", take)
        for denial in (exchange()+[line("N", "Saat çaldı.")], exchange()):
            if len(denial) == 2:
                denial[1].pop("subtext")
            self.assertNotIn("perception", follow_up(denial=denial)[1])

    def test_grouped_and_solo_takes_retain_the_directors_end_cue(self):
        s, scenes = scene_rehearsal.prepare("anahtar")
        turns = scenes[0]["lines"][0]["turns"]
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_heard_denial")], [4])
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_concealed")], [3])
        self.assertEqual(record(s)[4]["direction"], turns[4]["direction"])
        self.assertIn("cevabını bekle", turns[4]["direction"])
        self.assertIn("Yaşın ve aksanın aynı", turns[4]["direction"])
        self.assertLessEqual(len(turns[4]["direction"]), 250)
        self.assertIn("hafif kuşkuyla", turns[4]["direction"])
        self.assertEqual(turns[4]["perception"]["source"], 4)
        self.assertTrue(turns[4]["perception"]["played"])
        self.assertNotIn("perception", turns[2])

    def test_no_reaction_when_source_or_listener_cue_cannot_fit(self):
        long_note = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
        for i in (1, 2):
            lines = exchange()
            if i == 1:
                lines[1]["direction"] = long_note
            _, question, take = follow_up(denial=lines, direction=long_note if i == 2 else "Sor.")
            self.assertFalse(question["perception"]["played"])
            self.assertNotIn("_heard_denial", take)

    def test_studio_preserves_alibi_frame_and_breath_and_marks_the_two_lines(self):
        for breath in (False, True):
            s, _ = scene_rehearsal.prepare("anahtar")
            lines = s["scenes"][0]["lines"]
            rows, _, voice = setup([t["text"] for t in lines], seconds=2, group=1, boundary="tahmini",
                                   space="wood_room")
            for row, turn, frame in zip(rows, lines, radio_context.frames(s), strict=True):
                row.update(name=turn["character"], action_frame=frame)
                voice[row["start_frame"]+90*MS:row["end_frame"]-90*MS] = .11
            radio_emotion.mark(rows, s, planner=radio_tension.plan)
            base = np.column_stack((voice, voice))
            if breath:
                base[8*SR-80:8*SR+80, 1] = .02
            out, _, gaps = radio_rhythm.arrange(base, rows, lines, {"takes": [{"start": 0, "end": len(base)}]}, script=s)
            radio_phrasing.mark(rows, lines, out[:, 0], SR)
            self.assertEqual(rows[3]["action_frame"], "reported")
            self.assertEqual(rows[4]["_phrasing"][0], "perception")
            self.assertEqual([g.trim for g in gaps if g.line == 5], [] if breath else [-95*MS])
            np.testing.assert_array_equal(base[base != 0], out[out != 0])
            for row in rows:
                row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
            html = "".join(radio_quality.perception_clips(rows, {}))
            self.assertIn("Murat → Ece", html)
            self.assertIn("Tereddüdü sezdi", html)


class ConcealmentTests(unittest.TestCase):
    def test_rehearsal_identical_words_and_cast_only_second_answer_changes(self):
        script, scenes = scene_rehearsal.prepare("anahtar")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual(len(turns), 6)
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual(turns[1]["text"], turns[3]["text"])
        self.assertEqual(turns[1]["speaker"], turns[3]["speaker"])
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_concealed")], [3])
        self.assertIn("İlk cevaptan sonra", turns[3]["direction"])
        self.assertNotIn("tereddüt", turns[1]["direction"])
        self.assertIn("Yaşın ve aksanın aynı", turns[3]["direction"])
        self.assertTrue(all(len(t["direction"]) <= 250 and "kasayı açan kişi" not in t["direction"] for t in turns))
        lines = script["scenes"][0]["lines"]
        self.assertEqual(lines[3]["concealment"], {"listener": "Ece", "source": 3, "played": True})
        self.assertEqual(lines[3]["hesitation_after"], 1)
        self.assertEqual(list(radio_context.frames(script))[3], "reported")
        self.assertEqual(pilot.recording_scenes(script, script["recording"]["model"]), scenes)

    def test_requires_actual_prior_knowledge_and_intent(self):
        for state in (None, "asked", "suspects"):
            lines = exchange()
            direct(lines, state=state)
            self.assertNotIn("concealment", lines[1])
        for change in ({"subtext": None}, {"subtext": "fear"}, {"direction": "Tereddütsüz cevap ver."},
                       {"knowledge": {"topic": "kapı", "event": "know"}}, {"emotion": "anger"},
                       {"action_frame": "reported"}, {"perspective": "inner"}, {"space": "telephone"},
                       {"pause_ms": -50}, {"before": "knock"}, {"direction": "Kimliğini gizle."}):
            with self.subTest(change=change):
                lines = exchange()
                lines[1].update(change)
                s = direct(lines)
                self.assertNotIn("concealment", lines[1])
                self.assertNotIn("_possible_denial", lines[1])
                self.assertNotIn("_concealed", record(s)[1])
        for text in ("Bilmiyorum?", "Bilmiyorum ama öğrendim.", "“Bilmiyorum” dedi.",
                     "Bilmiyorum. Aslında biliyorum.", "Bilmiyorum…", "Sana söylemem.", "Sana ne?"):
            lines = exchange(text)
            direct(lines)
            self.assertNotIn("concealment", lines[1])

    def test_no_leakage_from_future_other_actor_other_topic_or_other_scene(self):
        learned = line("B", "Mektubu Selin yazdı.", "know", perspective="inner")
        q, denial = exchange()
        for scenes in (([q, denial, learned],), ([learned], [q], [denial]),
                       ([dict(learned, speaker="C", character="Ada")], [q, denial]),
                       ([learned], [dict(q, knowledge={"topic": "kapı", "event": "ask"}), denial]),
                       ([learned], [q, denial, line("C", "İyi.")]),
                       ([learned], [dict(q, space="telephone"), denial])):
            script = direct(*deepcopy(scenes), state=None)
            self.assertFalse(any(t.get("concealment") for sc in script["scenes"] for t in sc["lines"]))
        s = direct([learned], [q, denial], state=None)
        self.assertTrue(denial["concealment"]["played"])
        self.assertEqual({t["name"]: t["state"] for t in s["knowledge_end"]}, {"Can": "known", "Deniz": "asked"})
        self.assertNotIn("insight", denial)

    def test_actual_disclosure_stops_evasion_and_known_asker_is_not_a_naive_listener(self):
        q, denial = exchange("Bilmiyorum.")
        s = direct([q, denial], [line("B", "Mektubu Selin yazdı.", "reveal"), line("A", "Anladım.", "learn")],
                   exchange("Bilmiyorum."))
        self.assertIn("Söze girerken", record(s)[1]["direction"])
        self.assertNotIn("hesitation_after", denial)
        self.assertEqual(s["scenes"][-1]["lines"][0]["insight"]["kind"], "verify")
        self.assertNotIn("concealment", s["scenes"][-1]["lines"][1])
        self.assertEqual({t["state"] for t in s["knowledge_end"]}, {"known"})

    def test_same_scene_repetition_and_older_recording(self):
        lines = exchange("Bilmiyorum. Ben evdeyim. Başka birine sor.") + exchange()
        direct(lines)
        self.assertEqual(lines[1]["hesitation_after"], 1)
        self.assertNotIn("concealment", lines[3])
        old = direct(exchange(), modern=False)
        self.assertFalse(any(t.get("concealment") or t.get("_concealed") for t in record(old)))

    def test_studio_only_marks_a_delivered_cue_and_keeps_other_deception_clips(self):
        lines = exchange()
        s = direct(lines)
        row = mix(s)[2][1]
        self.assertEqual(row["subtext_manner"], acting.CONCEALED)
        row.update(radio_start_ms=3900, radio_end_ms=6200)
        other = dict(row, subtext_manner=None, radio_start_ms=100, radio_end_ms=2200)
        html = "".join(radio_quality.subtext_clips([other, row], {}))
        self.assertIn("Bildiğini saklıyor", html)
        self.assertIn("İnandırmaya çalışma", html)
        self.assertNotIn(TOPIC, html)
        lines[1]["concealment"]["played"] = False
        self.assertNotIn("subtext", mix(s)[2][1])

    def test_only_lengthen_measured_clean_word_gap_within_cap(self):
        _, rows, lines, base = dry("deception", quiet=180)
        row = rows[0]
        row.update(subtext="deception", subtext_manner=acting.CONCEALED, hesitation_after=1, mode="scene")
        self.assertFalse(list(radio_pause.hesitations(rows, lines, base, [])))
        row["_word_frames"] = [[0, SR], [1180*MS, 1500*MS], [1550*MS, 1850*MS], [1900*MS, 3*SR]]
        _, left, right, extra = next(radio_pause.hesitations(rows, lines, base, []))
        self.assertEqual((extra, right-left+extra), (65*MS, 245*MS))
        base[SR+90*MS, 1] = .02
        self.assertFalse(list(radio_pause.hesitations(rows, lines, base, [])))
