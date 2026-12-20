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
import radio_quality
import radio_trust as trust
from radio_cast import CastStore
from test_address import example, mix, record
from test_emotion import turn
from test_episode import plan, scene


def dialogue(*answers, form="samimi"):
    script, pair = example(form)
    script["trust_style"] = address.TRUST_STYLE
    script["scenes"] = []
    for n, reply in enumerate(answers):
        lines = deepcopy(pair)
        lines[1]["text"] = reply
        script["scenes"].append({"id": str(n), "ambience": "room", "lines": lines})
    return script


def replies(script):
    return [s["lines"][1] for s in script["scenes"]]


class TrustTests(unittest.TestCase):
    def test_break_and_repair_are_gradual_and_never_rewrite_earlier_speech(self):
        script = dialogue("Sabah gelirim.", "Bana yalan söyledin.", "Sabah gelirim.", "Sabah gelirim.",
                          "Özrünü kabul ediyorum.", "Sana yeniden güveniyorum.", "Sabah gelirim.", "Sabah gelirim.")
        original = deepcopy(script)
        trust.prepare(script)
        self.assertEqual([line.get("trust", {}).get("form") for line in replies(script)],
                         [None, None, "temkinli", "mesafeli", "mesafeli", None, "yumuşayan", None])
        self.assertEqual(script["trust_end"], [])
        self.assertEqual(script["cast"], original["cast"])
        delivered = record(script)[1::2]
        self.assertEqual([t["text"] for t in delivered], [t["text"] for t in replies(original)])
        self.assertEqual(delivered[0], record(original)[1])
        self.assertEqual(delivered[0]["direction"], delivered[-1]["direction"])
        for i, form in ((0, "samimi"), (2, "temkinli"), (3, "mesafeli"), (6, "yumuşayan")):
            self.assertIn(address.manner(form).cue, delivered[i]["direction"])
        self.assertNotIn(address.manner("samimi").cue, delivered[1]["direction"])

    def test_repeated_accusation_never_resets_distance_and_never_forces_familiarity(self):
        script = dialogue("Sana güvenmiyorum.", "Geleceğim.", "Sana artık güvenmiyorum.", "Geleceğim.",
                          "Güvenimi geri kazandın.", "Geleceğim.", "Geleceğim.", form="resmi")
        trust.prepare(script)
        self.assertEqual(replies(script)[2]["trust"]["form"], "mesafeli")
        self.assertEqual(replies(script)[3]["trust"]["form"], "mesafeli")
        self.assertIn(address.manner("resmi").cue, record(script)[-1]["direction"])

    def test_contradictions_and_reports_are_not_evidence_even_with_a_writer_tag(self):
        for text in ("Bana yalan söylemedin.", "Bana yalan söyledin mi?", "Bana yalan söyledin desem?",
                     "“Sana güvenmiyorum” dedi.", "Bana yalan söyledin diye düşünmüyorum.",
                     "Bana yalan söyledin ama artık sana güveniyorum.", "Can bana yalan söyledi.",
                     "Bana yalan söyledin...", "Bana yalan söyledin, öyle mi?", "Sana güveniyorum.",
                     "Özür dilerim.", "Defteri teslim ettim.", "Ona güvenmiyorum."):
            with self.subTest(text=text):
                script = dialogue(text, "Yarın gelirim.")
                replies(script)[0]["trust_change"] = "lost"
                trust.prepare(script)
                self.assertNotIn("trust_end", script)
        for change in ({"action_frame": "reported"}, {"perspective": "inner"}, {"perspective": "narration"},
                       {"direction": "Şaka yollu söyle."}, {"direction": "Onu inandırmak için rol yap."}):
            script = dialogue("Sana güvenmiyorum.")
            replies(script)[0].update(change)
            trust.prepare(script)
            self.assertNotIn("trust_end", script)

    def test_writer_hint_needs_a_concrete_line_in_the_right_direction(self):
        script = dialogue("Bunu benden sakladın.", "Sabah gelirim.")
        self.assertEqual(trust.track(script, [])[1], [])
        replies(script)[0]["trust_change"] = "lost"
        trust.prepare(script)
        self.assertEqual(script["trust_end"], [{"speaker": "Deniz", "listener": "Can", "form": "mesafeli"}])

    def test_trust_survives_a_scene_without_either_actor_and_then_returns_to_default(self):
        initial = [{"speaker": "Deniz", "listener": "Can", "form": "mesafeli"}]
        script = dialogue("Sabah gelirim.")
        script["scenes"][0]["lines"] = [turn("N", text="Aradan üç gün geçti.", perspective="narration")]
        self.assertEqual(trust.track(script, initial), ([None], initial))
        script = dialogue("Bana doğruyu söylediğini anladım.", "Seninle geleceğim.", "Sabah gelirim.")
        replies(script)[0]["trust_change"] = "restored"
        script["trust_start"] = initial
        trust.prepare(script)
        self.assertEqual(replies(script)[1]["trust"]["form"], "yumuşayan")
        self.assertNotIn("trust", replies(script)[2])
        self.assertEqual(script["trust_end"], [])

    def test_three_people_need_a_known_vocative_and_do_not_share_a_state(self):
        script = dialogue("Sana artık güvenmiyorum.", "Sabah gelirim.")
        script["cast"]["C"] = {"name": "Ece", "delivery": "Sesini koru."}
        script["cast"]["B"]["aliases"] = ["Kaptan"]
        script["cast"]["B"]["speech"] = {"address": [{"name": "Deniz", "form": "resmi"}]}
        first = script["scenes"][0]["lines"]
        first.extend([turn("C", text="Ne zaman gelirsin?", character="Ece"),
                      turn("A", text="Sabah gelirim, Ece.", character="Deniz")])
        self.assertEqual(trust.track(script, [])[1], [])
        first[1]["text"] = "Kaptan, sana güvenmiyorum."
        first.append(turn("B", text="Peki, Deniz.", character="Can"))
        trust.prepare(script)
        self.assertEqual(first[1]["trust"]["name"], "Can")
        self.assertFalse(any("trust" in t for t in first[2:]))
        self.assertEqual(replies(script)[1]["trust"]["form"], "temkinli")

    def test_directed_emotion_and_protected_pauses_take_precedence(self):
        for change in ({"emotion": "fear"}, {"action_frame": "reported"}, {"before": "knock"},
                       {"direction": "Bir an bekle."}, {"direction": "Fısılda."}):
            with self.subTest(change=change):
                script = dialogue("Sana güvenmiyorum.", "Sabah gelirim.", "Sabah gelirim.")
                replies(script)[1].update(change)
                replies(script)[2]["emotion"] = "neutral"
                trust.prepare(script)
                self.assertNotIn("trust", replies(script)[1])
                self.assertEqual(replies(script)[2]["trust"]["form"], "temkinli")

    def test_studio_uses_frozen_changes_and_respects_a_breath_on_the_right(self):
        script = dialogue("Sana güvenmiyorum.", "Sabah gelirim.", "Sabah gelirim.")
        trust.prepare(script)
        rows = []
        for n, item in enumerate(script["scenes"]):
            part = dict(script, scenes=[item])
            _, _, pair, gaps = mix(part, gap=160, breath=True)
            self.assertFalse(gaps)
            row = pair[1]
            row.update(line=n+1, radio_start_ms=n*6000+1250, radio_end_ms=n*6000+3400)
            rows.append(row)
        self.assertEqual([r.get("address", {}).get("form") for r in rows], [None, "temkinli", "mesafeli"])
        rows[0]["name"] = "<Deniz>"
        rows[0]["trust_change"]["name"] = "A&B"
        html = "".join(radio_quality.trust_clips(rows, {}))
        self.assertIn("&lt;Deniz&gt; → A&amp;B", html)
        self.assertIn('data-start="1130" data-end="3400"', html)
        self.assertLess(html.index("Temkinli cevap"), html.index("Mesafeli cevap"))

    def test_missing_history_and_wrong_episode_never_apply_a_future_state(self):
        entry = {"speaker": "Deniz", "listener": "Can", "form": "temkinli"}
        roster = {"actors": [{"name": "Can"}, {"name": "Deniz"}],
                  "previous": {"episode": 2, "trust": [entry, None, dict(entry, listener="Ece"),
                                                      dict(entry, form="samimi"), dict(entry, listener="Deniz")]}}
        self.assertEqual(trust.opening(roster, 3), [entry])
        for episode in (1, 2, 4):
            self.assertEqual(trust.opening(roster, episode), [])
        self.assertEqual(trust.opening(None, 1), [])

    def test_long_draft_restores_story_order_and_gives_the_writer_only_past_events(self):
        outline = plan(4)
        outline["cast"]["B"] = {"name": "Can", "delivery": "Berrak konuş."}
        opening = scene(275)
        opening["lines"][0]["character"] = "Can"
        opening["lines"][1]["text"] = "Bana yalan söyledin."
        with TemporaryDirectory() as temp:
            draft = Path(temp, "draft.json")
            args = ("İki yolcu.", 10, "model", pilot_gemini.SERIAL_ENDING, draft, pilot.valid_script)
            with patch.object(radio_episode, "request_json", side_effect=[outline, opening, RuntimeError("ara")]) as first, \
                    self.assertRaisesRegex(RuntimeError, "ara"):
                radio_episode.long_script(*args)
            self.assertNotIn("güven_durumu", json.loads(first.call_args_list[1].args[2]))
            with patch.object(radio_episode, "request_json", side_effect=[scene(275) for _ in range(3)]) as second:
                radio_episode.long_script(*args)
            for call in [first.call_args, *second.call_args_list]:
                self.assertEqual(json.loads(call.args[2])["güven_durumu"],
                                 [{"speaker": "Elif", "listener": "Can", "form": "temkinli"}])

    def test_only_a_finished_episode_advances_series_and_a_cached_take_keeps_its_choices(self):
        with TemporaryDirectory() as temp, patch.object(pilot, "speak", return_value=b"12"), \
                patch.object(pilot, "verify"), patch.object(pilot, "ROOT", Path(temp)), \
                patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single"}), patch("radio_director.prepare"):
            root = Path(temp)
            (root / "stories").mkdir()
            (root / "stories" / "iki.txt").write_text("Bir.\n=== BÖLÜM ===\nİki.", encoding="utf8")
            store = CastStore(root, "iki")

            def finish(scenes, state, out):
                (out / "pilot.mp3").write_bytes(b"example")

            def run(n, *, resume=False, isolated=False):
                script = dialogue("Bana yalan söyledin." if n == 1 else "Sabah gelirim.")
                if n == 2:
                    script["cast"]["A"], script["cast"]["B"] = script["cast"]["B"], script["cast"]["A"]
                    for line in script["scenes"][0]["lines"]:
                        line["speaker"] = "B" if line["speaker"] == "A" else "A"
                out = root / f"out{n}"
                with patch.object(pilot, "adapt", return_value=script):
                    pilot.run("iki.txt", 2, False, root / f"state{n}", out,
                              episode=n, resume=resume, isolated=isolated)
                return json.loads((out / "senaryo.json").read_text("utf8"))

            with patch.object(pilot, "render", side_effect=RuntimeError("durdu")), \
                    self.assertRaisesRegex(RuntimeError, "durdu"):
                run(1)
            self.assertNotIn("previous", store.load()[0])
            with patch.object(pilot, "render", side_effect=finish):
                run(1, resume=True)
                snapshot = store.load()[0]["previous"]
                self.assertEqual(snapshot["trust"][0]["form"], "temkinli")
                second = run(2, isolated=True)
                self.assertEqual(store.load()[0]["previous"], snapshot)
                self.assertEqual(replies(second)[0]["trust"], {"name": "Can", "form": "temkinli"})
                again = run(2, resume=True)
                self.assertEqual(second, again)
                self.assertEqual(store.load()[0]["previous"]["trust"][0]["form"], "mesafeli")
                run(1, resume=True)
                self.assertEqual(store.load()[0]["previous"]["episode"], 2)
