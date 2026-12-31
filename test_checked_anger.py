"""An angry speaker notices the hurt they caused without assuming forgiveness."""
import unittest
from unittest.mock import patch

import pilot_gemini
import radio_habits
import radio_hurt
import radio_quality
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from test_privacy import prepare, record
from test_reception import studio


class CheckedAngerTests(unittest.TestCase):
    def test_retraction_softens_the_first_word_only_after_hearing_the_other_person(self):
        for habit, (cue, target) in radio_hurt.REMORSE.items():
            with self.subTest(habit=habit):
                sample = scene._account_book()
                sample["cast"]["B"]["speech"] = {"anger": habit}
                lines = sample["scenes"][0]["lines"]
                lines[4]["text"] = "Beni çok kırdın."
                lines[5].pop("emotion")
                lines[5]["text"] = "Sana böyle söylememeliydim."
                script = prepare(sample)
                direction = record(script)[-1]["direction"]
                self.assertIn(cue, direction)
                self.assertIn("Ses rengini koru.", direction)
                self.assertNotIn(radio_hurt.CHECKS[habit][0], direction)
                rows, _ = studio(script, 460)
                self.assertTrue(rows[-1]["checked_anger"]["remorse"])
                self.assertEqual(rows[-1]["emotional_pause"]["duration_ms"], min(460+145, target))
                self.assertIn("Kırdığını duyunca pişman oluyor", "".join(radio_quality.hurt_clips(rows, {})))
                self.assertEqual(radio_hurt.prepare(script), [{"kırılan": "Ece", "kime": "Murat"}])

    def test_no_remorse_if_still_angry_unconfirmed_or_reading_an_old_script(self):
        for case in ("anger", "no_cue", "no_hurt", "denial", "question", "old"):
            with self.subTest(case=case):
                data = scene._account_book()
                lines = data["scenes"][0]["lines"]
                lines[5]["text"] = "Bunu söylememeliydim."
                if case != "anger":
                    lines[5].pop("emotion")
                if case == "no_cue":
                    lines[5]["direction"] = "Ona bak."
                elif case == "no_hurt":
                    lines[4].update(text="Zarfı açtım.", word_reaction=None)
                elif case == "denial":
                    lines[5]["text"] = "Öyle demek istemedim ama hak ettin."
                elif case == "question":
                    lines[5]["text"] = "Öyle demek istemedim mi?"
                script = prepare(data)
                if case == "old":
                    script.pop("remorse_style")
                    radio_hurt.prepare(script)
                self.assertFalse(script["scenes"][0]["lines"][-1].get("checked_anger", {}).get("remorse"))

    def test_writer_to_actor_and_replay(self):
        for guide in (radio_habits.PLAN, radio_habits.WRITE):
            self.assertIn("Kırıldığını fark et.", guide)
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("hesap")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            expected = scene._account_book()["scenes"][0]["lines"]
            self.assertEqual([t["text"] for t in turns], [t["text"] for t in expected])
            self.assertEqual([t["direction"] for t in record(script)], [t["direction"] for t in turns])
        self.assertEqual(turns[3]["speaker"], turns[5]["speaker"])
        self.assertEqual(turns[4]["_hurt"], "onset")
        self.assertEqual([t.get("_checked_anger") for t in turns], [None]*5+["kontrollü"])
        cue = turns[-1]["direction"]
        self.assertIn("Ses rengini koru", cue)
        self.assertIn("İlk sözde öfken sezilsin", cue)
        self.assertNotIn("Kırıldığını fark et.", cue)
        self.assertNotIn("Öfke sesine yeni giriyor", cue)
        self.assertLessEqual(len(cue), 250)

    def test_each_habit_and_implicit_continuing_anger_with_other_characters(self):
        for habit, (cue, target) in radio_hurt.CHECKS.items():
            with self.subTest(habit=habit):
                sample = scene._account_book()
                sample["cast"]["B"].update(speech={"anger": habit}, name="Bora")
                sample["cast"]["A"]["name"] = "Aslı"
                lines = sample["scenes"][0]["lines"]
                for line in lines:
                    line["character"] = {"Murat": "Bora", "Ece": "Aslı"}[line["character"]]
                lines[1]["text"] = "Daha dün baktım, Aslı."
                lines[4]["text"] = "Beni çok kırdın."
                del lines[-1]["emotion"]
                script = prepare(sample)
                self.assertIn(cue, record(script)[-1]["direction"])
                rows, _ = studio(script, 410)
                self.assertEqual(rows[-1]["checked_anger"]["name"], "Aslı")
                self.assertEqual(rows[-1]["emotional_pause"]["duration_ms"], min(555, target))

    def test_both_can_still_be_hurt_after_pulling_back(self):
        for reply in ("Beni incittin.", "Kırıldım.", "Beni kırdın. Bunu senden beklemezdim.",
                      "Böyle konuşunca kırılıyorum."):
            with self.subTest(reply=reply):
                sample = scene._account_book()
                lines = sample["scenes"][0]["lines"]
                lines[1].update(text="Beni kırdın.", word_reaction="hurt")
                lines[4]["text"] = reply
                script = prepare(sample)
                lines = script["scenes"][0]["lines"]
                self.assertTrue(lines[-1]["checked_anger"]["played"])
                self.assertEqual(lines[-1]["hurt"]["origin"], 2)
                self.assertEqual(lines[-1]["hurt"]["phase"], "held")
                self.assertEqual(lines[-2]["hurt"]["phase"], "onset")
                self.assertEqual(len(radio_hurt.prepare(script)), 2)

    def test_no_assumed_grievance_or_change_of_heart(self):
        for index, change in (
                (3, dict(emotion="neutral")), (3, dict(perspective="inner")),
                (4, dict(text="Peki.")), (4, dict(text="Kırıldın mı?")),
                (4, dict(text="Kırıldım.", word_reaction=None)), (4, dict(text="Beni incitmedin.")),
                (4, dict(text="Beni kırdın, dedi.")), (4, dict(direction="Şaka yap.")),
                (4, dict(pause_ms=810)), (4, dict(after="knock")),
                (5, dict(direction="Sesini yükselt.")), (5, dict(emotion="joy")),
                (5, dict(text="Özür dilerim.")), (5, dict(text="Umurumda değil.")),
                (5, dict(text="Kes sesini!")), (5, dict(text="Artık kızgın değilim."))):
            with self.subTest(index=index, change=change):
                sample = scene._account_book()
                sample["scenes"][0]["lines"][index].update(change)
                script = prepare(sample)
                turn = record(script)[-1]
                self.assertNotIn("_checked_anger", turn)
                self.assertNotIn("Kırıldığını fark et.", turn["direction"])

    def test_no_transfer_across_cuts_or_between_people(self):
        for boundary in ("third", "space", "report", "scene", "phone", "overlap"):
            with self.subTest(boundary=boundary):
                script = prepare(scene._account_book())
                first = script["scenes"][0]
                lines = first["lines"]
                if boundary == "third":
                    script["cast"]["C"] = dict(script["cast"]["A"], name="Aslı")
                    lines[-1].update(speaker="C", character="Aslı")
                elif boundary == "scene":
                    script["scenes"].append(dict(first, id="salon", lines=[lines.pop()]))
                elif boundary == "phone":
                    first["space"] = "telephone"
                elif boundary == "space":
                    lines[-1]["space"] = "street"
                elif boundary == "report":
                    lines[4]["action_frame"] = "reported"
                else:
                    lines[4]["pause_ms"] = -60
                radio_hurt.prepare(script)
                self.assertNotIn("checked_anger", script["scenes"][-1]["lines"][-1])

    def test_old_scripts_and_untrusted_notes(self):
        sample = scene._account_book()
        sample["scenes"][0]["lines"][-1].update(checked_anger={"played": True}, _checked_anger="keskin")
        last = pilot_gemini._prepare_performances(sample)["scenes"][0]["lines"][-1]
        self.assertNotIn("checked_anger", last)
        self.assertNotIn("_checked_anger", last)
        script = prepare(scene._account_book())
        del script["checked_anger_style"]
        self.assertNotIn("_checked_anger", record(script)[-1])
        self.assertNotIn("checked_anger", studio(script, 320)[0][-1])

    def test_one_safe_adjustment_and_three_line_audition(self):
        script = prepare(scene._account_book())
        for gap, duration in ((320, 465), (430, 525)):
            rows, gaps = studio(script, gap)
            self.assertEqual(len([g for g in gaps if g.line == 6]), 1)
            self.assertEqual(rows[-1]["emotional_pause"], dict(kind="emotion_checked_anger",
                                                               recorded_ms=gap, duration_ms=duration))
            clip = list(radio_quality.hurt_clips(rows, {}))[-1]
            self.assertIn("Üç repliği dinle", clip)
            self.assertIn(f'data-start="{rows[3]["radio_start_ms"]-120}"', clip)
            self.assertIn(f'data-end="{rows[5]["radio_end_ms"]}"', clip)
            self.assertIn(f"{gap} → {duration} ms", clip)

    def test_do_not_pad_breath_uncertain_word_or_existing_hesitation(self):
        script = prepare(scene._account_book())
        for gap, case in ((710, "long"), (90, "short"), (320, "breath"), (320, "word"),
                          (320, "uncertain"), (320, "hesitation"), (320, "overlap")):
            def obstruct(rows, base):
                if case == "breath":
                    base[10*SR-65:10*SR+65, 1] = .035
                elif case == "word":
                    rows[-1]["_word_frames"][0][0] = 0
                elif case == "uncertain":
                    rows[-1]["reply_alignment"] = "uncertain"
                elif case == "hesitation":
                    base[10*SR+490*MS:10*SR+830*MS] = 0
                elif case == "overlap":
                    rows[-1]["_overlap"] = True
            with self.subTest(case=case):
                rows, gaps = studio(script, gap, obstruct)
                self.assertNotIn("emotional_pause", rows[-1])
                self.assertFalse(any(g.response == "emotion_checked_anger" for g in gaps))
        script["scenes"][0]["lines"][-1]["checked_anger"]["played"] = False
        self.assertNotIn("checked_anger", studio(script, 320)[0][-1])


if __name__ == "__main__":
    unittest.main()
