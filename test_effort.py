"""Transient exertion belongs to the moving actor. No network or generated PCM."""

import unittest
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_physical as body
import radio_quality
import scene_rehearsal
from test_address import record
from test_knowledge import line
from test_physical import marks, prepared


def stage(*scenes):
    script = prepared(*scenes)
    script.update(effort_style=body.EFFORT_STYLE, tears_style=body.TEARS_STYLE)
    body.prepare(script)
    return script


def run_in(text="Dur!", **kwargs):
    return line("A", text, physical_state="winded", **kwargs)


class EffortTests(unittest.TestCase):
    def test_three_words_in_one_breath_longer_sentence_has_room_to_recover(self):
        for text, note, floor in [("Dur, beni bekle!", "Tek kısa solukta", 365),
                                  ("Dur, seni arayan adam hâlâ orada!", "Anlam aralarında", 470)]:
            script = stage([run_in(text), line("B", "Kim?"), line("A", "Yolda gördüğümüz adam.")])
            a, b, c = record(script)
            self.assertEqual(a["text"], text)
            self.assertIn(note, a["direction"])
            self.assertIn("Soluğun düzene", c["direction"])
            self.assertFalse(b.get("_effort"))
            self.assertTrue(a["_expressive"] and c["_expressive"])
            self.assertEqual(body.performance(a["physical_beat"]).pause_ms, floor)
            self.assertEqual(a["physical_beat"]["shape"], c["physical_beat"]["shape"])
            self.assertTrue(all(len(t["direction"]) <= 250 for t in (a, b, c)))

    def test_two_actors_one_scene_and_sustained_anger(self):
        script = stage([line("A", "Dur!", direction="Koşarak içeri gir."),
                        line("C", "Yeter artık.", direction="Öfkeyle ayağa fırla.", emotion="anger"),
                        line("A", "Gelmeyecek."), line("C", "Hesap verecek.", emotion="anger")])
        a, b, c, d = record(script)
        self.assertEqual(marks(script), ["onset", "onset", "recovery", "recovery"])
        self.assertIn("Tek kısa solukta", a["direction"])
        self.assertIn("ilk vurguya", b["direction"])
        self.assertIn("Soluğun düzene", c["direction"])
        self.assertIn("Öfken yalnız vurguda", d["direction"])
        self.assertEqual([t["physical_beat"]["source"] for t in [a, b, c, d]], [1, 2, 1, 2])

    def test_self_control_from_character_or_local_note_is_not_lost(self):
        for habit, note in [("kontrollü", "Ayağa kalk."), ("tutuk", "Ayağa kalk."),
                            ("keskin", "Oturduğun yerden öfkeyle ayağa kalk. Öfkeni bastır.")]:
            script = stage([line("A", "Olmaz!", emotion="anger", direction=note),
                            line("B", "Neden?"), line("A", "Çünkü bu haksızlık.")])
            script["cast"]["A"]["speech"] = {"anger": habit}
            body.prepare(script)
            a, _, c = record(script)
            self.assertIn("Öfkeni bastır", a["direction"])
            self.assertEqual(c["physical_beat"]["shape"], "contained")
            self.assertIn("Öfkesini tutarak", body.label(c["physical_beat"]))

    def test_repeated_tag_does_not_restart_the_movement(self):
        script = stage([line("A", text, direction="Öfkeyle ayağa kalk. Son sözü vurgula.", physical_state="rising_angry")
                        for text in ["Hayır.", "Beni dinle.", "Buna izin vermem."]])
        a, b, c = record(script)
        self.assertEqual(marks(script), ["onset", "recovery", None])
        self.assertIn("kalkışın", a["direction"])
        self.assertNotIn("ayağa kalk", b["direction"])
        self.assertFalse(c.get("_effort"))
        self.assertNotIn("ayağa kalk", c["direction"])
        self.assertIn("Son sözü vurgula.", c["direction"])

    def test_never_infer_action_from_words_foley_bystander_or_conflicting_notes(self):
        for t in [line("A", "Koşarak geldim!", before="steps"),
                  line("A", "Dur!", emotion="anger"), line("A", "Dur!", direction="Ayağa kalk."),
                  line("A", "Dur!", direction="Öfkeyle ayağa kalkan adama seslen."),
                  line("A", "Dur!", direction="Öfkeyle ayağa kalkma.", physical_state="rising_angry"),
                  run_in(direction="Koşarak içeri gelen çocuğa seslen."), run_in(action_frame="reported"),
                  run_in(perspective="inner"), run_in(space="telephone"), run_in(undertone="fear"),
                  run_in(direction="Öfkeyle ayağa kalk."), run_in(direction="Nefesin düzeldi."),
                  run_in(direction="Sözünü kes."), run_in(pause_ms=-30),
                  line("N", "Geldi.", physical_state="winded")]:
            with self.subTest(turn=t):
                self.assertEqual(marks(stage([t])), [None])

    def test_same_character_nearby_with_no_reset(self):
        for middle, last in [(line("B", "Bir " * 29), {}), (line("B", "Bak.", pause_ms=701), {}),
                             (line("B", "Bak."), {"physical_state": "steady"}),
                             (line("B", "Bak."), {"character": "Başka biri"}),
                             (line("B", "Bak."), {"emotion": "relief"})]:
            s = stage([run_in(), middle, line("A", "Teşekkür ederim.", **last)])
            self.assertEqual(marks(s), ["onset", None, None])
        self.assertEqual(marks(stage([run_in()], [line("A", "Buradayım.")])), ["onset", None])
        s = stage([run_in("Çabuk " * 32), line("B", "Ne?"), line("A", "Koş.")])
        self.assertEqual(marks(s), ["onset", None, "recovery"])

    def test_skipped_onset_cannot_leak_into_next_line_or_review(self):
        s = stage([run_in(direction="Sesini kıs."), line("B", "Ne?"), line("A", "Gel.")])
        groups = pilot.recording_scenes(s, "single")
        self.assertFalse(any(t.get("_effort") for t in record(s)))
        body.freeze(s, groups)
        self.assertEqual(marks(s), [None, None, None])

    def test_shared_take_sends_acting_only_to_the_right_actor_and_review_pairs_them(self):
        t = scene_rehearsal.turn
        scene = {"cast": {"A": {"name": "Deniz", "delivery": "Berrak konuş.", "voice_type": "female"},
                          "B": {"name": "Can", "delivery": "Tok konuş.", "voice_type": "male"}},
                 "title": "Dönüş", "scenes": [{"id": "oda", "ambience": "room", "lines": [
                     t("Deniz", "Buna izin vermem.", "Söyle.", physical_state="rising_angry", emotion="anger"),
                     t("Can", "Neden?", "Cevap ver."), t("Deniz", "Çünkü bu haksızlık.", "Söyle.")]}]}
        with patch.dict(scene_rehearsal.SCENES, {"prova": lambda: scene}):
            script, groups = scene_rehearsal.prepare("prova")
        turns = groups[0]["lines"][0]["turns"]
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
        parts = model.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], ["Buna izin vermem.", "Neden?", "Çünkü bu haksızlık."])
        a, b, c = [p["speechMetadata"]["style"] for p in parts]
        self.assertIn("ilk vurguya", a)
        self.assertNotIn("Öfke", b)
        self.assertIn("Öfken yalnız", c)
        lines = script["scenes"][0]["lines"]
        rows = [dict(scene=1, line=i, name=x["character"], radio_start_ms=i*2000, radio_end_ms=i*2000+1200)
                for i, x in enumerate(lines, 1)]
        body.mark(script, rows, lines)
        clip, = radio_quality.physical_clips(rows, {})
        self.assertIn("Öfkeyle ayağa kalkış", clip)
        self.assertIn("İkisini sırayla dinle", clip)
        self.assertNotIn('data-start="3820"', clip)
        self.assertTrue(rows[0]["_keep_air"] and rows[2]["_intentional"])
        self.assertNotIn("_keep_air", rows[1])

    def test_no_pause_trim_and_no_change_to_earlier_plans(self):
        s = stage([run_in(pause_ms=150), line("B", "Ne?")])
        pcm = b"\x01\x01" * 8000
        with patch.object(pilot.radio_reaction, "may_pause", side_effect=AssertionError):
            self.assertIs(pilot.tighten_dialogue_pauses(pcm, record(s)), pcm)
        legacy = prepared([run_in(), line("B", "Dur.", direction="Öfkeyle ayağa kalk.")])
        a, b = record(legacy)
        self.assertIn(body.READINGS["winded"].onset, a["direction"])
        self.assertFalse(b.get("_effort"))
        self.assertNotIn("shape", a["physical_beat"])
