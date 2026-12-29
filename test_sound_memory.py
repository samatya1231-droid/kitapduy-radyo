import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import radio_quality
import radio_startle as sound
import scene_rehearsal as sr
from radio_rhythm import MS, SR
from radio_studio import score
from test_knowledge import line, play
from test_radio_actions import setup
from test_startle import arrange


def cue(actor="A", name="knock", text="Biraz bekle. Söyleyeceğim.", **notes):
    return line(actor, text, **{"during": name, "sound_reaction": "natural", **notes})


def stage(*scenes, trait="kolay irkilir"):
    script = play(*scenes)
    script.update(reaction_style=sound.STYLE, attention_style=sound.ATTENTION_STYLE,
                  sound_memory_style=sound.memory.STYLE)
    script["cast"]["A"]["speech"] = {"surprise": trait}
    sound.prepare(script)
    return script


def reading(line):
    return (line.get("sound_beat") or line.get("sound_reply") or {}).get("repeat", {}).get("reading")


def tracks(name="knock", omit=None):
    lines = [cue(name=name) for _ in range(3)]
    script = stage(lines)
    rows, _, sig = setup([t["text"] for t in lines], seconds=3, name="Deniz", space="wood_room", boundary="tek")
    sig[:] = .11
    for i, row in enumerate(rows):
        row.update(group=i+1, during=name, _word_frames=[[0, 12000], [12000, SR], [1300*MS, 3*SR]])
        at = row["start_frame"]+SR
        if i != omit:
            sig[at:at+300*MS] = 0
    return script, rows, lines, np.column_stack((sig, sig))


