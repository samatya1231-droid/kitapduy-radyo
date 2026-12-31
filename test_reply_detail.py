"""Offline checks for the first phrase and the return to the actor's own delivery."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import radio_listener
import radio_quality
import radio_reply_detail as detail
import radio_reply_mix
import radio_rhythm
import radio_smile
import scene_rehearsal
import test_surprise_intake


def audition():
    return scene_rehearsal.prepare("perde-acilmadan")


def studio_rows(script):
    lines = script["scenes"][0]["lines"]
    rows = [dict(line=i, scene=1, name=line["character"], mode="scene", space="wood_room",
                 radio_start_ms=3000*i, radio_end_ms=3000*i+2500)
            for i, line in enumerate(lines, 1)]
    radio_smile.mark(script, rows, lines)
    detail.mark(script, rows)
    return rows


class ReplyDetail(unittest.TestCase):
    def test_one_shared_take_no_added_words_one_intention_per_reply(self):
        s, scenes = audition()
        take, = scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns],
                         [t["text"] for t in scene_rehearsal._before_curtain()["scenes"][0]["lines"]])
        self.assertEqual([t.get("_reply_detail", {}).get("kind") for t in turns],
                         [None, "take_in", None, "held", None, "quick"])
        for i, head, old in [(1, "Yok", radio_listener.CUES["take_in"]),
                             (3, "Ederse", radio_smile.CUES["held"]),
                             (5, "Annem mi", radio_listener.INTAKES["quick"])]:
            cue = turns[i]["direction"]
            self.assertEqual(cue.count("«"+head+"»"), 1)
            self.assertNotIn(old, cue)
            self.assertIn("Ses rengini koru.", cue)
            self.assertLessEqual(len(cue), 250)
        resumed = pilot.recording_scenes(s, s["recording"]["model"])
        self.assertEqual(scenes[0]["lines"], resumed[0]["lines"])

    def test_respects_actor_and_other_works(self):
        for surprise, form in [("temkinli", "careful"), ("soğukkanlı", None)]:
            story = scene_rehearsal._before_curtain()
            story["cast"]["A"]["speech"] = {"pace": "ölçülü", "surprise": surprise}
            with patch.dict(scene_rehearsal.SCENES, {"other": lambda: story}):
                s, _ = scene_rehearsal.prepare("other")
            notes = s["scenes"][0]["reply_details"]
            self.assertEqual(notes["4"]["kind"], "reserved")
            self.assertEqual(notes.get("6", {}).get("kind"), form)
        s, _ = scene_rehearsal.prepare("mektup")
        self.assertEqual(s["scenes"][0]["reply_details"]["6"], {"kind": "light", "head": "Babamdan mı"})
        s, _ = scene_rehearsal.prepare("konser-kuyrugu")
        self.assertNotIn("reply_details", s["scenes"][0])

    def test_old_scripts_and_weak_or_conflicting_anchors_keep_their_delivery(self):
        s, _ = audition()
        old = deepcopy(s)
        del old["reply_detail_style"]
        takes = pilot.recording_scenes(old, s["recording"]["model"])[0]["lines"]
        self.assertFalse(any(t.get("_reply_detail") for t in takes[0]["turns"]))
        self.assertIn(radio_listener.INTAKES["quick"], takes[0]["turns"][-1]["direction"])
        scene = s["scenes"][0]
        for change in [dict(text="Annem mi?"), dict(text="Hâlâ burada olduğunu bilmiyordum."),
                       dict(text="Peki, peki öyle olsun."), dict(text="Dr. Efe bizi bekliyor."),
                       dict(action_frame="reported"), dict(perspective="inner"), dict(listener_beat="catch"),
                       dict(space="telephone"), dict(pause_ms=-60), dict(focus_word="yolu")]:
            candidate, lines = deepcopy(takes), deepcopy(scene["lines"])
            lines[-1].update(change)
            detail.direct(candidate, scene, s, lines)
            self.assertEqual(takes[0]["turns"][-1], candidate[0]["turns"][-1], change)
        turns = deepcopy(takes)
        turns[0]["turns"][-1]["direction"] = "x"*250
        detail.direct(turns, scene, s, scene["lines"])
        self.assertNotIn("_reply_detail", turns[0]["turns"][-1])

    def test_studio_preserves_actor_breath_and_marks_only_verified_word_times(self):
        s, _ = audition()
        rows = studio_rows(s)
        self.assertEqual([r["line"] for r in rows if r.get("_keep_air")], [2, 4, 6])
        row = rows[-1]
        row["_clock"] = [(0, 0, 17*24000, 17*24000+1, "speech")]*3
        detail.stamp(rows, 1500)
        self.assertNotIn("resume_word_ms", row["reply_detail"])
        row["_clock"][-1] = (0, 0, 17*24000, 17*24000+2000, "word")
        detail.stamp(rows, 1500)
        self.assertEqual(row["reply_detail"]["resume_word_ms"], 18500)
        html = "".join(radio_quality.reply_detail_clips(rows))
        self.assertEqual(html.count("Önceki sözle dinle"), 3)
        self.assertEqual(html.count("Geçişi tekrar dinle"), 1)
        handoff, audio, dry = test_surprise_intake.IntakeFoleyTests.handoff(form="quick")
        handoff[-1]["reply_detail"] = row["reply_detail"]
        original = audio.copy()
        radio_reply_mix.mix_intakes(audio, handoff, dry, radio_rhythm.quiet_at)
        np.testing.assert_array_equal(original, audio)

    def test_no_stale_review_marker_after_changes(self):
        s, _ = audition()
        scene = s["scenes"][0]
        scene["lines"][-1]["intake"]["directed"] = False
        scene["lines"][1]["text"] = "Başka bir replik."
        scene["reply_details"]["4"]["head"] = "<script>"
        self.assertFalse(any(row.get("reply_detail") for row in studio_rows(s)))
