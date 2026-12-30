"""A listener's private doubt is neither proof of a lie nor a public challenge."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_writer
import radio_episode
import radio_perception as sense
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_tension
import radio_timbre
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import example, mix, record
from test_cadence import pair
from test_episode import plan, scene as draft
from test_knowledge import line
from test_perception import stage


def exchange(text="Anlıyorum.", **fields):
    return [line("B", "Anahtar hep bende durur.", direction="Elini cebine götür."),
            dict(line("A", text, direction="Yüzüne bak.", notices="hidden_doubt"), **fields)]


def direct(*parts):
    script = stage(*parts)
    script["hidden_doubt_style"] = sense.DOUBT_STYLE
    sense.prepare(script, planner=radio_tension.plan)
    sense.freeze(script, pilot.recording_scenes(script, "single"))
    return script


class HiddenDoubtTests(unittest.TestCase):
    def test_identical_words_and_voice_only_second_answer_holds_back(self):
        script, stages = scene.prepare("kopru")
        take, = stages[0]["lines"]
        turns = take["turns"]
        engine = script["recording"]
        self.assertEqual(pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]), stages)
        with (patch.object(pilot_gemini, "generate_content") as api,
              patch.object(pilot_gemini, "_pcm", return_value=b"")):
            pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [t["text"] for t in scene._bridge()["scenes"][0]["lines"]])
        self.assertEqual([p["speechMetadata"]["speaker"] for p in parts], list("BABABA"))
        self.assertEqual(parts[1]["text"], parts[3]["text"])
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_hidden_doubt")], [3])
        cue = sense.HIDDEN_DOUBT["hidden_doubt"].cue
        self.assertIn(cue, parts[3]["speechMetadata"]["style"])
        self.assertNotIn(cue, parts[1]["speechMetadata"]["style"])
        self.assertTrue(all(len(t["direction"]) <= 250 and "Ses rengini koru" in t["direction"] for t in turns))
        self.assertEqual(turns[3]["perception"], dict(source=3, kind="hidden_doubt", played=True))
        self.assertEqual(record(script)[3]["direction"], turns[3]["direction"])

    def test_a_listener_may_doubt_an_honest_claim_without_changing_trust_or_facts(self):
        for text, kind in (("Anlıyorum.", "hidden_doubt"), ("Pekâlâ.", "hidden_doubt"),
                           ("Can, demek öyle.", "hidden_doubt"), ("Peki, devam edin.", "polite_doubt"),
                           ("Elbette efendim.", "polite_doubt"), ("Sizi dinliyorum.", "polite_doubt")):
            with self.subTest(text=text):
                lines = exchange(text)
                s = direct(lines)
                self.assertEqual(lines[1].get("perception"), dict(source=1, kind=kind, played=True))
                self.assertNotIn("undertone", lines[0])
                self.assertIn(sense.HIDDEN_DOUBT[kind].cue, record(s)[1]["direction"])
                self.assertFalse(s.get("knowledge_end") or s.get("trust_end"))
                self.assertFalse(any(t.get("insight") or t.get("concealment") for t in lines))

    def test_no_inference_from_text_a_lie_or_the_audiences_knowledge(self):
        for tag in (None, "miss", "probe", "tact", "comfort"):
            lines = exchange(notices=tag)
            lines[0].update(subtext="deception", deception_tone="hesitant")
            self.assertNotIn("_hidden_doubt", record(direct(lines))[1])
        raw = scene._bridge()
        raw["scenes"][0]["lines"][3].update(notices=["hidden_doubt"], _hidden_doubt="hidden_doubt",
                                             perception=dict(kind="hidden_doubt", source=3, played=True))
        clean = pilot_gemini._prepare_performances(raw)["scenes"][0]["lines"][3]
        self.assertFalse(set(clean) & {"notices", "perception", "_hidden_doubt"})

    def test_explicit_direction_questions_and_incompatible_acting_win(self):
        for change in (dict(direction="Sözüne inan."), dict(direction="İçtenlikle onayla."),
                       dict(direction="Hemen cevap ver."), dict(direction="Alay et."), dict(during="knock"),
                       dict(knowledge={"event": "learn", "topic": "anahtar"}), dict(emotion="anger"),
                       dict(perspective="inner"), dict(action_frame="reported"), dict(space="telephone"),
                       dict(pause_ms=-50), dict(subtext="deception"), dict(text="Sana inanmıyorum."),
                       dict(text="Peki?"), dict(text="Anlıyorum ama bu bir yalan."), dict(text="“Anlıyorum.”")):
            with self.subTest(change=change):
                lines = exchange(**change)
                self.assertNotIn("_hidden_doubt", record(direct(lines))[1])

    def test_linked_only_to_an_addressed_live_statement_once_per_pair_per_scene(self):
        for change in (dict(text="Emin misin?"), dict(action_frame="reported"), dict(after="knock"),
                       dict(pause_ms=750), dict(speaker="N"), dict(speaker="A")):
            lines = exchange()
            lines[0].update(change)
            direct(lines)
            self.assertNotIn("perception", lines[1])
        lines = exchange()
        direct([lines[0]], [lines[1]])
        self.assertNotIn("perception", lines[1])
        lines = exchange() + [line("C", "Gidelim.")]
        direct(lines)
        self.assertNotIn("perception", lines[1])
        s = direct(exchange()+exchange(), exchange())
        self.assertEqual([i for i, t in enumerate(record(s)) if t.get("_hidden_doubt")], [1, 5])

    def test_crowded_direction_and_old_recordings_skip_the_studio_contour(self):
        lines = exchange(direction=("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + ".")
        script = direct(lines)
        self.assertFalse(lines[1]["perception"]["played"])
        self.assertIsNone(sense.reading(lines[1], script, studio=True))
        self.assertNotIn("perception", mix(script)[2][1])
        s = direct(exchange())
        del s["hidden_doubt_style"]
        self.assertNotIn("_hidden_doubt", record(s)[1])
        self.assertNotIn("perception", mix(s)[2][1])

    def test_measured_stereo_gap_and_protected_breath_or_unverified_words(self):
        for text, budget in (("Anlıyorum.", 75), ("Peki, devam edin.", 60)):
            lines = exchange(text)
            script = direct(lines)
            for case, gap, extra in (("clean", 200, budget), ("cap", 300, 60), ("enough", 420, 0),
                                     ("breath", 200, 0), ("missing", 200, 0), ("wrong", 200, 0),
                                     ("uncertain", 200, 0), ("short", 105, 0)):
                with self.subTest(case=case, text=text):
                    base, rows, _, meta = pair(lines[0]["text"], text, gap=gap)
                    for row, t in zip(rows, lines, strict=True):
                        row["name"] = t["character"]
                    rows[0]["_word_frames"] = [[j*170*MS, (j+1)*170*MS] for j in range(4)]
                    rows[1]["_word_frames"] = [[(245+j*180)*MS, (410+j*180)*MS] for j in range(len(text.split()))]
                    if case == "breath":
                        base[SR-30:SR+30, 1] = .02
                    if case == "uncertain":
                        rows[1]["reply_alignment"] = "uncertain"
                    if case == "missing":
                        del rows[1]["_word_frames"]
                    if case == "wrong":
                        rows[0]["_word_frames"][-1][-1] = SR
                    out, timing, gaps = radio_rhythm.arrange(base, rows, lines, meta, script=script)
                    self.assertEqual(len(out)-len(base), extra*MS)
                    self.assertEqual(len(out), timing["takes"][-1]["end"])
                    self.assertEqual([g.response for g in gaps], ["hidden_doubt"] if extra else [])
                    np.testing.assert_array_equal(base[base.any(axis=1)], out[out.any(axis=1)])

    def test_studio_preserves_the_voice_and_review_contains_the_statement(self):
        lines = exchange()
        s = direct(lines)
        base, out, rows, gaps = mix(s, gap=200)
        self.assertFalse(gaps)
        self.assertTrue(radio_timbre.expressive(rows[1]))
        self.assertFalse(set(rows[1]) & {"address", "response", "subtext", "handoff"})
        np.testing.assert_array_equal(base, out)
        row = rows[1]
        samples = out[row["start_frame"]:row["end_frame"], 0]
        row["_phrasing"] = "perception", [(0, len(samples))]
        np.testing.assert_array_equal(samples, radio_phrasing.shape(samples, row, SR))
        row["boundary"] = "tek"
        shaped = radio_phrasing.shape(samples, row, SR)
        db = 20*np.log10(shaped[samples != 0]/samples[samples != 0])
        self.assertAlmostEqual(float(db.min()), -.20, delta=.02)
        self.assertLess(float(db.max()), .01)
        for i, r in enumerate(rows):
            r.update(radio_start_ms=1000+i*1800, radio_end_ms=2550+i*1800)
        card, = radio_quality.perception_clips(rows, {})
        self.assertIn("Kuşkusunu saklıyor", card)
        self.assertIn('data-start="920"', card)

    def test_short_story_to_single_actor_and_cached_resume(self):
        script, lines = example()
        lines[0].update(text="Para çekmecede.", direction="Yüzüne bak.")
        lines[1].update(text="Anlıyorum.", direction="Cevap ver.",
                        notices="hidden_doubt")
        payload = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"ada.txt").write_text("Deniz çekmeceyi işaret etti. Can ona inanmadığını gizledi.", "utf8")
            args = ("ada.txt", 2, False, root/"state", root/"out")
            with (patch.object(pilot, "ROOT", root),
                  patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}),
                  patch.object(pilot_gemini, "request_json", return_value=payload) as writer,
                  patch.object(pilot, "speak", return_value=b"12") as tts,
                  patch.object(pilot, "verify"), patch.object(pilot, "render")):
                pilot.run(*args)
                pilot.run(*args, resume=True)
            built = json.loads((root/"out"/"senaryo.json").read_text("utf8"))
        self.assertEqual(writer.call_count, 1)
        self.assertEqual(tts.call_count, 2)
        self.assertIn("hidden_doubt", writer.call_args.args[1])
        self.assertIn("hidden_doubt", json.dumps(pilot_writer._strict_schema(writer.call_args.args[3])))
        self.assertEqual(tts.call_args.args[0], lines[1]["text"])
        self.assertIn(sense.HIDDEN_DOUBT["hidden_doubt"].cue, tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])

    def test_long_episodes_supply_the_same_contract_for_each_scene(self):
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *[draft(275) for _ in range(4)]]) as writer:
            radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call in writer.call_args_list[1:]:
            self.assertIn("hidden_doubt", call.args[1])
            self.assertIn("hidden_doubt", json.dumps(call.args[3]))
