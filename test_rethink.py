"""Dry takes and acting notes for changing one's mind within a single line."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_exchange
import radio_phrasing
import radio_quality
import radio_rethink as rt
import radio_rhythm
import radio_tone
from radio_rhythm import MS, SR
from test_interplay import ip, project, record, turn

DATE = "Salı… hayır, çarşamba."


def script(text=DATE, cue="Ona söyle.", **fields):
    return project(turn("A", cue, text, **fields), conversation_style=ip.CONVERSATION_STYLE,
                   rethink_style=rt.STYLE)


def freeze(s):
    rt.freeze(s, pilot.recording_scenes(s, "single"))


class Acting(unittest.TestCase):
    def test_three_readings_in_dialogue_and_recovery(self):
        for text, cue, kind, cut in [
                ("Ben… yok, biz kazanacağız.", "Kendini düzelt.", "correct", 1),
                ("Senin yüzünden! Bunu söylememeliydim.", "Pişmanlıkla söyle.", "regret", 2),
                ("Sana bir şey… neyse, boş ver.", "Söylemekten vazgeç.", "withdraw", 3)]:
            s = project(turn("A", text="Ne oldu?"), turn("B", cue, text),
                        conversation_style=ip.CONVERSATION_STYLE, rethink_style=rt.STYLE)
            source = deepcopy(s)
            scenes = pilot.recording_scenes(s, "gemini-3.8-flash-tts")
            b = record(s)[1]
            self.assertEqual(source, s)
            self.assertEqual((b["text"], b["speaker"]), (text, "B"))
            self.assertIn(rt.READINGS[kind].cue, b["direction"])
            self.assertIn(cue, b["direction"])
            self.assertLessEqual(len(b["direction"]), 250)
            rt.freeze(s, scenes)
            saved = s["scenes"][0]["lines"][1]["rethink"]
            self.assertEqual((saved["kind"], saved["after_word"]), (kind, cut))
            restored = record(json.loads(json.dumps(s)), "single")[1]
            self.assertEqual(saved, restored["_rethink"])
            self.assertEqual(b["direction"], restored["direction"])

    def test_known_switch_and_apology_with_evidence(self):
        for text in (DATE, "Salı, daha doğrusu çarşamba.", "Salı... pardon, çarşamba."):
            self.assertEqual(rt.identify(text, ""), ("correct", 1))
        self.assertEqual(rt.identify("Git! Özür dilerim.", "pismanlikla"), ("regret", 1))
        self.assertEqual(rt.identify("Söyleyecektim — vazgeçtim.", ""), ("withdraw", 1))
        self.assertEqual(rt.identify("Gidiyorum. Sözümü geri alıyorum.", ""), ("regret", 1))

    def test_no_guess_from_punctuation_report_questions_or_conflicts(self):
        for text in ("Dün… yok oldu.", "Git! Özür dilerim.", "Anladım… neyse ki.",
                     "Ben… ben dönerim.", "Salı… hayır, çarşamba mı?", "Gün… hayır, saat... yok, dakika.",
                     "Saat üç… hayır, 4.", "Salı… hayır, çarşamba dedi.", "“Git! Keşke demeseydim.”",
                     "Yanılmışım. Bunu söylememeliydim sanıyorsun.", "Ben…"):
            self.assertIsNone(rt.identify(text, ""), text)
        for cue in ("Tek nefeste söyle.", "Alayla söyle.", "Hiç durma.", "Vurgula.", "Pişman olma."):
            self.assertNotIn("_rethink", record(script(cue=cue))[0], cue)
        for field in ({"perspective": "narration"}, {"action_frame": "reported"}, {"emotion": "neutral"},
                      {"space": "telephone"}, {"during": "paper"}, {"pause_ms": -40}):
            self.assertNotIn("_rethink", record(script(**field))[0], field)

    def test_voice_identity_and_pace(self):
        for pace, target in [("atik", 270), ("ölçülü", 335)]:
            s = script()
            s["cast"] = {"A": {"name": "Ada", "delivery": "Net konuş.", "speech": {"pace": pace}}}
            b = record(s)[0]
            self.assertIn("Net konuş.", b["direction"])
            self.assertIn("Ses rengini koru.", b["direction"])
            self.assertEqual(b["_rethink"]["target_ms"], target)
        long = script(cue="Sözünü dinletirken gözlerini karşısındakinden ayırma. "
                          "Ona gideceğiniz tarihi hatırlatırken yanlış anlaşılmaktan korktuğunu sezdir. "
                          "Takvime baktığında tarihin değiştiğini anlamışsın.")
        freeze(long)
        self.assertNotIn("rethink", long["scenes"][0]["lines"][0])

    def test_legacy_and_locked_decisions(self):
        s = script()
        del s["rethink_style"]
        freeze(s)
        self.assertNotIn("rethink_locked", s)
        self.assertNotIn("_rethink", record(s)[0])
        self.assertTrue(radio_exchange.correction(DATE))
        self.assertTrue(radio_exchange.correction("Ben… ben dönerim.", repetitions_only=True))
        s = script()
        freeze(s)
        line = s["scenes"][0]["lines"][0]
        line["rethink"]["target_ms"] = 4000
        self.assertNotIn("_rethink", record(s)[0])
        line.pop("rethink")
        self.assertNotIn("_rethink", record(s)[0])


def take(pause=180, *, marked=True, boundary="tek", text=DATE):
    s = script(text)
    freeze(s)
    length = 2020+pause
    waves = np.sin(2*np.pi*200*np.arange(length*MS)/SR).astype(np.float32)*.13
    waves[700*MS:(700+pause)*MS] = 0
    base = np.column_stack((waves, waves))
    row = {"start_frame": 0, "end_frame": len(base), "start_ms": 0, "end_ms": length,
           "scene": 1, "line": 1, "group": 1, "name": "Ada", "boundary": boundary, "mode": "scene",
           "before": "none", "during": "none", "after": "none", "music_cue": "none"}
    if marked:
        row["_word_frames"] = [[0, 690*MS], [(710+pause)*MS, 1300*MS], [1400*MS, (length-10)*MS]]
    return s, row, base


def mix(s, row, base):
    lines = s["scenes"][0]["lines"]
    out, meta, gaps = radio_rhythm.arrange(base, [row], lines, {"takes": [{"start": 0, "end": len(base)}]}, script=s)
    radio_phrasing.mark([row], lines, out[:, 0], SR)
    return out, meta, gaps, radio_tone.phrase_dynamics(out[:, 0], row)


class Studio(unittest.TestCase):
    def test_only_lengthens_the_pause_and_remaps_the_next_word(self):
        s, row, base = take()
        out, meta, gaps, shaped = mix(s, row, base)
        self.assertEqual(row["rethink"]["status"], "shaped")
        self.assertEqual([g.response for g in gaps], ["self_edit"])
        self.assertEqual(row["rethink"]["added_ms"], 120)
        self.assertEqual(row["_word_frames"][1][0], 1010*MS)
        self.assertEqual(row["end_ms"], 2320)
        self.assertEqual(len(out), meta["takes"][0]["end"])
        np.testing.assert_array_equal(out[:700*MS], base[:700*MS])
        np.testing.assert_array_equal(out[1000*MS:], base[880*MS:])
        self.assertFalse(shaped[700*MS:1000*MS].any())
        self.assertLess(np.std(shaped[:700*MS]), np.std(out[:700*MS, 0]))
        self.assertGreater(np.std(shaped[1000*MS:]), np.std(out[1000*MS:, 0]))
        self.assertLessEqual(np.max(abs(shaped)), .13*10**(.65/20))
        np.testing.assert_array_equal(shaped[1480*MS:], out[1480*MS:, 0])
        row.update(name="<Ada>", radio_start_ms=200, radio_end_ms=2520)
        clips = list(radio_quality.rethink_clips([row, row]))
        self.assertEqual(len(clips), 1)
        self.assertIn("&lt;Ada&gt;", clips[0])
        self.assertIn("180 ms → 300 ms", clips[0])
        self.assertIn('data-end="2520"', clips[0])

    def test_never_compress_or_exaggerate(self):
        for pause, added in [(150, 145), (260, 0), (420, 0)]:
            s, row, base = take(pause, marked=False)
            base[700*MS+pause*MS:] *= 1.6
            out, _, _, shaped = mix(s, row, base)
            self.assertEqual(row["rethink"]["added_ms"], added)
            self.assertEqual(len(out)-len(base), added*MS)
            np.testing.assert_array_equal(out[:, 0], shaped)

    def test_regret_and_withdrawal_have_different_contours(self):
        for text, kind, emphasis in [("Senin yüzünden! Bunu söylememeliydim.", "regret", 1),
                                     ("Sana… neyse, boş ver.", "withdraw", -1)]:
            s, row, base = take(310, marked=False, text=text)
            out, _, _, shaped = mix(s, row, base)
            self.assertEqual(row["rethink"]["kind"], kind)
            self.assertEqual(row["rethink"]["duration_ms"], rt.READINGS[kind].wait_ms)
            delta = np.std(shaped[:700*MS])-np.std(out[:700*MS, 0])
            self.assertGreater(delta*emphasis, 0)
            self.assertLess(np.std(shaped[-1320*MS:]), np.std(out[-1320*MS:, 0]))

    def test_shared_take_with_verified_words_and_edit_limit(self):
        s, row, base = take(boundary="tahmini")
        other = deepcopy(row)
        other.update(line=2, start_frame=len(base), end_frame=2*len(base), start_ms=2200, end_ms=4400)
        lines = s["scenes"][0]["lines"]
        lines.append(deepcopy(lines[0]))
        both = np.concatenate((base, base))
        out, _, gaps = radio_rhythm.arrange(both, [row, other], lines,
                                            {"takes": [{"start": 0, "end": len(both)}]}, script=s)
        self.assertEqual([g.line for g in gaps], [1])
        self.assertEqual(row["rethink"]["duration_ms"], 300)
        self.assertEqual(other["rethink"]["status"], "directed")
        self.assertEqual(other["start_ms"], 2320)
        np.testing.assert_array_equal(out[other["start_frame"]:], base)

    def test_veto_when_consonant_breath_or_timing_is_in_doubt(self):
        for reason in ("noise", "missing", "ambiguous", "marks", "overlap", "short", "changed", "effect"):
            s, row, base = take(95 if reason == "short" else 180, marked=reason not in ("missing", "ambiguous"))
            if reason == "noise":
                base[735*MS:747*MS, 1] = .03
            if reason == "missing":
                row["boundary"] = "tahmini"
            if reason == "ambiguous":
                base[1350*MS:1600*MS] = 0
            if reason == "marks":
                row["_word_frames"][0][1] = 800*MS
            if reason == "overlap":
                row["_overlap"] = True
            if reason == "effect":
                row["during"] = "paper"
            if reason == "changed":
                s["scenes"][0]["lines"][0]["text"] = "Salı günü gel."
            out, _, gaps, shaped = mix(s, row, base)
            self.assertFalse(gaps, reason)
            self.assertNotIn("phrasing", row, reason)
            self.assertNotIn("duration_ms", row.get("rethink", {}), reason)
            np.testing.assert_array_equal(out, base)
            np.testing.assert_array_equal(shaped, base[:, 0])
