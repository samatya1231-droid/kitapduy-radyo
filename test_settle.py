"""The person who was startled may relax, but only when the story says so."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_quality
import radio_reassure as support
import radio_rhythm
import radio_startle
import scene_rehearsal as sr
from radio_rhythm import MS, SR
from test_reassure import staged


def perform(raw):
    with patch.dict(sr.SCENES, {"new": lambda: raw}):
        return sr.prepare("new")


def mix(script, pause=190, **kwargs):
    return staged(script, pause_ms=pause, include_gaps=True, **kwargs)


class AfterSupport(TestCase):
    def test_two_outcomes_one_unchanged_take(self):
        for name, state in (("tanidik-ses", "ease"), ("kapidaki-golge", "alert")):
            with self.subTest(name=name):
                script, scenes = sr.prepare(name)
                lines = script["scenes"][0]["lines"]
                take, = scenes[0]["lines"]
                turns = take["turns"]
                self.assertEqual(lines[3]["sound_support"]["back"], 2)
                self.assertEqual([i for i, t in enumerate(lines) if "sound_settle" in t], [4])
                self.assertEqual(lines[4]["sound_settle"], state)
                self.assertTrue(turns[4]["_expressive"])
                self.assertNotIn("breath_reading", lines[4])
                with patch.object(pilot_gemini, "generate_content") as call, patch.object(pilot_gemini, "_pcm"):
                    pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
                call.assert_called_once()
                parts = call.call_args.args[1]["contents"][0]["parts"]
                self.assertEqual([t["text"] for t in sr.SCENES[name]()["scenes"][0]["lines"]],
                                 [p["text"] for p in parts])
                cues = [p["speechMetadata"]["style"] for p in parts]
                self.assertIn(support.AFTER[state], cues[4])
                self.assertIn("Ses rengini koru", cues[4])
                self.assertLessEqual(max(map(len, cues)), 250)
                self.assertEqual(sum(c in s for c in support.AFTER.values() for s in cues), 1)

    def test_speaker_startles_first_and_recovers_on_return(self):
        raw = sr._familiar_voice()
        lines = raw["scenes"][0]["lines"]
        lines[0] = sr.turn("Kerem", "Önce kim olduğunu soralım.", "Ablana bak.")
        lines[1] = sr.turn("Elif", "Sen otur. Ben bakarım.", "Kardeşine bak.", during="knock",
                           attention_after="otur", sound_reaction="natural")
        lines[2] = sr.turn("Kerem", "Korkma, annem bu.", "Ablana güven ver.", sound_reaction="natural")
        lines[3] = sr.turn("Elif", "Şimdi ben de tanıdım sesini.", "Kardeşine söyle.", emotion="relief")
        lines[4] = sr.turn("Kerem", "Çayı koyayım ben.", "Ablana bak.")
        lines[5] = sr.turn("Elif", "Kapıyı ben açarım.", "Kardeşine bak.", pause_ms=800)
        script, _ = perform(raw)
        _, rows, _, gaps = mix(script)
        self.assertEqual(rows[2]["sound_support"]["back"], 1)
        self.assertEqual(rows[3]["sound_settle"], dict(source_line=2, from_line=3, state="ease"))
        self.assertNotIn("sound_settle", rows[-1])
        self.assertEqual([g.line for g in gaps if g.response == "after_support"], [4])

    def test_comfort_is_not_proof_and_a_warning_wins_over_false_relief(self):
        for text, emotion, expected in (("Tamam.", None, "alert"), ("Peki.", "neutral", None),
                                        ("Tehlike geçmedi.", "relief", "alert"),
                                        ("Benim içim rahat değil.", "relief", "alert"),
                                        ("Şimdi emin değilim.", "doubt", None)):
            raw = sr._familiar_voice()
            line = raw["scenes"][0]["lines"][4]
            line.update(text=text, emotion=emotion)
            script, groups = perform(raw)
            self.assertEqual(script["scenes"][0]["lines"][4].get("sound_settle"), expected, text)
            self.assertNotIn(support.AFTER["ease"], groups[0]["lines"][0]["turns"][4]["direction"])

    def test_no_scene_jump_mime_or_other_actor(self):
        script, groups = sr.prepare("tanidik-ses")
        lines = script["scenes"][0]["lines"]
        prior = groups[0]["lines"][0]["turns"][:4]

        def response():
            return support.response(script, lines, prior, {"A", "B"}, "wood_room",
                                    dict(emotion="worry", stage="release", source="script"))

        self.assertEqual(response(), "ease")
        for change in (dict(speaker="B"), dict(space="street"), dict(action_frame="reported"),
                       dict(direction="Rahatlamış gibi rol yap."), dict(direction="Kaygını gizle."),
                       dict(direction="Tek nefeste söyle."), dict(perspective="inner"), dict(pause_ms=-90),
                       dict(during="knock"), dict(text="Ertesi sabah onu gördüm."), dict(physical_beat=True),
                       dict(rapport={"stage": "reserved"}), dict(hurt=True), dict(text="Gerçekten mi?")):
            with patch.dict(lines[4], change):
                self.assertIsNone(response(), change)
        with patch.dict(lines[3], pause_ms=900):
            self.assertIsNone(response())
        with patch.dict(prior[3], direction="Yanıt ver."):
            self.assertIsNone(response())

    def test_displaced_directions_and_archived_projects(self):
        script, scenes = sr.prepare("tanidik-ses")
        for j in (3, 4):
            copy = deepcopy(scenes)
            copy[0]["lines"][0]["turns"][j]["direction"] = "Sessiz kal."
            support.freeze(script, copy)
            self.assertNotIn("sound_settle", script["scenes"][0]["lines"][4])
        script.pop("settle_style")
        replay = pilot.recording_scenes(script, "single")
        self.assertFalse(any("_sound_settle" in t for t in replay[0]["lines"]))
        raw = sr._familiar_voice()
        raw["scenes"][0]["lines"][0].update(sound_settle="ease", _sound_settle="ease")
        clean = pilot_gemini._prepare_performances(raw)["scenes"][0]["lines"][0]
        self.assertNotIn("sound_settle", clean)
        self.assertNotIn("_sound_settle", clean)

    def test_review_follows_sound_and_both_actors(self):
        for scene, state in (("tanidik-ses", "ease"), ("kapidaki-golge", "alert")):
            script, _ = sr.prepare(scene)
            base, rows, _, gaps = mix(script)
            self.assertTrue(rows[4]["_keep_air"])
            self.assertEqual(rows[4]["sound_settle"], dict(state=state, source_line=2, from_line=4))
            self.assertEqual(sum(g.response == "sound_pause" for g in gaps), 1)
            self.assertEqual([g.line for g in gaps if g.response == "after_support"], [5] if state == "ease" else [])
            radio_startle.stamp(rows, 0)
            for row in rows:
                row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
            review, = radio_quality.startle_clips(rows, {})
            self.assertIn(support.AFTER_LABELS[state], review)
            self.assertGreater(len(base), rows[4]["end_frame"])

    def test_timing_changes_only_the_clean_rest(self):
        script, _ = sr.prepare("tanidik-ses")
        for pause, pace, expected in ((190, None, 90), (280, "atik", 0), (280, "ölçülü", 60),
                                      (340, None, 0), (700, None, 0)):
            script["cast"]["A"]["speech"]["pace"] = pace
            base, rows, _, gaps = mix(script, pause)
            change = [g for g in gaps if g.response == "after_support"]
            self.assertEqual(sum(-g.trim//MS for g in change), expected)
            if change:
                event, = radio_rhythm.events(change, 0)
                self.assertEqual(event["added_ms"], expected)
                self.assertEqual(event["line"], 5)
                self.assertEqual(event["when"], "bridge")
            with patch.object(support, "rests", return_value=[]):
                reference, before, _, _ = mix(script, pause)
            self.assertEqual(len(base)-len(reference), expected*MS)
            # Every spoken sample is preserved on both sides of the insertion.
            np.testing.assert_array_equal(base[:before[3]["_clock"][-1][3]], reference[:before[3]["_clock"][-1][3]])
            np.testing.assert_array_equal(base[rows[4]["_clock"][0][2]:], reference[before[4]["_clock"][0][2]:])

    def test_no_double_breath_or_padding_over_speech(self):
        script, _ = sr.prepare("tanidik-ses")
        with patch("radio_breath.leading_air", return_value=95):
            _, _, _, gaps = mix(script)
        self.assertFalse(any(g.response == "after_support" for g in gaps))

        def fill(dry, rests):
            a, b = rests[-2]
            dry[a*MS:b*MS] = .012

        _, _, _, gaps = mix(script, prepare_dry=fill)
        self.assertFalse(any(g.response == "after_support" for g in gaps))

    def test_no_response_after_a_lost_cue_or_ambiguous_edit(self):
        script, _ = sr.prepare("tanidik-ses")
        _, original, _, _ = mix(script)
        for index, change in ((1, dict(reaction={})), (2, dict(sound_reply={})), (3, dict(_overlap=True)),
                              (4, dict(scene=3)), (4, dict(name="Kerem")), (4, dict(_clock=[], _word_frames=[])),
                              (4, dict(start_frame=original[3]["end_frame"]+SR)), (4, dict(before="knock"))):
            rows = deepcopy(original)
            rows[index].update(change)
            support.confirm(script, rows, script["scenes"][0]["lines"])
            self.assertNotIn("sound_settle", rows[4], change)
        with patch.object(radio_startle, "plan", return_value=[]):
            _, rows, _, gaps = mix(script)
        self.assertNotIn("sound_settle", rows[4])
        self.assertFalse(any(g.response == "after_support" for g in gaps))
