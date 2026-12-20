import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import radio_actions
import radio_motion
import radio_quality
import radio_rhythm
import radio_score
import radio_startle as sound
from radio_rhythm import MS, SR
from radio_studio import find_speech_valleys, score
from test_address import record
from test_knowledge import line, play
from test_radio_actions import setup


def stage(*scenes):
    script = play(*scenes)
    script["reaction_style"] = sound.STYLE
    sound.prepare(script)
    return script


def dry(cue="knock", silence=300):
    text = "Gelecek. Eminim bundan."
    t = line("A", text, during=cue, sound_reaction="listen" if cue == "knock" else "startle")
    script = stage([t])
    rows, _, voice = setup([text], seconds=3, group=1, boundary="tek", name="Deniz", space="wood_room")
    rows[0]["during"] = cue
    voice[:] = .11
    voice[SR:SR+silence*MS] = 0.
    return script, rows, [t], np.column_stack((voice, voice))


def arrange(script, rows, lines, base):
    sound.mark(script, rows, lines)
    takes = [{"start": r["start_frame"], "end": r["end_frame"]} for r in rows]
    return radio_rhythm.arrange(base, rows, lines, {"takes": takes}, script=script)


class ReactionDirection(unittest.TestCase):
    def test_text_and_voice_stay_the_same(self):
        for cue, kind, note in (("knock", "listen", "bir an dinle"), ("glass_break", "startle", "hafif irkil")):
            script, _, lines, _ = dry(cue)
            before = deepcopy(script)
            sound.prepare(script)
            self.assertEqual(script, before)
            self.assertEqual(lines[0]["sound_beat"]["kind"], kind)
            takes = record(script)
            self.assertEqual(len(takes), 1)
            self.assertEqual(takes[0]["text"], lines[0]["text"])
            self.assertEqual(takes[0]["speaker"], "A")
            self.assertIn(note, takes[0]["direction"])
            self.assertIn("Ses rengini koru", takes[0]["direction"])
            self.assertTrue(takes[0]["_expressive"])

    def test_no_event_from_text_alone_or_routine_gesture(self):
        for cue in ("none", "glass_set", "glass", "door_open", "bell"):
            t = line("B", "Cam kırıldı. Duydun mu?", during=cue, sound_reaction="startle")
            stage([t])
            self.assertNotIn("sound_beat", t)

    def test_exclusions_and_opt_out(self):
        for fields in ({"action_frame": "reported"}, {"perspective": "inner"}, {"sound_reaction": "none"},
                       {"before": "knock"}, {"direction": "Sese aldırmadan konuş."},
                       {"physical_beat": {"kind": "run"}}, {"projection": {"kind": "far"}},
                       {"music_cue": "shock"}, {"pause_ms": -100}):
            t = line("B", "Bir dakika. Bekle.", during="glass_break", **fields)
            stage([t])
            self.assertNotIn("sound_beat", t)
        for t in (line("N", "Durdu. Düşündü."), line("A", "O gece de duymuştum. Çok korktum."),
                  line("A", "Camı kırdım. Bekle."), line("A", "Bekle biraz.")):
            t.update(during="glass_break")
            stage([t])
            self.assertNotIn("sound_beat", t)

    def test_source_and_receiving_actor(self):
        a = line("A", "Kımıldama.", after="thunder")
        b = line("B", "Dinliyorum.", sound_reaction="startle")
        stage([a, b])
        self.assertNotIn("sound_beat", a)
        self.assertEqual(b["sound_beat"]["slot"], "after")
        stage([a], [b])
        self.assertNotIn("sound_beat", b)
        a["action_frame"] = "reported"
        stage([a, b])
        self.assertNotIn("sound_beat", b)

    def test_only_clear_unexpected_cues_get_inferred(self):
        t = line("A", "Bekle. Kim o?", during="knock")
        stage([t])
        self.assertNotIn("sound_beat", t)
        t["direction"] = "Sese dönüp kulak kesil."
        stage([t])
        self.assertEqual(t["sound_beat"]["kind"], "listen")
        t["direction"] = "Sözü tart."
        t["during"] = "glass_break"
        stage([t])
        self.assertEqual(t["sound_beat"]["kind"], "startle")


