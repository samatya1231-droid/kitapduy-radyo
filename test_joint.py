"""Shared recordings remain intact. Check the estimated boundaries and the final MP3."""
import json
import unittest
from copy import deepcopy

import numpy as np

import radio_alignment
import radio_joint
from radio_final import FinalCheck
from radio_quality import final_clips
from test_final import MS, row, stereo, tone


def dialogue(seams=(1000,), gaps=((800, 1200),), length=2000):
    dry = tone(length=(length+999)//1000)[:length*MS]
    dry[:100*MS] = dry[-100*MS:] = 0
    for a, b in gaps:
        dry[a*MS:b*MS] = 0
    rows, lines = [], []
    for i, (a, b) in enumerate(zip((0, *seams), (*seams, length))):
        name = ("Gül", "Güneş")[i % 2]
        rows.append(row(i+1, group=7, name=name, scene=2, boundary="tahmini",
                        start_frame=a*MS, end_frame=b*MS))
        lines.append({"text": "Merhaba.", "character": name, "pause_ms": 200})
    return dry, rows, lines


def scan(dry, rows, lines, *, mix=None, offset=257):
    check = FinalCheck(lines)
    check.dialogue(stereo(dry), rows, dry)
    mp3 = np.pad(stereo(dry if mix is None else mix), ((offset*MS, 0), (0, 0)))
    return check, check.finish(mp3, rows, offset, dry)


class SharedWordPauses(unittest.TestCase):
    def test_word_clock_keeps_a_hesitation_with_its_own_speaker(self):
        import radio_studio as studio
        import radio_soundscape
        dry, _, _ = dialogue((1000, 2800), ((820, 1200), (1620, 1980), (2600, 3000)), 4000)
        lines = [dict(text="Geliyorsun.", character="Defne", speaker="A"),
                 dict(text="Ben mi?", character="Tuna", speaker="B"),
                 dict(text="Evet.", character="Defne", speaker="A")]
        script = dict(scenes=[dict(lines=lines)], location_style=radio_soundscape.LOCATION_STYLE)
        marks = [[a*MS, b*MS] for a,b in [(90,850), (1160,1600), (1990,2580), (2940,3940)]]
        take = dict(start=0, end=len(dry), bounds=[], count=3, scene=1, word_frames=marks)
        meta = dict(takes=[take], sample_rate=1000*MS)
        original = dry.copy()
        legacy = studio.timeline(dict(script, location_style=None), meta, dry)
        self.assertGreater(legacy[1]["start_ms"], 1200)
        rows = studio.timeline(script, meta, dry)
        self.assertTrue(850 < rows[1]["start_ms"] < 1160)
        self.assertTrue(2600 < rows[2]["start_ms"] < 2940)
        radio_alignment.prepare(rows, lines, dry)
        self.assertEqual([len(r["_clock"]) for r in rows], [1, 2, 1])
        self.assertTrue(all(r["boundary"] == "tahmini" for r in rows))
        np.testing.assert_array_equal(dry, original)
        take["bounds"] = [[0,900*MS],[1100*MS,2650*MS],[2900*MS,len(dry)]]
        self.assertEqual([r["start_ms"] for r in studio.timeline(script, meta, dry)], [0,1100,2900])

    def test_no_reassignment_on_ambiguity_missing_speech_or_overlap(self):
        dry, _, lines = dialogue(gaps=((720, 1020), (1380, 1620)))
        marks = [[[150*MS, 675*MS]], [[1060*MS, 1330*MS]]]
        self.assertTrue(radio_joint.word_pauses(dry, lines, marks))
        for other in ([[1640*MS, 1870*MS]], [[780*MS, 920*MS]], None):
            self.assertIsNone(radio_joint.word_pauses(dry, lines, [marks[0], other]))
        lines[0]["pause_ms"] = -30
        self.assertIsNone(radio_joint.word_pauses(dry, lines, marks))


class ReplyAfterRestart(unittest.TestCase):
    def test_do_not_assign_the_second_half_to_the_listener(self):
        import radio_studio
        import scene_rehearsal
        s, _ = scene_rehearsal.prepare("cay")
        dry = tone(length=13)
        for a, b in [(1300, 2020), (2630, 3690), (4730, 5460), (6980, 7690),
                     (8810, 9690), (10330, 10670), (11300, 11880)]:
            dry[a*MS:b*MS] = 0
        # The restart has digital silence, the real handoff faint room noise.
        dry[8810*MS:9690*MS] = .003*tone()[:880*MS]
        take = dict(start=250*MS, end=12710*MS, count=6, scene=1, bounds=[])
        meta = dict(takes=[take], sample_rate=1000*MS)
        original = dry.copy()
        old = dict(s, unsaid_style=None)
        legacy = radio_studio.timeline(old, meta, dry)
        self.assertLess(legacy[4]["start_ms"], 8000)
        self.assertNotIn("reply_alignment", legacy[4])
        rows = radio_studio.timeline(s, meta, dry)
        self.assertEqual(rows[4]["reply_alignment"], "speech")
        self.assertEqual(rows[4]["boundary"], "tahmini")
        self.assertEqual(rows[3]["end_frame"], rows[4]["start_frame"])
        self.assertTrue(8810 < rows[4]["start_ms"] < 9690)
        self.assertEqual(rows[:3]+rows[5:], legacy[:3]+legacy[5:])
        self.assertNotIn("_word_frames", rows[3])
        np.testing.assert_array_equal(dry, original)
        take["word_frames"] = [[0, 500]]
        self.assertEqual(radio_studio.timeline(s, meta, dry)[4]["reply_alignment"], "uncertain")
        take["bounds"] = [[(500+i*2000)*MS, (1800+i*2000)*MS] for i in range(6)]
        self.assertEqual(radio_studio.timeline(s, meta, dry), radio_studio.timeline(old, meta, dry))

    def test_ambiguous_pauses_require_complete_word_times(self):
        dry, _, lines = dialogue(gaps=((760, 1020), (1140, 1360)))
        self.assertIsNone(radio_joint.reply_seam(dry, lines, [None, None], 0))
        marks = [[[200*MS, 1240*MS]], [[1480*MS, 1950*MS]]]
        self.assertIsNone(radio_joint.reply_seam(dry, lines, [marks[0], None], -100*MS))
        self.assertEqual(radio_joint.reply_seam(dry, lines, marks, -100*MS), (1260*MS, "word"))
        self.assertIsNone(radio_joint.reply_seam(dry, lines, marks, 1000*MS))


class JointTests(unittest.TestCase):
    def test_long_pause_shifted_marker_real_edges_and_no_audio_or_timeline_writes(self):
        dry, rows, lines = dialogue((805,), ((800, 1880),), 2680)
        rows[1]["name"] = lines[1]["character"] = "<Güneş>"
        before = deepcopy(rows)
        original = dry.copy()
        check, report = scan(dry, rows, lines)
        self.assertEqual(rows, before)
        self.assertEqual(report["edges_checked"], 2)
        joint = report["joint_turns"]
        self.assertEqual((joint["matched"], joint["skipped"]), (2, 0))
        self.assertEqual(joint["transitions"], [
            {"line": 1, "reply": 2, "end_ms": 1057, "onset_ms": 2137, "method": "speech"}])
        self.assertEqual(report["endings"][0]["reply_gap_ms"], 1080)
        self.assertFalse(report["findings"])
        self.assertEqual(report["compared_lines"], 0)
        for kind in ("effects", "music"):
            bus = 4*stereo(dry)
            check.protect_edges(bus, kind)
            np.testing.assert_array_equal(bus, 4*stereo(original))
        np.testing.assert_array_equal(dry, original)
        self.assertFalse(any(r.protect for r in [*check.openings.values(), *check.endings.values()]))
        panel = final_clips(rows, {"final_check": report, "master": {"LUFS": -16, "dBTP": -1}}, {})
        self.assertIn("Gül → 2. &lt;Güneş&gt; · 1080 ms", panel)
        self.assertIn('data-start="0" data-end="2937"', panel)
        self.assertNotIn("<Güneş>", panel)
        self.assertNotIn("Merhaba", json.dumps(report))

    def test_mixer_masks_last_sound_in_shared_take(self):
        dry, rows, lines = dialogue()
        mix = dry.copy()
        mix[730*MS:800*MS] = tone(1550)[:70*MS]
        _, report = scan(dry, rows, lines, mix=mix)
        self.assertEqual(report["joint_turns"]["matched"], 1)
        self.assertEqual(report["joint_turns"]["checked"], 2)
        self.assertTrue(report["joint_turns"]["transitions"][0]["review"])
        self.assertIn({"kind": "end_competition", "line": 1, "at_ms": 1057}, report["findings"])

    def test_dont_use_every_pause_or_largest_pause_as_speaker_change(self):
        dry, rows, lines = dialogue((1520, 2510), ((410, 980), (1300, 1600), (2300, 2600)), 3400)
        _, report = scan(dry, rows, lines)
        joint = report["joint_turns"]
        self.assertEqual(joint["matched"], 3)
        self.assertEqual([(p["end_ms"], p["onset_ms"]) for p in joint["transitions"]],
                         [(1557, 1857), (2557, 2857)])
        panel = final_clips(rows, {"final_check": report, "master": {"LUFS": -16, "dBTP": -1}}, {})
        self.assertIn("Geçişleri sırayla dinle", panel)
        lines[0]["text"] = "Çok uzun bir cümlenin içinde hiç beklenmeyen bir sessizlik."
        self.assertFalse(radio_joint.measure(rows, lines, dry))

    def test_silence_overlap_corrupt_or_unrelated_script_do_not_unlock_a_take(self):
        for changes in ({"_overlap": True}, {"scene": 1}, {"name": "Güneş"}, {"mode": "inner"},
                        {"group": 8}, {"end_frame": 999*MS}, {"boundary": "tek"}, {"line": 3}):
            dry, rows, lines = dialogue()
            rows[0].update(changes)
            self.assertFalse(radio_joint.measure(rows, lines, dry), changes)
        for change in ({"character": "Leyla"}, {"text": "123"}, {"pause_ms": -100}):
            dry, rows, lines = dialogue()
            lines[0].update(change)
            self.assertFalse(radio_joint.measure(rows, lines, dry), change)
        self.assertFalse(radio_joint.measure(rows, [], dry))
        self.assertFalse(radio_joint.measure(rows, dialogue()[2], 0*dry))

    def test_skip_close_competing_pauses_or_spoken_seam_or_noise(self):
        for gaps in ((), ((800, 900),), ((600, 850),), ((760, 1020), (1140, 1360))):
            dry, rows, lines = dialogue(gaps=gaps)
            _, report = scan(dry, rows, lines)
            self.assertEqual(report["joint_turns"]["skipped"], 2, gaps)
            self.assertFalse(report["onsets"] or report["endings"])
        dry, rows, lines = dialogue()
        dry[800*MS:1200*MS] = tone()[:400*MS]*.033
        self.assertFalse(radio_joint.measure(rows, lines, dry))

    def test_only_complete_word_timing_permits_short_clean_gap(self):
        dry, rows, lines = dialogue(gaps=((950, 1050),))
        self.assertFalse(radio_joint.measure(rows, lines, dry))
        for r in rows:
            r["_word_frames"] = [[100*MS, 920*MS]]
        radio_alignment.prepare(rows, lines, dry)
        _, report = scan(dry, rows, lines)
        self.assertEqual(report["joint_turns"]["transitions"][0]["method"], "word")
        self.assertEqual(report["endings"][0]["reply_gap_ms"], 100)
        self.assertIn("early_reply", [h["kind"] for h in report["findings"]])

    def test_one_bad_clock_or_missing_seam_never_falls_back_to_proportions(self):
        dry, rows, lines = dialogue()
        rows[0]["_clock"] = [(0, 7, 100*MS, 800*MS, "word")]
        for clock in ([], [(0, 7, 1200*MS, 1900*MS, "speech")], [(0, 7, 900*MS, 1300*MS, "word")]):
            rows[1]["_clock"] = clock
            self.assertFalse(radio_joint.measure(rows, lines, dry))
        dry, rows, lines = dialogue((1000, 2000), ((800, 1200),), 3000)
        self.assertFalse(radio_joint.measure(rows, lines, dry))

    def test_no_edge_credit_for_unmeasurable_leading_air(self):
        dry, rows, lines = dialogue((1450,), ((1250, 1650),), 2450)
        dry[:550*MS] = 0
        _, report = scan(dry, rows, lines)
        self.assertEqual(report["joint_turns"]["skipped"], 1)
        self.assertEqual(report["edges_checked"], 1)
        self.assertFalse(report["joint_turns"]["transitions"])
