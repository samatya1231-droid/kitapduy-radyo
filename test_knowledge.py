import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_writer
import radio_context
import radio_episode
import radio_knowledge as info
import radio_phrasing
import radio_quality
from radio_cast import CastStore
from radio_rhythm import SR
from test_address import example, mix, record
from test_emotion import turn
from test_episode import plan, scene

TOPIC = "mektubun yazarı"


def line(slot, text, event=None, topic=TOPIC, **fields):
    t = turn(slot, "Sözü tart.", text, character={"A": "Deniz", "B": "Can", "C": "Ada", "N": "Anlatıcı"}[slot],
             pause_ms=300)
    if event:
        t["knowledge"] = {"event": event, "topic": topic}
    return {**t, **fields}


def play(*scenes):
    script, _ = example()
    script["knowledge_style"] = info.STYLE
    script["scenes"] = [{"id": f"s{i}", "ambience": "room", "lines": lines} for i, lines in enumerate(scenes)]
    if any(t["speaker"] == "C" for lines in scenes for t in lines):
        script["cast"]["C"] = {"name": "Ada", "delivery": "Net söyle."}
    return script


def kinds(script):
    return [t.get("insight", {}).get("kind") for s in script["scenes"] for t in s["lines"]]


def history(state):
    return [{"name": "Can", "topic": TOPIC, "state": state}]


