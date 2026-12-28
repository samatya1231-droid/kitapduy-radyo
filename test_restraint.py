"""Hidden feelings stay local to the actor, the event and the words spoken."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_mix
import radio_phrasing
import radio_quality
import radio_studio
import radio_subtext as acting
import scene_rehearsal as rehearsal
from radio_rhythm import MS, SR
from test_address import record
from test_composure import direct, example
from test_turns import tone


def scene(habit=None, text="İyiyim, merak etme."):
    raw = rehearsal._empty_chair()
    if habit:
        raw["cast"]["B"]["speech"]["conflict"] = habit
    raw["scenes"][0]["lines"] = [
        rehearsal.turn("Duru", "Seni bir daha görmek istemiyorum.", "Açık konuş."),
        rehearsal.turn("Emre", "Peki.", "Cevap ver."),
        rehearsal.turn("Duru", "İyi misin?", "Yüzüne bak."),
        rehearsal.turn("Emre", text, "Kısa cevap ver."),
        rehearsal.turn("Duru", "Emin misin?", "Sakince sor."),
    ]
    return raw


def rehearse(raw):
    with patch.dict(rehearsal.SCENES, {"test": lambda: deepcopy(raw)}):
        script, groups = rehearsal.prepare("test")
    return script, [t for group in groups[0]["lines"] for t in group.get("turns", [group])]


class RestraintTests(unittest.TestCase):
    def test_hurt_is_correlated_with_the_same_actor_after_the_check_in(self):
        cues = set()
        for habit in (None, "çekinir", "kendini savunur", "yatıştırır"):
            raw = scene(habit)
            script, turns = rehearse(raw)
            original = raw["scenes"][0]["lines"]
            self.assertEqual([t["text"] for t in turns], [t["text"] for t in original])
            self.assertEqual([t.get("undertone") for t in turns], [None, None, None, "sorrow", None])
            self.assertEqual(turns[4]["perception"], {"kind": "probe", "source": 4})
            reply = turns[3]
            self.assertEqual(reply["hurt"]["origin"], 2)
            self.assertEqual(reply["hesitation_after"], 1)
            self.assertTrue(reply["_expressive"])
            note = acting.performance("sorrow", reply["undertone_manner"])
            self.assertEqual(reply["direction"].count(note.cue), 1)
            self.assertIn("Yaşın ve aksanın aynı kalsın.", reply["direction"])
            self.assertIn("Kısa cevap ver.", reply["direction"])
            self.assertLessEqual(len(reply["direction"]), 250)
            cues.add(note.cue)
            saved = json.loads(json.dumps(script))
            single = pilot.recording_scenes(saved, "single")[0]["lines"][3]
            self.assertEqual(reply["direction"], single["direction"])
            self.assertEqual(record(saved)[3]["direction"], reply["direction"])
        self.assertEqual(len(cues), 4)

    def test_injury_can_be_explicit_or_confirmed_by_an_earlier_response(self):
        raw = scene(text="Hayır, kırılmadım.")
        lines = raw["scenes"][0]["lines"]
        lines[2]["text"] = "Seni kırdım mı?"
        self.assertEqual(rehearse(raw)[1][3]["undertone"], "sorrow")
        lines[0]["text"] = "Yarın görüşürüz."
        self.assertNotIn("undertone", rehearse(raw)[1][3])
        lines[3].update(direction="Kırıldığını gizle.", subtext="sorrow")
        self.assertEqual(rehearse(raw)[1][3]["undertone_manner"], "incinme")

    def test_do_not_invent_a_feeling_or_move_it_to_a_new_conversation(self):
        for index, edit in ((0, {"text": "Birazdan gelirim."}), (2, {"text": "Yarın görüşür müyüz?"}),
                            (2, {"text": "Özür dilerim."}), (2, {"action_frame": "reported"}),
                            (2, {"direction": "Alayla sor."}), (2, {"pause_ms": 900}),
                            (2, {"after": "door_close"}), (2, {"character": "Emre"}),
                            (3, {"space": "telephone"}), (3, {"text": "Gerçekten iyiyim."}),
                            (3, {"text": "İyiyim, merak etme ama yorgunum."}), (3, {"text": "İyiyim?"}),
                            (3, {"text": "Seni affettim."}), (3, {"emotion": "neutral"}),
                            (3, {"emotion": "relief"}), (3, {"direction": "İçtenlikle söyle."}),
                            (3, {"direction": "Hiç belli etme."}), (3, {"direction": "Sesini yükselt."})):
            with self.subTest(edit=edit):
                raw = scene()
                raw["scenes"][0]["lines"][index].update(edit)
                self.assertNotIn("undertone", rehearse(raw)[1][3])
        raw = scene()
        raw["scenes"][0]["lines"][3].update(direction="Korkunu sakla.")
        self.assertEqual(rehearse(raw)[1][3]["undertone"], "fear")

    def test_reassurance_before_the_denial_moves_the_emotion_to_the_last_stress(self):
        cues = set()
        for mood in ("sorrow", "anger", "fear", "worry", "shame"):
            script = example(mood, "Merak etme, iyiyim.")
            old = record(direct(deepcopy(script)))[-1]
            script["restraint_style"] = acting.RESTRAINT_STYLE
            t = record(direct(script))[-1]
            self.assertEqual(t["undertone_manner"], "son vurgu")
            self.assertEqual(t["undertone"], mood)
            self.assertNotIn("hesitation_after", t)
            cue = acting.performance(mood, "son vurgu").cue
            self.assertIn(cue, t["direction"])
            self.assertNotIn(cue, old["direction"])
            cues.add(cue)
        self.assertEqual(len(cues), 5)

    def test_only_the_intended_phrase_is_shaped_and_silence_is_untouched(self):
        for text, index in (("İyiyim, merak etme.", 0), ("Merak etme, iyiyim.", 1)):
            script, turns = rehearse(scene("çekinir", text))
            voice = np.full(3*SR, .12, dtype=np.float32)
            voice[1200*MS:1400*MS] = 0
            row = dict(line=4, mode="scene", start_frame=0, end_frame=len(voice))
            acting.mark(row, turns[3], script)
            radio_phrasing.mark([row], [turns[3]], voice, SR)
            out = radio_phrasing.shape(voice, row, SR)
            self.assertEqual(len(out), len(voice))
            np.testing.assert_array_equal(voice[voice == 0], out[voice == 0])
            parts = row["phrasing"]["parts"]
            self.assertLess(parts[index][2], -.25)
            self.assertGreaterEqual(parts[index][2], -.55)
            self.assertEqual(parts[1-index][-2:], [0., 0.])

    def test_mix_preserves_wording_and_audition_includes_the_original_remark(self):
        script, _ = rehearse(scene("kendini savunur"))
        singles = pilot.recording_scenes(script, "single")
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            radio_studio.write(folder/"senaryo.json", script)
            for i in range(1, 6):
                pcm = tone(1150, .14, hz=180+i%2*45)
                if i == 4:
                    pcm += bytes(2*MS*180) + pcm
                (folder/f"01-{i:02d}.pcm").write_bytes(pcm)
            pilot_mix.render(singles, folder, folder)
            radio_studio.render_studio(folder, theme="kapali")
            rows = json.loads((folder/"zamanlama.json").read_bytes())["lines"]
            reply = rows[3]
            self.assertEqual(reply["subtext_from"], 2)
            self.assertEqual(reply["hesitation"]["added_ms"], 55)
            self.assertEqual(reply["phrasing"]["kind"], "subtext")
            label = acting.performance("sorrow", reply["subtext_manner"]).label
            for name in ("ses-kontrol.html", "dinle.html"):
                self.assertIn(label, (folder/name).read_text("utf8"))
            card, = radio_quality.subtext_clips(rows, {})
            self.assertIn(f'data-start="{max(0, rows[0]["radio_start_ms"]-80)}"', card)
