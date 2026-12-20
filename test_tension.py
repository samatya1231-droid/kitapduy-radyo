"""A quarrel is a two-person event, not a permanent property of a voice."""
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_emotion
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_tension
import radio_timbre
from radio_rhythm import MS, SR
from test_emotion import turn
from test_impulse import booth
from test_listener import dialogue
from test_rhythm import dialogue as sound


def sample(*texts, habit="kendini savunur"):
    data = dialogue(habit)
    data["tension_style"] = radio_tension.STYLE
    for i, text in enumerate(texts):
        data["scenes"][0]["lines"].append(turn("AB"[i%2], text=text, character=("Mert", "Ada")[i%2]))
    return data


def plan(data):
    return [b for scene in radio_tension.plan(data) for b in scene]


def mix():
    data = sample("Anlat bakalım.", "Her şeyi anlatacağım.", "Peki.")
    lines = data["scenes"][0]["lines"]
    stereo, rows, _, meta = sound(*(t["text"] for t in lines))
    for row, line in zip(rows, lines, strict=True):
        row["name"] = line["character"]
    radio_emotion.mark(rows, data, planner=radio_tension.plan)
    for index in range(1, len(lines)):
        stereo[index*SR-300*MS:index*SR+300*MS] = .12
        stereo[index*SR-120*MS:index*SR+120*MS] = 0
    return data, (stereo, rows, lines, meta)


