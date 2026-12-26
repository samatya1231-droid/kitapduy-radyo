"""Studio timing on synthetic local recordings with deliberately uneven pauses."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import pilot
import pilot_mix
import radio_actions
import radio_alignment as align
import radio_foley
import radio_motion
import radio_quality
import radio_rhythm
import radio_studio as studio
import radio_wordmarks as marks
from radio_score import SR
from test_radio_actions import setup
from test_rhythm import dialogue


TEXT = "Burada kimse yoktu. Çekmeceyi açtım. Zarf oradaydı."
MS = SR//1000
FRAMES = [[u*MS,v*MS] for u,v in [(200,400),(400,700),(740,1200),(4300,4700),
                                   (4700,5750),(6200,7100),(7100,8400)]]


def recording():
    signal = np.zeros(9*SR, np.float32)
    for start,end in [(200,1200),(4300,5750),(6200,8400)]:
        a,b = start*MS,end*MS
        signal[a:b] = .12*np.sin(np.arange(b-a)*2*np.pi*245/SR)
    return signal


def play(text=TEXT, cue="none", frames=None, **options):
    rows, lines, _ = setup([text], seconds=9, name="Deniz", space="wood_room", group=1,
                           measure=None, boundary="tek", during=cue)
    voice = recording()
    row = rows[0]
    row.update(options)
    if frames:
        row["_word_frames"] = frames
    align.prepare(rows, lines, voice)
    radio_foley.apply(rows, lines, {}, voice, studio.find_speech_valleys, "Test")
    radio_motion.plan(rows, lines, voice, studio.find_speech_valleys)
    mix, _, events = studio.score(np.zeros((len(voice),2),np.float32),rows,"kapali","Test",0,voice)
    assert np.isfinite(mix).all()
    json.dumps(events, allow_nan=False)
    return row, events, mix


class Timing(unittest.TestCase):
    def test_drawer_follows_verb_in_second_clause_not_three_second_silence(self):
        for cue in ("none","drawer","drawer_wood"):
            _, events, mix = play(cue=cue)
            event, = events
            self.assertEqual(event["timing"], "speech")
            self.assertEqual(event["word_index"], 5)
            self.assertTrue(4900 < event["start_ms"] < 5750)
            self.assertFalse(mix[:4*SR].any())
            self.assertTrue(mix[4*SR:6*SR].any())
            self.assertIn("Konuşma ritminden tahmin", "".join(radio_quality.timed_clips(events)))

    def test_timestamp_overrides_estimate_and_keeps_final_master_offset(self):
        row, events, _ = play(cue="drawer",frames=FRAMES)
        event, = events
        self.assertEqual((event["timing"], event["start_ms"]), ("word", 4826))
        self.assertEqual((event["word_start_ms"], event["word_end_ms"]), (4700,5750))
        shifted = {}
        align.mark(shifted,row,row["_during_frame"],2*SR)
        self.assertEqual(shifted["word_start_ms"],6700)
        self.assertIn("Döküm zamanı", "".join(radio_quality.timed_clips(events)))

    def test_door_filter_and_sound_agree_at_spoken_action(self):
        row,events,_ = play(TEXT.replace("Çekmeceyi","Kapıyı"),"door_open",FRAMES)
        row.pop("_during_frame")
        rows,lines,voice = setup(["Kapıyı açtım."],seconds=2,name="Deniz",space="wood_room",during="door_open")
        voice[:] = recording()[4200*MS:6200*MS]
        lines[0]["movement"] = "next_room"
        align.prepare(rows,lines,voice)
        radio_foley.apply(rows,lines,{},voice,studio.find_speech_valleys,"Test")
        radio_motion.plan(rows, lines, voice, studio.find_speech_valleys)
        self.assertEqual(rows[0]["motion"]["door_frame"], rows[0]["_during_frame"])
        self.assertEqual(events[0]["word_index"],5)

    def test_ambiguous_action_or_no_evidence_preserves_legacy_pause(self):
        row,events,_ = play("Çekmeceyi açtım. Çekmeceyi açtım.", "drawer")
        self.assertNotIn("_during_frame", row)
        self.assertEqual(events[0]["aligned"], "valley")
        for options in (dict(_overlap=True),dict(mode="inner"),dict(action_frame="reported"),
                        dict(space="telephone"),dict(boundary="tahmini")):
            row = dict(start_frame=0,end_frame=9*SR,mode="scene")
            row.update(options)
            align.prepare([row],[dict(text=TEXT)],recording())
            self.assertNotIn("_clock",row)
        for signal in [np.zeros(SR), np.ones(SR), np.zeros(20)]:
            row = dict(start_frame=0,end_frame=len(signal),mode="scene")
            align.prepare([row],[dict(text=TEXT)],signal)
            self.assertNotIn("_clock",row)

    def test_wrong_or_silent_word_span_reverts_to_local_estimate(self):
        for frames in [FRAMES[:-1], FRAMES[:3]+[[2*SR,3*SR]]+FRAMES[4:], [[0,1]]*7]:
            _,events,_ = play(cue="drawer",frames=frames)
            self.assertEqual(events[0]["timing"], "speech")

    def test_after_cue_moves_once_into_the_breath_while_the_story_continues(self):
        rows, lines, voice = self.late_cue()
        radio_foley.retime_after(rows, lines, voice, studio.find_speech_valleys)
        self.assertEqual((rows[0]["during"], rows[0]["after"]), ("door_creak_open", "none"))
        self.assertEqual(lines[0]["after"], "door_creak_open")
        # Extra room at the end ensures an accidental second cue would be audible.
        mix, _, events = studio.score(np.zeros((11*SR,2),np.float32),rows,"kapali","Test",0,voice)
        event, = events
        self.assertEqual((event["timing"], event["word_index"]), ("speech", 5))
        self.assertLess(abs(event["start_ms"]-5750), 40)
        self.assertEqual(event["retimed_from_ms"], 9080)
        self.assertTrue(mix[5750*MS:6050*MS].any())
        self.assertFalse(mix[9*SR:].any())
        self.assertIn("öne alındı", "".join(radio_quality.timed_clips(events)))

    @staticmethod
    def late_cue(phrase="Kapı açıldı.", cue="door_creak_open", marks=None):
        rows, lines, _ = setup([TEXT.replace("Çekmeceyi açtım.", phrase)], seconds=9, mode="narration",
                               name="Deniz", after=cue, space="wood_room", boundary="tek")
        lines[0]["after"] = cue
        voice = recording()
        if marks:
            rows[0]["_word_frames"] = marks
        align.prepare(rows,lines,voice)
        radio_foley.apply(rows,lines,{},voice,studio.find_speech_valleys,"Test")
        return rows, lines, voice

    def test_different_actions_use_exact_marks_even_without_a_breath(self):
        for phrase, cue in (("Kapıyı kapattı.", "door_close"), ("Cekmeceyi acti.", "drawer_wood"),
                            ("Fincanı bıraktı.", "glass_set"), ("Anahtarları çıkardı.", "keys_jingle"),
                            ("Işığı söndürdü.", "light_switch"), ("Kapıya vurdu.", "knock"),
                            ("Sayfayı çevirdi.", "page_single")):
            with self.subTest(cue=cue):
                rows, lines, voice = self.late_cue(phrase, cue, FRAMES)
                radio_foley.retime_after(rows, lines, voice, lambda *args, **kwargs: [])
                row = rows[0]
                self.assertEqual(row["during"], cue)
                self.assertTrue(4700*MS < row["_during_frame"] < 5750*MS)
                event = {}
                align.mark(event, row, row["_during_frame"], 2*SR)
                self.assertEqual((event["timing"], event["word_end_ms"]), ("word",7750))

    def test_leave_uncertain_actions_and_directed_or_busy_slots_alone(self):
        for opts in ({"_directed_cues": ["after"]}, {"mode":"scene"}, {"action_frame":"reported"},
                     {"_overlap": True}, {"space":"telephone"}, {"motion":{"kind":"away"}},
                     {"_after":True}, {"during":"paper"}, {"_clock":[]},
                     {"_details":[("paper_slide",5700*MS,np.zeros(200*MS),0,"near","prop")]}):
            rows, lines, voice = self.late_cue()
            rows[0].update(opts)
            radio_foley.retime_after(rows, lines, voice, studio.find_speech_valleys)
            self.assertEqual(rows[0]["after"], "door_creak_open")
        for phrase in ("Kapı açılmadı.", "Kapı açıldı mı?", "Sanki kapı açıldı.",
                       "Kapı açıldı. Kapı açıldı.", "“Kapı açıldı” dedi.", "Kapıyı açsaydı."):
            rows, lines, voice = self.late_cue(phrase)
            radio_foley.retime_after(rows, lines, voice, studio.find_speech_valleys)
            self.assertEqual(rows[0]["after"], "door_creak_open")

    def test_no_jump_to_unrelated_pause_or_away_from_next_actors_reaction(self):
        rows, lines, voice = self.late_cue()
        radio_foley.retime_after(rows, lines, voice, lambda *a, **kw: [(1200*MS,4300*MS)])
        self.assertNotIn("_during_frame", rows[0])
        rows.append({"reaction":{"slot":"after"}})
        lines.append({"text":"Ne oldu?"})
        radio_foley.retime_after(rows, lines, voice, studio.find_speech_valleys)
        self.assertNotIn("_during_frame", rows[0])
        rows, lines, voice = self.late_cue("Kapı açıldı.", marks=FRAMES)
        lines[0]["text"] = "Burada kimse yoktu. Zarf oradaydı. Kapı açıldı."
        align.prepare(rows,lines,voice)
        radio_foley.retime_after(rows, lines, voice, studio.find_speech_valleys)
        self.assertNotIn("_during_frame", rows[0])

    def test_editing_a_pause_remaps_each_turn_relative_to_its_new_start(self):
        base,rows,lines,meta = dialogue("Çağırayım mı?", "Çabuk! Duydun mu?", "Evet.")
        rows[-1]["_word_frames"] = [[400*MS,650*MS]]
        _,_,gaps = radio_rhythm.arrange(base,rows,lines,meta)
        start,end = rows[-1]["_word_frames"][0]
        elapsed = sum(g.trim for g in gaps)
        self.assertEqual(rows[-1]["start_frame"]+start,2400*MS-elapsed)
        self.assertEqual(end-start,250*MS)

    def test_joint_turn_marks_split_and_trim(self):
        turns = [dict(speaker="A",pause_ms=120,text="Valla görmedik."),
                 dict(speaker="B",pause_ms=650,text="Görmedik!")]
        signal = (np.sin(np.arange(400*MS)*.1)*9000).astype("<i2").tobytes()
        pcm = signal + bytes(680*MS*2) + signal
        frames = [[0,180*MS],[180*MS,400*MS],[1080*MS,1480*MS]]
        out = pilot.tighten_dialogue_pauses(pcm,turns,marks=frames)
        self.assertEqual(len(out)//2, SR)
        spans = align.turn_frames(dict(start=SR,end=2*SR,word_frames=frames),turns)
        self.assertEqual(spans[1],[[600*MS,SR]])
        self.assertEqual(align.turn_frames(dict(start=0,end=SR,word_frames=[]),turns),[None,None])

    def test_sidecar_is_text_free_and_cannot_follow_a_retake(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"01-01.pcm"
            pcm = (recording()*32767).astype("<i2").tobytes()
            marks.store(path,pcm,TEXT,FRAMES,pilot.save)
            self.assertNotIn("Burada",path.with_suffix(".words").read_text())
            self.assertIsNone(marks.read(path,pcm,"Başka bir metin",0,9*SR))
            self.assertIsNone(marks.read(path,pcm+b"00",TEXT,0,9*SR))
            adjusted = marks.read(path,pcm,TEXT,100*MS,8700*MS)
            self.assertEqual(adjusted[4][0],4600*MS)
            path.with_suffix(".words").write_text("{")
            self.assertIsNone(marks.read(path,pcm,TEXT,0,9*SR))

    def test_apostrophe_and_invalid_numbers(self):
        pcm = bytes(2*SR)
        for start in (None, True, "0", float("nan"), -1, float("inf")):
            transcript = marks.Transcript(dict(text="Ada'nın",words=[dict(word="Ada'nın",start=start,end=.5)]))
            self.assertIsNone(marks.approved("Ada'nın",transcript,pcm))
        transcript = marks.Transcript(dict(text="Ada'nın",words=[dict(word="Ada’nın",start=.1,end=.5)]))
        self.assertEqual(marks.approved("Ada'nın",transcript,pcm),[[100*MS,300*MS],[300*MS,500*MS]])

    def test_actual_mix_keeps_validated_marks_and_no_private_fields(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder/"01-01.pcm"
            pcm = (recording()*32767).astype("<i2").tobytes()
            path.write_bytes(pcm)
            marks.store(path,pcm,TEXT,FRAMES,pilot.save)
            line = dict(speaker="A",character="Deniz",perspective="narration",direction="Sakin anlat.",
                        before="none",during="drawer",after="none",text=TEXT,pause_ms=250)
            scenes = [dict(ambience="room",space="wood_room",lines=[line])]
            studio.write(folder/"senaryo.json",dict(title="Mektup",theme="kapali",scenes=scenes))
            pilot_mix.render(scenes,folder,folder)
            report = studio.render_studio(folder,theme="kapali")
            timeline = json.loads((folder/"zamanlama.json").read_text(encoding="utf8"))
            event, = [e for e in timeline["events"] if e.get("cue") == "drawer"]
            self.assertEqual(report["effect_timing"]["word"],1)
            self.assertEqual(event["word_index"],5)
            self.assertTrue(event["word_start_ms"] <= event["start_ms"] <= event["word_end_ms"])
            self.assertFalse({"_hits","_clock","_word_frames","_during_frame"} & timeline["lines"][0].keys())
            self.assertIn("Döküm zamanı",(folder/"ses-kontrol.html").read_text(encoding="utf8"))
