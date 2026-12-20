"""Speech edges, intentional pauses and directing decisions without API calls."""
from copy import deepcopy
import unittest

import numpy as np

import radio_interplay as ip
import radio_rhythm as rhythm
import scene_rehearsal
from radio_rhythm import MS
from test_emotion import turn
from test_interplay import project, record
from test_rhythm import dialogue


def show(*lines):
    return project(*lines, conversation_style=ip.CONVERSATION_STYLE)


def pair(kind, gap):
    question, reply, cue = {
        "stop": ("Kapıyı açayım mı?", "Dur. Bir dakika.", "Durdur."),
        "weigh": ("Sen olsan ne yapardın?", "Bilmiyorum, biraz beklerdim.", "Bir an düşün."),
        "hesitate": ("Sence ne yapalım?", "Ben… sanırım artık burada kalamam.", "Tereddütle cevap ver."),
    }[kind]
    _, rows, lines, _ = dialogue(question, reply)
    for line in lines:
        line["before"] = "none"
    lines[1]["direction"] = cue
    a, b = 1100*MS, (1100+gap)*MS
    samples = np.full((b+2300*MS, 2), .12, dtype=np.float32)
    samples[a:b] = 0
    if kind == "hesitate":
        samples[b+390*MS:b+570*MS] = 0
    for i, (l, r) in enumerate(((0, a), (b, len(samples)))):
        rows[i].update(start_frame=l, end_frame=r, start_ms=l//MS, end_ms=r//MS,
                       group=i+1, boundary="tek")
    meta = {"takes": [dict(start=0, end=a), dict(start=b, end=len(samples))]}
    return samples, rows, lines, meta


def mix(sample):
    return rhythm.arrange(*sample, script=show(*sample[2]))


