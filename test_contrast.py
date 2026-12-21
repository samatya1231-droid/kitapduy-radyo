import copy
import unittest
from unittest.mock import patch

import numpy as np

import radio_actions
import radio_contrast
import radio_foley
import radio_score
from radio_score import SR


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.refs = {
            ("Ada", "scene"): dict(samples=4, pitch=180, color=[18, 13, -7, -3, -6, -15]),
            ("Ece", "scene"): dict(samples=4, pitch=194, color=[19, 15, -4, -5, -8, -15]),
        }
        self.rows = [
            dict(scene=2, line=i+1, name=name, mode="scene", boundary="tahmini", space="wood_room",
                 start_frame=i*SR, end_frame=(i+1)*SR, _seat=-.17 if name=="Ada" else .17)
            for i, name in enumerate(("Ada", "Ece", "Ada"))]
        self.stereo = np.zeros((3*SR, 2))

    def test_same_side_for_same_actor_and_audible_mono_contrast(self):
        radio_contrast.plan(self.stereo, self.rows, self.refs)
        info = [r["dialogue_contrast"] for r in self.rows]
        self.assertEqual(info[0], info[2])
        self.assertLess(info[0]["pan"] * info[1]["pan"], 0.)
        time = np.arange(SR)/SR
        source = .1*(np.sin(2*np.pi*400*time)+np.sin(2*np.pi*2000*time))
        a, b = [radio_contrast.shape(source, row) for row in self.rows[:2]]
        for x in (a,b):
            self.assertEqual(len(x),len(source))
            self.assertAlmostEqual(float(np.mean(x*x)),float(np.mean(source*source)),places=7)
        self.assertGreater(abs(np.fft.rfft(a)[2000]), abs(np.fft.rfft(b)[2000]))
        self.assertLess(abs(np.fft.rfft(a)[400]), abs(np.fft.rfft(b)[400]))

    def test_protected_voices_do_not_trigger_a_pair(self):
        for change in (dict(mode="narration"), dict(space="telephone"), dict(_overlap=True),
                       dict(_intentional=True), dict(_projected=True), dict(motion={"kind":"turn"}),
                       dict(scene=3), dict(_seat=-.1)):
            rows = copy.deepcopy(self.rows)
            rows[1].update(change)
            radio_contrast.plan(self.stereo, rows, self.refs)
            self.assertFalse(any("dialogue_contrast" in r for r in rows),change)

    def test_loud_estimated_cut_and_absent_or_distant_reference(self):
        for change in (None, {"pitch": 98}, {"samples": 1}):
            refs = copy.deepcopy(self.refs)
            if change:
                refs["Ada","scene"].update(change)
            else:
                refs.pop(("Ada","scene"))
            radio_contrast.plan(self.stereo, self.rows, refs)
            self.assertFalse(any("dialogue_contrast" in r for r in self.rows))
        self.stereo[SR-100:SR+100] = .4
        radio_contrast.plan(self.stereo, self.rows, self.refs)
        self.assertFalse(any("dialogue_contrast" in r for r in self.rows))

    def test_crowd_follows_present_exterior_only_and_stops_at_narration(self):
        for frame, distance, active in (("present","far",True),("reported","near",False),
                                         ("present","pass",False)):
            mix = np.zeros((12*SR,2))
            rows = [dict(scene=1, line=i+1, mode=mode, space="exterior_open", ambience="none",
                         action_frame=frame, start_frame=start*SR,end_frame=stop*SR)
                    for i,(mode,start,stop) in enumerate(
                        [("narration",0,5),("scene",5,9),("narration",9,12)])]
            rows[0]["_details"] = [("crowd",0,np.full(5*SR,.01),0,distance,"local")]
            events = []
            radio_foley.street_tail(mix,rows,0,events)
            self.assertEqual(bool(events), active)
            self.assertEqual(bool(np.any(mix[5*SR:8*SR])), active)
            self.assertFalse(np.any(mix[9*SR:]))

    def test_door_bank_and_missing_asset_fallback(self):
        with patch.object(radio_foley, "read_sample", return_value=np.sin(np.arange(SR))) as sample:
            raw = radio_score.load_sfx_sample("door_creak_open")
            sample.assert_called_once_with("open",1)
            self.assertEqual(len(raw),SR)
        with patch.object(radio_foley, "read_sample", side_effect=OSError()):
            self.assertGreater(len(radio_score.load_sfx_sample("door_creak_open")),0)

    def test_pavement_stays_with_the_scene(self):
        for phrase, expected in (("Gidiyorum.", True), ("Çakıllara bastı.", False)):
            rows = [dict(line=i+1, scene=1, start_frame=i*SR, end_frame=(i+1)*SR, space="exterior_open",
                         before="none", after="none", during="none", mode="scene") for i in range(2)]
            rows[0]["before"] = "footsteps"
            rows[1]["after"] = "steps_gravel"
            lines = [dict(text="Kaldırımda duruyordu."),dict(text=phrase)]
            radio_actions.plan(rows,lines,np.zeros(2*SR),lambda *a,**kw: [])
            self.assertEqual(bool(rows[1].get("_exit_pavement")),expected)
