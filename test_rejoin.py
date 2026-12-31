"""Three-turn direction and timing, with a silent, offline test track."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_emotion
import radio_quality
import radio_rejoin
import radio_rhythm
import scene_rehearsal
from radio_rhythm import MS, SR
from test_impulse import booth, play
from test_reply_mix import turn
from test_rhythm import dialogue


def scene(kind="warm", *, period=180, gap=510, first=240):
    conversations = {
        "warm": [("Bize de uğrarsın.", "Öner."),
                 ("Söz mü?", "Ona takıl."), ("Söz, çayı sen koy.", "Gülümseyerek karşılık ver.")],
        "counter": [("Sen anahtarı aldın.", "Kendinden emin ol."),
                    ("Hayır!", "Hemen itiraz et."), ("İyi de anahtar sende.", "Israr et.")],
        "explain": [("Bunu kendim yaptım.", "Sakin ve net söyle."),
                    ("Yaptın mı?", "Şaşkınlıkla sor."), ("Evet, tek başıma.", "Açıkla.")],
    }
    texts, cues = zip(*conversations[kind])
    lines = [turn(slot, cue, text, pause_ms=150) for slot, text, cue in zip("ABA", texts, cues)]
    js = play(*lines)
    js.update(return_style=radio_rejoin.STYLE, interplay_style=pilot.radio_interplay.STYLE,
              conversation_style=pilot.radio_interplay.CONVERSATION_STYLE,
              rhythm_style=pilot.radio_habits.RHYTHM_STYLE, listening_style=pilot.radio_listener.STYLE)
    js["cast"]["A"] = {"name": "A", "delivery": "Tok konuş.",
                       "speech": {"address": [{"name": "B", "form": "samimi"}]}}
    pilot.radio_listener.prepare(js)
    radio_rejoin.prepare(js)
    audio, rows, _, meta = dialogue(*texts)
    for i, row in enumerate(rows, 1):
        row.update(group=i, boundary="tek", name=lines[i-1]["character"])
    meta["takes"] = [{"start": r["start_frame"], "end": r["end_frame"]} for r in rows]
    radio_emotion.mark(rows, js)
    t = np.arange(len(audio))/SR
    beats = .015 + .13*(.5-.5*np.cos(2*np.pi*t*1000/period))**2
    audio[:] = (np.sin(2*np.pi*t*220)*beats)[:,None]
    for i, length in enumerate((first, gap), 1):
        audio[i*SR-length*MS//2:i*SR+length*MS//2] = 0
    return js, lines, rows, audio, meta


def render(data):
    js, lines, rows, audio, meta = data
    saved = deepcopy(js)
    out, times, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=js)
    np.testing.assert_array_equal(audio[audio.any(axis=1)], out[out.any(axis=1)])
    assert rows[-1]["end_frame"] == times["takes"][-1]["end"] == len(out)
    assert saved == js
    for row in rows:
        row.update(radio_start_ms=row["start_ms"]+1350, radio_end_ms=row["end_ms"]+1350)
    return rows[-1].get("turn_return"), gaps


class RejoinTest(unittest.TestCase):
    def test_actor_direction_keeps_words_voice_and_local_notes(self):
        for kind, rule in radio_rejoin.RETURNS.items():
            with self.subTest(kind=kind):
                script, lines, *_ = scene(kind)
                saved = deepcopy(script)
                radio_rejoin.prepare(script)
                self.assertEqual(script, saved)
                self.assertEqual([t.get("turn_return") for t in lines], [None, None, kind])
                tracks = booth(script)
                self.assertEqual([t["text"] for t in tracks], [t["text"] for t in lines])
                instruction = tracks[2]["direction"]
                self.assertIn("Tok konuş.", instruction)
                self.assertIn(lines[2]["direction"], instruction)
                self.assertIn(rule.cue, instruction)
                self.assertLessEqual(len(instruction), 250)
                self.assertFalse(any(rule.cue in t["direction"] for t in tracks[:2]))

    def test_saved_productions_keep_their_original_mix_and_directions(self):
        data = scene("warm", gap=420)
        script, lines, *_ = data
        del script["return_style"]
        del lines[-1]["turn_return"]
        old = deepcopy(script)
        before = booth(script)
        radio_rejoin.prepare(script)
        self.assertEqual(old, script)
        self.assertEqual(before, booth(script))
        self.assertNotIn(radio_rejoin.RETURNS["warm"].cue, before[-1]["direction"])
        report, edits = render(data)
        self.assertIsNone(report)
        self.assertFalse(any(e.response == "return_warm" for e in edits))

    def test_takes_stay_together_without_extra_requests(self):
        def grouping(script):
            takes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
            return [[t["speaker"] for t in take.get("turns", [take])] for take in takes]

        for kind in radio_rejoin.RETURNS:
            script, lines, *_ = scene(kind)
            current = grouping(script)
            del script["return_style"]
            del lines[2]["turn_return"]
            self.assertEqual(current, grouping(script))

    def test_protected_or_uncertain_exchange(self):
        for i, overrides in (
            (0, {"perspective": "inner"}), (0, {"action_frame": "reported"}),
            (1, {"direction": "Sakin.", "text": "“Ne?” dedi."}),
            (1, {"pause_ms": -1}), (1, {"pause_ms": 350}), (1, {"text": "Ama…"}),
            (1, {"movement": "away"}), (1, {"space": "telephone"}),
            (2, {"direction": "Gülümseme."}), (2, {"direction": "Samimi olma."}),
            (2, {"direction": "Gülümseyerek bekle."}), (2, {"before": "knock"}),
            (2, {"ambient_state": "loud"}), (2, {"music_cue": "rise"}),
            (2, {"character": "Başka biri"}), (2, {"trust": "doubt"}),
        ):
            with self.subTest(i=i, overrides=overrides):
                script, lines, *_ = scene()
                lines[i].update(overrides)
                radio_rejoin.prepare(script)
                self.assertNotIn("turn_return", lines[2])

    def test_addresses_and_scenes_must_match(self):
        for case in ("strangers", "formal", "crowd", "new_scene"):
            with self.subTest(case=case):
                js, lines, *_ = scene()
                people = js["cast"]
                places = js["scenes"]
                if case == "strangers":
                    del people["A"]["speech"]
                if case == "formal":
                    people["A"]["speech"]["address"][0]["form"] = "resmi"
                if case == "crowd":
                    people["C"] = {"name": "C"}
                    places[0]["lines"].append(turn("C", "Selamla.", "Merhaba."))
                if case == "new_scene":
                    places.append({"lines": [places[0]["lines"].pop()]})
                radio_rejoin.prepare(js)
                self.assertNotIn("turn_return", lines[2])

    def test_real_tempo_and_the_previous_edit_influence_the_return_only_once(self):
        for kind, rule in radio_rejoin.RETURNS.items():
            durations = []
            for period in (135, 240):
                with self.subTest(kind=kind, period=period):
                    info, edits = render(scene(kind, period=period, gap=420))
                    self.assertEqual(info["kind"], kind)
                    self.assertEqual(info["previous_ms"], 240-sum(e.trim//MS for e in edits if e.line == 2))
                    second = [e for e in edits if e.line == 3]
                    self.assertLessEqual(len(second), 1)
                    self.assertTrue(all(e.response == "return_"+kind for e in second))
                    self.assertEqual(info["final_ms"], 420-sum(e.trim//MS for e in second))
                    self.assertTrue(rule.minimum <= info["final_ms"] <= rule.maximum)
                    durations.append(info["final_ms"])
            self.assertLess(durations[0], durations[1])
        fast, _ = render(scene(first=140, gap=410))
        slow, _ = render(scene(first=295, gap=410))
        self.assertLess(fast["final_ms"], slow["final_ms"])

    def test_no_missing_word_or_breath_in_either_channel(self):
        for case in ("breath_left", "breath_right", "word_end", "word_start", "estimated"):
            with self.subTest(case=case):
                data = scene()
                _, _, rows, audio, _ = data
                if case.startswith("breath"):
                    audio[2*SR:2*SR+180, int(case == "breath_right")] = .04
                if case == "word_end":
                    rows[1]["_word_frames"] = [[0, 900*MS]]
                if case == "word_start":
                    rows[2]["_word_frames"] = [[90*MS, 450*MS]]
                if case == "estimated":
                    rows[1].update(group=rows[2]["group"], boundary="tahmini")
                info, edits = render(data)
                self.assertIsNone(info)
                self.assertFalse(any(e.line == 3 for e in edits))

    def test_preserve_short_laugh_and_cap_lengthening(self):
        info, edits = render(scene(gap=200))
        self.assertEqual(info["recorded_ms"], info["final_ms"])
        self.assertFalse(any(e.line == 3 for e in edits))
        info, edits = render(scene("explain", gap=130))
        self.assertEqual(info["final_ms"], 240)
        self.assertEqual([e.trim for e in edits if e.line == 3], [-110*MS])

    def test_uncertain_first_interval_does_not_drive_the_return(self):
        data = scene(gap=420)
        data[3][SR:SR+180, 1] = .04
        info, edits = render(data)
        self.assertIsNone(info["previous_ms"])
        self.assertFalse(any(e.line == 2 for e in edits))
        self.assertNotIn("İlk ara", "".join(radio_quality.returns(data[2])))

    def test_script_pause_is_a_floor_and_character_pace_still_counts(self):
        data = scene(gap=470)
        data[1][1]["pause_ms"] = 300
        radio_rejoin.prepare(data[0])
        info, _ = render(data)
        self.assertEqual(info["final_ms"], 300)
        times = []
        for pace in ("atik", "ölçülü"):
            data = scene(gap=450, period=210)
            data[0]["cast"]["A"]["speech"]["pace"] = pace
            times.append(render(data)[0]["final_ms"])
        self.assertLess(times[0], times[1])

    def test_studio_clock_and_words_follow_the_actual_edit(self):
        data = scene("counter", gap=410)
        rows = data[2]
        row = rows[-1]
        row["_word_frames"] = [[350*MS, 690*MS]]
        timing, changes = render(data)
        self.assertEqual(row["start_frame"]+row["_word_frames"][0][0],
                         2*SR+350*MS-sum(e.trim for e in changes))
        rows[1]["name"] = "<B>"
        # Include the complete question and answer, even when each spans several sentences.
        for r in rows:
            r["radio_start_ms"] *= 8
            r["radio_end_ms"] *= 8
        panel = "".join(radio_quality.returns(rows))
        self.assertIn("A → &lt;B&gt; → A", panel)
        self.assertIn(f'data-start="{rows[0]["radio_start_ms"]}"', panel)
        self.assertIn(f'data-end="{row["radio_end_ms"]}"', panel)
        self.assertIn(f'410 ms → {timing["final_ms"]} ms', panel)
        self.assertIn(radio_rejoin.RETURNS["counter"].label, panel)


class InterruptedThoughtTests(unittest.TestCase):
    def setUp(self):
        self.script, self.takes = scene_rehearsal.prepare("son-bilet")
        self.lines = self.script["scenes"][0]["lines"]
        self.model = self.script["recording"]["model"]

    def test_joint_take_preserves_each_role_and_the_original_words_on_resume(self):
        take, = self.takes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in self.lines])
        self.assertEqual([t["speaker"] for t in turns[-3:]], ["B", "A", "B"])
        self.assertIn("Son sözcüğü tam söyle", turns[-3]["direction"])
        self.assertIn("Son heceyi yakala", turns[-2]["direction"])
        self.assertIn(radio_rejoin.RESUMPTIONS["continue"][1], turns[-1]["direction"])
        self.assertTrue(all("Ses rengini koru." in t["direction"] and len(t["direction"]) <= 250
                            for t in turns[-3:]))
        self.assertEqual(self.takes, pilot.recording_scenes(json.loads(json.dumps(self.script)), self.model))
        self.assertEqual(self.lines[-1]["resumption"], "continue")
        self.script.pop("resume_style")
        old = pilot.recording_scenes(self.script, self.model)[0]["lines"]
        self.assertEqual(len(old), 2)
        self.assertLess(old[0]["pause_ms"], 0)
        self.assertNotIn("_resumption", old[-1]["turns"][-1])

    def test_repeat_comes_only_from_the_written_dialogue_and_survives_separate_takes(self):
        self.lines[-1]["text"] = "Hemen altında babamın imzası var."
        separate = pilot.recording_scenes(self.script, "single")[0]["lines"]
        self.assertEqual(len(separate), 6)
        self.assertEqual(separate[-1]["_resumption"], "repeat")
        self.assertEqual(separate[-1]["text"], self.lines[-1]["text"])
        self.assertIn("Tekrarı hafif geç", separate[-1]["direction"])
        self.assertTrue(separate[-2]["_protect_edge"])
        self.assertLess(separate[-3]["pause_ms"], 0)
        self.lines[-1]["text"] = "Altında babamın imzası var."
        self.assertEqual(pilot.recording_scenes(self.script, "single")[0]["lines"][-1]["_resumption"], "continue")

    def test_unclear_or_protected_exchange_is_never_forced_into_one_sentence(self):
        for index, edit in [
            (-3, dict(text="Sana asla söylemedim—")), (-3, dict(text="Bu saatte iki—")),
            (-3, dict(text="Arkadaşım Selin—")), (-3, dict(text="Bak, o adresin hemen altında…")),
            (-3, dict(after="knock")), (-2, dict(direction="Sözünü kesme.")),
            (-2, dict(space="telephone")), (-2, dict(action_frame="reported")),
            (-2, dict(pause_ms=710)), (-2, dict(text="Bir dakika daha bekle ve bırak kimse duymadan anlatayım.")),
            (-1, dict(direction="Konuyu değiştir.")), (-1, dict(perspective="inner")),
            (-1, dict(direction="Kaldığın yerden devam etme.")), (-1, dict(space="stone_corridor")),
            (-1, dict(direction="Kaldığın yerden devam et. Uzun bir es ver.")),
            (-1, dict(speaker="C", character="Naz"))]:
            with self.subTest(change=edit):
                script = deepcopy(self.script)
                script["scenes"][0]["lines"][index].update(edit)
                recorded = pilot.recording_scenes(script, self.model)
                radio_rejoin.freeze(script, recorded)
                self.assertNotIn("resumption", script["scenes"][0]["lines"][-1])
                if edit.get("direction") == "Kaldığın yerden devam etme.":
                    last = recorded[0]["lines"][-1]
                    turn = last.get("turns", [last])[-1]
                    self.assertNotEqual(turn.get("_response"), "resume")
                    self.assertNotIn("Yarım kalan sözü tamamla", turn["direction"])

    def track(self):
        lines = self.lines[-3:]
        audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
        for row, line in zip(rows, lines, strict=True):
            count = len(line["text"].split())
            row.update(name=line["character"], space="wood_room",
                       _word_frames=[[(320+60*i)*MS, (370+60*i)*MS] for i in range(count)])
        return audio, rows, lines, meta

    def test_two_distinct_gaps_never_drop_samples_or_shift_the_word_clock(self):
        audio, rows, lines, meta = self.track()
        before = deepcopy(rows)
        output, _, edits = radio_rhythm.arrange(audio, rows, lines, meta, script=self.script)
        self.assertEqual([e.response for e in edits], ["resume_cut", "resume_return"])
        self.assertLess(rows[1]["resumption"]["final_ms"], rows[2]["resumption"]["final_ms"])
        np.testing.assert_array_equal(output[output != 0], audio[audio != 0])
        for i, (row, old) in enumerate(zip(rows, before, strict=True)):
            self.assertEqual(row["start_frame"]+row["_word_frames"][0][0],
                             old["start_frame"]+old["_word_frames"][0][0]-sum(e.trim for e in edits[:i]))
            row.update(radio_start_ms=row["start_ms"]+50, radio_end_ms=row["end_ms"]+50)
        card, = radio_quality.returns(rows)
        self.assertIn("Selim → Duru → Selim", card)
        self.assertIn("Üç repliği birlikte dinle", card)
        self.assertIn(f'data-end="{rows[2]["radio_end_ms"]}"', card)

    def test_never_trim_uncertain_words_or_a_breath_in_the_other_channel(self):
        for change in ("no_marks", "other_channel", "word", "alignment"):
            audio, rows, lines, meta = self.track()
            if change == "no_marks":
                rows[1].pop("_word_frames")
            elif change == "other_channel":
                for edge in (SR, 2*SR):
                    audio[edge-70*MS:edge+70*MS, 1] = .012
            elif change == "word":
                rows[1]["_word_frames"] = [[40*MS, 350*MS], [360*MS, 920*MS]]
            else:
                rows[1]["reply_alignment"] = "uncertain"
            out, _, edits = radio_rhythm.arrange(audio, rows, lines, meta, script=self.script)
            self.assertEqual(edits, [], change)
            np.testing.assert_array_equal(audio, out)
            self.assertEqual(rows[-1]["resumption"]["status"], "protected")

    def test_short_return_can_breathe_and_rounding_only_shrinks_measured_silence(self):
        audio, rows, lines, meta = self.track()
        rows[1]["_word_frames"][0][0] = 299*MS
        audio[2*SR-300*MS:2*SR-40*MS] = .13
        audio[2*SR+40*MS:2*SR+300*MS] = .13
        output, _, edits = radio_rhythm.arrange(audio, rows, lines, meta, script=self.script)
        self.assertEqual(len(edits), 2)
        self.assertLessEqual(edits[0].right, SR+279*MS)
        self.assertEqual(edits[1].trim, -80*MS)
        self.assertEqual(rows[-1]["resumption"]["final_ms"], 160)
        np.testing.assert_array_equal(output[output != 0], audio[audio != 0])
