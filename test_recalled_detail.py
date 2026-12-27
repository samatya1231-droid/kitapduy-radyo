"""A line of dialogue can change the next speaker's mind without a second take."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import pilot
import pilot_mix
import radio_listener
import radio_quality
import radio_rethink as rt
import radio_studio
import radio_wordmarks
import scene_rehearsal
from radio_rhythm import MS
from test_disclosure import booth, sample
from test_interplay import ip, project, record, turn
from test_rethink import freeze
from test_turns import tone


FACT = "Masada kırmızı zarf duruyor."
REPLY = "Bundan eminim. Ama kırmızı zarf yüzünden yanılıyor olabilirim."


def story(first=FACT, reply=REPLY, cue=rt.RECALL_NOTE, **extra):
    return project(turn("A", "Ona söyle.", first), turn("B", cue, reply, **extra),
                   conversation_style=ip.CONVERSATION_STYLE, rethink_style=rt.STYLE,
                   recall_style=rt.RECALL_STYLE)


class RecallDirection(unittest.TestCase):
    def test_preserves_identity_text_and_one_intention_across_resumes(self):
        for pace, ms in [("atik", 305), ("ölçülü", 370), (None, 335)]:
            script = sample(story()["scenes"][0]["lines"], recall_style=rt.RECALL_STYLE,
                            rethink_style=rt.STYLE, listener_style=radio_listener.LISTENER_STYLE)[0]
            if pace:
                script["cast"]["B"]["speech"]["pace"] = pace
            radio_listener.prepare_reactions(script)
            saved = deepcopy(script)
            a, b = booth(script)
            self.assertEqual(saved, script)
            self.assertEqual([a["text"], b["text"]], [FACT, REPLY])
            self.assertNotIn("_response", b)
            self.assertNotIn("listening", b)
            self.assertEqual(b["direction"].count("Emin başla"), 1)
            self.assertNotIn("kırmızı zarf", b["direction"])
            self.assertTrue(b["direction"].startswith(script["cast"]["B"]["delivery"]))
            self.assertIn("Yaşın ve aksanın aynı kalsın.", b["direction"])
            self.assertLessEqual(len(b["direction"]), 250)
            self.assertEqual(b["_rethink"], dict(kind="reconsider", after_word=2, heard_back=1, target_ms=ms))
            freeze(script)
            again = record(json.loads(json.dumps(script)), "single")[1]
            self.assertEqual(again["_rethink"], b["_rethink"])
            self.assertEqual(again["direction"], b["direction"])

    def test_direct_reference_or_matching_detail_with_turkish_suffix(self):
        for reply, cue in [("Yolu biliyorum. Ama senin uyarın yüzünden artık emin değilim.", rt.RECALL_NOTE),
                           ("Bundan eminim, fakat kırmızı zarfı yeniden incelemeliyiz.", "Ona cevap ver."),
                           ("Bundan eminim ama ya kırmızı zarf kaybolursa?", "Ona söyle.")]:
            b = record(story(reply=reply, cue=cue))[1]
            self.assertEqual(b["_rethink"]["after_word"], 2)
            self.assertEqual(b["text"], reply)

    def test_case_endings_and_consonant_softening_keep_the_same_detail(self):
        for first, detail in [("uzun mektup", "uzun mektubu"), ("eski kitap", "eski kitabı"),
                              ("kırık kanat", "kırık kanadı"), ("yeşil yüzük", "yeşil yüzüğü"),
                              ("mavi dosya", "mavi dosyayı"), ("sarı ağaç", "sarı ağacı")]:
            with self.subTest(detail=detail):
                script = story(f"Orada {first} var.", f"Bundan eminim. Fakat {detail} yeniden inceleyelim.")
                self.assertEqual(record(script)[1]["_rethink"]["kind"], "reconsider")
        for other in ("uzun mektupları", "uzun mektubun", "uzun mektubuysa", "kısa mektubu"):
            script = story("Orada uzun mektup var.", f"Eminim öyle. Ama {other} yeniden inceleyelim.")
            self.assertNotIn("_rethink", record(script)[1])

    def test_remembers_only_unambiguous_direct_speech_in_this_scene(self):
        script = story()
        lines = script["scenes"][0]["lines"]
        lines[1:1] = [turn("B", text="Pencere açık mı?"), turn("A", text="Şimdi kapatıyorum.")]
        self.assertEqual(record(script)[-1]["_rethink"]["heard_back"], 3)
        for replacement in [turn("A", text=FACT), turn("A", text=FACT, action_frame="reported"),
                            turn("N", text="Kapının önünde durdular."), turn("C", text="Ne oluyor?")]:
            changed = deepcopy(script)
            changed["scenes"][0]["lines"][2] = replacement
            self.assertNotIn("_rethink", record(changed)[-1])
        separate = story()
        separate["scenes"].append(dict(ambience="none", lines=separate["scenes"][0]["lines"][1:]))
        separate["scenes"][0]["lines"].pop()
        self.assertNotIn("_rethink", pilot.recording_scenes(separate, "single")[1]["lines"][0])

    def test_no_generic_but_no_unrelated_doubt_and_no_actor_conflict(self):
        for opts in [dict(reply="Bundan eminim ama kırmızı zarf çok güzel."), dict(first="Çanta kayıp."),
                     dict(reply="Henüz emin değilim ama kırmızı zarf burada olabilir."),
                     dict(reply="Bundan eminim ama yanılıyor olabilirim."),
                     dict(reply="Bundan eminim ama kırmızı zarf belki burada, fakat belki de kayıp."),
                     dict(first="Kırmızı zarf nerede?"), dict(first="“Kırmızı zarf” dedi."),
                     dict(cue="Tek nefeste konuş."), dict(cue="Fikrini değiştirme."),
                     dict(cue="Sözünü kes."), dict(cue="Tereddüt etme."), dict(perspective="inner"),
                     dict(action_frame="reported"), dict(space="telephone"), dict(emotion="neutral"),
                     dict(emotion="anger"), dict(before="knock"), dict(during="paper"),
                     dict(undertone="fear"), dict(movement="away"), dict(pause_ms=-100)]:
            self.assertNotIn("_rethink", record(story(**opts))[1], opts)

    def test_frozen_choice_requires_the_original_connection_and_valid_timing(self):
        script = story()
        freeze(script)
        for field, value in [("heard_back", True), ("heard_back", 2), ("target_ms", 900),
                             ("after_word", 3)]:
            edited = deepcopy(script)
            edited["scenes"][0]["lines"][1]["rethink"][field] = value
            self.assertNotIn("_rethink", record(edited)[1])
        script["scenes"][0]["lines"][0]["text"] = "Masada tek bir kitap var."
        self.assertNotIn("_rethink", record(script)[1])

    def test_legacy_script_and_take_count(self):
        modern = story()
        old = deepcopy(modern)
        old.pop("recall_style")
        self.assertNotIn("_rethink", record(old)[1])
        for model in ("single", "gemini-3.8-flash-tts"):
            self.assertEqual(len(pilot.recording_scenes(old, model)[0]["lines"]),
                             len(pilot.recording_scenes(modern, model)[0]["lines"]))
        self.assertEqual(scene_rehearsal.prepare()[0]["recall_style"], rt.RECALL_STYLE)


class RecallStudio(unittest.TestCase):
    def render(self, folder, verified):
        script = story()
        script.update(title="Zarf", theme="kapali")
        freeze(script)
        radio_studio.write(folder/"senaryo.json", script)
        scenes = pilot.recording_scenes(script, "single")
        first = tone(1300, .15, hz=180)
        second = tone(700, .14)+bytes(2*200*MS)+tone(2100, .14)
        (folder/"01-01.pcm").write_bytes(first)
        path = folder/"01-02.pcm"
        path.write_bytes(second)
        if verified:
            marks = [[0, 300], [330, 690]]+[[910+340*i, 1230+340*i] for i in range(6)]
            radio_wordmarks.store(path, second, REPLY, [[a*MS, b*MS] for a, b in marks], pilot.save)
        pilot_mix.render(scenes, folder, folder)
        radio_studio.render_studio(folder, theme="kapali")
        return json.loads((folder/"zamanlama.json").read_bytes())

    def test_only_adjust_the_verified_turn_inside_the_reply(self):
        for verified in (False, True):
            with self.subTest(verified=verified), TemporaryDirectory() as temp:
                folder = Path(temp)
                result = self.render(folder, verified)
                first, reply = result["lines"]
                decision = reply["rethink"]
                self.assertEqual(decision["from_line"], 1)
                self.assertNotIn("reply_space_ms", reply)
                self.assertNotIn("listening", reply)
                edits = [e for e in result["events"] if e.get("response") == "self_edit"]
                self.assertEqual(len(edits), int(verified))
                if verified:
                    self.assertEqual(decision["added_ms"], 90)
                    self.assertEqual(decision["duration_ms"], decision["recorded_ms"]+90)
                    self.assertGreater(edits[0]["start_ms"], reply["radio_start_ms"])
                    self.assertLess(edits[0]["end_ms"], reply["radio_end_ms"])
                else:
                    self.assertEqual(decision["status"], "directed")
                    self.assertNotIn("added_ms", decision)
                clip, = radio_quality.rethink_clips([first, reply])
                self.assertIn(f'data-start="{max(0, first["radio_start_ms"]-120)}"', clip)
                self.assertIn("Önceki sözle birlikte dinle", (folder/"ses-kontrol.html").read_text("utf8"))
                self.assertIn("1. repliği hatırlıyor", (folder/"dinle.html").read_text("utf8"))
