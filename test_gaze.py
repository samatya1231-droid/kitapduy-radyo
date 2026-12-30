"""Averted eyes are not evidence of guilt. One illustrated moment affects only its speaker."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pilot
import pilot_gemini
import pilot_writer
import radio_episode
import radio_face as face
import radio_habits
import radio_quality
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import example as two_lines
from test_episode import plan, scene as draft
from test_privacy import prepare, record
from test_reception import studio


def sample(reason="shyness", **changes):
    source = scene._portrait()
    line = source["scenes"][0]["lines"][4]
    line["averted_gaze"]["reason"] = reason
    line.update(changes)
    return source


class GazeTests(unittest.TestCase):
    def test_one_joint_take_original_dialogue_and_replay(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("portre")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            engine = script["recording"]
            self.assertEqual(pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]), scenes)
            with (patch.object(pilot_gemini, "generate_content") as api,
                  patch.object(pilot_gemini, "_pcm", return_value=b"")):
                pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
        self.assertEqual(api.call_count, 1)
        parts = api.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([part["text"] for part in parts], [t["text"] for t in sample()["scenes"][0]["lines"]])
        self.assertEqual([part["speechMetadata"]["speaker"] for part in parts], list("ABABAB"))
        self.assertEqual([t.get("_gaze") for t in turns], [None]*4+["shyness", None])
        self.assertIn(face.GAZES["shyness"].cue, parts[4]["speechMetadata"]["style"])
        self.assertNotIn("averted_gaze", json.dumps(parts))
        self.assertNotIn("suç", parts[4]["speechMetadata"]["style"].lower())
        self.assertNotIn("guilt", json.dumps(parts))

    def test_reason_and_partner_are_specific_to_the_book(self):
        for reason, spec in face.GAZES.items():
            with self.subTest(reason=reason):
                source = sample(reason)
                source["cast"]["B"]["name"] = "Bora"
                source["cast"]["A"]["name"] = "Aslı"
                lines = source["scenes"][0]["lines"]
                for t in lines:
                    t["character"] = {"Ece": "Aslı", "Murat": "Bora"}[t["character"]]
                lines[4]["averted_gaze"].update(listener="Bora", played=True, rest_ms=4000)
                script = prepare(source)
                turn = record(script)[4]
                self.assertEqual(turn["averted_gaze"], dict(listener="Bora", reason=reason))
                self.assertEqual(turn["_gaze"], reason)
                self.assertTrue(turn["_expressive"])
                self.assertIn(spec.cue, turn["direction"])
                self.assertIn("Ses rengini koru", turn["direction"])
                self.assertLessEqual(len(turn["direction"]), 250)
                self.assertNotIn("Bora", turn["direction"])
                self.assertEqual(studio(script, 340)[0][4]["averted_gaze"]["listener"], "Bora")

    def test_no_double_instruction_or_extra_search(self):
        t = record(prepare(sample(direction="Gözlerini kaçır.")))[4]
        self.assertEqual(t["direction"].count("Gözlerini kaçır."), 1)
        self.assertIn("doğal ritmine dön", t["direction"])
        t = record(prepare(sample(direction="Çekinerek söyle.")))[4]
        self.assertEqual(t.get("_gaze"), "shyness")
        self.assertNotIn("_response", t)

    def test_short_direction_preserves_a_long_actor_card_distance_and_diction(self):
        for kind, reading in face.GAZES.items():
            with self.subTest(reason=kind):
                s = sample(kind, text="Şimdi ben de sizinle gelmek istiyorum.",
                           direction="Kendine bir şans ver.", movement="near")
                delivery = "Orta yaşlı, tok tınılı ve İstanbul Türkçesiyle doğal konuş."
                s["cast"]["A"]["delivery"] = delivery
                script = prepare(s)
                line = record(script)[4]
                cue = line["direction"]
                self.assertEqual(line.get("_gaze"), kind)
                self.assertIn(reading.compact, cue)
                self.assertIn(delivery, cue)
                self.assertIn("Yakından, net konuş.", cue)
                self.assertIn("Ses rengini koru.", cue)
                self.assertIn("«ben de» iki kelime", cue)
                self.assertLessEqual(len(cue), 250)
                self.assertEqual(cue, record(json.loads(json.dumps(script)))[4]["direction"])

    def test_no_inference_from_words_alone_or_conflicting_direction(self):
        for change in (dict(averted_gaze=None, direction="Gözlerini kaçır."),
                       dict(averted_gaze=None, emotion="shame"),
                       dict(averted_gaze=None, text="Gözlerimi kaçırdım. Çok utanmıştım."),
                       dict(averted_gaze={"listener": "Murat"}), dict(averted_gaze=["guilt"]),
                       dict(averted_gaze=dict(reason="liar", listener="Murat")),
                       dict(averted_gaze=dict(reason=[], listener="Murat")),
                       dict(averted_gaze=dict(reason="guilt", listener="Ece")),
                       dict(averted_gaze=dict(reason="shyness", listener="Zeynep")),
                       dict(face_reaction=dict(listener="Murat", expression="smile", after_word="çizdim")),
                       dict(direction="Gözlerinin içine bak."), dict(direction="Gözlerini kaçırma."),
                       dict(direction="Tonunu değiştirme."), dict(direction="Şaka yap."),
                       dict(perspective="inner"), dict(action_frame="reported"), dict(emotion="anger"),
                       dict(movement="turn_away"), dict(pause_ms=-150), dict(text="Orada dur, dedi bana.")):
            with self.subTest(change=change):
                s = prepare(sample(**change))
                self.assertNotIn("averted_gaze", s["scenes"][0]["lines"][4])
                self.assertNotIn("_gaze", record(s)[4])

    def test_require_a_live_visible_partner_and_protect_older_recordings(self):
        for key in ("phone", "room", "overlap", "cast", "past", "behind", "legacy"):
            with self.subTest(key=key):
                s = sample()
                room = s["scenes"][0]
                lines = room["lines"]
                if key == "phone":
                    room["space"] = "telephone"
                elif key == "room":
                    lines[3]["space"] = "street"
                elif key == "overlap":
                    lines[3]["pause_ms"] = -150
                elif key == "cast":
                    s["cast"]["C"] = dict(name="Aslı", delivery="Net konuş.")
                    lines[0]["character"] = "Aslı"
                elif key == "past":
                    lines[3]["action_frame"] = "reported"
                elif key == "behind":
                    lines[3]["movement"] = "behind_door"
                s = prepare(s)
                if key == "legacy":
                    del s["gaze_style"]
                self.assertNotIn("_gaze", record(s)[4])
                self.assertNotIn("averted_gaze", studio(s, 320)[0][4])

    def test_one_bounded_pause_adapts_to_local_pulse_and_links_the_exchange(self):
        for reason, target in (("shyness", 385), ("shame", 465), ("guilt", 470)):
            with self.subTest(reason=reason):
                script = prepare(sample(reason))
                with patch("radio_cadence.pulse_at", return_value=(200, True, True)):
                    rows, gaps = studio(script, 340)
                row = rows[4]
                self.assertEqual(row["emotional_pause"], dict(kind="emotion_gaze_"+reason,
                                                             recorded_ms=340, duration_ms=target))
                self.assertEqual(len([g for g in gaps if g.line == 5]), 1)
                self.assertTrue(row["_keep_air"])
                row["averted_gaze"]["listener"] = rows[3]["name"] = "Murat <b>"
                clip, = radio_quality.gaze_clips(rows)
                self.assertIn("Murat &lt;b&gt;", clip)
                self.assertIn(f'data-start="{rows[3]["radio_start_ms"]-120}"', clip)
                self.assertIn(f'data-end="{row["radio_end_ms"]}"', clip)
                self.assertIn(f"340 ms → {target} ms", clip)
        for pulse, expected in ((160, 445), (250, 490)):
            with patch("radio_cadence.pulse_at", return_value=(pulse, True, True)):
                rows, _ = studio(prepare(sample("shame")), 370)
            self.assertEqual(rows[4]["emotional_pause"]["duration_ms"], expected)

    def test_leave_breaths_early_hesitation_effects_and_unsafe_boundaries_intact(self):
        for case, gap in (("short", 90), ("long", 700), ("uncertain", 310), ("word", 320),
                          ("effect", 300), ("breath", 300), ("already", 300), ("overlap", 310),
                          ("new_scene", 300), ("other_person", 300), ("estimated", 300)):
            with self.subTest(case=case):
                script = prepare(sample("guilt"))
                if case == "effect":
                    script["scenes"][0]["lines"][3]["after"] = "knock"

                def obstruct(rows, base):
                    if case == "breath":
                        base[8*SR-65:8*SR+65, 1] = .035
                    if case == "uncertain":
                        rows[4]["reply_alignment"] = "uncertain"
                    if case == "word":
                        rows[4]["_word_frames"][0][0] = 0
                    if case == "already":
                        base[8*SR+490*MS:8*SR+830*MS] = 0
                    if case == "overlap":
                        rows[4]["_overlap"] = True
                    if case == "new_scene":
                        rows[4]["scene"] = 2
                    if case == "other_person":
                        rows[3]["name"] = "Can"
                    if case == "estimated":
                        rows[4]["boundary"] = "tahmini"
                        rows[4].pop("_word_frames")

                rows, gaps = studio(script, gap, obstruct)
                self.assertNotIn("emotional_pause", rows[4])
                self.assertFalse(any(g.response.startswith("emotion_gaze_") for g in gaps))
                self.assertIn("ek ara verilmedi", next(radio_quality.gaze_clips(rows)))

    def test_short_story_to_tts_and_cached_resume(self):
        script, lines = two_lines()
        lines[0]["direction"] = "Yanıtını bekle."
        lines[1].update(text="O mektubu ben sakladım.", direction="Gerçeği söyle.",
                        averted_gaze=dict(listener="Can", reason="guilt"))
        payload = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"ada.txt").write_text("Deniz suçluluk duyup gözlerini Can’dan kaçırdı.", "utf8")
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
        self.assertIn("averted_gaze", writer.call_args.args[1])
        self.assertIn("averted_gaze", json.dumps(pilot_writer._strict_schema(writer.call_args.args[3])))
        self.assertEqual(tts.call_args.args[0], lines[1]["text"])
        self.assertIn(face.GAZES["guilt"].cue, tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])

    def test_all_episode_scenes_receive_the_same_contract(self):
        for guide in (radio_habits.PLAN, radio_habits.WRITE):
            self.assertIn("Bakıştan suçluluk veya yalan çıkarma", guide)
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *[draft(275) for _ in range(4)]]) as writer:
            radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call in writer.call_args_list[1:]:
            self.assertIn("averted_gaze", call.args[1])
            self.assertIn("averted_gaze", json.dumps(call.args[3]))
