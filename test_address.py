import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_address as address
import radio_emotion
import radio_exchange
import radio_habits
import radio_impulse
import radio_phrasing
import radio_quality
import radio_rhythm
import radio_tension
from radio_rhythm import MS, SR
from test_cadence import pair
from test_emotion import turn
from test_habits import play


def example(form="samimi"):
    script = play({"address": [{"name": "Can", "form": form}]})
    script.update(address_style=address.STYLE, emotion_style=radio_emotion.STYLE,
                  impulse_style=radio_impulse.STYLE, tension_style=radio_tension.STYLE,
                  turn_style=radio_exchange.STYLE, response_style="responsive-v2", diction_style="tr-v1")
    lines = script["scenes"][0]["lines"]
    lines.reverse()
    lines[0]["text"] = "Yarın gelir misin?"
    lines[1]["text"] = "Sabah gelirim."
    return script, lines


def record(script):
    return [turn for scene in pilot.recording_scenes(script, "single")
            for line in scene["lines"] for turn in line.get("turns", [line])]


def mix(script, gap=600, breath=False):
    lines = script["scenes"][0]["lines"]
    src, rows, _, meta = pair(lines[0]["text"], lines[1]["text"], gap=gap)
    for row, line in zip(rows, lines, strict=True):
        row["name"] = line["character"]
    if breath:
        src[SR-120:SR+120, 1] = .014
    radio_emotion.mark(rows, script, planner=radio_tension.plan)
    out, updated, gaps = radio_rhythm.arrange(src, rows, lines, meta, script=script)
    np.testing.assert_array_equal(src[src[:, 0] != 0], out[out[:, 0] != 0])
    assert updated["takes"][-1]["end"] == len(out) == rows[-1]["end_frame"]
    return src, out, rows, gaps


