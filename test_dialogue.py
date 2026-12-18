from copy import deepcopy
import json
import unittest

import numpy as np

import pilot
import radio_dialogue as dialogue
import radio_quality
from radio_rhythm import MS, arrange, events
from test_emotion import turn
from test_rhythm import dialogue as audio


def scene(lines, style=dialogue.STYLE, model="gemini-3.8-flash-tts"):
    script = dict(take_policy=pilot.TAKE_POLICY, recording_format="dialogue-v2",
                  response_style="responsive-v2", turn_style=style, diction_style="tr-v1",
                  scenes=[dict(lines=lines)])
    return [t for group in pilot.recording_scenes(script, model)[0]["lines"]
            for t in group.get("turns", [group])]


def replies(lines):
    return [r.kind if r else None for r in dialogue.plan(lines, [None]*len(lines))]


def dodge():
    return [turn("C", text="Anahtarı kim aldı?"), turn("F", text="Sonra konuşuruz."),
            turn("C", text="Ama önce soruma cevap ver.")]


class ConversationTests(unittest.TestCase):
    def test_question_survives_a_dodge_and_a_change_of_take(self):
        lines = dodge()
        original = deepcopy(lines)
        previous = scene(lines, "dialogue-v1")
        self.assertEqual(replies(lines), [None, "evade", "return_question"])
        for model in ("gemini-3.8-flash-tts", "single"):
            rendered = scene(lines, model=model)
            self.assertIn("İlk soruna dön.", rendered[2]["direction"])
            self.assertNotIn("Anahtarı", rendered[2]["direction"])
            self.assertNotIn("İlk soruna dön.", previous[2]["direction"])
            self.assertEqual([t["text"] for t in rendered], [t["text"] for t in lines])
            self.assertTrue(all(len(t["direction"]) <= 250 for t in rendered))
        self.assertEqual(scene(lines, "dialogue-v1"), previous)
        self.assertEqual(lines, original)

    def test_dont_turn_an_account_of_the_past_into_a_dodge(self):
        for text in ("Sonra konuştu.", "Konuyu değiştirme.", "Önce sustu, sonra anlatmaya başladı."):
            lines = dodge()
            lines[1]["text"] = text
            self.assertFalse(any(replies(lines)))

    def test_reset_on_listener_change_or_staged_business(self):
        for index, changes in [
            (0, dict(perspective="inner")), (1, dict(speaker="N")),
            (2, dict(perspective="narration")), (2, dict(speaker="E")),
            (2, dict(character="Başkası")), (1, dict(after="steps")),
            (1, dict(during="paper")), (2, dict(before="knock")),
            (0, dict(music_cue="sting_bridge")), (1, dict(pause_ms=780)),
        ]:
            lines = dodge()
            lines[index].update(changes)
            self.assertIsNone(replies(lines)[2], changes)

    def test_both_actors_receive_interruption_cues_and_resume_needs_evidence(self):
        lines = [turn("A", text="Daha yeni eve—"), turn("B", "Araya gir.", "Bir dakika!"),
                 turn("A", "Kaldığın yerden devam et.", "Girmiştim ki zil çaldı.")]
        rendered = scene(lines)
        self.assertIn("son heceyi net", rendered[0]["direction"].lower())
        self.assertLess(rendered[0]["pause_ms"], 0)
        self.assertEqual(rendered[1]["_handoff"], "cut_in")
        self.assertEqual(rendered[2]["_response"], "resume")
        self.assertNotIn("_interrupted", scene(lines, "dialogue-v1")[0])
        lines[2]["direction"] = "Konuyu değiştir."
        self.assertIsNone(replies(lines)[2])

    def test_negative_cues_and_protected_words_never_overlap(self):
        for side, change in [(1, dict(direction="Araya girme.")), (0, dict(action_frame="reported")),
                             (0, dict(text="Ben hiç görmedim—")), (0, dict(text="Saat tam iki—")),
                             (0, dict(text="Benim adım Selin—")), (1, dict(before="knock"))]:
            lines = [turn("A", text="Daha yeni eve—", pause_ms=-120), turn("B", "Araya gir.", "Dur!")]
            lines[side].update(change)
            rendered = scene(lines)
            self.assertGreaterEqual(rendered[0]["pause_ms"], 0, change)
            self.assertNotIn("_interrupted", rendered[0])

    def test_banter_needs_an_acting_cue(self):
        lines = [turn("A", text="Yine mi sen?"), turn("B", text="Yine ben."),
                 turn("A", "Şaka yollu takıl.", "Tam zamanında.")]
        self.assertEqual(replies(lines)[2], "rally")
        lines[2]["direction"] = "Ciddi kal."
        self.assertIsNone(replies(lines)[2])

    def test_measured_hesitation_leaves_phonemes_intact(self):
        base, rows, lines, meta = audio("Ne söyleyecektin?", "Adını hatırlayamıyorum.")
        lines[1]["direction"] = "Sözü ara."
        base[700*MS:900*MS] = .13
        base[1100*MS:1300*MS] = .13
        mixed, _, gaps = arrange(base, rows, lines, meta)
        self.assertEqual(gaps[0].response, "search")
        self.assertEqual(gaps[0].trim, -350*MS)
        np.testing.assert_array_equal(base[base[:,0] != 0], mixed[mixed[:,0] != 0])
        lines[1]["direction"] = "Önce bekle, sözü ara."
        self.assertIs(arrange(base, rows, lines, meta)[0], base)

    def test_do_not_pretrim_a_thought_before_studio_mix(self):
        turns = scene([turn("A", text="Şimdi mi?"), turn("B", text="Şimdi değil.")])
        self.assertEqual(turns[1]["_response"], "evade")
        pcm = np.concatenate([np.ones(15000)*1500, np.zeros(14400), np.ones(15000)*1500])
        raw = pcm.astype("<i2").tobytes()
        self.assertEqual(pilot.tighten_dialogue_pauses(raw, turns), raw)

    def test_no_distraction_from_the_effect_of_bad_news(self):
        lines = [turn("A", text="Anneni kaybettik."), turn("B", "Sözü ara.", "Ne zaman?")]
        beats = [None, dict(source="news", emotion="sorrow")]
        self.assertIsNone(dialogue.plan(lines, beats)[1])

    def test_keep_actor_breath_and_explicit_wait(self):
        for key in ("breath", "scene", "action", "overlap"):
            base, rows, lines, meta = audio("Bunu neden yaptın?", "Şimdi değil.")
            if key == "breath":
                base[991*MS:1004*MS] = .02
            elif key == "scene":
                rows[1]["scene"] = 2
            elif key == "action":
                rows[0]["after"] = "running"
            else:
                rows[1]["_overlap"] = True
            self.assertIs(arrange(base, rows, lines, meta)[0], base)
            if key != "breath":
                self.assertNotIn("exchange_from", rows[1])

    def test_short_challenge_then_new_topic_in_one_continuous_clip(self):
        base, rows, lines, meta = audio("O sırada neredeydin?", "Mutfakta.", "Emin misin?",
                                        "Evet.", "Peki o zaman kapıyı kim açtı?")
        mixed, new, gaps = arrange(base, rows, lines, meta)
        self.assertEqual([r.get("response") for r in rows[2:]], ["probe", "confirm", "pivot"])
        self.assertEqual(new["takes"][0]["end"], len(mixed))
        timing = list(events(gaps, 0))
        self.assertEqual([e["end_ms"]-e["start_ms"] for e in timing[-3:]], [175, 169, 465])
        json.dumps(rows)
        for row in rows:
            row.update(name="<Ege>" if row["name"] == "A" else "Ada",
                       radio_start_ms=row["start_ms"]+900, radio_end_ms=row["end_ms"]+900)
        clip, = radio_quality.conversations(rows)
        self.assertIn("Ayrıntıyı sınama", clip)
        self.assertIn("Yeni soruya geçiş", clip)
        self.assertIn("&lt;Ege&gt;", clip)
        self.assertNotIn("Mutfakta", clip)
        self.assertIn(f'data-start="820" data-end="{rows[-1]["radio_end_ms"]}"', clip)
        self.assertEqual(clip.count("<button"), 1)
        np.testing.assert_array_equal(base[base[:,0] != 0], mixed[mixed[:,0] != 0])

    def test_keep_new_actor_out_of_previous_clip(self):
        rows = [dict(name=name, line=i+1, scene=2, mode="scene", radio_start_ms=1000*i,
                     radio_end_ms=1000*i+900, response="search") for i,name in enumerate("ABC")]
        a, b = radio_quality.conversations(rows)
        self.assertIn("A ve B", a)
        self.assertIn("B ve C", b)
        rows[1]["radio_start_ms"] = 830
        self.assertIn("Söz kesme", next(radio_quality.conversations(rows)))
