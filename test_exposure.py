"""Only a character whose evasion has just been exposed gets the change of tone."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_context
import radio_emotion
import radio_perception as sense
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_tension
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_address import record
from test_radio_actions import setup


def prepare(sample):
    with patch.dict(scene.SCENES, {"sample": lambda: sample}):
        script, _ = scene.prepare("sample")
    return script


class ExposureTests(unittest.TestCase):
    def test_six_turns_one_take_and_no_spoilers_in_delivery(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("imza")
            take, = scenes[0]["lines"]
            lines = script["scenes"][0]["lines"]
            self.assertEqual(len(take["turns"]), 6)
            self.assertTrue(lines[1]["concealment"]["played"])
            self.assertEqual([t["perception"]["kind"] for t in lines if t.get("perception")],
                             [sense.HEARD_DENIAL, "guarded_reply", "relent"])
            self.assertEqual(lines[-1]["perception"], dict(kind="relent", source=5, guarded=True, played=True))
            self.assertEqual(pilot.recording_scenes(script, script["recording"]["model"]), scenes)
            with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(take["turns"], script["recording"]["voices"], script["recording"]["model"])
            self.assertEqual(api.call_count, 1)
            parts = api.call_args.args[1]["contents"][0]["parts"]
            self.assertEqual([p["text"] for p in parts], [t["text"] for t in lines])
            styles = [p["speechMetadata"]["style"] for p in parts]
            self.assertNotIn(lines[0]["knowledge"]["topic"], " ".join(styles))
            self.assertIn(sense.EXPOSED["relent"].cue, styles[-1])
            self.assertIn("Ses rengini koru", styles[-1])
            self.assertIn("Başını kaldır.", styles[-1])
            self.assertTrue(all(len(t["direction"]) <= 250 for t in take["turns"]))
            old = deepcopy(script)
            old.pop("exposure_style")
            self.assertEqual(record(old)[:-1], record(script)[:-1])
            self.assertNotIn("_exposure", record(old)[-1])
            self.assertIsNone(sense.reading(lines[-1], old, studio=True))

    def test_other_cast_can_keep_resisting_without_intermediate_question(self):
        topic = "sürpriz konserin yeri"
        sample = scene._signature()
        sample.pop("knowledge_start")
        sample["cast"]["A"]["name"] = "Sevim"
        sample["cast"]["B"]["name"] = "Orhan"
        sample["scenes"][0]["lines"] = [
            scene.turn("Orhan", "Konser bu akşam bahçede.", "Kendi kendine söyle.", perspective="inner",
                       knowledge={"event": "know", "topic": topic}),
            scene.turn("Sevim", "Konser nerede?", "Sor.", knowledge={"event": "ask", "topic": topic}),
            scene.turn("Orhan", "Bilmiyorum.", "Cevap ver.", subtext="deception"),
            scene.turn("Sevim", "Afişte bahçe yazıyor. Afişi de sen astın.", "Ona bak.",
                       knowledge={"event": "reveal", "topic": topic}),
            scene.turn("Orhan", "Afişi ben asmadım.", "Ona dön.", exposure="resist"),
        ]
        s = prepare(sample)
        lines = s["scenes"][0]["lines"]
        self.assertEqual(lines[-1]["perception"], dict(kind="resist", source=4, guarded=False, played=True))
        self.assertEqual(lines[1]["insight"]["kind"], "curious")
        self.assertEqual(record(s)[-1]["text"], "Afişi ben asmadım.")
        self.assertIn(sense.EXPOSED["resist"].cue, record(s)[-1]["direction"])
        self.assertNotIn("trust_end", s)

    def test_suspicion_alone_and_contradictory_staging_are_insufficient(self):
        for i, change in (
            (1, dict(subtext=None)), (2, dict(notices="miss")), (3, dict(text="Çayı tazeleyeyim.")),
            (4, dict(knowledge={"event": "reveal", "topic": "yemek saati"})),
            (4, dict(knowledge={"event": "suspect", "topic": "zarfı teslim alan kişi"})),
            (4, dict(text="Belki bu senin imzandır.")), (4, dict(text="Bu senin imzan mı?")),
            (4, dict(direction="Blöf yap.")), (4, dict(action_frame="reported")), (4, dict(before="knock")),
            (5, dict(direction="Sesini değiştirme.")), (5, dict(direction="Sözünü kes.")),
            (5, dict(direction="Aynı tonla konuş.")), (5, dict(direction="Hiç belli etme.")),
            (5, dict(exposure=None)), (5, dict(exposure=[])), (5, dict(exposure="bogus")),
            (5, dict(perspective="inner")), (5, dict(action_frame="reported")), (5, dict(emotion="anger")),
        ):
            with self.subTest(i=i, change=change):
                sample = scene._signature()
                sample["scenes"][0]["lines"][i].update(change)
                s = prepare(sample)
                self.assertNotIn("_exposure", record(s)[-1])
                self.assertNotIn("perception", s["scenes"][0]["lines"][-1])

    def test_no_known_fact_no_link_across_scenes_or_forged_actor_marks(self):
        for mode in ("unknown", "new_scene", "telephone", "other_listener"):
            with self.subTest(mode=mode):
                sample = scene._signature()
                first = sample["scenes"][0]
                if mode == "unknown":
                    sample.pop("knowledge_start")
                elif mode == "new_scene":
                    sample["scenes"].append(dict(first, id="ertesi", lines=first["lines"][-2:]))
                    del first["lines"][-2:]
                elif mode == "telephone":
                    first["space"] = "telephone"
                else:
                    sample["cast"]["C"] = dict(sample["cast"]["B"], name="Metin")
                    first["lines"][-1]["character"] = "Metin"
                first["lines"][-1].update(_exposure=True, perception={"kind": "relent", "played": True})
                s = prepare(sample)
                self.assertNotIn("_exposure", record(s)[-1])
                self.assertNotIn("perception", s["scenes"][-1]["lines"][-1])

    def test_no_payoff_if_a_cue_did_not_fit(self):
        for i in (1, 2, 3, 5):
            sample = scene._signature()
            sample["scenes"][0]["lines"][i]["direction"] = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
            s = prepare(sample)
            last = s["scenes"][0]["lines"][-1]
            self.assertFalse(last["perception"]["played"])
            self.assertNotIn("_exposure", record(s)[-1])
            self.assertIsNone(sense.reading(last, s, studio=True))

    def test_studio_only_changes_clear_silence_and_offers_the_right_pair(self):
        script, _ = scene.prepare("imza")
        lines = script["scenes"][0]["lines"]
        for breath in (False, True):
            rows, _, voice = setup([t["text"] for t in lines], seconds=2, group=1,
                                   boundary="tahmini", space="wood_room")
            for row, turn, frame in zip(rows, lines, radio_context.frames(script), strict=True):
                row.update(name=turn["character"], action_frame=frame)
                voice[row["start_frame"]+90*MS:row["end_frame"]-90*MS] = .11
            radio_emotion.mark(rows, script, planner=radio_tension.plan)
            base = np.column_stack((voice, voice))
            if breath:
                base[10*SR-80:10*SR+80, 1] = .02
            out, _, gaps = radio_rhythm.arrange(base, rows, lines, {"takes": [{"start": 0, "end": len(base)}]},
                                               script=script)
            radio_phrasing.mark(rows, lines, out[:, 0], SR)
            self.assertEqual(rows[5]["_phrasing"][0], "perception")
            self.assertEqual([g.trim for g in gaps if g.line == 6], [] if breath else [-125*MS])
            np.testing.assert_array_equal(base[base != 0], out[out != 0])
            for row in rows:
                row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
            html = "".join(radio_quality.perception_clips(rows, {}))
            self.assertIn(sense.EXPOSED["relent"].label, html)
