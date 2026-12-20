"""Projection is relative to a listener. The microphone stays in the same room."""

import os
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_context
import radio_distance as distance
import radio_motion
import radio_physical
import radio_quality
from radio_profiles import apply_production_cues
from radio_studio import SR, find_speech_valleys
from radio_tone import direct
from test_address import record
from test_knowledge import line, play
from test_radio_actions import setup


def script_of(*scenes):
    script = play(*scenes)
    script["distance_style"] = distance.STYLE
    distance.prepare(script)
    return script


def mix(script, settings=None):
    script = deepcopy(script)
    apply_production_cues(script, settings)
    lines = [t for sc in script["scenes"] for t in sc["lines"]]
    rows, _, signal = setup([t["text"] for t in lines], seconds=2,
                            space="wood_room", boundary="tek", measure=None, words=5)
    for r, t in zip(rows, lines, strict=True):
        r.update(name=t["character"], mode=t["perspective"], after=t.get("after", "none"),
                 during=t.get("during", "none"))
    radio_context.apply(script, rows, settings)
    t = np.arange(len(signal))/SR
    signal[:] = .12*np.sin(2*np.pi*220*t) + .035*np.cos(2*np.pi*3850*t)
    distance.stage(script, rows, signal, find_speech_valleys, distance.links(script))
    stereo = np.column_stack([signal, signal])
    direct(stereo, rows, {})
    return rows, stereo


def kinds(script):
    return [t.get("projection", {}).get("kind") for sc in script["scenes"] for t in sc["lines"]]


