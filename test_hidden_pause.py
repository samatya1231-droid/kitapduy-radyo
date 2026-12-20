import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_pause
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_subtext as acting
from radio_rhythm import MS, SR
from test_address import record
from test_knowledge import line, play
from test_radio_actions import setup
from test_startle import arrange


def direct(*scenes, manner=None):
    script = play(*scenes)
    script.update(subtext_style=acting.STYLE, hesitation_style=acting.HESITATION_STYLE)
    if manner:
        script["cast"]["A"]["speech"]["fear"] = manner
    acting.prepare(script)
    acting.prepare_hesitations(script)
    return script


def dry(kind="fear", *, manner=None, quiet=200):
    t = line("A", "Hayır. Her şey yolunda.", subtext=kind)
    script = direct([t], manner=manner)
    rows, _, voice = setup([t["text"]], seconds=3, group=1, boundary="tek", name="Deniz", space="wood_room")
    voice[:] = .11
    voice[SR:SR+quiet*MS] = 0.
    return script, rows, [t], np.column_stack((voice, voice))


class HiddenDirection(unittest.TestCase):
    def test_choose_the_thought_not_just_the_first_comma(self):
        for kind in acting.READINGS:
            t = line("A", "Hayır. Bir fikrim var. Önce bir düşünelim.", subtext=kind)
            script = direct([t])
            self.assertEqual(t["hesitation_after"], 1 if kind == "fear" else 4)
            before = deepcopy(script)
            take, = record(script)
            self.assertEqual(take["text"], t["text"])
            self.assertEqual(take["speaker"], "A")
            self.assertTrue(take["_expressive"])
            self.assertIn("Ses rengini koru", take["direction"])
            self.assertIn(acting.inner_cue(kind, None), take["direction"])
            self.assertLessEqual(len(take["direction"]), 250)
            self.assertEqual(before, script)
            self.assertEqual(record(json.loads(json.dumps(script))), [take])

    def test_per_book_stress_style_and_no_new_takes(self):
        cues = set()
        for manner in ("tutuk", "telaşlı", "keskin", "kontrollü"):
            a = line("B", "Nasıl geçti?")
            b = line("A", "İyiyim, merak etme.", subtext="fear")
            script = direct([a, b], manner=manner)
            cue = acting.inner_cue("fear", manner)
            cues.add(cue)
            for model in ("single", "gemini-3.8-flash-tts"):
                groups = pilot.recording_scenes(script, model)[0]["lines"]
                turns = [t for group in groups for t in group.get("turns", [group])]
                self.assertEqual([t["text"] for t in turns], [a["text"], b["text"]])
                self.assertIn(cue, turns[1]["direction"])
                prior = deepcopy(script)
                prior.pop("hesitation_style")
                self.assertNotIn(cue, record(prior)[1]["direction"])
                self.assertEqual(len(pilot.recording_scenes(prior, model)[0]["lines"]), len(groups))
        self.assertEqual(len(cues), 4)

    def test_neutral_words_are_not_evidence_and_one_scene_does_not_follow_another(self):
        a = line("A", "İyiyim. Merak etme.")
        b = line("A", "Hayır, her şey yolunda.")
        direct([a], [b])
        self.assertFalse(any("hesitation_after" in t for t in (a, b)))
        t = line("A", "İyiyim. Merak etme.", direction="Korkunu sakla.")
        script = direct([t])
        self.assertEqual(t["hesitation_after"], 1)
        t["direction"] = "İçten konuş."
        acting.prepare(script)
        acting.prepare_hesitations(script)
        self.assertNotIn("hesitation_after", t)

    def test_protected_readings_and_real_punctuation(self):
        for fields in ({"before": "knock"}, {"during": "glass_break"}, {"after": "thunder"},
                       {"projection": {"kind": "far"}}, {"physical_beat": {"kind": "run"}},
                       {"action_frame": "reported"}, {"direction": "Hiç durmadan söyle."},
                       {"perspective": "inner"}, {"pause_ms": -100}, {"space": "telephone"}):
            t = line("A", "Hayır. Ben gayet iyiyim.", subtext="fear", **fields)
            direct([t])
            self.assertNotIn("hesitation_after", t)
        for text in ("İyiyim.", "İyiyim... Sen nasılsın?", "Dr. Tuna geldi.", "3. katta kaldı.",
                     "A. Kemal burada.", "Hayır! İyi değilim.", "Ne oldu, Can?"):
            t = line("A", text, subtext="fear")
            direct([t])
            self.assertNotIn("hesitation_after", t)
        self.assertEqual(acting.boundaries("Dr. Tuna geldi. Söyle bakalım."), [3])

    def test_space_out_recurring_hesitations(self):
        lines = [line(slot, "İyiyim. Beni merak etme.", subtext="fear") for slot in "ABABA"]
        direct(lines)
        self.assertEqual([i for i, t in enumerate(lines) if "hesitation_after" in t], [0, 1, 4])


