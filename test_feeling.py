"""No network or generation required for scene-continuity tests."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

import pilot
import pilot_gemini
import radio_delivery
import radio_emotion as acting
import radio_quality
import radio_timbre
from radio_tone import SR, phrase_dynamics
from test_emotion import turn
from test_emotional_arc import flat, script


def worried():
    return turn("A", emotion="worry", emotion_hold=True, text="Bizi gördüler mi?")


class FeelingTests(unittest.TestCase):
    def test_concern_outlasts_ordinary_decay_but_not_a_release(self):
        data = script(worried(), turn("B", emotion="surprise"),
                      *[turn("A") for _ in range(6)], turn("B"), turn("B"),
                      turn("A", emotion="relief"), turn("A"))
        original = deepcopy(data)
        beats = flat(data)
        self.assertEqual(data, original)
        self.assertEqual(beats[7]["from_line"],7)
        self.assertEqual(beats[7]["replies"],6)
        self.assertEqual(acting.label(beats[7]),"Kaygı sürüyor")
        self.assertTrue(.5 < beats[7]["strength"] < beats[2]["strength"])
        self.assertTrue(radio_timbre.expressive(dict(acting=beats[7])))
        self.assertEqual(beats[8]["emotion"],"surprise")
        self.assertIsNone(beats[9])
        self.assertEqual(beats[10]["stage"],"release")
        self.assertIsNone(beats[11])
        self.assertFalse(acting.closing_moods(data["scenes"], {}))

    def test_comfort_does_not_resolve_and_warning_reaches_only_the_listener(self):
        data = script(worried(), turn("B",text="Sakin ol."), turn("A"),
                      turn("B", text="Peşimizdeler!"), turn("A"), turn("A",emotion="neutral"), turn("A"))
        start, b, comfort, other, alarm, clear, end = flat(data)
        self.assertEqual(comfort["source"], "comfort")
        self.assertEqual((alarm["source"], alarm["stage"]), ("warning","rise"))
        self.assertEqual(alarm["from_line"],3)
        self.assertEqual(alarm["emotion"],start["emotion"])
        self.assertTrue(all(t is None for t in (b, other, clear, end)))
        self.assertIn("yumuşa",acting.note(comfort))
        self.assertIn("artsın",acting.note(alarm))

    def test_no_guess_from_a_report_quote_time_jump_or_unrelated_speaker(self):
        for edits in (dict(text="Peşimizdeler mi?"),dict(text="“Peşimizdeler!”"),
                      dict(text="Peşimizdeler, dedi."),dict(pause_ms=-60),
                      dict(action_frame="reported"),dict(perspective="inner")):
            source = dict(turn("B",text="Peşimizdeler!"), **edits)
            self.assertNotEqual(flat(script(worried(),source,turn("A")))[-1]["source"], "warning")
        warning = turn("B",text="Bizi takip ediyorlar.")
        self.assertIsNone(flat(script(warning, turn("A")))[1])
        self.assertNotEqual(flat(script(worried(),warning,turn("A"),turn("C")))[2]["source"],"warning")
        self.assertEqual(flat(script(worried(),warning,turn("A",emotion="resolve")))[2]["emotion"],"resolve")
        self.assertIsNone(flat(script(worried(),turn("N",text="Saatler sonra eve döndük."),turn("A")))[-1])

    def test_short_narration_bridges_only_an_explicitly_connected_dialogue(self):
        bridge = turn("N",text="O sırada kapının kolu oynadı.",perspective="narration")
        for at_end in (True,False):
            data = script(worried(), *([bridge] if at_end else []))
            data["scenes"].append(dict(continues=True, lines=([] if at_end else [bridge])+[turn("A")]))
            result = flat(data)
            self.assertIsNone(result[1])
            self.assertEqual(result[2]["from_line"],1)
            self.assertEqual(result[2]["source"],"previous_scene")
            self.assertFalse(acting.linked(*data["scenes"]))
            self.assertIn("nedeni",acting.closing_moods(data["scenes"],{})["A"])
            for changes in (dict(text="Ertesi gün yine geldiler."),dict(text="Bir an. "*20),
                            dict(action_frame="reported")):
                copy = deepcopy(data)
                copy["scenes"][0 if at_end else 1]["lines"][1 if at_end else 0].update(changes)
                self.assertIsNone(flat(copy)[2])
            data["scenes"][1]["continues"] = False
            self.assertIsNone(flat(data)[2])

    def test_same_actor_narrating_or_quoting_cannot_replace_their_scene_feeling(self):
        data = script(worried(), turn("A",perspective="narration"),
                      turn("A", action_frame="reported",emotion="anger"),turn("A"))
        start, narrative, quoted, final = flat(data)
        self.assertIsNone(narrative)
        self.assertEqual(quoted["emotion"],"anger")
        self.assertEqual(final["from_line"],1)
        self.assertEqual(start["emotion"],final["emotion"])
        data["scenes"].append(dict(continues=True,lines=[turn("A",character="Yeni kişi")]))
        self.assertIsNone(flat(data)[-1])

    def test_writer_cleaning_and_resume(self):
        self.assertNotIn("emotion_hold",pilot_gemini._LINE_REQUIRED)
        for edits, keep in [({},True),(dict(emotion_hold="true"),False),(dict(emotion_hold=1),False),
                            (dict(perspective="inner"),False),(dict(action_frame="reported"),False),
                            (dict(emotion="neutral"),False),(dict(emotion="relief"),False)]:
            line = dict(worried(), **edits)
            data = dict(cast={"A":dict(name="A",delivery="Açık konuş.")},scenes=[dict(lines=[line])])
            pilot_gemini._prepare_performances(data)
            self.assertEqual("emotion_hold" in line,keep)
        data = script(worried(), *[turn("A") for _ in range(5)])
        saved = json.loads(json.dumps(data))
        self.assertEqual(acting.closing_moods(data["scenes"],{}),acting.closing_moods(saved["scenes"],{}))

    def test_cached_v3_prompts_and_actor_identity_stay_intact(self):
        data = script(worried(), turn("B",text="Sakin ol."), turn("A",text="Şu soruşturma mı?"),
                      turn("B", text="Peşimizdeler!"),turn("A"),*[turn("A") for _ in range(4)])
        data.update(voice_style=radio_delivery.STYLE, diction_style="tr-v1",
                    cast={"A":dict(delivery="Ölçülü konuş.")})
        saved = deepcopy(data)
        def lines(version):
            return pilot.recording_scenes(dict(data, emotion_style=version),"single")[0]["lines"]
        old = lines("dialogue-v3")
        new = lines(acting.STYLE)
        self.assertEqual(old,lines("dialogue-v3"))
        self.assertEqual(data,saved)
        self.assertEqual([t["text"] for t in new],[t["text"] for t in old])
        self.assertNotIn("Biraz yumuşa",old[2]["direction"])
        self.assertNotIn("Kaygını koru",old[-1]["direction"])
        for part in ("Ölçülü konuş.","Ş sesini net söyle.","Biraz yumuşa"):
            self.assertIn(part,new[2]["direction"])
        self.assertIn("Uyarıyla",new[4]["direction"])
        self.assertIn("Kaygını koru",new[-1]["direction"])
        self.assertTrue(all(len(line["direction"]) <= 250 for line in new))

    def test_gently_shaped_response_keeps_pitch_samples_and_avoids_overlap(self):
        dry = .12*np.sin(np.arange(2*SR)*.052)
        for text in ("Peşimizdeler!","Sakin ol."):
            beat = flat(script(worried(),turn("B",text=text),turn("A")))[-1]
            row = dict(mode="scene",acting=beat,boundary="tek")
            shaped = phrase_dynamics(dry,row)
            self.assertEqual(len(shaped),len(dry))
            np.testing.assert_array_equal(np.sign(shaped),np.sign(dry))
            start, end = beat["gain_db"]
            self.assertEqual(end>start, text=="Peşimizdeler!")
            self.assertLessEqual(max(abs(start),abs(end)),1.1)
            np.testing.assert_array_equal(phrase_dynamics(dry,dict(row,_overlap=True)),dry)

    def test_listening_card_covers_both_sides_of_exchange(self):
        data = script(worried(),turn("B",text="Sakin ol."),turn("A"))
        rows = [dict(line=i+1, mode="scene",name=slot,radio_start_ms=1350+2000*i,
                     radio_end_ms=2850+2000*i) for i,slot in enumerate("ABA")]
        acting.mark(rows,data)
        with TemporaryDirectory() as tmp:
            page = Path(tmp)/"control.html"
            radio_quality.page(page,rows,dict(comparisons=[],pronunciation=[]))
            html = page.read_text(encoding="utf8")
            self.assertIn('data-start="1350" data-end="6850">Sahne içinde dinle',html)
            self.assertIn("teselliye yanıt",html)
            self.assertNotIn("Sakin ol.",html)
        rows[-1]["radio_end_ms"] = 68000
        self.assertFalse(radio_quality.acting_context([rows[0],rows[-1]]))
