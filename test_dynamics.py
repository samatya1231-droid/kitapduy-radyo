"""Offline music direction with an unchanged dry dialogue track."""
import unittest
from unittest.mock import patch

import numpy as np

import radio_dynamics as dynamics
import radio_quality
import radio_rhythm
from radio_score import SR
from test_rhythm import dialogue

MS = SR//1000


def interview():
    rows = []
    for n, (a, b, reply) in enumerate([(0, 1200, "probe"), (1500, 5300, "confirm"),
                                       (5750, 8600, "pivot"), (9245, 13500, "admit")]):
        rows.append(dict(start_frame=a*MS, end_frame=b*MS, name="AB"[n%2], scene=1, mode="scene",
                         response=reply, music_mode="pulse", line=n+1, group=n+1, boundary="tek"))
    return np.zeros((16*SR,2),np.float32), rows


class DynamicMusic(unittest.TestCase):
    def test_one_music_rest_in_long_automatic_theme_but_respect_other_cues(self):
        def scene():
            times = [0, 22, 26, 30, 34, 38, 42, 49, 54, 59, 64, 69, 74, 82]
            return [dict(line=i+1, scene=1, start_frame=a*SR, end_frame=b*SR,
                         mode="narration" if i in (0, 6, 12) else "scene",
                         music_mode="theme", name="AB"[i%2]) for i,(a,b) in enumerate(zip(times,times[1:]))]
        rows = scene()
        events = []
        bed = np.ones((85*SR, 2), np.float32)
        dynamics.dialogue_rest(bed, rows, SR, events)
        self.assertEqual([e["cue"] for e in events], ["dialogue_rest"])
        self.assertEqual(events[0]["start_ms"], 50000)
        self.assertFalse(np.any(bed[50*SR:75*SR]))
        self.assertTrue(np.all(bed[:48*SR] == 1) and np.all(bed[77*SR:] == 1))
        self.assertAlmostEqual(float(bed[49*SR,0]), .5, places=4)
        self.assertAlmostEqual(float(bed[76*SR,1]), .5, places=4)
        for change in (dict(music_cue="theme_enter"), dict(music_mode="none"),
                       dict(music_mode="drone"), dict(name="A"), dict(mode="scene")):
            bed.fill(1)
            rows = scene()
            for r in rows:
                r.update(change)
            dynamics.dialogue_rest(bed, rows, SR, [])
            self.assertTrue(np.all(bed == 1))
        bed.fill(0)
        events.clear()
        dynamics.dialogue_rest(bed, scene(), SR, events)
        self.assertFalse(events)

    def test_build_and_release_uses_final_clock(self):
        bus, rows = interview()
        events=[]
        dynamics.shape(bus, rows, SR, events, chamber=True)
        change,=events
        self.assertTrue(change["added_phrase"])
        self.assertEqual(change["line"],4)
        self.assertEqual(change["quiet_ms"],9625)
        self.assertLess(change["start_ms"],2500)
        self.assertTrue(np.isfinite(bus).all())
        self.assertGreater(np.std(bus[6*SR:9*SR]),np.std(bus[2*SR:5*SR]))
        np.testing.assert_array_equal(bus[:SR],0.)
        np.testing.assert_array_equal(bus[9625*MS:],0.)
        card,=radio_quality.music_clips([dict(radio_end_ms=14500)],events*2)
        self.assertIn("Sorudan itirafa",card)
        self.assertIn('data-start="625"',card)
        self.assertIn('data-end="14500"',card)

    def test_never_overlay_or_replace_user_music(self):
        bus, rows = interview()
        bus[:] = .075
        events=[]
        with patch.object(dynamics,"_question",side_effect=AssertionError):
            dynamics.shape(bus,rows,0,events,chamber=True)
        event,=events
        self.assertFalse(event["added_phrase"])
        self.assertTrue(np.max(bus)>.075)
        np.testing.assert_array_equal(bus[8625*MS:10895*MS],0.)
        self.assertAlmostEqual(float(bus[12500*MS,0]),.075)
        self.assertLess(np.max(abs(np.diff(bus[:,0]))),.0002)
        bus[:]=0.
        self.assertIsNone(dynamics.shape(bus,rows,0,[],chamber=False))
        np.testing.assert_array_equal(bus,0.)

    def test_no_music_across_silent_scenes_cues_or_unverified_joints(self):
        for index,change in [(0,dict(music_mode="none")), (1,dict(music_cue="cut_to_silence")),
                             (2,dict(mode="inner")), (3,dict(scene=2)), (3,dict(_overlap=True)),
                             (3,dict(boundary="tahmini",group=3)), (3,dict(response="confirm")),
                             (2,dict(_holds=("stillness",0,SR))), (3,dict(music_cue="sting_reveal"))]:
            bus,rows=interview()
            rows[index].update(change)
            events=[]
            dynamics.shape(bus,rows,0,events,chamber=True)
            self.assertFalse(events,change)
            np.testing.assert_array_equal(bus,0.)

    def test_use_only_measured_gap_in_joint_take(self):
        base,rows,lines,meta=dialogue("Kim söyledi?", "Bendim.")
        base[700*MS:850*MS]=.11
        base[1150*MS:1300*MS]=.12
        out,_,gaps=radio_rhythm.arrange(base,rows,lines,meta)
        dry=out.copy()
        bus=np.full_like(out,.075)
        events=[]
        dynamics.shape(bus,rows,0,events)
        window,=radio_rhythm.events(gaps,0)
        self.assertEqual(events[0]["quiet_ms"],window["start_ms"]+25)
        np.testing.assert_array_equal(out,dry)
        self.assertEqual(bus[window["end_ms"]*MS,0],0.)

    def test_suspicion_preserves_existing_pauses_and_other_scenes(self):
        bus,rows=interview()
        bus[:]=.05
        bus[4*SR:5*SR]=0
        row=dict(rows[0],mode="narration",end_frame=10*SR,
                 _turns=[dict(kind="clue",at=4*SR),dict(kind="discovery",at=9*SR)])
        events=[]
        dynamics.shape(bus,[row],0,events)
        self.assertEqual(events[0]["cue"],"suspicion")
        np.testing.assert_array_equal(bus[4*SR:5*SR],0.)
        self.assertLess(bus[3*SR,0],bus[7*SR,0])
        np.testing.assert_array_equal(bus[9*SR:],np.float32(.05))

    def test_background_follows_a_retreat_and_leaves_room_for_a_hesitation(self):
        bus,rows=interview()
        bus[:]=.05
        rows[1]["motion"]=dict(start=0,end=3*SR,origin=(0.,0.,0.),target=(.3,.94,.4))
        rows[2]["response"]="search"
        events=[]
        dynamics.shape(bus,rows[:3],0,events)
        self.assertEqual([ev["cue"] for ev in events],["distance","hesitation"])
        self.assertLess(bus[4*SR,0],bus[2*SR,0])
        self.assertLess(bus[6*SR,0],.035)
        np.testing.assert_array_equal(bus[:,0],bus[:,1])

    def test_missing_optional_asset_leaves_the_recording_alone(self):
        bus,rows=interview()
        events=[]
        with patch.object(dynamics,"_decode_stem_file",side_effect=FileNotFoundError):
            dynamics.shape(bus,rows,0,events,chamber=True)
        self.assertFalse(events)
        self.assertFalse(np.any(bus))
