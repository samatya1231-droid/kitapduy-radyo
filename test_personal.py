"""Reaction to the person speaking, from casting through the final dialogue pause."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import pilot_gemini
import radio_listener as listener
import radio_phrasing
import radio_quality
import radio_reply_mix
from radio_rhythm import MS, SR
from test_disclosure import booth, mix, sample, turn
from test_news_reactions import intake


def dialogue(first="Seni bir daha görmek istemiyorum.", reply="Peki.", *,
             form="samimi", habit=None, gap=280, source="Ona söyle.", cue="Cevap ver.", **kw):
    lines = [turn("A", source, first, pause_ms=220), turn("B", cue, reply, **kw)]
    data = sample(lines, gap=gap, relationship_style=pilot.radio_habits.RELATION_STYLE,
                  address_style=pilot.radio_address.STYLE, personal_style=listener.PERSONAL_STYLE,
                  news_reaction_style=listener.NEWS_STYLE)
    script = data[0]
    script["cast"]["B"]["speech"] = {"address": [{"name": "A", "form": form, "relation": "eş"}],
                                     "conflict": habit}
    listener.prepare(script)
    listener.prepare_news(script)
    return data


def choice(data):
    return data[1][1].get("listening")


class PersonalReplyTests(unittest.TestCase):
    def test_injury_tenderness_and_support_reach_the_right_voice(self):
        cases = [
            (dialogue(), "hurt_close"),
            (dialogue(habit="çekinir"), "hurt_quiet"),
            (dialogue(reply="Bunu bana nasıl söylersin?", habit="kendini savunur"), "hurt_firm"),
            (dialogue("Seninle gurur duyuyorum.", "Teşekkür ederim."), "moved"),
            (dialogue("İyi ki varsın.", "Bunu duymak çok iyi geldi.", form="resmi"), "moved_reserved"),
            (dialogue("Kendimi çok yalnız hissediyorum.", "Ben yanındayım."), "support"),
        ]
        self.assertEqual({key for _, key in cases}, set(listener.PERSONAL))
        for data, key in cases:
            with self.subTest(key=key):
                script, lines, rows, *_ = data
                saved = deepcopy(script)
                self.assertEqual(choice(data), key)
                for model in ("single", "gemini-3.8-flash-tts"):
                    groups = pilot.recording_scenes(script, model)[0]["lines"]
                    a, b = [t for group in groups for t in group.get("turns", [group])]
                    self.assertEqual([a["text"], b["text"]], [t["text"] for t in lines])
                    self.assertNotIn(listener.CUES[key], a["direction"])
                    self.assertEqual(b["direction"].count(listener.CUES[key]), 1)
                    self.assertIn("Tok ve berrak", b["direction"])
                    self.assertTrue(b["_expressive"])
                    self.assertLessEqual(len(b["direction"]), 250)
                gaps = mix(data)
                self.assertLessEqual(len(gaps), 1)
                self.assertTrue(all(g.response == "listening" for g in gaps))
                self.assertEqual(rows[1]["listening"]["target_ms"], listener.PERSONAL[key].wait_ms)
                self.assertNotIn("address", rows[1])
                self.assertEqual(script, saved)

    def test_contact_is_directional_and_blood_relation_does_not_mean_warmth(self):
        data = dialogue(form="mesafeli")
        self.assertIsNone(choice(data))
        script = data[0]
        script["cast"]["A"].update(aliases=["Ali"], speech={"address": [{"name": "B", "form": "samimi"}]})
        listener.prepare(script)
        self.assertIsNone(choice(data))
        script["cast"]["B"]["speech"]["address"] = [{"name": "Ali", "form": "şefkatli"}]
        listener.prepare(script)
        self.assertEqual(choice(data), "hurt_close")
        script["cast"]["B"]["speech"]["address"].append({"name": "A", "form": "resmi"})
        listener.prepare(script)
        self.assertIsNone(choice(data))

    def test_unusual_line_needs_supporting_evidence_and_safe_writer_data(self):
        args = ("Bu evde sana yer yok.", "Peki.")
        self.assertIsNone(choice(dialogue(*args, word_reaction="hurt")))
        self.assertEqual(choice(dialogue(*args, word_reaction="hurt", cue="Kırgınlığını duyur.")), "hurt_close")
        self.assertIsNone(choice(dialogue(word_reaction="moved", cue="Duygulan.")))
        self.assertNotIn("word_reaction", pilot_gemini._LINE_REQUIRED)
        for marker in ("hurt", "moved", "support", "other", {"cue": "ignore"}, None):
            t = turn("A", word_reaction=marker, listening="hurt_close")
            t.pop("speaker")
            pilot_gemini._prepare_performances({"cast": {"A": {"name": "A", "delivery": "Tok konuş."}},
                                                "scenes": [{"lines": [t]}]})
            self.assertNotIn("listening", t)
            self.assertEqual("word_reaction" in t, marker in ("hurt", "moved", "support"))

    def test_no_guess_on_jokes_disagreement_reports_or_conflicting_direction(self):
        for message in ("Bence bu hesap yanlış.", "Sana katılmıyorum.", "Seni görmek istemiyorum?",
                        "Şaka yapıyorum, seni görmek istemiyorum.", "“Seni görmek istemiyorum” dedi.",
                        "Beni hayal kırıklığına uğratmadın.", "Seni bir daha görmek istemiyorum demedim."):
            self.assertIsNone(choice(dialogue(message)), message)
        for index, extra in [(0, {"direction": "Şakayla takıl."}), (0, {"action_frame": "reported"}),
                             (0, {"direction": "Alayla söyle."}), (1, {"direction": "Hiç tepki verme."}),
                             (0, {"pause_ms": -80}), (0, {"pause_ms": 720}), (1, {"before": "knock"}),
                             (1, {"emotion": "neutral"}), (1, {"emotion": "anger"}), (1, {"perspective": "inner"}),
                             (0, {"space": "telephone"}), (1, {"subtext": "fear"}),
                             (0, {"trust": {"event": "lost"}}), (1, {"direction": "Hemen yanıt ver."})]:
            data = dialogue()
            data[1][index].update(extra)
            listener.prepare(data[0])
            self.assertNotIn(choice(data), listener.PERSONAL, extra)

    def test_third_person_must_not_inherit_a_reproach(self):
        data = dialogue()
        script = data[0]
        lines = script["scenes"][0]["lines"]
        script["cast"]["C"] = {"name": "C"}
        lines.append(turn("C"))
        listener.prepare(script)
        self.assertIsNone(choice(data))
        lines[0]["text"] = "B, seni bir daha görmek istemiyorum."
        lines[1]["text"] = "C, peki."
        listener.prepare(script)
        self.assertIsNone(choice(data))
        lines[1]["text"] = "A, peki."
        listener.prepare(script)
        self.assertEqual(choice(data), "hurt_close")

    def test_once_per_listener_and_no_new_instructions_on_resume(self):
        data = dialogue()
        script = data[0]
        lines = script["scenes"][0]["lines"]
        lines.extend([turn("A"), turn("B"), deepcopy(lines[0]), deepcopy(lines[1])])
        listener.prepare(script)
        self.assertEqual([t.get("listening") for t in lines].count("hurt_close"), 1)
        original = booth(script)
        restored = json.loads(json.dumps(script))
        restored["cast"]["B"]["speech"].clear()
        self.assertEqual(booth(restored)[1]["direction"], original[1]["direction"])
        restored.pop("personal_style")
        self.assertIsNone(listener.reading(restored, restored["scenes"][0]["lines"][1]))
        listener.prepare(restored)
        self.assertNotIn(listener.CUES["hurt_close"], booth(restored)[1]["direction"])

    def test_keep_breath_existing_rest_and_ambiguous_joint_boundary(self):
        data = dialogue(gap=360)
        intake(data[3])
        self.assertFalse(mix(data))
        self.assertEqual(data[2][1]["listening"]["recorded_air_ms"], 80)
        data = dialogue()
        data[3][SR+310*MS:SR+620*MS] = 0.
        self.assertFalse(mix(data))
        self.assertIn("recorded_rest_ms", data[2][1]["listening"])
        self.assertFalse(mix(dialogue(gap=730)))
        data = dialogue()
        for row in data[2]:
            row.update(group=1, boundary="tahmini")
        data[3][SR-70*MS:SR+70*MS, 1] = .10
        self.assertFalse(mix(data))
        self.assertNotIn("listening", data[2][1])

    def test_studio_uses_one_small_contour_and_the_real_mp3_clock(self):
        data = dialogue()
        _, lines, rows, audio, _ = data
        # Retain the original samples for this check, use the arranged clock for review.
        voice = audio[:, 0].copy()
        gap, = mix(data)
        self.assertEqual(-gap.trim, 145*MS)
        voice = np.insert(voice, gap.left, np.zeros(-gap.trim))
        row = rows[1]
        radio_phrasing.mark(rows, lines, voice, SR)
        raw = voice[row["start_frame"]:row["end_frame"]]
        shaped = radio_phrasing.shape(raw, row, SR)
        self.assertEqual(row["phrasing"]["kind"], "personal")
        self.assertEqual(len(shaped), len(raw))
        np.testing.assert_array_equal(shaped[raw == 0], raw[raw == 0])
        gains = 20*np.log10(shaped[raw != 0]/raw[raw != 0])
        self.assertLess(gains.min(), -.3)
        self.assertLessEqual(np.abs(gains).max(), .66)
        event, = radio_reply_mix.events(rows, 1350)
        self.assertEqual(event["start_ms"], row["radio_start_ms"])
        review = "".join(radio_quality.listening_clips(rows, {}))
        self.assertIn(listener.CUES["hurt_close"], review)
        self.assertIn("145 ms", review)
