import unittest
from unittest.mock import patch

import numpy as np

import radio_startle as sound
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from radio_studio import score, timeline
from test_knowledge import line, play
from test_radio_actions import setup
from test_startle import arrange


def prepare(t):
    script = play([t])
    script.update(reaction_style=sound.STYLE, attention_style=sound.ATTENTION_STYLE)
    sound.prepare(script)
    return script


def example(**fields):
    return line("A", "Dinle, zarfı bıraktım. Çıkarken alırsın.", **{
        "during": "knock", "attention_after": "bıraktım", "sound_reaction": "listen", **fields})


def recording(cue="knock"):
    t = example(during=cue)
    rows, _, audio = setup([t["text"]], seconds=4, group=1, boundary="tahmini", name="Deniz", space="wood_room")
    audio[:] = .10
    audio[500*MS:1150*MS] = 0
    audio[2100*MS:2300*MS] = 0
    marks = [[0, 500], [1150, 1600], [1600, 2100], [2300, 3100], [3100, 4000]]
    rows[0].update(during=cue, _word_frames=[[s*MS, e*MS] for s, e in marks])
    return prepare(t), rows, [t], np.column_stack((audio, audio))


class Attention(unittest.TestCase):
    def test_one_performance_and_no_spoken_stage_notes(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("zarf")
        group, = scenes[0]["lines"]
        self.assertEqual([l["text"] for l in group["turns"]], [l["text"] for l in scene._envelope()["scenes"][0]["lines"]])
        self.assertEqual(script["attention_style"], sound.ATTENTION_STYLE)
        self.assertEqual(sum(t.get("during") == "knock" for t in group["turns"]), 1)
        turn = group["turns"][2]
        self.assertIn("«bıraktım» bitince bir an dinle", turn["direction"])
        self.assertIn("Ses rengini koru", turn["direction"])
        self.assertLessEqual(len(turn["direction"]), 250)
        self.assertEqual(turn["sound_beat"]["cut"], 4)

    def test_safe_unique_break_and_turkish_case(self):
        t = example(attention_after="BIRAKTIM")
        s = prepare(t)
        self.assertEqual(t["sound_beat"]["cut"], 3)
        sound.prepare(s)
        self.assertIn("«bıraktım»", sound.instruction(t, s))
        t.pop("attention_after")
        t["text"] = "Zarf çekmecede… Sabah alırsın."
        sound.prepare(s)
        self.assertEqual(t["sound_beat"]["cut"], 2)
        t["text"] = "Ada'nın annesi geldi. Biraz oturalım."
        sound.prepare(s)
        self.assertEqual(t["sound_beat"]["cut"], 4)

    def test_no_unearned_or_ambiguous_reaction(self):
        for change in ({"attention_after": "zarfı"}, {"attention_after": None}, {"attention_after": "Bıraktım. Kes!"},
                       {"attention_after": []}, {"text": "Bıraktım. Bıraktım. Alırsın."},
                       {"text": "Dr. Eren gelecek.", "attention_after": "Dr"},
                       {"text": "“Zarfı bıraktım. Gel.” dedi."}, {"action_frame": "reported"},
                       {"movement": "face_door"}, {"sound_reaction": "none"}, {"space": "telephone"},
                       {"during": "none"}, {"perspective": "inner"}, {"direction": "Sese aldırmadan konuş."}):
            with self.subTest(change=change):
                t = example()
                t.update(change)
                prepare(t)
                self.assertNotIn("sound_beat", t)

    def test_exact_break_wins_over_longest_and_one_hit_in_mix(self):
        for cue in sound.NAMES:
            with self.subTest(cue=cue):
                args = recording(cue)
                row = args[1][0]
                base, meta, gaps = arrange(*args)
                self.assertEqual([g.response for g in gaps], ["sound_pause"])
                self.assertTrue(np.array_equal(args[3][:2100*MS], base[:2100*MS]))
                self.assertTrue(np.array_equal(base[base != 0], args[3][args[3] != 0]))
                self.assertEqual(row["end_frame"], meta["takes"][0]["end"])
                at, resume = row["_attention"]
                self.assertEqual(at, 2155*MS)
                self.assertEqual(resume, row["_word_frames"][3][0])
                _, offset, events = score(base, args[1], "kapali", "zarf", -9, voice_mono=base[:, 0])
                sound.stamp(args[1], offset)
                self.assertEqual([e["start_ms"] for e in events if e.get("cue") == cue], [offset+2155])
                self.assertIn("Sözüne dönüyor", sound.label(row["reaction"]))
                pan, gain = sound.turn(row, np.array([at, resume, resume+SR]), 0.)
                self.assertEqual((pan[0], pan[-1], gain[0], gain[-1]), (0., 0., 1., 1.))
                self.assertLess(gain[1], 1.)
                self.assertGreater(gain[1], .9)

    def test_no_fallback_effect_at_an_unrelated_pause(self):
        for case in ("no marks", "breath", "wrong word", "overlap", "moved", "no pause", "blocked"):
            with self.subTest(case=case):
                args = recording()
                row = args[1][0]
                if case == "no marks":
                    row.pop("_word_frames")
                elif case == "breath":
                    args[3][2100*MS:2300*MS, 1] = .01
                elif case == "wrong word":
                    row["_word_frames"][2][1] = 2250*MS
                elif case == "overlap":
                    row["_overlap"] = True
                elif case == "moved":
                    args[2][0]["attention_after"] = "Dinle"
                elif case == "no pause":
                    args[3][2100*MS:2300*MS] = .1
                else:
                    row["_intentional"] = True
                base, _, gaps = arrange(*args)
                self.assertFalse(gaps)
                self.assertNotIn("_attention", row)
                self.assertEqual(row["attention_skipped"], "knock")
                _, _, events = score(base, args[1], "kapali", "zarf", -9, voice_mono=base[:, 0])
                self.assertFalse(any(e.get("cue") == "knock" for e in events))

    def test_joint_turn_keeps_first_word_with_its_speaker(self):
        script, _, _, base = recording()
        script["scenes"][0]["lines"].insert(0, line("B", "Peki."))
        marks = [[0, 600], [1000, 1500], [2150, 2600], [2600, 3100], [3300, 4100], [4100, 5000]]
        meta = {"sample_rate": SR, "takes": [{"count": 2, "start": 0, "end": 5*SR, "bounds": [],
                "scene": 1, "word_frames": [[a*MS, b*MS] for a, b in marks]}]}
        voice = np.r_[np.full(600*MS, .1), np.zeros(400*MS), base[:, 0]]
        with patch("radio_studio.split_turns", side_effect=lambda *_: [
                (0, 1700*MS, "tahmini"), (1700*MS, 5*SR, "tahmini")]):
            rows = timeline(script, meta, voice)
            self.assertEqual(rows[1]["start_frame"], 800*MS)
            self.assertEqual(rows[1]["_word_frames"][0][0], 200*MS)
            self.assertEqual(rows[0]["end_frame"], rows[1]["start_frame"])
            voice[780*MS:820*MS] = .1
            self.assertEqual(timeline(script, meta, voice)[1]["start_frame"], 1700*MS)

    def test_solo_break_without_marks_must_be_unique(self):
        args = recording()
        row = args[1][0]
        row.pop("_word_frames")
        row["boundary"] = "tek"
        t = args[2][0]
        t["text"] = t["text"].replace(",", "")
        args[3][500*MS:1150*MS] = .1
        self.assertTrue(arrange(*args)[2])
        self.assertEqual(row["_during_frame"], 2155*MS)

    def test_existing_script_keeps_original_delivery(self):
        t = example()
        s = prepare(t)
        s.pop("attention_style")
        sound.prepare(s)
        self.assertNotIn("cut", t["sound_beat"])
        self.assertNotIn("«", sound.instruction(t, s))

    def test_no_automatic_cue_over_a_premixed_track(self):
        script, rows, lines, base = recording()
        sound.mark(script, rows, lines, dry=False)
        self.assertNotIn("_sound_beat", rows[0])
        _, _, events = score(base, rows, "kapali", "zarf", -9, voice_mono=base[:, 0])
        self.assertFalse(any(e.get("cue") == "knock" for e in events))
