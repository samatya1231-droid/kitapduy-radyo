"""Character response to a prop and the information in a spoken question."""
import unittest

import numpy as np
import radio_contact_reply as contact
import radio_delivery
import radio_reaction
import radio_rhythm
import radio_studio
from radio_rhythm import MS


def setup():
    script = dict(contact_reply_style=contact.STYLE, reply_style=radio_reaction.REPLY_STYLE,
                  cast={"A": dict(name="Ela", speech={"surprise": "soğukkanlı"}),
                        "B": dict(name="Can", speech={"surprise": "kolay irkilir"})})
    a = dict(speaker="A", direction="Anahtarı soldaki mermer zemine düşür.", character="Ela",
             text="Al, bundan sonra kapıda kalmazsın.")
    b = dict(speaker="B", direction="Ona dön.", character="Can", text="Yenisini mi yaptırdın sen?")
    prop = dict(actor="Ela", action="drop", status="mixed", settling="bounce", pan=[0, -.32], cue="keys_drop")
    rows = [dict(line=1, scene=1, group=1, name="Ela", mode="scene", boundary="tek", start_frame=0,
                 end_frame=2000*MS, space="wood_room", _props={840*MS: prop}),
            dict(line=2, scene=1, group=2, name="Can", mode="scene", boundary="tek", start_frame=2180*MS,
                 end_frame=4000*MS, space="wood_room")]
    audio = np.zeros((4200*MS, 2), np.float32)
    for start, end in [(150, 800), (1020, 1900), (2250, 3800)]:
        audio[start*MS:end*MS] = .07*np.sin(np.arange((end-start)*MS)*.07)[:, None]
    return script, [a, b], rows, audio


def direction(script, line, previous=None):
    return radio_delivery.stable(line, line, script, None, previous, pair=bool(previous), members={"A", "B"})


def apply(script, lines, rows, audio, *, propose=False):
    return contact.direct(script, rows, lines, audio, [], radio_studio.find_speech_valleys, propose=propose)


