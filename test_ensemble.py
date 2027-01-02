"""Offline directing, speech adapter, resume and final listening checks."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pilot
import pilot_gemini as gemini
import pilot_writer
import radio_articulation
import radio_ensemble as ensemble
import radio_quality
import radio_studio as studio
import scene_rehearsal as sr
from radio_rhythm import MS
from test_reassure import staged

AUDITIONS = ("kiyi-feneri", "son-masa", "son-dilim")


def play(raw):
    with patch.dict(sr.SCENES, sample=lambda: raw):
        return sr.prepare("sample")


def scene(lines, cast=None, space="wood_room"):
    story = {"cast": cast or sr._train_cast(), "ensemble_style": ensemble.STYLE,
             "diction_style": "tr-v1", "scenes": [{"space": space, "lines": lines}]}
    turns = deepcopy(lines)
    ensemble.direct(turns, story["scenes"][0], story, lines, [None]*len(lines))
    return [t.get("_ensemble", {}) for t in turns]


def turn(slot, action=None, text="Söyle bakalım.", **extra):
    return dict(speaker=slot, direction="Ona dön.", play_action=action, text=text, pause_ms=260, **extra)


class Acting(TestCase):
    def test_precise_delivery_preserves_acting_and_legacy_scripts(self):
        for name, words in (("kiyi-feneri", {1: "mendireğin", 3: "avucunun"}),
                            ("son-masa", {0: "yarın da", 1: "anahtarı"})):
            script, groups = sr.prepare(name)
            turns = groups[0]["lines"][0]["turns"]
            previous = dict(script, articulation_style=radio_articulation.LEGACY_STYLE)
            old = pilot.recording_scenes(previous, script["recording"]["model"])[0]["lines"][0]["turns"]
            for i, word in words.items():
                self.assertIn(f"«{word}»", turns[i]["direction"])
                self.assertNotIn(f"«{word}»", old[i]["direction"])
                self.assertEqual(old[i]["text"], turns[i]["text"])
                self.assertLessEqual(len(turns[i]["direction"]), 250)
                self.assertEqual(turns[i].get("_ensemble"), old[i].get("_ensemble"))
        self.assertEqual(radio_articulation.cue("Yarından anahtarıma bakarım."), "")
        self.assertEqual(radio_articulation.cue("Yarın. Da demedim."), "")

    def test_only_a_plain_single_unscored_scene_skips_music_padding(self):
        row = dict(scene=1, mode="scene", music_mode="none")
        self.assertTrue(studio._unscored_dialogue([row, row]))
        self.assertFalse(studio._unscored_dialogue([]))
        for change in (dict(scene=2), dict(mode="narration"), dict(music_mode=None),
                       dict(music_cue="sting_reveal"), dict(after="keys"), dict(before="knock")):
            self.assertFalse(studio._unscored_dialogue([row, dict(row, **change)]))

    def test_punchline_retains_a_little_more_of_a_real_rest(self):
        timeline = studio.timeline

        def marked(script, meta, dry):
            rows = timeline(script, meta, dry)
            ensemble.mark(script, rows)
            return rows

        def edits(pause, render):
            script, _ = sr.prepare("son-dilim")
            with patch.object(studio, "timeline", render):
                *_, gaps = staged(script, pause_ms=pause, include_gaps=True)
            return {g.line: g.trim for g in gaps}

        old, new = edits(825, timeline), edits(825, marked)
        self.assertGreater(new[6], 0)
        self.assertLess(new.pop(6), old.pop(6))
        self.assertEqual(new, old)
        self.assertEqual(edits(340, timeline), edits(340, marked))

    def test_writer_vocabulary_and_untrusted_notes(self):
        self.assertEqual(set(gemini._LINE_FIELDS["play_action"]["enum"]), set(ensemble.ACTIONS))
        self.assertIn("play_action", gemini.PHYSICAL_GUIDE)
        self.assertNotIn("play_action", gemini._LINE_REQUIRED)
        for key in ensemble.ACTIONS:
            self.assertIn(key+"=", ensemble.GUIDE)
        schema = dict(type="object", properties=gemini._SCENE_FIELDS, required=gemini._SCENE_REQUIRED)
        _, allowed = pilot_writer._scene_format(schema)
        wire = {"lines": [{"notes": [{"play_action": "probe"}]}]}
        pilot_writer._restore_scene(wire, allowed)
        self.assertEqual(wire["lines"], [dict(play_action="probe")])
        raw = sr._ensemble_scene("Son Masa")
        raw["scenes"][0]["ensemble"] = {"1": {"cue": "injected"}}
        for t, value in zip(raw["scenes"][0]["lines"], ([], "Niyet oku.", 1, {}, None, False), strict=True):
            t.update(play_action=value, _ensemble={"cue": "injected"})
        clean = gemini._prepare_performances(raw)["scenes"][0]
        self.assertNotIn("ensemble", clean)
        self.assertFalse(any("play_action" in t or "_ensemble" in t for t in clean["lines"]))

    def test_all_readings_use_a_single_playable_cue(self):
        for key in ensemble.ACTIONS:
            note, _ = scene([turn("A", key), turn("B")])
            self.assertEqual(note["action"], key)
        for (first, second), (label, cue) in ensemble._TURNS.items():
            with self.subTest(first=first, second=second):
                notes = scene([turn("B", first), turn("A", second)])
                self.assertEqual((notes[1]["label"], notes[1]["cue"]), (label, cue))

    def test_role_and_motivation_across_turns(self):
        script, groups = sr.prepare("son-masa")
        take, = groups[0]["lines"]
        notes = script["scenes"][0]["ensemble"]
        self.assertTrue(notes["3"]["again"])
        self.assertEqual(notes["3"]["heard"], "refuse")
        self.assertIn("farklı bir gerekçeyle", take["turns"][2]["direction"])
        self.assertEqual(notes["5"]["heard"], "offer")
        first, _, reply = scene([turn("A", "appeal"), turn("B", "refuse"), turn("A", "appeal")])
        self.assertTrue(reply["again"])
        self.assertNotEqual(first["cue"], reply["cue"])

    def test_no_inference_from_speech_or_private_thoughts(self):
        for tag in (None, "dodge"):
            line = turn("A", tag, "Onu ikna et, ağzını ara.")
            line["direction"] = "Ona dön." if not tag else "İkna et."
            self.assertFalse(scene([line, turn("B")])[0])
        a, b = turn("A"), turn("B", "press")
        a["direction"] = "Konuyu değiştir."
        self.assertEqual(scene([a, b])[1]["heard"], "dodge")
        for change in (dict(perspective="inner"), dict(action_frame="reported"), dict(pause_ms=800),
                       dict(text="Ertesi sabah konuşuruz."), dict(text="“Söyle” dedi."),
                       dict(space="street"), dict(direction="İkna etme."), dict(before="knock")):
            with self.subTest(change=change):
                self.assertIsNone(scene([dict(a, **change), b])[1].get("heard"))

    def test_self_address_is_not_a_tactic_towards_the_partner(self):
        script, _ = sr.prepare("iki-bardak")
        self.assertNotIn("ensemble", script["scenes"][0])
        for local in ("Saate bakıp kendini ikna et.", "Kendi kendine söyle.", "İçinden geçir."):
            a, b = turn("A", "persuade"), turn("B", "refuse")
            a["direction"] = local
            first, second = scene([a, b])
            self.assertFalse(first)
            self.assertFalse(second["reply"])
        self.assertEqual(scene([dict(turn("A"), direction="Kendini savun."), turn("B")])[0]["action"], "defend")

    def test_ambiguous_partners_and_group_address(self):
        cast = sr._train_cast()
        cast["C"] = dict(name="Deniz")
        dialogue = [turn("A", "offer"), turn("B", "accept"), turn("C")]
        self.assertFalse(any(scene(dialogue, cast)))
        dialogue[0]["text"] = "Kerem, sana bir fikrim var."
        dialogue[1]["text"] = "Elif, tamam."
        self.assertEqual(scene(dialogue, cast)[1]["heard"], "offer")
        dialogue[1]["text"] = "Deniz, tamam."
        self.assertIsNone(scene(dialogue, cast)[1]["heard"])

    def test_existing_technical_and_acting_priorities_win(self):
        for veto in (dict(focus_word="adım"), dict(physical_beat=True), dict(movement="walking"),
                     dict(sound_reply=True), dict(sound_settle="ease"), dict(emotion="anger"),
                     dict(trust_change="lost"), dict(undertone="fear"), dict(rapport=dict(stage="reserved")),
                     dict(_scene_flow=True), dict(_handoff="cut_in"), dict(_response="shock"),
                     dict(_rethink=True), dict(direction="Sesini değiştir."), dict(pause_ms=-100),
                     dict(music_cue="sting_reveal"), dict(direction="Taklit et.")):
            with self.subTest(veto=veto):
                self.assertFalse(scene([dict(turn("A", "offer"), **veto), turn("B")])[0])
        self.assertFalse(any(scene([turn("A", "probe"), turn("B", "press")], space="telephone")))

    def test_hidden_fear_needs_evidence_and_uses_actor_habits(self):
        for fear, expected in (("tutuk", "guarded"), ("kontrollü", "steady"), ("telaşlı", "brisk")):
            raw = sr._ensemble_scene("Kıyı Feneri")
            raw["cast"]["B"]["speech"]["fear"] = fear
            script, groups = play(raw)
            turns = groups[0]["lines"][0]["turns"]
            self.assertEqual(script["scenes"][0]["ensemble"]["4"]["mask"], expected)
            self.assertIn(ensemble._MASK[expected], turns[3]["direction"])
            self.assertTrue(turns[3]["_expressive"])
            self.assertNotIn("Kendi kaygın", turns[4]["direction"])
            self.assertNotIn("sesini kıs", turns[3]["direction"])
        raw = sr._ensemble_scene("Kıyı Feneri")
        raw["scenes"][0]["lines"][3].pop("subtext")
        script, _ = play(raw)
        self.assertNotIn("4", script["scenes"][0].get("ensemble", {}))

    def test_no_new_spoken_words_or_calls_and_same_solo_repair(self):
        for name in AUDITIONS:
            script, groups = sr.prepare(name)
            take, = groups[0]["lines"]
            with patch.object(gemini, "generate_content") as call, patch.object(gemini, "_pcm"):
                gemini.speak_dialogue(take["turns"], gemini.VOICES)
            call.assert_called_once()
            parts = call.call_args.args[1]["contents"][0]["parts"]
            self.assertEqual([p["text"] for p in parts],
                             [l["text"] for l in sr.SCENES[name]()["scenes"][0]["lines"]])
            styles = [p["speechMetadata"]["style"] for p in parts]
            self.assertLessEqual(max(map(len, styles)), 250)
            self.assertTrue(all("Ses rengini koru" in s for s in styles))
            solo = pilot.recording_scenes(json.loads(json.dumps(script)), "single")[0]["lines"]
            self.assertEqual(styles, [t["direction"] for t in solo])
            if name == "son-dilim":
                self.assertIn("Ş sesini net söyle", styles[3])
                self.assertIn("«ben de»", styles[3])
                self.assertIn("Şakayı", styles[3])

    def test_legacy_and_clipped_instructions(self):
        script, groups = sr.prepare("son-masa")
        groups[0]["lines"][0]["turns"][1]["direction"] = "Kendi tonunu koru."
        ensemble.freeze(script, groups)
        self.assertNotIn("2", script["scenes"][0]["ensemble"])
        script.pop("ensemble_style")
        turns = pilot.recording_scenes(script, "single")[0]["lines"]
        self.assertFalse(any("_ensemble" in t for t in turns))

    def test_dry_clock_report_is_read_only_and_rejects_uncertain_gaps(self):
        script, _ = sr.prepare("son-dilim")
        _, rows, _ = staged(script)
        ensemble.mark(script, rows)
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        clocks = deepcopy([r["_clock"] for r in rows])
        review = ensemble.audit(rows)
        self.assertEqual([r["_clock"] for r in rows], clocks)
        self.assertEqual(review["even"][0]["gaps_ms"], [340]*4)
        self.assertEqual(review["directed"], 5)
        html = "".join(ensemble.clips(rows, review))
        self.assertIn("Konuşma ritmini dinle", html)
        self.assertIn("Şakayı geri veriyor", html)
        self.assertIn("Cevabı geri istiyor", html)
        with TemporaryDirectory() as folder:
            view = Path(folder) / "ses-kontrol.html"
            radio_quality.page(view, rows, dict(comparisons=[], pronunciation=[], ensemble=review))
            rendered = view.read_text(encoding="utf8")
            self.assertIn("Oyuncuların niyeti ve karşılığı", rendered)
            self.assertIn("Konuşma ritmini dinle", rendered)
            self.assertIn("Şakayı geri veriyor", rendered)
        for veto in (dict(_overlap=True), dict(_clock=[]), dict(reply_alignment="uncertain"),
                     dict(mode="narration"), dict(scene=2), dict(_keep_air=True), dict(during="knock")):
            with patch.dict(rows[2], veto):
                self.assertFalse(ensemble.audit(rows)["even"], veto)
        a, b, start, stop, _ = rows[2]["_clock"][0]
        rows[2]["_clock"][0] = (a, b, start+100*MS, stop, "word")
        self.assertFalse(ensemble.audit(rows)["even"])

    def test_review_does_not_render_raw_labels_or_invalid_cast(self):
        script, _ = sr.prepare("son-masa")
        _, rows, _ = staged(script)
        notes = script["scenes"][0]["ensemble"]
        notes["1"]["label"] = "<script>injected()</script>"
        notes["3"]["action"] = []
        notes["4"]["partner"] = "Z"
        ensemble.mark(script, rows)
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        self.assertNotIn("ensemble", rows[2])
        self.assertNotIn("ensemble", rows[3])
        self.assertNotIn("injected", "".join(ensemble.clips(rows)))
