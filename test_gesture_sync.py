import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import radio_alignment
import radio_gesture as gesture
import radio_motion as motion
import radio_physical
import radio_quality
import scene_rehearsal as scene
from radio_studio import SR, find_speech_valleys
from radio_tone import direct
from test_gesture import turn, render


def sample(action="coat_on", hint="aşağıda", direction="Karşındakine söyle.", **kwargs):
    script = dict(title="Rüzgâr", gesture_style=radio_physical.GESTURE_STYLE,
                  gesture_sync_style=radio_physical.SYNC_STYLE)
    row, line = turn("Sen beni aşağıda bekle, hemen geliyorum.", direction=direction, **kwargs)
    if action:
        line["body_action"] = action
    if hint is not None:
        line["gesture_word"] = hint
    marks = [[i*SR//2, (i+1)*SR//2] for i in range(6)]
    row.update(line=1, group=1, start_frame=0, end_frame=3*SR, _word_frames=marks, words=6, measure=None)
    t = np.arange(row["end_frame"])/SR
    voice = (.1*np.sin(2*np.pi*210*t) + .026*np.sin(2*np.pi*4410*t)).astype(np.float32)
    radio_alignment.prepare([row], [line], voice)
    return script, row, line, voice


def stage(script, row, line, voice):
    original = deepcopy(line)
    gesture.synchronize(script, [row], [line], voice, find_speech_valleys)
    gesture.plan(script, [row], [line], voice, find_speech_valleys, {}, ())
    assert line == original


class GestureSync(unittest.TestCase):
    def test_single_take_and_no_extra_text(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("iki-bilet")
        self.assertEqual(script["gesture_sync_style"], radio_physical.SYNC_STYLE)
        take, = scenes[0]["lines"]
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual([l["text"] for l in take["turns"]],
                         [l["text"] for l in scene._two_tickets()["scenes"][0]["lines"]])
        self.assertEqual([l.get("body_action") for l in take["turns"]],
                         [None, None, "coat_on", "laces", None, None])
        self.assertTrue(all(len(t["direction"]) <= 250 for t in take["turns"]))

    def test_gesture_contact_and_return_follow_the_same_word(self):
        for kind in ("coat_on", "coat_off", "laces"):
            for boundary in ("tek", "ayrı", "tahmini"):
                with self.subTest(kind=kind, boundary=boundary):
                    script, row, line, voice = sample(kind, boundary=boundary)
                    raw = voice.copy()
                    stage(script, row, line, voice)
                    mix, events = render([row], voice)
                    event, = events
                    head = motion.event(row, SR)["facing"]
                    self.assertEqual((event["actor"], event["gesture"]), ("Ali", kind))
                    self.assertEqual(event["start_ms"], head["end_ms"])
                    self.assertLessEqual(event["end_ms"], head["return_end_ms"])
                    self.assertEqual((event["word_index"], event["timing"]), (3, "word"))
                    self.assertLess(event["word_start_ms"], event["start_ms"])
                    self.assertLess(event["start_ms"], event["word_end_ms"])
                    self.assertTrue("Hareketi dinle" in "".join(radio_quality.gesture_clips(events)))
                    self.assertTrue(.004 < np.max(np.abs(mix)) < .15)
                    self.assertTrue(np.array_equal(raw, voice))
                    mid = row["motion"]["facing"]["end"]
                    x, depth, axis = motion.voice_curve(row, np.array([0, mid, 3*SR-1]))
                    for curve in (x, depth, axis):
                        self.assertAlmostEqual(curve[0], curve[-1])
                    self.assertGreater(axis[1], axis[0])
                    if kind == "laces":
                        self.assertGreater(depth[1], depth[0])
                        self.assertAlmostEqual(x[0], x[1])
                    else:
                        self.assertGreater(abs(x[1]), abs(x[0]))
                        self.assertLess(abs(x[1]-x[0]), .07)
                    self.assertEqual(row["motion"]["origin"], row["motion"]["target"])

    def test_only_current_speaker_stage_directions_trigger_motion(self):
        for cue, kind in (("Paltonu giyerken konuş.", "coat_on"), ("Ceketini çıkar.", "coat_off"),
                          ("Montunu giyip cevap ver.", "coat_on"), ("Ayakkabının bağcıklarını bağla.", "laces"),
                          ("Bağcığını bağlayıp doğrul.", "laces")):
            args = sample(None, direction=cue)
            stage(*args)
            self.assertEqual(args[1]["motion"]["body_action"], kind)
        for direction in ("", "Paltonu giy diye seslen.", "Giyin.", "Ceketini çıkarma.", "Dün paltonu giy.",
                          "Paltonu giy, ceketini çıkar.", "Bağcığını bağlar gibi yap.", "“Montunu giy.”"):
            args = sample(None, direction=direction)
            stage(*args)
            self.assertNotIn("motion", args[1])
        args = sample()
        args[2]["text"] = "Sen paltonu giy, ben aşağıda beklerim."
        stage(*args)
        self.assertNotIn("motion", args[1])

    def test_overlap_manual_staging_and_existing_sounds_take_priority(self):
        for change in (dict(mode="inner"), dict(mode="narration"), dict(space="telephone"),
                       dict(action_frame="reported"), dict(_overlap=True), dict(_attention=(1, 2)),
                       dict(_directed_motion=True), dict(_directed_cues=["during"]), dict(during="knock"),
                       dict(_details=[("cloth",)]), dict(reply_alignment="uncertain"),
                       dict(motion={"kind": "next_room"}), dict(motion={"kind": "left"})):
            with self.subTest(change=change):
                args = sample(**change)
                before = deepcopy(args[1].get("motion"))
                gesture.synchronize(args[0], [args[1]], [args[2]], args[3], find_speech_valleys)
                self.assertEqual(args[1].get("motion"), before)
        for movement in ("still", "leave_room", "turn", "approach"):
            args = sample()
            args[2]["movement"] = movement
            stage(*args)
            self.assertNotIn("motion", args[1])

    def test_ambiguous_or_bad_word_time_never_targets_another_word(self):
        for hint in ("yanlış", "sen", "geliyorum", "", "iki kelime", [], "aşağıda!"):
            args = sample(hint=hint)
            stage(*args)
            self.assertNotIn("motion", args[1])
        for case in ("unverified", "absent", "wrong length", "duplicate", "wrong order"):
            args = sample(boundary="tahmini")
            marks = args[1]["_clock"]
            if case == "absent":
                args[1].pop("_clock")
            elif case == "wrong length":
                marks.pop()
            elif case == "duplicate":
                args[2]["text"] = "Sen aşağıda aşağıda bekle, hemen geliyorum."
            elif case == "wrong order":
                marks[2], marks[3] = marks[3], marks[2]
            else:
                marks[1] = (*marks[1][:4], "speech")
            stage(*args)
            self.assertNotIn("motion", args[1])

    def test_one_measured_gap_only_on_a_separate_recording(self):
        for boundary, count in (("tek", 1), ("tek", 0), ("tek", 2), ("tahmini", 1)):
            args = sample(hint=None, boundary=boundary)
            args[1].pop("_clock")
            if count:
                args[3][SR:SR+SR//5] = 0
            if count == 2:
                args[3][2*SR:2*SR+SR//5] = 0
            stage(*args)
            self.assertEqual("motion" in args[1], count == 1 and boundary == "tek")

    def test_no_word_marks_requires_both_sides_of_the_speaker_to_be_identified(self):
        for first, last in ((True, True), (True, False), (False, True), (False, False)):
            script, row, line, voice = sample("laces", boundary="tahmini")
            row.pop("_clock")
            row.update(_dialogue_pause=first, start_frame=3*SR, end_frame=6*SR, line=2)
            rows = [dict(row, line=1, start_frame=0, end_frame=3*SR), row,
                    dict(row, line=3, _dialogue_pause=last, start_frame=6*SR, end_frame=9*SR)]
            lines = [dict(text="Geldin mi?", speaker="B"), line, dict(text="Peki.", speaker="B")]
            gesture.synchronize(script, rows, lines, np.tile(voice, 3), find_speech_valleys)
            self.assertEqual("motion" in row, first and last)
            self.assertNotIn("_clock", row)
            if first and last:
                anchor, = row["_hits"].values()
                self.assertEqual(anchor[3], "speech")
                self.assertEqual(anchor[0], 3)
                self.assertTrue(3*SR <= anchor[1] < anchor[2] <= 6*SR)

    def test_bend_changes_direction_without_changing_pitch_or_duration(self):
        script, row, line, voice = sample("laces")
        stage(script, row, line, voice)
        stereo = np.column_stack((voice, voice))
        direct(stereo, [row], {}, dry=True)
        self.assertEqual(len(stereo), len(voice))
        self.assertTrue(np.isfinite(stereo).all())
        levels = []
        for start in (.18, 1.30, 2.65):
            lo = round(start*SR)
            mono = stereo[lo:lo+SR//5].mean(axis=1)
            self.assertEqual(np.argmax(abs(np.fft.rfft(mono)))*5, 210)
            levels.append(20*np.log10(np.std(mono)))
        self.assertTrue(.3 < levels[0]-levels[1] < 4, levels)
        self.assertAlmostEqual(levels[-1], levels[0], delta=.25)

    def test_missing_samples_legacy_script_and_rerender(self):
        args = sample()
        with patch.object(gesture.radio_foley, "read_sample", side_effect=OSError()):
            stage(*args)
        self.assertNotIn("_details", args[1])
        args = sample()
        args[0].pop("gesture_sync_style")
        stage(*args)
        self.assertNotIn("motion", args[1])
        args = sample()
        stage(*args)
        other = sample()
        stage(*other)
        np.testing.assert_array_equal(render([args[1]], args[3])[0], render([other[1]], other[3])[0])

    def test_no_level_or_position_jump_outside_the_gesture(self):
        for settings in (dict(boundary="tahmini"), dict(boundary="tahmini", location_mic=dict(depth=.15)),
                         dict(shared_room=dict(first_line=1, space="wood_room", return_scale=.85),
                              location_mic=dict(depth=.15))):
            s, row, line, voice = sample("coat_on", **settings)
            reference = np.column_stack((voice, voice))
            moving = reference.copy()
            direct(reference, [deepcopy(row)], {}, dry=True)
            stage(s, row, line, voice)
            direct(moving, [row], {}, dry=True)
            for part in (slice(SR//4, SR//2), slice(-SR//2, -SR//4)):
                np.testing.assert_allclose(moving[part], reference[part], atol=.0001)