class HiddenTiming(unittest.TestCase):
    def test_only_the_measured_silence_changes_and_all_clocks_follow(self):
        args = dry()
        row = args[1][0]
        row["_word_frames"] = [[0, SR], [1200*MS, 1500*MS], [1550*MS, 1850*MS], [1900*MS, 3*SR]]
        out, meta, gaps = arrange(*args)
        self.assertEqual([g.response for g in gaps], ["hidden_pause"])
        self.assertEqual(row["hesitation"], {"after_word": 1, "added_ms": 110,
                                              "start_ms": 1000, "duration_ms": 310})
        self.assertEqual(row["_word_frames"][1][0], 1310*MS)
        self.assertEqual(row["end_frame"], meta["takes"][0]["end"])
        self.assertEqual(row["end_frame"], len(out))
        np.testing.assert_array_equal(args[3][args[3] != 0], out[out != 0])
        self.assertTrue(np.all(out[SR:1310*MS] == 0))
        event, = radio_rhythm.events(gaps, 250)
        self.assertEqual((event["when"], event["start_ms"], event["end_ms"]), ("clause_gap", 1250, 1560))

    def test_no_breath_click_long_pause_or_wrong_speaker_splices(self):
        for duration in (0, 100, 300, 500):
            args = dry(quiet=duration)
            self.assertIs(arrange(*args)[0], args[3])
        for change in ({"boundary": "tahmini"}, {"_intentional": True}, {"_overlap": True},
                       {"during": "knock"}, {"action_frame": "reported"}, {"space": "telephone"},
                       {"_word_frames": [[0, SR]]},
                       {"_word_frames": [[0, 1150*MS], [1200*MS, 1500*MS], [1550*MS, 1850*MS], [1900*MS, 3*SR]]}):
            args = dry()
            args[1][0].update(change)
            self.assertFalse(arrange(*args)[2])
        for channel in (0, 1):
            for noise in (.004, .08):
                args = dry()
                args[3][1050*MS:1150*MS, channel] = noise
                self.assertFalse(arrange(*args)[2])

    def test_joint_boundaries_require_matching_word_times(self):
        args = dry()
        args[1][0].update(boundary="tahmini", _word_frames=[
            [0, SR], [1200*MS, 1500*MS], [1550*MS, 1850*MS], [1900*MS, 3*SR]])
        self.assertEqual(len(arrange(*args)[2]), 1)
        for problem in ("extra", "far", "old"):
            args = dry()
            if problem == "extra":
                args[3][2*SR:2*SR+180*MS] = 0
            elif problem == "far":
                args[3][SR:1200*MS] = .11
                args[3][2200*MS:2400*MS] = 0
            else:
                args[0].pop("hesitation_style")
            self.assertFalse(arrange(*args)[2])

    def test_no_second_delay_on_entry_and_no_competing_edit(self):
        lines = [line("B", "Nasılsın?"), line("A", "Hayır. Her şey yolunda.", subtext="fear")]
        script = direct(lines)
        rows, _, voice = setup([t["text"] for t in lines], seconds=3, boundary="tek", space="wood_room")
        rows[0].update(group=1, name="Can", end_frame=2750*MS, end_ms=2750)
        rows[1].update(group=2, name="Deniz")
        voice[:] = .11
        voice[2750*MS:3*SR] = voice[4*SR:4200*MS] = 0
        base = np.column_stack((voice, voice))
        _, _, gaps = arrange(script, rows, lines, base)
        self.assertEqual([g.response for g in gaps], ["hidden_pause"])
        self.assertEqual(rows[1]["start_frame"], 3*SR)
        self.assertFalse(list(radio_pause.hesitations(rows, lines, base, gaps)))

    def test_actor_specific_duration_and_bounded_inflection(self):
        for kind, manner, added in (("fear", "tutuk", 130), ("fear", "kontrollü", 85),
                                     ("fear", "keskin", 65), ("fear", "telaşlı", 75),
                                     ("jealousy", None, 65), ("sorrow", None, 135), ("deception", None, 80)):
            args = dry(kind, manner=manner)
            rows, lines = args[1:3]
            out = arrange(*args)[0]
            row = rows[0]
            self.assertEqual(row["hesitation"]["added_ms"], added)
            radio_phrasing.mark(rows, lines, out[:, 0], SR)
            samples = out[:, 0]
            shaped = radio_phrasing.shape(samples, row, SR)
            self.assertTrue(np.all(shaped[samples == 0] == 0))
            mask = samples != 0
            db = 20*np.log10(shaped[mask]/samples[mask])
            self.assertLessEqual(np.max(abs(db)), .701)
            self.assertGreater(abs(shaped[SR-70*MS]-samples[SR-70*MS]), .0001)

    def test_audition_includes_recovery_and_escapes_character_name(self):
        args = dry()
        arrange(*args)
        row = args[1][0]
        row.update(name="Deniz<A", radio_start_ms=500, radio_end_ms=3610)
        html, = radio_quality.subtext_clips([row], {})
        self.assertIn("Deniz&lt;A", html)
        self.assertIn("110 ms", html)
        self.assertIn('data-end="3610"', html)
