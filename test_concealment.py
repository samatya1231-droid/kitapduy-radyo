"""A character who knows can evade a question without disclosing anything."""

import unittest
from copy import deepcopy

import pilot
import radio_context
import radio_habits
import radio_knowledge as info
import radio_pause
import radio_quality
import radio_subtext as acting
import scene_rehearsal
from radio_rhythm import MS, SR
from test_address import mix, record
from test_hidden_pause import dry
from test_knowledge import TOPIC, history, line, play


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
