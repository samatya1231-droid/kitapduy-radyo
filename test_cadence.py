import unittest
from copy import deepcopy

import numpy as np

import radio_breath
import radio_quality
import radio_rhythm
from radio_rhythm import MS
from radio_score import SR
from test_rhythm import dialogue


def pair(question="Orada mıydın?", answer="Evet.", period=170, gap=600):
    audio, rows, lines, meta = dialogue(question, answer)
    t = np.arange(len(audio)) / SR
    contour = .015 + .13 * (.5 - .5*np.cos(2*np.pi*t*1000/period))**2
    audio[:] = (np.sin(2*np.pi*t*220) * contour)[:, None]
    audio[SR-gap*MS//2:SR+gap*MS//2] = 0.
    return audio, rows, lines, meta


def render(data):
    src, rows, lines, meta = data
    original = deepcopy(lines)
    out, updated, gaps = radio_rhythm.arrange(src, rows, lines, meta)
    np.testing.assert_array_equal(src[src[:,0] != 0], out[out[:,0] != 0])
    assert updated["takes"][-1]["end"] == len(out) == rows[-1]["end_frame"]
    assert lines == original
    return list(radio_rhythm.events(gaps, 1350))


def duration(event):
    return event["end_ms"] - event["start_ms"]


class CadenceTests(unittest.TestCase):
    def test_same_reply_follows_local_tempo_and_two_questions_need_space(self):
        fast, = render(pair(period=130))
        slow, = render(pair(period=240))
        both, = render(pair(question="Orada mıydın? Gördün mü?", period=130))
        self.assertTrue(all(e["cadence"] for e in (fast, slow, both)))
        self.assertGreater(duration(slow), duration(fast)+45)
        self.assertGreater(duration(both), duration(fast)+45)
        self.assertEqual(fast["start_ms"], 2050)

    def test_hesitation_extends_only_silence_and_keeps_quick_response_distinct(self):
        slow, = render(pair(answer="Belki.", gap=200))
        self.assertEqual(slow["response"], "hesitant")
        self.assertTrue(450 <= duration(slow) <= 550)
        data = pair(answer="Çabuk!")
        data[2][1]["direction"] = "İlk sözü keskin ver."
        fast, = render(data)
        self.assertTrue(110 <= duration(fast) <= 190)
        self.assertFalse(list(radio_rhythm.interruptions(data[1], 1350)))

    def test_sudden_discovery_is_not_a_neutral_echo(self):
        flat = pair("O adam gitti.", "Gitti mi?")
        surprise = deepcopy(flat)
        surprise[2][1]["direction"] = "Hayretle sor."
        a, = render(flat)
        b, = render(surprise)
        self.assertEqual(b["response"], "shock")
        self.assertGreater(duration(b), duration(a)+100)

    def test_preserve_both_channels_and_explicit_timing(self):
        for setting in ("breath", "other", "wait", "music", "overlap", "narration", "do_not_cut"):
            data = pair()
            src, rows, lines, _ = data
            if setting == "breath":
                src[SR:SR+300,0] = .007
            if setting == "other":
                src[SR:SR+300,1] = .004
            if setting == "wait":
                lines[0]["pause_ms"] = 850
            if setting == "music":
                rows[0]["music_cue"] = "sting"
            if setting == "overlap":
                rows[0]["_overlap"] = True
            if setting == "narration":
                rows[0]["mode"] = "narration"
            if setting == "do_not_cut":
                lines[1]["direction"] = "Sözünü kesme."
            self.assertIs(radio_rhythm.arrange(*data)[0], src, setting)

    def test_existing_stress_does_not_get_another_boost(self):
        level = np.full(50, -20.)
        row = dict(_cadence="certain")
        self.assertGreater(radio_breath._opening(row, level, -20, 0)[1], 0.)
        level[:10] = -15.
        self.assertEqual(radio_breath._opening(row, level, -20, 0)[1], 0.)
        level[:10] = -26.
        self.assertEqual(radio_breath._opening(dict(_cadence="hesitant"), level, -20, 0)[1], 0.)

    def test_preview_uses_final_clock_and_escapes_names(self):
        data = pair()
        event, = render(data)
        for row in data[1]:
            row.update(radio_start_ms=row["start_ms"]+1350, radio_end_ms=row["end_ms"]+1350)
        data[1][0]["name"] = "<Ali>"
        clip, = radio_quality.reaction_clips(data[1], [event], {})
        self.assertIn("&lt;Ali&gt;", clip)
        self.assertIn(f"{duration(event)} ms", clip)
        self.assertIn('data-start="1260"', clip)
        self.assertIn(f'data-end="{data[1][-1]["radio_end_ms"]}"', clip)
