"""Walk, wait and answer in the same place. No network or recorded dialogue."""
from copy import deepcopy
import unittest

import numpy as np

import radio_contrast
import radio_distance as distance
import radio_foley
import radio_motion as motion
import radio_quality
import radio_soundscape
from radio_studio import SR, find_speech_valleys, score
from test_facing import line, play, stage
from test_perspective import active
from test_radio_actions import setup
from test_window import render


WALK = "Pencereye yürü. Yarı yolda dur. Sonra yürümeye devam et."
LOOK = " Son soruda başını Can'a çevir."


def script_for(cue=WALK+LOOK, reply="Sakin konuş.", **first):
    s = active(play(line("A", "Kimse yok. Peki ya şimdi?", direction=cue, **first),
                    line("B", "Emin misin?"), line("A", "Bak işte, boş.", direction=reply)))
    s["blocking_style"] = distance.BLOCKING_STYLE
    return s


def joint(s, edges=(), *, options=None, silence=True):
    lines = [t for sc in s["scenes"] for t in sc["lines"]]
    rows, _, audio = setup([t["text"] for t in lines], seconds=6, space="wood_room",
                           boundary="tahmini", group=1)
    audio[:] = .07
    if silence:
        audio[round(1.9*SR):round(2.2*SR)] = 0
    for i, (row, part) in enumerate(zip(rows, lines)):
        row.update(name=part["character"], mode="scene", action_frame="present", _dialogue_pause=i in edges)
        row.update((options or {}).get(i, {}))
    distance.stage(s, rows, audio, find_speech_valleys, distance.links(s))
    return rows


