"""Directed dialogue, pause safety and resume compatibility without any API calls."""

from copy import deepcopy
import unittest

import pilot
import radio_address
import radio_articulation
import radio_attunement as partner
import radio_delivery
import radio_emotion
import radio_habits
import radio_impulse
import radio_outburst
import radio_physical
import radio_reaction
import radio_rhythm
import radio_tension
from test_emotion import turn
from test_impulse import booth
from test_listener import dialogue
from test_rhythm import dialogue as tracks


def scene(mood="sorrow", form="samimi"):
    script = dialogue(None, "Seni çok özlüyorum.", "Biraz burada kalırım.")
    script.update(attunement_style=partner.STYLE, reply_style=radio_reaction.REPLY_STYLE,
                  tension_style=radio_tension.STYLE, identity_style=radio_delivery.IDENTITY_STYLE,
                  outburst_style=radio_outburst.STYLE, address_style=radio_address.STYLE,
                  rhythm_style=radio_habits.RHYTHM_STYLE)
    first, reply = script["scenes"][0]["lines"]
    first.update(emotion=mood)
    if mood == "anger":
        first["text"] = "Bunu neden yaptın?"
    actor = script["cast"]["B"]
    actor.update(delivery="Olgun erkek sesiyle, ölçülü ve ince bir mizahla konuş.",
                 speech={"pace": "ölçülü", "address": [{"name": first["character"], "form": form}]})
    reply.update(direction=actor["delivery"] + " Son heceyi net söyle.")
    return script


