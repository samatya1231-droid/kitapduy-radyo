"""A supplied ending, an excited entry and a voluntary handoff are distinct."""
from copy import deepcopy
import unittest

import numpy as np

import radio_completion
import radio_interplay as ip
import radio_quality
import radio_rejoin
import radio_reply_mix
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


class SharedStartTests(unittest.TestCase):
    def setUp(self):
        self.script, self.scenes = scene_rehearsal.prepare("satilik-dukkan")
        self.lines = self.script["scenes"][0]["lines"]

    def test_one_take_three_distinct_cues_and_a_real_answer(self):
        take, = self.scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual(turns, record(deepcopy(self.script)))
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in self.lines])
        self.assertEqual(self.lines[-1]["resumption"], "shared_start")
        for model in ("single", "gemini-3.8-flash-tts"):
            group = record(self.script, model)[-3:]
            self.assertEqual([t["speaker"] for t in group], ["B", "A", "B"])
            for turn, cue in zip(group, radio_rejoin.SHARED_CUES, strict=True):
                self.assertIn(cue, turn["direction"])
                self.assertLessEqual(len(turn["direction"]), 250)
                self.assertGreaterEqual(turn["pause_ms"], 0)
                self.assertNotIn("_interrupted", turn)
                self.assertNotIn("projection", turn)
            self.assertNotEqual(group[-1].get("_response"), "resume")
        self.script.pop("shared_start_style")
        old = record(self.script)
        self.assertNotIn("_resumption", old[-1])
        self.assertIn(ip.CUES["take_floor"], old[-2]["direction"])

    def test_one_word_start_and_anger_preserve_the_actors_own_positions(self):
        self.lines[-3]["text"] = "Ama…"
        for i in (-3, -2, -1):
            source = deepcopy(self.script)
            lines = source["scenes"][0]["lines"]
            lines[i]["emotion"] = "anger"
            turns = record(source)
            self.assertEqual(turns[-1]["_resumption"], "shared_start")
            self.assertIn("öfke", turns[i]["direction"].lower())
            self.assertNotIn("_reply_shape", turns[-1])
            self.assertNotIn("uzaklaş", turns[-3]["direction"])
            self.assertTrue(all("Ses rengini koru." in t["direction"] for t in turns[-3:]))

    def test_no_guess_from_punctuation_or_a_different_conversation(self):
        for index, change in (
            (-3, dict(direction="Sözü ona bırak.")), (-3, dict(text="Ama ben—")),
            (-3, dict(text="Ben hiç görmedim…")), (-3, dict(text="Saat iki…")),
            (-3, dict(text="Ama Selim…")), (-3, dict(text="Bak bunu sana anlatacağım…")),
            (-3, dict(after="knock")), (-2, dict(space="telephone")), (-2, dict(action_frame="reported")),
            (-2, dict(direction="Sözü devralma.")), (-2, dict(listener_beat="prepare")),
            (-1, dict(text="…diyecektim.")), (-1, dict(perspective="inner")), (-1, dict(speaker="C", character="Ali")),
            (-1, dict(direction="Sözünü kes.")), (-1, dict(space="small_cabin")), (-1, dict(emotion="fear")),
        ):
            with self.subTest(change=change):
                s = deepcopy(self.script)
                s["scenes"][0]["lines"][index].update(change)
                turns = record(s)
                self.assertNotIn("_resumption", turns[-1])
                radio_rejoin.freeze(s, [{"lines": turns}])
                self.assertNotIn("resumption", s["scenes"][0]["lines"][-1])

    def studio(self, issue=None):
        lines = self.lines[-3:]
        audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
        audio *= np.sin(np.arange(len(audio))*.09)[:, None]
        lead = 155 if issue == "no_room" else 170
        audio[:lead*MS] = 0
        for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
            count = len(line["text"].split())
            row.update(name=line["character"], space="wood_room", _seat=(-.21 if i == 1 else .21))
            start = lead if i == 0 else 300
            points = np.linspace(start*MS, 700*MS, count+1).astype(int).tolist()
            row["_word_frames"] = [list(pair) for pair in zip(points, points[1:])]
        if issue == "existing_air":
            audio[50*MS:100*MS, 1] = .015
        elif issue == "marks":
            rows[1].pop("_word_frames")
        elif issue == "short":
            audio[2*SR-300*MS:2*SR-45*MS] = .13
            audio[2*SR+45*MS:2*SR+300*MS] = .13
        elif issue == "uncertain":
            rows[1]["reply_alignment"] = "uncertain"
        out, _, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=self.script)
        np.testing.assert_array_equal(out[out != 0], audio[audio != 0])
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        original = out.copy()
        radio_reply_mix.listeners(rows, lines, out, out[:, 0], radio_rhythm.shared_quiet, None, preparation=True)
        np.testing.assert_array_equal(out, original)
        mix = np.zeros_like(out)
        events = [dict(when="before", start_ms=0, end_ms=100)] if issue == "effect" else []
        radio_reply_mix.mix_listeners(mix, rows, 0, events)
        self.assertFalse(np.any(mix[out != 0]))
        return rows, gaps, mix, events

    def test_shared_start_uses_a_short_entry_then_waits_for_the_answer(self):
        rows, gaps, mix, events = self.studio()
        self.assertEqual([g.response for g in gaps], ["shared_start_enter", "shared_start_return"])
        self.assertEqual(rows[0]["floor_turn"]["role"], "leave")
        self.assertLess(rows[1]["resumption"]["final_ms"], rows[2]["resumption"]["final_ms"])
        self.assertGreaterEqual(rows[2]["resumption"]["final_ms"], 250)
        event, = events
        self.assertEqual((event["placement"], event["actor"]), ("shared_start", "Ece"))
        self.assertLessEqual(event["end_ms"], 135)
        self.assertGreater(np.std(mix[:, 0]), np.std(mix[:, 1]))
        card, = radio_quality.returns(rows)
        self.assertIn("Murat → Ece → Murat", card)
        self.assertIn("Dinledikten sonra yanıt", card)
        self.assertIn("kısa soluk", card)
        rows, gaps, _, _ = self.studio("short")
        self.assertEqual(gaps[-1].trim, -150*MS)
        self.assertEqual(rows[-1]["resumption"]["final_ms"], 240)

    def test_breath_and_timing_vetoes(self):
        for issue in ("marks", "existing_air", "effect", "uncertain", "no_room"):
            with self.subTest(issue=issue):
                rows, edits, mix, _ = self.studio(issue)
                self.assertFalse(mix.any())
                self.assertNotIn("breath_ms", rows[1]["resumption"])
                if issue in ("marks", "uncertain"):
                    self.assertFalse(edits)
                    self.assertNotIn("floor_turn", rows[0])
