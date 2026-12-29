"""Contact sequences on the real offline studio path."""
import unittest
from unittest.mock import patch

import numpy as np

import radio_actions
import radio_foley
import radio_quality
import radio_settling
from radio_score import SR
from test_props import play


class SmallObjects(unittest.TestCase):
    def event(self, part, **options):
        _, _, events, _ = play(part, **options)
        event, = events
        return event

    def test_only_a_drop_bounces_and_intervals_shrink(self):
        for line in ("Anahtarı mermer zemine bıraktım.", "Anahtarı halıya düşürdüm.",
                     "Anahtar deri koltuğa düştü.", "Anahtar örtülü masaya düştü."):
            self.assertNotIn("settling", self.event(line))
        hit = self.event("Anahtar elimden kayıp mermer zemine düştü.", seconds=6)
        self.assertEqual((hit["settling"], hit["material"]), ("bounce", "stone"))
        a, b, c = hit["contact_offsets_ms"]
        self.assertTrue(0 < c-b < b-a < a)
        self.assertLess(c, hit["end_ms"]-hit["start_ms"])
        self.assertIn("3 sekme", "".join(radio_quality.prop_clips([hit])))

    def test_retrieval_and_actual_direction(self):
        _, _, events, _ = play(dict(text="Bekle.", direction="Anahtarı sağdaki mermer zemine düşür."),
                               dict(name="Ece", text="Anahtarı yerden aldım."),
                               dict(name="Ece", text="Anahtarı cebime koydum."))
        fall, take, pocket = events
        self.assertTrue(fall["staged"])
        self.assertEqual(fall["pan"][1], take["pan"][0])
        self.assertEqual(take["material"], "stone")
        self.assertNotIn("settling", take)
        self.assertEqual(pocket["action"], "pocket")

    def test_compound_action_and_no_double_bounce(self):
        _, _, events, _ = play("Anahtarı cebimden çıkarıp kaldırıma düşürdüm.", seconds=5)
        self.assertEqual([e["action"] for e in events], ["unpack", "drop"])
        self.assertLess(events[0]["end_ms"], events[1]["start_ms"])
        self.assertEqual(self.event("Anahtar yere düşüp sekti.")["action"], "drop")
        self.assertEqual(self.event(dict(text="Anahtarı yere düşürdüm.",
                                         direction="Anahtarı yere düşür."))["action"], "drop")
        _, _, events, _ = play("Madeni parayı alıp masada döndürdüm.", seconds=5)
        self.assertEqual([e["action"] for e in events], ["take", "spin"])

    def test_missing_optional_layers_preserve_first_contact(self):
        with patch.object(radio_settling, "settle", side_effect=OSError):
            self.assertEqual(self.event("Anahtar yere düştü.")["settling"], "unavailable")
        with patch.object(radio_actions, "falling_books", side_effect=OSError):
            hit = self.event("İki kitap yere düşerken birbirine çarptı.")
            self.assertEqual(hit["cue"], "volumes")
            self.assertNotIn("book_impacts", hit)

    def test_coin_spin_ends_with_a_flat_stop(self):
        for line in ("Madeni para masanın üzerinde döndü ve durdu.",
                     "Bozuk para cebimden düşüp yerde döndü ve durdu.",
                     "Madeni parayı masada çevirdim.",
                     dict(text="Bir bak.", direction="Madeni parayı taş masada döndür.")):
            hit = self.event(line, seconds=5)
            self.assertEqual(hit["settling"], "wobble")
            times = hit["contact_offsets_ms"]
            self.assertTrue(len(times) > 8 and all(a < b for a, b in zip(times, times[1:])))
            self.assertTrue(times[1]-times[0] > times[-3]-times[-4])
            self.assertLess(times[-1], hit["end_ms"]-hit["start_ms"])
        self.assertNotIn("settling", self.event("Bozuk para halıya düştü."))
        self.assertNotIn("settling", self.event("Madeni parayı masaya bıraktım."))
        self.assertEqual(self.event("Bozuk para kaldırıma düştü.")["settling"], "bounce")
        self.assertEqual(self.event("Bozuk paraları saydım.")["cue"], "coins")

    def test_only_current_audible_actions(self):
        for part in ("Anahtar yere düşmedi.", "Anahtar yere düştü mü?", "Anahtar kilitte döndü.",
                     "Anahtarı neredeyse yere düşürdüm.", "Madeni parayı havada çevirdim.",
                     "Sanki madeni para masada dönüyordu.", "Anahtarı yere düşür!",
                     "Para düştü.", "Elimdeki kitap yere düşecekti.",
                     dict(text="Anahtar yere düştü.", mode="inner"),
                     dict(text="Anahtar yere düştü.", space="telephone"),
                     dict(text="Anahtar yere düştü.", action_frame="reported"),
                     dict(text="İşte.", direction="Kitapları yere düşür.", boundary="tahmini")):
            self.assertFalse(play(part)[2], part)
        self.assertFalse(play("Anahtar yere düştü.", spatial=False)[2])

    def test_authored_skip_and_rushed_slots(self):
        for cue, line in (("keyring", "Anahtar yere düştü."), ("change", "Madeni para masada döndü.")):
            _, notes, events, _ = play(line, plan={"effects":[dict(line=1, cue=cue, distance="skip")]})
            self.assertFalse(events)
            self.assertEqual(notes[0]["status"], "reserved")
        coin = radio_settling.coin_contact(0)
        for ms in (115, 210, 390, 421, 770, 1300):
            info = dict(item="coin", action="spin", force="normal")
            y = radio_settling.settle(coin, info, 2, round(ms*SR/1000))
            if ms < 400:
                self.assertNotIn("settling", info)
            else:
                self.assertLessEqual(len(y), round(ms*SR/1000))
                self.assertLess(info["contact_offsets_ms"][-1], ms)

    def test_no_network_no_sample_mutation_no_random_changes(self):
        cached = radio_foley.read_sample("change", 0)
        original = cached.copy()
        with patch("socket.create_connection", side_effect=AssertionError):
            for text in ("Madeni para masada dönerek durdu.", "Anahtar taş zemine düştü.",
                         "İki kitap birbirine çarpıp yere düştü."):
                x, y = [play(text, seconds=4)[3] for _ in range(2)]
                np.testing.assert_array_equal(x, y)
                self.assertTrue(np.isfinite(x).all() and 0 < np.max(abs(x)) < .5)
        np.testing.assert_array_equal(cached, original)


