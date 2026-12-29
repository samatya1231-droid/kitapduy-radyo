"""Material and location checks on actual studio samples, with no voice API."""
import unittest

import numpy as np

import radio_prop_dynamics as dynamics
import radio_prop_space as space
import radio_props
import radio_quality
from test_props import play


class SurfaceDirection(unittest.TestCase):
    def test_top_layer_and_inflected_locations(self):
        for phrase, place, material in (
            ("üzeri örtülü cam masanın üstüne", "table", "fabric"),
            ("masa örtüsünün üzerine", "table", "fabric"),
            ("masanın üzerindeki örtüye", "table", "fabric"),
            ("örtü serili sehpaya", "side_table", "fabric"),
            ("deri koltuğun üzerine", "armchair", "leather"),
            ("kadife kanepeye", "sofa", "fabric"),
            ("metal tepsiye", "tray", "metal"),
            ("çelik tezgâha", "counter", "metal"),
            ("halının üzerine", "rug", "carpet"),
            ("kilime", "rug", "carpet"),
            ("parkeye", "floor", "wood"),
            ("kaldırıma", "floor", "stone"),
        ):
            with self.subTest(phrase=phrase):
                _, _, events, _ = play("Anahtarı "+phrase+" bıraktım.")
                event, = events
                self.assertEqual((event["place"], event["material"]), (place, material))
                self.assertIn(space.SURFACES[material], "".join(radio_quality.prop_clips(events)))

    def test_stage_detail_completes_but_never_overrules_the_spoken_target(self):
        for text, instruction, wanted, pan in (
            ("Kitabı masaya koydum.", "Kitabı sağdaki örtülü masaya koy.", "fabric", .32),
            ("Kitabı soldaki cam masaya koydum.", "Kitabı örtülü masaya koy.", "glass", -.32),
            ("Kitabı soldaki masaya koydum.", "Kitabı sağdaki cam masaya koy.", None, -.32),
            ("Kitabı soldaki masaya koydum.", "Kitabı deri koltuğa koy.", None, -.32),
            ("Buyurun.", "Soldaki deri koltuğa kitabı bırak.", "leather", -.32),
        ):
            _, _, events, _ = play(dict(text=text, direction=instruction))
            event, = events
            self.assertEqual((event.get("material"), event["pan"]), (wanted, [pan, pan]))

    def test_reuse_location_across_characters_without_attaching_it_to_the_object(self):
        _, _, events, _ = play("Anahtarı soldaki deri koltuğa bıraktım.",
                               dict(name="Can", text="Anahtarı koltuktan aldım."),
                               dict(name="Can", text="Anahtarı mermer tezgâha koydum."),
                               "Kitabı koltuğa koydum.")
        put, lift, other, again = events
        self.assertEqual([e["material"] for e in events], ["leather", "leather", "stone", "leather"])
        self.assertEqual(put["pan"][1], lift["pan"][0])
        self.assertEqual(put["pan"], again["pan"])
        self.assertEqual(other["actor"], "Can")

    def test_recall_only_an_unambiguous_continuous_location(self):
        _, _, events, _ = play("Kitabı soldaki örtülü masadan aldım.",
                               dict(text="Anahtarı masaya bıraktım.", scene=2),
                               dict(text="Fincanı sağdaki cam masaya koydum.", scene=2),
                               dict(text="Gazeteyi masaya koydum.", scene=2),
                               dict(text="Kitabı soldaki masaya koydum.", scene=3),
                               continuous={2})
        self.assertEqual([e.get("material") for e in events], ["fabric", "fabric", "glass", None, None])

    def test_separate_qualifiers_and_positions_in_one_line(self):
        _, _, events, _ = play("Kalın kitabı örtülü masadan alıp deri koltuğa usulca koydum.", seconds=5)
        first, second = events
        self.assertEqual((first["material"], second["material"]), ("fabric", "leather"))
        self.assertEqual((second["weight"], second["force"]), ("heavy", "gentle"))
        self.assertLess(first["end_ms"], second["start_ms"])

    def test_imagined_surface_or_direction_is_not_a_real_landing(self):
        for part in ("Anahtarı halıya bırakmadım.", "Kitabı metal tepsiye koydum mu?",
                     dict(text="Bak.", direction="Sanki deri koltuğa kitabı koy."),
                     dict(text="Anahtarı halıya koydum.", action_frame="reported")):
            self.assertFalse(play(part)[1])
        _, _, events, _ = play("Koltuk deriydi. Bardağı sehpaya koydum.")
        self.assertNotIn("material", events[0])


def sample(item, material, variant, force="normal"):
    _, raw = radio_props._sound(item, "set", variant, material, spatial=True, force=force)
    contact = space.contact(raw, material, item, variant)
    return dynamics.shape(contact, item, "set", dynamics.default_weight(item), force)


class SurfaceAudio(unittest.TestCase):
    def test_placing_a_book_does_not_play_the_later_page_turn(self):
        for variant in range(15):
            landing = sample("book", "carpet", variant)
            self.assertLess(len(landing), .30*space.SR)
            self.assertAlmostEqual(float(landing[-1]), 0., places=4)
        _, turning = radio_props._sound("book", "turn", 3, spatial=True)
        self.assertGreater(len(turning), .5*space.SR)

    def test_upholstery_changes_timbre_and_dampens_impact_without_moving_the_book(self):
        for v in range(3):
            stone = sample("book", "stone", v)
            for material in ("fabric", "leather", "carpet"):
                padded = sample("book", material, v)
                self.assertLess(np.linalg.norm(padded), np.linalg.norm(stone))
                self.assertLess(abs(abs(padded).argmax()-abs(stone).argmax()), .035*space.SR)
                n = min(len(padded), len(stone))
                self.assertFalse(np.allclose(padded[:n]/padded.std(), stone[:n]/stone.std()))

    def test_preserve_effort_on_each_surface_and_keep_headroom(self):
        for v in range(2):
            for material in space.SURFACES:
                takes = [sample("keys", material, v, force) for force in dynamics.FORCES]
                quiet, normal, loud = map(np.linalg.norm, takes)
                self.assertTrue(0 < quiet < normal < loud, (v, material))
                for x in takes:
                    self.assertTrue(np.isfinite(x).all() and np.max(abs(x)) < .33)

    def test_lift_adds_no_second_hit_or_mutation(self):
        _, raw = radio_props._sound("keys", "take", 1, spatial=True)
        saved = raw.copy()
        for material in space.SURFACES:
            output = space.contact(raw, material, "keys", 1, "take")
            self.assertEqual(len(raw), len(output))
            self.assertLessEqual(np.linalg.norm(output), np.linalg.norm(raw))
        np.testing.assert_array_equal(raw, saved)

    def test_soft_ground_keeps_objects_distinguishable_without_hard_ringing(self):
        for item in ("glass", "cup", "keys", "book", "notebook"):
            for variant in range(5):
                hard = sample(item, "stone", variant)
                soft = sample(item, "carpet", variant)
                self.assertTrue(0 < np.linalg.norm(soft) < .82*np.linalg.norm(hard), (item, variant))
