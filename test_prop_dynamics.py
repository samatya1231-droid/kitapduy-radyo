"""Exercise prop direction on the dry studio path, without making a voice request."""
import unittest

import numpy as np

import radio_foley
import radio_prop_dynamics as dynamics
import radio_props
import radio_quality
from test_props import play


class PhysicalReading(unittest.TestCase):
    def test_weight_follows_the_book_but_force_is_local(self):
        _, notes, events, _ = play(
            "Kalın kitabı usulca aldım.", "Kitabı Ece'ye uzattım.",
            dict(name="Ece", text="Kitabı sağdaki cam masaya öfkeyle bıraktım."),
            "Kitabı masadan aldım.", "Kitabı dikkatlice kapattım.")
        self.assertEqual([x["weight"] for x in notes], ["heavy"]*5)
        self.assertEqual([e["force"] for e in events], ["gentle","normal","firm","normal","gentle"])
        put, lift = events[2:4]
        self.assertEqual(put["pan"][1], lift["pan"][0])
        self.assertEqual(put["actor"], "Ece")
        self.assertIn("Ağır · Sertçe", "".join(radio_quality.prop_clips(events)))

    def test_different_object_and_cut_clear_the_previous_weight(self):
        _, notes, _, _ = play("Ağır kitabı masaya bıraktım.", "Başka bir kitabı aldım.",
                              "İnce kitabı rafa koydum.", dict(scene=2,text="Kitabı aldım."))
        self.assertEqual([n["weight"] for n in notes],["heavy","medium","light","medium"])
        _, notes, _, _ = play("Ağır kitabı aldım.", dict(scene=2,text="Kitabı kapattım."),continuous={2})
        self.assertEqual(notes[-1]["weight"],"heavy")

    def test_qualifiers_apply_to_their_own_action(self):
        _, notes, _, _ = play("Kalın kitabı açıp sayfasını usulca çevirdim ve hızla masaya bıraktım.", seconds=6)
        self.assertEqual([(n["action"], n["weight"], n["force"]) for n in notes],
                         [("open","heavy","normal"),("turn","light","gentle"),("set","heavy","firm")])
        _, _, events, _ = play("Hava ağır. Kitabı ağır ağır masaya koydum.")
        self.assertEqual((events[0]["weight"],events[0]["force"]),("medium","gentle"))

    def test_action_can_be_in_stage_note_or_dialogue_but_is_never_doubled(self):
        for part in (dict(text="Bekle biraz.", direction="Sakin konuş. Ağır kitabı usulca masaya bırak."),
                     dict(text="Kitabı masaya bıraktım.", direction="Ağır kitabı masaya usulca bırak."),
                     dict(text="Ağır kitabı usulca masaya bıraktım.", direction="Kitabı masaya sertçe bırak.")):
            _, _, events, _ = play(part)
            event, = events
            self.assertEqual((event["weight"],event["force"]),("heavy","gentle"))
        _, _, events, _ = play(dict(text="Çıkmalıyım.", direction="Öfkeyle konuş. Anahtarı masaya bırak."))
        self.assertEqual(events[0]["force"],"normal")

    def test_no_effect_from_order_negation_recollection_or_unclear_throw(self):
        for line in ("Anahtarı öfkeyle masaya bırak!", "Kitabı sertçe kapatmadım.",
                     "Bardağı masaya usulca bıraktım mı?", "Anahtarı arkadaşıma fırlattım.",
                     dict(text="Ağır kitabı yere fırlattım.", action_frame="reported"),
                     dict(text="Dinliyorum.", direction="Sanki anahtarı sertçe masaya bırak.")):
            self.assertFalse(play(line)[1],line)
        _, _, events, _ = play("Anahtar demetini yere fırlattım.")
        self.assertEqual((events[0]["weight"],events[0]["force"]),("heavy","firm"))

    def test_implicit_gentleness_and_explicit_restraint(self):
        for line in ("Bebeği uyandırmamak için anahtarı masaya koydum.",
                     "Öfkeyle anahtarı masaya usulca koydum.",
                     "Anahtarı ses çıkarmadan masaya bıraktım."):
            self.assertEqual(play(line)[2][0]["force"],"gentle")

    def test_cup_contents_pocket_and_legacy_controls(self):
        for label, weight in (("Dolu","heavy"),("Boş","light")):
            self.assertEqual(play(label+" bardağı masaya bıraktım.")[2][0]["weight"],weight)
        _, _, events, _ = play("Tek anahtarı cebime koydum.",
                               dict(name="Deniz", text="Gidelim.", direction="Kapıya doğru yürü."))
        self.assertEqual([e["weight"] for e in events if e.get("prop")], ["light","light"])
        _, _, old, _ = play("Ağır kitabı masaya bıraktım.", spatial=False)
        self.assertNotIn("weight",old[0])
        self.assertNotIn("force",old[0])


class SoundOfContact(unittest.TestCase):
    def test_different_field_recordings_and_monotone_energy(self):
        for variant in range(2):
            samples = []
            for force in ("gentle","normal","firm"):
                _, clip = radio_props._sound("keys","set",variant,spatial=True,force=force)
                samples.append(dynamics.shape(clip,"keys","set","medium",force))
            self.assertEqual(len({len(x) for x in samples}),3)
            soft, ordinary, firm = map(np.linalg.norm,samples)
            self.assertTrue(.2*ordinary < soft < ordinary < firm < 1.7*ordinary)

    def test_weight_changes_timbre_with_same_contact_clock_and_no_cache_mutation(self):
        sound = radio_foley.read_sample("book_set",0)
        saved = sound.copy()
        light, medium, heavy = [dynamics.shape(sound,"book","set",w,"normal")
                                for w in ("light","medium","heavy")]
        self.assertLess(np.linalg.norm(light),np.linalg.norm(medium))
        self.assertLess(np.linalg.norm(medium),np.linalg.norm(heavy))
        self.assertLess(abs(np.argmax(abs(light))-np.argmax(abs(heavy))),480)
        self.assertFalse(np.allclose(light/np.std(light), heavy/np.std(heavy)))
        for force in dynamics.FORCES:
            x = dynamics.shape(sound,"book","set","heavy",force)
            self.assertEqual(len(x),len(sound))
            self.assertTrue(np.all(np.isfinite(x)) and np.max(abs(x)) <= .32001)
        np.testing.assert_array_equal(saved,radio_foley.read_sample("book_set",0))

    def test_neutral_delivery_and_single_page_keep_original_recording(self):
        x = radio_foley.read_sample("leaf",0)
        np.testing.assert_array_equal(dynamics.shape(x,"book","turn","heavy","normal"),x)
        np.testing.assert_array_equal(dynamics.shape(x,"book","set","medium","normal"),x)
