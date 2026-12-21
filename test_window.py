"""Studio window tests use no network, generated voices or account credentials."""
import unittest
from unittest.mock import Mock, patch

import numpy as np

import pilot_gemini
import radio_quality
import radio_soundscape as sound
import radio_studio as studio
import radio_window as window
from radio_score import SR


def line(text="İçerisi çok sıcak.", direction="", **extras):
    return dict(text=text, direction=direction, speaker="A", **extras)


def scene(*lines, **settings):
    return dict(dict(space="wood_room", ambience="rain", lines=list(lines)), **settings)


def production(*scenes):
    script = dict(scenes=list(scenes), window_style=sound.WINDOW_STYLE)
    rows, locations = [], []
    for i, sc in enumerate(scenes, 1):
        locations.append((sc["ambience"], 3*SR*len(sc["lines"])))
        for item in sc["lines"]:
            start = (3*len(rows)+1)*SR
            rows.append(dict(start_frame=start, end_frame=start+2*SR, mode=item.get("perspective", "scene"),
                             space=sc["space"], scene=i, line=len(rows)+1, action_frame="present"))
    return script, rows, locations


def render(data, source=None, voice=None, make=studio._render_ambience_mono):
    script, rows, locations = data
    n = sum(length for _, length in locations)
    bed = source.copy() if source is not None else np.full(n, .01, dtype=np.float32)
    if voice is None:
        voice = np.zeros(n, np.float32)
    window.shape(bed, script, rows, locations, make, voice, studio.find_speech_valleys)
    fx, events = np.zeros((n+SR, 2), np.float32), []
    window.mix(fx, rows, events, SR)
    return bed, events, fx


class DirectionTests(unittest.TestCase):
    def test_writer_marks_are_optional_and_validated(self):
        from test_episode import plan, scene as example
        sc = dict(example(40), outside="street")
        sc["lines"][0]["window"] = "open"
        sc["lines"][1]["window"] = ["unknown"]
        raw = dict(plan(1), scenes=[dict(sc, id="s1")])
        with patch.object(pilot_gemini, "request_json", return_value=raw) as writer:
            result = pilot_gemini.adapt("Metin", 2, two_stage=False)
        self.assertIn(sound.WINDOW_GUIDE, writer.call_args.args[1])
        self.assertEqual(result["scenes"][0]["outside"], "street")
        self.assertEqual(result["scenes"][0]["lines"][0]["window"], "open")
        self.assertNotIn("window", result["scenes"][0]["lines"][1])
        invalid = dict(plan(1), scenes=[dict(example(40), id="s1", outside="farm")])
        self.assertNotIn("outside", pilot_gemini._prepare_performances(invalid)["scenes"][0])

    def test_request_hypothetical_or_report_cannot_trigger_even_if_writer_marks_it(self):
        for text in ("Pencereyi sen aç!", "Pencereyi açar mısın?", "Pencereyi açsaydı.",
                     "Pencereyi kim açmış olabilir?", "Pencereyi açmadı.", "Dün pencereyi açtı.",
                     "O pencereyi gözümde kapatınca her şey kolaylaşıyor.",
                     "Bir an açık pencereye takıldı aklım.", "Pencereyi açtı diye hatırlıyorum.",
                     "Pencereyi açtı ve pencereyi kapattı.", "Pencereyi aç."):
            with self.subTest(text=text):
                _, events, _ = render(production(scene(line(text, perspective="narration", window="open"))))
                self.assertFalse(events)
        for turn in [line("Pencereyi açtım."), line(direction="Pencereye yürü."),
                     line(direction="Pencereden dışarı bak.", window="open"),
                     line(direction="Pencereyi açmasını iste."), line(window="open", perspective="inner"),
                     line(window="open", action_frame="reported"), line(direction="Camı kapat.", window="open")]:
            self.assertFalse(render(production(scene(turn)))[1])

    def test_legacy_uncertain_and_exterior_untouched(self):
        for space in ("telephone", "harbor_open", "exterior_open", None):
            self.assertFalse(render(production(scene(line(window="open"), space=space)))[1])
        for override in [{"_overlap": True}, {"action_frame": "reported"}, {"boundary": "tahmini"}]:
            data = production(scene(line(window="open")))
            data[1][0].update(override)
            self.assertFalse(render(data)[1])
        data = production(scene(line(window="open")))
        data[0].pop("window_style")
        bed, events, fx = render(data)
        self.assertTrue(np.all(bed == np.float32(.01)))
        self.assertFalse(events or fx.any())
        self.assertFalse(render(production(scene(line(window="open"), ambience="room")))[1])

    def test_align_verb_or_wait_until_arrival(self):
        data = production(scene(line("Pencereyi açtı.", perspective="narration"), line(direction="Pencereyi kapat.")))
        rows = data[1]
        rows[0]["_clock"] = [(0, 9, SR, SR+2000, "word"), (10, 14, SR+12000, 2*SR, "word")]
        rows[1]["motion"] = dict(kind="to_window", end=SR)
        _, events, _ = render(data)
        self.assertEqual([e["start_ms"] for e in events], [2500, 6000])
        self.assertEqual(events[0]["word_index"], 2)
        self.assertEqual(events[0]["timing"], "word")
        clips = "".join(radio_quality.window_clips(events))
        self.assertIn('data-start="300"', clips)
        self.assertIn("Pencere kapanıyor", clips)

    def test_undirected_change_finds_the_first_useful_pause(self):
        voice = np.full(3*SR, .1)
        voice[SR+12000:SR+20000] = 0
        data = production(scene(line("Burada mısın?", direction="Camı biraz aç.")))
        _, events, _ = render(data, voice=voice)
        self.assertEqual(events[0]["state"], "ajar")
        self.assertAlmostEqual(events[0]["start_ms"], 2500, delta=20)


