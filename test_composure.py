"""A feeling can escape for a moment without changing the actor or the words."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_delivery
import radio_memory
import radio_perception
import radio_phrasing
import radio_quality
import radio_subtext as acting
import radio_tension
from radio_rhythm import MS, SR
from test_address import record
from test_knowledge import line, play
from test_radio_actions import setup
from test_startle import arrange


def build(*scenes):
    script = play(*scenes)
    script.update(memory_style=radio_memory.STYLE, scene_emotion_style=radio_memory.SCENE_STYLE,
                  identity_style=radio_delivery.IDENTITY_STYLE, subtext_style=acting.STYLE,
                  mask_style=acting.MASK_STYLE, hesitation_style=acting.HESITATION_STYLE,
                  perception_style=radio_perception.STYLE)
    return script


def direct(script):
    acting.prepare(script, planner=radio_tension.plan)
    radio_perception.prepare(script, planner=radio_tension.plan)
    acting.prepare_hesitations(script)
    return script


def example(mood, text="İyiyim, merak etme.", **kw):
    return build([line("A", "Biraz yalnız kalayım.", emotion=mood),
                  line("B", "İyi misin?"), line("A", text, **kw)])


class ComposureTests(unittest.TestCase):
    def test_same_reassurance_five_performances_in_solo_and_joint_takes(self):
        cues = set()
        for mood in ("sorrow", "fear", "worry", "shame", "anger"):
            script = direct(example(mood))
            reply = script["scenes"][0]["lines"][-1]
            self.assertEqual(reply["undertone"], mood)
            self.assertEqual(reply["hesitation_after"], 1)
            cue = acting.inner_cue(mood, reply.get("undertone_manner"))
            cues.add(cue)
            for model in ("single", "gemini-3.8-flash-tts"):
                groups = pilot.recording_scenes(script, model)[0]["lines"]
                take = [t for group in groups for t in group.get("turns", [group])][-1]
                self.assertEqual(take["text"], "İyiyim, merak etme.")
                self.assertEqual(take["character"], "Deniz")
                self.assertTrue(take["_expressive"])
                self.assertEqual(take["direction"].count(cue), 1)
                self.assertIn("Yaşın ve aksanın aynı kalsın.", take["direction"])
                self.assertLessEqual(len(take["direction"]), 250)
                self.assertNotIn("Öfkeyi vurguyla ver", take["direction"])
                self.assertNotEqual(take.get("_response"), "admit")
        self.assertEqual(len(cues), 5)

    def test_only_the_right_person_and_the_next_reply(self):
        lines = [line("A", "Gitmek istiyorum.", emotion="sorrow"),
                 line("B", "İyiyim, merak etme."), line("A", "Kırılmadım."), line("A", "Üzülmedim.")]
        direct(build(lines))
        self.assertEqual([t.get("undertone") for t in lines], [None, None, "sorrow", None])
        for mood, text in (("anger", "Kızmadım."), ("worry", "Endişe etmiyorum."),
                           ("fear", "Korkmadım."), ("shame", "Utanmıyorum.")):
            reply = record(direct(example(mood, text)))[-1]
            self.assertEqual(reply["undertone"], mood)
            self.assertNotIn("undertone", record(direct(example("joy", text)))[-1])

    def test_earlier_scene_requires_a_verified_link(self):
        for mark, expected in (({}, None), ({"continues": False}, None), ({"continues": True}, "sorrow"),
                               ({"immediate_followup": True}, "sorrow")):
            lines = example("sorrow")["scenes"][0]["lines"]
            script = build(lines[:1], lines[1:])
            script["scenes"][1].update(mark)
            direct(script)
            self.assertEqual(lines[2].get("undertone"), expected)
            lines[1]["text"] = "Ertesi sabah neredeydin?"
            direct(script)
            self.assertNotIn("undertone", lines[2])

    def test_no_inference_from_the_words_alone_or_when_sincere(self):
        for mood in (None, "neutral", "joy", "relief", "resolve"):
            self.assertNotIn("undertone", record(direct(example(mood)))[-1])
        for text in ("İyiyim, merak etme?", "İyiyim, merak etme ama yorgunum.", "Gerçekten iyiyim.",
                     "“İyiyim, merak etme” dedi.", "Kızmadım."):
            self.assertNotIn("undertone", record(direct(example("fear", text)))[-1])
        for edit in ({"direction": "İçtenlikle söyle."}, {"direction": "Hiç belli etme."},
                     {"direction": "Bir çırpıda söyle."}, {"action_frame": "reported"},
                     {"perspective": "inner"}, {"emotion": "neutral"}, {"emotion": "relief"},
                     {"space": "telephone"}, {"pause_ms": -100}):
            script = direct(example("sorrow", **edit))
            self.assertNotIn("undertone", script["scenes"][0]["lines"][-1])

    def test_hidden_anger_does_not_start_a_quarrel(self):
        lines = [line("B", "Nasılsın?"), line("A", "İyiyim.", emotion="anger", subtext="anger"),
                 line("B", "Biraz otur."), line("A", "Gidelim.")]
        script = direct(build(lines))
        beats, = radio_tension.plan(script)
        self.assertEqual(beats[1]["stage"], "held")
        self.assertIsNone(beats[2])
        self.assertEqual(beats[3]["stage"], "carry")
        self.assertIn(acting.READINGS["anger"].cue, record(script)[1]["direction"])

    def test_after_an_outburst_cover_the_denial_but_never_revive_a_resolved_quarrel(self):
        lines = [line("A", "Bunu neden yaptın?", emotion="anger"), line("B", "Bana mı kızdın?"),
                 line("A", "Kızmadım.")]
        script = direct(build(lines))
        self.assertIn(acting.READINGS["anger"].cue, record(script)[-1]["direction"])
        lines[2:2] = [line("A", "Özür dilerim."), line("B", "Sorun değil.")]
        self.assertNotIn("undertone", record(direct(build(lines)))[-1])

    def test_confession_is_not_a_denial_and_support_is_not_mandatory(self):
        result = record(direct(example("shame", "Benim suçum.", subtext="shame")))[-1]
        self.assertNotIn("undertone", result)
        self.assertEqual(result["_response"], "admit")
        for notices in (None, "miss"):
            lines = [line("A", "Utanmıyorum.", subtext="shame", emotion="shame"),
                     line("B", "İstersen konuşabiliriz.", notices=notices)]
            direct(build(lines))
            self.assertEqual("perception" in lines[1], notices is None)

    def test_wording_habits_and_resumed_decisions(self):
        cues = set()
        for manner in ("kontrollü", "tutuk", "keskin", "telaşlı"):
            script = build([line("A", "Sorun yok, buyurun oturun.", direction="Öfkeni sakla.")])
            script["cast"]["A"]["speech"]["anger"] = manner
            direct(script)
            before = deepcopy(script)
            direct(script)
            self.assertEqual(script, before)
            cue = acting.inner_cue("anger", manner)
            self.assertIn(cue, record(script)[0]["direction"])
            cues.add(cue)
            saved = json.loads(json.dumps(script))
            saved["cast"]["A"]["speech"].pop("anger")
            self.assertEqual(record(saved), record(script))
        self.assertEqual(len(cues), 4)

    def test_old_productions_keep_their_original_rules(self):
        script = example("sorrow")
        del script["mask_style"]
        self.assertNotIn("undertone", record(direct(script))[-1])
        script = example("worry", "Ben iyiyim.")
        del script["mask_style"]
        self.assertEqual(record(direct(script))[-1]["undertone"], "fear")

    def test_soften_then_regain_composure_only_at_a_real_pause(self):
        t = line("A", "İyiyim, merak etme.", subtext="sorrow")
        script = direct(build([t]))
        rows, _, voice = setup([t["text"]], seconds=3, group=1, boundary="tek", name="Deniz", space="wood_room")
        voice[:] = .11
        voice[1250*MS:1450*MS] = 0.
        out, _, gaps = arrange(script, rows, [t], np.column_stack((voice, voice)))
        self.assertEqual([g.response for g in gaps], ["hidden_pause"])
        row = rows[0]
        self.assertEqual(row["hesitation"]["added_ms"], 75)
        samples = out[:, 0]
        radio_phrasing.mark(rows, [t], samples, SR)
        shaped = radio_phrasing.shape(samples, row, SR)
        self.assertEqual(len(samples), len(shaped))
        np.testing.assert_array_equal(shaped[samples == 0], samples[samples == 0])
        self.assertLess(shaped[1150*MS], samples[1150*MS])
        self.assertGreater(shaped[1620*MS], samples[1620*MS])
        self.assertAlmostEqual(shaped[-100*MS], samples[-100*MS], places=4)
        row.update(radio_start_ms=0, radio_end_ms=3075)
        card, = radio_quality.subtext_clips(rows, {})
        self.assertIn(acting.inner_cue("sorrow", "teselli"), card)
        self.assertIn("75 ms", card)
