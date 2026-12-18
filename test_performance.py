"""Offline checks for voice consistency and measured, dramatic pauses."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import numpy as np

import pilot
import radio_delivery
import radio_quality
import radio_rhythm
import radio_space
import radio_timbre
import radio_tone
from radio_listen import analyze
from radio_score import SR
from test_emotion import turn
from test_timbre import sound

MS = SR//1000


def solo(text, **kwargs):
    a, b = sound(125), sound(130)
    voice = np.r_[a, np.zeros(300*MS), b]
    row = dict(line=1, name="Ece", mode="narration", scene=1, start_frame=0,
               end_frame=len(voice), before="none", during="none", after="none",
               start_ms=0, end_ms=len(voice)//MS, boundary="tek", group=1, words=8)
    row.update(kwargs)
    return np.column_stack([voice,voice]), [row], [turn("A",text=text)], dict(takes=[dict(start=0,end=len(voice))])


class Delivery(unittest.TestCase):
    def test_identity_and_whole_local_cues_without_rewriting_cached_work(self):
        intro = "Olgun, rahat ve anlaşılır konuş. Doğal hızını koru."
        first = "Önce sokaktan gelen gürültüyü, sonra sessizliği dinle."
        second = "Yağmurun dinmesini bekler gibi dur."
        lines = [turn("A", intro+" "+local, "Soruşturma yeniden başladı.", perspective="narration")
                 for local in (first,second)]
        old = dict(take_policy=pilot.TAKE_POLICY, diction_style="tr-v1", cast={"A":{"delivery":intro}},
                   scenes=[dict(lines=lines)])
        before = deepcopy(old)
        def make(data):
            return pilot.recording_scenes(data, "single")[0]["lines"]
        cached = make(old)
        new = make(dict(old, voice_style=radio_delivery.STYLE))
        self.assertEqual(before, old)
        self.assertEqual(cached, make(old))
        for line, raw, local in zip(new,lines,(first,second)):
            self.assertEqual(raw["text"], line["text"])
            self.assertLessEqual(len(line["direction"]), 250)
            self.assertTrue(line["direction"].startswith(intro))
            self.assertIn(local, line["direction"])
            self.assertIn("Ş sesini net söyle", line["direction"])

    def test_external_narrator_and_character_use_their_own_register(self):
        raw = turn("N", "Fısılda. Son sözü tart.")
        result = radio_delivery.stable(raw, raw, {}, None)
        self.assertNotIn("Fısılda", result["direction"])
        self.assertIn("normal konuşma gücünde", result["direction"])
        self.assertIn("Son sözü tart.", result["direction"])
        raw.update(speaker="B",character="B")
        cast = dict(cast={"B":dict(delivery="Hafif yerel aksanını koru.")})
        result = radio_delivery.stable(raw, raw, cast, None)
        self.assertIn("Fısılda", result["direction"])
        self.assertTrue(result["_expressive"])
        self.assertNotIn("dinleyiciye", result["direction"])
        self.assertTrue(result["direction"].startswith("Hafif yerel aksanını koru."))

    def test_change_inside_long_take_preserves_surrounding_phrases(self):
        base = sound(125)
        ref = dict(analyze(base, 7),samples=5)
        pause = np.zeros(SR//2)
        src = np.r_[base,pause,sound(154,.28),pause,base]
        row = dict(boundary="tek",mode="narration",words=20,measure=analyze(src,20))
        def shift(part,step):
            return np.r_[pause[:SR//4],sound(154*2**(step/12),.28),pause[:SR//4]]
        out, change = radio_timbre.follow(src, row, ref, None, None, shift)
        self.assertEqual(len(src),len(out))
        self.assertEqual(len(change["sections"]),1)
        self.assertTrue(-.9<=change["sections"][0][-1]<0)
        np.testing.assert_array_equal(src[:3*SR],out[:3*SR])
        np.testing.assert_array_equal(src[-3*SR:],out[-3*SR:])
        self.assertLess(analyze(out[4*SR:6*SR],4)["pitch"], analyze(src[4*SR:6*SR],4)["pitch"])
        bad = radio_timbre.follow(src, row, ref, None, None, lambda w,_:np.zeros_like(w))
        self.assertIs(bad[0],src)
        self.assertIsNone(bad[1])

    def test_level_uses_same_role_and_mode_and_respects_performance(self):
        orig = sound(125)
        ref = dict(analyze(orig, 7),samples=4)
        row = dict(boundary="tek",mode="narration",words=12,name="A",measure=analyze(orig,12))
        data = np.tile(orig,6)
        rows = [dict(row,start_frame=i*len(orig),end_frame=(i+1)*len(orig)) for i in range(6)]
        rows[3].update(name="B")
        rows[4].update(mode="scene")
        rows[5].update(boundary="tahmini")
        levels = radio_timbre.levels(data[:,None],rows)
        self.assertEqual(set(levels), {("A","narration")})
        db = levels["A","narration"]
        out, change = radio_timbre.follow(orig*.66,row,ref,db,None,Mock())
        self.assertLessEqual(change["balance_db"],1.65)
        self.assertGreater(radio_timbre.level(out),radio_timbre.level(orig*.66))
        for override in [dict(_overlap=True),dict(boundary="tahmini"),dict(_intentional=True),
                         dict(acting=dict(emotion="fear")),dict(response="shock"),dict(mode="inner")]:
            self.assertIs(radio_timbre.follow(orig,dict(row,**override),ref,db+2,None,Mock())[0],orig)

    def test_monitor_after_treatment_does_not_mix_characters_or_modes(self):
        voice = np.r_[sound(125),sound(180),sound(124),sound(128)]
        rows = [dict(line=i+1, name=name, mode=mode, group=i+1, words=10, boundary="tek",
                     start_frame=i*3*SR, end_frame=(i+1)*3*SR, measure=None)
                for i,(name,mode) in enumerate([("A","narration"),("B","scene"),("A","scene"),("A","narration")])]
        radio_tone.direct(np.column_stack([voice,voice]),rows,{},dry=True)
        self.assertEqual(radio_quality.transitions(rows),[(1,4)])
        self.assertTrue(all("_join" not in r for r in rows))


class DramaticPause(unittest.TestCase):
    def test_only_verified_silence_and_updated_times(self):
        for text,kind in [("Sonra durdum. Kapı açıldı.", "stillness"),
                          ("Oraya gittim. Nasıl çıkmıştı?", "doubt"),
                          ("Birden anladım. Beni tanımıştı.", "discovery")]:
            base,rows,lines,meta=solo(text)
            mix,new,gaps=radio_rhythm.arrange(base,rows,lines,meta)
            gap,=gaps
            self.assertEqual(gap.response,kind)
            self.assertTrue(90*MS<=len(mix)-len(base)<=380*MS)
            self.assertEqual(new["takes"][0]["end"],len(mix))
            self.assertEqual(rows[0]["end_frame"],len(mix))
            np.testing.assert_array_equal(mix[mix[:,0]!=0],base[base[:,0]!=0])
            event,=radio_rhythm.events(gaps,1350)
            self.assertEqual(event["when"],"dramatic_pause")
            self.assertEqual(event["start_ms"],4350)
            rest=rows[0]["rest"]
            self.assertEqual(event["end_ms"]-event["start_ms"],rest["duration_ms"])
            radio_space.holds(rows,gaps)
            music=np.ones_like(mix)
            radio_space.quieten(music,rows)
            self.assertTrue(0<np.min(music)<.5)
            np.testing.assert_array_equal(music[:2*SR],1.)
            json.dumps(rows)

    def test_faint_room_tone_but_not_soft_breath_can_be_extended(self):
        base,rows,lines,meta=solo("Sonra durdum. Kapı açıldı.")
        bed = np.random.default_rng(24).uniform(-.003, .003, size=(300*MS,1))
        base[3000*MS:3300*MS] = bed
        breath = base.copy()
        breath[3140*MS:3160*MS] = .008
        self.assertIs(radio_rhythm.arrange(breath,rows,lines,meta)[0],breath)
        out,_,gaps=radio_rhythm.arrange(base,rows,lines,meta)
        self.assertEqual(len(gaps),1)
        self.assertGreater(len(out),len(base))
        np.testing.assert_array_equal(out[:3*SR],base[:3*SR])
        np.testing.assert_array_equal(out[-3*SR:],base[-3*SR:])

    def test_breath_joint_effect_and_indirect_speech_keep_original_timing(self):
        for opts in (dict(boundary="tahmini"), dict(_overlap=True),dict(action_frame="reported"),
                     dict(mode="inner"),dict(music_cue="sting_reveal"),dict(during="pages"),dict()):
            base,rows,lines,meta=solo("Sonra durdum. Kapı açıldı.",**opts)
            if not opts:
                base[3150*MS-2:3150*MS+2,:]=.05
            self.assertIs(radio_rhythm.arrange(base,rows,lines,meta)[0],base)
        for text in ("Bir şey duydum. Eve gittim.", "Sanki herkes sustu. Öyle sandım.", "Sonra durdum."):
            base,rows,lines,meta=solo(text)
            self.assertIs(radio_rhythm.arrange(base,rows,lines,meta)[0],base)

    def test_controls_use_final_mix_clock_and_no_dialogue(self):
        rows=[dict(line=i+1,name="<Ece>",mode="narration",radio_start_ms=6500*i+1350,
                   radio_end_ms=6500*i+7350) for i in range(2)]
        rows[0]["rest"]=dict(kind="doubt",start_ms=2800,duration_ms=640)
        with TemporaryDirectory() as tmp:
            control=Path(tmp)/"kontrol.html"
            radio_quality.page(control,rows,dict(comparisons=[],pronunciation=[],transitions=[(1,2)]))
            html=control.read_text(encoding="utf8")
            self.assertIn("Ses sürekliliği",html)
            self.assertIn('data-start="1350" data-end="13850"',html)
            self.assertIn("640 ms",html)
            self.assertIn("&lt;Ece&gt;",html)
