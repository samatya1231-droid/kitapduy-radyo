"""One actor, one unbroken utterance, different emotional endpoints."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_writer
import radio_breath
import radio_episode
import radio_line_arc as arc
import radio_phrasing
import radio_quality
import radio_tone
from radio_score import SR
from test_address import example, record
from test_emotion import turn
from test_episode import plan, scene
from test_phrasing import recording

LINES = {
    "anger_hurt": "Sana her şeyi anlattım, ama sen beni suçladın, yeter artık, çok kırıldım.",
    "worry_relief": "Seni aradım, kimseye ulaşamadım, neyse ki buradasın.",
    "doubt_resolve": "Belki çok geç, ama başka yol yok, ben gidiyorum.",
    "fear_resolve": "Ellerim titriyor, bir an bekle, kapıyı ben açacağım.",
    "joy_hurt": "Seni gördüğüme çok sevindim, yüzüme bile bakmadın, çok kırıldım.",
}


def draft(key="anger_hurt", **changes):
    script, lines = example()
    lines[0]["direction"] = "Gözlerinin içine bak."
    lines[1].update(text=LINES[key], direction="Doğrudan ona söyle.", emotion_arc=key)
    lines[1].update(changes)
    return {k: script[k] for k in ("title", "cast", "scenes")}


def prepared(key="anger_hurt", **changes):
    script, _ = example()
    script.update(pilot_gemini._prepare_performances(draft(key, **changes)))
    script.update(arc_style=arc.STYLE, identity_style=pilot.radio_delivery.IDENTITY_STYLE,
                  focus_style=pilot.radio_focus.STYLE, memory_style=pilot.radio_memory.STYLE)
    return script


def audio_case(key="anger_hurt"):
    signal, row, line = recording()
    line.update(text="Beklerim dedim, beni kandırdın, çok kırıldım.", emotion_arc=key, emotion=arc.ARCS[key].end)
    row.update(acting={"emotion": line["emotion"], "stage": "begin"}, name="Deniz", radio_start_ms=3500,
               radio_end_ms=5600, _clock=[])
    for phrase in range(3):
        start = phrase*800*SR//1000
        for word in range(2):
            a = start+word*SR//4
            row["_clock"].append((0, 1, a, a+SR//4, "word"))
    arc.mark({"arc_style": arc.STYLE}, [row], [line])
    return signal, row, line


class LineArcTests(unittest.TestCase):
    def test_each_arc_uses_one_performance_without_overlapping_focus_or_generic_note(self):
        self.assertEqual(set(LINES), set(arc.ARCS))
        for key, spec in arc.ARCS.items():
            with self.subTest(key=key):
                script = prepared(key, focus_word=LINES[key].split()[0])
                saved = deepcopy(script)
                single = record(script)[1]
                grouped = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
                self.assertEqual(script, saved)
                self.assertEqual(len(grouped[0]["lines"]), 1)
                self.assertEqual(grouped[0]["lines"][0]["turns"][1]["direction"], single["direction"])
                self.assertEqual(single["emotion"], spec.end)
                self.assertEqual(single["text"], LINES[key])
                self.assertEqual(single["character"], "Deniz")
                self.assertTrue(single["_expressive"])
                self.assertNotIn("word_focus", single)
                self.assertEqual(single["direction"].count(spec.cue), 1)
                self.assertIn("Berrak söyle.", single["direction"])
                self.assertIn("Doğrudan ona söyle.", single["direction"])
                self.assertIn("Ses rengini koru.", single["direction"])
                self.assertLessEqual(len(single["direction"]), 250)
                arc.freeze(script, grouped)
                self.assertEqual(record(script)[1]["direction"], single["direction"])

    def test_personal_anger_and_final_feeling_only_carry_for_this_actor(self):
        script = prepared()
        script["cast"]["A"]["speech"]["anger"] = "kontrollü"
        lines = script["scenes"][0]["lines"]
        lines.extend([turn("B", "Berrak söyle. Ona bak.", "Kapı açık mı?", character="Can"),
                      turn("A", "Berrak söyle. Karşılık ver.", "Pencereye bak.", character="Deniz")])
        beats = next(pilot.radio_tension.plan(script))
        self.assertIsNone(beats[2])
        self.assertEqual(beats[3]["emotion"], "sorrow")
        self.assertEqual(beats[3]["from_line"], 2)
        take = record(script)
        self.assertIn("Öfkeni dizginle.", take[1]["direction"])
        self.assertTrue(all("_played_arc" not in t for t in (take[0], take[2], take[3])))

    def test_invalid_or_conflicting_metadata_is_ignored(self):
        for change in ({"emotion_arc": ["anger_hurt"]}, {"emotion_arc": "sözü değiştir"}, {"text": "Beni suçladın."},
                       {"text": "“Önce sakindi, sonra kızdı, en sonunda ağladı” dedi."},
                       {"direction": "Tonunu değiştirme."}, {"direction": "Son sözü vurgula."},
                       {"direction": "Sakin kal. Öfkelenme."}, {"direction": "Öfkeni belli etme."},
                       {"emotion": "neutral"}, {"emotion": "fear"}, {"emotion_hold": True},
                       {"perspective": "inner"}, {"action_frame": "reported"}, {"subtext": "fear"},
                       {"pause_ms": -100}, {"physical_state": "winded"}):
            with self.subTest(change=change):
                line = prepared(**change)["scenes"][0]["lines"][1]
                self.assertNotIn("emotion_arc", line)
        script = prepared()
        line = script["scenes"][0]["lines"][1]
        line.pop("emotion_arc")
        line.pop("emotion")
        self.assertNotIn("_played_arc", record(script)[1])

    def test_protected_notes_and_long_delivery_skip_the_arc_without_partial_instructions(self):
        for change in ({"listening": "hold"}, {"turn_return": "familiar"}, {"pace_turn": {"kind": "reveal"}},
                       {"direction": "Berrak söyle. Bakışlarını kaçıran arkadaşını karşına al. "
                                     "Bir adım yaklaşarak yüzüne bak. Aranızdaki eski dostluğu hatırlayıp "
                                     "neden böyle davrandığını anlamaya çalış."}):
            with self.subTest(change=change):
                script = prepared()
                line = script["scenes"][0]["lines"][1]
                line.update(change)
                take = pilot.recording_scenes(script, "single")
                self.assertNotIn("_played_arc", take[0]["lines"][1])
                arc.freeze(script, take)
                self.assertNotIn("emotion_arc", line)
                self.assertLessEqual(len(record(script)[1]["direction"]), 250)

    def test_weighing_an_answer_takes_priority_over_the_arc(self):
        script = prepared("joy_hurt", text="Sana bir haberim var, yüzüme bile bakmıyorsun, ne kadar heveslenmiştim.")
        takes = pilot.recording_scenes(script, "single")
        delivery = takes[0]["lines"][1]["direction"]
        self.assertIn("Soruyu içinde tart.", delivery)
        self.assertNotIn(arc.ARCS["joy_hurt"].cue, delivery)
        arc.freeze(script, takes)
        self.assertNotIn("emotion_arc", script["scenes"][0]["lines"][1])

    def test_legacy_recordings_keep_the_same_instructions(self):
        script = prepared()
        del script["arc_style"]
        old = record(script)
        self.assertNotIn("_played_arc", old[1])
        script["scenes"][0]["lines"][1].pop("emotion_arc")
        self.assertEqual([t["direction"] for t in old], [t["direction"] for t in record(script)])

    def test_writer_to_recording_and_resume_with_no_extra_requests(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"ada.txt").write_text(LINES["anger_hurt"], "utf8")
            args = ("ada.txt", 2, False, root/"state", root/"out")
            with (patch.object(pilot, "ROOT", root),
                  patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}),
                  patch.object(pilot_gemini, "request_json", return_value=draft()) as writer,
                  patch.object(pilot, "speak", return_value=b"12") as tts,
                  patch.object(pilot, "verify"), patch.object(pilot, "render")):
                pilot.run(*args)
                pilot.run(*args, resume=True)
            built = json.loads((root/"out"/"senaryo.json").read_text("utf8"))
        self.assertEqual(writer.call_count, 1)
        self.assertEqual(tts.call_count, 2)
        self.assertIn(arc.GUIDE, writer.call_args.args[1])
        self.assertIn("emotion_arc", json.dumps(pilot_writer._strict_schema(writer.call_args.args[3])))
        self.assertEqual(tts.call_args.args[0], LINES["anger_hurt"])
        self.assertIn(arc.ARCS["anger_hurt"].cue, tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])
        self.assertEqual(built["scenes"][0]["lines"][1]["emotion_arc"], "anger_hurt")

    def test_long_book_gives_each_scene_the_same_contract(self):
        parts = [scene(275) for _ in range(4)]
        for group in parts:
            group["lines"][0].update(text=LINES["anger_hurt"], emotion_arc="anger_hurt")
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *parts]) as writer:
            result = radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call, part in zip(writer.call_args_list[1:], result["scenes"], strict=True):
            self.assertIn(arc.GUIDE, call.args[1])
            self.assertEqual(part["lines"][0]["emotion"], "sorrow")

    def test_verified_clauses_do_not_change_breaths_length_or_peak_limit(self):
        x, row, line = audio_case()
        radio_phrasing.mark([row], [line], x, SR)
        stereo = np.column_stack((x, x))
        self.assertFalse(radio_breath.apply(stereo, [row]))
        y = radio_tone.phrase_dynamics(x, row)
        self.assertEqual(row["emotion_arc"]["status"], "shaped")
        self.assertEqual(len(y), len(x))
        self.assertEqual(len(row["phrasing"]["parts"]), 3)
        self.assertLessEqual(max(abs(y)), max(abs(x))*10**(.65/20))
        self.assertGreater(y[SR:SR*12//10].std(), x[SR:SR*12//10].std())
        self.assertLess(y[-SR//4:].std(), x[-SR//4:].std())
        for ms in (500, 1300):
            air = slice(ms*SR//1000, (ms+300)*SR//1000)
            np.testing.assert_array_equal(x[air], y[air])
        loud = x*.92/np.max(abs(x))
        self.assertLessEqual(np.max(abs(radio_tone.phrase_dynamics(loud, row))), .92001)

    def test_estimated_or_wrong_timing_and_natural_dynamics_are_preserved(self):
        for case in ("unverified", "shifted", "crossing", "missing", "uncertain", "overlap", "natural", "flat",
                     "different_count"):
            with self.subTest(case=case):
                x, row, line = audio_case()
                if case == "unverified":
                    row["_clock"][0] = (0, 1, 0, SR//4, "speech")
                if case == "shifted":
                    row["_clock"][2] = (0, 1, 0, SR//4, "word")
                if case == "crossing":
                    row["_clock"][1] = (0, 1, SR//4, 7*SR//10, "word")
                if case == "missing":
                    row.pop("_clock")
                if case == "uncertain":
                    row["boundary"] = "tahmini"
                if case == "overlap":
                    row["_overlap"] = True
                if case == "natural":
                    x[SR*8//10:SR*13//10] *= 1.6
                if case == "flat":
                    x[:] = .1
                if case == "different_count":
                    line["text"] += " Şimdi yeter."
                radio_phrasing.mark([row], [line], x, SR)
                np.testing.assert_array_equal(radio_tone.phrase_dynamics(x, row), x)
                self.assertNotEqual(row["emotion_arc"]["status"], "shaped")

    def test_listening_page_uses_whole_turn_and_does_not_claim_unverified_changes(self):
        _, row, _ = audio_case()
        row["name"] = "<Deniz>"
        [clip] = radio_quality.line_arc_clips([row])
        self.assertIn("&lt;Deniz&gt;", clip)
        self.assertIn(arc.ARCS["anger_hurt"].label, clip)
        self.assertIn('data-start="3380" data-end="5600"', clip)
        self.assertIn("Ek vurgu uygulanmadı.", clip)
