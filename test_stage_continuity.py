import json
import unittest
from copy import deepcopy

import numpy as np

import radio_context
import radio_foley
import radio_motion
import radio_quality
from radio_studio import SR, find_speech_valleys, linked_stage, score
from test_radio_actions import setup


def stage(parts, *, continuous=(), manual=None, foley=False):
    rows, lines, voice = setup([p.get("text", "Buradayım.") for p in parts], seconds=2,
                               name="Deniz", space="wood_room", boundary="tek", measure=None)
    for r, line, part in zip(rows, lines, parts, strict=True):
        r.update(part)
        line.update(part)
        if r["mode"] == "narration":
            line["speaker"] = "N"
        r["group"] = r["line"]
        r["radio_start_ms"], r["radio_end_ms"] = r["start_ms"]+250, r["end_ms"]+250
    original = deepcopy(lines)
    radio_context.apply({"scenes": [{"lines": lines}]}, rows, manual)
    if foley:
        radio_foley.apply(rows, lines, {}, voice, find_speech_valleys, "Iskele")
    radio_motion.plan(rows, lines, voice, find_speech_valleys, continuous=continuous)
    assert original == lines
    return rows, voice


def decisions(rows):
    return [d["kind"] for row in rows for d in row.get("stage_notes", ())]


class DoorContinuity(unittest.TestCase):
    def test_one_transition_across_slots_and_turns_on_actual_soundtrack(self):
        rows, voice = stage([dict(after="door_open"),
                             dict(name="Can", before="door_creak_open", during="door_open"),
                             dict(after="door_close"), dict(during="door_close"), dict(during="door_open")])
        self.assertEqual(decisions(rows), ["already_open", "already_open", "already_closed"])
        self.assertEqual(rows[1]["before"], "none")
        mix, _, events = score(np.zeros((len(voice),2),np.float32), rows, "kapali", "Oda", 0, voice)
        self.assertEqual([e.get("cue") or e.get("after") for e in events],
                         ["door_open","door_close","door_open"])
        self.assertTrue(mix.any())
        # Preserve the tail of the preceding close, down to the last sample.
        reference, _ = stage([dict(after="door_open"), dict(name="Can"), dict(after="door_close"),
                              {}, dict(during="door_open")])
        expected, _, _ = score(np.zeros_like(mix), reference, "kapali", "Oda", 0, voice)
        np.testing.assert_array_equal(mix, expected)

    def test_before_changes_perspective_and_first_close_is_kept(self):
        rows, _ = stage([dict(before="door_close"), dict(before="door_open", movement="next_room"),
                         dict(during="door_open"), dict(after="door_close"), {}])
        self.assertEqual(rows[0]["before"], "door_close")
        self.assertTrue(rows[1]["motion"]["open"])
        self.assertNotIn("door_frame", rows[2]["motion"])
        self.assertTrue(rows[3]["motion"]["open"])
        self.assertFalse(rows[4]["motion"]["open"])

    def test_named_doors_have_independent_histories_and_knocks_repeat(self):
        rows, _ = stage([dict(text="Bahçe kapısı.", after="door_open"),
                         dict(text="Mutfak kapısı.", after="door_open"),
                         dict(text="Bahçe kapısı.", during="door_creak_open"),
                         dict(text="Diğer kapı.", during="door_open"),
                         dict(before="knock"), dict(before="knock")])
        self.assertEqual(decisions(rows), ["already_open"])
        self.assertEqual(rows[2]["stage_notes"][0]["previous"], 1)
        self.assertEqual(rows[3]["during"], "door_open")
        self.assertEqual([r["before"] for r in rows[-2:]], ["knock", "knock"])

    def test_report_phone_inner_and_overlapped_speech_do_not_rewrite_door_state(self):
        rows, _ = stage([dict(after="door_open"),
                         dict(during="door_close", action_frame="reported"),
                         dict(during="door_close", space="telephone"),
                         dict(during="door_close", mode="inner"),
                         dict(during="door_close", _overlap=True),
                         dict(during="door_open")])
        self.assertEqual(rows[-1]["stage_notes"][0]["previous"], 1)

    def test_foley_and_explicit_cues_share_a_single_history(self):
        rows, _ = stage([dict(text="Kapıyı açtım.", mode="narration"),
                         dict(during="door_creak_open", movement="next_room"),
                         dict(after="door_close", name="Mert"),
                         dict(text="Kapı kapandı.", mode="narration")], foley=True)
        self.assertEqual(rows[0]["_details"][0][0], "open")
        self.assertTrue(rows[1]["motion"]["open"])
        self.assertEqual(decisions(rows), ["already_open", "already_closed"])
        self.assertFalse(rows[3]["_details"])

    def test_rapid_reopening_and_inferred_door_frame(self):
        rows, _ = stage([dict(text=t, movement="next_room")
                         for t in ["Kapıyı açtım.", "Kapıyı kapattım.", "Kapı açıldı."]], foley=True)
        self.assertEqual([r["_details"][0][0] for r in rows], ["open","shut","open"])
        for row in rows:
            self.assertEqual(row["motion"]["door_frame"], row["_details"][0][1]-row["start_frame"])
        self.assertEqual(decisions(rows), [])

    def test_continuous_scene_retains_state_until_time_or_location_cut(self):
        rows, _ = stage([dict(after="door_open", movement="leave_room"), dict(scene=2, after="door_open"),
                         dict(scene=2, mode="narration", text="Ertesi sabah güneş doğdu."),
                         dict(scene=2, after="door_open"), dict(scene=3, after="door_open")], continuous={2})
        self.assertEqual(decisions(rows), ["already_open"])
        self.assertEqual(rows[1]["motion"]["kind"], "next_room")
        self.assertNotIn("motion",rows[3])
        self.assertTrue(all(r["after"] == "door_open" for r in rows[3:]))

    def test_manual_production_cues_win(self):
        note = dict(scene=1,line=2,during="door_open",movement="right")
        rows, _ = stage([dict(movement="leave_room",after="door_open"), note],
                        manual={"episodes":{"1":{"events":[note]}}})
        self.assertEqual(rows[1]["during"], "door_open")
        self.assertEqual(rows[1]["motion"]["kind"], "right")
        self.assertFalse(decisions(rows))