class AttunementTests(unittest.TestCase):
    def test_tact_after_a_trembling_voice_preserves_text_diction_and_authored_pause(self):
        script = scene()
        a, b = script["scenes"][0]["lines"]
        a.update(pause_ms=550, physical_beat={"kind": "holding_tears", "stage": "onset", "shape": "phrase"})
        b.update(notices="tact", direction=script["cast"]["B"]["delivery"] + " Özrü aceleye getirme.",
                 text="Cevap versem seni de tehlikeye atardım.")
        script.update(articulation_style=radio_articulation.STYLE, physical_style=radio_physical.STYLE,
                      tears_style=radio_physical.TEARS_STYLE)
        before = deepcopy(script)
        left, right = booth(script)
        self.assertEqual(before, script)
        self.assertEqual(left["pause_ms"], 550)
        self.assertTrue(left["_held_tears"])
        self.assertEqual(right["text"], b["text"])
        self.assertEqual(right["_reply_shape"], "tact")
        self.assertTrue(right["_expressive"])
        for phrase in ("Olgun erkek sesiyle, ölçülü konuş.", "Özrü aceleye getirme.",
                       "Yaşın ve aksanın", "İlk sözü yumuşat", "hecesi net"):
            self.assertIn(phrase, right["direction"])
        self.assertNotIn("mizahla", right["direction"])
        self.assertLessEqual(len(right["direction"]), 250)

    def test_warmth_depends_on_the_relationship_and_ends_with_that_turn(self):
        for form, kind in (("samimi", "sympathy"), ("resmi", "tact"), ("mesafeli", "tact")):
            with self.subTest(form=form):
                script = scene(form=form)
                lines = script["scenes"][0]["lines"]
                lines.extend([turn("A", character="Mert", emotion="neutral", text="Yola çıkalım mı?"),
                              turn("B", character="Ada", text="Arabayı çağırdım.")])
                _, first, _, later = booth(script)
                self.assertEqual(first.get("_reply_shape"), kind)
                self.assertNotIn("mizahla", first["direction"])
                self.assertIn("mizahla", later["direction"])
                self.assertNotEqual(later.get("_reply_shape"), kind)

    def test_anger_uses_the_other_actors_own_manner(self):
        script = scene("anger")
        self.assertEqual(booth(script)[1]["_reply_shape"], "composure")
        self.assertIn("sakin ve kararlı", booth(script)[1]["direction"])
        habits = script["cast"]["B"]["speech"]
        habits["pace"] = "atik"
        self.assertNotIn("_reply_shape", booth(script)[1])
        for habit, impulse in radio_habits.CONFLICT.items():
            with self.subTest(habit=habit):
                habits["conflict"] = habit
                reply = booth(script)[1]
                self.assertIn(radio_impulse.CUES[impulse], reply["direction"])
                self.assertNotIn("_reply_shape", reply)
                if impulse == "soothe":
                    self.assertNotIn("mizahla", reply["direction"])

    def test_direction_can_signal_sorrow_but_a_word_in_dialogue_cannot(self):
        script = scene(None)
        a, _ = script["scenes"][0]["lines"]
        a.update(text="Keder sözcüğünün anlamı ne?")
        self.assertNotEqual(booth(script)[1].get("_reply_shape"), "sympathy")
        a.update(text="Sen de gidiyorsun.", direction="Hüzünle söyle.")
        self.assertEqual(booth(script)[1].get("_reply_shape"), "sympathy")

    def test_missed_or_hidden_feeling_and_deliberate_choices_are_protected(self):
        for first, second in [
                ({"direction": "Hüznünü gizle."}, {}), ({"pause_ms": 950}, {}),
                ({"after": "bell"}, {}), ({"text": "«Seni aradım» dedi."}, {}),
                ({"text": "Seni o gece çok aradım."}, {}),
                ({"perspective": "inner"}, {}), ({"speaker": "N"}, {}),
                ({}, {"notices": "miss"}), ({}, {"emotion": "neutral"}),
                ({}, {"emotion": "anger"}), ({}, {"text": "Umurumda değil."}),
                ({}, {"direction": "Alay ederek cevap ver."}), ({}, {"direction": "Fısılda."}),
                ({}, {"direction": "Sözünü kes."}), ({}, {"character": "Mert"})]:
            with self.subTest(first=first, second=second):
                script = scene()
                a, b = script["scenes"][0]["lines"]
                a.update(first)
                b.update(second)
                legacy = deepcopy(script)
                legacy.pop("attunement_style")
                self.assertEqual(booth(script), booth(legacy))

    def test_group_requires_mutual_address(self):
        script = scene()
        script["cast"]["C"] = {"name": "Selin", "delivery": "Tok konuş."}
        lines = script["scenes"][0]["lines"]
        lines.append(turn("C", character="Selin"))
        self.assertNotIn("_reply_shape", booth(script)[1])
        lines[0]["text"] = "Ada, seni çok aradım."
        lines[1]["text"] = "Mert, biraz burada kalırım."
        self.assertEqual(booth(script)[1]["_reply_shape"], "sympathy")
        lines[1]["text"] = "Selin, biraz burada kalırım."
        self.assertNotIn("_reply_shape", booth(script)[1])

    def test_only_positive_humor_modifiers_are_removed_from_actor_cards(self):
        parts = ["Tok, alaycı bir sesle konuş.", "Şakacı ve genç bir sesle konuş.",
                 "İnce bir mizahla konuş.", "Alaycı konuşma.", "İzmir aksanını koru."]
        self.assertEqual(partner.serious(parts), ["Tok bir sesle konuş.", "genç bir sesle konuş.",
                                                 "Alaycı konuşma.", "İzmir aksanını koru."])

    def test_drop_the_joke_is_not_a_request_to_make_another_one(self):
        for cue in ("Alay etme.", "Gülmeden, şakayı bırak.", "Mizahı bırak."):
            with self.subTest(cue=cue):
                script = scene()
                script["scenes"][0]["lines"][1]["direction"] = cue
                reply = booth(script)[1]
                self.assertIn(cue, reply["direction"])
                self.assertNotIn("mizahla", reply["direction"])
                if "şakayı bırak" in cue:
                    self.assertIn("Kararlılık", reply["direction"])
                    self.assertNotIn("_reply_shape", reply)
                else:
                    self.assertIn(reply["_reply_shape"], radio_reaction.ATTUNED)

    def test_recording_inputs_survive_freeze_and_old_script_is_unchanged(self):
        script = scene()
        original = deepcopy(script)
        legacy = deepcopy(script)
        legacy.pop("attunement_style")
        self.assertIn("mizahla", booth(legacy)[1]["direction"])
        def inputs():
            return [(t["speaker"], t["text"], t["direction"]) for t in booth(script)]
        takes = inputs()
        scenes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
        radio_reaction.freeze_replies(script, scenes)
        self.assertEqual(script["scenes"][0]["lines"][1]["reply_shape"], "sympathy")
        self.assertEqual(inputs(), takes)
        self.assertEqual(script["cast"], original["cast"])

    def test_mixer_preserves_a_long_pause_and_never_cuts_a_breath(self):
        def render(pause, *, breath=False):
            script = scene()
            a, b = script["scenes"][0]["lines"]
            a["pause_ms"] = pause
            radio_reaction.freeze_replies(script, pilot.recording_scenes(script, "gemini-3.8-flash-tts"))
            audio, rows, _, meta = tracks(a["text"], b["text"])
            for row, actor in zip(rows, (a, b), strict=True):
                row.update(name=actor["character"], boundary="tek")
            if breath:
                audio[1000*radio_rhythm.MS:1008*radio_rhythm.MS, 1] = .04
            radio_emotion.mark(rows, script)
            return radio_rhythm.arrange(audio, rows, [a, b], meta, script=script)[2]
        changes = render(180)
        self.assertEqual(len(changes), 1)
        self.assertLess(changes[0].trim, 250*radio_rhythm.MS)
        self.assertFalse(render(550))
        self.assertFalse(render(180, breath=True))
