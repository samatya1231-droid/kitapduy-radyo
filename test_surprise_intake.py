"""Audible surprise belongs to the listener and the first hearing only."""

import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_listener as listener
import radio_quality
import radio_reply_mix
import scene_rehearsal
from radio_rhythm import MS, SR, quiet_at
from test_disclosure import booth
from test_news_reactions import intake, news
from test_reaction_bed import arranged, plan


class SurpriseIntakeTests(unittest.TestCase):
    @staticmethod
    def stage(data):
        script = data[0]
        script["intake_style"] = listener.INTAKE_STYLE
        listener.prepare_intakes(script)
        spoken = booth(script)
        listener.freeze_intakes(script, [{"lines": spoken}])
        return spoken[-1]

    def test_one_short_breath_in_the_letter_not_on_the_routine_question(self):
        s, scenes = scene_rehearsal.prepare("mektup")
        take, = scenes[0]["lines"]
        lines = s["scenes"][0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in lines])
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_intake")], [5])
        self.assertEqual(lines[5]["intake"], {"source": 5, "form": "light", "directed": True})
        self.assertEqual(lines[5]["insight"]["kind"], "discover")
        self.assertEqual(lines[5]["insight"]["source"], 5)
        self.assertIn("Son cümlede toparlan", turns[5]["direction"])
        self.assertNotIn("mektubu gönderen", turns[5]["direction"])
        self.assertEqual(turns[5]["direction"], booth(s)[5]["direction"])
        self.assertEqual(pilot.solo_direction(turns, 5, False), turns[5]["direction"])

    def test_actor_determines_the_breath_with_one_cue_and_no_added_words(self):
        for trait, form in ((None, "light"), ("temkinli", "careful"), ("kolay irkilir", "quick"),
                            ("soğukkanlı", None)):
            with self.subTest(trait=trait):
                data = news(style=trait)
                turn = self.stage(data)
                self.assertEqual(turn.get("_intake"), form)
                self.assertEqual(turn["text"], "Gerçekten mi?")
                self.assertIn("Yaşın ve aksanın aynı", turn["direction"])
                self.assertLessEqual(len(turn["direction"]), 250)
                if form:
                    self.assertIn(listener.INTAKES[form], turn["direction"])
                    self.assertEqual(turn["direction"].count("nefes"), 1)
                    self.assertNotIn(listener.CUES[turn["listening"]], turn["direction"])
                else:
                    self.assertNotIn("intake", data[1][-1])
                    self.assertIn(listener.CUES["news_calm"], turn["direction"])
        self.assertIn("_intake", self.stage(news(tracked=False, reply="Ne dedin?")))

    def test_story_identity_and_local_direction_are_checked_again(self):
        for i, change in ((0, {"text": "Belki kazanır."}), (0, {"direction": "Şaka yap."}),
                          (0, {"speaker": "B"}), (0, {"pause_ms": -80}), (0, {"after": "knock"}),
                          (1, {"action_frame": "reported"}), (1, {"perspective": "inner"}),
                          (1, {"direction": "Gördüğüne şaşır."}), (1, {"direction": "Sesini yükselt, hemen sor."}),
                          (1, {"direction": "Nefesini tut."}), (1, {"direction": "Yalnızca teyit et."}),
                          (1, {"notices": "miss"}), (1, {"space": "telephone"}),
                          (1, {"text": "Zaten biliyordum."}), (1, {"physical_beat": {"kind": "winded"}})):
            with self.subTest(change=change):
                script, lines, *_ = news()
                script["intake_style"] = listener.INTAKE_STYLE
                listener.prepare_intakes(script)
                lines[i].update(change)
                listener.prepare_intakes(script)
                self.assertNotIn("intake", lines[1])
        for change in ({"kind": "recognize"}, {"kind": "weigh"}, {"source": 77}, {"topic": "farklı"},
                       {"private": True}):
            data = news()
            data[1][1]["insight"].update(change)
            self.assertNotIn("_intake", self.stage(data))

    def test_no_inference_of_news_from_an_unrelated_or_known_question(self):
        for event, previous, expected in (("learn", "known", "recognize"), ("learn", "suspects", "weigh"),
                                          ("learn", None, "discover"), (None, None, None)):
            s, _ = scene_rehearsal.prepare("mektup")
            line = s["scenes"][0]["lines"][-1]
            topic = line["knowledge"]["topic"]
            if not event:
                line.pop("knowledge")
            initial = [{"name": "Murat", "topic": topic, "state": previous}] if previous else []
            marks, _ = pilot.radio_knowledge.track(s, initial)
            self.assertEqual((marks[-1] or {}).get("kind"), expected)
            s.pop("intake_style")
            marks, _ = pilot.radio_knowledge.track(s, initial)
            self.assertIsNone(marks[-1])

    def test_no_new_direction_or_mix_on_a_resumed_or_displaced_take(self):
        data = news()
        old = deepcopy(data[0])
        listener.prepare_intakes(data[0])
        self.assertEqual(old, data[0])
        data[1][-1]["direction"] = "Şaşkınlıkla sor. "+("Sözcükleri tane tane söyle, "*5).rstrip(", ")+"."
        self.assertNotIn("_intake", self.stage(data))
        self.assertFalse(data[1][-1]["intake"]["directed"])
        rows, stereo = arranged(data)
        self.assertNotIn("intake", rows[1]["listening"])
        self.assertFalse(plan(rows, stereo))

    def test_protect_recorded_breath_and_do_not_claim_a_missing_breath(self):
        for recorded in (False, True):
            data = news(gap=360)
            self.stage(data)
            if recorded:
                intake(data[3])
            saved = data[3].copy()
            rows, stereo = arranged(data)
            info = rows[1]["listening"]
            self.assertEqual(info["intake"], "light")
            if recorded:
                self.assertEqual(info["recorded_air_ms"], 80)
                self.assertNotIn("added_ms", info)
            else:
                self.assertNotIn("recorded_air_ms", info)
            html = "".join(radio_quality.listening_clips(rows, {}))
            self.assertIn(listener.INTAKES["light"], html)
            self.assertEqual("Ayrı bir nefes ölçülemedi" in html, not recorded)
            np.testing.assert_array_equal(stereo[stereo != 0], saved[saved != 0])

    def test_bed_fades_only_for_a_verified_pause(self):
        data = news(gap=440)
        self.stage(data)
        rows, stereo = arranged(data)
        beat, = plan(rows, stereo)
        self.assertEqual(beat.reason, "surprise_intake")
        rows[1]["listening"]["from_line"] = 12
        self.assertFalse(plan(rows, stereo))