class ReactionMix(unittest.TestCase):
    def test_only_silence_is_inserted_and_clock_is_remapped(self):
        args = dry()
        row = args[1][0]
        row["_word_frames"] = [[0, SR], [1300*MS, 2100*MS], [2200*MS, 3*SR]]
        base, meta, gaps = arrange(*args)
        self.assertEqual([g.response for g in gaps], ["sound_pause"])
        self.assertEqual(len(base), 3850*MS)
        self.assertEqual(row["_word_frames"][1][0], 2150*MS)
        self.assertEqual(row["end_frame"], meta["takes"][0]["end"])
        self.assertEqual(row["end_frame"], len(base))
        self.assertTrue(np.all(base[SR:2150*MS] == 0))
        self.assertTrue(np.array_equal(base[base != 0], args[3][args[3] != 0]))

    def test_wrong_word_boundary_breaths_and_uncertain_takes(self):
        for change in ({"_word_frames": [[0, 1280*MS], [1300*MS, 3*SR]]}, {"boundary": "tahmini"},
                       {"_overlap": True}, {"_intentional": True}, {"action_frame": "reported"},
                       {"during": "glass_set"}, {"space": "telephone"}):
            args = dry()
            args[1][0].update(change)
            self.assertFalse(arrange(*args)[2])
            self.assertNotIn("reaction", args[1][0])
        for channel in (0, 1):
            args = dry()
            args[3][SR:1300*MS, channel] = .004
            self.assertFalse(arrange(*args)[2])
            self.assertNotIn("reaction", args[1][0])

    def test_no_splice_without_a_break_and_no_change_for_old_scripts(self):
        for duration in (0, 100, 300):
            args = dry(silence=duration)
            if duration == 300:
                args[0].pop("reaction_style")
                self.assertIsNone(sound.instruction(args[2][0], args[0]))
            self.assertIs(arrange(*args)[0], args[3])
            self.assertNotIn("reaction", args[1][0])

    def test_long_pause_keeps_its_original_length(self):
        args = dry("glass_break", 910)
        self.assertFalse(arrange(*args)[2])
        self.assertEqual(args[1][0]["reaction"]["pause_ms"], 910)

    def test_single_event_and_audition_time(self):
        for cue in ("knock", "glass_break", "thunder"):
            args = dry(cue)
            rows = args[1]
            row = rows[0]
            base, _, _ = arrange(*args)
            _, offset, events = score(base, rows, "kapali", "prova", -9, voice_mono=base[:, 0])
            sound.stamp(rows, offset)
            hits = [e for e in events if e.get("cue") == cue]
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["start_ms"], row["reaction"]["sound_ms"])
            self.assertLess(hits[0]["start_ms"], row["reaction"]["resume_ms"])
            row.update(name="A<B", radio_start_ms=offset, radio_end_ms=offset+row["end_ms"])
            clip = "".join(radio_quality.startle_clips(rows, {}))
            self.assertIn("A&lt;B", clip)
            self.assertIn(sound.NAMES[cue], clip)

    def test_sound_before_and_after_do_not_repeat(self):
        for slot in ("before", "after"):
            lines = [line("A", "Bir dakika."), line("B", "Kim geldi?", sound_reaction="listen")]
            origin = int(slot == "before")
            lines[origin][slot] = "knock"
            script = stage(lines)
            rows, _, voice = setup([t["text"] for t in lines], seconds=2, boundary="tek", space="wood_room")
            rows[0].update(group=1, name="Deniz", end_frame=1700*MS, end_ms=1700)
            rows[1].update(group=2, name="Can")
            rows[origin][slot] = "knock"
            base, _, _ = arrange(script, rows, lines, np.column_stack((voice, voice)))
            radio_actions.plan(rows, lines, base[:, 0], find_speech_valleys)
            _, offset, events = score(base, rows, "kapali", "prova", -9, voice_mono=base[:, 0])
            sound.stamp(rows, offset)
            self.assertNotIn("reaction", rows[0])
            self.assertEqual(rows[1]["reaction"]["slot"], slot)
            hits = [e for e in events if e.get("cue", e.get("after")) in ("door_urgent", "knock")]
            self.assertEqual([e["start_ms"] for e in hits], [rows[1]["reaction"]["sound_ms"]])

    def test_turn_follows_sound_and_releases(self):
        for cue, sign in (("knock", -1), ("glass_break", 1)):
            args = dry(cue)
            arrange(*args)
            row = args[1][0]
            hit, resume = row["_attention"]
            pan, gain = sound.turn(row, np.array([hit, resume, resume+SR]), 0.)
            self.assertEqual((pan[0], pan[-1]), (0., 0.))
            self.assertGreater(sign*pan[1], 0.)
            self.assertGreater(gain[1], .9)
            self.assertEqual(gain[0], gain[-1])

    def test_no_early_door_turn_and_explicit_blocking_wins(self):
        for movement in (None, "still", "face_door"):
            args = dry()
            _, rows, lines, _ = args
            lines[0]["direction"] = "Kapıya dön, kulak kesil."
            if movement:
                lines[0]["movement"] = movement
            base = arrange(*args)[0]
            radio_motion.plan(rows, lines, base[:, 0], find_speech_valleys)
            row = rows[0]
            self.assertEqual(row.get("motion", {}).get("kind"), "face_door" if movement == "face_door" else None)
            self.assertEqual(bool(row.get("_directed_motion")), movement == "still")

    def test_break_sample_and_standalone_fallback(self):
        layered = radio_score.load_sfx_sample("glass_break")
        with patch("radio_foley.read_sample", side_effect=FileNotFoundError):
            simple = radio_score.load_sfx_sample("glass_break")
        self.assertFalse(np.array_equal(layered, simple))
        for clip in (layered, simple):
            self.assertLessEqual(np.max(abs(clip)), .1)
            self.assertGreater(np.max(abs(clip[300*MS:])), .001)
            self.assertEqual(clip[-1], 0)
