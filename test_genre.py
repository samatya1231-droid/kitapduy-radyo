"""Exercise the same characters across moods without contacting the writer or TTS."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import pilot_gemini
import radio_genre as genre
import radio_quality
import radio_rhythm
import radio_score
import radio_studio
from radio_rhythm import MS, SR
from test_address import record
from test_knowledge import line, play
from test_rhythm import dialogue


def example(*tones):
    lines = [line("A", "Burada ne arıyorsun?"), line("B", "Vaktimiz var.")]
    script = play(*(deepcopy(lines) for _ in tones))
    script.update(theme="dram", genre_style=genre.STYLE)
    script["cast"]["A"].pop("speech", None)
    for scene, tone in zip(script["scenes"], tones, strict=True):
        scene["scene_tone"] = tone
    return script


class SceneDirectionTests(unittest.TestCase):
    def test_one_cast_different_scenes_and_unchanged_dialogue(self):
        script = example(*genre.GENRES)
        original = deepcopy(script)
        self.assertEqual(set(genre.GENRES), set(genre.DIRECTIONS))
        takes = record(script)
        self.assertEqual(script, original)
        for tone, take in zip(genre.GENRES, takes[::2], strict=True):
            self.assertEqual((take["character"], take["text"]), ("Deniz", "Burada ne arıyorsun?"))
            self.assertIn("Berrak söyle.", take["direction"])
            self.assertIn("Yaşın ve aksanın aynı kalsın.", take["direction"])
            self.assertIn(genre.DIRECTIONS[tone].question, take["direction"])
            self.assertLessEqual(len(take["direction"]), 250)

    def test_never_override_narration_or_specific_acting(self):
        for changes in ({"speaker": "N"}, {"perspective": "inner"}, {"action_frame": "reported"},
                        {"emotion": "neutral"}, {"undertone": "sorrow"}, {"space": "telephone"},
                        {"text": "Şimdi!"}, {"direction": "Yavaş konuş."}):
            actor = {**line("A", "Beni dinle."), **changes}
            self.assertIsNone(genre.cue("komedi", actor, None, actor["direction"]))
        self.assertIsNone(genre.cue("korku", line("B", "Peki."), {"source": "exchange"}, "Dinle."))

    def test_legacy_recordings_do_not_change(self):
        script = example("korku")
        del script["genre_style"]
        rows = [{"scene": 1}]
        genre.mark(script, rows, "dram", automatic=True)
        self.assertEqual(rows, [{"scene": 1}])
        before = record(script)
        del script["scenes"][0]["scene_tone"]
        self.assertEqual(before, record(script))
        self.assertFalse(list(radio_quality.genre_clips(rows, {})))

    def test_missing_or_unknown_tone_inherits_book(self):
        script = example(None, "unlisted")
        pilot_gemini._prepare_performances(script)
        for scene in script["scenes"]:
            self.assertNotIn("scene_tone", scene)
            self.assertEqual(genre.tone(script, scene), "dram")
        script["theme"] = "kapali"
        self.assertIsNone(genre.tone(script, script["scenes"][0]))

    def test_only_safe_silence_can_be_shortened(self):
        for tone, target in [("komedi", 315), ("korku", 480)]:
            script = example(tone)
            lines = script["scenes"][0]["lines"]
            lines[0]["text"] = "Burada kal."
            for breath in (False, True):
                audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
                if breath:
                    audio[950*MS:1050*MS, 1] = .04
                genre.mark(script, rows, "dram", automatic=True)
                out, _, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
                if breath:
                    np.testing.assert_array_equal(out, audio)
                else:
                    self.assertEqual(gaps[0].trim, (600-target)*MS)
                    np.testing.assert_array_equal(audio[audio != 0], out[out != 0])

    def test_manual_theme_or_mute_preserves_scene_direction(self):
        for theme, automatic, expected in [("dram", True, "komedi"), ("kapali", True, "kapali"),
                                           ("kapali", False, "kapali"), ("tarih", False, "tarih")]:
            rows = [{"scene": 1, "radio_start_ms": 700, "radio_end_ms": 2300, "line": 1}]
            genre.mark(example("komedi"), rows, theme, automatic=automatic)
            self.assertEqual(rows[0]["scene_tone"], "komedi")
            self.assertEqual(rows[0]["score_theme"], expected)
            clip, = radio_quality.genre_clips(rows, {})
            self.assertIn("Sahne 1 · Komedi", clip)
            self.assertIn(genre.DIRECTIONS[expected].label if expected != "kapali" else "Kapalı", clip)

    def test_mixed_book_uses_scene_instruments_and_respects_silence(self):
        audio, rows, _, _ = dialogue("Bir.", "İki.", "Üç.")
        for i, row in enumerate(rows):
            row["scene"] = i+1
        rows[2]["music_mode"] = "none"
        genre.mark(example("komedi", "korku", "romantik"), rows, "polisiye", automatic=True)
        with patch.object(radio_studio, "_render_mode_bed", wraps=radio_studio._render_mode_bed) as bed:
            mix, lead, _ = radio_studio.score(audio, rows, "polisiye", "oyun", 0)
        self.assertEqual([(c.args[0], c.args[2]) for c in bed.call_args_list],
                         [("komedi", "theme"), ("korku", "drone")])
        start = lead*MS
        np.testing.assert_array_equal(mix[start+2500*MS:start+3*SR], audio[2500*MS:])
        self.assertTrue(np.isfinite(mix).all())

    def test_no_flash_of_book_motif_between_two_other_themes(self):
        audio, rows, _, _ = dialogue("Bir.", "İki.")
        rows[1].update(scene=2)
        genre.mark(example("komedi", "gerilim"), rows, "dram", automatic=True)

        def bed(theme, series, mode, seconds, variation):
            return np.zeros((round(seconds*SR), 2), dtype=np.float32)

        def book(theme, series, kind, seconds, variation):
            return np.ones((round(seconds*SR), 2), dtype=np.float32)

        with patch.object(radio_studio, "_render_mode_bed", side_effect=bed), \
                patch.object(radio_studio, "underscoring", return_value=[(0, 5, "underscore", 0)]), \
                patch.object(radio_studio, "motif", side_effect=book) as motif:
            mix, lead, _ = radio_studio.score(audio, rows, "dram", "oyun", 0)
        motif.assert_called()
        np.testing.assert_array_equal(mix[lead*MS:lead*MS+len(audio)], audio)

    def test_new_motifs_are_distinct_and_repeatable(self):
        motifs = set()
        for name in ("romantik", "korku", "fantastik", "komedi", "bilimkurgu"):
            music = radio_score.motif(name, "kitap", "intro", 1.2)
            self.assertEqual(music.shape, (1200*MS, 2))
            self.assertTrue(np.isfinite(music).all())
            self.assertGreater(float(np.max(np.abs(music))), .01)
            np.testing.assert_array_equal(music, radio_score.motif(name, "kitap", "intro", 1.2))
            motifs.add(music.tobytes())
        self.assertEqual(len(motifs), 5)
