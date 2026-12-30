"""Guarded answers from script to studio."""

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
import radio_pause
import radio_phrasing
import radio_quality
import radio_subtext as acting
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import example, record
from test_episode import plan, scene as draft
from test_hidden_pause import dry
from test_privacy import prepare


def sample(**changes):
    source = scene._receipt()
    source["scenes"][0]["lines"][3].update(changes)
    return source


class DeceptionTests(unittest.TestCase):
    def test_one_take_two_readings_then_returns_to_normal(self):
        script, stages = scene.prepare("makbuz")
        take, = stages[0]["lines"]
        turns = take["turns"]
        engine = script["recording"]
        self.assertEqual(pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]), stages)
        with (patch.object(pilot_gemini, "generate_content") as api,
              patch.object(pilot_gemini, "_pcm", return_value=b"")):
            pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [t["text"] for t in sample()["scenes"][0]["lines"]])
        self.assertEqual([p["speechMetadata"]["speaker"] for p in parts], list("ABABAB"))
        self.assertEqual([t.get("_deception") for t in turns], [None, "composed", None, "hesitant", None, None])
        self.assertIn("biraz fazla ölçülü", turns[1]["direction"])
        self.assertIn("kısacık duraksayıp toparlan", turns[3]["direction"])
        self.assertTrue(all("Ses rengini koru" in t["direction"] and len(t["direction"]) <= 250 for t in turns))
        lines = script["scenes"][0]["lines"]
        self.assertNotIn("hesitation_after", lines[1])
        self.assertEqual(lines[3]["hesitation_after"], 2)
        self.assertFalse(any(t.get("concealment") for t in lines))
        rows = []
        for i in (1, 3):
            row = dict(name="Murat", scene=1, line=i+1, radio_start_ms=i*2000, radio_end_ms=(i+1)*2000)
            acting.mark(row, lines[i], script)
            rows.append(row)
        cards = list(radio_quality.subtext_clips(rows, {}))
        self.assertEqual(len(cards), 2)
        for note in acting.DECEPTIONS.values():
            self.assertIn(note.label, "".join(cards))

    def test_only_a_confirmed_live_answer_gets_the_extra_direction(self):
        for change in (dict(subtext=None), dict(subtext="shame"), dict(deception_tone=[]),
                       dict(deception_tone="invented"), dict(action_frame="reported"),
                       dict(perspective="inner"), dict(text="O da ne?"), dict(during="knock"),
                       dict(text="Bilmiyorum. Ona bir sor."), dict(direction="İçtenlikle söyle."),
                       dict(text="“O mu? O başka bir şey.”"), dict(pause_ms=-120), dict(emotion="anger")):
            with self.subTest(change=change):
                script = prepare(sample(**change))
                self.assertNotIn("deception_delivery", script["scenes"][0]["lines"][3])
                self.assertNotIn("_deception", record(script)[3])
        raw = sample()
        raw["scenes"][0]["space"] = "telephone"
        self.assertNotIn("_deception", record(prepare(raw))[3])
        raw = sample()
        raw["cast"]["C"] = dict(name="Zeynep", voice_type="female", delivery="Genç, doğal konuş.")
        raw["scenes"][0]["lines"].insert(0, scene.turn("Zeynep", "Bu dosya kimin?", "Dosyaya bak."))
        script = pilot_gemini._prepare_performances(raw)
        script.update(deception_style=acting.DECEPTION_STYLE, hesitation_style=acting.HESITATION_STYLE,
                      subtext_style=acting.STYLE)
        acting.prepare(script)
        acting.prepare_hesitations(script)
        self.assertFalse(any(t.get("deception_delivery") for t in script["scenes"][0]["lines"]))

    def test_verified_denial_still_belongs_to_the_same_listener(self):
        for tone in acting.DECEPTIONS:
            raw = scene._key()
            raw["scenes"][0]["lines"][3]["deception_tone"] = tone
            script = prepare(raw)
            line = script["scenes"][0]["lines"][3]
            turns = record(script)
            turn = turns[3]
            self.assertTrue(turn["_concealed"])
            self.assertTrue(turns[4]["_heard_denial"])
            self.assertEqual(turn["_deception"], tone)
            self.assertEqual(line["concealment"], dict(source=3, listener="Ece", played=True))
            self.assertNotIn("kasayı açan kişi", turn["direction"])
            self.assertEqual(line["undertone_manner"], acting.CONCEALED)
            row = {}
            acting.mark(row, line, script)
            self.assertTrue(row["verified_denial"])
            self.assertEqual(row["subtext_manner"], tone)
            self.assertEqual("hesitation_after" in row, tone == "hesitant")
            self.assertEqual(script.get("knowledge_end"), scene.prepare("anahtar")[0].get("knowledge_end"))

    def test_writer_cannot_forge_a_take_and_a_missing_cue_is_not_mixed(self):
        raw = sample(_deception="hesitant", deception_delivery={"tone": "composed", "played": True})
        cleaned = pilot_gemini._prepare_performances(raw)["scenes"][0]["lines"][3]
        self.assertNotIn("_deception", cleaned)
        self.assertNotIn("deception_delivery", cleaned)
        long_cue = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
        script = prepare(sample(direction=long_cue))
        line = script["scenes"][0]["lines"][3]
        self.assertFalse(line["deception_delivery"]["played"])
        self.assertNotIn("_deception", record(script)[3])
        self.assertIsNone(acting.reading(line, script, None, studio=True))

    def test_legacy_replay_and_repeated_tells(self):
        script = prepare(sample())
        del script["deception_style"]
        self.assertTrue(all("_deception" not in t for t in record(script)))
        self.assertNotIn("_deception", record(prepare(sample(deception_tone="composed")))[3])

    def test_only_a_word_aligned_clean_pause_grows_and_never_past_the_cap(self):
        for quiet, expected in ((180, 60), (195, 50), (210, 0), (460, 0)):
            _, rows, lines, base = dry("deception", quiet=quiet)
            row = rows[0]
            row.update(subtext="deception", subtext_manner="hesitant", hesitation_after=1, mode="scene")

            def added():
                return [extra//MS for _, _, _, extra in radio_pause.hesitations(rows, lines, base, [])]

            self.assertEqual(added(), [])
            row["_word_frames"] = [[0, SR], [(1000+quiet)*MS, 1500*MS], [1550*MS, 1850*MS], [1900*MS, 3*SR]]
            self.assertEqual(added(), [expected] if expected else [])
            row["reply_alignment"] = "uncertain"
            self.assertEqual(added(), [])
            row.pop("reply_alignment")
            base[SR+90*MS, 1] = .02
            self.assertEqual(added(), [])

    def test_only_edges_of_a_verified_break_change_level(self):
        samples = np.full(4*SR, .125, dtype=np.float32)
        spans = [(0, SR), (1235*MS, 2*SR), (3*SR, 4*SR)]
        for tone in acting.DECEPTIONS:
            row = dict(subtext="deception", subtext_manner=tone,
                       _phrasing=("subtext", spans))
            np.testing.assert_array_equal(radio_phrasing.shape(samples, row, SR), samples)
        row.update(subtext_manner="hesitant", hesitation=dict(start_ms=1000, duration_ms=235))
        shaped = radio_phrasing.shape(samples, row, SR)
        self.assertLess(shaped[:SR].min(), .125)
        self.assertGreater(shaped[1235*MS:2*SR].max(), .125)
        np.testing.assert_array_equal(samples[SR:1235*MS], shaped[SR:1235*MS])
        np.testing.assert_array_equal(samples[2*SR:], shaped[2*SR:])

    def test_short_story_to_single_actor_and_cached_resume(self):
        script, lines = example()
        lines[0].update(text="Para sende mi?", direction="Yüzüne bak.")
        lines[1].update(text="Hayır, para çekmecede.", direction="Cevap ver.",
                        subtext="deception", deception_tone="composed")
        payload = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"ada.txt").write_text("Can parayı sakladı. Soran Deniz'e yalan söyledi.", "utf8")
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
        self.assertIn("deception_tone", writer.call_args.args[1])
        self.assertIn("deception_tone", json.dumps(pilot_writer._strict_schema(writer.call_args.args[3])))
        self.assertEqual(tts.call_args.args[0], lines[1]["text"])
        self.assertIn(acting.DECEPTIONS["composed"].cue, tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])

    def test_long_episodes_supply_the_same_contract_for_each_scene(self):
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *[draft(275) for _ in range(4)]]) as writer:
            radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call in writer.call_args_list[1:]:
            self.assertIn("deception_tone", call.args[1])
            self.assertIn("deception_tone", json.dumps(call.args[3]))
