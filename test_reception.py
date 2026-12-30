"""Exercise the listener's direction, one measured pause and review on the same exchange."""

import json
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_context
import radio_disclosure
import radio_emotion
import radio_pacing
import radio_quality
import radio_rhythm
import radio_tension
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import record
from test_privacy import prepare
from test_radio_actions import setup


def example(text="Sen mi yırttın?", emotion="surprise", cue="Yüzüne bak."):
    source = scene._acceptance_letter()
    turns = source["scenes"][0]["lines"][3:5]
    source["scenes"][0]["lines"] = turns
    turns[1].update(text=text, direction=cue)
    if emotion:
        turns[1]["emotion"] = emotion
    else:
        turns[1].pop("emotion", None)
    return source


def studio(script, gap=470, obstruction=None):
    lines = script["scenes"][0]["lines"]
    rows, _, signal = setup([t["text"] for t in lines], seconds=2, group=1, boundary="kelime", space="wood_room")
    t = np.arange(len(signal))/SR
    signal[:] = .17*np.sin(2*np.pi*t*230)*(.62+.3*np.sin(2*np.pi*t*5))
    half = (gap//2)*MS
    for row, line, frame in zip(rows, lines, radio_context.frames(script), strict=True):
        row.update(name=line["character"], action_frame=frame, _word_frames=[[half, 2*SR-half]])
        signal[row["start_frame"]:row["start_frame"]+half] = 0
        signal[row["end_frame"]-half:row["end_frame"]] = 0
    radio_emotion.mark(rows, script, planner=radio_tension.plan)
    base = np.column_stack((signal, signal))
    if obstruction:
        obstruction(rows, base)
    out, _, gaps = radio_rhythm.arrange(base, rows, lines, {"takes": [{"start": 0, "end": len(base)}]},
                                        script=script)
    np.testing.assert_array_equal(base[base.any(axis=1)], out[out.any(axis=1)])
    for row in rows:
        row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
    return rows, gaps


class ReceptionTests(unittest.TestCase):
    def test_rehearsal_has_one_take_one_response_and_one_measured_rest(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("kabul-mektubu")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            original = scene._acceptance_letter()["scenes"][0]["lines"]
            self.assertEqual([(t["text"], t["character"]) for t in turns],
                             [(t["text"], t["character"]) for t in original])
            self.assertEqual([t.get("_reception") for t in turns], [None]*4 + ["disbelief", None])
            engine = script["recording"]
            self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]))
            with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
            api.assert_called_once()
            part = api.call_args.args[1]["contents"][0]["parts"][4]
            self.assertEqual(part["text"], "Sen mi yırttın?")
            style = part["speechMetadata"]["style"]
            self.assertIn("Ses rengini koru", style)
            self.assertIn("Şaşkınlık sesinde", style)
            self.assertNotIn("İnanmakta zorlan", style)
            self.assertNotIn("okuldan gelen mektup", style)
            self.assertLessEqual(len(turns[4]["direction"]), 250)
        rows, gaps = studio(script)
        self.assertEqual([g.response for g in gaps if g.line == 5], ["pace_grave_admission"])
        self.assertNotIn("impulse", rows[4])
        self.assertNotIn("response", rows[4])
        clip, = radio_quality.pace_clips(rows)
        self.assertIn("Şaşkınlık", clip)
        self.assertIn("470 ms → 780 ms", clip)
        self.assertIn(f'data-start="{rows[3]["radio_start_ms"]}"', clip)
        event, = [e for e in radio_rhythm.events(gaps, 0) if e["when"] == "dramatic_pause"]
        self.assertEqual(event["end_ms"]-event["start_ms"], 780)

    def test_words_and_first_feeling_guide_an_individual_actor(self):
        for words, feeling, kind, goal in (
                ("Ben seni anlıyorum.", None, "empathy", 650),
                ("Bunu senden hiç beklemezdim.", "sorrow", "hurt", 820),
                ("Bunu bana nasıl yaptın?", None, "hurt", 820),
                ("Sen mi?", "surprise", "disbelief", 780)):
            with self.subTest(words=words):
                script = prepare(example(words, feeling))
                answer = record(script)[1]
                self.assertIn(radio_disclosure.REACTIONS[kind][1], answer["direction"])
                rows, gaps = studio(script)
                self.assertEqual(len(gaps), 1)
                self.assertEqual(rows[1]["pace_turn"]["final_ms"], goal)
                self.assertIn(radio_disclosure.REACTIONS[kind][0], next(radio_quality.pace_clips(rows)))

    def test_writer_hints_only_apply_to_an_unexpected_confession(self):
        for cue, kind in (("İnanmakta zorlan.", "disbelief"), ("Onu anla.", "empathy"),
                          ("Bu sana dokunsun.", "hurt")):
            source = example("Bunu bilmiyordum.", None, cue)
            self.assertEqual(record(prepare(source))[1].get("_reception"), kind)
            for prior in ("known", "suspects"):
                other = example("Bunu bilmiyordum.", None, cue)
                topic = other["scenes"][0]["lines"][0]["knowledge"]["topic"]
                other["knowledge_start"] = [{"name": "Murat", "topic": topic, "state": prior}]
                turn = record(prepare(other))[1]
                self.assertNotIn("_reception", turn)
                self.assertNotIn(cue, turn["direction"])

    def test_only_a_real_matching_admission_and_direct_listener(self):
        for pos, change in (
                (0, {"direction": "İtiraf et."}), (0, {"direction": "Ağır bir gerçeği itiraf et gibi yap."}),
                (0, {"text": "Belki o mektubu ben yırttım."}), (0, {"perspective": "inner"}),
                (0, {"action_frame": "reported"}), (0, {"after": "knock"}), (0, {"pause_ms": 820}),
                (1, {"knowledge": {"topic": "başka konu", "event": "learn"}}), (1, {"text": "Sen mi yazdın?"}),
                (1, {"direction": "Hemen cevap ver."}), (1, {"direction": "Sözünü kes."}),
                (1, {"text": "Bunu zaten biliyordum."}), (1, {"subtext": "deception"}),
                (1, {"emotion": "anger"}), (1, {"before": "knock"})):
            with self.subTest(change=change):
                sample = example()
                sample["scenes"][0]["lines"][pos].update(change)
                self.assertNotIn("_reception", record(prepare(sample))[1])

    def test_no_second_edit_on_breath_word_overlap_early_rest_or_disputed_boundary(self):
        script = prepare(example())
        for obstruction in (
                lambda r, x: x.__setitem__((slice(2*SR-50, 2*SR+50), 1), .025),
                lambda r, x: r[0].update(_word_frames=[[100*MS, 1990*MS]]),
                lambda r, x: r[1].update(_overlap=True),
                lambda r, x: r[1].update(reply_alignment="uncertain"),
                lambda r, x: r[0].update(name="Başka oyuncu"),
                lambda r, x: x.__setitem__(slice(2*SR+440*MS, 2*SR+740*MS), 0)):
            rows, gaps = studio(script, obstruction=obstruction)
            self.assertFalse(gaps)
            self.assertNotIn("_admission_window", rows[1])

    def test_natural_long_silence_is_not_shortened_or_repeated(self):
        script = prepare(example())
        rows, gaps = studio(script, 950)
        self.assertFalse(gaps)
        self.assertEqual(rows[1]["pace_turn"]["final_ms"], 950)
        self.assertEqual(rows[1]["pace_turn"]["status"], "kept")

    def test_temperament_changes_timing_without_changing_the_words(self):
        results = []
        for trait in ("kolay irkilir", "soğukkanlı", "temkinli"):
            src = example()
            src["cast"]["B"]["speech"] = {"surprise": trait}
            script = prepare(src)
            rows, gaps = studio(script, 510)
            self.assertEqual(record(script)[1]["text"], "Sen mi yırttın?")
            self.assertEqual(len(gaps), 1)
            results.append(rows[1]["pace_turn"]["final_ms"])
        self.assertEqual(results, [665, 720, 810])

    def test_old_script_without_reception_style_keeps_its_original_direction(self):
        script = prepare(example("Seni anlıyorum.", None))
        script.pop("reception_style")
        radio_pacing.prepare(script)
        line = script["scenes"][0]["lines"][1]
        self.assertTrue(radio_disclosure.grave(script, line))
        self.assertNotIn("reaction", line["pace_turn"])
        self.assertIn("Sözün ağırlığını hisset.", record(script)[1]["direction"])
