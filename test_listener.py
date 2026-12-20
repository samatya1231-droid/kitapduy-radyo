"""Hearing the other actor should change a reply without rewriting either role."""
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_emotion
import radio_habits
import radio_impulse
import radio_phrasing
import radio_quality
import radio_rhythm
from radio_rhythm import MS, SR
from test_cadence import pair
from test_emotion import turn
from test_impulse import booth, play


def dialogue(habit="çekinir", accusation="Bunu neden yaptın?", answer="Bir dakika, anlatayım."):
    script = play(turn("A", text=accusation, character="Mert", emotion="anger"),
                  turn("B", text=answer, character="Ada"))
    script["cast"]["B"].update(name="Ada", speech={"conflict": habit})
    script["cast"]["A"] = {"name": "Mert", "delivery": "Tok konuş."}
    return script


def heard(script):
    cue = booth(script)[1]["direction"]
    return [key for key in radio_habits.CONFLICT.values() if radio_impulse.CUES[key] in cue]


def mix(habit, gap=340):
    script = dialogue(habit)
    lines = script["scenes"][0]["lines"]
    audio, rows, _, meta = pair(*(line["text"] for line in lines), gap=gap)
    for row, line in zip(rows, lines, strict=True):
        row["name"] = line["character"]
    radio_emotion.mark(rows, script)
    return (audio, rows, lines, meta), script


