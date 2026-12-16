import hashlib
import unittest

import numpy as np

import pilot
import radio_context
import radio_diction
import radio_foley
import radio_rhythm
from radio_studio import SR, find_speech_valleys
from test_radio_actions import setup


class Stage(unittest.TestCase):
    def test_old_script_question_answer_and_reset(self):
        scene = {"lines": [{"text": "Sonra ne yaptı?"}, {"text": "Merdivenleri çıktı."},
                           {"text": "Şimdi kapıya vurdu."}, {"text": "Dün kapıya vurdum."},
                           {"text": "Birden ihtiyara çarptım.", "speaker": "N"}]}
        script = {"scenes": [scene, {"lines": [{"text": "Merdivenleri çıktı."}]}]}
        self.assertEqual(list(radio_context.frames(script)),
                         ["present", "reported", "present", "reported", "present", "present"])

    def test_report_blocks_generated_script_local_and_director_effects(self):
        rows, lines, voice = setup(["Merdivenleri çıktı."]*2, during="stairs")
        lines[0]["action_frame"] = "reported"
        lines[1]["action_frame"] = "present"
        radio_context.apply({"scenes": [{"lines": lines}]}, rows, {})
        self.assertEqual([r["during"] for r in rows], ["none", "stairs"])
        plan = dict(engine="qwen", effects=[dict(line=1, cue="board", distance="near", start=0, end=12)])
        radio_foley.apply(rows, lines, plan, voice, find_speech_valleys, "test")
        self.assertNotIn("_details", rows[0])
        rows[0]["action_frame"] = "present"
        radio_foley.apply(rows, lines, plan, voice, find_speech_valleys, "test")
        self.assertEqual(rows[0]["_details"][0][-1], "qwen")

    def test_manual_effect_and_static_description(self):
        rows, lines, _ = setup(["Dün pencereleri açtım.", "Masada gümüş ve altın paralar vardı."])
        rows[0].update(before="knock", after="fire")
        config = {"episodes": {"1": {"events": [dict(scene=1, line=1, before="knock")]}}}
        radio_context.apply({"scenes": [{"lines": lines}]}, rows, config)
        self.assertEqual((rows[0]["before"], rows[0]["after"]), ("knock", "none"))
        self.assertNotIn("_actions", rows[1])
        self.assertEqual(setup(["Bozuk paraları saydım."])[0][0]["_actions"][0][0], "coins")

    def test_short_collision_and_scatter_use_two_slots(self):
        rows, lines, voice = setup(["Kadına çarptım. Kitaplar kaldırıma saçıldı."], seconds=4)
        voice[:] = .12
        voice[round(1.35*SR):round(1.80*SR)] = 0
        radio_foley.apply(rows, lines, {}, voice, find_speech_valleys, "test")
        name, at, clip, *_ = rows[0]["_details"][0]
        self.assertEqual(name, "bump")
        self.assertTrue(1.35 < (at/SR + .14) < 1.8)
        self.assertGreater(np.max(abs(clip)), .19)
        self.assertEqual(rows[0]["_actions"][0][0], "volumes")
        self.assertLess(at + len(clip), rows[0]["_actions"][0][1])

    def test_almost_colliding_is_silent(self):
        rows, lines, voice = setup(["Az kalsın adama çarptım."])
        radio_foley.apply(rows, lines, {}, voice, find_speech_valleys, "test")
        self.assertNotIn("_details", rows[0])

    def test_running_bridge_adds_room_and_preserves_samples(self):
        rows, lines, voice = setup(["Yetişin!", "O gece orada değildim."], seconds=2)
        rows[0].update(group=1, name="A", after="running", end_frame=SR)
        rows[1].update(group=2, name="B", mode="narration")
        voice[:SR] = .11
        voice[2*SR:] = -.13
        base = np.stack([voice]*2, axis=1)
        meta = dict(takes=[dict(start=0, end=SR), dict(start=2*SR, end=4*SR)])
        result, info, gaps = radio_rhythm.arrange(base, rows, lines, meta)
        at = info["takes"][1]["start"]
        self.assertEqual(at-SR, round(2.25*SR))
        self.assertEqual(rows[1]["start_frame"], at)
        np.testing.assert_array_equal(result[at:], base[2*SR:])
        np.testing.assert_array_equal(result[:SR], base[:SR])
        self.assertFalse(result[SR:at].any())
        self.assertEqual(next(radio_rhythm.events(gaps, 0))["added_ms"], 1250)

    def test_direction_does_not_change_text(self):
        line = dict(text="Soruşturma başladı.", direction="Sakin ve açık."*17)
        updated = pilot.articulate(line)
        self.assertEqual(updated["text"], line["text"])
        self.assertIn("ş sesini", updated["direction"])
        self.assertLessEqual(len(updated["direction"]), 250)
        plain = dict(text="Buraya gel.", direction="Açık söyle.")
        self.assertIs(pilot.articulate(plain), plain)

    def test_reviewed_edit_checks_voice_text_duration_and_consonant(self):
        lines = [dict(text=t) for t in ("Soruşturma", "Soru", "Olmuştu")]
        rows = [dict(boundary="tek", name="Ada", mode="narration", start_frame=(1+i)*SR,
                     end_frame=(2+i)*SR) for i in range(3)]
        edit = dict(check_ms=[185, 265], preroll_ms=22)
        for i, (key, end) in enumerate([("target", 308), ("prefix", 248), ("consonant", 75)]):
            edit[key] = dict(line=i+1, start_ms=0, end_ms=end, duration_ms=1000,
                             sha256=hashlib.sha256(lines[i]["text"].encode()).hexdigest())
        t = np.arange(SR)/SR
        base = np.zeros((4*SR, 2), np.float32)
        for i, hz in enumerate((8100, 225, 3100)):
            base[(i+1)*SR:(i+2)*SR] = (.11*np.sin(2*np.pi*t*hz))[:, None]
        for bad in (dict(name="Elif"), dict(boundary="tahmini"), dict(end_frame=4*SR-1)):
            self.assertFalse(radio_diction.splice(base, rows[:2]+[{**rows[2], **bad}], lines, edit))
        self.assertFalse(radio_diction.splice(base, rows, [dict(text="Başka")]+lines[1:], edit))
        changed = base.copy()
        self.assertTrue(radio_diction.splice(changed, rows, lines, edit))
        self.assertFalse(radio_diction.splice(changed, rows, lines, edit))
        np.testing.assert_array_equal(changed[SR+308*24:], base[SR+308*24:])
        self.assertFalse(np.array_equal(changed, base))
