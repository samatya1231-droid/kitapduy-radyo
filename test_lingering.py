"""A change of subject does not immediately change either actor's feeling."""
import json
import unittest
from unittest.mock import patch

import numpy as np
import pilot
import pilot_gemini
import radio_lingering as linger
import radio_quality
import radio_tone
import scene_rehearsal as scene
from test_address import record


def plan(story):
    with patch.dict(scene.SCENES, sample=lambda: story):
        s, takes = scene.prepare("sample")
    return s, [t for g in takes[0]["lines"] for t in g.get("turns", [g])]


def example(mood="sorrow"):
    s = scene._sugar()
    lines = s["scenes"][0]["lines"]
    lines[:2] = [scene.turn("Elif", "O mektubu okudum.", "Kısaca söyle.", emotion=mood),
                 scene.turn("Kerem", "Öyle mi?", "Ona dönüp sor.")]
    lines[2].pop("reply_intent")
    return s, lines


def timeline(s, blocked=None):
    rows = [dict(line=i+1, scene=1, name=t["character"], mode="scene",
                 radio_start_ms=1000*i, radio_end_ms=1000*i+850)
            for i, t in enumerate(s["scenes"][0]["lines"])]
    if blocked:
        rows[2].update(blocked)
    pilot.radio_emotion.mark(rows, s, planner=pilot.radio_tension.plan)
    pilot.radio_misread.mark(s, rows)
    linger.mark(s, rows)
    return rows


