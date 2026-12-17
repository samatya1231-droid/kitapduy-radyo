from copy import deepcopy
import json
import unittest

import numpy as np

import pilot
import radio_breath
from radio_reaction import play
from radio_rhythm import MS, arrange, events
from radio_score import SR
from test_emotion import turn
from test_rhythm import dialogue


class ReplyTests(unittest.TestCase):
    def test_pair_not_the_story_topic(self):
        fear = turn("A", text="Yardım et!", emotion="fear")
        self.assertEqual(play(fear, turn("B", text="Birini çağırayım mı?")), "offer")
        self.assertEqual(play(fear, turn("B", text="Merak etme.")), "steady")
        self.assertIsNone(play(turn("A", text="Korkudan bahsetti."), turn("B", text="Merak etme.")))
        self.assertEqual(play(turn("A", text="Emin misin?"), turn("B", text="Evet.")), "insist")
        self.assertEqual(play(turn("A"), turn("B", text="Bundan emin misiniz?")), "check")
        self.assertEqual(play(turn("A"), turn("B", text="Ne?", emotion="surprise")), "shock")
        question = turn("A", text="Kim söyledi?")
        self.assertEqual(play(question, turn("B", text="Bendim.")), "admit")
        self.assertEqual(play(question, turn("B", text="Söylesem.", emotion="doubt")), "decide")
        for extra in (dict(perspective="inner"), dict(emotion="neutral"), dict(direction="Beklemeden söyle.")):
            self.assertIsNone(play(question, turn("B", text="Bendim.", **extra)))
        for speaker in ("A", "N"):
            self.assertIsNone(play(question, turn(speaker, text="Bendim.")))
        self.assertIsNone(play(question, turn("B", text="Ben değildim.")))

    def test_new_takes_only_and_no_script_text_in_the_cue(self):
        lines = [turn("A", text="Mührü kim aldı?"), turn("B", text="Bendim.", emotion="shame")]
        script = dict(recording_format="dialogue-v2", take_policy=pilot.TAKE_POLICY,
                      response_style="responsive-v1", emotion_style="dialogue-v2",
                      turn_style="dialogue-v1", scenes=[dict(lines=lines)])
        original = deepcopy(script)

        def render(s):
            return pilot.recording_scenes(s, "gemini-3.8-flash-tts")[0]["lines"][0]["turns"]

        old = render(script)
        new = render(dict(script, response_style="responsive-v2"))
        self.assertEqual([t["text"] for t in new], [t["text"] for t in old])
        self.assertIn("Bir an tart.", new[1]["direction"])
        self.assertNotIn("Mührü", new[1]["direction"])
        self.assertNotIn("Bir an tart.", old[1]["direction"])
        self.assertEqual(render(script), old)
        self.assertEqual(script, original)
        self.assertLessEqual(len(new[1]["direction"]), 250)

    def test_admission_space_in_silence_and_correct_timestamps(self):
        base, rows, lines, meta = dialogue("Kim söyledi?", "Bendim.")
        base[700*MS:850*MS] = .11
        base[1150*MS:1300*MS] = .12
        out, updated, gaps = arrange(base, rows, lines, meta)
        self.assertEqual(gaps[0].response, "admit")
        self.assertEqual(len(out)-len(base), 345*MS)
        self.assertEqual(updated["takes"][-1]["end"], len(out))
        self.assertEqual(rows[-1]["end_frame"], len(out))
        np.testing.assert_array_equal(base[base[:, 0] != 0], out[out[:, 0] != 0])
        event = next(events(gaps, 900))
        self.assertEqual(event["end_ms"]-event["start_ms"], 645)
        self.assertEqual(event["added_ms"], 345)
        json.dumps(event)

    def test_no_space_inserted_across_breath_overlap_or_authored_wait(self):
        for mode in ("breath", "overlap", "wait", "cue", "authored"):
            base, rows, lines, meta = dialogue("Kim söyledi?", "Bendim.")
            if mode == "breath":
                base[996*MS:1003*MS] = .014
            elif mode == "overlap":
                rows[0]["_overlap"] = True
            elif mode == "wait":
                lines[1]["direction"] = "Önce bekle."
            elif mode == "cue":
                rows[0]["after"] = "running"
            else:
                lines[0]["pause_ms"] = 670
            self.assertIs(arrange(base, rows, lines, meta)[0], base)


class AirTests(unittest.TestCase):
    @staticmethod
    def signal(kind="air"):
        t = np.arange(SR)/SR
        x = .15*np.sin(2*np.pi*200*t)
        x[300*MS:700*MS] = 0
        size = 200*MS
        noise = np.random.default_rng(432).standard_normal(size)
        f = np.fft.rfftfreq(size, 1/SR)
        low, high = (6200, 9000) if kind == "s" else (650, 3200)
        buf = np.fft.irfft(np.fft.rfft(noise)*((f > low) & (f < high)))
        if kind == "vowel":
            buf = np.sin(2*np.pi*750*t[:size])
        buf *= (.001 if kind == "quiet" else .013)/buf.std()
        if kind == "stop":
            buf[60*MS:] = 0
        x[400*MS:600*MS] = buf
        return np.column_stack([x, x]), dict(line=1, start_frame=0, end_frame=SR, mode="scene")

    def test_bounded_air_and_untouched_speech(self):
        x, row = self.signal()
        src = x.copy()
        moves = radio_breath.apply(x, [row])
        self.assertEqual(moves[0]["when"], "breath")
        self.assertTrue(-3 <= moves[0]["gain_db"] < 0)
        np.testing.assert_array_equal(x[:400*MS], src[:400*MS])
        np.testing.assert_array_equal(x[600*MS:], src[600*MS:])
        self.assertLess(x[500*MS:520*MS].std(), src[500*MS:520*MS].std())
        self.assertTrue(np.all(abs(x) >= .707*abs(src)))
        json.dumps(moves)

    def test_no_deessing_gating_or_panic_suppression(self):
        for kind in ("vowel", "s", "stop", "quiet", "panic", "overlap"):
            x, row = self.signal(kind)
            if kind == "panic":
                row["acting"] = dict(emotion="fear")
            if kind == "overlap":
                row["_overlap"] = True
            src = x.copy()
            self.assertFalse(radio_breath.apply(x, [row]), kind)
            np.testing.assert_array_equal(src, x)

    def test_only_first_phrase_changes_and_no_extra_peak(self):
        for choice in ("admit", "insist"):
            x, row = self.signal("quiet")
            row["response"] = choice
            src = x.copy()
            event, = radio_breath.apply(x, [row])
            self.assertEqual(event["when"], "reaction")
            self.assertEqual(event["end_ms"], 320)
            self.assertEqual(event["gain_db"] > 0, choice == "insist")
            np.testing.assert_array_equal(x[320*MS:], src[320*MS:])
            np.testing.assert_array_equal(np.sign(x), np.sign(src))
        x, row = self.signal("quiet")
        x *= 6.4
        row["response"] = "insist"
        self.assertFalse(radio_breath.apply(x, [row]))
