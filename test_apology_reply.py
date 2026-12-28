"""A listener may soften without forgiving. Keep the pause tied to the right turn."""
import json
import unittest

import numpy as np

import radio_hurt
import radio_joint
import radio_quality
import radio_rethink as rt
import radio_rhythm
import radio_studio
import scene_rehearsal
from radio_rhythm import MS
from test_address import record
from test_apology import project
from test_cadence import pair
from test_knowledge import line
from test_rethink import freeze

REPLY = "Seni affetmek istiyorum ama hâlâ kırgınım."


def conversation(*scenes):
    return dict(project(*scenes), apology_reply_style=rt.REPLY_STYLE, dialogue_timing_style=rt.TIMING_STYLE)


class ApologyReply(unittest.TestCase):
    def test_both_sides_of_a_shared_take_survive_recovery(self):
        s, scenes = scene_rehearsal.prepare("bu-kez-ben")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual(len(turns), 6)
        self.assertIn("iki hecede", turns[0]["direction"])
        self.assertIn("Elif adından önce", turns[-1]["direction"])
        self.assertEqual(turns[3]["_rethink"]["kind"], "halting_apology")
        self.assertEqual(turns[4]["_rethink"], dict(kind="torn_reply", after_word=3, listener="Kerem", target_ms=315))
        self.assertIn("yumuşasın", turns[4]["direction"])
        self.assertNotIn(rt.REPLY_NOTE, turns[4]["direction"])
        self.assertEqual(turns[4]["text"], REPLY)
        self.assertFalse(s["scenes"][0]["lines"][4].get("trust_change"))
        recovered = record(json.loads(json.dumps(s)))
        self.assertEqual(recovered[4]["direction"], turns[4]["direction"])
        self.assertEqual(recovered[4]["_rethink"], turns[4]["_rethink"])
        s["scenes"][0]["lines"][4]["rethink"]["listener"] = "Ada"
        self.assertNotIn("_rethink", record(s)[4])

    def test_two_explicit_feelings_or_directed_request_for_time(self):
        for text, cut in [(REPLY, 3), ("Bunu duymak iyi geldi. Yine de canım yanıyor.", 4),
                          ("Sana inanmak istiyorum, fakat hâlâ sana kırgınım.", 3),
                          ("Can, seni bağışlamak istiyorum. Henüz hazır değilim.", 4)]:
            s = conversation([line("B", "Özür dilerim."), line("A", text)])
            self.assertEqual(record(s)[1]["_rethink"]["after_word"], cut, text)
            del s["apology_reply_style"]
            self.assertNotIn("_rethink", record(s)[1])
        for cue in ("Sözü tart.", rt.REPLY_NOTE):
            s = conversation([line("B", "Beni affet."), line("A", "Bana biraz zaman ver.", direction=cue)])
            result = record(s)[1].get("_rethink")
            if cue == rt.REPLY_NOTE:
                self.assertEqual(result["kind"], "need_time")
                self.assertEqual(result["target_ms"], 0)
            else:
                self.assertIsNone(result)

    def test_an_opening_does_not_clear_prior_hurt(self):
        lines = [line("A", "Beni çok kırdın."), line("B", "Özür dilerim."),
                 line("A", REPLY, direction=rt.REPLY_NOTE), line("B", "Buradayım."), line("A", "Sonra konuşuruz.")]
        s = dict(conversation(lines), hurt_style=radio_hurt.STYLE)
        radio_hurt.prepare(s)
        self.assertEqual(record(s)[2]["_rethink"]["kind"], "torn_reply")
        self.assertEqual(lines[4]["hurt"], dict(phase="held", origin=1, name="Can"))

    def test_no_invented_conflict_reconciliation_or_wrong_listener(self):
        sorry = line("B", "Özür dilerim.")
        answer = line("A", REPLY)
        for text in ("Seni affettim.", "Seni asla affetmeyeceğim.", "Bunu duymak iyi geldi, kırgın değilim.",
                     "Sana inanmak istiyorum ama kırgındım.", "Seni affetmek istemiyorum ama hâlâ kırgınım.",
                     "Seni affetmek istiyorum ama hâlâ kırgınım mı?", "Seni affetmek istiyorum."):
            s = conversation([sorry, line("A", text, direction=rt.REPLY_NOTE)])
            self.assertNotIn(record(s)[1].get("_rethink", {}).get("kind"), rt.APOLOGY_REPLIES)
        for scenes in (([sorry], [answer]), ([sorry, line("N", "Ertesi sabah."), answer],),
                       ([line("B", "Özür dilerim, Ada."), answer, line("C", "Peki.")],),
                       ([line("B", "Özür dilerim, saat kaç?"), answer],)):
            self.assertFalse(any(t.get("_rethink", {}).get("kind") in rt.APOLOGY_REPLIES
                                 for t in record(conversation(*scenes))))
        for extra in (dict(action_frame="reported"), dict(perspective="inner"), dict(space="telephone"),
                      dict(emotion="anger"), dict(before="paper"), dict(direction="Alayla söyle."),
                      dict(hurt={"phase": "held", "name": "Ada"})):
            s = conversation([sorry, dict(answer, **extra)])
            self.assertNotIn("_rethink", record(s)[1], extra)
        for extra in (dict(after="paper"), dict(trust_change="lost"), dict(action_frame="reported"),
                      dict(direction="Nezaketle söyle."), dict(pause_ms=1200)):
            s = conversation([dict(sorry, **extra), answer])
            self.assertNotIn("_rethink", record(s)[1], extra)


