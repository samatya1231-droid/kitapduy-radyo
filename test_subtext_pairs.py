"""Offline tests of the same writer, joint take, solo recovery and stereo mix paths."""
import json
import unittest
from unittest.mock import patch

import numpy as np
import pilot_gemini
import radio_habits
import radio_quality
import radio_rhythm
import radio_subtext_pairs as pairs
import scene_rehearsal as scene
from test_address import record
from test_cadence import pair


def played(hint, reply, intent=None, **first):
    def example():
        script = scene._two_glasses()
        script["scenes"][0]["lines"] = [
            scene.turn("Elif", hint, "Sade söyle.", **first),
            scene.turn("Kerem", reply, "İçten söyle.", reply_intent=intent)]
        return script
    with patch.dict(scene.SCENES, example=example):
        s, takes = scene.prepare("example")
    turns = [t for take in takes[0]["lines"] for t in take.get("turns", [take])]
    return s, turns


class Listening(unittest.TestCase):
    def test_shared_guide_schema_and_untrusted_labels(self):
        self.assertIn("reply_intent", pilot_gemini.acting_guide(2, "Bir sahne.", 16, "final"))
        fields = pilot_gemini._SCENE_FIELDS["lines"]["items"]["properties"]
        self.assertEqual(set(fields["reply_intent"]["enum"]), set(pairs.READINGS) | {"misread", "routine"})
        self.assertNotIn("reply_intent", pilot_gemini._LINE_REQUIRED)
        for value in ("unknown", ["stay"], None, {"kind": "deflect"}):
            s = scene._two_glasses()
            s["scenes"][0]["lines"][4].update(reply_intent=value, heard_request={"kind": "stay"},
                                              _pair_answer="stay", _pair_option="oku")
            line = pilot_gemini._prepare_performances(s)["scenes"][0]["lines"][4]
            self.assertFalse({"reply_intent", "heard_request", "_pair_option", "_pair_answer"} & line.keys())

    def test_actors_share_a_decision_without_changing_the_words_or_voice(self):
        s, takes = scene.prepare("iki-bardak")
        take, = takes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in scene._two_glasses()["scenes"][0]["lines"]])
        self.assertEqual(turns[3]["_pair_hint"], "stay")
        self.assertIn("Ş sesini net söyle.", turns[3]["direction"])
        self.assertIn("Paltonu yerine as.", turns[4]["direction"])
        self.assertIn("Daveti fark et", turns[4]["direction"])
        self.assertEqual(len(turns), 6)
        self.assertEqual(turns[-1]["text"], "Hâlâ şekersiz mi içiyorsun?")
        self.assertLessEqual(len(take["text"]), 450)
        solo = record(json.loads(json.dumps(s)))
        for a, b in zip(turns, solo, strict=True):
            self.assertNotIn("_pair_option", a)
            self.assertLessEqual(len(a["direction"]), 250)
            self.assertEqual(a["direction"], b["direction"])
            self.assertIn("Yaşın ve aksanın aynı kalsın.", b["direction"])
        s["scenes"][0]["lines"][4]["heard_request"]["from"] = "C"
        self.assertFalse(any(t.get("_pair_hint") for t in record(s)))
        del s["subtext_pair_style"]
        self.assertNotIn("Daveti fark et", record(s)[4]["direction"])

    def test_a_book_specific_pace_does_not_rush_or_displace_the_decision(self):
        s, _ = scene.prepare("iki-bardak")
        s.update(rhythm_style=radio_habits.RHYTHM_STYLE, speech_style=radio_habits.STYLE)
        for pace, cue in radio_habits.PACE.items():
            s["cast"]["B"]["speech"] = {"pace": pace}
            answer = record(s)[4]
            self.assertEqual(answer["_pair_answer"], "stay")
            self.assertIn(cue, answer["direction"])
            self.assertNotIn("Çabuk karşılık ver", answer["direction"])

    def test_the_same_invitation_can_be_declined_and_the_same_question_can_be_evaded(self):
        for a, b, intent in [
                ("Çay hâlâ sıcak.", "Biraz daha kalayım.", "stay"),
                ("Çay hâlâ sıcak.", "Gitmem gerek.", "leave"),
                ("Dün gece neredeydin?", "Bu kahveyi sen mi yaptın?", "deflect"),
                ("Kapıyı kilitledin mi?", "İki kere kontrol ettim.", "reassure")]:
            with self.subTest(intent=intent):
                s, (hint, reply) = played(a, b, intent)
                self.assertEqual(hint.get("_pair_hint"), intent)
                self.assertEqual(reply.get("_pair_answer"), intent)
                self.assertIn(pairs.READINGS[intent].reply, reply["direction"])
                self.assertEqual(s["scenes"][0]["lines"][1]["heard_request"]["to"], "B")

    def test_an_unfinished_thought_is_not_necessarily_an_interruption(self):
        for a, b, key in [("Seni affetmek istiyorum ama…", "Bu kez ben beklerim, Elif.", "give_time"),
                          ("Bir şey söyleyecektim ama...", "Vaktim var.", "listen")]:
            s, (hint, reply) = played(a, b)
            self.assertNotIn("tereddütsüz", reply["direction"])
            self.assertEqual(hint["_pair_hint"], key)
            self.assertEqual(reply["_pair_answer"], key)
            self.assertEqual(record(s)[1]["_pair_answer"], key)

    def test_no_mind_reading_or_overwriting_explicit_staging(self):
        for a, b, label, settings in [
                ("Çay hâlâ sıcak.", "Bir çay daha içeyim.", None, {}),
                ("Çay hâlâ sıcak.", "Kalamam.", "stay", {}),
                ("Çay hâlâ sıcak.", "Kalayım ama sonra gitmem gerek.", "stay", {}),
                ("Kapıyı kilitledin mi?", "Kontrol ettim ama emin değilim.", "reassure", {}),
                ("Seni affetmek istiyorum ama…", "Beklerim sanma.", None, {}),
                ("Aklıma geldi ama…", "Vaktim var.", None, {}),
                ("Çay hâlâ sıcak.", "Biraz daha kalayım.", "stay", {"action_frame": "reported"}),
                ("Çay hâlâ sıcak.", "Biraz daha kalayım.", "stay", {"emotion": "neutral"}),
                ("Çay hâlâ sıcak.", "Biraz daha kalayım.", "stay", {"after": "knock"}),
                ("Çay hâlâ sıcak.", "Biraz daha kalayım.", "stay", {"pause_ms": 950}),
                ("Çay hâlâ sıcak.", "Biraz daha kalayım.", "stay", {"perspective": "inner"})]:
            with self.subTest(text=b, settings=settings):
                s, ts = played(a, b, label, **settings)
                self.assertFalse(any("_pair_hint" in t or "_pair_answer" in t for t in ts))
                self.assertNotIn("heard_request", s["scenes"][0]["lines"][1])

    def test_two_sided_or_neither_and_no_guessing_in_a_crowd(self):
        s, _ = scene.prepare("iki-bardak")
        a, b = s["scenes"][0]["lines"][3:5]
        self.assertFalse(pairs.choices(s, {}, [a, dict(b, action_frame="present")], {"A", "B", "C"}))
        long_note = ("Paltosunun yanında durup düşün. Bir elin kapının kolunda kalsın. "
                     "Pencereden sokağa bakarken konuşmaya başla. Yüzünü ona çevirerek bitir.")
        for field, value in [("direction", long_note),
                             ("direction", "Şaka yaparak söyle."), ("perspective", "narration"),
                             ("speaker", "A"), ("action_frame", "reported")]:
            with self.subTest(field=field):
                copy = json.loads(json.dumps(s))
                copy["scenes"][0]["lines"][4][field] = value
                self.assertFalse(any(t.get("_pair_hint") or t.get("_pair_answer") for t in record(copy)))

    def test_studio_audition_and_real_pauses(self):
        self.assertEqual(list(radio_quality.perception_clips([{}, {}], {})), [])
        for gap, breath in [(980, False), (980, True), (420, False)]:
            s, _ = played("Seni affetmek istiyorum ama…", "Bu kez ben beklerim, Elif.")
            lines = s["scenes"][0]["lines"]
            base, rows, _, meta = pair(*(t["text"] for t in lines), gap=gap)
            for i, r in enumerate(rows):
                r.update(name=lines[i]["character"], boundary="tek", group=i+1,
                         radio_start_ms=1000*i, radio_end_ms=1000*i+850)
            pairs.mark(s, rows)
            card, = radio_quality.perception_clips(rows, {})
            self.assertIn('data-start="0" data-end="1850"', card)
            self.assertIn("acele ettirmiyor", card)
            if breath:
                base[990*radio_rhythm.MS:1000*radio_rhythm.MS, 1] = .009
            old = base.copy()
            result, _, gaps = radio_rhythm.arrange(base, rows, lines, meta, script=s)
            if breath or gap < 500:
                self.assertFalse(gaps)
            else:
                self.assertEqual([g.response for g in gaps], ["emotion_subtext_give_time"])
                self.assertGreater(gap-gaps[0].trim/radio_rhythm.MS, 600)
            np.testing.assert_array_equal(old[old != 0], result[result != 0])