class SoundMemory(unittest.TestCase):
    def test_one_rehearsal_two_different_responses(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, takes = sr.prepare("dugme")
        take, = takes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in sr._button()["scenes"][0]["lines"]])
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual([reading(t) for t in turns], [None, None, "impatient", "recognize", "annoyed", "settled"])
        for t, note in zip(turns, ("hafif irkil", "temkinli", "sabırsızlıkla söze dön",
                                   "sesi tanıdın", "sesini yükseltmeden", "Sese alıştın"), strict=True):
            self.assertIn(note, t["direction"])
            self.assertIn("Ses rengini koru", t["direction"])
            self.assertLessEqual(len(t["direction"]), 250)
        previous = deepcopy(script)
        sound.prepare(script)
        self.assertEqual(previous, script)

    def test_memory_belongs_to_observer_and_source(self):
        seq = [cue("A"), cue("B"), cue("A"), cue("B"), cue("B")]
        stage(seq)
        self.assertEqual([reading(t) for t in seq], [None, None, "recognize", "recognize", "settled"])
        seq = [cue(sound_source=s) for s in ("ön kapı", "arka kapı", "arka kapı")]
        stage(seq)
        self.assertEqual([reading(t) for t in seq], [None, None, "recognize"])
        a, b = cue(), cue()
        stage([a], [b])
        self.assertIsNone(reading(b))

    def test_louder_danger_or_explicit_acting_wins(self):
        for fields in (dict(sound_reaction="listen"), dict(sound_reaction="startle"),
                       dict(sound_reaction="none"), dict(direction="Bu kez daha sert vuruluyor."),
                       dict(direction="Hafif irkil."), dict(emotion="fear"), dict(subtext="worry"),
                       dict(action_frame="reported"), dict(perspective="inner")):
            with self.subTest(fields=fields):
                other = cue(**fields)
                stage([cue(), other])
                self.assertIsNone(reading(other))
        for name in ("glass_break", "thunder", "knock"):
            seq = [cue(name=name, text="Dur hele. Tamam, duyduk!", attention_after="hele") for _ in range(3)]
            stage(seq, trait="soğukkanlı")
            self.assertEqual(reading(seq[-1]), None if name == "glass_break" else "settled")

    def test_no_repeat_after_exit_time_cut_or_unrelated_incident(self):
        for middle in (line("A", "Gidiyorum.", movement="leave_room"), line("B", "Ertesi sabah."),
                       line("B", "Bir dakika.", after="door_open"), line("B", "Bekle.", pause_ms=4000),
                       line("B", "Uzun sözler. "*25), cue("B", "thunder"), cue("B", "glass_break")):
            with self.subTest(middle=middle):
                last = cue()
                stage([cue(), middle, last])
                self.assertIsNone(reading(last))

    def test_before_and_after_share_one_actor_memory(self):
        seq = [line("A", "Kim var?", before="knock", sound_reaction="natural", sound_source="girİş"),
               line("B", "Bilmiyorum.", after="knock", sound_source="giriş"),
               line("A", "Bakayım.", sound_reaction="natural"), cue(sound_source="giriş")]
        stage(seq)
        self.assertEqual([reading(t) for t in seq], [None, None, "recognize", "settled"])

    def test_legacy_script_has_no_repeat_directive(self):
        seq = [cue(), cue()]
        s = stage(seq)
        s.pop("sound_memory_style")
        sound.prepare(s)
        self.assertIsNone(reading(seq[1]))
        self.assertEqual(sound.instruction(seq[0], s), sound.instruction(seq[1], s))

    def test_three_real_breaks_smaller_turns_and_no_speech_cut(self):
        for name in ("knock", "thunder"):
            with self.subTest(name=name):
                args = tracks(name)
                rows = args[1]
                script = deepcopy(args[0])
                base, _, gaps = arrange(*args)
                self.assertEqual(args[0], script)
                self.assertEqual([g.response for g in gaps], ["sound_pause"]*3)
                self.assertTrue(np.array_equal(base[base != 0], args[3][args[3] != 0]))
                turns = []
                for row in rows:
                    at, resume = row["_attention"]
                    pan, gain = sound.turn(row, np.array([at, resume, resume+SR])-row["start_frame"], 0.)
                    self.assertEqual((pan[0], pan[-1], gain[-1]), (0., 0., 1.))
                    turns.append(abs(pan[1]))
                for values in (turns, [r["reaction"]["pause_ms"] for r in rows]):
                    self.assertGreater(values[0], values[1])
                    self.assertGreater(values[1], values[2])
                _, offset, events = score(base, rows, "kapali", "deneme", -9, voice_mono=base[:, 0])
                sound.stamp(rows, offset)
                self.assertEqual([e["start_ms"] for e in events if e.get("cue") == name],
                                 [r["reaction"]["sound_ms"] for r in rows])
                for r in rows:
                    r.update(radio_start_ms=offset+r["start_ms"], radio_end_ms=offset+r["end_ms"])
                cards = "".join(radio_quality.startle_clips(rows, {}))
                self.assertEqual(cards.count("Önceki sesle dinle"), 2)
                self.assertIn("Sese alıştı", cards)

    def test_missing_audio_never_counts_as_an_extra_hearing(self):
        for omit in (0, 1):
            args = tracks(omit=omit)
            rows = args[1]
            arrange(*args)
            self.assertNotIn("reaction", rows[omit])
            remaining = [r["reaction"] for r in rows if "reaction" in r]
            self.assertNotIn("repeat", remaining[0])
            self.assertEqual(remaining[1]["repeat"]["count"], 2)
            self.assertEqual(remaining[1]["repeat"]["back"], 2 if omit == 1 else 1)
            self.assertEqual(rows[omit]["attention_skipped"], "knock")

    def test_familiarity_expires_in_the_recording_even_for_short_lines(self):
        state = {}
        for i, seconds in enumerate((0, 25, 28)):
            note = {"cue": "thunder", "repeat": {"reading": "settled", "back": 1}}
            sound.memory.confirm(note, state, dict(line=i+1, scene=1, name="Elif"), seconds*SR, SR)
            self.assertEqual(note.get("repeat", {}).get("count", 1), 2 if i == 2 else 1)

    def test_words_before_the_noise_do_not_supply_anger(self):
        last = cue(text="Yeter artık. Devam edelim.")
        stage([cue(), cue(), last])
        self.assertEqual(reading(last), "settled")
