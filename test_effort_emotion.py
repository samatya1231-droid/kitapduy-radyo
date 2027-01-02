"""Exercise the real actor plan without spending voice or transcription quotas."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_identity
import radio_physical as body
import scene_rehearsal
from test_address import record
from test_knowledge import line
from test_recovery import active, cue, listen, stages


def direct(*lines):
    script = active(list(lines))
    script["effort_emotion_style"] = body.EMOTION_STYLE
    body.prepare(script)
    return script


def arrive(**kwargs):
    return cue("Koşarak yanına gel.", "Dur, buradayım.", physical_state="winded",
               **dict({"emotion": "worry", "emotion_hold": True}, **kwargs))


def rehearsal(**changes):
    sample = scene_rehearsal.SCENES["kirmizi-ucurtma"]()
    for index, fields in changes.items():
        sample["scenes"][0]["lines"][int(index)].update(fields)
    with patch.dict(scene_rehearsal.SCENES, {"test": lambda: sample}):
        return scene_rehearsal.prepare("test")


def flatten(groups):
    return [t for g in groups for take in g["lines"] for t in take.get("turns", [take])]


class EffortEmotionTest(TestCase):
    def test_kite_prioritizes_both_cues_in_one_request_without_spoken_instructions(self):
        script, groups = scene_rehearsal.prepare("kirmizi-ucurtma")
        self.assertEqual(script["effort_emotion_style"], body.EMOTION_STYLE)
        self.assertEqual(stages(script), ["onset", None, "easing", None, "settled", None])
        take, = groups[0]["lines"]
        self.assertLessEqual(len(take["text"]), 450)
        self.assertEqual(len(take["turns"]), 6)
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(take["turns"], pilot_gemini.VOICES)
        model.assert_called_once()
        parts = model.call_args.args[1]["contents"][0]["parts"]
        original = scene_rehearsal.SCENES["kirmizi-ucurtma"]()["scenes"][0]["lines"]
        self.assertEqual([part["text"] for part in parts], [l["text"] for l in original])
        styles = [part["speechMetadata"]["style"] for part in parts]
        for index, words in enumerate([("Tek kısa solukta", "Kaygın"), ("Soluğun hâlâ", "Korkunu"),
                                       ("Kendi ritmine dön", "Rahatlaman")]):
            for word in words:
                self.assertEqual([i for i, note in enumerate(styles) if word in note], [index*2])
        self.assertEqual([t.get("_effort_feeling") for t in take["turns"]],
                         ["worry", None, "fear", None, "relief", None])
        for i, t in enumerate(take["turns"]):
            self.assertLessEqual(len(styles[i]), 250)
            if i % 2 == 0:
                self.assertIn("Ses rengini koru", styles[i])
                self.assertIn("Yaşın ve aksanın aynı kalsın", styles[i])
                self.assertTrue(radio_identity.protected(t))

    def test_breath_recovers_but_worry_remains_when_nothing_resolves_it(self):
        script, groups = rehearsal(**{"2": {"emotion": None}, "3": {"text": "Burada da yok."},
                                     "4": {"emotion": None, "text": "Peki, şimdi ne yapacağız?"}})
        first, middle, last = flatten(groups)[::2]
        self.assertEqual([t["_effort_feeling"] for t in (first, middle, last)], ["worry"]*3)
        self.assertIn("Soluğun düzeldi", last["direction"])
        self.assertIn("Kaygı son vurguda sürsün", last["direction"])
        self.assertNotIn("Rahatlaman", last["direction"])
        self.assertEqual(stages(script)[-2], "settled")

    def test_relief_can_precede_breath_recovery_and_does_not_bring_back_old_distress(self):
        s = direct(arrive(), line("B", "Bulduk."), line("A", "İyi ki.", emotion="relief"),
                   line("B", "Burada."), line("A", "Bana uzat."))
        first, reply, last = record(s)[::2]
        self.assertIn("Kaygın", first["direction"])
        self.assertIn("Soluğun hâlâ kısa", reply["direction"])
        self.assertIn("Rahatlaman", reply["direction"])
        self.assertTrue(last["_effort"])
        self.assertNotIn("Kaygı", last["direction"])
        self.assertNotIn("_effort_feeling", last)

    def test_warning_and_reassurance_do_not_erase_the_concern(self):
        s = direct(arrive(), line("B", "Yanındayım."), line("A", "İyi."),
                   line("B", "Bizi takip ediyorlar."), line("A", "Hadi."))
        first, middle, last = record(s)[::2]
        self.assertIn("kaygı hâlâ duyulsun", middle["direction"])
        self.assertIn("Kaygını son vurguda güçlendir", last["direction"])
        self.assertIn("Soluğun düzeldi", last["direction"])
        self.assertEqual(first["_effort_feeling"], last["_effort_feeling"])

    def test_distinct_efforts_move_independently_of_each_other(self):
        s = direct(arrive(), line("B", "Buldum.", physical_state="winded", emotion="joy"),
                   line("A", "Göster.", emotion="fear"), line("B", "Al.", emotion="joy"),
                   line("A", "Tamam.", emotion="relief"), line("B", "Evet.", physical_state="steady"))
        turns = record(s)
        self.assertEqual([t.get("_effort_feeling") for t in turns],
                         ["worry", "joy", "fear", "joy", "relief", None])
        self.assertEqual([t["physical_beat"]["source"] for t in turns[:-1]], [1, 2, 1, 2, 1])
        self.assertNotIn("Kaygı", turns[1]["direction"])
        self.assertNotIn("Sevin", turns[2]["direction"])

    def test_actual_effort_only_and_legacy_compatibility(self):
        for first in [cue("Söyle.", "Koşarak geldim, çok korkuyorum.", emotion="fear"),
                      cue("Dün merdivenleri hızla çıktın.", emotion="fear"),
                      cue("Koşarak içeri gelen adama bak.", emotion="fear"),
                      arrive(action_frame="reported"), arrive(perspective="inner"), arrive(pause_ms=-80),
                      arrive(space="telephone"), arrive(undertone="worry"),
                      cue("Koşarak gel. Korkunu gizle.", emotion="fear"),
                      cue("Koşarak gel. Sesini kıs.", emotion="fear"), arrive(emotion="neutral")]:
            with self.subTest(first=first):
                s = direct(first, line("B", "Peki."), line("A", "Buradayım."))
                self.assertFalse(any(t.get("_effort_feeling") for t in record(s)))
        old = active([arrive(), line("A", "Gel.", emotion="fear")])
        self.assertEqual(stages(old), ["onset", None])
        self.assertFalse(any(t.get("_effort_feeling") for t in record(old)))

    def test_climbing_load_and_brisk_walk(self):
        for action, movement in [("Merdivenleri hızla çıkarken konuş.", "Adım aralarında"),
                                 ("Ağır bavulu taşırken konuş.", "Yükü taşırken"),
                                 ("Ağır sandığı kaldırırken konuş.", "Yükü alırken"),
                                 ("Yükü yere indir.", "Yükü bırakırken"),
                                 ("Hızlı adımlarla yürü.", "Hızlı adımda")]:
            with self.subTest(note=action):
                t, = record(direct(cue(action, emotion="sorrow")))
                self.assertIn(movement, t["direction"])
                self.assertIn("Hüznünü", t["direction"])
                self.assertLessEqual(len(t["direction"]), 250)

    def test_stairs_keep_their_own_clock(self):
        s = direct(cue("Merdivenleri çıkarken konuş.", emotion="worry"),
                   cue("Merdivenleri çıkmaya devam et.", emotion="fear"),
                   cue("Sahanlıkta dur.", emotion="resolve"), line("A", "Peki.", emotion="relief"))
        self.assertEqual(stages(s), ["onset", "continuing", "easing", "settled"])
        self.assertEqual([t.get("_effort_feeling") for t in record(s)], ["worry", "fear", "resolve", "relief"])

    def test_good_news_does_not_take_the_weight_out_of_the_actors_hands(self):
        for note in ("Hızlı adımlarla yürü.", "Ağır bavulu kaldırırken konuş.",
                     "Sandalyeden kalkıp kapıya hızla yürü.", "Ağır bavulu taşırken konuş."):
            with self.subTest(note=note):
                t, = record(direct(cue(note, emotion="relief")))
                self.assertEqual(t["_effort_feeling"], "relief")
                self.assertIn("Rahatlaman", t["direction"])
                self.assertNotIn("Soluğun düzeldi", t["direction"])

    def test_long_card_and_diction_do_not_split_an_instruction(self):
        s = direct(arrive(), line("B", "Nerede?"), line("A", "Şu köşede mi?", emotion="fear"))
        s["cast"]["A"]["delivery"] = "Sıcak, açık, ölçülü ve kendinden emin, karşındakine ulaşan bir sesle konuş. "*3
        for t in record(s)[::2]:
            self.assertIn("Yaşın ve aksanın aynı kalsın", t["direction"])
            self.assertIn("Ek ses çıkarma.", t["direction"])
            self.assertIn(t["_effort_feeling"], ("worry", "fear"))
            self.assertLessEqual(len(t["direction"]), 250)

    def test_review_corresponds_to_the_performed_takes_and_survives_resume(self):
        s, groups = scene_rehearsal.prepare("kirmizi-ucurtma")
        clip, = listen(s)
        self.assertIn("İlk replik · Kaygı", clip)
        self.assertIn("Soluk açılıyor · Korku", clip)
        self.assertIn("Doğal ritme dönüş · Rahatlama", clip)
        self.assertEqual(clip.count("data-start"), 3)
        before = deepcopy(s)
        solo = record(s)
        self.assertEqual([l["direction"] for l in solo], [l["direction"] for l in flatten(groups)])
        body.freeze(s, pilot.recording_scenes(s, s["recording"]["model"]))
        self.assertEqual(before, s)

    def test_no_review_mark_if_actor_never_performed_the_action(self):
        s = direct(arrive(), line("A", "Peki.", emotion="fear"))
        s["scenes"][0]["lines"][0]["direction"] = "Sesini kıs."
        groups = pilot.recording_scenes(s, "single")
        body.freeze(s, groups)
        self.assertEqual(stages(s), [None, None])
        self.assertEqual(listen(s), [])