class ListenerTests(unittest.TestCase):
    def test_same_exchange_three_performances_without_new_takes_or_rewriting(self):
        for habit, kind in radio_habits.CONFLICT.items():
            data = dialogue(habit)
            original = deepcopy(data)
            self.assertEqual(heard(data), [kind])
            joint = pilot.recording_scenes(data, "gemini-3.8-flash-tts")[0]["lines"]
            solo = pilot.recording_scenes(data, "single")[0]["lines"]
            self.assertEqual((len(joint), len(solo)), (1, 2))
            self.assertEqual(joint[0]["turns"][1]["direction"], solo[1]["direction"])
            self.assertEqual(data, original)
            self.assertEqual(solo[1]["text"], data["scenes"][0]["lines"][1]["text"])
            self.assertTrue(solo[1]["direction"].startswith("Tok ve berrak konuş."))
            self.assertLessEqual(len(solo[1]["direction"]), 250)
            self.assertNotIn("anger", solo[1]["direction"])

    def test_v1_resume_keeps_old_impulses_and_adds_no_new_prompt(self):
        data = dialogue()
        data["impulse_style"] = "reply-v1"
        old = booth(data)
        data["cast"]["B"]["speech"].clear()
        self.assertEqual(booth(data), old)
        self.assertFalse(heard(data))
        data["scenes"][0]["lines"][1].update(emotion="surprise")
        self.assertIn(radio_impulse.CUES["surprise"], booth(data)[1]["direction"])

    def test_do_not_copy_anger_or_repeat_it_from_memory(self):
        data = dialogue()
        lines = data["scenes"][0]["lines"]
        lines.extend([turn("A", text="Sana sordum!", character="Mert"), turn("B", character="Ada")])
        self.assertEqual(booth(data)[1]["direction"].count(radio_impulse.CUES["flinch"]), 1)
        self.assertNotIn(radio_impulse.CUES["flinch"], booth(data)[3]["direction"])
        self.assertIsNone(next(radio_emotion.arc(data))[1])
        lines[1].update(emotion="anger")
        self.assertFalse(heard(data))
        self.assertIn(radio_impulse.CUES["brisk"], booth(data)[1]["direction"])

    def test_direction_and_actual_answer_override_habit(self):
        self.assertEqual(heard(dialogue(answer="Ben yapmadım.")), ["defend"])
        self.assertEqual(heard(dialogue(answer="Lütfen sakin olun.")), ["soothe"])
        self.assertEqual(heard(dialogue(None, answer="Sakin ol.")), ["soothe"])
        self.assertFalse(heard(dialogue(None)))
        for cue, intent in [("Onu sakinleştir.", "soothe"), ("Kendini savun.", "defend"),
                            ("İrkil, sonra toparlan.", "flinch")]:
            data = dialogue(None)
            data["scenes"][0]["lines"][1]["direction"] = cue
            self.assertEqual(heard(data), [intent])

    def test_only_a_live_directed_outburst_counts(self):
        for words in ("Onlar beni aldattı!", "“Bunu neden yaptın?” dedi.", "Bunu neden yaptın diye bağırdı.",
                      "Anlatılanlara göre sen de oradaydın.", "Yeter artık!", "Bunu sen…"):
            self.assertFalse(heard(dialogue(accusation=words)), words)
        for change in [{"perspective": "inner"}, {"perspective": "narration"}, {"action_frame": "reported"},
                       {"pause_ms": -90}, {"pause_ms": 900}, {"during": "steps"}, {"emotion": "neutral"},
                       {"direction": "Öfkeni sakla."}, {"emotion": "worry"}]:
            data = dialogue()
            data["scenes"][0]["lines"][0].update(change)
            self.assertFalse(heard(data), change)
        data = dialogue()
        data["scenes"][0]["lines"][0].update(emotion=None, direction="Öfkeyle sor.")
        self.assertEqual(heard(data), ["flinch"])

    def test_group_needs_a_clear_addressee(self):
        data = dialogue()
        data["cast"]["C"] = {"name": "Can", "delivery": "Dingin konuş."}
        before = data["scenes"][0]["lines"][0]
        before["text"] = "Can, bunu neden yaptın?"
        self.assertFalse(heard(data))
        data["scenes"][0]["lines"].append(turn("C", character="Can"))
        before["text"] = "Bunu neden yaptın?"
        self.assertFalse(heard(data))
        for text in ("Ada, açıklamanı bekliyorum!", "Bunu neden yaptın, Ada?"):
            before["text"] = text
            self.assertEqual(heard(data), ["flinch"])

    def test_preserve_acting_and_silence_instructions(self):
        for change in [{"emotion": "neutral"}, {"emotion": "sorrow"}, {"action_frame": "reported"},
                       {"emotion": "worry", "emotion_hold": True}, {"before": "knock"},
                       {"direction": "Kendini savunma."}, {"direction": "Sözünü kes."},
                       {"direction": "Bir an dur."}, {"direction": "Hemen cevap ver."},
                       {"direction": "Alay ederek sor."}]:
            data = dialogue()
            data["scenes"][0]["lines"][1].update(change)
            self.assertFalse(heard(data), change)

    def test_mix_follows_the_same_actor_and_preserves_voiced_samples(self):
        durations = {}
        for habit, kind in radio_habits.CONFLICT.items():
            args, script = mix(habit)
            src, rows, lines, _ = args
            result, meta, _ = radio_rhythm.arrange(*args, script=script)
            np.testing.assert_array_equal(src[src[:,0] != 0], result[result[:,0] != 0])
            self.assertEqual(meta["takes"][-1]["end"], len(result))
            self.assertEqual(rows[1]["response"], kind)
            radio_phrasing.mark(rows, lines, result[:,0], SR)
            self.assertEqual(rows[1]["_phrasing"][0], kind)
            durations[kind] = len(result)
            for row in rows:
                row.update(radio_start_ms=row["start_ms"]+900, radio_end_ms=row["end_ms"]+900)
            card, = radio_quality.impulse_clips(rows, {})
            self.assertIn("Mert → Ada", card)
            self.assertIn(radio_impulse.LABELS[kind], card)
            self.assertIn('data-start="820"', card)
        self.assertGreater(durations["flinch"], durations["soothe"]+85*MS)
        self.assertLess(durations["defend"], durations["soothe"]-85*MS)

    def test_stereo_breath_effects_and_overlaps_are_protected(self):
        for setting in ("breath", "overlap", "cue", "scene", "phone"):
            args, script = mix("çekinir", 170)
            src, rows, _, _ = args
            if setting == "breath":
                src[SR:SR+300, 1] = .03
            if setting == "overlap":
                rows[1]["_overlap"] = True
            if setting == "cue":
                rows[0]["after"] = "knock"
            if setting == "scene":
                rows[1]["scene"] = 2
            if setting == "phone":
                rows[0]["space"] = "telephone"
            result, _, _ = radio_rhythm.arrange(*args, script=script)
            self.assertIs(result, src, setting)
            if setting != "breath":
                self.assertNotIn("impulse", rows[1], setting)

    def test_prior_book_profile_stays_with_the_named_character(self):
        roster = {"actors": [{"name": "Ada", "speech": {"conflict": "yatıştırır"}}]}
        cast = {"D": {"name": "Ada", "speech": {"conflict": "çekinir"}},
                "B": {"name": "Ece", "speech": {"conflict": "bilinmiyor"}}}
        radio_habits.prepare(cast, roster)
        self.assertEqual(cast["D"]["speech"], {"conflict": "yatıştırır"})
        self.assertNotIn("speech", cast["B"])
        self.assertEqual(radio_habits.describe(cast["D"]["speech"]), [("Kendisine çıkışıldığında", "yatıştırır")])
