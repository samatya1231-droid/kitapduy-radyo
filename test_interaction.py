"""Object contacts on the actual speech and footfall clock. No network."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import numpy as np

import radio_distance
import radio_door
import radio_foley
import radio_interaction as interaction
import radio_physical
import radio_quality
from radio_studio import SR, find_speech_valleys, score
from test_blocking import script_for
from test_radio_actions import setup

ROUTE = "Sandalyeden kalkıp kapıya yürü. Dış kapıyı aç."


def scene(cue=ROUTE, reply="Dış kapıyı kapat.", *, override=None, outside="rain",
          plan=None, duration=4, enabled=True, spoken=None, movement=None, scene_cut=False):
    script = script_for(cue, reply=reply)
    script["walking_style"] = radio_distance.WALKING_STYLE
    if enabled:
        script["interaction_style"] = radio_physical.INTERACTION_STYLE
    script["scenes"][0].update(outside=outside, space="wood_room")
    lines = list(script["scenes"][0]["lines"])
    if spoken:
        lines[0]["text"] = spoken
    if movement:
        lines[0]["movement"] = movement
    rows, _, voice = setup([t["text"] for t in lines], seconds=duration, space="wood_room",
                           boundary="tek", ambience="room")
    for row, line in zip(rows, lines):
        row.update(name=line["character"], mode="scene", action_frame="present")
    rows[0].update(override or {})
    if scene_cut:
        script["scenes"][0]["lines"] = lines[:2]
        script["scenes"].append(dict(lines=lines[2:], space="wood_room", outside=outside))
        rows[2]["scene"] = 2
    original = deepcopy(script)
    interaction.prepare(script, rows, lines, plan or {}, set())
    radio_distance.stage(script, rows, voice, find_speech_valleys, set())
    radio_foley.sync_walks(rows, "prova")
    assert script == original
    return rows, voice


def effects(pair, lead=0):
    rows, voice = pair
    mix = np.zeros((lead+len(voice), 2), np.float32)
    events = []
    interaction.mix(mix, voice, rows, lead, events, "prova")
    return mix, events


class InteractionTests(unittest.TestCase):
    def test_contacts_follow_feet_and_exterior_follows_latch(self):
        rows, voice = scene()
        stereo = np.column_stack([voice, voice])
        mix, _, events = score(stereo, rows, "kapali", "prova", 0, voice_mono=voice,
                               ambience_bed=np.zeros_like(voice))
        self.assertTrue(np.isfinite(mix).all())
        self.assertEqual(len(mix), len(voice))
        chair, sleeve, opening, closing = [e for e in events if e.get("source") == "interaction"]
        self.assertEqual([e["gesture"] for e in (chair, sleeve, opening, closing)], ["rise", "rustle", "open", "shut"])
        feet, = [e["footfalls_ms"] for e in events if "footfalls_ms" in e]
        self.assertLess(chair["end_ms"], feet[0])
        self.assertEqual(chair["pan"][0], chair["pan"][1])
        self.assertNotEqual(sleeve["pan"][0], sleeve["pan"][1])
        self.assertTrue(any(a < sleeve["start_ms"] < sleeve["end_ms"] < b for a, b in zip(feet, feet[1:])))
        self.assertLess(feet[-1], opening["start_ms"])
        air, = [e for e in events if e.get("when") == "doorway"]
        self.assertTrue(air["closed"])
        self.assertEqual(air["ambience"], "rain")
        self.assertEqual(air["start_ms"], opening["hinge_ms"]+65)
        self.assertEqual(air["end_ms"], closing["hinge_ms"]+80)
        self.assertIn("Kapıyı açma", "".join(radio_quality.gesture_clips(events)))
        json.dumps(events)

    def test_only_current_local_affirmative_actions(self):
        for cue in ("Dış kapıyı açma.", "Kalkmadan bak.", "Kapıyı aç der gibi konuş.",
                    "Dün sandalyeden kalkıp kapıya yürüdüğünü anlat.", "Sadece dinle.", "Kapıyı aç?"):
            self.assertFalse(effects(scene(cue, "", spoken="Sandalyeden kalkıp kapıyı aç."))[1])
        for row in (dict(_overlap=True), dict(space="telephone"), dict(mode="inner"),
                    dict(mode="narration"), dict(action_frame="reported"), dict(boundary="tahmini"),
                    dict(_directed_motion=True), dict(_directed_cues=["during"]), dict(during="paper"),
                    dict(ambient_state="quiet"), dict(reply_alignment="uncertain")):
            self.assertFalse(effects(scene(ROUTE, "", override=row))[1], row)
        self.assertFalse(effects(scene(ROUTE, "", movement="still"))[1])
        self.assertFalse(effects(scene(ROUTE, "", plan={"effects": [dict(line=1, distance="skip")]}))[1])
        self.assertFalse(effects(scene(enabled=False))[1])

    def test_seat_memory_per_actor_and_scene(self):
        for seat, cut, expected in [("Sandalyeye otur.", False, 1), ("Kanepeye otur.", False, 0),
                                    ("Sandalyeye otur.", True, 0), ("Sakin kal.", False, 0)]:
            rows, voice = scene(seat, "Ayağa kalk.", scene_cut=cut)
            self.assertEqual(len(effects((rows, voice))[1]), expected)
        _, events = effects(scene("Masadan kalk.", "Sandalyeden kalk."))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["actor"], scene()[0][0]["name"])

    def test_pressure_surface_and_cached_audio(self):
        for speed, sample in (("usulca", "chair_light"), ("hızla", "chair_push"), ("", "chair_wood")):
            cue = f"Sandalyeden {speed} kalk."
            normal, events = effects(scene(cue, ""))
            quiet, soft = effects(scene(cue, "", override=dict(_previous_floor="carpet")))
            self.assertEqual(events[0]["cue"], sample)
            self.assertEqual(soft[0]["surface"], "carpet")
            self.assertLess(np.max(abs(quiet)), np.max(abs(normal))*.6)
            np.testing.assert_array_equal(effects(scene(cue, ""))[0], normal)

    def test_door_state_and_manual_cue_win(self):
        rows, voice = scene("Dış kapıyı aç.", "Dış kapıyı aç.")
        self.assertEqual([e["cue"] for e in effects((rows, voice))[1]], ["open"])
        self.assertEqual(rows[2]["stage_notes"][-1]["kind"], "already_open")
        self.assertFalse(effects(scene("Kapıyı aç.", "", override=dict(after="door_open")))[1])
        self.assertFalse(effects(scene("Kapıyı aç.", "", override=dict(before="door_open")))[1])
        self.assertFalse(effects(scene("Kapıyı aç.", "", override=dict(during="door_open")))[1])
        self.assertFalse(effects(scene("Dış kapıyı açıp kapıyı kapat.", ""))[1])

    def test_exterior_only_when_established_and_no_sound_after_close(self):
        for cue, outside, expected in (("Mutfak kapısını aç.", "rain", False),
                                       ("Dış kapıyı aç.", None, False),
                                       ("Dış kapıyı aç.", "street", True)):
            pair = scene(cue, "Dış kapıyı kapat.", outside=outside)
            rows, voice = pair
            if "Mutfak" in cue:
                rows[0]["ambience"] = "rain"
            _, events = effects(pair, SR)
            air = np.zeros((SR+len(voice), 2), np.float32)
            radio_door.expose(air, voice, rows, events, SR, lambda loc: self.fail("Unexpected bed"))
            self.assertEqual(bool(np.any(air)), expected)
            if expected:
                reveal = events[-1]
                self.assertTrue(reveal["closed"])
                self.assertFalse(np.any(air[:reveal["start_ms"]*24]))
                self.assertFalse(np.any(air[reveal["end_ms"]*24:]))

    def test_door_waits_for_pause_and_follows_intro(self):
        rows, voice = scene("Dış kapıyı aç.", "")
        voice[:] = .11
        voice[SR:SR+SR//3] = 0
        base, = effects((rows, voice))[1]
        delayed, = effects((rows, voice), 2*SR)[1]
        self.assertTrue(1000 <= base["hinge_ms"] <= 1333)
        self.assertEqual(delayed["hinge_ms"]-base["hinge_ms"], 2000)

    def test_no_duplicate_gesture_or_rustle_across_pause(self):
        rows, voice = scene("Sandalyeden kalkıp kapıya yürü. Yarı yolda dur. Sonra yürümeye devam et.", "")
        rows[0]["_gesture"] = dict(gesture="rise")
        self.assertFalse(effects((rows, voice))[1])
        rows[0].pop("_gesture")
        m = rows[0]["motion"]
        m["contacts"] = [SR, SR+SR//2]
        m["rest"] = [SR+SR//6, SR+SR//3]
        self.assertNotIn("sleeve", [e["cue"] for e in effects((rows, voice))[1]])

    def test_optional_assets_and_short_turns(self):
        with patch.object(interaction, "_sample", return_value=None):
            self.assertFalse(effects(scene())[1])
        _, events = effects(scene(ROUTE, "", duration=1))
        self.assertNotIn("open", [e["cue"] for e in events])
        self.assertTrue(all(0 <= e["start_ms"] < e["end_ms"] <= 1000 for e in events))