class Stacks(unittest.TestCase):
    def test_two_three_and_many_bindings(self):
        durations = []
        for text, count in (("İki kitabı kaldırıma düşürdüm.", 2),
                            ("Üç kitap birbirine çarparak kaldırıma düştü.", 3),
                            ("Kitaplar birbirine çarptı ve kaldırıma saçıldı.", 4)):
            _, _, events, _ = play(text, seconds=4)
            hit, = events
            self.assertEqual((hit["cue"], hit["book_impacts"], hit["surface"]), ("volumes", count, "stone"))
            durations.append(hit["end_ms"]-hit["start_ms"])
        self.assertTrue(durations[0] < durations[1] < durations[2])

    def test_stage_stack_and_spoken_stack_share_one_cue(self):
        for text in ("Dur!", "Kitaplar kaldırıma düştü."):
            _, _, events, _ = play(dict(text=text, direction="Kitapları kaldırıma düşür."))
            self.assertEqual([e["cue"] for e in events], ["volumes"])
        for text in ("Kitaplar az kalsın yere düşüyordu.", "Kitaplar yere düşmedi.",
                     "İki kitabı masaya koydum.", "Kitaplar halıya düştü mü?"):
            self.assertFalse(any(e.get("cue") == "volumes" for e in play(text)[2]))

    def test_soft_cover_collisions_and_seeded_variation(self):
        def books(surface, number):
            x = radio_actions._sample("volumes_"+surface)
            return radio_actions.falling_books(x, surface, 3, number)
        self.assertFalse(np.array_equal(books("wood", 1), books("wood", 2)))
        self.assertLess(np.linalg.norm(books("carpet", 1)), .7*np.linalg.norm(books("stone", 1)))
