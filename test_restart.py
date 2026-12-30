"""One actor abandons a thought, hesitates, and starts again without saying the secret."""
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
import radio_perception
import radio_quality
import radio_rethink as rt
import scene_rehearsal as scene
from radio_rhythm import MS
from test_address import example
from test_episode import plan, scene as draft
from test_privacy import prepare, record
from test_rethink import freeze, mix, script, take


def sample(kind="tentative", **changes):
    source = scene._scarf()
    line = source["scenes"][0]["lines"][3]
    line.update(restart_tone=kind, **changes)
    return source


def studio(kind="tentative", pause=280):
    s = script("Ben… Hava soğudu.", rt.REDIRECT_NOTE, restart_tone=kind)
    s.update(redirect_style=rt.REDIRECT_STYLE, restart_style=rt.RESTART_STYLE,
             unsaid_style=radio_perception.UNSAID_STYLE)
    freeze(s)
    _, row, base = take(pause)
    row["_word_frames"] = [[0, 690*MS], [(710+pause)*MS, (1150+pause)*MS],
                           [(1240+pause)*MS, len(base)-10*MS]]
    return s, row, base


class RestartTests(unittest.TestCase):
    def test_one_joint_take_one_pivot_and_a_listener_who_notices(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            s, scenes = scene.prepare("atki")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            engine = s["recording"]
            self.assertEqual(pilot.recording_scenes(json.loads(json.dumps(s)), engine["model"]), scenes)
            with (patch.object(pilot_gemini, "generate_content") as api,
                  patch.object(pilot_gemini, "_pcm", return_value=b"")):
                pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], [t["text"] for t in sample()["scenes"][0]["lines"]])
        self.assertEqual([p["speechMetadata"]["speaker"] for p in parts], list("ABABAB"))
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_rethink")], [3])
        self.assertEqual(turns[3]["_rethink"], dict(kind="tentative", after_word=2, target_ms=405))
        self.assertNotIn("_response", turns[3])
        self.assertNotIn("Soruyu geçiştir", turns[3]["direction"])
        self.assertNotIn(rt.REDIRECT_NOTE, turns[3]["direction"])
        self.assertTrue(turns[4]["_heard_unsaid"])
        self.assertIn(radio_perception.UNSAID["invite"].cue, turns[4]["direction"])
        self.assertNotIn("restart_tone", json.dumps(parts))

    def test_every_reading_keeps_identity_diction_and_character_pace(self):
        for kind, spec in rt.RESTARTS.items():
            for pace, change in (("atik", -30), ("akıcı", 0), ("ölçülü", 35)):
                with self.subTest(kind=kind, pace=pace):
                    src = sample(kind)
                    src["cast"]["B"]["speech"] = {"pace": pace}
                    src["cast"]["B"]["name"] = "Bora"
                    for line in src["scenes"][0]["lines"]:
                        if line["character"] == "Murat":
                            line["character"] = "Bora"
                    s = prepare(src)
                    turn = record(s)[3]
                    self.assertEqual(turn["character"], "Bora")
                    self.assertIn(spec.cue, turn["direction"])
                    self.assertIn("Ses rengini koru.", turn["direction"])
                    self.assertTrue(turn["_expressive"])
                    self.assertEqual(turn["_rethink"]["target_ms"], spec.wait_ms+change)
                    self.assertLessEqual(len(turn["direction"]), 250)

    def test_one_pause_and_compact_instruction_fit_a_long_voice_card(self):
        for kind in rt.RESTARTS:
            with self.subTest(kind=kind):
                src = sample(kind, direction=rt.REDIRECT_NOTE+" Bir an dur.")
                t = record(prepare(src))[3]
                self.assertEqual(t["direction"].count("dur."), 1)
                local = "Ece’ye dön ve pencerenin önündeki koltuğun üzerindeki atkıyı göster."
                src = sample(kind, direction=rt.REDIRECT_NOTE+" "+local)
                voice = "Orta yaşlı, tok tınılı ve İstanbul Türkçesiyle doğal konuş."
                src["cast"]["B"]["delivery"] = voice
                direction = record(prepare(src))[3]["direction"]
                self.assertIn(voice, direction)
                self.assertIn(local, direction)
                self.assertIn(rt.BRIEF_RESTART[kind], direction)
                self.assertLessEqual(len(direction), 250)

    def test_misread_ellipsis_correction_quotation_or_sole_word_is_not_enough(self):
        cue = rt.plain(rt.REDIRECT_NOTE)
        for text in ("Ben sana…", "Ben sana… Neyse ki geldin.", "Nasıl desem… Bu atkı sende kalsın.",
                     "Ben sana… Hayır, ona verdim.", "Ben sana… Neyse, boş ver.",
                     "Ben sana… Şey, daha doğrusu gel.", "Ben sana… İyi yolculuklar.",
                     "Ben sa-… Bu atkı sende kalsın.",
                     "Ben sana… Bir de… Hava soğuk.", "Ben sana… Ben sana anlatacağım.",
                     "Ben sana… Şunu ver dedi.", "“Ben sana… Bu atkı sende kalsın.”",
                     "Ben sana… Çabuk kaç!", "Ben sana… Bu atkı…"):
            with self.subTest(text=text):
                self.assertIsNone(rt.redirect(text, cue, "tentative"))
        self.assertIsNone(rt.redirect("Ben… Hava soğuk.", "", "tentative"))
        self.assertIsNone(rt.redirect("Ben… Hava soğuk.", cue))
        self.assertIsNone(rt.redirect("Sabah oldu… Hava soğuk.", "", "gentle"))
        self.assertEqual(rt.redirect("Ben… Hava soğuk.", cue, "gentle"), ("gentle", 1))
        self.assertEqual(rt.redirect("Ben sana… Hava soğuk.", "", "cover"), ("cover", 2))

    def test_no_override_or_listener_response_when_the_reading_was_blocked(self):
        for change in (dict(action_frame="reported"), dict(perspective="inner"),
                       dict(direction=rt.REDIRECT_NOTE+" Tek nefeste söyle."), dict(during="knock"),
                       dict(emotion="anger"), dict(pause_ms=-125), dict(focus_word="atkı"),
                       dict(direction=rt.REDIRECT_NOTE+" Konuyu değiştirme.")):
            with self.subTest(change=change):
                turns = record(prepare(sample(**change)))
                self.assertNotIn("_rethink", turns[3])
                self.assertNotIn("_heard_unsaid", turns[4])
        source = sample()
        source["scenes"][0]["space"] = "telephone"
        self.assertNotIn("_rethink", record(prepare(source))[3])

    def test_old_and_invalid_hints_do_not_recast_the_take(self):
        original = scene.prepare("cay")[0]
        old = record(original)
        self.assertEqual(old[3]["_rethink"]["kind"], "redirect")
        del original["restart_style"]
        self.assertEqual(old, record(original))
        for value in (None, [], "invented", {"secret": "unknown"}):
            with self.subTest(value=value):
                self.assertIsNone(rt.restart({"restart_style": rt.RESTART_STYLE}, dict(restart_tone=value)))
                self.assertNotIn("restart_tone", prepare(sample(value))["scenes"][0]["lines"][3])
        locked = prepare(sample())
        locked["scenes"][0]["lines"][3]["restart_tone"] = "gentle"
        self.assertNotIn("_rethink", record(locked)[3])

    def test_unspoken_information_is_not_disclosed(self):
        from test_knowledge import history, line, play
        lines = [line("B", "Ben sana… Hava soğudu.", "reveal", direction="Sakince söyle."),
                 line("A", "Seni dinliyorum.", "learn")]
        lines[0]["restart_tone"] = "gentle"
        s = play(lines)
        s.update(redirect_style=rt.REDIRECT_STYLE, restart_style=rt.RESTART_STYLE)
        marks, end = pilot.radio_knowledge.track(s, history("known"))
        self.assertEqual(marks, [None, None])
        self.assertEqual(end, history("known"))

    def test_only_the_confirmed_gap_moves_and_the_second_thought_recovers(self):
        for kind, extra in (("tentative", 90), ("cover", 0), ("gentle", 90)):
            with self.subTest(kind=kind):
                s, row, audio = studio(kind)
                out, meta, gaps, shaped = mix(s, row, audio)
                info = row["rethink"]
                self.assertEqual((info["status"], info["added_ms"]), ("shaped", extra))
                self.assertEqual(len(gaps), int(extra > 0))
                self.assertEqual(len(out), len(audio)+extra*MS)
                self.assertEqual(meta["takes"][0]["end"], len(out))
                self.assertEqual(row["_word_frames"][1][0], (990+extra)*MS)
                np.testing.assert_array_equal(out[:700*MS], audio[:700*MS])
                np.testing.assert_array_equal(out[(980+extra)*MS:], audio[980*MS:])
                self.assertFalse(shaped[700*MS:(980+extra)*MS].any())
                self.assertLess(shaped[:700*MS].std(), audio[:700*MS, 0].std())
                start = (980+extra)*MS
                self.assertEqual(shaped[start:start+400*MS].std() > out[start:start+400*MS, 0].std(), kind == "cover")
                np.testing.assert_array_equal(shaped[start+480*MS:], out[start+480*MS:, 0])
                row.update(radio_start_ms=500, radio_end_ms=500+row["end_ms"])
                card, = radio_quality.rethink_clips([row])
                self.assertIn("Sözü değiştirdiği anı dinle", card)
                self.assertIn(f'data-start="380" data-end="{500+700+280+extra+1250}"', card)
                self.assertIn(rt.RESTARTS[kind].label, card)

    def test_unsafe_or_missing_timing_does_not_add_another_pause(self):
        for case in ("breath", "missing", "uncertain", "wrong", "overlap", "long_breath", "long"):
            with self.subTest(case=case):
                s, row, audio = studio(pause=1100 if case.startswith("long") else 280)
                if case in ("breath", "long_breath"):
                    audio[905*MS:920*MS, 1] = .02
                elif case == "missing":
                    row.pop("_word_frames")
                elif case == "uncertain":
                    row["reply_alignment"] = "uncertain"
                elif case == "wrong":
                    row["_word_frames"][0][1] = 790*MS
                elif case == "overlap":
                    row["_overlap"] = True
                out, _, gaps, shaped = mix(s, row, audio)
                if case == "long":
                    self.assertEqual(row["rethink"]["status"], "shortened")
                    self.assertEqual(len(audio)-len(out), 280*MS)
                    self.assertEqual(len(gaps), 1)
                    np.testing.assert_array_equal(audio[audio.any(axis=1)], out[out.any(axis=1)])
                else:
                    self.assertFalse(gaps)
                    np.testing.assert_array_equal(audio, out)
                    np.testing.assert_array_equal(audio[:, 0], shaped)

    def test_short_story_to_single_actor_and_cached_resume(self):
        script, lines = example()
        lines[0]["direction"] = "Yüzüne bak."
        lines[1].update(text="Ben sana… Bu atkı sende kalsın.", direction=rt.REDIRECT_NOTE,
                        restart_tone="tentative")
        payload = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"ada.txt").write_text("Deniz sözünü yarıda bırakıp atkıdan bahsetti.", "utf8")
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
        self.assertIn("restart_tone", writer.call_args.args[1])
        self.assertIn("restart_tone", json.dumps(pilot_writer._strict_schema(writer.call_args.args[3])))
        self.assertEqual(tts.call_args.args[0], lines[1]["text"])
        self.assertIn(rt.RESTARTS["tentative"].cue, tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])

    def test_long_episodes_supply_the_same_contract_for_each_scene(self):
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *[draft(275) for _ in range(4)]]) as writer:
            radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call in writer.call_args_list[1:]:
            self.assertIn("restart_tone", call.args[1])
            self.assertIn("restart_tone", json.dumps(call.args[3]))