class Lingering(unittest.TestCase):
    def test_both_actors_fade_independently_and_keep_their_voice(self):
        s, takes = scene.prepare("ust-rafta")
        take, = takes[0]["lines"]
        turns = take["turns"]
        self.assertEqual(len(turns), 6)
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual([t["text"] for t in turns], [l["text"] for l in scene._sugar()["scenes"][0]["lines"]])
        self.assertEqual([(t["_lingering"]["feeling"], t["_lingering"]["step"]) for t in turns[2:]],
                         [("hurt", 1), ("shame", 1), ("hurt", 2), ("shame", 2)])
        self.assertFalse(any(t.get("_response") == "admit" for t in turns[2:]))
        self.assertIn("kırgınlığın", turns[2]["direction"])
        self.assertIn("Mahcubiyetinle", turns[3]["direction"])
        self.assertIn("Yerini gösterirken söyle.", turns[5]["direction"])
        solo = record(json.loads(json.dumps(s)))
        for a, b in zip(turns, solo, strict=True):
            self.assertEqual(a["direction"], b["direction"])
            self.assertLessEqual(len(a["direction"]), 250)
            self.assertIn("Yaşın ve aksanın aynı kalsın.", a["direction"])

    def test_authored_moods_ease_without_restarting_the_old_curve(self):
        for mood in ("sorrow", "shame", "fear", "worry", "anger", "joy"):
            with self.subTest(mood=mood):
                s, lines = example(mood)
                lines.append(scene.turn("Elif", "Saat kaç?", "Saate bakarak sor."))
                s, turns = plan(s)
                for i in (2, 4):
                    self.assertIn(linger.CUES[mood][i//2-1], turns[i]["direction"])
                self.assertFalse(any(t.get("_lingering") for t in turns[1::2]))
                self.assertNotIn("Öfkeyi vurguyla ver", turns[2]["direction"])
                self.assertNotIn("Korkuyu nefeste duyur", turns[2]["direction"])
                self.assertIn("Kendi ritminde", turns[6]["direction"])
                rows = timeline(s)
                self.assertLess(rows[4]["acting"]["strength"], rows[2]["acting"]["strength"])
                self.assertNotIn("acting", rows[6])

    def test_comic_actor_keeps_age_and_pace_without_joking_through_the_hurt(self):
        s = scene._sugar()
        s["cast"]["A"].update(delivery="Otuzlarında, sıcak ve şakacı konuş.", speech={"pace": "ölçülü"})
        s, turns = plan(s)
        self.assertIn("şakacı", s["cast"]["A"]["delivery"])
        for turn in turns[2::2]:
            self.assertIn("Otuzlarında, sıcak", turn["direction"])
            self.assertNotIn("şakacı", turn["direction"])
            self.assertIn("Ölçülü ilerle.", turn["direction"])

    def test_studio_fade_changes_neither_pitch_nor_duration(self):
        s, _ = scene.prepare("ust-rafta")
        rows = timeline(s)
        signal = .22*np.sin(2*np.pi*230*np.arange(radio_tone.SR)/radio_tone.SR)
        for idx in (2, 3, 4, 5):
            row = rows[idx]
            mixed = radio_tone.phrase_dynamics(signal.copy(), row)
            self.assertEqual(len(mixed), len(signal))
            np.testing.assert_array_equal(np.signbit(mixed), np.signbit(signal))
            self.assertEqual(pilot.radio_delivery.voice_intent({}, row["acting"]), "recovery")
        for i in (2, 3):
            start = abs(rows[i]["acting"]["gain_db"][0])
            end = abs(rows[i+2]["acting"]["gain_db"][0])
            self.assertTrue(0 < end < start < .25)

    def test_intervening_narration_or_new_speaker_does_not_move_a_feeling(self):
        s, _ = scene.prepare("ust-rafta")
        s["cast"]["C"] = dict(name="Deniz", delivery="Berrak konuş.")
        s["scenes"][0]["lines"][1].update(character="Deniz", speaker="C")
        self.assertNotIn("_lingering", record(s)[2])
        s, _ = scene.prepare("ust-rafta")
        s["scenes"][0]["lines"][1].update(speaker="N", character="Anlatıcı", perspective="narration")
        self.assertNotIn("_lingering", record(s)[2])
        s, _ = scene.prepare("ust-rafta")
        lines = s["scenes"][0]["lines"]
        s["scenes"] = [dict(s["scenes"][0], lines=group) for group in (lines[:2], lines[2:])]
        self.assertFalse(any(t.get("_lingering") for t in record(s)))

    def test_previous_misreading_leaves_different_feelings(self):
        s = scene._birthday()
        s["scenes"][0]["lines"].extend(scene._sugar()["scenes"][0]["lines"][2:])
        s, turns = plan(s)
        self.assertEqual(turns[5]["_tone_repair"]["kind"], "hurt_anger")
        self.assertEqual(turns[6]["_lingering"]["origin"], 5)
        self.assertEqual(turns[7]["_lingering"]["origin"], 6)
        self.assertNotIn("_reply_shape", turns[9])
        self.assertNotIn("reply_shape", s["scenes"][0]["lines"][9])
        rows = timeline(s)
        self.assertEqual(rows[8]["lingering"]["feeling"], "hurt")
        self.assertEqual(rows[9]["lingering"]["feeling"], "shame")

    def test_no_automatic_transfer_from_someone_elses_words(self):
        s, lines = example(None)
        lines[0]["text"] = "Hikâyedeki kız çok korkmuş."
        lines[2]["reply_intent"] = "routine"
        self.assertFalse(any(t.get("_lingering") for t in plan(s)[1]))
        s, lines = example()
        lines[2]["text"] = "Çay içince olanları hatırlıyor musun?"
        self.assertNotIn("_lingering", plan(s)[1][2])

    def test_writer_mark_handles_other_settings_without_extra_spoken_text(self):
        s, lines = example("worry")
        lines[2].update(text="Yelkeni toplayalım mı?", reply_intent="routine")
        s, turns = plan(s)
        self.assertEqual(turns[2]["text"], "Yelkeni toplayalım mı?")
        self.assertIn("kaygı", turns[2]["direction"])
        self.assertIn("reply_intent=routine", pilot_gemini.acting_guide(2, "Bir sahne.", 16, "final"))
        s, lines = example()
        lines[2]["lingering"] = lines[2]["_lingering"] = {"feeling": "anger"}
        s["lingering_locked"] = True
        pilot_gemini._prepare_performances(s)
        self.assertFalse({"lingering", "_lingering"} & lines[2].keys())
        self.assertNotIn("lingering_locked", s)

    def test_release_cuts_new_events_and_specific_staging_win(self):
        for changes in ({"emotion": "neutral"}, {"emotion": "relief"}, {"emotion": "joy"},
                        {"action_frame": "reported"}, {"perspective": "inner"}, {"before": "knock"},
                        {"direction": "Fısıldayarak sor."}, {"direction": "Alay ederek sor."},
                        {"text": "Hemen koş!", "reply_intent": "routine"}, {"pause_ms": -100},
                        {"direction": "İki kelimeyi açık söyle. Kapının yanında duran arkadaşına bakarken "
                                      "her kelimenin sonunu özellikle açık ve duyulur biçimde bitir."}):
            with self.subTest(changes=changes):
                s, lines = example()
                lines[2].update(changes)
                self.assertNotIn("_lingering", plan(s)[1][2])
        s, lines = example("fear")
        lines[0]["emotion_hold"] = True
        self.assertFalse(any(t.get("_lingering") for t in plan(s)[1]))
        s, lines = example()
        lines[1]["text"] = "Günler sonra döndüm."
        self.assertNotIn("_lingering", plan(s)[1][2])

    def test_studio_marks_only_recorded_and_aligned_cues(self):
        s, _ = scene.prepare("ust-rafta")
        rows = timeline(s)
        a, b = radio_quality.everyday_clips(rows)
        self.assertIn("Elif", a)
        self.assertIn("Kerem", b)
        self.assertIn('data-start="0" data-end="4850"', a)
        self.assertIn('data-start="920" data-end="5850"', b)
        self.assertNotIn("Çay ister", a)
        for flags in (dict(_overlap=True), dict(reply_alignment="uncertain"), dict(mode="narration")):
            self.assertNotIn("lingering", timeline(s, flags)[2])
        s["scenes"][0]["lines"][2]["lingering"]["speaker"] = "B"
        self.assertNotIn("lingering", timeline(s)[2])
        self.assertNotIn("_lingering", record(s)[2])
        del s["lingering_style"]
        self.assertFalse(any(t.get("_lingering") for t in record(s)))
        self.assertFalse(list(radio_quality.everyday_clips(timeline(s))))
