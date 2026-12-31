"""Offline coverage of book-local delivery, measured pace and safe breath spaces."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import radio_breath_plan as breath
import radio_habits as habits
import radio_prosody as prosody
from radio_cast import CastStore, persist_cast
from radio_voice import VoiceCoach
import scene_rehearsal
from test_breath_plan import sample
from test_habits import play
from test_voice import episode, line, voice


class ActorCards(unittest.TestCase):
    def test_book_scope_and_changing_slot(self):
        with TemporaryDirectory() as tmp:
            one = CastStore(Path(tmp), "Köprü")
            two = CastStore(Path(tmp), "Konak")
            traits = dict(pace="atik", breath="bağlı", emphasis="net")
            first = play(traits)
            first["cast"]["A"]["aliases"] = ["Kaptan"]
            persist_cast(one, first, "test", one.load(), recorded=False)
            next_script = play(None, ("Can", "Kaptan"))
            next_script["cast"]["B"]["speech"] = dict(pace="ölçülü", breath="rahat", emphasis="ritmik")
            bound = persist_cast(one, next_script, "test", one.load(), recorded=False)
            self.assertEqual(bound["cast"]["B"]["speech"], traits)
            other = persist_cast(two, play(dict(emphasis="yumuşak")), "test", two.load(), recorded=False)
            self.assertEqual(other["cast"]["A"]["speech"], dict(emphasis="yumuşak"))
            self.assertEqual(habits.clean(dict(breath=["rahat"], emphasis="yeni talimat")), {})

    def test_steady_delivery_in_group_recovery_and_resume(self):
        script, scenes = scene_rehearsal.prepare("konser-kuyrugu")
        grouped, = scenes[0]["lines"]
        lines = grouped["turns"]
        self.assertEqual(len(lines), 6)
        self.assertIn("akışı bozmadan soluk al", lines[0]["direction"])
        self.assertIn("rahatça soluk al", lines[1]["direction"])
        self.assertIn("Vurgun yumuşak olsun.", lines[1]["direction"])
        self.assertIn("“İki” sözcüğünü net vurgula.", lines[4]["direction"])
        self.assertEqual([l["text"] for l in lines],
                         [l["text"] for l in scene_rehearsal._concert_queue()["scenes"][0]["lines"]])
        self.assertTrue(all(len(l["direction"]) <= 250 for l in lines))
        solo = pilot.recording_scenes(json.loads(json.dumps(script)), "solo")[0]["lines"]
        self.assertEqual([l["direction"] for l in lines], [l["direction"] for l in solo])
        script.pop("prosody_style")
        old = pilot.recording_scenes(script, "solo")[0]["lines"]
        self.assertNotIn("akışı bozmadan soluk al", old[0]["direction"])
        self.assertNotIn("_prosody", old[1])

    def test_no_forcing_style_over_explicit_directions_or_a_full_prompt(self):
        s, _ = scene_rehearsal.prepare("konser-kuyrugu")
        for change in [dict(emotion="fear"), dict(physical_beat="winded"), dict(perspective="narration"),
                       dict(action_frame="reported"), dict(direction="Tek nefeste söyle."),
                       dict(direction="İlk kelimeyi fısıldayarak söyle."), dict(pause_ms=-5),
                       dict(direction="x"*249), dict(undertone="shame"), dict(space="telephone")]:
            t = dict(s["scenes"][0]["lines"][0], **change)
            orig = deepcopy(t)
            prosody.direct([t], {}, s, [orig], [None])
            self.assertEqual(t, orig)

    def test_existing_silences_are_the_only_edits(self):
        def extra(habit, noisy=False):
            _, rows, lines, stereo = sample(speaker="A")
            rows[0]["breath_habit"] = habit
            if noisy:
                stereo[:, 1] = .08
            return sum(g[-1] for g in breath.plan(rows, lines, stereo, [], natural=True))
        self.assertLess(extra("bağlı"), extra("kısa"))
        self.assertLess(extra("kısa"), extra("rahat"))
        self.assertEqual(extra("rahat", noisy=True), 0)
        self.assertEqual(extra("rahat"), 105*24)

    def test_timing_and_report_stay_with_correct_actor(self):
        s, _ = scene_rehearsal.prepare("konser-kuyrugu")
        rows = [dict(name=l["character"], line=i, mode="scene", boundary="tek")
                for i, l in enumerate(s["scenes"][0]["lines"], 1)]
        cards = prosody.mark(s, rows)
        self.assertEqual(rows[0]["breath_habit"], "bağlı")
        self.assertEqual(rows[1]["breath_habit"], "rahat")
        self.assertNotIn("breath_habit", rows[2])
        readings = [dict(first_line=i, last_line=i, method="solo", syllables=18,
                         syllables_per_second=6.5, expressive=False) for i in range(1, 7)]
        readings[1]["expressive"] = True
        ref = {("Selin", "scene"): {"typical_rate": 4.8}}
        result = prosody.report(cards, rows, readings, ref)
        self.assertEqual(result["Selin"]["episode_rate"], 6.5)
        self.assertIn("compare_line", result["Selin"])
        self.assertNotIn("episode_rate", result["Cem"])
        for row in rows:
            row["boundary"] = "tahmini"
        report = prosody.report(prosody.mark(s, rows), rows, readings, ref)
        self.assertNotIn("episode_rate", report["Selin"])


class MeasuredPace(unittest.TestCase):
    def test_rate_is_only_a_fallback_for_the_exact_actor(self):
        s = dict(episode(1), cast={"A": {"name": "Deniz"}})
        entry = dict(name="Deniz", scene=dict(typical_rate=5.1))
        s["voice_profiles"] = dict(model="test", voices={"Orus": entry})
        self.assertEqual(prosody.traits_for(s, "A"), {"pace": "akıcı"})
        s["recording"]["model"] = "other"
        self.assertFalse(prosody.traits_for(s, "A"))
        s["recording"]["model"] = "test"
        entry["name"] = "Ece"
        self.assertFalse(prosody.traits_for(s, "A"))
        entry["name"] = "Deniz"
        s["cast"]["A"]["speech"] = {"pace": "ölçülü"}
        self.assertEqual(prosody.traits_for(s, "A"), {"pace": "ölçülü"})

    def test_rate_requires_consensus(self):
        self.assertIsNone(prosody.steady_rate([4.9, 5.0]))
        self.assertIsNone(prosody.steady_rate([3.2, 4.6, 7.7]))
        self.assertEqual(prosody.steady_rate([5.1, 5.2, 5.3, 8.1]), 5.2)

    def test_recordings_are_deduplicated_and_do_not_override_a_series(self):
        with TemporaryDirectory() as tmp:
            script = dict(episode(1), prosody_style=prosody.STYLE)
            store = CastStore(Path(tmp), "Orman")
            roster = {"model": "test", "narrator": "Kore", "actors": [
                {"name": "Deniz", "voice": "Orus", "delivery": "Net konuş."}]}
            self.assertTrue(store.commit(roster, None))
            coach = VoiceCoach(script, Path(tmp))
            phrases = ["Bu akşam gemiler limana geri dönecek.", "Bu akşam evimize geri dönelim.",
                       "Şimdi eve giden yolu arayalım."]
            with patch("radio_speech_check.rehearsal_rate", side_effect=[5., 5.2, 5.1]) as measure:
                for i, text in enumerate(phrases):
                    t = dict(line(), text=text)
                    coach.learn(voice(125+i), [dict(t, emotion="anger")])
                    coach.learn(voice(125+i), [t, line("B")])
                    coach.learn(voice(125+i), [t])
                    coach.learn(voice(125+i), [t])
                self.assertEqual(measure.call_count, 3)
            coach.persist(store)
            profile = store.load()[0]["voice_profiles"]["voices"]["Orus"]["scene"]
            self.assertEqual(profile["typical_rate"], 5.1)
            coach.rates["Deniz", "scene"] = dict(a=7., b=7., c=7.)
            coach.persist(store)
            self.assertEqual(store.load()[0]["voice_profiles"]["voices"]["Orus"]["scene"], profile)
            np.testing.assert_allclose(profile["pitch"], 126, atol=2)
