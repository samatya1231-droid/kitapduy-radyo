"""Exercise multi-phrase acting on generated tones and existing offline fixtures."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

import pilot
import radio_breath
import radio_delivery
import radio_phrasing
import radio_quality
import radio_tone
from radio_score import SR
import test_delivery
from test_emotion import turn

MS = SR//1000


def recording():
    wave = .15*np.sin(np.arange(500*MS)*2*np.pi*175/SR)
    air = np.random.default_rng(8).uniform(-.003, .003, 300*MS)
    track = np.r_[wave,air,wave,air,wave]
    row = dict(line=1, scene=1, start_frame=0, end_frame=len(track),
               name="Ayşe", boundary="tek", mode="scene",
               acting=dict(emotion="fear",stage="rise"))
    line = turn("A", text="Baba! Sesimi duyuyor musun? Ne olur cevap ver.")
    return track,row,line


class ActingPhrases(unittest.TestCase):
    def test_appeal_preserves_breaths_and_sample_clock(self):
        track,r,l=recording()
        original=track.copy()
        radio_phrasing.mark([r],[l],track,SR)
        output=radio_tone.phrase_dynamics(track,r)
        self.assertEqual(r["phrasing"]["kind"],"appeal")
        self.assertEqual(len(r["phrasing"]["parts"]),3)
        np.testing.assert_array_equal(original,track)
        np.testing.assert_array_equal(np.sign(output),np.sign(track))
        for at in (500,1300):
            np.testing.assert_array_equal(output[at*MS:(at+300)*MS],track[at*MS:(at+300)*MS])
        self.assertGreater(output[950*MS:1200*MS].std(),track[950*MS:1200*MS].std())
        self.assertLess(output[-150*MS:].std(),track[-150*MS:].std())
        self.assertNotIn("gain_db",r["acting"])
        json.dumps(r)

    def test_admission_is_not_attenuated_twice(self):
        x,r,l=recording()
        r.update(response="admit",acting=dict(emotion="shame",stage="release"))
        l["text"]="Bendim. Korktum. Sonra eve döndüm."
        stereo=np.column_stack([x,x])
        radio_phrasing.mark([r],[l],x,SR)
        self.assertEqual(r["_phrasing"][0],"admission")
        self.assertEqual(radio_breath.apply(stereo,[r]),[])
        np.testing.assert_array_equal(stereo[:,0],x)
        y=radio_tone.phrase_dynamics(x,r)
        self.assertTrue(np.all(abs(y)>=abs(x)*10**(-1.06/20)))
        self.assertLess(y[:300*MS].std(),x[:300*MS].std())
        self.assertGreater(y[850*MS:1100*MS].std(),x[850*MS:1100*MS].std())

    def test_short_answer_has_only_one_onset(self):
        x,r,l=recording()
        r.update(response="admit",acting=dict(emotion="shame",stage="release"))
        l["text"]="Bendim."
        radio_phrasing.mark([r],[l],x,SR)
        self.assertNotIn("_phrasing",r)
        pair=np.column_stack((x,x))
        radio_breath.apply(pair,[r])
        self.assertLess(r["_onset_db"],0)
        radio_tone.phrase_dynamics(pair[:,0],r)
        self.assertEqual(r["acting"]["gain_db"][0],0.)

    def test_no_clipping_and_uncertain_boundaries_are_gentler(self):
        x,r,l=recording()
        r["acting"].update(stage="peak")
        l["text"]="Koş! Geç kalıyoruz! Kapıyı kapat!"
        for volume in (1.,6.5):
            outputs=[]
            for quality in ["tek","tahmini"]:
                test=deepcopy(r)
                test["boundary"]=quality
                radio_phrasing.mark([test],[l],volume*x,SR)
                out=radio_tone.phrase_dynamics(volume*x,test)
                self.assertEqual(test["phrasing"]["kind"],"alarm")
                self.assertLessEqual(float(np.max(abs(out))),max(.92001,float(np.max(abs(volume*x)))))
                outputs.append(out)
            if volume==1.:
                self.assertLess(outputs[1].std(),outputs[0].std())

    def test_no_guess_at_mismatched_pause_overlap_or_neutral_instruction(self):
        x,r,l=recording()
        for override in [dict(mode="inner"),dict(mode="narration"),dict(_overlap=True),dict(_intentional=True)]:
            row=dict(r,**override)
            radio_phrasing.mark([row],[l],x,SR)
            self.assertNotIn("_phrasing",row)
        for override in [dict(emotion="neutral"),dict(text="Baba!"),dict(direction="Tek nefeste oku.")]:
            radio_phrasing.mark([r],[dict(l,**override)],x,SR)
            self.assertNotIn("_phrasing",r)
        for sig in [np.zeros_like(x),np.full_like(x,.11)]:
            radio_phrasing.mark([r],[l],sig,SR)
            self.assertNotIn("_phrasing",r)

    def test_directed_air_and_ordinary_breath(self):
        x,r=test_delivery.AirTests.signal()
        for instruction,protect in [("Koşarak gel, soluklan.",True),("Sakin konuş.",False)]:
            trial=x.copy()
            row=dict(r)
            radio_phrasing.mark([row],[turn("A",direction=instruction)],x[:,0],SR)
            changes=radio_breath.apply(trial,[row])
            self.assertEqual(bool(changes),not protect)
            if protect:
                np.testing.assert_array_equal(trial,x)

    def test_existing_style_retains_old_cue_and_new_style_keeps_turn_timing(self):
        a=turn("A",text="Kapıyı açayım mı?")
        b=turn("B",text="Çabuk! Bekleme! Kilidi kır!",emotion="fear")
        lines=[a,b]
        script=dict(take_policy=pilot.TAKE_POLICY,emotion_style=pilot.radio_emotion.STYLE,
                    scenes=[dict(lines=lines)],turn_style=pilot.radio_dialogue.STYLE,
                    response_style="responsive-v2",voice_style="actor-v1")
        snap=deepcopy(script)
        def directed(s):
            return pilot.recording_scenes(s,"single")[0]["lines"][1]
        old=directed(script)
        new=directed(dict(script,voice_style=radio_delivery.STYLE))
        self.assertEqual(old,directed(snap))
        self.assertEqual(script,snap)
        self.assertNotIn(radio_phrasing.CUES["alarm"],old["direction"])
        self.assertIn(radio_phrasing.CUES["alarm"],new["direction"])
        self.assertEqual(old["text"],new["text"])
        self.assertLessEqual(len(new["direction"]),250)
        handover=radio_delivery.stable(dict(b,_handoff="pickup"),b,dict(voice_style=radio_delivery.STYLE),
                                       dict(emotion="fear",stage="peak"),a)
        self.assertIn("Son heceyi",handover["direction"])

    def test_listener_controls_use_final_timeline_and_escaped_names(self):
        _,r,_=recording()
        a=dict(r,radio_start_ms=1300,radio_end_ms=3300)
        b=dict(r,line=2,name="<Berna>",response="admit",radio_start_ms=3945,
               radio_end_ms=6090,phrasing=dict(kind="admission"))
        with TemporaryDirectory() as d:
            file=Path(d)/"page.html"
            radio_quality.page(file,[a,b],dict(comparisons=[],pronunciation=[]))
            html=file.read_text(encoding="utf8")
        self.assertIn("&lt;Berna&gt; · İtiraftan açıklamaya",html)
        self.assertIn('data-start="1220" data-end="6090"',html)