class BlockingTests(unittest.TestCase):
    def test_freezes_on_actual_pause_and_still_arrives(self):
        s = script_for()
        original = deepcopy(s)
        row, _, reply = stage(s, duration=6)
        self.assertEqual(s, original)
        m = row["motion"]
        a, b = m["rest"]
        self.assertAlmostEqual(a/SR, 2., delta=.025)
        self.assertLessEqual(m["end"], m["facing"]["start"])
        frames = np.arange(6*SR)
        for path in motion.curve(row, frames):
            self.assertEqual(np.ptp(path[a:b+1]), 0.)
            self.assertLess(np.abs(np.diff(path)).max(), .0001)
        x, depth, _ = motion.curve(row, frames)
        self.assertTrue(np.all(np.diff(x) >= 0.))
        self.assertLess(depth[0], depth[a])
        self.assertLess(depth[b], depth[-1])
        self.assertEqual(reply["motion"]["origin"], m["target"])

    def test_shoes_stop_and_start_on_same_frames_and_do_not_loop(self):
        rows = stage(script_for(), duration=6)
        r = rows[0]
        m = r["motion"]
        a, b = (v-m["start"] for v in m["rest"])
        for surface in ("wood", "stone", "carpet", "path"):
            r["_walk"] = surface
            steps, _ = radio_foley.actor_steps(r, "prova", m["end"]-m["start"])
            self.assertGreater(np.max(abs(steps[:a])), .01)
            self.assertGreater(np.max(abs(steps[b:])), .01)
            self.assertFalse(np.any(steps[a:b]))
        _, _, events = score(np.zeros((18*SR, 2), np.float32), rows, "kapali", "prova", 0,
                             voice_mono=np.zeros(18*SR, np.float32))
        step, = [e for e in events if e["when"] == "during"]
        self.assertEqual(step["end_ms"], motion.event(r, 0)["end_ms"])

    def test_exterior_holds_too(self):
        s = script_for()
        s.update(window_style=radio_soundscape.WINDOW_STYLE, environment_style=radio_soundscape.ENVIRONMENT_STYLE)
        s["scenes"][0].update(ambience="rain", space="wood_room")
        rows = joint(s, (1, 2))
        a, b = rows[0]["motion"]["rest"]
        bed, changes, _ = render((s, rows, [("rain", 18*SR)]))
        self.assertEqual(changes[0]["state"], "near")
        self.assertEqual(np.ptp(bed[a:b]), 0.)
        self.assertLess(bed[0], bed[a])
        self.assertLess(bed[b], bed[-1])

    def test_written_bed_yields_to_the_stop_but_manual_or_counted_steps_win(self):
        for cue, expected in (("steps_wood", "wood"), ("steps_corridor", "stone")):
            row = joint(script_for(), (1, 2), options={0: dict(during=cue)})[0]
            self.assertEqual(row["_walk"], expected)
            self.assertTrue(row["_stride"])
            self.assertIn("rest", row["motion"])
        for lock in (dict(_directed_cues=["during"]), dict(_counted=(3, SR)), dict(_omit_steps=True)):
            row = joint(script_for(), (1, 2), options={0: dict(during="steps_wood", **lock)})[0]
            self.assertNotIn("rest", row["motion"])
            self.assertNotIn("_walk", row)

    def test_wood_settles_on_the_breath_and_leaves_consonants_clear(self):
        r = stage(script_for(), duration=6)[0]
        m = r["motion"]
        take, floor = radio_foley.actor_steps(r, "oda", m["end"]-m["start"])
        self.assertEqual(floor, "wood")
        self.assertTrue(np.isfinite(take).all())
        self.assertLessEqual(np.max(abs(take)), .121)
        a = m["rest"][0]-m["start"]
        self.assertGreater(np.max(abs(take[a-round(.10*SR):a])), .02)
        self.assertEqual(take[a-1], 0.)
        np.testing.assert_array_equal(take, radio_foley.actor_steps(r, "oda", len(take))[0])

    def test_only_explicit_stops_with_enough_time(self):
        for cue in ("Pencereye yürü.", "Pencereye yürü. Yarı yolda dur.",
                    "Pencereye yürü. Yarı yolda durma. Sonra tekrar yürü.",
                    "Yarı yolda durup yürüyormuş gibi konuş.", "Arkanı dön. Öyle kal."):
            with self.subTest(cue=cue):
                self.assertNotIn("rest", stage(script_for(cue), duration=6)[0].get("motion", {}))
        self.assertNotIn("rest", stage(script_for(), duration=2)[0]["motion"])
        self.assertNotIn("rest", joint(script_for(), (1, 2), silence=False)[0]["motion"])
        self.assertNotIn("rest", stage(script_for(WALK, movement="leave_room"), duration=6)[0]["motion"])

    def test_estimated_turns_require_measured_seams(self):
        s = script_for()
        rows = joint(s, (1, 2))
        self.assertIn("rest", rows[0]["motion"])
        self.assertEqual(rows[0]["boundary"], "tahmini")
        self.assertTrue(rows[0]["motion"]["verified_edges"])
        self.assertEqual(rows[2]["motion"]["head_from"]["line"], 1)
        for options in ({0: dict(reply_alignment="uncertain")}, {0: dict(_directed_motion=True)},
                        {0: dict(_overlap=True)}, {0: dict(action_frame="reported")},
                        {0: dict(space="telephone")}, {0: dict(_hearing=True)}):
            self.assertNotIn("rest", joint(s, (1, 2), options=options)[0].get("motion", {}))
        self.assertNotIn("rest", joint(s, (2,))[0].get("motion", {}))
        self.assertNotIn("head_from", joint(s, (1,))[2].get("motion", {}))

    def test_voice_turn_survives_reply_without_dragging_the_body(self):
        for cue in (WALK+LOOK, "Arkanı dön. Öyle kal.", "Başını pencereye çevir. Öyle kal."):
            with self.subTest(cue=cue):
                a, other, b = stage(script_for(cue), duration=6)
                self.assertNotIn("head_from", other.get("motion", {}))
                last = motion.voice_curve(a, np.array([6*SR-1]))
                first = motion.voice_curve(b, np.array([0]))
                np.testing.assert_allclose(first, last)
                n = np.arange(6*SR)
                body = motion.curve(b, n)
                for track in body:
                    self.assertEqual(np.ptp(track), 0.)
                for track, mark in zip(motion.voice_curve(b, n), body):
                    self.assertAlmostEqual(track[-1], mark[-1])
                    self.assertLess(np.abs(np.diff(track)).max(), .0002)
                self.assertEqual(b["during"], "none")
                self.assertFalse(radio_contrast._eligible(b))

    def test_no_carry_after_a_glance_cut_long_gap_or_another_room(self):
        for cue in ("Bir an pencereye bak.", "Yere eğil.", "Pencereye yürü. Bir an başını Can'a çevir."):
            self.assertNotIn("head_from", stage(script_for(cue), duration=6)[2].get("motion", {}))
        self.assertNotIn("head_from", stage(script_for(), duration=10)[2]["motion"])
        for change in (dict(scene=2), dict(space="stone_corridor"), dict(_directed_motion=True)):
            self.assertNotIn("head_from", joint(script_for(), (1, 2), options={2: change})[2].get("motion", {}))
        for cue in ("Koridora çık.", "Kapıya yürü."):
            self.assertNotIn("head_from", stage(script_for(reply=cue), duration=6)[2].get("motion", {}))

    def test_review_clock_and_escaping(self):
        rows = stage(script_for(), duration=6)
        for row in rows:
            row.update(radio_start_ms=row["start_ms"]+1000, radio_end_ms=row["end_ms"]+1000)
        a, b = [motion.event(r, SR) for r in rows if "motion" in r]
        self.assertEqual(a["rest"]["start_ms"], round(1000*(rows[0]["motion"]["rest"][0]+SR)/SR))
        self.assertGreater(b["head_from"]["end_ms"], 13000)
        b["head_from"]["toward"] = "<Can>"
        report = "".join(radio_quality.movement_clips(rows, [a, b]))
        self.assertIn("ms duruyor", report)
        self.assertIn("replikten süren dönüş", report)
        self.assertIn("&lt;Can&gt;", report)
        self.assertNotIn("<Can>", report)

    def test_legacy_script_does_not_gain_new_marks(self):
        s = script_for(movement="to_window")
        del s["blocking_style"]
        a, _, b = stage(s, duration=6)
        self.assertNotIn("rest", a["motion"])
        self.assertNotIn("head_from", b["motion"])
        self.assertNotIn("verified_edges", joint(s, (1, 2))[0]["motion"])
