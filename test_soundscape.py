"""Exercise the same ambient change through writing, recording and studio playback."""
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_episode
import radio_quality
import radio_soundscape as sound
import radio_timbre
from radio_score import SR
from test_address import record
from test_episode import plan, scene
from test_knowledge import line, play


def production(lines, **setting):
    script = play(lines)
    script["soundscape_style"] = sound.STYLE
    script["scenes"][0].update(setting)
    sound.prepare(script)
    return script


def states(script):
    return [t.get("ambient_state") for sc in script["scenes"] for t in sc["lines"]]


class StageTests(unittest.TestCase):
    def test_cast_share_changes_until_the_rain_subsides(self):
        lines = [line("A", "Merhaba."), line("B", "Hadi gidelim.", sound_change="downpour"),
                 line("A", "Beni burada bekle."), line("B", "Olur.", sound_change="normal")]
        script = production(lines, ambience="rain")
        old = deepcopy(script)
        self.assertEqual(states(script), [None, "downpour", "downpour", None])
        out = record(script)
        self.assertEqual([t.get("_ambient") for t in out], states(script))
        self.assertIn("Son vurguyu sıcak bırak", out[2]["direction"])
        for t, source in zip(out, lines, strict=True):
            self.assertEqual(t["text"], source["text"])
            self.assertEqual(t["pause_ms"], source["pause_ms"])
            self.assertLessEqual(len(t["direction"]), 250)
            if t.get("_ambient"):
                self.assertTrue(t["_expressive"])
                self.assertIn(sound.CUES["downpour"], t["direction"])
        self.assertEqual(script, old)
        sound.prepare(script)
        self.assertEqual(script, old)

    def test_narration_whispers_and_explicit_distance_take_precedence(self):
        for change in ({"perspective": "inner"}, {"perspective": "narration"}, {"speaker": "N"},
                       {"direction": "Fısıldayarak cevap ver."}, {"projection": {"kind": "far"}},
                       {"direction": "Sesini alçalt."}, {"action_frame": "reported"}, {"emotion": "anger"}):
            script = production([line(change.pop("speaker", "A"), "Bunu sonra konuşuruz.", **change)],
                                ambience="station", soundscape="crowd")
            self.assertEqual(states(script), ["crowd"])
            self.assertNotIn("_ambient", record(script)[0], change)

    def test_rain_outside_a_window_and_telephone_do_not_prompt_louder_voices(self):
        for room, ambience, setting in (("wood_room", "rain", "downpour"),
                                        ("telephone", "station", "crowd"),
                                        ("exterior_open", "harbor", "downpour"),
                                        ("stone_corridor", "station", None)):
            data = production([line("A", "Kütüphanede sağanak sesini duydum.")],
                              ambience=ambience, space=room, soundscape=setting)
            self.assertEqual(states(data), [None])
            self.assertNotIn("_ambient", record(data)[0])

    def test_reported_or_imagined_changes_never_switch_the_room(self):
        script = production([line("A", "Dün onu gördüm.", sound_change="crowd"),
                             line("A", "Kalabalık bir gardayım.", perspective="inner", sound_change="crowd"),
                             line("B", "Buraya gel.", direction="Kütüphanede gibi konuş."),
                             line("A", "Merhaba.", direction="Kütüphanede arkadaşına söyle.")])
        self.assertEqual(states(script), [None, None, None, "quiet"])
        self.assertIn(sound.CUES["quiet"], record(script)[-1]["direction"])
        self.assertIsNone(sound.location("Kütüphane önünde"))
        self.assertIsNone(sound.location("Kalabalık kütüphane"))
        self.assertEqual(sound.location("Kalabalık tren istasyonu"), "crowd")

    def test_only_an_explicit_continuation_can_inherit_a_crowd(self):
        script = play([line("A", "Buradayım.")], [line("B", "Seni buldum.")],
                      [line("A", "Eve dönüyorum.")], [line("B", "Ertesi sabah yola çıktık.")])
        script["soundscape_style"] = sound.STYLE
        for section in script["scenes"]:
            section["ambience"] = "station"
        script["scenes"][0]["soundscape"] = "crowd"
        script["scenes"][1]["continues"] = True
        script["scenes"][2]["soundscape"] = "crowd"
        script["scenes"][3]["continues"] = True
        sound.prepare(script)
        self.assertEqual(states(script), ["crowd", "crowd", "crowd", None])
        script["scenes"][1].pop("continues")
        sound.prepare(script)
        self.assertIsNone(states(script)[1])

    def test_legacy_recording_and_group_sizes_are_stable(self):
        data = play([line("A", "Burada kal."), line("B", "Yanındayım.")])
        data["scenes"][0].update(ambience="station", soundscape="crowd")
        original = deepcopy(data)
        sound.prepare(data)
        self.assertEqual(data, original)
        self.assertTrue(all("_ambient" not in t for t in record(data)))
        model = "gemini-3.8-flash-tts"
        before = pilot.recording_scenes(data, model)[0]["lines"]
        data["soundscape_style"] = sound.STYLE
        sound.prepare(data)
        after = pilot.recording_scenes(data, model)[0]["lines"]
        self.assertEqual(len(before), len(after))
        self.assertEqual([t["text"] for t in before], [t["text"] for t in after])
        self.assertEqual([t["_ambient"] for t in after[0]["turns"]], ["crowd", "crowd"])

    def test_long_and_short_writers_receive_instructions_without_an_extra_request(self):
        raw = dict(plan(1), scenes=[dict(scene(40), id="s1", soundscape="unknown")])
        raw["scenes"][0]["lines"][0].update(ambient_state="crowd", sound_change=["broken"])
        outline = {"scenes": [{"id": "s1", "location": "Okuma salonu"}], "theme": "dram", "music_arc": "Oda"}
        with patch.object(pilot_gemini, "request_json", side_effect=[outline, raw]) as writer:
            short = pilot_gemini.adapt("Metin", 2, two_stage=True)
        self.assertEqual(writer.call_count, 2)
        self.assertIn(sound.GUIDE, writer.call_args.args[1])
        self.assertEqual(short["scenes"][0]["soundscape"], "quiet")
        for key in ("ambient_state", "sound_change"):
            self.assertNotIn(key, short["scenes"][0]["lines"][0])
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json",
                side_effect=[plan(4), *(dict(scene(275), soundscape="quiet") for _ in range(4))]) as writer:
            long = radio_episode.long_script("Metin", 10, "model", pilot_gemini.FINAL_ENDING,
                                             Path(tmp)/"draft.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        self.assertIn(sound.GUIDE, writer.call_args.args[1])
        self.assertEqual(long["scenes"][0]["soundscape"], "quiet")


class MixTests(unittest.TestCase):
    def test_bed_changes_smoothly_and_never_retimes_speech(self):
        bed = np.ones(6*SR, dtype=np.float32)*.01
        rows = [{"scene": 1, "start_frame": i*SR*2, "end_frame": (i+1)*SR*2, "ambient_state": state}
                for i, state in enumerate(("quiet", "downpour", None))]
        sound.shape(bed, rows)
        self.assertAlmostEqual(bed[SR], .007)
        self.assertAlmostEqual(bed[3*SR], .0168)
        self.assertAlmostEqual(bed[5*SR], .01)
        self.assertLess(np.max(abs(np.diff(bed))), .00001)
        self.assertEqual(len(bed), 6*SR)

    def test_missing_or_duplicate_crowd_falls_back_to_the_station_bed(self):
        row = {"scene": 1, "start_frame": 0, "end_frame": 7*SR, "ambient_state": "crowd"}
        bed = np.zeros(7*SR, dtype=np.float32)
        with patch.object(sound, "_crowd", side_effect=OSError):
            sound.shape(bed, [row])
        self.assertFalse(bed.any())
        sound.shape(bed, [dict(row, _details=[("crowd_room",)])])
        self.assertFalse(bed.any())
        sound.shape(bed, [row])
        self.assertGreater(bed[SR:-SR].std(), .006)
        self.assertEqual(bed[0], 0.)
        self.assertEqual(bed[-1], 0.)

    def test_back_off_loud_ambience_for_a_quiet_speaker(self):
        bed = np.full(SR, .012)
        row = {"ambient_state": "crowd"}
        self.assertEqual(sound.depth(row, bed, np.full(50, .14), -3.8), -3.8)
        self.assertLess(sound.depth(row, bed, np.full(50, .025), -3.8), -9)
        self.assertEqual(sound.depth({}, bed, np.full(50, .025), -3.8), -3.8)

    def test_crowd_continues_across_a_cut_without_a_short_audible_loop(self):
        bed = np.zeros(15*SR, dtype=np.float32)
        row = {"scene": 1, "start_frame": 0, "end_frame": len(bed), "ambient_state": "crowd"}
        sound.shape(bed, [row])
        split = np.zeros_like(bed)
        sound.shape(split, [dict(row, end_frame=5*SR), dict(row, scene=2, start_frame=5*SR)])
        np.testing.assert_array_equal(bed, split)
        self.assertFalse(np.array_equal(bed[SR:2*SR], bed[13*SR//2:15*SR//2]))
        self.assertGreater(bed[5*SR:5*SR+SR//4].std(), .005)
        self.assertLess(np.max(abs(bed)), .2)

    def test_only_coached_actors_are_marked_and_their_voice_baseline_is_protected(self):
        script = production([line("A", "Bekliyorum."), line("B", "Geliyorum.")], soundscape="quiet")
        rows = [{"mode": "scene", "boundary": "tek", "measure": {"level": -21}} for _ in range(2)]
        sound.mark(script, rows, script["scenes"][0]["lines"], [{"count": 2, "ambient_voices": ["quiet", None]}])
        a, b = rows
        self.assertTrue(radio_timbre.expressive(a))
        self.assertNotIn("ambient_voice", b)
        self.assertAlmostEqual(20*np.log10(sound.voice_gain(a)), -1.)
        self.assertEqual(sound.voice_gain(dict(a, measure={"level": -35})), 1.)
        self.assertEqual(sound.voice_gain(dict(a, boundary="tahmini")), 1.)
        self.assertEqual(sound.voice_gain(dict(a, ambient_voice="crowd", measure={"level": -12})), 1.)

    def test_check_page_compares_the_same_actor_and_escapes_names(self):
        rows = [{"line": i, "mode": "scene", "name": name, "radio_start_ms": i*2000, "radio_end_ms": i*2000+1300}
                for i, name in enumerate(("A&B", "Can", "A&B"), 1)]
        rows[-1].update(ambient_state="crowd", ambient_voice="crowd")
        card, = radio_quality.ambient_clips(rows, {})
        self.assertIn("A&amp;B · Kalabalık", card)
        self.assertIn('data-start="1650"', card)
        self.assertNotIn('data-start="3650"', card)
        self.assertIn('class="pair"', card)
