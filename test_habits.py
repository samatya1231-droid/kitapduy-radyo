import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pilot
import pilot_gemini
import pilot_writer
import radio_address
import radio_delivery
import radio_emotion
import radio_episode
import radio_habits as habits
from radio_cast import CastStore, bind_cast, cast_hint, persist_cast, validate_roster
from radio_player import player
from test_emotion import turn
from test_episode import plan, scene


def play(style, names=("Deniz", "Can")):
    cast = {slot: dict(name=name, delivery="Berrak söyle.") for slot, name in zip("ABC", names)}
    cast["A"]["speech"] = style
    lines = [turn(slot, actor["delivery"] + " Son sözü tart.", character=actor["name"]) for slot, actor in cast.items()]
    return dict(title="Prova", recording_format="dialogue-v2", speech_style=habits.STYLE,
                take_policy=pilot.TAKE_POLICY, voice_style=radio_delivery.STYLE, cast=cast,
                scenes=[dict(id="oda", ambience="room", lines=lines)])


class HabitTests(unittest.TestCase):
    def test_same_name_two_books_and_return_with_alias_and_different_slot(self):
        with TemporaryDirectory() as temp:
            store = CastStore(Path(temp), "ada")
            other = CastStore(Path(temp), "çarşı")
            first = play(dict(pace="ölçülü", words="denizcilik terimleri",
                              address=[dict(name="Can", form="mesafeli")]))
            first["cast"]["A"]["aliases"] = ["Kaptan"]
            first = persist_cast(store, first, "model", store.load(), recorded=False)
            persist_cast(other, play(dict(pace="atik")), "model", other.load(), recorded=False)
            again = play(None, ("Can", "Kaptan", "Oya"))
            again["cast"]["B"]["speech"] = dict(pace="atik", humor="kuru",
                address=[dict(name="Can", form="samimi"), dict(name="Oya", form="şefkatli")])
            again = persist_cast(store, again, "model", store.load(), recorded=False)
            self.assertEqual(again["cast"]["B"]["name"], "Deniz")
            self.assertEqual(first["recording"]["voices"]["A"], again["recording"]["voices"]["B"])
            self.assertEqual(again["cast"]["B"]["speech"], dict(pace="ölçülü", words="denizcilik terimleri",
                humor="kuru", address=[dict(name="Can", form="mesafeli"), dict(name="Oya", form="şefkatli")]))
            self.assertIn("denizcilik terimleri", cast_hint(store.load()[0]))
            self.assertNotIn("denizcilik terimleri", cast_hint(other.load()[0]))
            self.assertEqual(other.load()[0]["actors"][0]["speech"], dict(pace="atik"))

    def test_short_writer_receives_schema_and_acting_rules_in_one_request(self):
        draft = play(dict(words="yerel deyimler", humor=None, anger="keskin"))
        for line in draft["scenes"][0]["lines"]:
            line["direction"] = "Son sözü tart."
        with patch.object(pilot_gemini, "request_json", return_value=draft) as write:
            result = pilot_gemini.adapt("Öykü", 2, two_stage=False)
        self.assertEqual(write.call_count, 1)
        self.assertIn(habits.PLAN, write.call_args.args[1])
        schema = pilot_writer._strict_schema(write.call_args.args[3])
        cast = schema["properties"]["cast"]
        self.assertEqual(cast["properties"]["A"]["properties"]["speech"]["anyOf"][0], {"$ref": "#/$defs/speech"})
        self.assertEqual(set(schema["$defs"]["speech"]["required"]), {*habits.FIELDS, "address"})
        self.assertEqual(result["cast"]["A"]["speech"], dict(words="yerel deyimler", anger="keskin"))

    def test_end_to_end_new_book_continuation_and_no_leak_to_next_book(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "stories").mkdir()
            for index, book in enumerate(("kıyı", "kıyı", "kent")):
                draft = play(dict(pace="ölçülü" if not index else "atik"), ("Deniz",))
                for key in ("take_policy", "speech_style", "voice_style", "recording_format"):
                    draft.pop(key)
                draft["scenes"][0]["lines"][0].update(direction="İlk sözü vurgula.", emotion="neutral",
                                                       text="Yola çıkalım.")
                out = root / f"out{index}"
                (root / "stories" / (book+".txt")).write_text("Yola çıkalım.", "utf8")
                with patch.object(pilot, "ROOT", root), patch.dict(pilot.os.environ, {
                        "PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}), patch.object(
                        pilot_gemini, "request_json", return_value=draft) as writer, patch.object(
                        pilot, "speak", return_value=b"12") as tts, patch.object(pilot, "verify"), patch.object(pilot, "render"):
                    pilot.run(book+".txt", 2, False, root / f"state{index}", out)
                self.assertEqual(writer.call_count, 1)
                self.assertEqual('"pace": "ölçülü"' in writer.call_args.args[1], index == 1)
                built = json.loads((out / "senaryo.json").read_text("utf8"))
                self.assertEqual(built["speech_style"], habits.STYLE)
                self.assertEqual(built["address_style"], radio_address.STYLE)
                self.assertEqual(tts.call_count, 1)
                self.assertEqual(tts.call_args.args[0], "Yola çıkalım.")
                self.assertIn("Çevik ve net konuş." if index == 2 else "Ölçülü ilerle.", tts.call_args.args[1])

    def test_long_writer_sends_locked_profile_to_each_scene_including_resume(self):
        _, roster = bind_cast(play(dict(pace="akıcı"), ("Elif",)), None, "model")
        outline = plan(4)
        outline["cast"]["A"]["speech"] = {"pace": "atik", "fear": "tutuk"}
        with TemporaryDirectory() as temp:
            draft = Path(temp)/"plan.json"
            args = ("Öykü", 10, "model", "final", draft, pilot.valid_script, cast_hint(roster))
            with patch.object(radio_episode, "request_json", side_effect=[outline, scene(275), RuntimeError("ara")]) as first:
                with self.assertRaisesRegex(RuntimeError, "ara"):
                    radio_episode.long_script(*args, roster=roster)
            approved = json.loads(draft.read_text("utf8"))["scenes"][0]
            with patch.object(radio_episode, "request_json", side_effect=[scene(275) for _ in range(3)]) as second:
                result = radio_episode.long_script(*args, roster=roster)
            self.assertEqual(result["scenes"][0], approved)
            self.assertEqual(second.call_count, 3)
            for call in first.call_args_list[1:] + second.call_args_list:
                self.assertIn(habits.WRITE, call.args[1])
                role = json.loads(call.args[2])["plan"]["cast"]["A"]
                self.assertEqual(role["speech"], dict(pace="akıcı", fear="tutuk"))

    def test_unknowns_ignored_and_no_false_personality_from_asides(self):
        script = play(dict(pace=["hızlı"], words="x"*61, humor=None, fear="bağır", address=[
            None, dict(name="Yabancı", form="resmi"), dict(name="Deniz", form="samimi")]))
        lines = [turn("A", perspective="narration") for _ in range(6)] + [turn("A", emotion="fear")] * 6
        habits.prepare(script["cast"], None, [dict(lines=lines)])
        self.assertNotIn("speech", script["cast"]["A"])
        lines += [turn("A", text=t) for t in ("Hani?", "Nerede?", "Niye?", "Sen de mi?")]
        habits.prepare(script["cast"], None, [dict(lines=lines)])
        self.assertEqual(script["cast"]["A"]["speech"], {"syntax": "soru ağırlıklı"})
        _, roster = bind_cast(script, None, "model")
        roster["actors"][0]["speech"]["pace"] = "yüksek"
        with self.assertRaises(ValueError):
            validate_roster(roster)

    def test_partner_only_in_clear_two_person_reply_even_in_joint_take(self):
        for names in (("Deniz", "Can"), ("Deniz", "Can", "Oya")):
            script = play(dict(address=[dict(name="Can", form="mesafeli")]), names)
            lines = script["scenes"][0]["lines"]
            lines[0], lines[1] = lines[1], lines[0]
            takes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
            reply = takes[0]["turns"][1]
            self.assertEqual("Mesafeni koru." in reply["direction"], len(names) == 2)
            self.assertEqual(reply["text"], lines[1]["text"])

    def test_only_bounded_cues_reach_the_voice_not_writer_prose(self):
        script = play(dict(pace="akıcı", words="kayıt dışı not", anger="keskin", fear="tutuk"))
        for emotion, expected in (("neutral", "Akıcı konuş."), ("fear", "İlk söze çekinerek gir."),
                                  ("anger", "Vurguları keskinleştir.")):
            original = turn("A", text="Soruşturma sürüyor.", emotion=emotion)
            script.update(emotion_style=radio_emotion.STYLE, diction_style="tr-v1")
            script["scenes"][0]["lines"] = [original]
            out = pilot.recording_scenes(script, "single")[0]["lines"][0]
            self.assertIn(expected, out["direction"])
            self.assertIn("Ş sesini net söyle.", out["direction"])
            self.assertNotIn("kayıt dışı", out["direction"])
            self.assertLessEqual(len(out["direction"]), 250)
            self.assertEqual(out["text"], original["text"])

    def test_legacy_pause_narration_and_protected_directions(self):
        script = play(dict(pace="atik", fear="tutuk"))
        for line in [turn("A", perspective="inner"), turn("A", perspective="narration"),
                     turn("A", "Yavaş konuş."), turn("A", _interrupted=True), turn("A", "Fısılda."),
                     turn("A", action_frame="reported")]:
            self.assertNotIn("Çevik", radio_delivery.stable(line, line, script, None)["direction"])
        beat = dict(emotion="fear", stage="held", unresolved=True)
        script["emotion_style"] = radio_emotion.STYLE
        line = turn("A")
        self.assertNotIn("çekinerek", radio_delivery.stable(line, line, script, beat)["direction"])
        legacy = deepcopy(script)
        legacy.pop("speech_style")
        before = pilot.recording_scenes(legacy, "single")
        legacy["cast"]["A"].pop("speech")
        self.assertEqual(before, pilot.recording_scenes(legacy, "single"))
        fixed, roster = bind_cast(legacy, None, "model")
        upgraded, new_roster = bind_cast(script, roster, "model")
        self.assertEqual(upgraded["cast"]["A"]["speech"]["pace"], "atik")
        self.assertNotIn("speech", roster["actors"][0])
        restored, _ = bind_cast(fixed, new_roster, "model", recorded=True)
        self.assertEqual(fixed, restored)

    def test_existing_scene_direction_has_priority(self):
        speech = dict(anger="telaşlı", address=[dict(name="Can", form="mesafeli")])
        self.assertEqual(habits.cue(speech, "anger", None, "Tepkini dizginle."), "")
        self.assertEqual(habits.cue(speech, None, "Can", "Bu kez içten davran."), "")

    def test_player_escapes_profile_and_omits_empty_cards(self):
        script = play(dict(words="Somut <örnek>", address=[dict(name="Can", form="resmi")]), ("Deniz",))
        rows = [dict(scene=1, line=1, start_ms=0, end_ms=810, name="Deniz", mode="scene", boundary="tek")]
        with TemporaryDirectory() as tmp:
            player(Path(tmp), script, rows, {"duration_s": 3}, 0)
            page = (Path(tmp)/"dinle.html").read_text("utf8")
            self.assertIn("Somut &lt;örnek&gt;", page)
            self.assertNotIn("Somut <örnek>", page)
            self.assertIn("Hitap · Can", page)
            script["cast"]["A"].pop("speech")
            player(Path(tmp), script, rows, {"duration_s": 3}, 0)
            self.assertNotIn("Karakterlerin konuşma alışkanlıkları", (Path(tmp)/"dinle.html").read_text("utf8"))