class DistanceTests(unittest.TestCase):
    def test_answer_across_door_keeps_speaker_inside(self):
        script = script_of([line("A", "Can, beni duyuyor musun?", movement="next_room"),
                            line("B", "Deniz, buradayım."), line("A", "Tamam."),
                            line("B", "Seni bekliyorum."), line("A", "Şimdi geldim.", movement="enter_room"),
                            line("B", "Otur.")])
        self.assertEqual(kinds(script), ["room", "call", "room", "call", "approach", None])
        rows, _ = mix(script)
        self.assertNotIn("motion", rows[1])
        self.assertEqual(rows[2]["motion"]["kind"], "next_room")
        self.assertEqual(rows[4]["motion"]["from_room"], "next_room")
        for row, source in zip(rows, script["scenes"][0]["lines"], strict=True):
            self.assertEqual(row.get("projection"), source.get("projection"))

    def test_name_in_a_three_person_scene_and_no_guessing(self):
        script = script_of([line("A", "Bekliyorum.", movement="far"),
                            line("B", "Buradayım."), line("C", "Deniz, beni duydun mu?"),
                            line("B", "Herkes hazır mı?"), line("B", "Buraya bak.", direction="Deniz'e seslen.")])
        self.assertEqual(kinds(script), ["far", None, "call", None, "call"])
        self.assertEqual(script["scenes"][0]["lines"][2]["projection"]["listener"], "Deniz")
        self.assertNotIn("listener", script["scenes"][0]["lines"][0]["projection"])

    def test_voice_comes_closer_to_listener_not_the_microphone(self):
        script = script_of([line("B", "Buradayım.", movement="far"),
                            line("A", "Biraz bekle.", direction="Can'a yaklaş."),
                            line("B", "Başlayalım.")])
        rows, _ = mix(script)
        self.assertEqual(rows[1]["motion"]["toward"], "Can")
        self.assertGreater(rows[1]["motion"]["target"][1], .5)
        self.assertEqual(rows[2]["projection"]["kind"], "near")

    def test_narrated_exit_return_and_uninterrupted_scene(self):
        s = script_of([line("A", "Gidiyorum."), line("N", "Deniz odadan çıktı.")],
                      [line("B", "Deniz, neredesin?"), line("A", "Buradayım."),
                       line("N", "Deniz içeri girdi."), line("A", "Geldim.")])
        s["scenes"][1]["continues"] = True
        distance.prepare(s)
        self.assertEqual(kinds(s), [None, None, "call", "room", None, None])
        s["scenes"][1]["continues"] = False
        distance.prepare(s)
        self.assertEqual(kinds(s), [None]*6)

    def test_standing_distance_has_no_steps_and_can_be_manually_overridden(self):
        s = script_of([line("A", "Buradayım.", direction="Uzaktan seslen.")])
        self.assertEqual(kinds(s), ["far"])
        rows, _ = mix(s, {"episodes": {"1": {"events": [{"scene": 1, "line": 1, "movement": "near"}]}}})
        self.assertEqual(rows[0]["motion"]["kind"], "near")
        self.assertEqual(rows[0]["projection"]["kind"], "near")
        self.assertEqual(rows[0]["during"], "none")
        self.assertEqual(kinds(s), ["far"])
        outside = script_of([line("A", "Kimse var mı?", movement="next_room"), line("A", "Buradayım.")])
        rows, _ = mix(outside, {"episodes": {"1": {"events": [{"scene": 1, "line": 2, "movement": "near"}]}}})
        self.assertEqual(rows[1]["projection"]["kind"], "near")
        self.assertNotIn("from_room", rows[1]["motion"])

    def test_no_position_from_words_reports_overlaps_or_abstract_distance(self):
        cases = [{"text": "Uzaktan seslen."}, {"direction": "Uzaktan seslenir gibi yap."},
                 {"direction": "Mesafeli konuş."}, {"space": "telephone", "movement": "near"},
                 {"action_frame": "reported", "movement": "far"}, {"movement": "far", "perspective": "inner"},
                 {"text": "“Gel” dedi.", "movement": "far"}, {"perspective": "narration", "movement": "far"}]
        for change in cases:
            s = script_of([{**line("A", "Bekle."), **change}])
            self.assertEqual(kinds(s), [None], change)
        s = script_of([line("A", "Ah.", movement="near", pause_ms=-120), line("B", "Dur!", movement="far")])
        self.assertEqual(kinds(s), [None, None])

    def test_closed_door_stays_closed_and_opening_is_audible(self):
        s = script_of([line("A", "Sesim geliyor mu?", movement="next_room", after="door_close"),
                       line("B", "Biraz."), line("A", "Dur.", direction="Can'a yaklaş."),
                       line("A", "Şimdi?", during="door_open"), line("A", "Geldim.", direction="Can'a yaklaş.")])
        rows, _ = mix(s)
        self.assertEqual(kinds(s)[2:], ["room", "room", "approach"])
        self.assertEqual(rows[2]["motion"]["kind"], "next_room")
        self.assertEqual(rows[4]["motion"]["toward"], "Can")
        before, after = radio_motion.obstruction(rows[3], np.array([0, SR*2-1]))
        self.assertGreater(before, 3*after)

    def test_one_cast_no_new_speech_no_extra_request_and_stable_resume(self):
        script = script_of([line("A", "Soruşturma dosyası burada.", movement="far"), line("B", "Teşekkürler.")])
        original = deepcopy(script)
        takes = pilot.recording_scenes(script, pilot_gemini.DEFAULT_TTS_MODEL)[0]["lines"]
        self.assertEqual(len(takes), 1)
        with patch.object(pilot_gemini, "generate_content") as send, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(takes[0]["turns"], pilot_gemini.VOICES)
        send.assert_called_once()
        parts = send.call_args.args[1]["contents"][0]["parts"]
        for t, part, cue in zip(original["scenes"][0]["lines"], parts, ("far", "call"), strict=True):
            self.assertEqual(t["text"], part["text"])
            style = part["speechMetadata"]["style"]
            self.assertLessEqual(len(style), 250)
            self.assertIn(distance.CUES[cue], style)
            self.assertIn("Yaşın ve aksanın aynı kalsın.", style)
        self.assertIn("Ş sesini net söyle.", parts[0]["speechMetadata"]["style"])
        distance.prepare(script)
        self.assertEqual(original, script)

    def test_protect_dramatic_notes_and_legacy_recordings(self):
        s = script_of([line("A", "Bekle.", movement="far", physical_state="winded")])
        s["physical_style"] = radio_physical.STYLE
        radio_physical.prepare(s)
        self.assertIn(radio_physical.READINGS["winded"].onset, record(s)[0]["direction"])
        self.assertNotIn(distance.CUES["far"], record(s)[0]["direction"])
        s = script_of([line("A", "Geldim.", movement="near", direction="Fısıldayarak konuş.")])
        self.assertNotIn(distance.CUES["near"], record(s)[0]["direction"])
        s = script_of([line("A", "Geldim.", movement="next_room")])
        del s["distance_style"]
        legacy = record(s)[0]["direction"]
        self.assertNotIn(distance.CUES["room"], legacy)
        self.assertNotIn("projection", mix(s)[0][0])
        s["scenes"][0]["lines"][0].pop("projection")
        self.assertEqual(record(s)[0]["direction"], legacy)

    def test_depth_and_obstruction_keep_pitch_duration_and_mono_clarity(self):
        amplitudes = {}
        for kind in ("near", "far", "next_room", "enter_room", "away"):
            s = script_of([line("A", "Sesim nasıl geliyor?", movement=kind)])
            _, stereo = mix(s)
            self.assertEqual(stereo.shape, (2*SR, 2))
            self.assertTrue(np.isfinite(stereo).all())
            self.assertGreater(np.corrcoef(stereo.T)[0, 1], .8)
            mono = stereo.mean(axis=1)
            regions = [mono[2400:8400], mono[-8400:-2400]]
            for region in regions:
                self.assertEqual(np.argmax(abs(np.fft.rfft(region))), 55)
            amplitudes[kind] = [np.std(part) for part in regions]
        self.assertGreater(amplitudes["near"][0], 1.35*amplitudes["far"][0])
        self.assertGreater(amplitudes["far"][0], amplitudes["next_room"][0])
        self.assertGreater(amplitudes["enter_room"][1], 1.4*amplitudes["enter_room"][0])
        self.assertGreater(amplitudes["away"][0], 1.25*amplitudes["away"][1])

    def test_review_skips_unrelated_speaker_and_escapes_names(self):
        rows = [{"scene": 1, "line": i, "mode": "scene", "name": name,
                 "radio_start_ms": 1000*i, "radio_end_ms": 1000*i+900}
                for i, name in enumerate(["A<B", "Can", "D&E"], 1)]
        rows[0]["projection"] = {"kind": "room", "listener": "D&E"}
        clip, = radio_quality.distance_clips(rows, {})
        self.assertIn("A&lt;B → D&amp;E", clip)
        self.assertIn('data-start="2900"', clip)
        self.assertNotIn("Can", clip)
        rows[-1]["scene"] = 2
        self.assertNotIn("sırayla", next(radio_quality.distance_clips(rows, {})))

    def test_plan_only_without_studio_dependencies(self):
        result = subprocess.run([sys.executable, "-B", "-S", "pilot.py", "--plan-only",
                                 "--story=son-vapur.txt", "--minutes", "2"],
                                cwd=Path(__file__).parent, capture_output=True, check=False, timeout=15,
                                env={**os.environ, "GITHUB_STEP_SUMMARY": "", "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hedef 2 dakika", result.stdout.decode("utf8"))
