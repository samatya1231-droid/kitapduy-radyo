"""Natural scene changes, without restarting an argument or changing a voice."""
import unittest
from copy import deepcopy

import numpy as np

import pilot
import pilot_gemini
import radio_delivery
import radio_distance
import radio_emotion
import radio_memory
import radio_tension
from radio_tone import SR, phrase_dynamics
from test_emotion import turn
from test_tension import plan, sample


def mert(**changes):
    return turn("A", character="Mert", **changes)


def followup(*lines, mood="anger"):
    script = sample()
    script.update(memory_style=radio_memory.STYLE, scene_emotion_style=radio_memory.SCENE_STYLE)
    script["scenes"][0]["lines"][0]["emotion"] = mood
    script["scenes"][0].update(space="wood_room", ambience="room")
    script["cast"]["C"] = {"name": "Cem", "delivery": "Açık konuş."}
    script["scenes"].append({"space": "exterior_open", "ambience": "none",
                             "immediate_followup": True, "lines": list(lines)})
    return script


def recorded(script):
    return [row for scene in pilot.recording_scenes(script, "single") for row in scene["lines"]]


class SceneEmotionTests(unittest.TestCase):
    def test_only_the_speakers_own_replies_advance_the_curve(self):
        cem = turn("C", character="Cem", text="Burada efendim.")
        data = followup(mert(text="Araba burada mı?"), cem, mert(text="Anahtarı verir misin?"),
                        dict(cem, text="Buyurun."), mert(text="Sağ ol."), mert(text="Gidelim."))
        data["identity_style"] = radio_delivery.IDENTITY_STYLE
        saved = deepcopy(data)
        beats = plan(data)
        self.assertEqual(beats[3::2], [None, None, None])
        personal = beats[2::2]
        self.assertEqual([b["from_line"] for b in personal], [1, 3, 5])
        self.assertEqual([b["scene_feeling"]["phase"] for b in personal], ["arrival", "ease", "settle"])
        self.assertEqual([b["strength"] for b in personal], [.80, .48, .22])
        rows = recorded(data)
        for row, beat in zip(rows[2::2], personal, strict=True):
            self.assertEqual(row["direction"].count(radio_emotion.note(beat)), 1)
            self.assertNotIn("Öfkeyi vurguyla ver.", row["direction"])
            self.assertIn("Ses rengini koru.", row["direction"])
            self.assertIn("Tok konuş.", row["direction"])
            self.assertLessEqual(len(row["direction"]), 250)
        self.assertEqual([r["text"] for r in rows], [t["text"] for s in data["scenes"] for t in s["lines"]])
        self.assertEqual(data, saved)

    def test_second_cut_does_not_reset_intensity_or_restart_clock(self):
        data = followup(mert(), mert())
        data["scenes"].append({"lines": [mert(), mert()], "immediate_followup": True})
        beats = plan(data)
        self.assertEqual([b["scene_feeling"]["origin"] for b in beats[2:5]], [1, 1, 1])
        self.assertEqual(beats[4]["strength"], .22)
        self.assertIsNone(beats[5])
        data["scenes"][0]["lines"].append(mert())
        self.assertEqual(plan(data)[3]["scene_feeling"]["phase"], "ease")

    def test_two_people_two_independent_emotions_and_no_spill_to_narration(self):
        data = followup(turn("N", text="Birlikte çıktılar."), turn("B", character="Ada"), mert(), mood="joy")
        data["scenes"][0]["lines"][1]["emotion"] = "worry"
        beats = plan(data)
        self.assertIsNone(beats[2])
        self.assertEqual([(b["emotion"], b["from_line"]) for b in beats[3:]], [("worry", 2), ("joy", 1)])
        self.assertIn("Gülümsemen", radio_emotion.note(beats[4]))

    def test_only_an_immediate_transition_links_the_same_actor(self):
        for first in (turn("A", character="Ali"), turn("B", character="Mert"), mert(action_frame="reported"),
                      mert(perspective="inner"), mert(text="Ertesi sabah geri gelirim."),
                      turn("N", text="İki yıl sonra."), turn("N", text="sessizlik " * 21)):
            with self.subTest(first=first):
                data = followup(first)
                self.assertIsNone(plan(data)[-1])
        data = followup(mert())
        data["scenes"][1]["continues"] = False
        self.assertIsNone(plan(data)[-1])
        del data["scenes"][1]["continues"], data["scenes"][1]["immediate_followup"]
        self.assertIsNone(plan(data)[-1])

    def test_no_restart_after_reconciliation_and_new_outburst_is_allowed(self):
        data = followup(mert(), mert(emotion="anger"), mert())
        data["scenes"][0]["lines"] = sample("Özür dilerim.", "Sorun değil.")["scenes"][0]["lines"]
        beats = plan(data)
        self.assertEqual(beats[3]["phase"], "accepted")
        self.assertIsNone(beats[4])
        self.assertEqual(beats[5]["source"], "script")
        self.assertEqual(beats[6]["emotion"], "anger")
        self.assertEqual(radio_emotion.closing_moods(
            data["scenes"][:1], data["cast"], planner=radio_tension.plan,
            memory_style=data["memory_style"], scene_emotion_style=data["scene_emotion_style"]), {})

    def test_unrelated_question_is_not_a_shared_conversation_or_stage(self):
        data = followup(mert(), mood="worry")
        left, right = data["scenes"]
        right.update(space=left["space"], ambience=left["ambience"])
        left["lines"][-1]["text"] = "Kapıyı açayım mı?"
        self.assertFalse(radio_distance.links(data))
        self.assertEqual(plan(data)[-1]["source"], "previous_scene")
        left["lines"][-1]["text"] = "Peşimizdeler!"
        self.assertNotIn("unresolved", plan(data)[-1])

    def test_same_argument_keeps_the_pair_until_a_new_encounter(self):
        data = followup(mert(), turn("B", character="Ada"))
        second = data["scenes"][1]
        second.pop("immediate_followup")
        second["continues"] = True
        self.assertEqual(plan(data)[2]["source"], "exchange")
        second["lines"][1] = turn("C", character="Cem")
        self.assertEqual(plan(data)[2]["scene_feeling"]["phase"], "arrival")
        self.assertIsNone(plan(data)[3])

    def test_new_event_or_resolution_overrides_the_previous_scene(self):
        for mood in ("joy", "relief", "neutral"):
            first, second = plan(followup(mert(emotion=mood), mert()))[2:]
            self.assertNotIn("scene_feeling", first or {})
            if mood == "joy":
                self.assertEqual(first["from_emotion"], "anger")
                self.assertEqual(second["emotion"], "joy")
            else:
                self.assertIsNone(second)
        self.assertIsNone(plan(followup(mert(), mood="surprise"))[-1])

    def test_hidden_or_unresolved_feelings_keep_their_own_direction(self):
        data = followup(*[mert() for _ in range(5)], mood="fear")
        first = data["scenes"][0]["lines"][0]
        first["emotion_hold"] = True
        last = plan(data)[-1]
        self.assertTrue(last["unresolved"])
        self.assertNotIn("scene_feeling", last)
        del first["emotion_hold"]
        first["direction"] = "Korkunu gizle."
        hidden = plan(data)[2]
        self.assertEqual(hidden["stage"], "held")
        self.assertNotIn("scene_feeling", hidden)

    def test_brief_narration_sorrow_and_draft_resume(self):
        data = followup(*[mert() for _ in range(6)], mood="sorrow")
        bridge = {"continues": True, "lines": [turn("N", text="Mert sokağa çıktı.")]}
        data["scenes"].insert(1, bridge)
        beats = plan(data)
        self.assertEqual(beats[7]["scene_feeling"]["phase"], "settle")
        self.assertIsNone(beats[8])
        data["scenes"][2]["lines"] = [mert()]
        moods = radio_emotion.closing_moods(deepcopy(data["scenes"]), data["cast"], planner=radio_tension.plan,
                                             memory_style=data["memory_style"],
                                             scene_emotion_style=data["scene_emotion_style"])
        self.assertEqual(moods, {"Mert": "Hüzün · önceki sahneden sürüyor"})
        bridge["lines"][0]["text"] = "Haftalar sonra."
        self.assertIsNone(plan(data)[-1])

    def test_writer_and_legacy_recordings(self):
        self.assertNotIn("immediate_followup", pilot_gemini._SCENE_REQUIRED)
        for value in (True, False, "true", 1):
            scene = {"immediate_followup": value, "lines": [mert()]}
            pilot_gemini._prepare_performances({"cast": {"A": {"name": "Mert", "delivery": "Tok konuş."}},
                                                "scenes": [scene]})
            self.assertEqual("immediate_followup" in scene, value is True)
        old = followup(mert())
        del old["scene_emotion_style"]
        self.assertIsNone(plan(old)[-1])
        saved = recorded(old)
        del old["scenes"][1]["immediate_followup"]
        self.assertEqual(recorded(old), saved)

    def test_gentle_onset_without_changing_length_or_overriding_a_performance(self):
        audio = .1 * np.sin(2 * np.pi * 220 * np.arange(SR) / SR)
        for mood, onset in (("anger", .52), ("sorrow", -.45)):
            row = {"acting": plan(followup(mert(), mood=mood))[-1], "mode": "scene"}
            for key in ("_intentional", "_overlap", "emotion_arc"):
                self.assertIs(phrase_dynamics(audio, {**row, key: True}), audio)
            result = phrase_dynamics(audio, row)
            self.assertEqual(row["acting"]["gain_db"], [onset, 0.])
            self.assertEqual(len(result), len(audio))
            np.testing.assert_array_equal(np.signbit(result), np.signbit(audio))