class TensionTests(unittest.TestCase):
    def test_each_person_has_three_own_replies_and_one_direction(self):
        data = sample("Devam et.", "Mektubu buldum.", "Masada duruyordu.", "Evet.",
                      "Sonra anlat.", "Yarın görüşelim.", "Peki.", "Hoşça kal.")
        original = deepcopy(data)
        beats = plan(data)
        self.assertEqual(beats[0]["emotion"], "anger")
        self.assertIsNone(beats[1])
        for start, role in ((2, "anger"), (3, "defend")):
            replies = beats[start:start+6:2]
            self.assertEqual([b["strength"] for b in replies], [.86, .52, .24])
            self.assertTrue(all(b["role"] == role and b["origin"] == 1 for b in replies))
            self.assertEqual([b["from_line"] for b in replies], [start-1, start+1, start+3])
        self.assertEqual(beats[8:], [None, None])
        spoken = booth(data)
        single = pilot.recording_scenes(data, "single")[0]["lines"]
        for i in (2, 3, 4, 5):
            cue = radio_emotion.note(beats[i])
            self.assertEqual(spoken[i]["direction"].count(cue), 1)
            self.assertIn(cue, single[i]["direction"])
            self.assertLessEqual(len(spoken[i]["direction"]), 250)
            self.assertEqual(spoken[i]["text"], data["scenes"][0]["lines"][i]["text"])
        self.assertEqual(original, data)

    def test_soothing_a_partner_is_not_instant_forgiveness(self):
        def replies(habit):
            return plan(sample("Anlat.", "Peki.", habit=habit))[2:]
        firm, soft = replies("kendini savunur"), replies("yatıştırır")
        self.assertGreater(firm[0]["strength"], soft[0]["strength"])
        self.assertGreater(soft[0]["strength"], 0)
        self.assertEqual(soft[1]["role"], "soothe")
        self.assertEqual(replies("çekinir")[1]["role"], "flinch")

    def test_apology_softens_both_until_accepted_then_no_anger_rebound(self):
        data = sample("Özür dilerim.", "Bir an bana kulak ver.", "Seni dinliyorum.",
                      "Özrünü kabul ediyorum.", "Peki.", "Yarın görüşürüz.")
        beats = plan(data)
        self.assertEqual([b["phase"] for b in beats[2:6]], ["apology", "heard_apology", "carry", "accepted"])
        self.assertLess(beats[3]["strength"], .5)
        self.assertEqual(beats[5]["stage"], "release")
        self.assertEqual(beats[6:], [None, None])
        early = sample("Özür dilerim.", "Sorun değil.", "Peki.")
        self.assertIsNone(plan(early)[-1])
        self.assertNotIn("Öfke", booth(early)[-1]["direction"])
        immediate = dialogue(answer="Özür dilerim.")
        self.assertNotIn("from_line", plan(immediate)[1])

    def test_rejection_and_new_outburst(self):
        data = sample("Özür dilerim.", "Özrünü kabul etmiyorum.", "Peki.")
        beats = plan(data)
        self.assertEqual(beats[3]["phase"], "rejected")
        self.assertGreater(beats[3]["strength"], beats[2]["strength"])
        self.assertEqual(beats[4]["role"], "guarded")
        data = sample("Peki.", "Beni neden dinlemedin!", "Seni dinliyorum.", "Anlatacağım.")
        data["scenes"][0]["lines"][3]["emotion"] = "anger"
        self.assertEqual(plan(data)[5]["origin"], 4)
        self.assertEqual(plan(data)[5]["role"], "anger")

    def test_no_false_resolution_from_questions_quotation_or_same_speaker(self):
        for text in ("Özür dilerim?", "Özür dilerim ama sen de beni dinle.", "Özür dilemiyorum.",
                     "“Özür dilerim.”", "Özür dilerim, dedi.", "Sorun değil."):
            beats = plan(sample(text, "Peki."))
            self.assertNotIn((beats[2] or {}).get("phase"), ("apology", "accepted"), text)
        data = sample("Özür dilerim.", "Sorun değil.", "Peki.")
        data["scenes"][0]["lines"][3].update(speaker="A", character="Mert")
        self.assertNotEqual((plan(data)[3] or {}).get("phase"), "accepted")

    def test_only_these_two_people_and_connected_time(self):
        data = sample("Bir dakika.", "Elbette.")
        lines = data["scenes"][0]["lines"]
        lines.insert(2, turn("N", text="Mert başını çevirdi."))
        self.assertEqual(plan(data)[3]["replies"], 1)
        data["scenes"].append({"continues": True, "lines": lines[3:]})
        del lines[3:]
        self.assertEqual(plan(data)[3]["replies"], 1)
        copy = deepcopy(data)
        copy["scenes"][1]["continues"] = False
        self.assertIsNone(plan(copy)[3])
        for other in (turn("N", text="Ertesi sabah."), turn("C", character="Can"),
                      turn("B", character="Ada", action_frame="reported"),
                      turn("B", character="Ada", perspective="inner")):
            data = sample("Anladım.", "Evet.")
            data["scenes"][0]["lines"].insert(2, other)
            self.assertFalse(any(b and b.get("source") == "exchange" for b in plan(data)[3:]))

    def test_do_not_override_sustained_or_authored_emotion(self):
        for change in ({"emotion": "neutral"}, {"emotion": "relief"}, {"emotion": "joy"},
                       {"direction": "Fısıldayarak konuş."}, {"direction": "Hemen cevap ver."}):
            data = sample("Peki.", "Anlatıyorum.")
            data["scenes"][0]["lines"][2].update(change)
            self.assertNotEqual((plan(data)[2] or {}).get("source"), "exchange")
        data = sample("Beni dinle.", "Anlatacağım.")
        data["scenes"][0]["lines"][0]["emotion_hold"] = True
        self.assertTrue(plan(data)[2]["unresolved"])
        self.assertEqual(plan(data)[2]["emotion"], "anger")

    def test_legacy_resume_does_not_receive_new_directions_or_new_groups(self):
        data = sample("Bir dakika.", "Peki.")
        prior = deepcopy(data)
        prior.pop("tension_style")
        before = booth(prior)
        newer = booth(data)
        self.assertNotEqual(before[2]["direction"], newer[2]["direction"])
        self.assertEqual([t["text"] for t in before], [t["text"] for t in newer])
        self.assertEqual(before, booth(prior))
        self.assertNotIn("exchange", str(before))

    def test_one_verified_gap_word_clock_and_softening_voice(self):
        data, args = mix()
        original, rows, lines, _ = args
        rows[2]["_word_frames"] = [[150*MS, 250*MS], [410*MS, 680*MS]]
        result, meta, gaps = radio_rhythm.arrange(*args, script=data)
        self.assertEqual([(g.line, g.response) for g in gaps], [(3, "settle")])
        self.assertEqual(rows[2]["acting"]["pause_added_ms"], 145)
        self.assertEqual(meta["takes"][0]["end"], len(result))
        self.assertEqual(rows[2]["start_frame"]+rows[2]["_word_frames"][0][0], 2*SR+295*MS)
        np.testing.assert_array_equal(result[result[:,0]!=0], original[original[:,0]!=0])
        radio_phrasing.mark(rows, lines, result[:,0], SR)
        for row in rows[2:]:
            self.assertTrue(radio_timbre.expressive(row))
            self.assertEqual(row["_phrasing"][0], "tension")
            dry = result[row["start_frame"]:row["end_frame"],0]
            shaped = radio_phrasing.shape(dry, row, SR)
            self.assertFalse(shaped[dry == 0].any())
        self.assertGreater(rows[2]["phrasing"]["parts"][0][-1], rows[4]["phrasing"]["parts"][0][-1])

    def test_listening_card_and_stereo_safety(self):
        data, args = mix()
        src, rows, _, _ = args
        src[SR*2:SR*2+MS*60,1] = .035
        self.assertIs(radio_rhythm.arrange(*args, script=data)[0], src)
        rows[0]["name"] = "<Mert>"
        for r in rows:
            r.update(radio_start_ms=r["start_ms"]+900, radio_end_ms=r["end_ms"]+900)
        card, = radio_quality.tension_clips(rows)
        self.assertIn("&lt;Mert&gt; ve Ada", card)
        self.assertIn('data-start="820" data-end="5900"', card)
        self.assertIn("Gerilim azalıyor", card)