class Conversation(unittest.TestCase):
    def test_stop_after_offer_preserves_same_take_and_sound_reaction(self):
        data, takes = scene_rehearsal.prepare()
        take, = takes[0]["lines"]
        reply = take["turns"][1]
        self.assertIn("hemen durdur", reply["direction"])
        self.assertIn("ürküntünün izi", reply["direction"])
        self.assertEqual(reply["_entrance"], "stop")
        self.assertLessEqual(len(reply["direction"]), 250)
        old = deepcopy(data)
        old.pop("conversation_style")
        prior = record(old)
        self.assertNotIn("_entrance", prior[1])
        self.assertEqual([r["text"] for r in prior], [r["text"] for r in take["turns"]])

    def test_stop_needs_a_real_offer_matching_actor_and_direction(self):
        first = turn("A", text="Ben açayım mı?", character="Ada")
        answer = turn("B", "Onu durdur.", "Dur, Ada.", character="Deniz")
        self.assertEqual(record(show(first, answer))[1]["_entrance"], "stop")
        for x, y in [(dict(text="Dün açtım mı?"), {}), (dict(pause_ms=480), {}),
                     (dict(after="knock"), {}), (dict(action_frame="reported"), {}),
                     ({}, dict(direction="Onu durdurma.")), ({}, dict(text="Dur, Kemal.")),
                     ({}, dict(space="telephone")), ({}, dict(perspective="inner")),
                     ({}, dict(direction="Sözünü kesmeden dinle."))]:
            self.assertNotIn("_entrance", record(show(dict(first, **x), dict(answer, **y)))[1])
        self.assertNotIn("_entrance", record(show(first, answer, turn("C")))[1])

    def test_authored_interruption_respects_critical_endings_and_negation(self):
        answer = turn("B", "Sözünü yarıda kes.", "Öyle olmadı!")
        for text, cut in (("Söylemek istediğim şu", True), ("Saati tam on", False),
                          ("Bunu söylemedim", False), ("Yanımda Ahmet", False)):
            lines = [turn("A", text=text), answer]
            saved = deepcopy(lines)
            directed = record(show(*lines))
            self.assertEqual(directed[0]["pause_ms"] < 0, cut)
            self.assertEqual(bool(directed[1].get("_protect_edge")), cut)
            self.assertEqual(saved, lines)
        for cue in ("Lafını bölme.", "Sözünü yarıda kesmeden dinle.", "Araya girme."):
            q = record(show(turn("A", text="Sana anlatacaktım—"), dict(answer, direction=cue)))
            self.assertTrue(q[1]["_wait"])
            self.assertNotIn("_handoff", q[1])
            self.assertGreaterEqual(q[0]["pause_ms"], 0)

    def test_solo_and_joint_agree_on_which_side_of_first_word_to_pause(self):
        for kind, expected in (("weigh", "Kısaca düşün"), ("hesitate", "İlk sözü geciktirme")):
            _, _, lines, _ = pair(kind, 200)
            data = show(*lines)
            for model in ("single", "gemini-3.8-flash-tts"):
                actor = record(data, model)[1]
                self.assertEqual(actor["_response"], kind)
                self.assertIn(expected, actor["direction"])
                self.assertEqual(actor["text"], lines[1]["text"])
                self.assertLessEqual(len(actor["direction"]), 250)
            for extra in ({"direction": "Tereddütsüz cevapla."}, {"before": "paper"},
                          {"action_frame": "reported"}, {"emotion": "neutral"}):
                changed = show(lines[0], dict(lines[1], **extra))
                self.assertNotIn(record(changed)[1].get("_response"), ("weigh", "hesitate"))

    def test_shortens_only_the_quiet_gap_and_retains_both_voices(self):
        sample = pair("stop", 560)
        base, rows, _, _ = sample
        out, meta, gaps = mix(sample)
        gap, = gaps
        self.assertEqual((gap.response, gap.trim), ("stop", 410*MS))
        self.assertEqual(meta["takes"][1]["start"], 1250*MS)
        self.assertEqual(rows[1]["start_frame"], 1250*MS)
        self.assertEqual(next(rhythm.events(gaps, 0))["removed_ms"], 410)
        self.assertFalse(list(rhythm.interruptions(rows, 0)))
        np.testing.assert_array_equal(base[base[:, 0] != 0], out[out[:, 0] != 0])

    def test_a_breath_on_either_side_and_uncertain_cuts_veto_the_splice(self):
        for channel in (0, 1):
            sample = pair("stop", 550)
            sample[0][1300*MS:1390*MS, channel] = .018
            self.assertFalse(mix(sample)[2])
        for change in (dict(_overlap=True), dict(boundary="tahmini"), dict(_intentional=True),
                       dict(_word_frames=[[0, 1110*MS]])):
            sample = pair("stop", 550)
            sample[1][0].update(change)
            self.assertFalse(mix(sample)[2])

    def test_thought_uses_one_break_and_no_retiming_of_the_words(self):
        for kind, extra, inside in (("weigh", 220, False), ("hesitate", 145, True)):
            sample = pair(kind, 190)
            base, rows, lines, _ = sample
            start = rows[1]["start_frame"]
            out, meta, gaps = mix(sample)
            gap, = gaps
            self.assertEqual((gap.response, gap.trim), (kind, -extra*MS))
            self.assertEqual(start + (0 if inside else extra*MS), rows[1]["start_frame"])
            self.assertEqual(gap.left > start, inside)
            self.assertEqual(meta["takes"][-1]["end"], len(out))
            self.assertEqual(next(rhythm.events(gaps, 0))["when"], "clause_gap" if inside else "bridge")
            np.testing.assert_array_equal(base[base[:, 0] != 0], out[out[:, 0] != 0])

    def test_existing_pause_or_ambiguous_ellipsis_stays_untouched(self):
        for kind in ("weigh", "hesitate"):
            self.assertFalse(mix(pair(kind, 620))[2])
        for kind in ("weigh", "hesitate"):
            sample = pair(kind, 190)
            base, rows = sample[:2]
            b = rows[1]["start_frame"]
            base[b+760*MS:b+950*MS] = 0
            self.assertFalse(mix(sample)[2])

    def test_word_marks_in_a_shared_take_and_retiming(self):
        sample = pair("stop", 560)
        base, rows, _, meta = sample
        a, b = rows
        a.update(boundary="tahmini", end_frame=1380*MS,
                 _word_frames=[[0, 510*MS], [530*MS, 800*MS], [810*MS, 1100*MS]])
        b.update(boundary="tahmini", group=1, start_frame=1380*MS,
                 _word_frames=[[280*MS, 830*MS], [900*MS, 1200*MS], [1210*MS, 1680*MS]])
        meta["takes"] = [dict(start=0, end=len(base))]
        out, adjusted, gaps = mix(sample)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(b["start_frame"]+b["_word_frames"][0][0], 1250*MS)
        self.assertEqual(adjusted["takes"][0]["end"], len(out))
