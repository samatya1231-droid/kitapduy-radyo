"""A held pose belongs to one actor, never to the intervening voice."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import radio_alignment
import radio_gesture as gesture
import radio_motion as motion
import radio_physical
import radio_quality
import scene_rehearsal
from radio_studio import SR, find_speech_valleys
from radio_tone import direct
from test_gesture import render, turn


def conversation(kind="laces", *, cast="ABA", shared=False):
    script = dict(title="Antre", gesture_style=radio_physical.GESTURE_STYLE,
                  gesture_sync_style=radio_physical.SYNC_STYLE)
    rows, lines = [], []
    for index, name in enumerate(cast):
        start = index*2*SR
        row, line = turn("Bir dakika bekle, hemen geliyorum.", name=name, line=index+1,
                         group=1 if shared else index+1, boundary="tahmini" if shared else "tek",
                         start_frame=start, end_frame=start+2*SR, words=5, measure=None,
                         location_mic={"depth": .15}, _seat=.17 if name == "A" else -.17,
                         _word_frames=[[j*2*SR//5, (j+1)*2*SR//5] for j in range(5)])
        rows.append(row)
        lines.append(line)
    lines[0].update(body_action=kind, gesture_continues=True, gesture_word="dakika")
    lines[-1]["gesture_word"] = "bekle"
    t = np.arange(len(rows)*2*SR)/SR
    voice = (.1*np.sin(2*np.pi*210*t) + .026*np.sin(2*np.pi*4410*t)).astype(np.float32)
    radio_alignment.prepare(rows, lines, voice)
    return script, rows, lines, voice


def apply(script, rows, lines, voice):
    gesture.synchronize(script, rows, lines, voice, find_speech_valleys)
    gesture.plan(script, rows, lines, voice, find_speech_valleys, {}, ())


class GestureReply(unittest.TestCase):
    def test_same_posture_across_takes_and_only_one_contact(self):
        for kind in ("laces", "coat_on", "coat_off"):
            for shared in (True, False):
                with self.subTest(kind=kind, shared=shared):
                    script, rows, lines, voice = conversation(kind, shared=shared)
                    untouched = deepcopy(rows[1])
                    apply(script, rows, lines, voice)
                    start, partner, reply = rows
                    self.assertEqual(partner, untouched)
                    a, b = [motion.event(r, SR) for r in (start, reply)]
                    self.assertEqual((a["continues_to"], b["resumes_from"]), (3, 1))
                    self.assertNotIn("return_start_ms", a["facing"])
                    self.assertEqual(b["timing"], "word")
                    self.assertEqual(b["word_index"], 3)
                    self.assertLess(b["word_start_ms"], b["facing"]["return_start_ms"])
                    self.assertLess(b["facing"]["return_start_ms"], b["word_end_ms"])
                    finish = motion.voice_curve(start, np.array([2*SR-1]))
                    begin = motion.voice_curve(reply, np.array([0]))
                    np.testing.assert_allclose(begin, finish)
                    np.testing.assert_allclose(np.ravel(motion.voice_curve(reply, np.array([2*SR-1]))),
                                               [.17, .15, .34])
                    _, sounds = render(rows, voice)
                    event, = sounds
                    self.assertEqual((event["line"], event["gesture"], event["actor"]), (1, kind, "A"))
                    self.assertLessEqual(event["end_ms"], a["end_ms"])
                    card, = radio_quality.gesture_clips([a, event, b])
                    self.assertIn("1 → 3. replik", card)
                    self.assertIn(f'data-end="{b["end_ms"]+1000}"', card)

    def test_sound_on_partner_and_after_release_matches_reference(self):
        script, rows, lines, voice = conversation()
        reference = np.column_stack((voice, voice))
        held = reference.copy()
        direct(reference, deepcopy(rows), {}, dry=True)
        apply(script, rows, lines, voice)
        direct(held, rows, {}, dry=True)
        self.assertEqual(held.shape, reference.shape)
        for sample_start in (2.6, 3.45, 5.72):
            i = round(SR*sample_start)
            np.testing.assert_allclose(held[i:i+SR//6], reference[i:i+SR//6], atol=.0001)
        for sample_start in (1.4, 4.28):
            i = round(SR*sample_start)
            part = held[i:i+SR//5].mean(axis=1)
            self.assertLess(part.std(), reference[i:i+SR//5].mean(axis=1).std())
            self.assertEqual(np.argmax(abs(np.fft.rfft(part)))*5, 210)

    def test_direction_only_and_explicit_end(self):
        for first, last, expected in (
                ("Bağcığını bağlarken eğik kal.", "Cevap ver.", True),
                ("Bağcığını bağlarken söyle.", "Doğrulurken cevap ver.", True),
                ("Bağcığını bağlayıp doğrul.", "Doğrulurken cevap ver.", False),
                ("Bağcığını bağlarken söyle.", "Sakin söyle.", False),
                ("Bağcığını bağlarken eğik kal.", "Doğrulup cevap ver.", False)):
            data = conversation()
            rows, lines = data[1:3]
            lines[0].pop("gesture_continues")
            lines[0].pop("body_action")
            lines[0]["direction"], lines[2]["direction"] = first, last
            apply(*data)
            self.assertEqual("continues_to" in rows[0]["motion"], expected)

    def test_no_carry_across_cuts_conflicts_or_unknown_speakers(self):
        for index, change in ((1, dict(scene=2)), (1, dict(action_frame="reported")),
                              (1, dict(space="telephone")), (1, dict(mode="narration")),
                              (1, dict(_overlap=True)), (2, dict(reply_alignment="uncertain")),
                              (2, dict(_directed_motion=True)), (2, dict(space="stone_corridor")),
                              (2, dict(_attention=True)), (2, dict(_walk=True)), (2, dict(_clock=[])),
                              (2, dict(start_frame=7*SR)), (2, dict(name="Başka biri")),
                              (2, dict(motion=dict(kind="next_room")))):
            with self.subTest(change=change):
                script, rows, lines, voice = conversation(shared=True)
                rows[index].update(change)
                gesture.synchronize(script, rows, lines, voice, find_speech_valleys)
                self.assertNotIn("continues_to", rows[0]["motion"])
                self.assertIn("return_end", rows[0]["motion"]["facing"])
                self.assertNotIn("resumes_from", rows[2].get("motion", {}))

    def test_no_duplicate_gesture_or_forced_return(self):
        for note in (dict(speaker="C"), dict(body_action="coat_on"), dict(gesture_word="yok"),
                     dict(direction="Bağcığını bağla."), dict(action_frame="reported"),
                     dict(gesture_word="iki kelime"), dict(movement="still")):
            data = conversation()
            data[2][2].update(note)
            apply(*data)
            self.assertNotIn("continues_to", data[1][0]["motion"])

    def test_two_actors_keep_their_own_positions_and_foley(self):
        data = conversation(cast="ABAB")
        rows, lines = data[1:3]
        lines[1].update(body_action="coat_off", gesture_word="dakika", gesture_continues=True)
        lines[2]["gesture_word"] = "bekle"
        apply(*data)
        self.assertEqual([row["motion"]["body_action"] for row in rows],
                         ["laces", "coat_off", "laces", "coat_off"])
        self.assertEqual([row["motion"]["resumes_from"] for row in rows[2:]], [1, 2])
        self.assertEqual([row["_gesture"]["actor"] for row in rows if "_gesture" in row], ["A", "B"])
        for row in rows:
            pan = motion.voice_curve(row, np.array([0, SR]))[0]
            self.assertTrue(np.all(pan*row["_seat"] > 0))

    def test_measured_breaks_with_no_word_marks_must_identify_both_turns(self):
        for missing in (None, 1, 2):
            data = conversation(shared=True)
            rows = data[1]
            for i, row in enumerate(rows):
                row.pop("_clock")
                row["_dialogue_pause"] = i != missing
            apply(*data)
            self.assertEqual("resumes_from" in rows[2].get("motion", {}), missing is None)
            if missing is None:
                self.assertEqual(motion.event(rows[2], SR)["timing"], "speech")

    def test_only_first_reply_and_bounded_delay(self):
        for cast, expected in (("ABCA", True), ("AABA", False), ("ABCDA", False), ("ABC", False)):
            data = conversation(cast=cast)
            apply(*data)
            self.assertEqual("continues_to" in data[1][0]["motion"], expected)
        data = conversation("coat_off", cast="ABCA")
        apply(*data)
        self.assertNotIn("continues_to", data[1][0]["motion"])

    def test_old_script_and_explicit_opt_out_keep_original_return(self):
        for old in (True, False):
            data = conversation()
            if old:
                data[0]["gesture_sync_style"] = "gesture-sync-v1"
            else:
                data[2][0].update(gesture_continues=False, direction="Bağcığını bağlarken eğik kal.")
            apply(*data)
            self.assertIn("return_end", data[1][0]["motion"]["facing"])
            self.assertNotIn("motion", data[1][2])

    def test_rehearsal_is_one_take_without_spoken_stage_notes(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, takes = scene_rehearsal.prepare("son-basamak")
        take, = takes[0]["lines"]
        lines = script["scenes"][0]["lines"]
        self.assertEqual([l["text"] for l in take["turns"]], [l["text"] for l in lines])
        self.assertEqual(len(lines), 6)
        self.assertEqual(lines[1]["speaker"], lines[3]["speaker"])
        self.assertTrue(lines[1]["gesture_continues"])
        self.assertEqual(lines[3]["gesture_word"], "düğüm")
        self.assertNotIn("body_action", lines[3])
