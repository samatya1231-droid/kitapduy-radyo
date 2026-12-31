"""The speaker notices one expression, without changing the dialogue or voice."""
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
import radio_breath
import radio_face as face
import radio_pause
import radio_phrasing
import radio_quality
import radio_tone
import scene_rehearsal as scene
from radio_score import SR
from test_address import example, record
from test_episode import plan, scene as draft
from test_line_arc import audio_case
from test_privacy import prepare


def sample(**changes):
    script = scene._announcement()
    script["scenes"][0]["lines"][4].update(changes)
    return script


def audio():
    signal, row, line = audio_case()
    row.pop("emotion_arc")
    row.pop("acting")
    line = dict(text="Beni seçtiler! Birlikte soralım, vakit var.",
                face_reaction=dict(listener="Can", after_word="seçtiler", expression="downcast", cut=1))
    face.mark({"face_style": face.STYLE}, [row], [line])
    return signal, row, line


class FaceTests(unittest.TestCase):
    def test_visible_hurt_replaces_generic_regret_in_one_take_without_rewriting(self):
        self.assertIn("harsh + downcast", face.GUIDE)
        for habit in ("keskin", "kontrollü", "tutuk", "telaşlı"):
            with self.subTest(habit=habit):
                data = scene._broken_pen()
                data["cast"]["B"]["speech"]["anger"] = habit
                script = prepare(data)
                turns = record(script)
                self.assertEqual([t["text"] for t in turns], [t["text"] for t in data["scenes"][0]["lines"]])
                self.assertEqual([i for i, t in enumerate(turns) if t.get("_face")], [3])
                cue = turns[3]["direction"]
                self.assertIn("Ses rengini koru.", cue)
                self.assertIn("«mahvediyorsun»", cue)
                self.assertIn(face._REGRET[habit][0], cue)
                self.assertLessEqual(len(cue), 250)
                self.assertNotIn("rethink", script["scenes"][0]["lines"][3])
                self.assertEqual(turns, record(json.loads(json.dumps(script))))
        script, scenes = scene.prepare("kirik-kalem")
        take, = scenes[0]["lines"]
        self.assertEqual(len(take["turns"]), 6)
        self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), script["recording"]["model"]))

    def test_do_not_assume_regret_from_a_glance_or_a_question(self):
        for tail in ("Bunu söylememeliydim mi?", "Bunu söylememeliydim ama hak ettin.",
                     "Keşke biraz düşünseydin.", "Başka ne bekliyordun?", "Pişman değilim."):
            with self.subTest(tail=tail):
                data = scene._broken_pen()
                data["scenes"][0]["lines"][3]["text"] = "Sen her şeyi mahvediyorsun! " + tail
                self.assertNotIn("_face", record(prepare(data))[3])
        for blocked in ("other_room", "hidden", "past", "overlap", "other_listener"):
            with self.subTest(blocked=blocked):
                data = scene._broken_pen()
                lines = data["scenes"][0]["lines"]
                if blocked == "other_room":
                    lines[2]["space"] = "telephone"
                elif blocked == "hidden":
                    lines[2]["movement"] = "turn_away"
                elif blocked == "past":
                    lines[3]["action_frame"] = "reported"
                elif blocked == "overlap":
                    lines[2]["pause_ms"] = -40
                else:
                    lines[3]["face_reaction"]["listener"] = "Murat"
                self.assertNotIn("_face", record(prepare(data))[3])

    def test_regret_uses_only_verified_silence_and_never_pads_a_breath(self):
        script, _ = scene.prepare("kirik-kalem")
        line = script["scenes"][0]["lines"][3]
        ms = SR // 1000
        for case in ("clean", "breath", "uncertain", "overlap", "unmarked", "long", "music", "wrong_word"):
            with self.subTest(case=case):
                stop = 800 + (465 if case == "long" else 240)
                signal = np.full(((stop+450)*ms, 2), .04)
                signal[800*ms:stop*ms] = 0
                frames = [[i*ms, (i+200)*ms] for i in (0, 200, 400, 600, stop, stop+200)]
                row = dict(mode="scene", line=4, start_frame=0, end_frame=len(signal), _word_frames=frames)
                face.mark(script, [row], [line])
                if case == "breath":
                    signal[915*ms:935*ms, 1] = .015
                elif case == "uncertain":
                    row["reply_alignment"] = "uncertain"
                elif case == "overlap":
                    row["_overlap"] = True
                elif case == "unmarked":
                    row.pop("_word_frames")
                elif case == "music":
                    row["music_cue"] = "start"
                elif case == "wrong_word":
                    frames[3][1] += 30*ms
                changes = list(radio_pause.reconsider([row], [line], signal, []))
                self.assertEqual(changes, [(4, 800*ms, stop*ms, 90*ms)] if case == "clean" else [])
                info = row["face_reaction"]["remorse"]
                if case in ("clean", "long"):
                    self.assertEqual(info["duration_ms"], 330 if case == "clean" else 465)
                else:
                    self.assertNotIn("duration_ms", info)

    def test_rehearsal_keeps_both_turns_in_the_same_voice_and_take(self):
        script, scenes = scene.prepare("ikinci-fincan")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns],
                         [t["text"] for t in scene._second_cup()["scenes"][0]["lines"]])
        self.assertEqual([t.get("_face") for t in turns], [None, None, None, "downcast", None, "smile"])
        for i, opening, word in [(3, "teasing", "hatırladın"), (5, "guarded", "bilmiyordum")]:
            t = turns[i]
            self.assertEqual(t["speaker"], "B")
            self.assertEqual(t["face_reaction"]["opening"], opening)
            self.assertEqual(t["direction"].count(face.TURNS[opening].start), 1)
            self.assertIn("«"+word+"»", t["direction"])
            self.assertIn(face.TURNS[opening].restrained, t["direction"])
            self.assertIn("Ses rengini koru.", t["direction"])
            self.assertLessEqual(len(t["direction"]), 250)
        again = pilot.recording_scenes(json.loads(json.dumps(script)), script["recording"]["model"])
        self.assertEqual(scenes, again)
        script.pop("face_turn_style")
        legacy = record(script)[3]
        self.assertIn(face.READINGS["downcast"].cue, legacy["direction"])
        self.assertNotIn("Şakayla başla.", legacy["direction"])

    def test_partner_reaction_needs_both_the_expression_and_an_opening(self):
        schema = pilot_writer._strict_schema(face.SCHEMA)["properties"]["opening"]["anyOf"]
        self.assertEqual(set(schema[0]["enum"]), set(face.TURNS))
        self.assertIn({"type": "null"}, schema)
        for key, change in face.TURNS.items():
            for initial, explicit in [(change.start, None), ("Ona bak.", key)]:
                with self.subTest(key=key, initial=initial):
                    text, word = ("Her şeyi mahvettin! Bunu söylememeliydim.", "MAHVETTİN") if key == "harsh" else (
                        "Hazırlık bitti. Artık yola çıkabiliriz.", "BİTTİ")
                    note = dict(listener="Murat", expression=change.expression, opening=explicit, after_word=word)
                    data = sample(text=text, direction=initial, face_reaction=note)
                    data["cast"]["A"]["speech"] = {"pace": "akıcı"}
                    script = prepare(data)
                    directed = record(script)[4]
                    self.assertEqual(directed["direction"].count(change.start), 1)
                    self.assertIn(change.change, directed["direction"])
                    self.assertEqual(directed["face_reaction"]["opening"], key)
                    self.assertNotIn("hurt", script["scenes"][0]["lines"][5])
        plain_script = prepare(sample(direction="Ona bak."))
        ordinary = record(plain_script)[4]
        self.assertIn(face.READINGS["downcast"].cue, ordinary["direction"])
        self.assertNotIn("opening", ordinary["face_reaction"])
        self.assertNotIn("_face", record(prepare(sample(direction="Şakayla başla.", face_reaction=None)))[4])

    def test_playful_opening_never_bypasses_visibility_or_competing_directions(self):
        for change in ("hidden", "elsewhere", "disguise", "wrong_name", "overlap", "past", "wrong_pair",
                       "bad_opening", "conflict", "phone", "sarcasm", "ambiguous_word", "inner"):
            with self.subTest(change=change):
                data = scene._second_cup()
                lines = data["scenes"][0]["lines"]
                turn = lines[3]
                note = turn["face_reaction"]
                if change == "hidden":
                    lines[2]["movement"] = "turn_away"
                elif change == "elsewhere":
                    lines[2]["space"] = "stone_corridor"
                elif change == "disguise":
                    turn["direction"] = "Şakayla başla. Sesini değiştir."
                elif change == "wrong_name":
                    note["listener"] = "Bora"
                elif change == "overlap":
                    lines[2]["pause_ms"] = -80
                elif change == "past":
                    turn["action_frame"] = "reported"
                elif change == "wrong_pair":
                    note["expression"] = "afraid"
                elif change == "bad_opening":
                    note["opening"] = ["teasing"]
                elif change == "conflict":
                    turn["smile_hint"] = "warm"
                elif change == "phone":
                    data["scenes"][0]["space"] = "telephone"
                elif change == "sarcasm":
                    turn["direction"] = "Şakayla başla. Alay et."
                elif change == "ambiguous_word":
                    turn["text"] = "Sonunda beni hatırladın. Bugün hatırladın."
                else:
                    turn["perspective"] = "inner"
                self.assertNotIn("_face", record(prepare(data))[3])

    def test_review_jumps_to_the_two_verified_words_only(self):
        x, row, line = audio()
        line["face_reaction"].update(opening="teasing", word_index=77, change_ms=31000)
        face.mark(dict(face_style=face.STYLE, face_turn_style=face.TURN_STYLE), [row], [line])
        change = row["face_reaction"]
        self.assertEqual(change["word_index"], 2)
        self.assertNotIn("change_ms", change)
        clock = row["_clock"]
        left, right = clock[1:3]
        clock[1] = (*left[:4], "speech")
        face.stamp([row], 100)
        self.assertNotIn("change_ms", change)
        clock[1] = left
        face.stamp([row], 100)
        self.assertEqual(change["change_ms"], 100+round((left[3]+right[2])*500/SR))
        row.update(radio_start_ms=100, radio_end_ms=100+round(1000*len(x)/SR))
        card, = radio_quality.line_arc_clips([row])
        self.assertIn("Ton değişimini dinle", card)
        self.assertIn(face.TURNS["teasing"].label, card)

    def test_one_take_change_of_tone_at_the_right_word_and_identical_replay(self):
        script, scenes = scene.prepare("ilan")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in sample()["scenes"][0]["lines"]])
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertEqual([t.get("_face") for t in turns], [None]*4+["downcast", None])
        self.assertIn("Sevinçle başla.", turns[4]["direction"])
        self.assertIn("Ses rengini koru.", turns[4]["direction"])
        self.assertIn("«seçtiler» sözünden sonra", turns[4]["direction"])
        self.assertTrue(turns[4]["_expressive"])
        self.assertLessEqual(len(turns[4]["direction"]), 250)
        restored = json.loads(json.dumps(script))
        self.assertEqual(scenes, pilot.recording_scenes(restored, script["recording"]["model"]))
        del restored["face_style"]
        self.assertNotIn("_face", record(restored)[4])
        self.assertNotIn("«seçtiler»", record(restored)[4]["direction"])

    def test_all_expressions_work_in_short_dialogue_with_no_change_to_listener(self):
        schema = pilot_writer._strict_schema(pilot_gemini._LINE_FIELDS["face_reaction"])
        for kind, reading in face.READINGS.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, schema["properties"]["expression"]["enum"])
                note = dict(listener="Murat", expression=kind, after_word="BİTTİ", cut=91, played=True)
                script = prepare(sample(text="Hazırlık bitti, istersen başlayabiliriz.", face_reaction=note))
                turn = record(script)[4]
                self.assertIn(reading.cue, turn["direction"])
                self.assertEqual(turn["face_reaction"], dict(listener="Murat", expression=kind, after_word="bitti", cut=1))
                self.assertNotIn("emotion", turn)
                self.assertNotIn("_face", record(script)[5])

    def test_still_and_near_are_visible_but_a_later_return_cannot_override_a_hidden_face(self):
        for kind in ("still", "near", "turn"):
            with self.subTest(kind=kind):
                turn = record(prepare(sample(movement=kind)))[4]
                self.assertEqual(turn.get("_face"), "downcast")
                self.assertLessEqual(len(turn["direction"]), 250)
        for kind in ("behind_door", "next_room", "turn_away"):
            with self.subTest(kind=kind):
                s = sample()
                lines = s["scenes"][0]["lines"]
                lines[3]["movement"] = kind
                lines[5]["direction"] = "Tekrar ona bak."
                self.assertNotIn("_face", record(prepare(s))[4])

    def test_no_guessed_word_and_no_ambiguous_or_unsafe_glance(self):
        for text, word in (("Yarın dönerim, erken dönerim.", "dönerim"), ("Evdeyim, sen gel.", "Evdeyim"),
                           ("Beni seçtiler! Sen de gel.", "Beni"), ("Beni seçtiler! Sen de gel.", "gel"),
                           ("Beni seçtiler! Sen de gel.", "sectiler"), ("Beni seçtiler! Sen de gel.", "seç"),
                           ("Beni seçtiler! Sen de gel.", "seçtiler!"), ("Beni seçtiler! Sen de gel.", []),
                           ("Beni seçtiler... Yarın gel.", "seçtiler"), ("Beni seçtiler, dedi bana.", "seçtiler")):
            with self.subTest(text=text, word=word):
                self.assertIsNone(face.boundary(text, word))
        self.assertEqual(face.boundary("Her şey hazır, ışık yandı ama beklemek gerek.", "YANDI"), (2, "yandı"))

    def test_no_phone_past_hidden_face_nonparticipant_or_competing_direction(self):
        for changes in (dict(action_frame="reported"), dict(perspective="inner"), dict(movement="next_room"),
                        dict(direction="Tonunu değiştirme."), dict(direction="Sırtın dönük konuş."),
                        dict(emotion="fear"), dict(face_reaction="gülümsedi"),
                        dict(face_reaction=dict(expression=[], after_word="seçtiler", listener="Murat")),
                        dict(face_reaction=dict(expression="smile", after_word="seçtiler", listener="Ece")),
                        dict(face_reaction=dict(expression="afraid", after_word="seçtiler", listener="Leyla"))):
            with self.subTest(changes=changes):
                script = prepare(sample(**changes))
                self.assertNotIn("face_reaction", script["scenes"][0]["lines"][4])
                self.assertNotIn("_face", record(script)[4])
        for case in ("telephone", "missing", "far", "group", "no_note"):
            with self.subTest(case=case):
                script = sample()
                live = script["scenes"][0]
                if case == "telephone":
                    live["space"] = "telephone"
                if case == "missing":
                    live["lines"][3]["perspective"] = live["lines"][5]["perspective"] = "inner"
                if case == "far":
                    live["lines"][3]["movement"] = live["lines"][5]["movement"] = "next_room"
                if case == "group":
                    script["cast"]["C"] = dict(name="Leyla", delivery="Net konuş.")
                    live["lines"][0]["character"] = "Leyla"
                if case == "no_note":
                    del live["lines"][4]["face_reaction"]
                self.assertNotIn("face_reaction", prepare(script)["scenes"][0]["lines"][4])

    def test_short_book_to_recording_and_resume(self):
        script, lines = example()
        lines[0]["direction"] = "Karşıya bak."
        lines[1].update(text="Sabah gelirim, beraber gideriz.", direction="Gözlerine bak.",
                        face_reaction=dict(listener="Can", expression="smile", after_word="gelirim"))
        payload = {k: script[k] for k in ("title", "cast", "scenes")}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"ada.txt").write_text("Deniz konuşurken Can gülümsedi.", "utf8")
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
        self.assertIn(face.GUIDE, writer.call_args.args[1])
        self.assertIn("face_reaction", json.dumps(writer.call_args.args[3]))
        self.assertEqual(tts.call_args.args[0], lines[1]["text"])
        self.assertIn(face.READINGS["smile"].cue, tts.call_args.args[1])
        self.assertEqual(record(built)[1]["direction"], tts.call_args.args[1])

    def test_long_book_writer_receives_instructions_for_each_scene(self):
        with TemporaryDirectory() as tmp, patch.object(
                radio_episode, "request_json", side_effect=[plan(4), *[draft(275) for _ in range(4)]]) as writer:
            radio_episode.long_script("Ada", 10, "model", "final", Path(tmp)/"plan.json", pilot.valid_script)
        self.assertEqual(writer.call_count, 5)
        for call in writer.call_args_list[1:]:
            self.assertIn(face.GUIDE, call.args[1])
            self.assertIn("face_reaction", json.dumps(call.args[3]))

    def test_shape_only_first_verified_phrase_after_anchor_and_report_the_change(self):
        x, row, line = audio()
        radio_phrasing.mark([row], [line], x, SR)
        y = radio_tone.phrase_dynamics(x, row)
        self.assertEqual(row["face_reaction"]["status"], "shaped")
        self.assertEqual(len(x), len(y))
        np.testing.assert_array_equal(y[:SR*7//10], x[:SR*7//10])
        np.testing.assert_array_equal(y[SR*14//10:], x[SR*14//10:])
        self.assertLess(y.std(), x.std())
        self.assertGreaterEqual(y.std()/x.std(), 10**(-.5/20))
        row["face_reaction"]["listener"] = "Can <b>"
        card, = radio_quality.line_arc_clips([row])
        self.assertIn("Can &lt;b&gt;", card)
        self.assertIn("«seçtiler»", card)
        self.assertIn("düzenlendi", card)

    def test_preserve_natural_contrast_uncertain_timing_and_overlaps(self):
        for case in ("uncertain", "no_marks", "misaligned", "strong", "overlap"):
            with self.subTest(case=case):
                x, row, line = audio()
                if case == "uncertain":
                    row["boundary"] = "tahmini"
                if case == "no_marks":
                    del row["_clock"]
                if case == "misaligned":
                    row["_clock"][2] = row["_clock"][0]
                if case == "strong":
                    x[SR*8//10:SR*13//10] *= 1.6
                if case == "overlap":
                    row["_overlap"] = True
                radio_phrasing.mark([row], [line], x, SR)
                row["_cadence"] = "shock"
                self.assertFalse(radio_breath.apply(np.column_stack((x, x)), [row]))
                original = x.copy()
                np.testing.assert_array_equal(radio_tone.phrase_dynamics(x, row), original)
                self.assertEqual(row["face_reaction"]["status"], "kept" if case == "strong" else "directed")
