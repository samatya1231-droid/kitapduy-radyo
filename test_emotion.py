import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import pilot
import pilot_gemini as gemini
import radio_emotion as acting
from radio_player import player
from radio_profiles import EMOTIONS
from radio_tone import SR, phrase_dynamics


def turn(speaker, direction="Son sözü tart.", text="Dinliyorum.", **extra):
    row = dict(speaker=speaker, character=speaker, direction=direction, text=text,
               perspective="scene", before="none", pause_ms=200)
    return {**row, **extra}


class EmotionTests(unittest.TestCase):
    def test_actors_reenter_with_separate_emotions(self):
        lines = [turn("A", emotion="fear"), turn("B", emotion="joy"),
                 turn("A", emotion="anger", perspective="narration"),
                 turn("A", "Rahatla.", perspective="inner"), turn("A"), turn("B")]
        beats = acting.plan(lines, {})
        self.assertEqual(beats[2:4], [None, None])
        self.assertEqual([b["emotion"] for b in beats if b], ["fear", "joy", "fear", "joy"])
        self.assertEqual(beats[-1]["source"], "memory")
        self.assertEqual(acting.plan([turn("A"), turn("B")], {}), [None, None])

    def test_hidden_worry_surfaces_then_becomes_fear(self):
        delivery = "Olgun, özenli söyleyiş. Kaygını oğlundan saklamaya çalış."
        script = {"cast": {"C": dict(delivery=delivery)}}
        lines = [turn("C", delivery+" Neşeli gel."), turn("D", "Soluklan."),
                 turn("C", delivery+" Artık biraz sabırsız."), turn("D", "Ciddileş."),
                 turn("C", delivery+" Sonunda ürk."), turn("D", "Karar veremeyip sor."),
                 turn("C", delivery+" Devamı korkuyla hızlansın.", "Çabuk!")]
        original = deepcopy(lines)
        beats = acting.plan(lines, script)
        self.assertEqual([(b["emotion"], b["stage"]) for b in beats[::2]],
                         [("worry", "held"), ("worry", "rise"), ("fear", "rise"), ("fear", "peak")])
        self.assertIsNone(beats[1])
        self.assertEqual(beats[5]["emotion"], "doubt")
        coached = acting.coach(lines, script)
        self.assertIn("saklamaya", coached[0]["direction"])
        self.assertNotIn("saklamaya", coached[-1]["direction"])
        self.assertTrue(coached[-1]["direction"].startswith("Olgun, özenli söyleyiş."))
        self.assertEqual(original, lines)

    def test_release_and_neutral_clear_only_the_speaker(self):
        lines = [turn("A", "Mahcup başla, açıklarken rahatla."), turn("A"), turn("B", emotion="fear"),
                 turn("A", emotion="sorrow"), turn("B", emotion="relief"), turn("B"), turn("A"),
                 turn("A", "Öfkeyle konuş.", emotion="neutral"), turn("A")]
        beats = acting.plan(lines, {})
        self.assertEqual(beats[0]["emotion"], "shame")
        self.assertEqual(beats[0]["stage"], "release")
        self.assertEqual(beats[4]["emotion"], "fear")
        self.assertEqual(beats[6]["emotion"], "sorrow")
        for i in (1, 5, 7, 8):
            self.assertIsNone(beats[i])

    def test_no_guess_from_story_topic_or_permanent_voice(self):
        base = "Hüzünlü, genç bir ses."
        script = {"cast": {"A": dict(delivery=base)}}
        lines = [turn("A", base+" Düz anlat.", "Korku ve öfke üzerine bir kitap okumuş."),
                 turn("A", "Öfkeyle konuşma."), turn("N", "Dehşetle anlat."),
                 turn("A", "Tereddütsüz cevap ver.")]
        self.assertEqual(acting.plan(lines, script), [None]*4)
        self.assertEqual(acting.coach(lines, script), lines)

    def test_fresh_and_cached_plans_keep_same_groups_but_only_new_prompts_change(self):
        lines = [turn("A", emotion="worry"), turn("B", pause_ms=600), turn("A"), turn("B")]
        script = dict(recording_format="dialogue-v2", take_policy=pilot.TAKE_POLICY,
                      response_style="responsive-v1", scenes=[dict(lines=lines)])
        old = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
        new = pilot.recording_scenes(dict(script, emotion_style="scene-v1"), "gemini-3.8-flash-tts")
        self.assertEqual(len(new[0]["lines"]), 2)
        self.assertEqual([t["text"] for t in new[0]["lines"]], [t["text"] for t in old[0]["lines"]])
        self.assertNotIn("Kaygı", old[0]["lines"][1]["turns"][0]["direction"])
        self.assertIn("Kaygı hâlâ", new[0]["lines"][1]["turns"][0]["direction"])
        self.assertEqual(old, pilot.recording_scenes(script, "gemini-3.8-flash-tts"))
        for length in (10, 192, 234, 250):
            line = turn("A", "D"*length, emotion="fear")
            direction = acting.coach([line], {})[0]["direction"]
            self.assertTrue(direction.startswith(line["direction"]))
            self.assertLessEqual(len(direction), 250)

    def test_writer_emotion_is_optional_and_sanitized(self):
        self.assertEqual(set(gemini._LINE_FIELDS["emotion"]["enum"]), set(EMOTIONS))
        self.assertNotIn("emotion", gemini._LINE_REQUIRED)
        for mode, emotion, keep in [("scene", "worry", True), ("scene", "not-an-emotion", False),
                                    ("scene", None, False), ("inner", "fear", False)]:
            line = turn("A", perspective=mode, emotion=emotion)
            script = {"cast": {"A": {"name":"A", "delivery":"Sıcak konuş."}}, "scenes":[{"lines":[line]}]}
            gemini._prepare_performances(script)
            self.assertEqual("emotion" in line, keep)

    def test_studio_gain_is_gentle_and_does_not_move_samples(self):
        signal = np.zeros(2*SR)
        signal[SR//2:3*SR//2] = .14*np.sin(np.arange(SR)*2*np.pi*212/SR)
        original = signal.copy()
        for kind in EMOTIONS:
            lines = [turn("A", emotion=kind)]
            beat = acting.plan(lines, {})[0]
            row = dict(mode="scene", acting=beat)
            out = phrase_dynamics(signal, row)
            np.testing.assert_array_equal(signal, original)
            np.testing.assert_array_equal(np.sign(out), np.sign(signal))
            self.assertLessEqual(float(np.abs(out).max()), .14*10**(1.65/20))
            self.assertEqual(len(out), len(signal))
            if kind == "neutral":
                np.testing.assert_array_equal(out, signal)
            else:
                self.assertIn("gain_db", beat)
                json.dumps(beat)
        for values in (dict(mode="inner"), dict(mode="narration"), dict(_overlap=True)):
            row = dict({"mode":"scene", "acting":dict(emotion="fear", stage="rise")}, **values)
            self.assertIs(phrase_dynamics(signal, row), signal)
        quiet = signal[:100]
        self.assertIs(phrase_dynamics(quiet, row), quiet)

    def test_player_and_timeline_share_an_acting_cue(self):
        lines = [turn("A", "Sonunda ürk.")]
        script = {"title": "Prova", "scenes": [{"id":"oda","lines":lines}]}
        rows = [dict(scene=1,line=1,start_ms=10,end_ms=810,name="Leydi",mode="scene",boundary="tek")]
        acting.mark(rows, script)
        cue, = list(acting.events(rows, 1350))
        self.assertEqual((cue["start_ms"],cue["end_ms"]), (1360,2160))
        self.assertEqual(cue["emotion"], "fear")
        json.dumps(cue)
        with TemporaryDirectory() as tmp:
            player(Path(tmp), script, rows, {"duration_s": 3}, 1350, events=[cue])
            self.assertIn("Korku başlıyor", (Path(tmp)/"dinle.html").read_text("utf8"))
