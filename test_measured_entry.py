"""Offline checks for deliberate interruption, eager pickup and word protection."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import pilot
import pilot_mix
import radio_interplay as ip
import radio_rhythm
import radio_studio
import radio_wordmarks
from radio_rhythm import MS
from test_interplay import record
from test_spontaneous import case, joint
from test_turns import tone


def production(**kwargs):
    return case(anticipation_style=ip.ANTICIPATION_STYLE, overlap_style=ip.OVERLAP_STYLE, **kwargs)


def fading():
    return (tone(900) + tone(10, .014) + tone(10, .010) + tone(10, .007)
            + tone(20, .004) + tone(10, .002))


class EntryDirection(unittest.TestCase):
    def test_distinct_intentions_without_changing_words_or_splitting_a_take(self):
        for answer, cue, kind, limit in [
                ("Hayır, devam ediyor.", "Hemen itiraz et.", "counterpoint", 20),
                ("Harika, ben de geliyorum!", "Heyecanla söze atıl.", "eager", 15),
                ("Çabuk, buradan çık!", "Aceleyle uyar.", "hurry", 25)]:
            script = production(answer=answer, cue=cue)
            original = deepcopy(script)
            take, = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
            a, b = take["turns"]
            self.assertEqual([a["text"], b["text"]], ["Oyun bitti.", answer])
            self.assertEqual(b["_entry_window_ms"], limit)
            self.assertIn(ip.ENTRY_NOTES[kind], b["direction"])
            self.assertEqual(script, original)

    def test_only_clear_vowel_before_a_real_interruption(self):
        for first, limit in [("Ben sadece—", 30), ("Bu oyun—", 0), ("Beni dinleme—", 0),
                             ("Bu kişi Ayşe—", 0), ("Saat iki—", 0), ("Beni duydu mu?", 0)]:
            a, b = record(production(first=first, cue="Sözünü kes."), "single")
            self.assertEqual(b.get("_entry_window_ms", 0), limit, first)
            if a["pause_ms"] < 0:
                self.assertIn("_entry_window_ms", b)

    def test_no_inferred_overlap_for_sensitive_or_unrelated_lines(self):
        for change in [dict(space="telephone"), dict(action_frame="reported"), dict(emotion="sorrow"),
                       dict(direction="Sözünü kesmeden hemen itiraz et."), dict(direction="Sakince cevap ver."),
                       dict(before="knock"), dict(movement="away")]:
            script = production()
            script["scenes"][0]["lines"][1].update(change)
            self.assertFalse(record(script, "single")[1].get("_entry_window_ms"), change)

    def test_older_scripts_keep_previous_timing_and_directions(self):
        script = case(anticipation_style=ip.ANTICIPATION_STYLE)
        a, b = record(script, "single")
        self.assertGreaterEqual(a["pause_ms"], 100)
        self.assertNotIn("_entry_window_ms", b)
        self.assertNotIn(ip.ENTRY_NOTES["counterpoint"], b["direction"])

    def test_a_ready_answer_to_a_question_can_be_fast_but_never_overlaps(self):
        script = production(first="Hazır mısın?", answer="Hazırım!", cue="Cevabın hazır.")
        _, b = record(script, "single")
        self.assertEqual(b.get("_entrance"), "ready")
        self.assertFalse(b.get("_entry_window_ms"))

    def test_silence_without_word_marks_does_not_enable_an_eager_pickup(self):
        data, lines, rows, stereo, meta = joint()
        data.update(anticipation_style=ip.ANTICIPATION_STYLE, overlap_style=ip.OVERLAP_STYLE)
        stereo[:800*MS] = stereo[1200*MS:] = .13
        for row in rows:
            row.pop("_word_frames")
            row["boundary"] = "tahmini"
        out, _, gaps = radio_rhythm.arrange(stereo, rows, lines, meta, script=data)
        np.testing.assert_array_equal(out, stereo)
        self.assertFalse(gaps)

    def test_nearby_explicit_cut_takes_priority(self):
        script = production()
        lines = script["scenes"][0]["lines"]
        lines.extend(deepcopy(production(first="Ben sadece—", cue="Sözünü kes.")["scenes"][0]["lines"]))
        turns = record(script, "single")
        self.assertEqual([b.get("_entry_window_ms", 0) for b in turns], [0, 0, 0, 30])


class BoundaryMeasurement(unittest.TestCase):
    def check_edges(self, window, left=None, right=None, leading=0, last_start=500, limit=110):
        previous = {"start": 0, "end": 960*MS, "word_frames": [[last_start*MS, 930*MS]]}
        return pilot_mix._measured_overlap(left or fading(), right or tone(950), previous,
                                           [[leading*MS, 400*MS]], window, limit)

    def test_word_time_excludes_leading_and_trailing_padding(self):
        for window in (15, 20, 25, 30):
            self.assertEqual(self.check_edges(window, right=bytes(2*20*MS)+tone(930), leading=20),
                             ((window+50)*MS, window*MS))

    def test_no_overlap_on_a_renewed_or_loud_syllable_silence_or_breath(self):
        for opts in [dict(left=tone(960)), dict(left=tone(900)+bytes(2*60*MS)),
                     dict(left=fading()[:-20*MS]+tone(10, .04)), dict(right=bytes(2*950*MS)),
                     dict(leading=30), dict(last_start=850), dict(limit=55)]:
            self.assertEqual(self.check_edges(30, **opts), (0, 0), opts.keys())
        for limit in (0, 31, -10):
            self.assertEqual(self.check_edges(limit), (0, 0))

    def test_joint_performance_moves_only_silence(self):
        data, lines, rows, stereo, meta = joint()
        data.update(anticipation_style=ip.ANTICIPATION_STYLE, overlap_style=ip.OVERLAP_STYLE)
        stereo[:800*MS] = stereo[1200*MS:] = .13
        out, _, gaps = radio_rhythm.arrange(stereo, rows, lines, meta, script=data)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(rows[1]["quick_entry"]["final_ms"], 105)
        np.testing.assert_array_equal(out[out.any(axis=1)], stereo[stereo.any(axis=1)])
        self.assertFalse(list(radio_rhythm.interruptions(rows, 0)))


class EntryMaster(unittest.TestCase):
    def mix(self, folder, cut, evidence="ok"):
        script = production(**(dict(first="Ben sadece—", cue="Sözünü kes.") if cut else {}))
        script.update(title="Oyun", theme="kapali")
        scenes = pilot.recording_scenes(script, "single")
        radio_studio.write(folder/"senaryo.json", script)
        for i, (pcm, words) in enumerate([(fading(), [[0, 440], [500, 930]]),
                                          (tone(950), [[0, 210], [260, 480], [520, 890]])]):
            path = folder/f"01-0{i+1}.pcm"
            path.write_bytes(pcm)
            if i and evidence == "missing":
                continue
            text = scenes[0]["lines"][i]["text"]
            radio_wordmarks.store(path, pcm, text, [[a*MS, b*MS] for a, b in words], pilot.save)
            if not i and evidence == "stale":
                path.write_bytes(tone(100, .25)+pcm[2*100*MS:])
        pilot_mix.render(scenes, folder, folder)
        return json.loads((folder/"kayitlar.json").read_bytes())["takes"]

    def test_voice_overlap_is_not_the_total_take_overlap(self):
        for cut, ms in [(True, 30), (False, 20)]:
            with self.subTest(cut=cut), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                left, right = self.mix(folder, cut)
                self.assertEqual(left["end"]-right["start"], (ms+30)*MS)
                radio_studio.render_studio(folder, theme="kapali")
                result = json.loads((folder/"zamanlama.json").read_bytes())
                entry = result["lines"][1]["quick_entry"]
                self.assertEqual(entry["word_overlap_ms"], ms)
                event, = [e for e in result["events"] if e["when"] == "interruption"]
                self.assertEqual((event["overlap_ms"], event["word_overlap_ms"]), (ms+30, ms))
                for page in ("dinle.html", "ses-kontrol.html"):
                    self.assertIn(f"Son ünlüde {ms} ms", (folder/page).read_text(encoding="utf8"))

    def test_missing_or_stale_word_marks_veto_a_negative_pause(self):
        for evidence in ("missing", "stale"):
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                left, right = self.mix(folder, True, evidence)
                self.assertEqual(right["start"]-left["end"], 55*MS)
                self.assertEqual(right["quick_entry"]["status"], "protected")
                if evidence == "missing":
                    radio_studio.render_studio(folder, theme="kapali")
                    result = json.loads((folder/"zamanlama.json").read_bytes())
                    self.assertFalse([e for e in result["events"] if e["when"] == "interruption"])
                    self.assertIn("Son hece korundu", (folder/"dinle.html").read_text(encoding="utf8"))

    def test_no_measured_pickup_with_an_unverified_second_take(self):
        with TemporaryDirectory() as tmp:
            left, right = self.mix(Path(tmp), False, "missing")
            self.assertEqual(right["start"]-left["end"], 200*MS)
            self.assertNotIn("quick_entry", right)