class IntakeFoleyTests(unittest.TestCase):
    @staticmethod
    def handoff(gap=600, form="light"):
        end = SR+gap*MS
        mid = (SR+end)//2
        rows = [dict(name=name, scene=1, space="wood_room", mode="scene", group=1,
                     line=i, start_frame=a, end_frame=b, boundary="tahmini", before="none", after="none")
                for i, name, a, b in ((1, "A", 0, mid), (2, "B", mid, end+SR))]
        rows[1]["listening"] = {"from_line": 1, "kind": "news_breath", "intake": form}
        speech = .12*np.sin(np.arange(SR)*2*np.pi*225/SR)
        dry = np.r_[speech, np.zeros(gap*MS), speech]
        return rows, np.column_stack((dry, dry*.7)), dry

    def test_only_silence_is_used_and_dry_stem_and_duration_are_preserved(self):
        for style, length in (("light", 335), ("careful", 380), ("quick", 298)):
            rows, audio, dry = self.handoff(form=style)
            before, stem = audio.copy(), dry.copy()
            radio_reply_mix.mix_intakes(audio, rows, dry, quiet_at)
            np.testing.assert_array_equal(dry, stem)
            np.testing.assert_array_equal(audio[:SR], before[:SR])
            np.testing.assert_array_equal(audio[-SR:], before[-SR:])
            peak = np.max(abs(audio-before))
            self.assertTrue(.005 < peak < .04)
            info = rows[1]["listening"]
            self.assertEqual(info["foley_ms"], length)
            self.assertNotIn("recorded_air_ms", info)
            event = next(radio_reply_mix.events(rows, 1350))
            self.assertEqual(event["when"], "intake")
            self.assertEqual(event["end_ms"]-event["start_ms"], length)
            self.assertTrue(2350 < event["start_ms"] < event["end_ms"] <= 2880)
            copy = audio.copy()
            radio_reply_mix.mix_intakes(audio, rows, dry, quiet_at)
            np.testing.assert_array_equal(audio, copy)

    def test_never_cover_an_existing_sound_or_guess_at_a_word_edge(self):
        for mode in ("short", "air", "one_side", "click", "word", "overlap", "telephone",
                     "cut", "unplanned", "unrelated", "authored", "very_long"):
            with self.subTest(mode=mode):
                rows, audio, dry = self.handoff({"short": 280, "very_long": 1430}.get(mode, 600))
                right = rows[1]
                if mode == "air":
                    right["listening"]["recorded_air_ms"] = 90
                if mode == "one_side":
                    audio[SR+200*MS:SR+370*MS, 1] = .01
                if mode == "click":
                    dry[SR+305*MS] = .008
                if mode == "word":
                    right["_word_frames"] = [[100*MS, 550*MS]]
                if mode == "overlap":
                    right["_overlap"] = True
                if mode == "telephone":
                    right["space"] = "telephone"
                if mode == "cut":
                    right["scene"] += 1
                if mode == "unplanned":
                    right["listening"].pop("intake")
                if mode == "unrelated":
                    right["listening"]["from_line"] = 17
                if mode == "authored":
                    right["before"] = "knock"
                saved = audio.copy()
                radio_reply_mix.mix_intakes(audio, rows, dry, quiet_at)
                np.testing.assert_array_equal(audio, saved)
                self.assertNotIn("foley_ms", right["listening"])
