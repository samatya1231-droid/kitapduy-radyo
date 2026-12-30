"""A private conversation is earned by the story and only affects its own two actors."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_context
import radio_emotion
import radio_episode
import radio_privacy
import radio_quality
import radio_rhythm
import radio_tension
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import record
from test_episode import plan, scene as draft
from test_radio_actions import setup


def prepare(sample):
    with patch.dict(scene.SCENES, {"example": lambda: sample}):
        return scene.prepare("example")[0]


def split():
    sample = scene._platform_bench()
    first = sample["scenes"][0]
    sample["scenes"].append(dict(first, id="salon", soundscape="normal", lines=first["lines"][3:]))
    del first["lines"][3:]
    return sample


def readings(script):
    return [(i, t["_privacy"]) for i, t in enumerate(record(script), 1) if "_privacy" in t]


class PrivacyTests(unittest.TestCase):
    def test_single_take_preserves_words_diction_voice_and_crowd(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("son-tren")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            self.assertEqual(readings(script), [(2, "hold"), (6, "open")])
            self.assertEqual(len(turns), 6)
            self.assertEqual(turns[1]["_ambient"], "crowd")
            self.assertIn("yanındakinin duyacağı kadar", turns[1]["direction"])
            self.assertNotIn("güçlü konuş", turns[1]["direction"])
            self.assertNotIn("_ambient", turns[5])
            self.assertEqual(turns[1]["speaker"], turns[5]["speaker"])
            engine = script["recording"]
            self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]))
            with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
            self.assertEqual(api.call_count, 1)
            parts = api.call_args.args[1]["contents"][0]["parts"]
            original = scene._platform_bench()["scenes"][0]["lines"]
            self.assertEqual([p["text"] for p in parts], [t["text"] for t in original])
            for i, kind in ((1, "hold"), (5, "open")):
                style = parts[i]["speechMetadata"]["style"]
                self.assertIn(radio_privacy.CUES[kind], style)
                self.assertIn("Ses rengini koru", style)
                self.assertNotIn("yolculuk kararı", style)
                self.assertLessEqual(len(turns[i]["direction"]), 250)
            self.assertNotIn("kal deseydin", turns[1]["direction"])
            script.pop("privacy_style")
            self.assertEqual(readings(script), [])

    def test_only_matching_petition_in_a_private_setting(self):
        self.assertEqual(readings(prepare(split())), [(2, "hold"), (6, "open")])
        for change in (dict(text="Şimdi baş başayız."), dict(text="Bunu konuşmak istemiyorum."),
                       dict(text="Vazgeçtim, gerek yok."), dict(text="Sahi, kimse yok mu?"),
                       dict(privacy={"event": "resume", "topic": "yolculuk bedeli"}),
                       dict(privacy={"event": "resume", "topic": ""}), dict(direction="Fısılda."),
                       dict(action_frame="reported"), dict(perspective="inner"), dict(subtext="deception"),
                       dict(direction="Önce bekle."), dict(direction="Şaka yap."), dict(sound_change="crowd"),
                       dict(text="“Ben gidiyorum” dedi."), dict(emotion="anger")):
            with self.subTest(change=change):
                sample = split()
                sample["scenes"][-1]["lines"][-1].update(change)
                self.assertEqual(readings(prepare(sample)), [(2, "hold")])
        for words in ("Kimse yok mu? Ne söyleyecektin?", "Baş başa değiliz. Ne söyleyecektin?",
                      "Hava ne kadar sessiz. Ne söyleyecektin?", "Dün baş başaydık. Ne söyleyecektin?"):
            sample = split()
            sample["scenes"][1]["lines"][1]["text"] = words
            self.assertEqual(readings(prepare(sample)), [(2, "hold")])

    def test_no_wrong_person_reversal_or_telephone(self):
        for switch in ("third", "reverse", "phone", "unknown_listener"):
            sample = split()
            scene2 = sample["scenes"][1]
            if switch == "phone":
                scene2["space"] = "telephone"
            elif switch == "reverse":
                for t in scene2["lines"]:
                    t["character"] = "Ece" if t["character"] == "Murat" else "Murat"
            else:
                sample["cast"]["C"] = {"name": "Selin", "voice_type": "female", "delivery": "Berrak söyle."}
                if switch == "third":
                    scene2["lines"][1]["character"] = "Selin"
                else:
                    scene2["lines"].insert(0, scene.turn("Selin", "İyi akşamlar.", "Kapıdan seslen."))
            self.assertEqual(readings(prepare(sample)), [(2, "hold")])

    def test_crowd_alone_does_not_imply_a_secret_and_silence_does_not_imply_privacy(self):
        sample = scene._platform_bench()
        lines = sample["scenes"][0]["lines"]
        lines[1].pop("privacy")
        lines[1].update(_privacy="hold", private_exchange={"kind": "hold", "played": True})
        self.assertEqual(readings(prepare(sample)), [])
        for mode in ("still_crowded", "no_witness", "unplayed"):
            sample = scene._platform_bench()
            first = sample["scenes"][0]
            if mode == "still_crowded":
                first["lines"][3].pop("sound_change")
            elif mode == "no_witness":
                first["soundscape"] = "normal"
                first["lines"][1]["direction"] = "Ona dön."
            else:
                first["lines"][1]["direction"] = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
            self.assertEqual(readings(prepare(sample)), [(2, "hold")] if mode == "still_crowded" else [])

    def test_narrow_untagged_exchange_and_no_carry_to_the_next_scene(self):
        for sample in (scene._platform_bench(), split()):
            lines = [t for s in sample["scenes"] for t in s["lines"]]
            lines[1]["text"] = "Bunu herkesin içinde konuşamam."
            for t in lines:
                t.pop("privacy", None)
            expected = [(2, "hold"), (6, "open")] if len(sample["scenes"]) == 1 else [(2, "hold")]
            self.assertEqual(readings(prepare(sample)), expected)

    def test_untagged_invitation_is_not_an_admission_or_change_of_subject(self):
        for reply, opens in (("Üç çay alalım.", False), ("Saat dördü geçti.", False),
                             ("Seni çok özledim ama konuşmak istemiyorum.", False),
                             ("Sana yalan söyledim.", True)):
            with self.subTest(reply=reply):
                sample = scene._platform_bench()
                lines = sample["scenes"][0]["lines"]
                lines[1]["text"] = "Bunu herkesin içinde konuşamam."
                lines[-1]["text"] = reply
                for t in lines:
                    t.pop("privacy", None)
                self.assertEqual(readings(prepare(sample)), [(2, "hold")] + ([(6, "open")] if opens else []))

    def test_specific_longing_cue_takes_precedence_on_short_disclosures(self):
        sample = scene._platform_bench()
        sample["scenes"][0]["lines"][-1]["text"] = "Seni özledim."
        script = prepare(sample)
        last = script["scenes"][0]["lines"][-1]
        self.assertEqual(last["private_exchange"]["from_line"], 2)
        self.assertFalse(last["private_exchange"]["played"])
        self.assertIn("Özlemini", record(script)[-1]["direction"])

    def test_formality_reserve_and_prior_trust_are_not_erased(self):
        for form, kind in (("resmi", "formal"), ("mesafeli", "careful"), ("samimi", "open")):
            sample = scene._platform_bench()
            sample["cast"]["B"]["speech"] = {"address": [{"name": "Ece", "form": form}]}
            self.assertEqual(readings(prepare(sample)), [(2, "hold"), (6, kind)])
        sample = scene._platform_bench()
        sample["trust_start"] = [{"speaker": "Murat", "listener": "Ece", "form": "mesafeli"}]
        script = prepare(sample)
        self.assertNotIn((6, "open"), readings(script))
        self.assertEqual(script["trust_end"][0]["form"], "mesafeli")

    def test_hold_cannot_reveal_knowledge_and_topic_is_consumed_once(self):
        sample = scene._platform_bench()
        lines = sample["scenes"][0]["lines"]
        for n, event in ((1, "reveal"), (2, "learn")):
            lines[n]["knowledge"] = {"topic": "yolculuk kararı", "event": event}
        lines.extend(deepcopy(lines[-2:]))
        s = prepare(sample)
        self.assertFalse(s.get("knowledge_end"))
        self.assertEqual(readings(s), [(2, "hold"), (6, "open")])

    def test_long_script_after_resume_only_receives_pending_subjects(self):
        outline = plan(4)
        outline["cast"]["B"] = {"name": "Can", "delivery": "Berrak konuş."}
        a, b = draft(275), draft(275)
        for item, event, text, cue in ((a, "hold", "Burada olmaz.", "Başkaları duyabilir."),
                                       (b, "resume", "İşi kabul edeceğim.", "Baş başasınız.")):
            item["lines"][0]["character"] = "Can"
            item["lines"][1].update(text=text, direction=cue, privacy={"event": event, "topic": "yeni iş"})
        with TemporaryDirectory() as d:
            args = ("Tren.", 10, "model", pilot_gemini.FINAL_ENDING, Path(d)/"d.json", pilot.valid_script)
            with patch.object(radio_episode, "request_json", side_effect=[outline, a, RuntimeError("ara")]), \
                    self.assertRaisesRegex(RuntimeError, "ara"):
                radio_episode.long_script(*args)
            with patch.object(radio_episode, "request_json", side_effect=[b, draft(275), draft(275)]) as api:
                radio_episode.long_script(*args)
            pending = [json.loads(call.args[2]).get("ertelenen_konular") for call in api.call_args_list]
            self.assertEqual(pending, [[{"konuşan": "Elif", "muhatap": "Can", "konu": "yeni iş"}], None, None])

    def test_comparison_only_for_verified_cues_and_clear_boundaries(self):
        s, _ = scene.prepare("son-tren")
        lines = s["scenes"][0]["lines"]
        rows, _, voice = setup([t["text"] for t in lines], seconds=2, group=1, boundary="tahmini",
                               space="exterior_open")
        for row, turn, frame in zip(rows, lines, radio_context.frames(s), strict=True):
            row.update(name=turn["character"], action_frame=frame)
            voice[row["start_frame"]+90*MS:row["end_frame"]-90*MS] = .11
        radio_emotion.mark(rows, s, planner=radio_tension.plan)
        base = np.column_stack((voice, voice))
        base[10*SR-80:10*SR+80, 1] = .02
        out, _, _ = radio_rhythm.arrange(base, rows, lines, {"takes": [{"start": 0, "end": len(base)}]}, script=s)
        np.testing.assert_array_equal(base[base != 0], out[out != 0])
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        html = "".join(radio_quality.privacy_clips(rows, {}))
        self.assertEqual(html.count("data-start="), 2)
        self.assertIn("Murat → Ece", html)
        self.assertNotIn("yolculuk kararı", html)
        rows[1]["reply_alignment"] = "uncertain"
        radio_privacy.mark(s, lines, rows)
        self.assertFalse(list(radio_quality.privacy_clips(rows, {})))
