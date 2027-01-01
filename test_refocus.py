"""A short turn toward an actual sound, followed by the same actor's thought."""
from unittest import TestCase

import numpy as np

import radio_score
import radio_startle as sound
import radio_sound_memory as memory
from radio_rhythm import SR, MS
from test_address import record
from test_attention import recording, example
from test_knowledge import line
from test_startle import arrange, score


def rehearsal(cue="train", *, bed="station", partner=True, **changes):
    script, rows, turns, base = recording(cue)
    script.update(refocus_style=sound.REFOCUS_STYLE, sound_memory_style=memory.STYLE)
    scene = script["scenes"][0]
    scene["ambience"] = bed
    turns[0].update(changes)
    if partner:
        scene["lines"].append(line("B", "Peki."))
    sound.prepare(script)
    return script, rows, turns, base


class ReturnToPartner(TestCase):
    def test_effect_uses_one_verified_pause_and_turns_back_in_time(self):
        for cue in sound.BACKGROUND:
            with self.subTest(cue=cue):
                script, rows, turns, base = rehearsal(cue)
                a, b = record(script)
                self.assertEqual(a["text"], turns[0]["text"])
                self.assertIn("«bıraktım» bitince", a["direction"])
                self.assertIn("Karşındakine dön", a["direction"])
                self.assertLessEqual(len(a["direction"]), 250)
                self.assertNotIn("kulak ver", b["direction"])
                self.assertNotIn("sound_reply", b)
                dry, _, gaps = arrange(script, rows, turns, base)
                self.assertEqual([g.response for g in gaps], ["sound_pause"])
                np.testing.assert_array_equal(dry[dry != 0], base[base != 0])
                row = rows[0]
                at, resume = row["_attention"]
                self.assertEqual(at, 2155*MS)
                self.assertEqual(resume, row["_word_frames"][3][0])
                self.assertLessEqual(resume-2300*MS, 560*MS)
                pan, gain = sound.turn(row, np.array([0, resume, resume+400*MS]), -.16)
                self.assertGreater(pan[1], pan[0])
                self.assertEqual(pan[2], pan[0])
                self.assertEqual(gain[2], 1.)
                mix, offset, events = score(dry, rows, "kapali", "Peron", 0, voice_mono=dry[:, 0])
                sound.stamp(rows, offset)
                evt, = [e for e in events if e.get("cue") == cue]
                self.assertEqual(evt["start_ms"], row["reaction"]["sound_ms"])
                self.assertEqual(row["reaction"]["resume_ms"], round(resume/MS))
                self.assertEqual(evt["aligned"], "action")
                np.testing.assert_array_equal(mix[:at], dry[:at])
                self.assertGreater(np.std((mix-dry)[at:resume]), .0002)
                self.assertIn("karşısındakine", sound.label(row["reaction"]))

    def test_no_effect_if_there_is_no_safe_return(self):
        for changes in (dict(partner=False), dict(bed="room"), dict(action_frame="reported"),
                        dict(perspective="inner"), dict(space="telephone"), dict(attention_after="yanlış"),
                        dict(sound_reaction="none"), dict(direction="Sese aldırmadan sürdür."),
                        dict(cue="bell", direction="Zile basarak konuş.")):
            with self.subTest(change=changes):
                script, rows, turns, pcm = rehearsal(**changes)
                self.assertNotIn("sound_beat", turns[0])
                sound.mark(script, rows, turns)
                self.assertEqual(rows[0]["attention_skipped"], rows[0]["during"])
                self.assertNotIn("_sound_beat", rows[0])
        for problem in ("missing", "overlap", "wet"):
            script, rows, turns, pcm = rehearsal()
            if problem == "overlap":
                rows[0]["_overlap"] = True
            if problem == "missing":
                pcm[2100*MS:2300*MS] = .1
            sound.mark(script, rows, turns, dry=problem != "wet")
            self.assertFalse(list(sound.plan(rows, turns, pcm, [])))
            sound.place(rows, lambda t:t)
            _, _, events = score(pcm, rows, "kapali", "Peron", 0, voice_mono=pcm[:, 0])
            self.assertFalse(any(e.get("cue") == "train" for e in events))

    def test_ordinary_background_and_legacy_turns_are_untouched(self):
        script, rows, turns, _ = rehearsal(attention_after=None)
        sound.mark(script, rows, turns)
        self.assertNotIn("attention_skipped", rows[0])
        self.assertNotIn("sound_beat", turns[0])
        script, rows, turns, _ = rehearsal()
        script.pop("refocus_style")
        sound.prepare(script)
        self.assertNotIn("sound_beat", turns[0])

    def test_repeat_is_recognized_by_the_same_actor(self):
        script, _, _, _ = rehearsal("bell", sound_reaction="natural")
        other = example(during="bell", sound_reaction="natural")
        script["scenes"][0]["lines"].append(other)
        sound.prepare(script)
        self.assertEqual(other["sound_beat"]["repeat"]["count"], 2)
        self.assertNotIn("Karşındakine dön", sound.instruction(other, script))

    def test_rail_clip_is_loaded_with_room_for_fades(self):
        path = radio_score._find_sfx_path("train")
        self.assertEqual(path.name, "train.flac")
        clip = radio_score.load_sfx_sample("train")
        self.assertGreater(len(clip), 5*SR)
        self.assertAlmostEqual(abs(clip).max(), .045, places=5)
        self.assertAlmostEqual(clip[-1], 0.)
