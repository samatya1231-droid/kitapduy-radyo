"""An actor answers the other actor's performance without copying the voice."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_impulse
import radio_outburst as outburst
import radio_quality
import radio_rhythm
import radio_tension
from radio_rhythm import SR
from test_emotion import turn
from test_impulse import booth
from test_listener import dialogue, mix


def scene(habit="çekinir", cue="Sesini yükselt.", *, surprise=None, answer="Bir dakika, anlatayım."):
    script = dialogue(habit, answer=answer)
    script.update(outburst_style=outburst.STYLE, tension_style=radio_tension.STYLE,
                  identity_style=pilot.radio_delivery.IDENTITY_STYLE, response_style="responsive-v2")
    script["scenes"][0]["lines"][0]["direction"] = cue
    if surprise:
        script["cast"]["B"]["speech"]["surprise"] = surprise
    return script


def audio(habit="çekinir", cue="Sesini yükselt.", gap=390):
    data, script = mix(habit, gap)
    _, rows, lines, _ = data
    script.update(outburst_style=outburst.STYLE, tension_style=radio_tension.STYLE)
    script["cast"]["B"]["speech"]["surprise"] = "kolay irkilir"
    lines[0]["direction"] = cue
    outburst.freeze(script, pilot.recording_scenes(script, "single"))
    for row in rows:
        row["boundary"] = "sözcük"
    outburst.mark(script, rows, lines)
    return data, script


class OutburstTests(unittest.TestCase):
    def test_same_words_distinct_actors_and_one_cue_per_reply(self):
        cases = [("çekinir", "kolay irkilir", "startled", "cautious"),
                 ("çekinir", "soğukkanlı", "steady", "cautious"),
                 ("çekinir", "temkinli", "quiet", "cautious"),
                 ("kendini savunur", "kolay irkilir", "firm", "measured"),
                 ("yatıştırır", None, "deescalate", "reassure")]
        for habit, surprise, loud, restrained in cases:
            for cue, key in (("Öfkeyle bağır.", loud), ("Öfkeni dizginle.", restrained)):
                with self.subTest(habit=habit, surprise=surprise, key=key):
                    script = scene(habit, cue, surprise=surprise)
                    original = deepcopy(script)
                    single = pilot.recording_scenes(script, "single")[0]["lines"][1]
                    joint = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
                    self.assertEqual(len(joint[0]["lines"]), 1)
                    self.assertEqual(single["direction"], booth(script)[1]["direction"])
                    self.assertEqual(single["text"], "Bir dakika, anlatayım.")
                    self.assertEqual(script, original)
                    self.assertEqual(single["_outburst_reply"], key)
                    self.assertTrue(single["_expressive"])
                    direction = single["direction"]
                    self.assertTrue(direction.startswith("Tok ve berrak konuş."))
                    self.assertIn("Ses rengini koru.", direction)
                    self.assertLessEqual(len(direction), 250)
                    self.assertEqual(direction.count(outburst.REPLIES[key].cue), 1)
                    self.assertNotIn(radio_impulse.CUES[outburst.REPLIES[key].impulse], direction)
                    outburst.freeze(script, joint)
                    self.assertEqual(script["scenes"][0]["lines"][1]["outburst_reply"], key)
                    self.assertEqual(booth(script)[1]["direction"], direction)

    def test_listener_intention_and_speech_take_precedence(self):
        for answer, key in [("Ben yapmadım.", "firm"), ("Lütfen sakin olun.", "deescalate")]:
            self.assertEqual(booth(scene(answer=answer))[1]["_outburst_reply"], key)
        self.assertEqual(booth(scene(None, surprise="kolay irkilir"))[1]["_outburst_reply"], "startled")
        self.assertNotIn("_outburst_reply", booth(scene(None))[1])
        self.assertNotIn("_outburst_reply", booth(scene(None, "Öfkeni dizginle.", surprise="kolay irkilir"))[1])

    def test_one_raised_voice_does_not_repeat_or_override_the_following_exchange(self):
        script = scene("kendini savunur", "Öfkeyle bağır.")
        lines = script["scenes"][0]["lines"]
        lines.insert(0, turn("B", text="Ben bir şey yapmadım.", character="Ada"))
        lines.extend([turn("A", text="Anlat bakalım.", character="Mert"),
                      turn("B", text="Seni bekledim.", character="Ada")])
        takes = booth(script)
        self.assertIn("Öfkeyle bağır.", takes[1]["direction"])
        self.assertNotIn("Bağırmadan", takes[1]["direction"])
        self.assertEqual([t.get("_outburst_reply") for t in takes], [None, None, "firm", None, None])
        self.assertEqual(next(radio_tension.plan(script))[-1]["role"], "defend")

    def test_old_takes_and_uncertain_or_negated_cues_keep_their_direction(self):
        script = scene()
        del script["outburst_style"]
        self.assertIn(radio_impulse.CUES["flinch"], booth(script)[1]["direction"])
        for cue in ("Öfkeyle sor.", "Sesini yükseltme.", "Öfkeni dizginleme.", "Gizlice sesini yükselt.",
                    "Sesini yükselt. Öfkeni dizginle.", "Bağırma.", "Bağırarak söyleme.", "Şaka yap. Bağır."):
            data = scene(cue=cue)
            data["scenes"][0]["lines"][0]["text"] = "Bunu sen yaptın!"
            self.assertNotIn("_outburst_reply", booth(data)[1], cue)
        data = scene(cue="Tok konuş. Ona bak.")
        data["cast"]["A"]["delivery"] = "Sesini yükselt."
        data["scenes"][0]["lines"][0]["direction"] = "Sesini yükselt. Ona bak."
        self.assertNotIn("_outburst_reply", booth(data)[1])

    def test_group_aliases_and_protected_turns(self):
        data = scene()
        data["cast"]["B"]["aliases"] = ["Yıldız"]
        data["cast"]["C"] = {"name": "Can", "delivery": "Dingin konuş."}
        lines = data["scenes"][0]["lines"]
        lines.append(turn("C", character="Can"))
        for text in ("Can, bunu neden yaptın?", "Bunu neden yaptın?", "Can, bunu neden yaptın, Ada?",
                     "Hepiniz, beni dinleyin!", "“Ada, bunu neden yaptın?” dedi."):
            lines[0]["text"] = text
            self.assertNotIn("_outburst_reply", booth(data)[1], text)
        lines[0]["text"] = "Yıldız, bunu neden yaptın?"
        self.assertEqual(booth(data)[1]["_outburst_reply"], "quiet")
        for first, second in [({"emotion": "joy"}, {}), ({"action_frame": "reported"}, {}),
                              ({"pause_ms": -50}, {}), ({"pause_ms": 700}, {}), ({"after": "knock"}, {}),
                              ({}, {"emotion": "neutral"}), ({}, {"direction": "İrkilme."}),
                              ({}, {"direction": "Bir an dur."}), ({}, {"direction": "Sözünü kes."}),
                              ({}, {"subtext": "fear"}), ({}, {"perspective": "inner"}),
                              ({}, {"direction": "Öfkeni gizle."}), ({}, {"emotion": "anger"})]:
            data = scene()
            a, b = data["scenes"][0]["lines"]
            a.update(first)
            b.update(second)
            self.assertNotIn("_outburst_reply", booth(data)[1], (first, second))
        data = scene()
        data["scenes"][0]["space"] = "telephone"
        self.assertNotIn("_outburst_reply", booth(data)[1])

    def test_only_silence_changes_and_the_card_uses_final_times(self):
        for habit, sign in (("çekinir", 1), ("kendini savunur", -1)):
            changes = []
            for cue in ("Sesini yükselt.", "Öfkeni dizginle."):
                args, script = audio(habit, cue)
                src, rows, _, _ = args
                result, meta, _ = radio_rhythm.arrange(*args, script=script)
                np.testing.assert_array_equal(src[src[:, 0] != 0], result[result[:, 0] != 0])
                self.assertEqual(meta["takes"][-1]["end"], len(result))
                changes.append(rows[1].get("reply_change_ms", 0))
                for row in rows:
                    row.update(radio_start_ms=row["start_ms"]+900, radio_end_ms=row["end_ms"]+900)
                rows[0]["name"] = "<Mert>"
                card, = radio_quality.impulse_clips(rows, {})
                self.assertIn("&lt;Mert&gt; → Ada", card)
                self.assertIn(outburst.REPLIES[rows[1]["outburst_reply"]].label, card)
                self.assertIn('data-start="820"', card)
            self.assertGreater((changes[0]-changes[1])*sign, 75)

    def test_uncertain_boundary_word_breath_or_overlap_veto_edit(self):
        for case in ("estimate", "overlap", "breath", "word", "other_channel"):
            args, script = audio()
            src, rows, _, _ = args
            if case == "estimate":
                rows[1]["boundary"] = "tahmini"
            elif case == "overlap":
                rows[0]["_overlap"] = True
            elif case == "word":
                rows[0]["_word_frames"] = [[0, SR-1]]
            else:
                src[SR-200:SR+200, int(case == "other_channel")] = .04
            self.assertIs(radio_rhythm.arrange(*args, script=script)[0], src, case)

    def test_new_adaptation_and_resume_do_not_spend_an_extra_take(self):
        sample = scene(surprise="kolay irkilir")
        script = {k: sample[k] for k in ("cast", "scenes")}
        script["title"] = "Kış"
        script["scenes"][0].update(id="oda", ambience="room")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"kis.txt").write_text("Mert sesini yükseltti. Ada duraksadı.", "utf8")
            args = ("kis.txt", 2, False, root/"state", root/"out")
            with (patch.object(pilot, "ROOT", root),
                  patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}),
                  patch.object(pilot_gemini, "request_json", return_value=script) as writer,
                  patch.object(pilot, "speak", return_value=b"12") as tts,
                  patch.object(pilot, "verify"), patch.object(pilot, "render")):
                pilot.run(*args)
                pilot.run(*args, resume=True)
            saved = json.loads((root/"out"/"senaryo.json").read_text("utf8"))
        self.assertEqual(writer.call_count, 1)
        self.assertIn("Ünlemden ses şiddeti çıkarma", writer.call_args.args[1])
        self.assertIn("Öfkeyi yatıştırırken ilk vurguyu hafifletsin", writer.call_args.args[1])
        self.assertIn("kaynak aksini gerektirmedikçe alayı bıraksın", writer.call_args.args[1])
        self.assertEqual(tts.call_count, 2)
        self.assertIn(outburst.REPLIES["startled"].cue, tts.call_args.args[1])
        self.assertEqual(saved["scenes"][0]["lines"][1]["outburst_reply"], "startled")
        self.assertEqual(saved["attunement_style"], pilot.radio_attunement.DYNAMIC)
