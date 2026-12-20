import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import pilot_gemini
import radio_knowledge
import radio_phrasing
import radio_quality
import radio_subtext as acting
import radio_timbre
import radio_trust
from radio_profiles import SUBTEXTS
from radio_rhythm import MS, SR
from test_address import mix, record
from test_knowledge import kinds, line, play


def stage(*scenes):
    script = play(*scenes)
    script["subtext_style"] = acting.STYLE
    acting.prepare(script)
    return script


def reply(**fields):
    return line("A", "Ben gayet iyiyim.", **fields)


class SubtextTests(unittest.TestCase):
    def test_same_words_need_the_speakers_own_recent_distress(self):
        for mood, kind in (("fear", "fear"), ("worry", "fear"), ("sorrow", "sorrow"), ("joy", None)):
            lines = [line("A", "Eve dönelim.", emotion=mood), line("B", "İyi misin?"), reply()]
            script = stage(lines)
            self.assertEqual(lines[-1].get("undertone"), kind)
            take = record(script)[-1]
            self.assertEqual(take["text"], "Ben gayet iyiyim.")
            if kind:
                self.assertIn(acting.READINGS[kind].cue, take["direction"])
        lines = [line("B", "İyi misin?", emotion="fear"), reply(), line("B", "Evde mi?"), reply()]
        stage(lines)
        self.assertFalse(any("undertone" in t for t in lines))

    def test_no_inference_across_time_aside_quotation_or_release(self):
        for middle in (line("N", "Ertesi gün."), line("B", "O iyi mi?", perspective="inner"),
                       line("A", "Atlatmışız.", emotion="relief"), line("B", "Öyle dedi."),
                       line("B", "Önce gittim.", action_frame="reported")):
            lines = [reply(emotion="fear"), middle, reply()]
            stage(lines)
            self.assertNotIn("undertone", lines[-1])
        script = stage([reply(emotion="fear"), line("B", "İyi misin?")], [reply()])
        self.assertNotIn("undertone", script["scenes"][1]["lines"][0])
        for middle, expected in ((line("B", "İyi misin?"), "sorrow"), (line("N", "Ona baktım."), None)):
            lines = [reply(emotion="sorrow"), middle, reply(direction="Gülümsemeye çalış.")]
            stage(lines)
            self.assertEqual(lines[-1].get("undertone"), expected)
        lines = [reply(emotion="fear"), reply(direction="İçtenlikle söyle."), reply(), reply()]
        stage(lines)
        self.assertFalse(any("undertone" in t for t in lines))

    def test_specific_cues_only_and_no_change_to_persona(self):
        for kind, cue in (("fear", "Korkunu sakla."), ("sorrow", "Hüznünü gizle."),
                          ("jealousy", "Kıskançlığını belli etme."), ("deception", "Blöf yap.")):
            lines = [line("B", "Nasıl geçti?"), line("A", "Soruşturma bitti.", direction=cue)]
            script = stage(lines)
            self.assertEqual(lines[1]["undertone"], kind)
            original = deepcopy(script)
            take = record(script)[1]
            self.assertEqual(script, original)
            self.assertEqual(take["text"], lines[1]["text"])
            self.assertLessEqual(len(take["direction"]), 250)
            for part in ("Berrak söyle.", "Yaşın ve aksanın aynı kalsın.", "Ş sesini net söyle.",
                         acting.READINGS[kind].cue):
                self.assertIn(part, take["direction"])
            self.assertTrue(take["_expressive"])
        for cue in ("Yalan söyleme.", "Kıskançlığını gizleme.", "Korkunu hiç belli etme.", "Sakin görün."):
            lines = [line("A", "Ne güzel olmuş.", direction=cue)]
            stage(lines)
            self.assertNotIn("undertone", lines[0])

    def test_hiding_fear_respects_the_books_existing_cast_and_survives_resume(self):
        cues = set()
        for manner in ("tutuk", "telaşlı", "keskin", "kontrollü"):
            lines = [line("B", "Nasılsın?"), reply(emotion="fear", emotion_hold=True)]
            script = play(lines)
            script["subtext_style"] = acting.STYLE
            script["cast"]["A"]["speech"]["fear"] = manner
            acting.prepare(script)
            reading = acting.performance("fear", manner)
            cues.add(reading.cue)
            self.assertIn(reading.cue, record(script)[1]["direction"])
            _, _, rows, (gap,) = mix(script)
            self.assertEqual(rows[1]["subtext_manner"], manner)
            self.assertEqual((gap.right-gap.left-gap.trim)//MS, 330+reading.wait_ms)
            saved = json.loads(json.dumps(script))
            saved["cast"]["A"]["speech"].pop("fear")
            self.assertEqual(record(script), record(saved))
        self.assertEqual(len(cues), 4)

    def test_explicit_acting_and_protected_turns_win(self):
        for fields in ({"emotion": "neutral"}, {"emotion": "relief"}, {"perspective": "inner"},
                       {"pause_ms": -100}, {"action_frame": "reported"}, {"direction": "Fısılda."},
                       {"direction": "Kıskançlığını sakla."}, {"direction": "Sözünü kes."},
                       {"direction": "Tek nefeste söyle."}, {"direction": "Hiç sezdirme."}):
            lines = [line("B", "İyi misin?"), reply(subtext="fear", **fields)]
            script = stage(lines)
            self.assertNotIn("undertone", lines[1])
            self.assertNotIn(acting.READINGS["fear"].cue, record(script)[1]["direction"])
        lines = [line("N", "Her şey yolundaydı.", subtext="fear"),
                 line("A", "“İyiyim.”", subtext="fear"), reply(space="telephone", subtext="sorrow")]
        stage(lines)
        self.assertFalse(any("undertone" in t for t in lines))

    def test_bluff_is_not_a_fact_or_a_turn_in_trust_even_in_drafts(self):
        script = play([line("B", "Mektubu kim yazdı?", "ask"),
                       line("A", "Mektubu Selin yazdı.", "reveal", subtext="deception"),
                       line("B", "Anladım."), line("A", "Sana güvenmiyorum.", subtext="deception")])
        self.assertEqual(radio_trust.track(script, []), ([None]*4, []))
        radio_knowledge.prepare(script)
        self.assertEqual(kinds(script), ["curious", None, None, None])
        self.assertEqual([p["state"] for p in script["knowledge_end"]], ["asked"])
        honest = stage([line("A", "Yazarı Selin.", "reveal", subtext="sorrow"),
                        line("B", "Anladım.")])
        radio_knowledge.prepare(honest)
        self.assertEqual(kinds(honest), ["tell", "discover"])
        take = record(honest)[0]
        self.assertIn(acting.READINGS["sorrow"].cue, take["direction"])
        self.assertNotIn(radio_knowledge.READINGS["tell"].cue, take["direction"])

    def test_studio_offsets_and_bounded_emphasis_do_not_cut_speech_or_air(self):
        self.assertEqual(set(SUBTEXTS), set(acting.READINGS))
        for kind, reading in acting.READINGS.items():
            lines = [line("B", "Nasılsın?"), reply(subtext=kind)]
            script = stage(lines)
            _, out, rows, (gap,) = mix(script)
            r = rows[1]
            self.assertEqual((gap.right-gap.left-gap.trim)//MS, 330+reading.wait_ms)
            self.assertEqual(r["subtext"], kind)
            self.assertNotIn("address", r)
            self.assertTrue(r["_keep_air"] and radio_timbre.expressive(r))
            radio_phrasing.mark(rows, lines, out[:, 0], SR)
            samples = out[r["start_frame"]:r["end_frame"], 0]
            shaped = radio_phrasing.shape(samples, r, SR)
            self.assertEqual(r["phrasing"]["kind"], "subtext")
            np.testing.assert_array_equal(samples[samples == 0], shaped[samples == 0])
            db = 20*np.log10(shaped[samples != 0]/samples[samples != 0])
            self.assertGreater(np.max(abs(db)), .3)
            self.assertLessEqual(np.max(abs(db)), .701)
            self.assertFalse(mix(script, gap=160, breath=True)[3])

    def test_preserve_joint_take_pause_for_the_studio(self):
        sound = (9000*np.sin(np.arange(SR*2//5)*.07)).astype("<i2").tobytes()
        raw = sound + bytes(680*MS*2) + sound
        a, b = line("B", "Gördün mü?", pause_ms=150), line("A", "Görmedim.")
        self.assertLess(len(pilot.tighten_dialogue_pauses(raw, [a, b])), len(raw))
        self.assertEqual(pilot.tighten_dialogue_pauses(raw, [a, dict(b, undertone="deception")]), raw)

    def test_invalid_writer_data_and_legacy_recordings(self):
        old = play([line("B", "İyi misin?"), reply(subtext="fear")])
        before = record(old)
        acting.prepare(old)
        self.assertEqual(before, record(old))
        self.assertNotIn(acting.READINGS["fear"].cue, before[1]["direction"])
        self.assertNotIn("subtext", mix(old)[2][1])
        bad = play([reply(subtext={"cue": "arbitrary"}, undertone="fear"), reply(subtext=None)])
        for t in bad["scenes"][0]["lines"]:
            t.pop("speaker")
        pilot_gemini._prepare_performances(bad)
        self.assertNotIn("undertone", json.dumps(bad))
        self.assertNotIn("subtext", json.dumps(bad))

    def test_review_clip_starts_with_question_once_and_escapes_actor(self):
        rows = [{"line": i, "name": "Ada <A>", "scene": 1, "radio_start_ms": 2000*i, "radio_end_ms": 2000*i+1800,
                 "subtext": kind} for i, kind in enumerate((None, "fear", "fear"), 1)]
        (card,) = radio_quality.subtext_clips(rows, {})
        self.assertIn("Ada &lt;A&gt;", card)
        self.assertIn('data-start="1920" data-end="5800"', card)
        self.assertIn(acting.READINGS["fear"].label, card)
