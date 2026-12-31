"""Wordless acting belongs to a person in the scene and never replaces their real breath."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_mix
import radio_dynamics
import radio_quality
import radio_silent as silent
import radio_studio
import radio_wordmarks
import scene_rehearsal as scene
from radio_rhythm import Gap, MS, SR
from test_privacy import prepare, record
from test_turns import tone


def setup(kind="release", pause=870):
    script = {"silent_style": silent.STYLE}
    actor = "Kemal" if kind == "release" else "Dilek"
    lines = [{"text": "Tamam."}, {"text": "Geldim."}]
    if kind:
        lines[0]["silent_beat"] = dict(actor=actor, kind=kind)
    rows = []
    start = SR+pause*MS
    x = np.zeros((start+SR, 2))
    for i, (name, a, b, marks) in enumerate([
            ("Kemal", 0, SR+pause*MS//2, [[0, SR]]),
            ("Dilek", SR+pause*MS//2, len(x), [[pause*MS//2, pause*MS//2+SR]])]):
        rows.append(dict(scene=1, line=i+1, name=name, start_frame=a, end_frame=b,
                         space="wood_room", mode="scene", _seat=(-.25, .25)[i], _word_frames=marks))
    x[:SR] = x[-SR:] = .09*np.sin(2*np.pi*180*np.arange(SR)/SR)[:, None]
    gaps = [Gap(2, "reply", SR, start, 150*MS)]
    return script, rows, lines, x, gaps


def render(args, events=None):
    s, rows, lines, base, edits = args
    silent.protect(s, rows, lines, base, edits)
    silent.stage(rows, lines, base, base.mean(axis=1))
    track = np.zeros((len(base)+SR, 2))
    events = [] if events is None else events
    silent.mix(track, rows, SR, events)
    return track, [e for e in events if e["when"] == "silent_action"]


class SilentTests(unittest.TestCase):
    def test_direct_and_resume_keep_every_word_and_take(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("mutfak-lambasi")
            take, = scenes[0]["lines"]
            src = scene._kitchen_light()["scenes"][0]["lines"]
            self.assertEqual([t["text"] for t in take["turns"]], [t["text"] for t in src])
            self.assertIn("soluk ver", take["turns"][3]["direction"])
            self.assertLessEqual(len(take["turns"][3]["direction"]), 250)
            self.assertNotIn("soluk ver", script["scenes"][0]["lines"][3]["direction"])
            self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), script["recording"]["model"]))
            del script["silent_style"]
            self.assertNotIn("soluk ver", record(script)[3]["direction"])

    def test_no_new_actor_or_speech_needed_for_silent_listener(self):
        d = scene._kitchen_light()
        ls = d["scenes"][0]["lines"]
        ls[3]["silent_beat"] = dict(kind="sleeve", actor="Dilek")
        ls[4].update(character="Kemal", text="Otur da biraz ısın.", direction="Sandalyeyi göster.")
        s = prepare(d)
        lines = s["scenes"][0]["lines"]
        self.assertEqual(lines[3]["silent_beat"]["actor"], "Dilek")
        self.assertEqual(lines[3]["speaker"], lines[4]["speaker"])
        args = setup("sleeve")
        _, rows, text, _, _ = args
        rows.insert(0, dict(rows[1], line=0))
        text.insert(0, dict(text[1]))
        rows[-1].update(name="Kemal", _seat=-.25)
        _, (event,) = render(args)
        self.assertEqual(event["actor"], "Dilek")
        self.assertGreater(event["pan"], 0)

    def test_script_requires_source_and_a_present_unambiguous_pair(self):
        for case in ("untrusted", "wrong", "past", "phone", "other", "overlap", "sfx", "listener", "exit", "end"):
            with self.subTest(case=case):
                d = scene._kitchen_light()
                lines = d["scenes"][0]["lines"]
                t = lines[3]
                if case == "untrusted":
                    t["silent_beat"] = dict(kind=["release"], actor="Kemal")
                elif case == "wrong":
                    t["silent_beat"]["actor"] = "Dilek"
                elif case == "past":
                    t.update(action_frame="reported")
                elif case == "phone":
                    d["scenes"][0]["space"] = "telephone"
                elif case == "other":
                    t["silent_beat"]["actor"] = "Ayşe"
                elif case == "overlap":
                    t.update(pause_ms=-60)
                elif case == "sfx":
                    t["after"] = "knock"
                elif case == "listener":
                    lines[4]["listener_beat"] = "breath"
                elif case == "exit":
                    t["movement"] = "turn_away"
                else:
                    lines[-1]["silent_beat"] = t.pop("silent_beat")
                s = prepare(d)
                self.assertFalse(any(t.get("silent_beat") for t in s["scenes"][0]["lines"]))
        self.assertEqual(pilot_gemini._LINE_FIELDS["silent_beat"], silent.SCHEMA)

    def test_verified_gap_effect_limits_direction_and_original(self):
        for kind, duration in [("release", 530), ("sleeve", 390)]:
            with self.subTest(kind=kind):
                args = setup(kind)
                before = args[3].copy()
                track, (event,) = render(args)
                np.testing.assert_array_equal(before, args[3])
                self.assertEqual(args[-1], [])
                start, stop = event["start_ms"], event["end_ms"]
                self.assertEqual(stop-start, duration)
                self.assertGreaterEqual(start, 2090)
                self.assertLessEqual(stop, 2780)
                self.assertFalse(track[:start*MS].any() or track[stop*MS:].any())
                self.assertLess(np.max(abs(track)), .061)
                self.assertEqual(np.std(track[:, 1]) > np.std(track[:, 0]), kind == "sleeve")
                self.assertIn(silent.LABELS[kind], "".join(radio_quality.performance_clips([event])))

    def test_only_a_mixed_gesture_gets_room_in_music_and_an_explicit_cue_wins(self):
        _, events = render(setup())
        bus = np.ones((4*SR, 2))
        radio_dynamics.leave_room_for_listener(bus, events)
        self.assertTrue(np.allclose(bus[2400*MS], .78))
        self.assertTrue(np.all(bus[[0, -1]] == 1.))
        events.append(dict(when="music", start_ms=2200, end_ms=2600, cue="resolve"))
        bus[:] = 1.
        radio_dynamics.leave_room_for_listener(bus, events)
        self.assertTrue(np.all(bus == 1.))

    def test_protect_real_breath_even_without_writer_instruction(self):
        for kind in (None, "release"):
            args = setup(kind)
            noise = np.random.default_rng(31).normal(0, .012, SR//5)
            band = np.fft.rfftfreq(len(noise), 1/SR)
            air = np.fft.irfft(np.fft.rfft(noise)*((band >= 750) & (band <= 3700)))
            args[3][SR+260*MS:SR+460*MS] = air[:, None]
            track, events = render(args)
            self.assertEqual(args[-1], [])
            self.assertFalse(events or track.any())
            if kind:
                self.assertEqual(args[1][0]["silent_action"]["status"], "recorded")
            else:
                self.assertEqual(args[1][0]["natural_pause_ms"], 870)

    def test_fading_syllable_shortens_the_window_without_moving_the_voice(self):
        for gap in (880, 640):
            args = setup("sleeve", gap)
            x = args[3]
            for i, level in enumerate((.3, .14, .02, .006, .0034, .0026, .0023)):
                x[SR+i*40*MS:SR+(i+1)*40*MS] = level
            before = x.copy()
            track, events = render(args)
            np.testing.assert_array_equal(before, x)
            self.assertEqual(args[1][0]["silent_action"]["tail_ms"], 280)
            if gap == 880:
                self.assertGreaterEqual(events[0]["start_ms"], 2370)
            else:
                self.assertFalse(events or track.any())

    def test_safe_fallbacks(self):
        for case in ("legacy", "no_clock", "uncertain", "overlap", "mono_noise", "effect", "missing", "motion",
                     "later", "short", "unmarked", "word", "third_party"):
            with self.subTest(case=case):
                args = setup(None if case == "unmarked" else "release", 410 if case == "short" else 870)
                s, (a, b), _, x, edits = args
                events = []
                if case == "legacy":
                    s.clear()
                elif case == "no_clock":
                    b.pop("_word_frames")
                elif case == "uncertain":
                    a["reply_alignment"] = "uncertain"
                elif case == "overlap":
                    b["_overlap"] = True
                elif case == "mono_noise":
                    x[SR+300*MS, 1] = .004
                elif case == "effect":
                    events.append(dict(when="after", start_ms=2200, end_ms=2360))
                elif case == "motion":
                    a["motion"] = "away"
                elif case == "later":
                    b["scene"] = 2
                elif case == "word":
                    b["_word_frames"][0][0] = -1
                elif case == "third_party":
                    a["name"] = "Someone else"
                with patch.object(silent, "_sample", side_effect=FileNotFoundError) if case == "missing" else patch(
                        "socket.create_connection", side_effect=AssertionError):
                    track, events = render(args, events)
                self.assertFalse(events or track.any())
                if case in ("unmarked", "legacy", "no_clock", "uncertain"):
                    self.assertEqual(len(edits), 1)

    def test_full_studio_places_the_exhale_and_exports_audition(self):
        s, scenes = scene.prepare("mutfak-lambasi")
        take, = scenes[0]["lines"]
        pcm, frames = bytearray(), []
        for i, turn in enumerate(take["turns"]):
            if i:
                pcm.extend(bytes(2*840*MS))
            for _ in radio_wordmarks.words(turn["text"]).split():
                start = len(pcm)//2
                pcm.extend(tone(260, .12, 172+i%2*68))
                frames.append([start, len(pcm)//2])
        with TemporaryDirectory() as tmp, patch("socket.create_connection", side_effect=AssertionError):
            folder = Path(tmp)
            radio_studio.write(folder/"senaryo.json", s)
            path = folder/"01-01.pcm"
            path.write_bytes(pcm)
            radio_wordmarks.store(path, pcm, take["text"], frames, pilot.save)
            pilot_mix.render(scenes, folder, folder)
            radio_studio.render_studio(folder, theme="kapali")
            timeline = json.loads((folder/"zamanlama.json").read_bytes())
            event, = [e for e in timeline["events"] if e.get("when") == "silent_action"]
            self.assertEqual((event["line"], event["actor"]), (4, "Kemal"))
            self.assertEqual(timeline["lines"][3]["silent_action"]["status"], "mixed")
            for page in ("ses-kontrol.html", "dinle.html"):
                self.assertIn(silent.LABELS["release"], (folder/page).read_text(encoding="utf8"))
