"""Timing is inferred from the take, never from particular actors, words or works."""
from copy import deepcopy
import unittest

import numpy as np

import radio_alignment
import radio_cue_timing as cues
import radio_foley
import radio_joint
import radio_props
import radio_quality
import radio_score
from test_final import MS, row, stereo, tone
from test_joint import dialogue


class SharedPauses(unittest.TestCase):
    def test_clause_hesitation_is_not_a_new_speaker(self):
        dry, rows, lines = dialogue((1520,2510), ((410,980),(1300,1600),(2300,2600)), 3400)
        before = deepcopy(rows)
        # The shorter pauses separate actors. The longest belongs to the first speaker.
        for r in rows:
            r["group"] = 1
        self.assertIsNone(radio_joint.dialogue_pauses(dry, lines))
        self.assertEqual(radio_joint.confirm_pauses(rows, lines, stereo(dry), [{"count":3}]), [2,3])
        self.assertTrue(all(radio_joint.separated(rows, i) for i in range(3)))
        self.assertEqual([(r["start_frame"],r["end_frame"],r["boundary"]) for r in rows],
                         [(r["start_frame"],r["end_frame"],r["boundary"]) for r in before])
        self.assertFalse(any("_word_frames" in r for r in rows))

    def test_both_channels_whole_take_and_receipts_must_agree(self):
        for bad in ("overlap","other_ear","word_frames","bounds","uncertain","count","fast"):
            dry, rows, lines = dialogue((1000,2000), ((800,1200),(1800,2200)), 3000)
            for r in rows:
                r["group"] = 1
            take = {"count":3}
            base = stereo(dry)
            if bad == "other_ear":
                base[1980*MS:2020*MS,1] = .04
            elif bad == "overlap":
                rows[1]["_overlap"] = True
            elif bad == "uncertain":
                rows[-1]["reply_alignment"] = "uncertain"
            elif bad == "fast":
                lines[-1]["pause_ms"] = -10
            else:
                take[bad] = 2 if bad == "count" else [[0,20]]
            self.assertFalse(radio_joint.confirm_pauses(rows, lines, base, [take]), bad)
            self.assertFalse(any("_dialogue_pause" in r for r in rows), bad)


class ContactClock(unittest.TestCase):
    def setUp(self):
        self.audio = stereo(tone())
        self.audio[800*MS:1040*MS] = 0
        self.at = 1030*MS
        self.clip = np.zeros(240*MS, np.float32)
        self.clip[80*MS:160*MS] = tone()[:80*MS]

    def scene(self, **kw):
        r = row(_details=[("drawer_open",self.at,self.clip,0,"near","local")], **kw)
        return r

    def test_contact_peak_moves_into_the_gap_and_keeps_original_anchor(self):
        r = self.scene(_hits={self.at:(3,870*MS,1200*MS,"speech")})
        before = self.audio.copy()
        self.assertEqual(cues.place([r],self.audio),1)
        frame = r["_details"][0][1]
        self.assertLessEqual(frame+160*MS,1040*MS)
        event = {}
        radio_alignment.mark(event,r,frame,1350*MS)
        self.assertEqual(event["word_index"],3)
        self.assertEqual(event["shift_ms"],(frame-self.at)//MS)
        self.assertIn("öne",radio_quality._timing(event))
        self.assertFalse(cues.place([r],self.audio))
        np.testing.assert_array_equal(self.audio,before)

    def test_take_precedes_answer_only_in_confirmed_space(self):
        # A different scene with a cup. The available rest spans the actor boundary.
        rows = [row(1,scene=1,name="Mina",end_frame=900*MS,group=1),
                row(2,scene=1,name="Aslı",start_frame=900*MS,end_frame=2000*MS,group=1,
                    _dialogue_pause=True)]
        marker = {"action":"take","staged":True,"pan":[-.32,.18]}
        at = 1460*MS
        rows[1].update(_details=[("glass_lift",at,self.clip,0,"near","prop")],_props={at:marker})
        self.assertEqual(cues.place(rows,self.audio),1)
        frame = rows[1]["_details"][0][1]
        self.assertTrue(800*MS <= frame < 900*MS and frame+160*MS <= 1040*MS)
        self.assertIs(rows[1]["_props"][frame],marker)
        self.assertNotIn(at,rows[1]["_props"])

    def test_protect_words_manual_placement_recollections_and_noisy_pauses(self):
        for options in (dict(_hits={self.at:(1,960*MS,1240*MS,"word")}),
                        dict(_directed_cues={"during"}),dict(action_frame="reported"),
                        dict(_overlap=True),dict(motion={"kind":"walk"}),
                        dict(boundary="tahmini"),dict(mode="inner"),dict(during="knock")):
            r = self.scene(**options)
            self.assertEqual(cues.place([r],self.audio),0,options)
        self.audio[:,1] = tone()
        self.assertEqual(cues.place([self.scene()],self.audio),0)

    def test_no_collision_with_previous_detail(self):
        r = self.scene()
        r["_details"].insert(0,("cloth",690*MS,self.clip,0,"near","gesture"))
        self.assertFalse(cues.place([r],self.audio))

    def test_shift_without_word_marks_still_has_a_listenable_report(self):
        event = dict(cue="drawer_open",line=1,shift_ms=-80,start_ms=2150,end_ms=2290)
        html, = radio_quality.timed_clips([event])
        self.assertIn("80 ms",html)
        self.assertIn('data-start="700"',html)
        self.assertNotIn("kelime",html)

    def test_other_surfaces_follow_first_contact_and_preserve_the_original(self):
        from radio_prop_space import contact
        for item in ("book","cup","sheet"):
            for ms in (24,91):
                tap = np.zeros(300*MS,np.float32)
                tap[ms*MS] = .2
                original = tap.copy()
                placed = contact(tap,"glass",item,1)
                self.assertLess(abs(np.argmax(abs(placed-original))-ms*MS),10*MS)
                np.testing.assert_array_equal(tap,original)

    def test_real_key_gestures_are_distinct_and_repeatable(self):
        gestures = []
        for action in ("set","take","pass","pocket","unpack"):
            def record(v):
                return radio_props._sound("keys",action,v,spatial=True)[1]
            one = record(0)
            np.testing.assert_array_equal(one,record(0))
            self.assertFalse(np.array_equal(one,record(1)))
            self.assertTrue(0 < np.std(one) < .045)
            gestures.append(one.tobytes())
        self.assertEqual(len(set(gestures)),5)
        for cue in ("keys","keys_jingle"):
            self.assertTrue(radio_score._find_sfx_path(cue).is_file())
        for cue in ("keyring","key_set","key_pocket","key_hand"):
            self.assertEqual(len(radio_foley.INDEX[cue]),2)
