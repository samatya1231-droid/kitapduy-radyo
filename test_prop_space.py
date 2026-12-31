import unittest
from unittest.mock import patch

import numpy as np

import radio_foley
import radio_quality
from test_props import play


def walk(name="Deniz", **kw):
    return dict(name=name, text="Artık dönmem gerek.", direction="Kapıya doğru yürü.", **kw)


class PropSpace(unittest.TestCase):
    def test_paper_reveal_requires_an_explicit_physical_instruction(self):
        for stage, item in (("Biletleri göster.", "ticket"), ("Mektubu göster.", "letter"),
                            ("Kâğıdı göster.", "sheet")):
            _, decisions, events, mix = play(dict(text="Cem, ben iki bilet aldım.", direction=stage))
            self.assertEqual(len(decisions), 1)
            self.assertEqual(events[0]["prop"], item)
            self.assertEqual(events[0]["action"], "show")
            self.assertLessEqual(events[0]["end_ms"]-events[0]["start_ms"], 320)
            self.assertTrue(np.any(mix))
        for data in [dict(text="Biletleri göster.", direction=""), dict(text="Bilet aldım.", direction=""),
                     dict(text="Bileti telefondan açtım."), dict(text="Bunlar dijital biletler."),
                     dict(text="Biletleri aldım.", direction="Biletleri gösterme."),
                     dict(text="Hani o biletler?", direction="Dünkü biletleri göster."),
                     dict(text="Bunlar senin.", boundary="tahmini"),
                     dict(text="Biletler şurada.", space="telephone"),
                     dict(text="Bilet aldım.", action_frame="reported")]:
            data.setdefault("direction", "Biletleri göster.")
            _, _, events, _ = play(data)
            self.assertFalse(any(e.get("action") == "show" for e in events), data)

    def test_return_to_resting_place_then_change_hands(self):
        rows, notes, events, _ = play(
            "Anahtarı soldaki cam masaya bıraktım.", walk(),
            dict(name="Can", text="Anahtarı masadan aldım."),
            dict(name="Can", text="Anahtarı Deniz'e verdim."), "Anahtarı cebime koydum.")
        put, take, hand, pocket = [e for e in events if e.get("prop")]
        self.assertEqual(put["pan"], [-.32, -.32])
        self.assertEqual(take["pan"], [-.32, rows[2]["_seat"]])
        self.assertEqual(take["material"], "glass")
        self.assertEqual(hand["pan"], [take["pan"][1], pocket["pan"][0]])
        self.assertEqual([n["holder"] for n in notes], [None, "Can", "Deniz", "Deniz"])
        self.assertIn("Masa · Cam", "".join(radio_quality.prop_clips(events)))

    def test_surface_is_local_and_the_recordings_differ(self):
        signals = []
        for phrase, material in (("tahta masaya", "wood"), ("cam masaya", "glass"),
                                 ("mermer tezgâha", "stone")):
            _, _, events, mix = play("Anahtarı "+phrase+" koydum.")
            event, = events
            self.assertEqual(event["material"], material)
            start = round(event["start_ms"]*24)
            signals.append(mix[start:start+4800])
            self.assertTrue(np.isfinite(mix).all())
        for i, signal in enumerate(signals):
            for other in signals[:i]:
                self.assertGreater(np.linalg.norm(signal-other), .08)
        _, notes, _, _ = play("Anahtarı cam masaya koydum.", "Kitabı masaya bıraktım.",
                              "Fincanı sehpaya koydum.", dict(scene=2, text="Kitabı masaya bıraktım."))
        self.assertEqual([n.get("material") for n in notes], ["glass", "glass", None, None])

    def test_pocket_tracks_only_the_carrier_and_stops_after_removal(self):
        _, notes, events, _ = play("Anahtarı elime alıp cebime koydum.", walk("Can"),
                                  walk(), walk(), "Anahtarı cebimden çıkardım.", walk())
        rings = [e for e in events if e.get("action") == "walk"]
        ring, = rings
        self.assertEqual((ring["actor"], ring["line"]), ("Deniz", 3))
        step = next(e for e in events if e["line"] == 3 and e["cue"] == "steps_wood")
        self.assertTrue(step["start_ms"] < ring["start_ms"] < ring["end_ms"] < step["end_ms"])
        self.assertEqual([n["action"] for n in notes], ["take", "pocket", "walk", "unpack"])

    def test_offstage_held_skipped_and_old_recordings(self):
        for action in ("Anahtarı cebime koymadım.", "Anahtarı cebime koydum mu?",
                       "Anahtarı cebine koy.", "Anahtarı aldım.", "Anahtarı cam masaya koydum.",
                       dict(text="Anahtarı cebime koydum.", action_frame="reported")):
            self.assertNotIn("walk", [n["action"] for n in play(action, walk())[1]])
        for opts in (dict(plan={"effects":[dict(line=2,cue="keyring",distance="skip",start=0,end=12)]}),
                     dict(spatial=False)):
            self.assertNotIn("walk", [n["action"] for n in play("Anahtarı cebime koydum.", walk(), **opts)[1]])
        self.assertNotIn("walk", [n["action"] for n in play("Anahtarı cebime koydum.",walk(scene=2))[1]])

    def test_stage_directions_only_on_safe_performances(self):
        _, _, events, _ = play(dict(text="Bekle biraz.",direction="Anahtarı sağdaki taş sehpaya bırak."),
                               dict(name="Ece", text="Gidelim mi?",direction="Anahtarı sehpadan al."))
        put, take = events
        self.assertEqual((put["material"],take["pan"][0]), ("stone",.32))
        for extra in (dict(boundary="tahmini"),dict(mode="inner"),dict(space="telephone"),
                      dict(action_frame="reported"),dict(_overlap=True)):
            self.assertFalse(play(dict(text="İyi.",direction="Anahtarı cebine koy.",**extra))[1])

    def test_no_double_effect_and_missing_sample_keeps_playable_audio(self):
        _, _, events, _ = play(dict(text="Anahtarı cam masaya bıraktım.",direction="Anahtarı cebine koy."))
        self.assertEqual([e["action"] for e in events], ["set"])
        with patch.object(radio_foley, "read_sample", side_effect=OSError):
            _, decisions, _, _ = play("Anahtarı cam masaya bıraktım.")
            self.assertEqual(decisions[0]["status"], "unavailable")

    def test_joint_stage_uses_only_measured_boundaries_and_one_take(self):
        import scene_rehearsal
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene_rehearsal.prepare("yedek-anahtar")
        take, = scenes[0]["lines"]
        self.assertEqual(len(take["turns"]), 6)
        self.assertEqual(script["theme"], "komedi")
        self.assertEqual(take["turns"][-1]["listener_beat"], "withhold")
        lines = script["scenes"][0]["lines"]
        inputs = [dict(name=l["character"], text=l["text"],direction=l["direction"]) for l in lines]
        _, notes, _, _ = play(*inputs)
        self.assertEqual([n["action"] for n in notes], ["set","take","pocket"])
        self.assertEqual(notes[0]["pan"][1],notes[1]["pan"][0])
        self.assertEqual(notes[2]["holder"],"Kerem")
