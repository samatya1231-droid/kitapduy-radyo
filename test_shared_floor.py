"""A supplied ending, an excited entry and a voluntary handoff are distinct."""
from copy import deepcopy
import unittest

import numpy as np

import radio_completion
import radio_interplay as ip
import radio_rhythm
import radio_tone
import scene_rehearsal
from radio_rhythm import MS, SR
from test_exchange import record
from test_rhythm import dialogue
from test_spontaneous import case


def pair(first="Yine geç kaldıysam…", answer="Daha başlamadık.", cue="Sözü devral."):
    s = case(first, answer, cue, anticipation_style=ip.ANTICIPATION_STYLE,
             floor_style=ip.FLOOR_STYLE, overlap_style=ip.OVERLAP_STYLE,
             completion_style=radio_completion.FAMILIAR)
    s["scenes"][0]["lines"][0]["pause_ms"] = 250
    return s


def fixture():
    s = pair()
    lines = s["scenes"][0]["lines"]
    audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
    audio[:800*MS] = audio[1200*MS:] = .075
    rows[0]["_word_frames"] = [[0, 200*MS], [220*MS, 410*MS], [420*MS, 790*MS]]
    rows[1]["_word_frames"] = [[220*MS, 450*MS], [460*MS, 950*MS]]
    return s, lines, rows, audio, meta


class SharingTests(unittest.TestCase):
    def test_rehearsal_distinguishes_completion_and_joyful_entry(self):
        script, scenes = scene_rehearsal.prepare("son-sira")
        turns = [t for take in scenes[0]["lines"] for t in take.get("turns", [take])]
        self.assertEqual(len(turns), 6)
        self.assertEqual([t["text"] for t in script["scenes"][0]["lines"]], [t["text"] for t in turns])
        self.assertEqual(turns[0]["_offer_sentence"], turns[1]["_finish_sentence"])
        self.assertEqual(turns[5]["_entrance"], "eager")
        self.assertIn(ip.RELEASE["eager"], turns[4]["direction"])
        self.assertNotIn("_entry_window_ms", turns[5])
        self.assertTrue(all(len(t["direction"]) <= 250 and t["pause_ms"] >= 0 for t in turns))
        self.assertEqual(turns, record(script))

    def test_open_turn_has_two_independent_roles(self):
        s = pair()
        before = deepcopy(s)
        for model in ("single", "gemini-3.8-flash-tts"):
            left, right = record(s, model)
            self.assertIn("devamından vazgeçip", left["direction"])
            self.assertIn("Yarım bıraktığını duy", right["direction"])
            self.assertNotIn("_interrupted", left)
            self.assertNotIn("_takeover", right)
            self.assertEqual(right["_entrance"], "take_floor")
            self.assertGreaterEqual(left["pause_ms"], 100)
        self.assertEqual(s, before)
        s.pop("floor_style")
        self.assertNotIn("_entrance", record(s)[1])

    def test_new_completion_needs_the_missing_predicate(self):
        s = pair("Şimdi yapmamız gereken…", "…hemen eve dönmek.", "Devam et.")
        self.assertEqual(record(s)[1]["_response"], "finish")
        for ending in ("…ben de geleceğim.", "…ne oldu?", "…dün akşam.", "…yola çıkmak mı?"):
            t = pair("Şimdi yapmamız gereken…", ending, "Devam et.")
            self.assertNotIn("_finish_sentence", record(t)[1])
        s.pop("floor_style")
        self.assertNotIn("_finish_sentence", record(s)[1])

    def test_an_ellipsis_is_not_an_invitation(self):
        for field, value in [("action_frame", "reported"), ("speaker", "N"), ("after", "knock"),
                             ("pause_ms", 700), ("emotion", "fear"), ("perspective", "narration"),
                             ("direction", "Tereddütle sözü ara."), ("direction", "Fısıldayarak konuş."),
                             ("text", "Daha gelmedi…"), ("text", "Orada Selma…"), ("text", "Saat yedi…")]:
            s = pair()
            s["scenes"][0]["lines"][0][field] = value
            self.assertNotEqual(record(s)[1].get("_entrance"), "take_floor", (field, value))
        for cue in ("Karşılık ver.", "Sözünü kesmeden bekle.", "Sözü devralma.", "Saçını kestir."):
            self.assertNotEqual(record(pair(cue=cue))[1].get("_entrance"), "take_floor", cue)
        s = pair()
        s["scenes"][0]["space"] = "telephone"
        self.assertNotEqual(record(s)[1].get("_entrance"), "take_floor")

    def test_excited_entry_requires_matching_delivery_and_text(self):
        for text, ok in (("Kazandık! İnanamıyorum.", True), ("Kazandık mı?", False), ("Kazandık.", False)):
            s = pair(answer=text, cue="Heyecanla söze katıl.")
            self.assertEqual(record(s)[1].get("_entrance") == "eager", ok)
            s["cast"] = {"A": {"name": "A"}, "B": {"name": "B", "speech": {"surprise": "temkinli"}}}
            self.assertNotEqual(record(s)[1].get("_entrance"), "eager")

    def test_only_null_samples_removed_and_marks_follow_speech(self):
        s, lines, rows, audio, meta = fixture()
        audio[800*MS:804*MS] = .0005
        audio[1196*MS:1200*MS] = .0005
        out, clock, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=s)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].response, "take_floor")
        self.assertEqual(rows[1]["quick_entry"]["final_ms"], 175)
        np.testing.assert_array_equal(out[out.any(axis=1)], audio[audio.any(axis=1)])
        self.assertEqual(rows[0]["floor_turn"]["role"], "leave")
        self.assertEqual(rows[1]["floor_turn"]["role"], "enter")
        self.assertEqual(clock["takes"][0]["end"], len(out))
        pos = rows[1]["start_frame"]+rows[1]["_word_frames"][0][0]
        self.assertEqual(pos, 1220*MS-gaps[0].trim)

    def test_unsafe_transitions_keep_audio(self):
        for issue in ("other_channel", "bad_mark", "uncertain", "overlap", "no_words", "actor_wait"):
            s, lines, rows, audio, meta = fixture()
            if issue == "other_channel":
                audio[995*MS:1005*MS, 1] = .019
            if issue == "bad_mark":
                rows[0]["_word_frames"][-1][1] = 900*MS
            if issue == "uncertain":
                rows[1]["reply_alignment"] = "uncertain"
            if issue == "overlap":
                rows[0]["_overlap"] = True
            if issue == "no_words":
                rows[1].pop("_word_frames")
            if issue == "actor_wait":
                lines[1]["direction"] = "Bitirmesini bekle."
            out, _, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=s)
            self.assertFalse(gaps, issue)
            self.assertNotIn("floor_turn", rows[1], issue)
            np.testing.assert_array_equal(out, audio)

    def test_emphasis_only_at_the_join(self):
        frames = np.arange(SR)
        voice = .1*np.sin(frames*.09)
        turn = dict(kind="take_floor", role="leave")
        release = radio_tone.floor_gain(voice, frames, turn)
        self.assertLess(release[-1], .95)
        self.assertGreater(release.min(), .85)
        self.assertEqual(release[SR//2], 1.)
        enter = radio_tone.floor_gain(voice, frames, dict(kind="eager", role="enter"))
        self.assertGreater(enter[1], 1.)
        self.assertLess(enter.max(), 1.07)
        self.assertEqual(enter[-1], 1.)
        voice[-200*MS:] *= .22
        self.assertEqual(radio_tone.floor_gain(voice, frames, turn), 1.)
