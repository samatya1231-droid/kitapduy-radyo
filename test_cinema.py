import unittest
from copy import deepcopy

import numpy as np

import radio_cinema as cinema
import radio_quality
from radio_score import SR
from radio_studio import find_speech_valleys, score

MS = SR // 1000


def line(n, a, b, **attrs):
    row = dict(line=n, name="Deniz", scene=1, mode="narration", space="wood_room",
               ambience="room", start_frame=a*MS, end_frame=b*MS, start_ms=a, end_ms=b,
               radio_start_ms=a+1350, radio_end_ms=b+1350, music_mode="pulse",
               music_cue="none", before="none", after="none", during="none")
    row.update(attrs)
    return row


def crossing():
    room = line(1, 0, 7000, _turns=[dict(kind="doubt", at=5*SR)])
    texture = np.random.default_rng(109).normal(0, .016, 9*SR).astype(np.float32)
    street = line(2, 9000, 22000, scene=2, ambience="none", space="exterior_open",
                  _details=[("crowd", 12*SR, texture, 0, "near", "local")])
    return [room, street], [dict(text="İyi de, nasıl girmişti?"), dict(text="Kalabalık bir caddeye çıktım.")]


def plan(rows, lines):
    return cinema.plan(rows, lines, np.zeros(rows[-1]["end_frame"]), find_speech_valleys)


class CinemaTests(unittest.TestCase):
    def test_turn_reaches_clue_before_the_last_word_and_preserves_rests(self):
        rows = [line(1, 0, 6800, _turns=[dict(kind="clue", at=5*SR)])]
        original = deepcopy(rows)
        voice = np.full(7*SR, .12)
        voice[3700*MS:4030*MS] = 0
        moments = cinema.plan(rows, [dict(text="Sonra anladım. İçeriden kilitliydi.")],
                              voice, find_speech_valleys)
        moment, = moments
        self.assertAlmostEqual(moment.focus/MS, 4030, delta=2)
        bus = np.full((9*SR, 2), .04)
        bus[5700*MS:5900*MS] = 0.
        cinema.shape(bus, moments, lead=SR, music=True)
        self.assertLess(bus[5300*MS,0], .015)
        np.testing.assert_array_equal(bus[5700*MS:5900*MS], 0.)
        np.testing.assert_array_equal(bus[:3*SR], .04)
        np.testing.assert_array_equal(bus[7*SR:], .04)
        event, = cinema.markers(moments, SR)
        self.assertEqual(event["layers"], ["music"])
        self.assertEqual(event["focus_ms"], round(moment.focus/MS)+1000)
        self.assertEqual(rows, original)
        self.assertTrue(np.isfinite(bus).all())

    def test_silent_score_and_authored_cut_remain_silent(self):
        rows, lines = crossing()
        rows[0]["music_mode"] = "none"
        moments = plan(rows, lines)
        bus = np.full((8*SR,2), .1)
        cinema.shape(bus, moments, music=True)
        np.testing.assert_array_equal(bus, .1)
        cinema.shape(np.zeros(8*SR), moments)
        self.assertFalse(list(cinema.markers(moments, 0)))
        for key, value in [("music_cue","cut_to_silence"), ("music_cue","sting_reveal"),
                           ("boundary","tahmini"), ("_overlap",True), ("mode","inner"),
                           ("space","telephone"), ("action_frame","reported")]:
            pair = [dict(rows[0], **{key:value}), rows[1]]
            self.assertFalse(plan(pair, lines), key)
        rows.insert(0, line(1, 0, 100, music_cue="cut_to_silence"))
        self.assertFalse(plan(rows, [dict(text="Durdum.")]+lines))

    def test_tension_builds_then_recedes_without_touching_next_action(self):
        rows = [line(1, 0, 3000, mode="scene"),
                line(2, 4500, 7000, mode="scene", _holds=("waiting", 3*SR, 3550*MS))]
        moments = plan(rows, [dict(text="Açılmıyor."), dict(text="Kimse yok mu?")])
        room = np.full(7*SR, .002, dtype=np.float32)
        cinema.shape(room, moments)
        self.assertGreater(room[2410*MS], .003)
        self.assertLess(room[3*SR], .001)
        self.assertLess(np.max(abs(np.diff(room))), 1.e-5)
        np.testing.assert_array_equal(room[3550*MS:], np.float32(.002))
        self.assertEqual(moments[0].layers, ["ambience"])

    def test_bridge_keeps_question_clear_and_crowd_at_original_position(self):
        rows, lines = crossing()
        moments = plan(rows, lines)
        src = rows[1]["_details"][0][2].copy()
        bus = np.zeros((24*SR,2),np.float32)
        events = []
        cinema.bridge(bus, rows, moments, SR, events)
        event, = events
        self.assertEqual(event["focus_ms"],10000)
        self.assertGreaterEqual(event["start_ms"],8290)
        np.testing.assert_array_equal(bus[:8290*MS],0.)
        self.assertGreater(bus[9100*MS:9400*MS].std(),.001)
        self.assertLessEqual(abs(bus).max(),.0451)
        np.testing.assert_array_equal(bus[10550*MS:],0.)
        np.testing.assert_array_equal(src, rows[1]["_details"][0][2])
        self.assertEqual(rows[1]["_details"][0][1], 12*SR)
        card, = radio_quality.cinema_clips(rows, events, {})
        self.assertIn("Yeni mekâna geçiş", card)
        self.assertIn("00:10", card)

    def test_no_fabricated_transition(self):
        rows, lines = crossing()
        for change in (dict(_details=[]), dict(before="knock"), dict(action_frame="reported"),
                       dict(start_frame=7400*MS), dict(ambience="rain"), dict(space="wood_room"),
                       dict(scene=1), dict(_overlap=True), dict(music_cue="cut_to_silence")):
            pair = [rows[0], dict(rows[1], **change)]
            events = []
            bus = np.zeros((24*SR,2))
            cinema.bridge(bus, pair, plan(pair, lines), 0, events)
            self.assertFalse(events, change)
            self.assertFalse(np.any(bus))
        cinema.bridge(bus, rows[:1], plan(rows[:1], lines[:1]), 0, events)
        self.assertFalse(events)
        self.assertFalse(plan(rows, [dict(text="Kapı açıldı."), lines[1]]))

    def test_bed_only_and_not_a_new_performance(self):
        rows = [line(1, 0, 3600, mode="scene", acting=dict(stage="rise",emotion="fear"))]
        beats = plan(rows, [dict(text="Bizi takip ediyor!")])
        self.assertEqual(beats[0].kind, "anticipation")
        signal = np.full((4*SR, 2), .04, np.float32)
        result, _, events = score(signal, rows, "kapali", "Demo", 0, voice_mono=signal[:,0], moments=beats)
        np.testing.assert_array_equal(result, signal)
        self.assertFalse(events)

    def test_discovery_leaves_the_composed_response_alone(self):
        row = line(1, 0, 9000, _turns=[dict(kind="discovery", choice="deduction", at=6*SR)])
        beats = plan([row], [dict(text="Birden fark ettim. Beni takip ediyordu.")])
        bus = np.full((9*SR, 2), .06)
        cinema.shape(bus, beats, music=True)
        self.assertTrue(np.any(bus < .05))
        np.testing.assert_array_equal(bus[5930*MS:], .06)
