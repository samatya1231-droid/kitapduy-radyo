"""The speaker waits for an answer. Exercise the real planning and editing paths offline."""

import json
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_confessor
import radio_context
import radio_emotion
import radio_phrasing
import radio_quality
import radio_rethink
import radio_rhythm
import radio_tension
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_privacy import prepare, record
from test_radio_actions import setup


def studio(script, length=400, obstruction=None):
    lines = script["scenes"][0]["lines"]
    rows, _, voice = setup([t["text"] for t in lines], seconds=4, group=1, boundary="kelime", space="wood_room")
    t = np.arange(len(voice))/SR
    voice[:] = .17*np.sin(2*np.pi*t*230)*(.62+.3*np.sin(2*np.pi*t*5))
    for row, turn, frame in zip(rows, lines, radio_context.frames(script), strict=True):
        row.update(name=turn["character"], action_frame=frame)
        voice[row["start_frame"]:row["start_frame"]+235*MS] = 0
        voice[row["end_frame"]-235*MS:row["end_frame"]] = 0
    a = rows[3]["start_frame"]
    voice[a+1600*MS:a+(1600+length)*MS] = 0
    rows[3]["_word_frames"] = [[n*MS, (n+300)*MS] for n in
                              (260, 610, 960, 1300, 1600+length, 1980+length, 2360+length, 2740+length)]
    radio_emotion.mark(rows, script, planner=radio_tension.plan)
    base = np.column_stack((voice, voice))
    if obstruction == "breath":
        base[a+1780*MS:a+1850*MS, 1] = .04
    if obstruction == "syllable":
        rows[3]["_word_frames"][3][1] += 45*MS
    if obstruction == "unmarked":
        rows[3].pop("_word_frames")
    if obstruction == "uncertain":
        rows[3]["reply_alignment"] = "uncertain"
    if obstruction == "overlap":
        rows[3]["_overlap"] = True
    out, _, gaps = radio_rhythm.arrange(base, rows, lines, {"takes": [{"start": 0, "end": len(base)}]}, script=script)
    np.testing.assert_array_equal(base[base.any(axis=1)], out[out.any(axis=1)])
    for row in rows:
        row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
    radio_phrasing.mark(rows, lines, out[:, 0], SR)
    return rows, gaps


def script_with(text, cue):
    src = scene._workbench()
    src["scenes"][0]["lines"][3].update(text="Atölyeyi dün ben sattım. " + text,
                                        direction=("Ağır bir gerçeği itiraf et. " + cue).strip())
    return src


def reaction(src, i=3):
    mark = prepare(src)["scenes"][0]["lines"][i].get("rethink") or {}
    return mark.get("kind")