class AcousticTests(unittest.TestCase):
    def test_filter_reveals_detail_then_restores_the_closed_sound_without_restarting(self):
        data = production(scene(line(window="ajar"), line(window="open"), line(window="close")))
        t = np.arange(9*SR)/SR
        signal = (.007*np.sin(2*np.pi*160*t)+.008*np.sin(2*np.pi*5600*t)).astype(np.float32)
        bed, events, fx = render(data, source=signal, make=Mock(side_effect=AssertionError("duplicate rain")))
        self.assertEqual([e["state"] for e in events], ["ajar", "open", "close"])
        closed, ajar, opened, shut = [bed[i*SR+12000:i*SR+21600] for i in (0, 2, 5, 8)]
        self.assertLess(closed.std(), ajar.std())
        self.assertLess(ajar.std(), opened.std())
        self.assertGreater(np.diff(opened).std(), 10*np.diff(closed).std())
        np.testing.assert_allclose(closed, shut, atol=1e-7)
        np.testing.assert_allclose(opened, 1.35*signal[5*SR+12000:5*SR+21600], atol=1e-7)
        self.assertTrue(fx[2*SR:3*SR].any())
        self.assertFalse(fx[5*SR:6*SR].any())  # already unlatched

    def test_linked_interior_keeps_state_cut_resets_and_duplicates_are_silent(self):
        data = production(scene(line(window="open")), scene(line(window="open"), continues=True),
                          scene(line(), continues=False))
        bed, events, _ = render(data)
        self.assertEqual(len(events), 1)
        self.assertAlmostEqual(bed[3*SR], .0135)
        np.testing.assert_array_equal(bed[6*SR:], np.full(3*SR, .01, np.float32))

    def test_closing_first_and_street_recording(self):
        data = production(scene(line(), line(window="close"), ambience="room", outside="street"))
        bed, events, _ = render(data)
        self.assertEqual(events[0]["outside"], "street")
        self.assertGreater(bed[SR:3*SR].std(), 2*bed[5*SR:5*SR+12000].std())
        self.assertAlmostEqual(bed[0], .01)
        self.assertAlmostEqual(bed[-1], .01)

    def test_street_is_optional_and_does_not_displace_rain(self):
        with patch.object(sound, "_crowd", side_effect=OSError):
            bed, events, _ = render(production(scene(line(window="open"), ambience="room", outside="street")))
            self.assertFalse(events)
            self.assertTrue(np.all(bed == np.float32(.01)))
            data = production(scene(line(window="open"), outside="street"))
            self.assertEqual(render(data)[1][0]["outside"], "rain")

    def test_rain_and_street_together_fade_at_both_ends_without_a_handle_sample(self):
        data = production(scene(line(window="open"), outside="street"))
        with patch.object(window.radio_actions, "_sample", side_effect=OSError):
            bed, events, fx = render(data, source=np.zeros(3*SR, np.float32))
        self.assertEqual(events[0]["outside"], "rain_street")
        self.assertTrue(bed.any())
        self.assertEqual((bed[0], bed[-1]), (0., 0.))
        self.assertFalse(fx.any())

    def test_room_uses_the_studio_default_space(self):
        data = production(scene(line(window="open"), ambience="room", outside="street"))
        del data[0]["scenes"][0]["space"]
        self.assertEqual(render(data)[1][0]["state"], "open")

    def test_actual_studio_ducks_only_the_outside_not_the_dialogue(self):
        script, rows, _ = production(scene(line(window="open"), ambience="room", outside="rain"))
        script["scenes"][0]["lines"][0]["direction"] = "Hemen pencereyi aç."
        voice = np.full(3*SR, .018, np.float32)
        base = np.column_stack([voice, voice])
        stem = voice.copy()
        bed = studio._mix_dry_scene_world(base, script, {"takes": []}, rows, voice)
        np.testing.assert_array_equal(voice, stem)
        np.testing.assert_allclose(base[:, 0] - .85*bed, stem, atol=1e-7)
        self.assertTrue(rows[0]["_window_bed"])
        self.assertLess(bed[2*SR:2*SR+12000].std(), .005)
