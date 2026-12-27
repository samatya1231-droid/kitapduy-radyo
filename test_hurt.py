"""An injury belongs to one pair, separate from trust and general mood."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pilot
import radio_address as address
import radio_episode
import radio_hurt as hurt
import radio_listener
import radio_phrasing
import radio_quality
import radio_tension
import radio_trust
from radio_rhythm import SR, arrange
from test_address import mix, record
from test_cadence import pair
from test_emotion import turn
from test_episode import plan, scene
from test_trust import dialogue, replies


def story(*answers):
    s = dialogue("Peki.", *answers)
    s.update(hurt_style=hurt.STYLE, address_priority=address.PRIORITY,
             relationship_style=pilot.radio_habits.RELATION_STYLE,
             listening_style=radio_listener.STYLE, personal_style=radio_listener.PERSONAL_STYLE,
             memory_style=pilot.radio_memory.STYLE, scene_emotion_style=pilot.radio_memory.SCENE_STYLE)
    s["scenes"][0]["lines"][0]["text"] = "Seni bir daha görmek istemiyorum."
    return s


def prepare(s):
    radio_trust.prepare(s)
    radio_listener.prepare(s)
    hurt.prepare(s)
    hurt.freeze(s, pilot.recording_scenes(s, "gemini-3.8-flash-tts"))


def phases(s):
    return [(r.get("hurt") or {}).get("phase") for r in replies(s)]


def speaker(slot, text, **extra):
    name = {"A": "Deniz", "B": "Can", "C": "Ece"}[slot]
    return turn(slot, "Cevap ver.", text, character=name, **extra)


class Remember(unittest.TestCase):
    def test_distance_apology_refusal_and_explicit_acceptance(self):
        s = story("Sabah gelirim.", "Defter burada.", "Özrünü kabul etmiyorum.", "Sabah gelirim.",
                  "Seni affediyorum.", "Sabah gelirim.", "Sabah gelirim.")
        s["scenes"][3]["lines"][0]["text"] = "Özür dilerim."
        s["scenes"][5]["lines"][0]["text"] = "Seni kırmak istemedim."
        before = deepcopy(s)
        prepare(s)
        self.assertEqual(phases(s), ["onset", "distance", "trace", "declined", "distance", "accepted", "ease", None])
        self.assertEqual(s["cast"], before["cast"])
        self.assertNotIn("trust_end", s)
        directed = record(s)
        self.assertEqual([t["text"] for t in directed], [t["text"] for sc in before["scenes"] for t in sc["lines"]])
        for t, phase in zip(directed[1::2], phases(s), strict=True):
            if phase == "onset":
                self.assertIn(radio_listener.CUES["hurt_close"], t["direction"])
                self.assertNotIn("_hurt", t)
            elif phase in address.HURT:
                self.assertEqual(t["_hurt"], phase)
                self.assertIn(address.HURT[phase].cue, t["direction"])
                self.assertIn("Berrak söyle.", t["direction"])
                self.assertIn("Ses rengini koru.", t["direction"])
                self.assertLessEqual(len(t["direction"]), 250)
            if phase:
                self.assertNotIn(address.MANNERS["samimi"].cue, t["direction"])
        self.assertIn(address.MANNERS["samimi"].cue, directed[-1]["direction"])
        self.assertTrue(all("_hurt" not in t for t in directed[::2]))
        self.assertEqual(record(json.loads(json.dumps(s))), directed)

    def test_wrong_speaker_or_apology_by_itself_does_not_settle_the_pair(self):
        s = story("Sabah gelirim.", "Anladım.", "Sorun değil.", "Seni affediyorum mu dedim?",
                  "Özrünü kabul ediyorum.", "Sabah gelirim.", "Sorun değil.", "Elbette.")
        for i, text in [(1, "Seni affediyorum."), (2, "Özür dilerim."), (7, "Özür dilerim.")]:
            s["scenes"][i]["lines"][0]["text"] = text
        replies(s)[5]["direction"] = "Alay ederek söyle."
        prepare(s)
        self.assertEqual(phases(s)[6:], ["trace", "accepted", "ease"])
        self.assertEqual(phases(s).count("accepted"), 1)

    def test_other_friend_gets_normal_address_even_in_a_linked_scene(self):
        s = story("Sabah gelirim.", "Sabah gelirim.")
        s["cast"]["C"] = {"name": "Ece", "delivery": "Berrak söyle."}
        s["cast"]["A"]["speech"]["address"].append({"name": "Ece", "form": "şefkatli"})
        s["scenes"][0]["lines"][1].update(direction="Kırgın konuş.", emotion="sorrow")
        other = s["scenes"][1]
        other.update(continues=True)
        other["lines"][0] = speaker("C", "Yarın gelir misin?")
        prepare(s)
        self.assertEqual(phases(s), ["onset", None, "distance"])
        self.assertIsNone(list(radio_tension.plan(s))[1][1])
        self.assertIn(address.MANNERS["şefkatli"].cue, record(s)[3]["direction"])
        self.assertIn(address.HURT["distance"].cue, record(s)[5]["direction"])

    def test_scene_opening_alias_and_three_person_ambiguity(self):
        s = story("Sabah gelirim.", "Sabah gelirim.")
        s["cast"]["C"] = {"name": "Ece", "delivery": "Berrak söyle."}
        s["cast"]["B"]["aliases"] = ["Kaptan"]
        s["scenes"][1]["lines"] = [speaker("A", "Seni affediyorum."), speaker("B", "Anladım."),
                                    speaker("C", "Defter burada.")]
        s["scenes"][2]["lines"] = [speaker("A", "Kaptan, defter burada."), speaker("C", "Merhaba."),
                                    speaker("B", "Teşekkür ederim."), speaker("A", "Kaptan, sabah gelirim.")]
        prepare(s)
        turns = record(s)
        self.assertFalse(any("_hurt" in t for t in turns[2:5]))
        self.assertEqual(turns[5]["_hurt"], "distance")
        self.assertNotIn("_hurt", turns[-1])
        self.assertNotIn(address.MANNERS["samimi"].cue, turns[-1]["direction"])

    def test_two_independent_injuries_and_reported_forgiveness(self):
        s = story("Sözlerin beni çok kırdı.", "Seni affettim.", "Seni affediyorum.",
                  "Sabah gelirim.", "Sabah gelirim.")
        s["cast"]["C"] = {"name": "Ece", "delivery": "Berrak söyle."}
        for i in (1, 3, 5):
            s["scenes"][i]["lines"][0] = speaker("C", "Ne oldu?")
        replies(s)[1]["action_frame"] = "present"
        replies(s)[2]["action_frame"] = "reported"
        prepare(s)
        self.assertEqual(phases(s), ["onset", "onset", None, "accepted", "distance", "ease"])
        self.assertEqual([replies(s)[i]["hurt"]["origin"] for i in (4, 5)], [2, 4])

    def test_reconciliation_does_not_restore_broken_trust(self):
        s = story("Bana yalan söyledin.", "Seni affediyorum.", "Sabah gelirim.")
        prepare(s)
        self.assertEqual(replies(s)[-1]["trust"]["form"], "mesafeli")
        self.assertNotIn("_hurt", record(s)[-1])
        self.assertIn(address.MANNERS["mesafeli"].cue, record(s)[-1]["direction"])

    def test_priority_and_legacy(self):
        for fields in ({"emotion": "fear"}, {"before": "keys"}, {"direction": "Fısılda."},
                       {"direction": "Sözünü kes."}, {"direction": "Hemen cevap ver."},
                       {"space": "telephone"}, {"action_frame": "reported"}, {"perspective": "inner"},
                       {"direction": "Kimliğini gizle."}, {"direction": "Gülümseyerek şaka yap."}):
            s = story("Sabah gelirim.")
            replies(s)[-1].update(fields)
            prepare(s)
            self.assertNotIn("_hurt", record(s)[-1], fields)
            self.assertNotIn("address", mix(dict(s, scenes=s["scenes"][1:]))[2][-1], fields)
        s = story("Sabah gelirim.")
        del s["hurt_style"]
        prepare(s)
        self.assertEqual(phases(s), [None, None])
        self.assertIn(address.MANNERS["samimi"].cue, record(s)[-1]["direction"])

    def test_effect_does_not_consume_the_first_quiet_exchange(self):
        s = story("Geldim.")
        later = s["scenes"][1]["lines"]
        later[1]["before"] = "keys"
        later.extend([speaker("B", "Yarın gelir misin?"), speaker("A", "Sabah gelirim."),
                      speaker("B", "Bir şey getireyim mi?"), speaker("A", "Defteri getir.")])
        prepare(s)
        self.assertEqual([t.get("_hurt") for t in record(s)[3::2]], [None, "distance", None])
        self.assertNotIn(address.MANNERS["samimi"].cue, record(s)[-1]["direction"])

    def test_name_change_cannot_reuse_an_old_direction_or_leak_into_another_play(self):
        s = story("Sabah gelirim.")
        prepare(s)
        s["cast"]["B"]["name"] = "Ece"
        self.assertNotIn("_hurt", record(s)[-1])
        other = story("Sabah gelirim.")
        other["scenes"].pop(0)
        prepare(other)
        self.assertNotIn("hurt", replies(other)[0])
        self.assertIn(address.MANNERS["samimi"].cue, record(other)[-1]["direction"])

    def test_only_clear_statements_can_create_or_end_it(self):
        for text in ("Beni kırdın mı?", "Beni hiç kırmadın.", "“Beni kırdın” dedi.", "Bence öyle değil."):
            s = story("Sabah gelirim.")
            s["scenes"][0]["lines"][0]["text"] = "Ne oldu?"
            replies(s)[0].update(text=text, hurt={"phase": "distance", "name": "Can"})
            prepare(s)
            self.assertEqual(phases(s), [None, None])
        s = story("Sana artık kırgın değilim.", "Yarın gelirim.")
        s["scenes"][0]["lines"][0]["text"] = "Bu evde sana yer yok."
        replies(s)[0].update(word_reaction="hurt", direction="İncindiğini belli et.")
        prepare(s)
        self.assertEqual(phases(s), ["onset", "accepted", "ease"])


class StudioAndWriter(unittest.TestCase):
    def test_ambiguous_shared_take_word_end_and_breath_keep_the_gap(self):
        s = story("Sabah gelirim.")
        prepare(s)
        s["scenes"].pop(0)
        lines = s["scenes"][0]["lines"]
        for mode in ("unknown", "breath", "ending", "clear"):
            audio, rows, _, meta = pair(gap=180)
            for row, line in zip(rows, lines, strict=True):
                row.update(name=line["character"])
                if mode != "unknown":
                    row["boundary"] = "tek"
            if mode == "breath":
                audio[SR-120:SR+120, 1] = .02
            if mode == "ending":
                rows[0]["_word_frames"] = [[0, SR]]
            _, _, gaps = arrange(audio, rows, lines, meta, script=s)
            if mode == "clear":
                self.assertGreater(rows[1]["address"]["gap_change_ms"], 0)
                self.assertLessEqual(rows[1]["address"]["gap_change_ms"], 85)
            else:
                self.assertEqual(gaps, [], mode)

    def test_studio_and_review_use_the_actual_delivery_and_time(self):
        s = story("Sabah gelirim.")
        prepare(s)
        s["scenes"].pop(0)
        _, out, rows, _ = mix(s, gap=235)
        self.assertEqual(rows[1]["address"]["hurt"], "distance")
        self.assertLessEqual(rows[1]["address"].get("gap_change_ms", 0), 85)
        radio_phrasing.mark(rows, s["scenes"][0]["lines"], out[:, 0], SR)
        self.assertEqual(rows[1]["_phrasing"][0], "address")
        for r in rows:
            r.update(radio_start_ms=r["start_ms"]+300, radio_end_ms=r["end_ms"]+300)
        rows[1]["name"] = "<Deniz>"
        card, = radio_quality.hurt_clips(rows, {})
        self.assertIn("&lt;Deniz&gt;", card)
        self.assertIn("Kırgınlık sürüyor", card)
        self.assertIn(f'data-end="{rows[1]["radio_end_ms"]}"', card)
        self.assertFalse(list(radio_quality.address_clips(rows, {})))

    def test_writer_resumes_from_draft_without_modifying_completed_scenes(self):
        outline = plan(4)
        outline["cast"]["B"] = {"name": "Ali", "delivery": "Tok konuş."}
        first = scene(290)
        first["id"] = "ilk"
        first["lines"][0].update(character="Ali", text="Beni dinliyor musun?")
        first["lines"][1]["text"] = "Sözlerin beni çok kırdı."
        radio_episode._prepare_performances({"cast": outline["cast"], "scenes": [first]})
        before = deepcopy(first)
        next_scene = scene(290)
        next_scene["lines"][0].update(character="Ali", text="Özür dilerim.")
        next_scene["lines"][1]["text"] = "Seni affediyorum."
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.json"
            radio_episode.save_draft(path, outline, [first])
            with patch.object(radio_episode, "request_json", side_effect=[next_scene, scene(280), scene(280)]) as ask:
                result = radio_episode.long_script("Metin", 10, "model", pilot.SERIAL_ENDING, path, pilot.valid_script)
        self.assertEqual(result["scenes"][0], before)
        contexts = [json.loads(call.args[2]) for call in ask.call_args_list]
        self.assertEqual(contexts[0]["kırgınlıklar"], [{"kırılan": "Elif", "kime": "Ali"}])
        self.assertNotIn("kırgınlıklar", contexts[1])
