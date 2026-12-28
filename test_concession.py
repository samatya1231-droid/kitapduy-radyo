"""A character can give ground without breaking character or splitting the take."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pilot
import pilot_mix
import radio_quality
import radio_rethink as rt
import radio_studio
import radio_tension
import radio_wordmarks
import scene_rehearsal as sr
from radio_rhythm import MS
from test_turns import tone


CLAIM = "Kapının içeriden kilitli olduğunu unutuyorsun."
REPLY = "Buna katılmıyorum… ama sen haklısın."
HOT = "Öfkeyle başla, sonra ona hak ver."


def rehearse(text=REPLY, cue=rt.CONCESSION_NOTE, *, anger=None, first=None, **edits):
    raw = sr._empty_chair()
    if anger:
        raw["cast"]["B"]["speech"]["anger"] = anger
    lines = raw["scenes"][0]["lines"] = [
        sr.turn("Duru", CLAIM, "Açık konuş."),
        sr.turn("Emre", text, cue, **edits),
        sr.turn("Duru", "Burada bekleyelim.", "Sadece söyle."),
        sr.turn("Emre", "Peki, bekleyelim.", "Kısa cevap ver."),
    ]
    lines[0].update(first or {})
    with patch.dict(sr.SCENES, {"test": lambda: raw}):
        script, groups = sr.prepare("test")
    return script, [t for g in groups[0]["lines"] for t in g.get("turns", [g])]


class ConcessionTests(unittest.TestCase):
    def test_agreement_and_uncertainty_land_on_different_words(self):
        for text, kind, cut in (
                (REPLY, "concede", 2),
                ("Bu imkânsız! Dur bir dakika, sen haklısın.", "concede", 2),
                ("Bu doğru değil, fakat siz haklıymışsınız.", "concede", 3),
                ("Bu doğru değil… Ben yanılmışım.", "concede", 3),
                ("Ben haklıyım... Yok, siz haklıymışsınız.", "concede", 2),
                ("Sana katılmıyorum ama haklı olabilirsin.", "consider", 2),
                ("Yanılıyorsun, ama belki de sen haklısın.", "consider", 1),
                ("Bu olamaz… Haklı olabilirsiniz.", "consider", 2)):
            with self.subTest(text=text):
                script, turns = rehearse(text)
                reply = turns[1]
                info = reply["_rethink"]
                self.assertEqual((info["kind"], info["after_word"], info["heard_back"]), (kind, cut, 1))
                self.assertEqual(reply["text"], text)
                self.assertEqual(reply["speaker"], "B")
                self.assertIn(rt.READINGS[kind].cue, reply["direction"])
                self.assertNotIn(rt.CONCESSION_NOTE, reply["direction"])
                self.assertNotIn("_response", reply)
                self.assertLessEqual(len(reply["direction"]), 250)
                self.assertEqual(script["scenes"][0]["lines"][1]["rethink"], info)

    def test_opening_anger_does_not_restart_the_quarrel(self):
        cues = set()
        for manner in ("keskin", "tutuk", "kontrollü", "telaşlı"):
            script, turns = rehearse("Hayır, kabul etmiyorum! Ama sen haklısın.", HOT,
                                     anger=manner, emotion="anger")
            t = turns[1]
            self.assertEqual(t["_rethink"]["kind"], "concede")
            self.assertNotIn("_entrance", t)
            self.assertNotIn("_handoff", t)
            self.assertTrue(t["_expressive"])
            self.assertIn("Yaşın ve aksanın aynı kalsın.", t["direction"])
            self.assertNotIn("Öfkeyi vurguyla ver.", t["direction"])
            self.assertEqual(t["direction"].count("Bir an dur."), 1)
            self.assertIn("hak ver.", t["direction"])
            cues.add(t["direction"])
            beats, = radio_tension.plan(script)
            self.assertFalse(any(b and b["emotion"] in ("anger", "tension") for b in beats[1:]))
        self.assertEqual(len(cues), 4)
        script, turns = rehearse("Yanılıyorsun! Belki de haklısın.", HOT, anger="kontrollü")
        self.assertEqual(turns[1]["_rethink"]["kind"], "consider")
        self.assertIn("Hâlâ emin değilsin", turns[1]["direction"])
        self.assertNotIn("hak ver.", turns[1]["direction"])
        self.assertIn("iki kelime", turns[1]["direction"])

    def test_both_sides_of_a_turn_must_be_present_even_with_a_writer_tag(self):
        for text in ("Hayır, haklısın.", "Ben de öyle düşünüyorum, sen haklısın.",
                     "Beni dinle, sen haklısın.", "Haklısın ama buna katılmıyorum.",
                     "Buna katılmıyorum ama haklısın sanma.", "Bu olamaz, haklı değilsin.",
                     "Buna katılmıyorum ama o haklı.", "İmkânsız! Haklı mısın?",
                     "İmkânsız! Sen haklısın ama yine de olmaz.", "“Bu olamaz… Haklısın” dedi.",
                     "Sana katılmıyorum ama kapıyı açacağım.", "Sana katılıyorum, haklısın."):
            with self.subTest(text=text):
                self.assertNotIn("_rethink", rehearse(text)[1][1])

    def test_special_directions_and_unheard_or_unrelated_speech_have_priority(self):
        for edits in ({"cue": "Alayla söyle."}, {"cue": "Tek nefeste söyle."}, {"cue": "Fikrini değiştirme."},
                      {"cue": "Öfkeni sonuna kadar koru."}, {"cue": "Sözünü kes."},
                      {"pause_ms": -100}, {"action_frame": "reported"}, {"emotion": "neutral"},
                      {"space": "telephone"}, {"emotion_hold": True}, {"before": "knock"},
                      {"first": {"action_frame": "reported"}}, {"first": {"pause_ms": 900}},
                      {"first": {"character": "Emre"}}, {"first": {"after": "steps"}}):
            with self.subTest(edits=edits):
                self.assertNotIn("_rethink", rehearse(**edits)[1][1])

    def test_resume_requires_the_same_decision_and_the_same_conversation(self):
        script, turns = rehearse()
        saved = json.loads(json.dumps(script))
        singles = pilot.recording_scenes(saved, "single")[0]["lines"]
        self.assertEqual(singles[1]["direction"], turns[1]["direction"])
        self.assertEqual(singles[1]["_rethink"], turns[1]["_rethink"])
        self.assertEqual(saved, script)
        for edit in ({"kind": "consider"}, {"after_word": 4}, {"target_ms": 481}, {"heard_back": True}):
            stale = deepcopy(script)
            stale["scenes"][0]["lines"][1]["rethink"].update(edit)
            self.assertNotIn("_rethink", pilot.recording_scenes(stale, "single")[0]["lines"][1])
        prior = deepcopy(script)
        prior.pop("concession_style")
        self.assertNotIn("_rethink", pilot.recording_scenes(prior, "single")[0]["lines"][1])
        self.assertEqual(len(pilot.recording_scenes(script, "single")[0]["lines"]), 4)
        script["scenes"][0]["lines"][0]["action_frame"] = "reported"
        self.assertNotIn("_rethink", pilot.recording_scenes(script, "single")[0]["lines"][1])

    def test_measured_change_only_inside_the_line_and_correct_audition(self):
        for timed in (False, True):
            with self.subTest(timed=timed), TemporaryDirectory() as tmp:
                script, _ = rehearse(cue=HOT)
                folder = Path(tmp)
                radio_studio.write(folder/"senaryo.json", script)
                for n in range(1, 5):
                    pcm = tone(1400, .14, hz=180+n%2*45)
                    if n == 2:
                        pcm = tone(860, .14) + bytes(2*MS*200) + tone(1260, .14)
                    path = folder/f"01-{n:02d}.pcm"
                    path.write_bytes(pcm)
                    if n == 2 and timed:
                        marks = [[0, 340], [355, 850], [1070, 1370], [1400, 1750], [1800, 2320]]
                        radio_wordmarks.store(path, pcm, REPLY, [[a*MS, b*MS] for a, b in marks], pilot.save)
                pilot_mix.render(pilot.recording_scenes(script, "single"), folder, folder)
                radio_studio.render_studio(folder, theme="kapali")
                result = json.loads((folder/"zamanlama.json").read_bytes())
                rows = result["lines"]
                note = rows[1]["rethink"]
                self.assertEqual(note["from_line"], 1)
                edits = [e for e in result["events"] if e.get("response") == "self_edit"]
                self.assertEqual(len(edits), int(timed))
                if timed:
                    self.assertEqual(note["status"], "shaped")
                    self.assertEqual((note["recorded_ms"], note["duration_ms"]), (200, 290))
                    self.assertGreater(edits[0]["start_ms"], rows[1]["radio_start_ms"])
                    self.assertLess(edits[0]["end_ms"], rows[1]["radio_end_ms"])
                    left, right = rows[1]["phrasing"]["parts"]
                    self.assertLess(left[2], right[2])
                    self.assertLessEqual(left[1], note["start_ms"])
                    self.assertGreaterEqual(right[0], note["start_ms"]+note["duration_ms"])
                else:
                    self.assertEqual(note["status"], "directed")
                    self.assertNotIn("added_ms", note)
                    self.assertNotIn("phrasing", rows[1])
                card, = radio_quality.rethink_clips(rows)
                self.assertIn("Önceki sözle birlikte dinle", card)
                self.assertIn("İtirazın nasıl yumuşadığını dinle", card)
                self.assertNotIn("hatırlıyor", card)
                self.assertIn("1. repliğe yanıt", (folder/"dinle.html").read_text("utf8"))