class ConfessorTests(unittest.TestCase):
    def test_one_take_both_sides_and_same_voice_on_resume(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("tezgah")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            first, answer, last = turns[3:]
            self.assertEqual(first["_rethink"]["kind"], "silent_regret")
            self.assertEqual(first["_rethink"]["listener"], "Murat")
            self.assertEqual(first["_rethink"]["after_word"], 4)
            self.assertEqual(answer["_reception"], "hurt")
            self.assertEqual(last["_rethink"]["kind"], "after_hurt")
            self.assertEqual(first["speaker"], last["speaker"])
            engine = script["recording"]
            self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]))
            with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
            api.assert_called_once()
            parts = api.call_args.args[1]["contents"][0]["parts"]
            self.assertEqual([p["text"] for p in parts], [t["text"] for t in scene._workbench()["scenes"][0]["lines"]])
            for i in (3, 5):
                style = parts[i]["speechMetadata"]["style"]
                self.assertIn("Ses rengini koru", style)
                self.assertNotIn("atölyenin kapanışı", style)
                self.assertNotIn("Yanıt gelmeyince", style)
                self.assertNotIn("Karşılık alınca", style)
                self.assertLessEqual(len(turns[i]["direction"]), 250)
            self.assertIn("pişmanlığı hafifçe", first["direction"])
            self.assertIn("kırgınlığı duy", last["direction"])

    def test_different_followups_need_evidence(self):
        for text, note, expected in (
                ("Kirayı ödeyemedim.", "Yanıt gelmeyince açıkla.", "silent_explain"),
                ("Keşke sana sorsaydım.", "Yanıt gelmeyince pişmanlığını sezdir.", "silent_regret"),
                ("Neden sustun?", "Yanıt gelmeyince yokla.", "silent_probe"),
                ("Neden sustun?", "", "silent_probe"),
                ("Bana bir şey söyle.", "Yanıt gelmeyince yokla.", "silent_probe"),
                ("Kirayı ödeyemedim.", "", None),
                ("Kirayı ödeyemedim.", "Yanıt gelmeyince pişmanlığını sezdir.", None),
                ("Pişman değilim.", "Yanıt gelmeyince pişmanlığını sezdir.", None),
                ("Pencereyi açar mısın?", "Yanıt gelmeyince yokla.", None),
                ("Sonra konuşuruz.", "Yanıt gelmeyince yokla.", None),
                ("O yüzden…", "Yanıt gelmeyince açıkla.", None)):
            with self.subTest(text=text, note=note):
                self.assertEqual(reaction(script_with(text, note)), expected)

    def test_do_not_ascribe_remorse_to_a_known_or_private_statement(self):
        for state in ("known", "suspects"):
            src = scene._workbench()
            src["knowledge_start"] = [{"name":"Murat", "topic":"atölyenin kapanışı", "state":state}]
            script = prepare(src)
            self.assertFalse(any((t.get("rethink") or {}).get("kind") in radio_confessor.KINDS
                                 for t in script["scenes"][0]["lines"]))
            self.assertNotIn("pişmanlığı hafifçe", record(script)[3]["direction"])
        for change in (dict(action_frame="reported"), dict(perspective="inner"), dict(knowledge=None),
                       dict(before="knock"), dict(subtext="deception"), dict(emotion="anger"),
                       dict(privacy={"event": "hold", "topic": "atölyenin kapanışı"}),
                       dict(text="Belki ben yaptım. Keşke önce konuşsaydım."),
                       dict(direction="Hemen söyle. Yanıt gelmeyince açıkla.")):
            with self.subTest(change=change):
                src = scene._workbench()
                src["scenes"][0]["lines"][3].update(change)
                self.assertNotIn(reaction(src), radio_confessor.KINDS)

    def test_same_actor_continuation_requires_a_real_written_pause(self):
        for pause, expected in ((260, None), (720, "resume_explain")):
            src = scene._workbench()
            lines = src["scenes"][0]["lines"]
            lines[3].update(text="Atölyeyi dün ben sattım.", direction="Ağır bir gerçeği itiraf et.", pause_ms=pause)
            lines[4] = scene.turn("Ece", "Borcumu ödemem gerekiyordu.", "Yanıt gelmeyince açıkla.", action_frame="present")
            lines[5] = scene.turn("Murat", "Anlıyorum.", "Yüzüne bak.")
            self.assertEqual(reaction(src, 4), expected)

    def test_short_answer_is_not_silence_and_only_its_actual_tone_carries(self):
        for reply, emotion, expected in (("Sen mi?", "surprise", "after_disbelief"),
                                         ("Seni anlıyorum.", None, "after_empathy"),
                                         ("Bunu senden hiç beklemezdim.", None, "after_hurt"),
                                         ("Bunu zaten biliyordum.", None, None),
                                         ("Bunu senden beklemezdim. Daha dün sana ne dediğimi hatırlıyor musun?", None, None)):
            with self.subTest(reply=reply):
                src = scene._workbench()
                lines = src["scenes"][0]["lines"]
                lines[3].update(text="Atölyeyi dün ben sattım.", direction="Ağır bir gerçeği itiraf et.")
                lines[4].update(text=reply, emotion=emotion, direction="Yüzüne bak.")
                self.assertEqual(reaction(src, 5), expected)

    def test_no_reply_to_a_different_listener_or_directed_interruption(self):
        for switch in ("third", "different_topic", "cut", "changed_actor", "direction_budget"):
            src = scene._workbench()
            lines = src["scenes"][0]["lines"]
            if switch == "third":
                src["cast"]["C"] = {"name":"Ali", "voice_type":"male", "delivery":"Duru konuş."}
                lines[5]["character"] = "Ali"
            elif switch == "different_topic":
                lines[5]["knowledge"] = {"event":"know", "topic":"adres"}
            elif switch == "cut":
                lines[4]["direction"] = "Sözünü kes."
            elif switch == "changed_actor":
                lines[5]["character"] = "Murat"
            else:
                lines[4]["direction"] = ("Tezgâhın önünde duran eski sandalyenin arkalığına bakıp "
                                         "duvarda asılı duran fotoğraflara göz gezdir ve başını pencereye doğru çevir.")
            with self.subTest(switch=switch):
                self.assertNotIn(reaction(src, 5), radio_confessor.KINDS)

    def test_one_measured_inner_pause_then_the_listeners_own_response(self):
        rows, gaps = studio(scene.prepare("tezgah")[0])
        self.assertEqual([(g.line, g.response) for g in gaps if g.line >= 4],
                         [(4, "self_edit"), (5, "pace_grave_admission")])
        info = rows[3]["rethink"]
        self.assertEqual((info["recorded_ms"], info["duration_ms"]), (400, 490))
        self.assertEqual(rows[3]["_word_frames"][4][0], 2090*MS)
        self.assertEqual(rows[4]["pace_turn"]["reaction"], "hurt")
        self.assertEqual(rows[5]["rethink"]["from_line"], 4)
        html = "".join(radio_quality.rethink_clips(rows))
        self.assertIn("400 ms → 490 ms", html)
        self.assertIn("İtiraftan itibaren dinle", html)
        self.assertIn(f'data-start="{rows[3]["radio_start_ms"]-120}" data-end="{rows[5]["radio_end_ms"]}"', html)

    def test_no_assumed_pause_between_words(self):
        script = scene.prepare("tezgah")[0]
        for problem in ("unmarked", "breath", "syllable", "uncertain", "overlap", "long"):
            with self.subTest(problem=problem):
                rows, gaps = studio(script, 720 if problem == "long" else 400, problem)
                self.assertFalse(any(g.response == "self_edit" for g in gaps))
                self.assertNotIn("_phrasing", rows[3])

    def test_legacy_scripts_do_not_pick_up_new_instructions(self):
        script = scene.prepare("tezgah")[0]
        script.pop("confessor_style")
        for t in record(script):
            self.assertNotIn((t.get("_rethink") or {}).get("kind"), radio_confessor.KINDS)
        self.assertFalse(radio_rethink.recalls(script, script["scenes"][0]))
