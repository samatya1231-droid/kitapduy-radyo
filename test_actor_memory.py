"""Offline character continuity tests across casts, takes, drafts and scene cuts."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import radio_delivery
import radio_emotion as acting
import radio_episode
import radio_memory
import radio_quality
import radio_tension
from radio_tone import SR, phrase_dynamics
from test_emotion import turn
from test_emotional_arc import script
from test_episode import plan, scene


def episode(*lines):
    data = script(*lines)
    data.update(memory_style=radio_memory.STYLE, tension_style=radio_tension.STYLE,
                voice_style=radio_delivery.STYLE, identity_style=radio_delivery.IDENTITY_STYLE,
                turn_style=pilot.radio_exchange.STYLE,
                cast={"A": {"name": "A", "delivery": "Dolgun bir sesle konuş."},
                      "B": {"name": "B", "delivery": "Tok ve doğal konuş."}})
    return data


def beats(data):
    return [b for group in radio_tension.plan(data) for b in group]


def takes(data):
    return [t for s in pilot.recording_scenes(data, "single")
            for take in s["lines"] for t in take.get("turns", [take])]


def close(data):
    return acting.closing_moods(data["scenes"], data["cast"], planner=radio_tension.plan,
                                memory_style=radio_memory.STYLE)


def news():
    return turn("A", text="Çok üzgünüm. Babanızı kaybettik.")


def decision():
    return turn("B", text="Ben giderim.", emotion="resolve")


def story():
    data = episode(news(), turn("B", text="Ne zaman?"), turn("A", text="Bu sabah."), decision())
    data["scenes"].append({"continues": True, "lines": [
        turn("A", text="Sizi bekleyeyim mi?"), turn("B", text="Kapıyı açık bırakın."),
        turn("B", text="Ceketim nerede?")]})
    return data


class ActorMemory(unittest.TestCase):
    def test_one_actors_decision_does_not_erase_personal_news(self):
        data = story()
        saved = deepcopy(data)
        arc = beats(data)
        self.assertEqual([arc[i] for i in (0, 2, 4)], [None]*3)
        self.assertEqual([arc[i]["emotion"] for i in (1, 3, 5, 6)], ["sorrow", "resolve", "sorrow", "sorrow"])
        self.assertEqual([arc[i]["emotional_memory"]["phase"] for i in (1, 3, 5, 6)],
                         ["onset", "reaction", "return", "settle"])
        self.assertEqual(arc[5]["source"], "previous_scene")
        self.assertEqual(arc[5]["from_line"], 4)
        self.assertLess(arc[6]["strength"], arc[5]["strength"])
        self.assertEqual(arc[5]["emotional_memory"]["origin"], 2)
        self.assertEqual(data, saved)

    def test_voices_words_and_legacy_prompts_stay_separate(self):
        data = story()
        previous = deepcopy(data)
        del previous["memory_style"]
        old, current = takes(previous), takes(data)
        self.assertEqual([(t["speaker"], t["text"]) for t in old],
                         [(t["speaker"], t["text"]) for t in current])
        self.assertEqual(takes(previous), old)
        self.assertNotIn("hüzün", old[5]["direction"])
        self.assertEqual(current[1]["direction"].count("sindir"), 1)
        self.assertIn("Kararını net söyle", current[3]["direction"])
        self.assertIn("hüzün", current[3]["direction"])
        self.assertIn("hüzün sesinde", current[5]["direction"])
        for i in (1, 3, 5, 6):
            self.assertTrue(current[i]["direction"].startswith("Tok ve doğal konuş."))
            self.assertLessEqual(len(current[i]["direction"]), 250)
            self.assertNotIn("Babanızı", current[i]["direction"])
            self.assertTrue(current[i]["_expressive"])

    def test_immediate_surprise_and_explicit_sorrow_after_news(self):
        for mood in ("surprise", "sorrow", "resolve"):
            data = episode(news(), turn("B", emotion=mood), turn("B"))
            self.assertEqual(beats(data)[1]["emotion"], mood)
            self.assertEqual(beats(data)[2]["emotion"], "sorrow")
        for other in (turn("A", text="Babanız oldu."), turn("A", text="Babanızı kaybettik mi?"),
                      turn("A", text="“Babanızı kaybettik.”"), dict(news(), action_frame="reported")):
            self.assertNotIn("emotional_memory", beats(episode(other, decision()))[-1])
        self.assertNotIn("emotional_memory", beats(episode(news(), decision(), turn("C")))[1])

    def test_short_explicit_narrator_bridge_preserves_actor_only(self):
        data = episode(news(), turn("B", emotion="surprise"))
        data["scenes"].append({"continues": True, "lines": [turn("N", text="Kapı açıldı.")]})
        self.assertIn("hüzün sürüyor", close(data)["B"])
        data["scenes"].append({"continues": True, "lines": [turn("B")]})
        state = beats(data)
        self.assertIsNone(state[2])
        self.assertEqual(state[-1]["from_line"], 2)
        self.assertEqual(state[-1]["emotion"], "sorrow")
        for marker in ("Kapı " * 21, "Ertesi sabah.", "Yıllar sonra karşılaştılar."):
            cut = deepcopy(data)
            cut["scenes"][1]["lines"][0]["text"] = marker
            self.assertIsNone(beats(cut)[-1])
        for index in (1, 2):
            cut = deepcopy(data)
            cut["scenes"][index]["continues"] = False
            self.assertIsNone(beats(cut)[-1])

    def test_release_new_identity_or_time_cut_clears_trace(self):
        for end in ("relief", "neutral", "joy"):
            data = episode(news(), decision(), turn("B", emotion=end), turn("B"))
            self.assertNotIn("emotional_memory", beats(data)[2] or {})
            self.assertNotEqual((beats(data)[3] or {}).get("emotion"), "sorrow")
        data = story()
        data["scenes"][1]["lines"][1]["character"] = "Cem"
        self.assertIsNone(beats(data)[5])
        for split in (turn("N", text="Bir süre sonra kapı açıldı."), turn("N", text="Dışarıda " * 21)):
            self.assertIsNone(beats(episode(news(), decision(), split, turn("B")))[-1])

    def test_concern_belongs_to_one_actor_and_a_report_cannot_replace_it(self):
        for mood in ("anger", "fear", "worry", "shame", "sorrow"):
            start = turn("B", emotion=mood, emotion_hold=True)
            data = episode(start, decision(), turn("B", text="Dün onu gördüm.", emotion="joy"),
                           turn("C"), turn("B"), turn("B", emotion="relief"), turn("B"))
            arc = beats(data)
            self.assertIsNone(arc[3])
            self.assertNotIn("emotional_memory", arc[2] or {})
            self.assertEqual(arc[4]["emotion"], mood)
            self.assertEqual(arc[4]["emotional_memory"]["age"], 2)
            self.assertTrue(arc[4]["unresolved"])
            self.assertEqual(arc[5]["stage"], "release")
            self.assertIsNone(arc[6])

    def test_personal_news_fades_by_own_replies_not_other_peoples_lines(self):
        data = episode(news(), turn("B"), *[turn("A") for _ in range(6)], decision(),
                       *[turn("B") for _ in range(5)])
        arc = beats(data)
        self.assertEqual(arc[8]["emotional_memory"]["age"], 1)
        self.assertEqual(arc[-2]["emotional_memory"]["age"], 5)
        self.assertIsNone(arc[-1])
        held = episode(turn("B", emotion="fear", emotion_hold=True), decision(),
                       *[turn("B") for _ in range(7)])
        self.assertTrue(beats(held)[-1]["unresolved"])

    def test_draft_does_not_relabel_a_report_as_a_present_reaction(self):
        data = episode(news(), decision(), turn("B", text="Dün onu gördüm.", emotion="joy"))
        self.assertEqual(close(data), {"B": "Kararlılık · hüzün sürüyor"})
        data["scenes"][0]["lines"].append(turn("N", text="Sokak " * 21))
        self.assertFalse(close(data))

    def test_concealed_concern_stays_hidden_through_a_decision(self):
        first = turn("B", "Kaygını gizle.", emotion="worry", emotion_hold=True)
        data = episode(first, decision(), turn("B"))
        started, acted, later = beats(data)
        self.assertEqual(started["stage"], "held")
        self.assertIn("belli etme", acting.note(acted))
        self.assertEqual(later["stage"], "held")
        self.assertEqual(later["emotion"], "worry")
        self.assertNotIn("ilk sözde", acting.note(later))

    def test_writer_receives_the_same_context_after_interruption(self):
        with TemporaryDirectory() as tmp:
            first = scene(275)
            first["lines"][-2].update(emotion="worry", emotion_hold=True)
            first["lines"][-1].update(emotion="resolve")
            args = ("Öykü.", 10, "model", "Son.", Path(tmp) / "draft.json", pilot.valid_script)
            with patch.object(radio_episode, "request_json", side_effect=[plan(4), first, RuntimeError("ara")]) as write:
                with self.assertRaisesRegex(RuntimeError, "ara"):
                    radio_episode.long_script(*args)
                before = json.loads(write.call_args.args[2])["önceki_sahnenin_duyguları"]
                self.assertEqual(before, {"Elif": "Kararlılık · kaygı sürüyor"})
            with patch.object(radio_episode, "request_json", side_effect=[scene(275) for _ in range(3)]) as write:
                radio_episode.long_script(*args)
                self.assertEqual(write.call_count, 3)
                self.assertEqual(before, json.loads(write.call_args_list[0].args[2])["önceki_sahnenin_duyguları"])

    def test_listening_and_gain_match_the_correct_return_with_no_script_in_html(self):
        rows = [{"line": i+1, "mode": "scene", "name": t["speaker"], "radio_start_ms": 2000*i,
                 "radio_end_ms": 2000*i+1600} for i, t in enumerate(takes(story()))]
        acting.mark(rows, story(), planner=radio_tension.plan)
        raw = .1*np.sin(np.arange(SR)*.073)
        rendered = phrase_dynamics(raw, rows[5])
        self.assertEqual(len(rendered), len(raw))
        self.assertTrue(all(abs(x) < .6 for x in rows[5]["acting"]["gain_db"]))
        np.testing.assert_array_equal(np.sign(rendered), np.sign(raw))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ses-kontrol.html"
            radio_quality.page(path, rows, {"comparisons": [], "pronunciation": []})
            text = path.read_text(encoding="utf-8")
            self.assertIn("ilk duyguya dönüş", text)
            self.assertIn("Kararlılık · hüzün sürüyor", text)
            self.assertNotIn("Kapıyı açık", text)
