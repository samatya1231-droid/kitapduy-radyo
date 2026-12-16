import json
import unittest

import numpy as np

from pilot import directed_lines, tighten_dialogue_pauses
from radio_reaction import classify
from radio_rhythm import MS, arrange, events
from test_radio_actions import setup


def dialogue(*texts):
    rows, lines, voice = setup(texts, seconds=1, group=1, boundary="tahmini")
    voice[:] = .13
    for i, row in enumerate(rows):
        row["name"] = "AB"[i % 2]
        lines[i].update(speaker=row["name"], direction="Açık konuş.", pause_ms=260)
        if i:
            voice[(1000*i-300)*MS:(1000*i+300)*MS] = 0
    return np.column_stack((voice, voice)), rows, lines, {"takes": [dict(start=0, end=len(voice))]}


class RhythmTest(unittest.TestCase):
    def test_adapted_text_and_legacy_prompts_are_unchanged(self):
        _, _, lines, _ = dialogue("Birini çağırayım mı?", "Çabuk! Ne duruyorsun?")
        old = directed_lines(lines, responsive=True)
        new = directed_lines(lines, responsive=True, reactions=True)
        self.assertIn("Soruyu az önce duydun", old[1]["direction"])
        self.assertIn("Son heceyi", new[1]["direction"])
        self.assertNotIn(lines[0]["text"], new[1]["direction"])
        self.assertEqual(new[1]["text"], lines[1]["text"])
        self.assertEqual(lines[1]["direction"], "Açık konuş.")
        self.assertEqual(new[0], old[0])

    def test_replies_respect_intent(self):
        for reply, direction, expected in [
            ("HAYIR.", None, "certain"), ("ÇABUK!", "", "urgent"),
            ("Belki.", "", "hesitant"), ("Evet.", "Tereddüt ederek", "hesitant"),
            ("Bendim.", "İtiraf et.", "reluctant"), ("Yukarıdaydım.", "", "answer"),
        ]:
            self.assertEqual(classify(dict(text="Neredeydin?"), dict(text=reply, direction=direction)), expected)
        self.assertEqual(classify(dict(text="Ben…"), dict(text="Biliyorum.")), "interrupt")
        self.assertEqual(classify(dict(text="Bir ses."), dict(text="Nasıl bir ses?")), "follow_up")

    def test_edit_middle_only_and_remap_two_boundaries(self):
        base, rows, lines, meta = dialogue("Çağırayım mı?", "Çabuk! Duydun mu?", "Evet.")
        original = base.copy()
        out, updated, gaps = arrange(base, rows, lines, meta)
        self.assertEqual([g.trim for g in gaps], [425*MS, 365*MS])
        self.assertEqual(updated["takes"][0]["end"], 2210*MS)
        self.assertEqual(rows[-1]["end_ms"], 2210)
        self.assertEqual(rows[-1]["base_end_frame"], len(base))
        self.assertEqual(meta["takes"][0]["end"], len(base))
        np.testing.assert_array_equal(base, original)
        np.testing.assert_array_equal(out[out[:,0] != 0], original[original[:,0] != 0])
        timing = list(events(gaps, 1350))
        # Retimed frames also feed nested motion and effects in zamanlama.json.
        json.dumps(dict(lines=rows, takes=updated["takes"], events=timing))
        self.assertEqual([e["end_ms"]-e["start_ms"] for e in timing], [175, 235])
        self.assertEqual(timing[1]["base_start_ms"], 1700)
        self.assertEqual(timing[1]["start_ms"], 1700+1350-425)

    def test_keep_breaths_and_ambiguous_boundaries(self):
        for amplitude, length in [(.004, 130), (.007, 1)]:
            base, rows, lines, meta = dialogue("Duydun mu?", "Evet.")
            base[1000*MS:1000*MS+length] = amplitude
            self.assertIs(arrange(base, rows, lines, meta)[0], base)
        for key, value in [("scene", 2), ("name", "A"), ("mode", "narration"), ("mode", "inner"),
                           ("before", "door"), ("during", "paper"), ("music_cue", "sting"),
                           ("start_frame", 980*MS)]:
            base, rows, lines, meta = dialogue("Duydun mu?", "Evet.")
            rows[1][key] = value
            self.assertFalse(arrange(base, rows, lines, meta)[2], key)

    def test_protect_script_pauses_and_delayed_response(self):
        base, rows, lines, meta = dialogue("Duydun mu?", "Belki.")
        lines[0]["pause_ms"] = 930
        self.assertFalse(arrange(base, rows, lines, meta)[2])
        lines[0]["pause_ms"] = 200
        lines[1]["direction"] = "Kapı kolu yokla."
        self.assertFalse(arrange(base, rows, lines, meta)[2])
        lines[1]["direction"] = ""
        self.assertEqual(arrange(base, rows, lines, meta)[2][0].trim, 115*MS)

    def test_separate_takes_keep_authored_gap(self):
        base, rows, lines, meta = dialogue("Çağırayım mı?", "Çabuk!")
        rows[1]["group"] = 2
        lines[0]["pause_ms"] = 350
        meta["takes"] = [dict(start=0, end=800*MS), dict(start=1200*MS, end=len(base))]
        _, updated, gaps = arrange(base, rows, lines, meta)
        self.assertEqual(gaps[0].trim, 250*MS)
        self.assertEqual(updated["takes"][1]["start"], rows[1]["start_frame"] + round(200*MS*350/600))

    def test_source_cleanup_skips_expressive_or_multi_turn_takes(self):
        for texts in [("Geldin mi?", "Belki."), ("Geldin mi?", "Evet.", "Nereden?")]:
            base, _, lines, _ = dialogue(*texts)
            lines[0]["pause_ms"] = 200
            pcm = (base[:, 0]*32000).astype("<i2").tobytes()
            self.assertEqual(tighten_dialogue_pauses(pcm, lines), pcm)
