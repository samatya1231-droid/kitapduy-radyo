import unittest
import numpy as np

import radio_actions as actions
import radio_foley as foley
from test_radio_actions import setup, cues
from radio_studio import SR, find_speech_valleys


def render(text, **options):
    rows, _, voice = setup([text], seconds=3, **options)
    mix = np.zeros((5 * SR, 2), np.float32)
    events = []
    actions.mix_actions(mix, voice, rows[0], rows[0].get("space", "none"), 0, events)
    return mix, events


class Surfaces(unittest.TestCase):
    def test_book_targets_override_room(self):
        for target, expected in (("kaldırıma", "stone"), ("mermer zemine", "stone"), ("taşa", "stone"),
                                 ("kaldırım taşlarına", "stone"), ("elimden taş zemine", "stone"),
                                 ("ahşap döşemeye", "wood"), ("parkeye", "wood"), ("halıya", "carpet"),
                                 ("kilimin üzerine", "carpet")):
            _, events = render(f"Kitaplar {target} saçıldı.", space="wood_room", after="pages_rapid")
            self.assertEqual([(e["cue"], e["surface"]) for e in events], [("volumes", expected)], target)

    def test_stone_is_dry_and_books_land_apart(self):
        text = "Adamın kucağındaki bütün kitaplar kaldırıma saçıldı."
        mix, events = render(text, space="exterior_open", after="pages_rapid")
        self.assertEqual(events[0]["when"], "after")
        self.assertEqual(events[0]["surface"], "stone")
        self.assertFalse(np.any(mix[:3*SR]))
        window = mix[round(events[0]["start_ms"] * SR / 1000):]
        for sec, side in ((.048, 0), (.154, 1), (.411, 0), (.681, 1)):
            segment = window[round(sec*SR):round((sec+.052)*SR)]
            self.assertGreater(np.linalg.norm(segment[:, side]), np.linalg.norm(segment[:, 1-side]))
        self.assertLess(np.max(np.abs(mix)), .5)
        self.assertTrue(np.array_equal(mix, render(text, space="exterior_open", after="pages_rapid")[0]))

    def test_three_distinct_recordings_and_quieter_rug(self):
        clips = [render(f"Kitaplar {name} düştü.")[0] for name in ("kaldırıma", "parkeye", "halıya")]
        self.assertLess(np.std(clips[2]), min(np.std(c) for c in clips[:2]) * .8)
        self.assertFalse(np.array_equal(clips[0], clips[1]))
        self.assertEqual(render("Kitaplar yere düştü.")[1][0]["surface"], "neutral")

    def test_location_does_not_cross_scene_question_or_move(self):
        for prev, expected in (("Kaldırımda bekledim.", "stone"), ("Kaldırımda mıydın?", "neutral"),
                               ("Halıda yürümedim.", "neutral"), ("Kaldırımda bekledim. Eve girdim.", "neutral"),
                               ("Kaldırımda bekledim. İçeri geçtim.", "neutral")):
            rows, lines, voice = setup([prev, "Kitaplar yere düştü."])
            self.assertEqual(actions.surface_sample("volumes", rows[1])[1], expected, prev)
        rows, lines, voice = setup(["Halıda bekledim.", "Kitaplar yere düştü."])
        self.assertEqual(actions.surface_sample("volumes", rows[1])[1], "carpet")
        new = [dict(scene=i+1, **{k: v for k, v in row.items() if not k.startswith("_") and k != "scene"})
               for i, row in enumerate(rows)]
        actions.plan(new, lines, voice, find_speech_valleys)
        self.assertEqual(actions.surface_sample("volumes", new[1])[1], "neutral")

    def test_no_spurious_falls(self):
        for text in ("Kitaplar yere düşmedi.", "Kitaplar kaldırıma düşseydi.", "Kitaplar halıya düştü mü?",
                     "Sanki kitaplar taş zemine düştü.", "Kitaplar tahtaya düşecekti.", "Halıyı yere serdim."):
            self.assertFalse(cues(setup([text])[0]), text)
        self.assertFalse(cues(setup(["Kitaplar kaldırıma saçıldı."], during="pages_rapid")[0]))

    def test_grounded_step_material_and_model_distance(self):
        for text, expected in [("Mermer merdivenlerden indim.", "stone"), ("Kaldırımda yürüdüm.", "pavement"),
                               ("Ahşap merdivenleri çıktım.", "board"), ("Halıda yürüdüm.", "carpet"),
                               ("Halı kaplı merdiveni çıktı.", "carpet")]:
            rows, lines, voice = setup([text], space="wood_room")
            suggestion = dict(cue="board", line=1, start=0, end=len(actions.words(text)), distance="away")
            foley.apply(rows, lines, {"engine": "qwen", "effects": [suggestion]}, voice, find_speech_valleys, "test")
            self.assertEqual(len(rows[0]["_details"]), 1)
            cue, _, _, _, distance, source = rows[0]["_details"][0]
            self.assertEqual((cue, distance, source), (expected, "away", "qwen"), text)
            local, lines, voice = setup([text], space="wood_room")
            foley.apply(local, lines, {}, voice, find_speech_valleys, "test")
            self.assertEqual(local[0]["_details"][0][0], expected)

    def test_run_on_stone_does_not_repeat_the_wooden_take(self):
        stone, events = render("Çabuk!", space="stone_corridor", after="running")
        self.assertEqual([(e["cue"], e["surface"]) for e in events], [("hurry", "stone")])
        wood, _ = render("Çabuk!", space="wood_room", after="running")
        self.assertFalse(np.array_equal(stone, wood))