class ActorContinuity(unittest.TestCase):
    def test_narration_can_bridge_an_explicit_uninterrupted_scene_only(self):
        left = dict(ambience="room",space="wood_room",lines=[dict(speaker="A",text="Gidiyorum.")])
        right = dict(left,continues=True,lines=[dict(speaker="N",text="Deniz odadan çıktı.")])
        self.assertTrue(linked_stage(left,right))
        self.assertFalse(linked_stage(left,dict(right,continues=False)))
        self.assertFalse(linked_stage(left,dict(right,space="stone_corridor")))
        self.assertFalse(linked_stage(left,dict(right,lines=[dict(speaker="N",text="Ertesi gün döndü.")])))

    def test_approaching_a_listener_does_not_cross_a_known_closed_door(self):
        rows, _ = stage([dict(movement="leave_room",after="door_close"),dict(name="Can"),
                         dict(direction="Can'a yaklaş."),dict(name="Can",after="door_open"),
                         dict(direction="Can'a yaklaş.")])
        self.assertEqual(rows[2]["motion"]["kind"], "next_room")
        self.assertEqual(rows[4]["motion"]["toward"], "Can")

    def test_a_side_step_or_repeated_exit_is_not_an_entrance(self):
        rows, _ = stage([dict(movement="leave_room"),dict(name="Can",after="door_open"),
                         dict(movement="right"),dict(movement="leave_room"),dict(movement="pass_by"),
                         dict(movement="enter_room"),dict(movement="enter_room")])
        self.assertEqual(decisions(rows), ["still_outside"]*3 + ["already_inside"])
        self.assertTrue(all(r["motion"]["kind"] == "next_room" for r in rows[2:5]))
        self.assertEqual(rows[5]["motion"]["kind"], "enter_room")
        self.assertEqual(rows[6]["motion"]["origin"], rows[5]["motion"]["target"])

    def test_narrator_can_move_one_exact_actor_but_not_the_other(self):
        rows, _ = stage([{}, dict(mode="narration", text="Deniz odadan çıktı."),
                         dict(name="Deniz Bey"), {}, dict(mode="narration",text="Deniz içeri girdi."), {}])
        self.assertEqual(decisions(rows), ["narrated_exit", "narrated_entry"])
        self.assertNotIn("motion", rows[2])
        self.assertEqual(rows[3]["motion"]["kind"], "next_room")
        self.assertNotIn("motion",rows[5])

    def test_questions_memories_and_dialogue_do_not_move_actors(self):
        for part in (dict(text="Deniz koridora çıktı?"), dict(text="Dün Deniz odadan çıktı."),
                     dict(text="Deniz odadan çıkmadı."), dict(text="Deniz odadan çıktı.",action_frame="reported"),
                     dict(text="Deniz odadan çıktı.",mode="scene"), dict(text="“Deniz odadan çıktı.”")):
            rows, _ = stage([{}, {"mode":"narration", **part}, {}])
            self.assertNotIn("motion",rows[-1])
            self.assertFalse(decisions(rows))

    def test_listening_cards_use_master_clock_and_escape_names(self):
        rows, _ = stage([dict(name="<Ada>",movement="leave_room",after="door_open"),
                         dict(name="<Ada>",movement="left",during="door_open")])
        notes = [dict(line=r["line"],**entry) for r in rows for entry in r.get("stage_notes",())]
        html = "".join(radio_quality.stage_clips(rows,notes))
        self.assertIn("Önceki sesi dinle",html)
        self.assertIn('data-start="800"',html)
        self.assertIn("&lt;Ada&gt;",html)
        self.assertNotIn("<Ada>",html)
        json.dumps(notes,allow_nan=False)