class ResponseTiming(unittest.TestCase):
    def render(self, gap=1000, *, separate=True, breath=False, enabled=True, cue=rt.REPLY_NOTE,
               period=170, pause=260, **flags):
        lines = [line("B", "Özür dilerim.", direction=rt.APOLOGY_NOTE, pause_ms=pause),
                 line("A", REPLY, direction=cue)]
        s = conversation(lines)
        if not enabled:
            del s["dialogue_timing_style"]
        freeze(s)
        base, rows, _, meta = pair(*(t["text"] for t in lines), period=period, gap=gap)
        for i, r in enumerate(rows):
            r["name"] = lines[i]["character"]
            if separate:
                r.update(boundary="tek", group=i+1)
        rows[1].update(flags)
        if breath:
            base[990*MS:1000*MS, 1] = .009
        original = base.copy()
        out, new, gaps = radio_rhythm.arrange(base, rows, lines, meta, script=s)
        np.testing.assert_array_equal(out[out != 0], original[original != 0])
        self.assertEqual(new["takes"][-1]["end"], len(out))
        self.assertEqual(rows[-1]["end_frame"], len(out))
        return rows, gaps

    def test_hesitation_adjusts_to_the_local_pulse_and_is_reported(self):
        rows, gaps = self.render(period=135)
        gap, = gaps
        self.assertEqual(gap.response, "emotion_weigh_reply")
        self.assertEqual(rows[1]["rethink"]["from_line"], 1)
        fast = rows[1]["emotional_pause"]
        slow = self.render(period=240)[0][1]["emotional_pause"]
        self.assertLess(fast["duration_ms"], slow["duration_ms"]-35)
        self.assertGreater(fast["duration_ms"], 665)
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        html = "".join(radio_quality.rethink_clips(rows))
        self.assertIn("Önceki sözle birlikte dinle", html)
        self.assertIn("Yanıttan önceki sessizlik", html)

    def test_conserve_uncertain_breath_active_and_intentional_gaps(self):
        for opts in (dict(separate=False), dict(breath=True), dict(enabled=False), dict(gap=400),
                     dict(gap=1500), dict(pause=650), dict(_overlap=True), dict(_intentional=True),
                     dict(reply_alignment="uncertain"), dict(cue="Önce bekle.")):
            self.assertEqual(self.render(**opts)[1], [], opts)

    def test_joint_pauses_include_clauses_and_stay_estimates(self):
        lines = [line("B", "Seni kırdım. Özür dilerim."), line("A", REPLY)]
        s = conversation(lines)
        freeze(s)
        def sound(ms):
            return .16*np.sin(2*np.pi*220*np.arange(ms*MS)/24000)
        dry = np.concatenate([sound(750), np.zeros(650*MS), sound(730), np.zeros(980*MS),
                              sound(1150), np.zeros(460*MS), sound(980)])
        take = dict(start=0, end=len(dry), count=2, bounds=[], scene=1)
        meta = dict(sample_rate=24000, takes=[take])
        rows = radio_studio.timeline(s, meta, dry)
        self.assertEqual(rows[1]["boundary"], "tahmini")
        self.assertTrue(rows[1]["_dialogue_pause"])
        self.assertAlmostEqual(rows[1]["start_ms"], 2620, delta=30)
        _, _, edits = radio_rhythm.arrange(np.column_stack([dry, dry]), rows, lines, meta, script=s)
        self.assertEqual([g.response for g in edits], ["emotion_weigh_reply"])
        self.assertGreater(edits[0].left, 2100*MS)
        self.assertLess(edits[0].right, 3200*MS)
        # Three equal bursts could belong to either two-clause speaker.
        ambiguous = np.concatenate([sound(700), np.zeros(900*MS), sound(700), np.zeros(900*MS), sound(700)])
        same = [line("B", "Geldin. Geldin."), line("A", "Geldim. Geldim.")]
        self.assertIsNone(radio_joint.dialogue_pauses(ambiguous, same))
