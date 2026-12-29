"""Reciprocal relationships, shared sentence direction, grouping and protected silence."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_address
import radio_completion as completion
import radio_habits
import radio_quality
import radio_rapport
import scene_rehearsal
from radio_rhythm import MS, SR
from test_completion import case, pair, story
from test_exchange import record, turn
from test_pacing import mix


def friends(script):
    script.update(completion_style=completion.FAMILIAR, relationship_style=radio_habits.RELATION_STYLE,
                  rapport_style=radio_address.RAPPORT_STYLE)
    for slot, target in ("AB", "BA"):
        script["cast"][slot].setdefault("speech", {})["address"] = [
            {"name": target, "form": "samimi", "relation": "dost"}]
    return script


def conversation(**options):
    return friends(story(tone="Ona dön.", **options))


def takes(script):
    return pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]


class FamiliarCompletion(unittest.TestCase):
    def test_rehearsal_uses_one_take_and_two_distinct_directions(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            s, scenes = scene_rehearsal.prepare("iki-cay")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        raw = scene_rehearsal._two_teas()["scenes"][0]["lines"]
        self.assertEqual([t["text"] for t in turns], [l["text"] for l in raw])
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertLessEqual(len(take["text"]), 450)
        self.assertTrue(all(len(t["direction"]) <= 250 and "Yaşın ve aksanın" in t["direction"] for t in turns))
        self.assertEqual([t.get("_finish_sentence") for t in turns], [None, None, None, "ritual", None, None])
        self.assertEqual(turns[2]["_offer_sentence"], "ritual")
        self.assertIn(completion.READINGS["ritual"].opening, turns[2]["direction"])
        self.assertIn(completion.READINGS["ritual"].ending, turns[3]["direction"])
        self.assertNotIn("Cümlesini tamamla", turns[3]["direction"])
        self.assertEqual(turns[2]["pause_ms"], 135)
        self.assertEqual(takes(s), scenes[0]["lines"])
        self.assertEqual([l["direction"] for l in record(s, "single")], [l["direction"] for l in turns])
        self.assertIn("tek kişinin sözünü bölme", pilot_gemini.PHYSICAL_GUIDE)

    def test_reciprocal_address_and_actor_aliases_are_book_specific(self):
        for a, b, want in (("dost", "dost", True), ("eş", "eş", True), ("kardeş", "kardeş", True),
                           ("evlat", "ebeveyn", True), ("kardeş", "dost", False), ("amir", "ast", False),
                           ("evlat", "evlat", False)):
            s = conversation()
            for role, relation in zip("AB", [a, b]):
                s["cast"][role]["speech"]["address"][0]["relation"] = relation
            s["cast"]["B"]["aliases"] = ["Deniz"]
            s["cast"]["A"]["speech"]["address"][0]["name"] = "DENİZ"
            self.assertEqual(record(s)[1].get("_finish_sentence"), "familiar" if want else "together")
        for change in ("one", "form", "outsider", "relation", "conflict"):
            s = conversation()
            actor = s["cast"]["B"]
            contact = actor["speech"]["address"][0]
            if change == "one":
                actor.pop("speech")
            elif change == "form":
                contact["form"] = "resmi"
            elif change == "outsider":
                contact["name"] = "Bir Başkası"
            elif change == "relation":
                contact.pop("relation")
            else:
                actor["speech"]["address"].append(dict(contact, relation="kardeş"))
            self.assertEqual(record(s)[1]["_finish_sentence"], "together", change)

    def test_story_order_and_reservations_override_a_warm_card(self):
        mutual = [dict(speaker=x, listener=y, state="close") for x, y in ("AB", "BA")]
        for initial, trust, expected in ((mutual, [], "familiar"), (mutual[:1], [], "together"),
                                         ([dict(mutual[0], state="reserved")], [], "together"),
                                         (mutual, [dict(speaker="B", listener="A", form="mesafeli")], "together")):
            s = conversation()
            if not trust and initial[0]["state"] == "close":
                for actor in s["cast"].values():
                    actor.pop("speech")
            s["rapport_start"] = initial
            radio_rapport.prepare(s, trust)
            s["rapport_end"] = mutual  # Future evidence cannot change an earlier cue.
            self.assertEqual(record(s)[1]["_finish_sentence"], expected)
        s = scene_rehearsal._two_teas()
        s["scenes"][0]["lines"][3]["completion_bond"] = "close"
        parsed = pilot_gemini._prepare_performances(s)
        self.assertNotIn("completion_bond", parsed["scenes"][0]["lines"][3])

    def test_only_a_clear_two_sided_clause_can_supply_a_missing_direction(self):
        for first, ending, expected in (("Şimdi çıkarsak…", "…son trene yetişiriz.", "familiar"),
                                        ("Bizim her zamanki…", "…iki çay, bir simit.", "ritual"),
                                        ("Şimdi çıkarsak…", "…Son trene yetişiriz.", None),
                                        ("Şimdi çıkarsak…", "…son trene yetişiriz?", None),
                                        ("Şimdi çıkarsak…", "…hayır, gitmeyiz.", None),
                                        ("Şimdi çıkarsak…", "…başka bir şey.", None),
                                        ("Bunu biliyorum…", "…birlikte gideriz.", None),
                                        ("Şimdi çıkarsak.", "Son trene yetişiriz.", None)):
            s = conversation(first=first, end=ending, cue="Karşılık ver.")
            self.assertEqual(record(s)[1].get("_finish_sentence"), expected, ending)
            s["completion_style"] = completion.STYLE
            self.assertNotIn("_finish_sentence", record(s)[1])

    def test_do_not_play_a_private_joke_over_distress_or_a_discovery(self):
        for change in ({"hurt": {"phase": "onset"}}, {"subtext": "fear"}, {"emotion": "doubt"},
                       {"knowledge": {"event": "learn", "topic": "saat"}}, {"action_frame": "reported"},
                       {"space": "telephone"}, {"before": "knock"}, {"pause_ms": -40},
                       {"direction": "Temkinli ol. Cümlesini tamamla."}):
            s = conversation()
            s["scenes"][0]["lines"][1].update(change)
            self.assertNotIn(record(s)[1].get("_finish_sentence"), ("familiar", "ritual"), change)
        for emotion, key in (("anger", "argument"), ("joy", "excited"), ("urgency", "urgent")):
            s = conversation()
            s["scenes"][0]["lines"][0]["emotion"] = emotion
            self.assertEqual(record(s)[1].get("_finish_sentence"), key)

    def test_boundary_moves_only_when_the_pair_fits_the_existing_two_takes(self):
        for n, expected in ((8, [5, 3]), (9, [5, 4]), (12, [6, 6])):
            s = conversation()
            lines = [turn("AB"[i % 2], "Sade söyle.", "Önümüzdeki masaya bıraktım.") for i in range(n)]
            for i, t in enumerate(pair(tone="Ona dön."), 5):
                lines[i].update({k: t[k] for k in ("direction", "text", "pause_ms")})
            s["scenes"][0]["lines"] = lines
            before = deepcopy(s)
            groups = takes(s)
            self.assertEqual([len(g["turns"]) for g in groups], expected)
            self.assertEqual([t["text"] for g in groups for t in g["turns"]], [l["text"] for l in lines])
            self.assertTrue(all(len(g["text"]) <= 450 for g in groups))
            self.assertEqual(s, before)
            s["completion_style"] = completion.STYLE
            self.assertEqual([len(g["turns"]) for g in takes(s)], [6, n-6])

    def test_stereo_and_acting_agree_and_keep_a_breath_or_uncertain_edge(self):
        for risk in ("none", "air", "uncertain"):
            data = case(tone="Ona dön.")
            s, _, rows, audio, _ = data
            friends(s)
            if risk == "air":
                audio[SR+40*MS:SR+120*MS, 1] = .002
            elif risk == "uncertain":
                rows[0]["reply_alignment"] = "uncertain"
            gaps = mix(data)
            if risk != "none":
                self.assertFalse(gaps, risk)
                continue
            self.assertEqual(len(gaps), 1)
            self.assertEqual(rows[1]["completion"]["final_ms"], record(s)[0]["pause_ms"])
            self.assertEqual(rows[1]["completion"]["tone"], "familiar")
            self.assertIn(completion.READINGS["familiar"].label, "".join(radio_quality.conversations(rows)))
