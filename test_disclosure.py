"""No microphone or provider needed. Use the same exchange in the booth and on the mix bus."""

import unittest
from copy import deepcopy

import radio_disclosure as disclosure
import radio_knowledge
import radio_pacing
import radio_quality
from radio_rhythm import MS, SR
from test_impulse import booth
from test_pacing import mix, recording
from test_reply_mix import turn

TOPIC = "eksik sayfa"


def passage():
    lines = [turn("A", "İtiraf et.", "O sayfayı ben kopardım.", pause_ms=190),
             turn("B", "Yüzüne bak.", "Bunu bilmiyordum.", pause_ms=170),
             turn("A", "Bakışını kaldır.", "Evet, bendim.", pause_ms=175),
             turn("B", "Ona sor.", "Bunu bana neden söylemedin?", pause_ms=170)]
    lines[0]["knowledge"] = {"event": "reveal", "topic": TOPIC}
    lines[1]["knowledge"] = {"event": "learn", "topic": TOPIC}
    return lines


def sample(lines=None, gap=310, **kwargs):
    return recording(lines or passage(), gap, disclosure_style=disclosure.STYLE, **kwargs)


def kinds(data):
    return [disclosure.reading(data[0], line) for line in data[1]]


class DisclosureTests(unittest.TestCase):
    def test_actor_receives_and_recovers_once_on_the_next_linked_turn(self):
        lines = passage()
        lines.extend(deepcopy(lines[-2:]))
        data = sample(lines)
        script = data[0]
        self.assertEqual(kinds(data), [None, "admission", None, "reflection", None, None])
        saved = deepcopy(script)
        radio_pacing.prepare(script)
        cast = booth(script)
        self.assertEqual(script, saved)
        self.assertEqual([t["text"] for t in cast], [t["text"] for t in lines])
        self.assertEqual([t["speaker"] for t in cast], [t["speaker"] for t in lines])
        for i in (1, 3):
            cue, _ = disclosure.performance(script, lines[i])
            self.assertIn(cue, cast[i]["direction"])
            self.assertTrue(cast[i]["direction"].startswith(script["cast"]["B"]["delivery"]))
            self.assertIn(lines[i]["direction"], cast[i]["direction"])
            self.assertLessEqual(len(cast[i]["direction"]), 250)
            self.assertTrue(cast[i]["_expressive"])
            self.assertNotIn(TOPIC, cast[i]["direction"])
            self.assertNotIn(cue, cast[i+1]["direction"])
            self.assertNotIn(radio_knowledge.READINGS["discover"].cue, cast[i]["direction"])
        self.assertNotIn("_handoff", cast[3])

    def test_actual_pauses_and_review_in_one_clip(self):
        data = sample()
        gaps = mix(data)
        rows = data[2]
        self.assertEqual([g.response for g in gaps if g.response.startswith("pace_")],
                         ["pace_admission", "pace_reflection"])
        self.assertEqual(len({g.line for g in gaps}), len(gaps))
        self.assertEqual(rows[1]["pace_turn"]["final_ms"], 490)
        self.assertEqual(rows[3]["pace_turn"]["final_ms"], 376)
        [clip] = radio_quality.pace_clips(rows)
        self.assertIn("İtirafı ilk kez duyuyor", clip)
        self.assertIn("İtirafın ardından toparlanıyor", clip)
        self.assertIn(f'data-start="{rows[0]["radio_start_ms"]}"', clip)
        self.assertIn(f'data-end="{rows[-1]["radio_end_ms"]}"', clip)

    def test_actor_card_changes_intake_without_two_delays(self):
        values, cues = [], set()
        for trait in ("kolay irkilir", "soğukkanlı", "temkinli"):
            data = sample(passage()[:2], gap=410)
            script, lines, rows, *_ = data
            script["cast"]["B"]["speech"]["surprise"] = trait
            cues.add(booth(script)[1]["direction"])
            mix(data)
            values.append(rows[1]["pace_turn"]["final_ms"])
            self.assertEqual(lines[1]["insight"]["kind"], "discover")
            self.assertLessEqual(values[-1], 410 + 180)
        self.assertEqual(values, [410, 475, 565])
        self.assertEqual(len(cues), 3)

    def test_confirmation_question_needs_a_real_link_to_the_disclosure(self):
        lines = passage()
        lines[1]["text"] = "Gerçekten mi?"
        lines[3]["text"] = "Peki neden?"
        data = sample(lines)
        self.assertEqual(kinds(data), [None, "admission", None, "reflection"])
        for i in (1, 3):
            self.assertIn(disclosure.performance(data[0], lines[i])[0], booth(data[0])[i]["direction"])
        lines[1]["knowledge"]["topic"] = "başka konu"
        self.assertFalse(any(kinds(sample(lines))))

    def test_do_not_assume_surprise_from_a_known_or_anticipated_fact(self):
        for state in ("known", "suspects"):
            data = sample(knowledge_start=[{"name": "B", "topic": TOPIC, "state": state}])
            self.assertFalse(any(kinds(data)))
            self.assertIn(data[1][1]["insight"]["kind"], ("recognize", "weigh"))

    def test_unannotated_admission_needs_two_sided_evidence(self):
        lines = passage()
        for line in lines:
            line.pop("knowledge", None)
        self.assertEqual(kinds(sample(lines))[1], "admission")
        lines[1]["text"] = "Yarın konuşuruz."
        self.assertFalse(any(kinds(sample(lines))))
        lines[1]["text"] = "Bunu bilmiyordum."
        lines[0]["direction"] = "Cevap ver."
        self.assertFalse(any(kinds(sample(lines))))
        lines[0]["text"] = "İtiraf ediyorum, sayfayı ben kopardım."
        self.assertEqual(kinds(sample(lines))[1], "admission")

    def test_abstain_on_acted_lies_private_words_and_priority_directions(self):
        for pos, change in (
            (0, {"direction": "İtiraf et gibi yap."}), (0, {"text": "Sana söyleyemem."}),
            (0, {"text": "Belki ben yaptım."}), (0, {"text": "O sayfayı ben mi kopardım?"}),
            (0, {"action_frame": "reported"}), (0, {"perspective": "inner"}),
            (0, {"pause_ms": 850}), (0, {"after": "door_open"}), (0, {"space": "telephone"}),
            (1, {"text": "Zaten biliyordum."}), (1, {"direction": "Sözünü kes."}),
            (1, {"direction": "Hemen cevap ver."}), (1, {"trust": {"name": "A", "form": "temkinli"}}),
            (1, {"subtext": "deception"}), (1, {"emotion": "fear"}), (1, {"before": "knock"}),
            (1, {"music_cue": "sting_bridge"}), (1, {"direction": "Kılığında konuş."}),
        ):
            with self.subTest(change=change):
                lines = passage()
                lines[pos].update(change)
                self.assertFalse(any(kinds(sample(lines))))

    def test_stop_on_different_topic_listener_or_scene(self):
        for pos, change in (
            (2, {"text": "Çay hazır."}), (2, {"text": "Hayır."}), (2, {"pause_ms": 720}),
            (2, {"knowledge": {"event": "reveal", "topic": "ikinci mektup"}}),
            (3, {"text": "Bunu alır mısın?"}), (3, {"text": "Yola çıkalım."}),
            (3, {"emotion": "anger"}), (3, {"direction": "Şaşkınlıkla bağır."}),
        ):
            with self.subTest(change=change):
                lines = passage()
                lines[pos].update(change)
                self.assertEqual(kinds(sample(lines)), [None, "admission", None, None])
        data = sample()
        script, lines = data[:2]
        script["scenes"] = [{"lines": lines[:2]}, {"lines": lines[2:]}]
        radio_pacing.prepare(script)
        self.assertEqual(kinds(data), [None, "admission", None, None])
        data = sample()
        data[1][3].update(speaker="C", character="C")
        data[0]["cast"]["C"] = {"name": "C"}
        radio_pacing.prepare(data[0])
        self.assertFalse(any(kinds(data)))

    def test_leave_a_real_pause_breath_word_or_uncertain_cut_alone(self):
        for case in ("long", "left", "right", "word", "estimate", "overlap", "rest"):
            with self.subTest(case=case):
                data = sample(passage()[:2], gap=670 if case == "long" else 230)
                _, _, rows, audio, _ = data
                if case in ("left", "right"):
                    audio[SR-70:SR+70, int(case == "right")] = .04
                if case == "word":
                    rows[1]["_word_frames"] = [[45*MS, 650*MS]]
                if case == "estimate":
                    rows[1].update(group=rows[0]["group"], boundary="tahmini")
                if case == "overlap":
                    rows[1]["_overlap"] = True
                if case == "rest":
                    audio[SR+350*MS:SR+680*MS] = 0
                self.assertFalse(mix(data))
                self.assertNotEqual(rows[1]["pace_turn"]["status"], "changed")

    def test_older_production_does_not_receive_new_notes(self):
        script, lines, *_ = sample()
        del script["disclosure_style"]
        radio_pacing.prepare(script)
        self.assertFalse(any(line.get("pace_turn") for line in lines))
        self.assertIn(radio_knowledge.READINGS["discover"].cue, booth(script)[1]["direction"])
        self.assertEqual(booth(script)[3]["_handoff"], "press")
