import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_address as address
import radio_episode
import radio_habits
import radio_hurt
import radio_quality
import radio_rapport as rapport
import radio_trust
import scene_rehearsal
from radio_cast import CastStore
from test_address import mix, record
from test_episode import plan, scene
from test_trust import dialogue, replies


def prepare(script, initial=()):
    script.update(rapport_style=address.RAPPORT_STYLE, relationship_style=radio_habits.RELATION_STYLE,
                  hurt_style=radio_hurt.STYLE, rapport_start=list(initial))
    trust_start = script.get("trust_start", [])
    radio_trust.prepare(script)
    radio_hurt.prepare(script)
    rapport.prepare(script, trust_start)
    takes = pilot.recording_scenes(script, "single")
    rapport.freeze(script, takes)
    return [t.get("_rapport") for t in record(script)[1::2]]


class RapportTests(unittest.TestCase):
    def test_same_words_and_voice_but_gradual_easing_in_booth_and_studio(self):
        s = dialogue("Sabah gelirim.", "Sana güveniyorum.", "Sabah gelirim.",
                     "Beni hiç yalnız bırakmadın.", "Sabah gelirim.", form="mesafeli")
        old = deepcopy(s)
        self.assertEqual(prepare(s), [None, "opening", "opening", "opening", "easy"])
        self.assertEqual(s["cast"], old["cast"])
        takes = record(s)
        self.assertEqual(takes[1], record(old)[1])
        self.assertEqual([t["text"] for t in takes], [t["text"] for t in record(old)])
        self.assertIn(address.RAPPORT["opening"].cue, takes[3]["direction"])
        self.assertIn(address.RAPPORT["easy"].cue, takes[-1]["direction"])
        self.assertTrue(all("Yaşın ve aksanın aynı kalsın" in t["direction"] for t in takes[1::2]))
        rows, sizes = [], []
        for index in (0, 2, 4):
            part = dict(s, scenes=[s["scenes"][index]])
            _, out, pair, _ = mix(part)
            sizes.append(len(out))
            self.assertFalse(mix(part, gap=160, breath=True)[-1])
            rows.append(dict(pair[1], line=index+1, radio_start_ms=index*4000, radio_end_ms=index*4000+1700))
        self.assertGreater(sizes[0], sizes[1])
        self.assertGreater(sizes[1], sizes[2])
        html = "".join(radio_quality.trust_clips(rows, {}))
        self.assertLess(html.index("İlk yumuşama"), html.index("Yerleşen yakınlık"))
        self.assertIn("Yerleşen yakınlık", radio_habits.address_label(rows[-1]["address"]))

    def test_one_direction_one_listener_and_formal_respect(self):
        s = dialogue("Can Bey, size güveniyorum.", "Sabah gelirim.", "Beni yalnız bırakmadınız.",
                     "Sabah gelirim.", form="resmi")
        s["cast"]["A"]["speech"]["address"][0]["relation"] = "amir"
        s["cast"]["B"]["speech"] = {"address": [{"name": "Deniz", "form": "mesafeli"}]}
        self.assertEqual(prepare(s)[-1], "easy")
        self.assertIn(address.FORMAL_RAPPORT["easy"].cue, record(s)[-1]["direction"])
        self.assertEqual(s["rapport_end"], [{"speaker": "Deniz", "listener": "Can", "state": "close"}])
        group = dialogue("Ali, sana güveniyorum.", form="mesafeli")
        group["cast"]["C"] = {"name": "Ada", "aliases": ["Ali"], "delivery": "Berrak söyle."}
        lines = group["scenes"][0]["lines"]
        question, answer = lines
        lines.extend([dict(question, character="Ada", speaker="C"), dict(answer, text="Can, sabah gelirim."),
                      dict(question), dict(answer, text="Ali, sabah gelirim.")])
        prepare(group)
        self.assertNotIn("rapport", lines[3])
        self.assertEqual(lines[5]["rapport"], {"name": "Ada", "stage": "opening", "played": True})
        self.assertNotIn("rapport", lines[2])
        answer["text"] = "Sana güveniyorum."
        self.assertFalse(rapport.track(group, [], []))

    def test_no_automatic_progress_for_repetition_elapsed_time_or_one_scene(self):
        s = dialogue("Sana güveniyorum.", "Güvenimi kazandın.", "Sana güvenebileceğimi biliyorum.",
                     "Özür dilerim.", "Sabah gelirim.", form="mesafeli")
        self.assertEqual(prepare(s)[-1], "opening")
        s = dialogue("Sana güveniyorum.", "Beni yalnız bırakmadın.", "Sabah gelirim.", form="mesafeli")
        s["scenes"] = [dict(s["scenes"][0], lines=[t for sc in s["scenes"] for t in sc["lines"]])]
        self.assertEqual(prepare(s)[-1], "opening")
        self.assertEqual(s["rapport_end"][0]["state"], "trust")

    def test_no_false_warmth_from_claims_or_indirect_speech(self):
        for text, extra in [
                ("Sana güveniyorum?", {}), ("Sana güveniyorum ama onlara güvenmiyorum.", {}),
                ("Sana güvenseydim anlatırdım.", {}), ("“Sana güveniyorum” dedi.", {}),
                ("Peki.", {"trust_change": "restored"}), ("Teşekkür ederim.", {}),
                ("Sana güveniyorum.", {"subtext": "deception"}), ("Beni yalnız bırakmadın.", {"space": "telephone"}),
                ("Sana güveniyorum.", {"direction": "Alay ederek söyle."}),
                ("Sana güveniyorum.", {"direction": "Kimliğini gizle."}),
                ("Sana güveniyorum.", {"action_frame": "reported"}),
                ("Sana güveniyorum.", {"perspective": "inner"})]:
            with self.subTest(text=text, extra=extra):
                s = dialogue(text, "Sabah gelirim.", form="mesafeli")
                replies(s)[0].update(extra)
                self.assertFalse(any(prepare(s)))
                self.assertNotIn("rapport_end", s)

    def test_rupture_stops_warmth_support_alone_cannot_repair_trust(self):
        s = dialogue("Sana güveniyorum.", "Artık sana içimi açabilirim.", "Sabah gelirim.",
                     "Bana yalan söyledin.", "Beni hiç yalnız bırakmadın.", "Sabah gelirim.",
                     "Sana yeniden güveniyorum.", "Sabah gelirim.", "Sabah gelirim.", form="mesafeli")
        self.assertEqual(prepare(s)[2:], ["easy", None, None, None, None, None, "opening"])
        s = dialogue("Sana güveniyorum.", "Beni çok kırdın.", "Sabah gelirim.", form="mesafeli")
        self.assertIsNone(prepare(s)[-1])
        self.assertFalse(s.get("rapport_end"))

    def test_explicit_distance_can_cool_an_initially_warm_relationship(self):
        s = dialogue("Sabah gelirim.", "Aramıza biraz mesafe koymak istiyorum.",
                     "Beni hiç yalnız bırakmadın.", "Sabah gelirim.", form="samimi")
        self.assertEqual(prepare(s), [None, "reserved", "reserved", "reserved"])
        self.assertIn(address.RAPPORT["reserved"].cue, record(s)[-1]["direction"])
        self.assertEqual(s["rapport_end"][0]["state"], "reserved")
        later = dialogue("Sana güveniyorum.", "Sabah gelirim.", form="mesafeli")
        self.assertEqual(prepare(later, s["rapport_end"]), ["opening", "opening"])

    def test_no_overriding_explicit_intent_warm_card_or_old_scripts(self):
        for form in ("samimi", "şefkatli"):
            s = dialogue("Sana güveniyorum.", "Sabah gelirim.", form=form)
            self.assertFalse(any(prepare(s)))
        s = dialogue("Sana güveniyorum.", "Sabah gelirim.", "Sabah gelirim.", "Sabah gelirim.", form="mesafeli")
        replies(s)[1]["direction"] = "Karşındakinden kuşkulan."
        replies(s)[2]["emotion"] = "anger"
        replies(s)[3]["direction"] = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
        self.assertEqual(prepare(s)[1:], [None, None, None])
        self.assertIn(replies(s)[3]["direction"], record(s)[-1]["direction"])
        self.assertNotIn("rapport", mix(dict(s, scenes=s["scenes"][-1:]))[2][1].get("address", {}))
        s.pop("rapport_style")
        self.assertTrue(all("_rapport" not in t for t in record(s)))

    def test_rehearsal_uses_real_grouped_recording_plan_and_ignores_invented_marks(self):
        sample = scene_rehearsal._empty_chair()
        del sample["cast"]["A"]["speech"]
        answers = ("Sabah gelirim.", "Sana güveniyorum.", "Beni hiç yalnız bırakmadın.", "Sabah gelirim.")
        sample["scenes"] = [dict(id=str(i), ambience="room", lines=[
            scene_rehearsal.turn("Emre", "Yarın gelir misin?", "Sor."),
            scene_rehearsal.turn("Duru", text, "Anlat.", rapport={"name": "Emre", "stage": "easy"}, _rapport="easy")
        ]) for i, text in enumerate(answers)]
        with patch.dict(scene_rehearsal.SCENES, {"sample": lambda: sample}):
            script, takes = scene_rehearsal.prepare("sample")
        self.assertNotIn("rapport", replies(script)[0])
        self.assertEqual(replies(script)[-1]["rapport"], {"name": "Emre", "stage": "easy", "played": True})
        self.assertEqual(takes, pilot.recording_scenes(script, script["recording"]["model"]))

    def test_only_adjacent_episode_unique_known_names_and_valid_state(self):
        entry = {"speaker": "Deniz", "listener": "Can", "state": "support"}
        roster = {"actors": [{"name": "Can"}, {"name": "Deniz"}],
                  "previous": {"episode": 2, "rapport": [entry, None, dict(entry, listener="Ada"),
                              dict(entry, state="invented"), dict(entry, speaker="Can")]}}
        self.assertEqual(rapport.opening(roster, 3), [entry])
        for episode in (1, 2, 4):
            self.assertFalse(rapport.opening(roster, episode))
        roster["previous"]["rapport"].append(dict(entry, state="close"))
        self.assertFalse(rapport.opening(roster, 3))
        self.assertFalse(rapport.opening(None, 3))

    def test_draft_uses_its_own_start_and_only_completed_scenes(self):
        outline = plan(4)
        outline["cast"]["B"] = {"name": "Can", "delivery": "Berrak konuş."}
        first = scene(275)
        first["lines"][0]["character"] = "Can"
        first["lines"][1]["text"] = "Beni hiç yalnız bırakmadın."
        entry = {"speaker": "Elif", "listener": "Can", "state": "trust"}
        with TemporaryDirectory() as folder:
            draft = Path(folder, "draft.json")
            args = ("İki yolcu.", 10, "model", pilot_gemini.SERIAL_ENDING, draft, pilot.valid_script)
            with patch.object(radio_episode, "request_json", side_effect=[outline, first, RuntimeError("ara")]) as start, \
                    self.assertRaisesRegex(RuntimeError, "ara"):
                radio_episode.long_script(*args, rapport_start=[entry])
            self.assertEqual(json.loads(start.call_args_list[1].args[2])["yakınlık"][0]["ton"], "hafifçe yumuşayan")
            with patch.object(radio_episode, "request_json", side_effect=[scene(275) for _ in range(3)]) as resume:
                result = radio_episode.long_script(*args)
            self.assertEqual(result["rapport_start"], [entry])
            self.assertFalse(any("rapport" in t for t in result["scenes"][0]["lines"]))
            for call in [start.call_args, *resume.call_args_list]:
                self.assertEqual(json.loads(call.args[2])["yakınlık"],
                                 [{"konuşan": "Elif", "kime": "Can", "ton": "rahat"}])

    def test_finished_episode_only_and_names_survive_slot_swap(self):
        with TemporaryDirectory() as temp, patch.object(pilot, "speak", return_value=b"12"), \
                patch.object(pilot, "verify"), patch.object(pilot, "ROOT", Path(temp)), \
                patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single"}), patch("radio_director.prepare"):
            root = Path(temp)
            (root / "stories").mkdir()
            (root / "stories" / "iki.txt").write_text("Bir.\n=== BÖLÜM ===\nİki.", encoding="utf8")
            store = CastStore(root, "iki")

            def run(n, **opts):
                script = dialogue("Sana güveniyorum.", form="mesafeli")
                if n == 2:
                    script = dialogue("Sabah gelirim.", "Hayatımı kurtardın.", "Sabah gelirim.", form="mesafeli")
                    script["cast"]["A"], script["cast"]["B"] = script["cast"]["B"], script["cast"]["A"]
                    for item in script["scenes"]:
                        for line in item["lines"]:
                            line["speaker"] = "B" if line["speaker"] == "A" else "A"
                        item["lines"][1]["direction"] = "Berrak söyle. Anlat."
                out = root / f"out{n}"
                with patch.object(pilot, "adapt", return_value=script):
                    pilot.run("iki.txt", 2, False, root / f"state{n}", out, episode=n, **opts)
                return json.loads((out / "senaryo.json").read_text("utf8"))

            with patch.object(pilot, "render", side_effect=RuntimeError("durdu")), \
                    self.assertRaisesRegex(RuntimeError, "durdu"):
                run(1)
            self.assertNotIn("previous", store.load()[0])
            with patch.object(pilot, "render", side_effect=lambda scenes, state, out:
                              (out / "pilot.mp3").write_bytes(b"example")):
                first = run(1, resume=True)
                self.assertEqual(replies(first)[0]["listening"], "take_in")
                self.assertNotIn("rapport", replies(first)[0])
                snapshot = store.load()[0]["previous"]
                self.assertEqual(snapshot["rapport"][0]["state"], "trust")
                second = run(2, isolated=True)
                self.assertEqual(store.load()[0]["previous"], snapshot)
                self.assertEqual([t["rapport"]["stage"] for t in replies(second)], ["opening", "opening", "easy"])
                self.assertTrue(all(t["rapport"]["played"] for t in replies(second)))
                self.assertEqual(second, run(2, resume=True))
                self.assertEqual(store.load()[0]["previous"]["rapport"][0]["state"], "close")
                run(1, resume=True)
                self.assertEqual(store.load()[0]["previous"]["episode"], 2)