class AddressTests(unittest.TestCase):
    def test_new_local_reproach_overrides_familiarity_but_resume_is_unchanged(self):
        js = {"cast": {"A": {"name": "Deniz", "speech": {"address": [{"name": "Can", "form": "samimi"}]}},
                       "B": {"name": "Can"}}}
        a = {"speaker": "A", "character": "Deniz", "text": "Biz buna karar vermiştik.",
             "direction": "Kırgınlığını duyur.", "pause_ms": 210}
        b = {"speaker": "B", "character": "Can", "text": "Kim karar verdi?", "pause_ms": 210}
        self.assertEqual(address.choose(b, a, None, js, {"A", "B"})["form"], "samimi")
        js["address_priority"] = address.PRIORITY
        self.assertIsNone(address.choose(b, a, None, js, {"A", "B"}))
        a["direction"] = "Anlat."
        self.assertEqual(address.choose(b, a, None, js, {"A", "B"})["form"], "samimi")

    def test_one_actor_four_listeners_same_text_identity_and_diction(self):
        self.assertEqual(set(address.MANNERS), set(radio_habits.ADDRESS))
        for form, manner in address.MANNERS.items():
            script, lines = example(form)
            lines[1]["text"] = "Soruşturma bitince gelirim."
            original = deepcopy(script)
            answer = record(script)[1]
            self.assertEqual(script, original)
            self.assertEqual(answer["text"], lines[1]["text"])
            self.assertTrue(answer["direction"].startswith("Berrak söyle. Son sözü tart. Ses rengini koru."))
            for cue in (manner.cue, "Son sözü tart.", "Ş sesini net söyle."):
                self.assertIn(cue, answer["direction"])
            self.assertNotIn("Can", answer["direction"])
            self.assertLessEqual(len(answer["direction"]), 250)

    def test_reverse_direction_and_another_book_do_not_inherit_a_form(self):
        script, lines = example()
        lines.append(turn("B", text="Ben de orada olurum.", character="Can"))
        self.assertNotIn(address.MANNERS["samimi"].cue, record(script)[2]["direction"])
        script["cast"]["B"]["speech"] = {"address": [{"name": "Deniz", "form": "resmi"}]}
        self.assertIn(address.MANNERS["resmi"].cue, record(script)[2]["direction"])
        other, _ = example()
        del other["cast"]["A"]["speech"]
        self.assertNotIn(address.MANNERS["samimi"].cue, record(other)[1]["direction"])
        self.assertNotIn("address", mix(other)[2][1])

    def test_same_person_changes_listener_between_joint_takes(self):
        script, lines = example()
        script["cast"]["C"] = {"name": "Ece", "delivery": "Açık söyle."}
        script["cast"]["A"]["speech"]["address"].append({"name": "Ece", "form": "resmi"})
        other = deepcopy(lines)
        other[0].update(character="Ece", speaker="C")
        script["scenes"].append({"id": "salon", "lines": other})
        scenes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
        answers = [scene["lines"][0]["turns"][1] for scene in scenes]
        self.assertEqual([a["speaker"] for a in answers], ["A", "A"])
        self.assertEqual(answers[0]["text"], answers[1]["text"])
        for i, form in enumerate(("samimi", "resmi")):
            self.assertIn(address.MANNERS[form].cue, answers[i]["direction"])
            self.assertNotIn(address.MANNERS[form].cue, answers[1-i]["direction"])

    def test_group_needs_one_named_contact_and_honours_aliases(self):
        script, lines = example()
        script["cast"]["C"] = {"name": "Ada", "aliases": ["Kaptan"], "delivery": "Açık söyle."}
        script["cast"]["A"]["speech"]["address"].append({"name": "Ada", "form": "mesafeli"})
        lines.append(turn("C", text="Bana uyar.", character="Ada"))
        for text in ("Sabah gelirim.", "Can, Ada, sabah gelirim.", "Hepiniz gelin, Can.", "Deniz, sen gel."):
            lines[1]["text"] = text
            self.assertFalse(any(m.cue in record(script)[1]["direction"] for m in address.MANNERS.values()))
        for name in ("Ada", "Kaptan", "Ada Hanım"):
            lines[1]["text"] = f"{name}, sabah gelirim."
            self.assertIn(address.MANNERS["mesafeli"].cue, record(script)[1]["direction"])
            self.assertFalse(address.choose(*lines[:2], None, script, set("ABC"))["reply"])
        lines[1]["text"] = "Sabah gelirim, Can."
        self.assertIn(address.MANNERS["samimi"].cue, record(script)[1]["direction"])

    def test_no_inference_across_scenes_or_into_a_protected_turn(self):
        for pos, change in [
            (0, {"pause_ms": -100}), (0, {"pause_ms": 720}), (0, {"after": "knock"}),
            (0, {"action_frame": "reported"}), (1, {"text": "“Can, gelirim” dedi."}),
            (1, {"text": "Başak Hanım, ben gelirim."}), (1, {"text": "Can ve Ada, gelin."}),
            (1, {"before": "keys"}), (1, {"perspective": "inner"}), (0, {"perspective": "narration"}),
            (1, {"emotion": "fear"}), (1, {"direction": "Hemen cevap ver."}),
            (1, {"direction": "Mesafeni koru."}), (1, {"direction": "Sözünü kes."}),
            (1, {"direction": "Fısılda."}), (1, {"direction": "Bir an bekle."}),
        ]:
            with self.subTest(change=change):
                script, lines = example()
                lines[pos].update(change)
                self.assertNotIn(address.MANNERS["samimi"].cue, record(script)[1]["direction"])
                self.assertNotIn("address", mix(script)[2][1])
        script, lines = example()
        script["scenes"].append({"id": "iki", "lines": [lines.pop()]})
        self.assertNotIn(address.MANNERS["samimi"].cue, record(script)[1]["direction"])

    def test_resume_keeps_legacy_direction(self):
        script, _ = example("mesafeli")
        del script["address_style"]
        direction = record(script)[1]["direction"]
        self.assertIn("Mesafeni koru.", direction)
        self.assertNotIn(address.MANNERS["mesafeli"].cue, direction)

    def test_silence_follows_relationship_without_retiming_speech(self):
        duration = {}
        for form in address.MANNERS:
            script, _ = example(form)
            _, _, rows, (gap,) = mix(script)
            duration[form] = (gap.right-gap.left-gap.trim) // MS
            self.assertEqual(rows[1]["address"]["form"], form)
            self.assertEqual(rows[1]["address"]["gap_change_ms"], -gap.trim // MS)
        self.assertEqual(sorted(duration, key=duration.get), ["samimi", "şefkatli", "resmi", "mesafeli"])
        script, _ = example("mesafeli")
        self.assertEqual(mix(script, 160)[3][0].trim, -135*MS)
        for length in (160, 600):
            src, out, rows, gaps = mix(script, length, breath=True)
            self.assertFalse(gaps)
            self.assertNotIn("gap_change_ms", rows[1]["address"])
            np.testing.assert_array_equal(src, out)

    def test_expression_only_touches_voiced_edges_and_leaves_headroom(self):
        script, lines = example("resmi")
        lines[1]["emotion"] = "neutral"
        _, out, rows, _ = mix(script)
        row = rows[1]
        radio_phrasing.mark(rows, lines, out[:, 0], SR)
        self.assertEqual(row["_phrasing"][0], "address")
        samples = out[row["start_frame"]:row["end_frame"], 0]
        result = radio_phrasing.shape(samples, row, SR)
        self.assertEqual(len(result), len(samples))
        self.assertLess(np.min(result*samples - samples**2), 0.)
        self.assertGreater(np.max(result*samples - samples**2), 0.)
        np.testing.assert_array_equal(samples[samples == 0], result[samples == 0])
        loud = np.full_like(samples, .92)
        self.assertLessEqual(float(radio_phrasing.shape(loud, row, SR).max()), .92001)

    def test_comparisons_use_the_master_clock_and_escape_names(self):
        rows = [{"name": "Can", "radio_start_ms": 3610}]
        for i, form in enumerate(("samimi", "samimi", "resmi"), 2):
            rows.append({"name": "<Deniz>", "line": i, "radio_start_ms": i*2600,
                         "radio_end_ms": i*2600+2200,
                         "address": {"name": "A&B", "form": form, "reply": True, "gap_change_ms": 75}})
        clips = list(radio_quality.address_clips(rows, {}))
        self.assertEqual(len(clips), 2)
        self.assertIn("&lt;Deniz&gt; → A&amp;B", clips[0])
        self.assertIn('data-start="3530" data-end="7400"', clips[0])
        self.assertIn("resmi · Cevap öncesi +75 ms", clips[1])