class KnowledgeTests(unittest.TestCase):
    def test_new_fact_before_a_separate_question(self):
        for text, event, topic, expected in (
            ("Bunu bilmiyordum. Bana verir misin?", "learn", TOPIC, "discover"),
            ("İlk kez duyuyorum! Mektup nerede?", None, TOPIC, "discover"),
            ("Bunu bilmiyordum. Anahtar sende mi?", "learn", "anahtar", None),
            ("Bunu bilmiyordum diye mi düşündün?", "learn", TOPIC, None),
            ("Bunu bilmiyordum... Öyle mi?", None, TOPIC, None),
            ("“Bunu bilmiyordum.” diye mi yazdı?", None, TOPIC, None),
        ):
            with self.subTest(text=text):
                story = play([line("A", "Mektubu Selin yazdı.", "reveal"),
                              line("B", text, event, topic=topic)])
                info.prepare(story)
                self.assertEqual(kinds(story), ["tell", expected])

    def test_question_disclosure_and_repeat_without_tags_or_future_leakage(self):
        sequence = [line("B", "Mektubu kim yazdı?"), line("A", "Mektubu Selin yazdı."), line("B", "Demek o yazdı.")]
        script = play(sequence, deepcopy(sequence))
        first = play(deepcopy(sequence))
        info.prepare(script)
        info.prepare(first)
        self.assertEqual(kinds(script), ["curious", "tell", "discover", "verify", "tell", "recognize"])
        self.assertEqual(record(first), record(script)[:3])
        self.assertEqual(list(radio_context.frames(script))[1], "reported")
        self.assertNotIn("action_frame", sequence[1])
        self.assertEqual(sequence[2]["insight"]["source"], 2)
        for t, k in zip(record(script), kinds(script), strict=True):
            self.assertIn(info.READINGS[k].cue, t["direction"])
            self.assertLessEqual(len(t["direction"]), 250)
            self.assertNotIn("mektubu kim", t["direction"].lower())

    def test_private_discovery_does_not_inform_the_other_actor(self):
        script = play([line("A", "İmza ona ait.", "learn", perspective="inner"),
                       line("B", "Kimden geldi?", "ask"), line("A", "İmzayı tanıyorum.", "know")])
        info.prepare(script)
        self.assertEqual(kinds(script), ["discover", "curious", "aware"])
        self.assertTrue(script["scenes"][0]["lines"][0]["insight"]["private"])
        self.assertIn(history("asked")[0], script["knowledge_end"])
        self.assertNotIn(info.READINGS["discover"].cue, record(script)[0]["direction"])

    def test_identity_and_turkish_diction_survive_a_long_local_cue(self):
        script = play([line("A", "Soruşturma dosyasını kim aldı?", "ask", "dosya",
                            direction="İpucunu bulduğunda son ayrıntıya dönerek muhatabının yüzündeki "
                                      "en ufak değişikliği bile fark etmeye çalış.")])
        info.prepare(script)
        direction = record(script)[0]["direction"]
        self.assertTrue(direction.startswith("Berrak söyle."))
        self.assertIn("Ş sesini net söyle.", direction)
        self.assertIn(info.READINGS["curious"].cue, direction)
        self.assertLessEqual(len(direction), 250)

    def test_named_group_listener_only_and_no_assumption_on_an_ambiguous_line(self):
        for text, expected in (("Can, imza Selin’e ait.", ["Can", "Deniz"]),
                               ("İmza Selin’e ait.", ["Deniz"]), ("Ada, Can, imzayı tanıdım.", ["Deniz"])):
            script = play([line("B", "Dinliyorum."), line("A", text, "reveal"), line("C", "Anladım.")])
            info.prepare(script)
            self.assertEqual(sorted(t["name"] for t in script["knowledge_end"]), expected)
            self.assertIsNone(kinds(script)[-1])

    def test_uncertainty_negation_reports_and_bluffs_are_not_disclosures(self):
        for text, change in [
            ("Belki Ali yazdı.", {}), ("Bunu bilmiyorum.", {}), ("Gönderen Ali mi?", {}),
            ("Gönderen Ali’ymiş.", {}), ("“Ali yazdı” dedi.", {}), ("İmza Ali’ye ait.", {"action_frame": "reported"}),
            ("İmza Ali’ye ait.", {"direction": "Blöf yap."}), ("İmza Ali’ye ait.", {"perspective": "narration"}),
            ("Bunu sana söyleyemem.", {}), ("Bunu biliyorum.", {"direction": "Bildiğini gizle."}),
        ]:
            with self.subTest(text=text, change=change):
                script = play([line("B", "Kimden geldi?", "ask"), line("A", text, "reveal", **change),
                               line("B", "Demek öyle.")])
                info.prepare(script)
                self.assertEqual(script["knowledge_end"], history("asked"))
                self.assertEqual(kinds(script), ["curious", None, None])

    def test_an_adverb_is_not_the_answer_to_who_and_a_different_question_stays_open(self):
        for answer in ("Mektubu güzel yazdı.", "Mektubu biri yazdı.", "Defteri Selin yazdı."):
            script = play([line("B", "Mektubu kim yazdı?"), line("A", answer)])
            info.prepare(script)
            self.assertEqual(kinds(script), ["curious", None])

    def test_reaction_expires_when_scene_person_or_subject_changes(self):
        for next_line in (line("B", "Tren kalkıyor."), line("B", "Yola çıkalım mı?", "ask", "yolculuk")):
            script = play([line("A", "Yazarı Selin.", "reveal"), next_line, line("B", "Anladım.")],
                          [line("B", "Demek öyle.")])
            info.prepare(script)
            self.assertNotIn("discover", kinds(script))
            self.assertIn(history("known")[0], script["knowledge_end"])
        script = play([line("A", "Yazarı Selin.", "reveal")], [line("B", "Demek öyle.")])
        info.prepare(script)
        self.assertEqual([t["name"] for t in script["knowledge_end"]], ["Deniz"])

    def test_same_text_different_listeners_prior_knowledge_and_studio_timing(self):
        durations = []
        for state, kind in (("known", "recognize"), ("suspects", "weigh"), ("asked", "discover")):
            script = play([line("A", "Yazarı Selin.", "reveal"), line("B", "Bunu deftere geçirelim.", "learn")])
            script["knowledge_start"] = history(state)
            original = deepcopy(script)
            info.prepare(script)
            self.assertEqual(kinds(script), ["tell", kind])
            self.assertEqual(record(original)[1]["text"], record(script)[1]["text"])
            self.assertIn(info.READINGS[kind].cue, record(script)[1]["direction"])
            _, out, rows, (gap,) = mix(script, gap=740)
            durations.append(gap.right-gap.left-gap.trim)
            self.assertNotIn("address", rows[1])
            radio_phrasing.mark(rows, script["scenes"][0]["lines"], out[:, 0], SR)
            r = rows[1]
            samples = out[r["start_frame"]:r["end_frame"], 0]
            shaped = radio_phrasing.shape(samples, r, SR)
            self.assertEqual(r["phrasing"]["kind"], "insight")
            np.testing.assert_array_equal(samples[samples == 0], shaped[samples == 0])
            self.assertFalse(mix(script, gap=160, breath=True)[3])
        self.assertLess(durations[0], durations[1])
        self.assertLess(durations[1], durations[2])

    def test_stronger_acting_keeps_the_fact_but_not_a_second_direction(self):
        for notes in ({"direction": "Fısılda."}, {"emotion": "fear"}, {"direction": "Bir an bekle."},
                      {"trust": {"name": "Deniz", "form": "temkinli"}}):
            script = play([line("A", "Yazarı Selin.", "reveal"), line("B", "Şimdi anladım.", "learn", **notes)])
            info.prepare(script)
            self.assertIn(history("known")[0], script["knowledge_end"])
            self.assertNotIn(info.READINGS["discover"].cue, record(script)[1]["direction"])
            self.assertFalse(mix(script)[2][1]["insight"].get("active"))

    def test_topics_are_separate_bounded_and_cannot_become_spoken_directions(self):
        script = play([line("B", "Kimden geldi?", "ask", "MEKTUBUN YAZARI"),
                       line("B", "Kapıyı kim açtı?", "ask", "kapı"),
                       line("B", "Bir düşünelim.", "know", "<şüpheli>")])
        script["knowledge_start"] = history("known")
        info.prepare(script)
        self.assertEqual(kinds(script), ["verify", "curious", None])
        self.assertNotIn(TOPIC, record(script)[0]["direction"])
        roster = {"actors": [{"name": "Can"}], "previous": {"episode": 1, "knowledge": [
            {"name": "Can", "topic": f"ipucu {n}", "state": "known"} for n in range(40)]}}
        self.assertEqual(len(info.opening(roster, 2)), info.LIMIT)
        for n in (1, 3):
            self.assertFalse(info.opening(roster, n))
        self.assertFalse(info.opening(None, 2))

    def test_long_draft_only_passes_confirmed_past_to_next_scene(self):
        with TemporaryDirectory() as tmp:
            draft = Path(tmp, "draft.json")
            args = ("Bir mektup.", 10, "model", pilot_gemini.SERIAL_ENDING, draft, pilot.valid_script)
            first = scene(275)
            first["scene_tone"] = "korku"
            first["lines"][0]["physical_state"] = "winded"
            first["lines"][0]["movement"] = "far"
            first["lines"][0].update(knowledge={"topic": TOPIC, "event": "know"}, text="İmzayı biliyorum.")
            with patch.object(radio_episode, "request_json", side_effect=[plan(4), first, RuntimeError("ara")]) as start, \
                    self.assertRaisesRegex(RuntimeError, "ara"):
                radio_episode.long_script(*args)
            self.assertNotIn("kişilerin_bilgisi", json.loads(start.call_args_list[1].args[2]))
            with patch.object(radio_episode, "request_json", side_effect=[scene(275) for _ in range(3)]) as resume:
                result = radio_episode.long_script(*args, knowledge_start=history("suspects"))
            self.assertEqual(result["scenes"][0]["scene_tone"], "korku")
            self.assertEqual(result["scenes"][0]["lines"][0]["physical_state"], "winded")
            self.assertEqual(result["scenes"][0]["lines"][0]["movement"], "far")
            for call in [start.call_args, *resume.call_args_list]:
                self.assertIn("next_room", call.args[1])
                self.assertIn("physical_state", call.args[1])
                self.assertIn("scene_tone", call.args[1])
                self.assertIn("subtext", call.args[1])
                self.assertIn("notices", call.args[1])
                self.assertEqual(json.loads(call.args[2])["kişilerin_bilgisi"],
                                 [{"name": "Elif", "topic": TOPIC, "state": "known"}])

    def test_new_script_writer_and_resume_without_additional_model_calls(self):
        with TemporaryDirectory() as tmp, patch.object(pilot, "ROOT", Path(tmp)), \
                patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}), \
                patch.object(pilot, "speak", return_value=b"12"), patch.object(pilot, "verify"), \
                patch("radio_director.prepare"):
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories" / "iz.txt").write_text("İmza.\n=== BÖLÜM ===\nKâğıt.", encoding="utf8")
            store = CastStore(root, "iz")

            def finish(scenes, state, out):
                (out / "pilot.mp3").write_bytes(b"sample")

            def run(n, **options):
                out = root / f"out{n}"
                pilot.run("iz.txt", 2, False, root / f"state{n}", out, episode=n, **options)
                return json.loads((out / "senaryo.json").read_text("utf8"))

            one = play([line("A", "Bunu Selin yazdı.", "reveal"), line("B", "Anladım.")])
            two = play([line("B", "Kimden geldi?", "ask"), line("A", "Orada yazıyor.", subtext="sorrow"),
                        line("B", "İstersen biraz oturalım.", notices="comfort", direction="Destek ol.")])
            two["cast"] = {"A": two["cast"]["B"], "B": two["cast"]["A"]}
            two.update(theme="fantastik")
            two["scenes"][0]["scene_tone"] = "komedi"
            two["scenes"][0]["lines"][0]["physical_state"] = "waking"
            two["scenes"][0]["lines"][0]["movement"] = "near"
            for script in (one, two):
                script.pop("knowledge_style")
                for t in script["scenes"][0]["lines"]:
                    t.pop("speaker")
            with patch.object(pilot_gemini, "request_json", return_value=one) as write, \
                    patch.object(pilot, "render", side_effect=RuntimeError("durdu")), self.assertRaises(RuntimeError):
                run(1)
            self.assertEqual(write.call_count, 1)
            self.assertNotIn("previous", store.load()[0])
            schema = pilot_writer._strict_schema(write.call_args.args[3])
            self.assertIn("knowledge", json.dumps(schema))
            self.assertIn("subtext", json.dumps(schema))
            self.assertIn("notices", json.dumps(schema))
            self.assertIn("scene_tone", json.dumps(schema))
            self.assertIn("physical_state", json.dumps(schema))
            self.assertIn("physical_state", write.call_args.args[1])
            with patch.object(pilot_gemini, "request_json", return_value=two) as write, \
                    patch.object(pilot, "render", side_effect=finish):
                run(1, resume=True)
                snapshot = store.load()[0]["previous"]
                self.assertIn(history("known")[0], snapshot["knowledge"])
                next_script = run(2, isolated=True)
                self.assertEqual(next_script["genre_style"], pilot.radio_genre.STYLE)
                self.assertEqual(next_script["interplay_style"], pilot.radio_interplay.STYLE)
                self.assertEqual(next_script["soundscape_style"], pilot.radio_soundscape.STYLE)
                self.assertEqual(next_script["reaction_style"], pilot.radio_startle.STYLE)
                self.assertEqual(next_script["hesitation_style"], pilot.radio_subtext.HESITATION_STYLE)
                self.assertEqual(next_script["theme"], "fantastik")
                self.assertEqual(next_script["scenes"][0]["scene_tone"], "komedi")
                self.assertEqual(next_script["scenes"][0]["lines"][0]["physical_beat"]["kind"], "waking")
                self.assertEqual(next_script["scenes"][0]["lines"][0]["projection"]["kind"], "near")
                self.assertEqual(store.load()[0]["previous"], snapshot)
                self.assertEqual(kinds(next_script)[0], "verify")
                self.assertEqual(next_script["scenes"][0]["lines"][1]["undertone"], "sorrow")
                self.assertEqual(next_script["scenes"][0]["lines"][2]["perception"], {"source": 2, "kind": "comfort"})
                self.assertEqual(next_script, run(2, resume=True))
                self.assertEqual(write.call_count, 1)
                self.assertIn(TOPIC, write.call_args.args[1])

    def test_legacy_directions_and_review_clips(self):
        old = play([line("A", "Yazarı Selin.", "reveal"), line("B", "Anladım.")])
        old.pop("knowledge_style")
        before = record(old)
        info.prepare(old)
        self.assertEqual([t["direction"] for t in before], [t["direction"] for t in record(old)])
        rows = [{"line": i, "name": "Can <B>", "scene": 1, "radio_start_ms": i*2500,
                 "radio_end_ms": i*2500+2000, "insight": dict(t["insight"], topic="A & B")}
                for i, t in enumerate(old["scenes"][0]["lines"], 1)]
        html = "".join(radio_quality.knowledge_clips(rows, {}))
        self.assertIn("A &amp; B", html)
        self.assertIn("Can &lt;B&gt;", html)
        self.assertIn('data-start="2420" data-end="7000"', html)