class ContactTests(unittest.TestCase):
    def test_different_actors_keep_words_and_identity(self):
        s, (a, b), _, _ = setup()
        for turn, prev, note in [(a, None, "sakin sürdür"), (b, a, "İlk sözde şaşır")]:
            out = direction(s, turn, prev)
            self.assertEqual(out["text"], turn["text"])
            self.assertIn(note, out["direction"])
            self.assertIn("Ses rengini koru", out["direction"])
            self.assertLessEqual(len(out["direction"]), 250)
            self.assertNotIn(note, direction(dict(s, contact_reply_style=None), turn, prev)["direction"])
        self.assertIsNone(contact.instruction(s, b, a, {"A", "B", "C"}))
        self.assertIsNone(contact.instruction(s, b, dict(a, pause_ms=900), {"A", "B"}))

    def test_accidents_only(self):
        s, (a, b), _, _ = setup()
        for change in (dict(direction="Anahtarı düşürme."), dict(direction="Anahtarı halıya düşür."),
                       dict(direction="Anahtarı masaya bırak."), dict(direction="Anahtarı bilerek düşür."),
                       dict(direction="Anahtarı düşür. Hiç durmadan devam et."), dict(speaker="N"),
                       dict(action_frame="reported"), dict(sound_reaction="none"), dict(projection="call"),
                       dict(perspective="narration"), dict(before="bell"), dict(space="telephone")):
            self.assertFalse(contact.incident(dict(a, **change)), change)
        for text in ("Bozuk para yere düştü mü?", "Anahtarı düşür!", "Dün anahtar düştü.",
                     "“Kitaplar yere saçıldı” dedi.", "Anahtarı az kalsın düşürdüm."):
            self.assertFalse(contact.incident(dict(b, text=text)), text)
        for text in ("Bozuk para yere düştü.", "Anahtarı düşürdüm.", "Kitaplar kaldırıma saçıldı."):
            self.assertTrue(contact.incident(dict(b, text=text)), text)

    def test_focus_new_information_without_new_words(self):
        s, (a, b), _, _ = setup()
        for question, answer, kind in [("Tren ne zaman geliyor?", "Yarın sekizde geliyor.", "time_answer"),
                                       ("Şu an neredesin?", "Ben istasyondayım.", "place_answer"),
                                       ("Çay mı kahve mi?", "Kahve lütfen.", "choice_answer")]:
            ask, reply = dict(a, direction="", text=question), dict(b, text=answer)
            out = direction(s, reply, ask)
            self.assertEqual(out["_reply_shape"], kind)
            self.assertEqual(out["text"], answer)
            self.assertNotIn("_reply_shape", direction(dict(s, contact_reply_style=None), reply, ask))
            self.assertIsNone(radio_reaction.reply_shape(ask, dict(reply, text="Bilmiyorum."), "", focus=True))
            self.assertIsNone(radio_reaction.reply_shape(ask, reply, "Tereddütle.", focus=True))

    def test_uncertain_answers_keep_their_own_reading(self):
        _, (a, b), _, _ = setup()
        for question, answer in [("Nerede?", "Herhalde yoldadır."), ("Nerede?", "İşte, arıyor."),
                                 ("Ne zaman?", "Saatlerce beklemek zorundayız."),
                                 ("Çay mı kahve mi?", "Çay da kahve de olabilir.")]:
            self.assertIsNone(radio_reaction.reply_shape(
                dict(a, text=question), dict(b, text=answer), "", focus=True))

    def test_stretch_only_silence_by_temperament(self):
        s, lines, rows, t = setup()
        gap, = apply(s, lines, rows, t, propose=True)
        self.assertEqual(gap.response, "contact_pause")
        self.assertLess(gap.trim, 0)
        out = radio_rhythm.shorten(t, [gap])
        np.testing.assert_array_equal(out[:800*MS], t[:800*MS])
        np.testing.assert_array_equal(out[1020*MS-gap.trim:], t[1020*MS:])
        s["cast"]["A"]["speech"]["surprise"] = "kolay irkilir"
        startled, = apply(s, lines, rows, t, propose=True)
        self.assertLess(startled.trim, gap.trim)
        self.assertGreaterEqual(startled.trim, -185*MS)

    def test_turn_towards_hit_then_return(self):
        s, lines, rows, t = setup()
        apply(s, lines, rows, t)
        self.assertEqual([r["contact_response"]["role"] for r in rows], ["speaker", "listener"])
        r = rows[1]
        pan, gain = contact.facing(r, np.arange(r["end_frame"]-r["start_frame"]), .15)
        self.assertLess(pan[70*MS], .15)
        self.assertGreater(gain.min(), .9)
        self.assertAlmostEqual(pan[900*MS], .15)
        self.assertAlmostEqual(gain[900*MS], 1.)

    def test_no_room_no_cut(self):
        for case in ("overlap", "stereo", "words", "short", "disabled", "missing", "actor"):
            s, lines, rows, t = setup()
            row = rows[0]
            if case == "overlap":
                row["_overlap"] = True
            elif case == "stereo":
                t[800*MS:1020*MS] = [.03, -.03]
            elif case == "words":
                row["_word_frames"] = [[0, 950*MS], [1030*MS, 1800*MS]]
            elif case == "short":
                t[800*MS:980*MS] = .1
            elif case == "disabled":
                del s["contact_reply_style"]
            elif case == "missing":
                row["_props"][840*MS]["status"] = "skipped"
            else:
                row["_props"][840*MS]["actor"] = "Can"
            self.assertFalse(apply(s, lines, rows, t, propose=True), case)
            apply(s, lines, rows, t)
            self.assertNotIn("contact_response", row)

    def test_listener_only_in_same_room_and_moment(self):
        for change in (dict(scene=2), dict(space="outside"), dict(start_frame=3000*MS), dict(_overlap=True)):
            s, lines, rows, t = setup()
            rows[1].update(change)
            apply(s, lines, rows, t)
            self.assertNotIn("contact_response", rows[1])

    def test_map_previously_edited_silence(self):
        first = radio_rhythm.Gap(1, "contact_pause", 100*MS, 150*MS, -50*MS)
        self.assertEqual(contact._original(300*MS, [first], MS), 250*MS)
        self.assertIsNone(contact._original(190*MS, [first], MS))
        self.assertEqual(contact._original(50*MS, [first], MS), 50*MS)

    def test_real_studio_keeps_cues_and_takes_on_same_clock(self):
        for instruction, expected in [("Anahtarı soldaki mermer zemine düşür.", "keys_drop"),
                                      ("Madeni parayı masaya düşür.", "coin_drop"),
                                      ("İki kitabı kaldırıma düşür.", "volumes"),
                                      ("Anahtarı halıya düşür.", None)]:
            s, lines, rows, base = setup()
            lines[0]["direction"] = instruction
            lines[1]["direction"] = "Doğal konuş."
            s.update(title="Anahtar", scenes=[dict(lines=lines, space="wood_room")],
                     prop_space_style=radio_studio.radio_physical.PROP_STYLE)
            for row, line in zip(rows, lines):
                row.pop("_props", None)
                line.update(pause_ms=180, before="none", after="none", perspective="scene")
                row.update(start_ms=round(row["start_frame"]/MS), end_ms=round(row["end_frame"]/MS),
                           action_frame="present", before="none", after="none", during="none",
                           text=line["text"], speaker=line["speaker"])
            meta = dict(takes=[dict(start=r["start_frame"], end=r["end_frame"]) for r in rows])
            track, staged, clock, gaps, *_ = radio_studio._stage_dialogue(base, rows, lines, meta, s, {}, "kapali")
            self.assertEqual(len(track), len(base)-sum(g.trim for g in gaps))
            self.assertEqual(clock["takes"][1]["start"], staged[1]["start_frame"])
            self.assertEqual(clock["takes"][1]["end"], staged[1]["end_frame"])
            self.assertEqual(staged[1].get("contact_response", {}).get("cue"), expected)
            edits = [g for g in gaps if g.response == "contact_pause"]
            if expected in ("keys_drop", "coin_drop"):
                self.assertEqual(len(edits), 1)
                self.assertAlmostEqual(staged[0]["contact_response"]["pause_ms"], 315, delta=2)
            elif not expected:
                self.assertNotIn("contact_response", staged[0])
                self.assertFalse(edits)

    def test_full_actor_directions_before_synthesis(self):
        import pilot
        import scene_rehearsal
        s, _ = scene_rehearsal.prepare("yedek-anahtar")
        lines = s["scenes"][0]["lines"]
        lines[0]["direction"] = "Anahtarı soldaki mermer zemine düşür."
        lines[1]["direction"] = "Anahtarı zeminden al."
        lines[2].update(direction="Gündelik konuş.", text="Tren ne zaman geliyor?")
        lines[3].update(direction="Gündelik konuş.", text="Sabah sekizde geliyor.")
        scene, = pilot.recording_scenes(s, s["recording"]["model"])
        turns = [t for take in scene["lines"] for t in take.get("turns", [take])]
        self.assertEqual([t["text"] for t in lines], [t["text"] for t in turns])
        self.assertIn("sözün aksasın", turns[0]["direction"])
        self.assertIn("Duraksamasını duy", turns[1]["direction"])
        self.assertEqual(turns[3]["_reply_shape"], "time_answer")
