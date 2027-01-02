"""Physical acting and the matching seat, footfalls and breath on the dry clock."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot_gemini
import radio_alignment
import radio_breath
import radio_foley
import radio_gesture
import radio_interaction
import scene_rehearsal
from radio_studio import SR, find_speech_valleys
from test_interaction import effects
from test_radio_actions import setup
from test_movement_voice import plan, speech
from test_knowledge import line
from test_address import record
import radio_physical as p
import radio_distance as d


def build(*lines):
    s = plan(list(lines))
    s.update(posture_style=p.POSTURE_STYLE, distance_style=d.STYLE, movement_style=d.MOVEMENT_STYLE,
             walking_style=d.WALKING_STYLE, spatial_style=d.SPATIAL_STYLE, blocking_style=d.BLOCKING_STYLE,
             facing_style=d.FACING_STYLE, interaction_style=p.INTERACTION_STYLE, gesture_style=p.GESTURE_STYLE)
    s["scenes"][0]["space"] = "wood_room"
    p.prepare(s)
    d.prepare(s)
    return s


ROUTE = "Sandalyeden kalkıp kapıya hızla yürü."


def take(note=ROUTE, text="Bir dakika bekle. Hemen gidip bakacağım.", *, gap=True, air=False,
         duration=4, at=1.3, **override):
    s = build(speech(text, note), line("B", "Peki."))
    lines = s["scenes"][0]["lines"]
    rows, _, signal = setup([l["text"] for l in lines], seconds=duration, space="wood_room",
                            boundary="tek", ambience="room")
    for r, l in zip(rows, lines):
        r.update(name=l["character"], mode="scene", action_frame="present")
    signal[:] = .10*np.sin(np.arange(len(signal))*(2*np.pi*200/SR))
    left = round(SR*at)
    if gap:
        signal[left:left+SR//2] = 0
    if air:
        n = SR//5
        noise = np.random.default_rng(27).normal(size=n)
        freq = np.fft.rfftfreq(n, 1/SR)
        intake = np.fft.irfft(np.fft.rfft(noise)*((freq > 1000) & (freq < 3200)))
        signal[left+SR//10:left+SR//10+n] = intake*.0035/np.std(intake)
    rows[0].update(override)
    p.mark(s, rows, lines)
    radio_alignment.prepare(rows, lines, signal)
    radio_interaction.prepare(s, rows, lines, {}, set())
    radio_breath.plan_posture(rows, lines, signal)
    d.stage(s, rows, signal, find_speech_valleys, set())
    radio_foley.sync_walks(rows, "prova")
    return s, rows, signal


class PhysicalDirection(TestCase):
    def test_joint_take_exports_actor_notes_separately_from_dialogue(self):
        t = scene_rehearsal.turn
        scene = {"cast": {"A": {"name": "Ela", "delivery": "Berrak konuş.", "voice_type": "female"},
                          "B": {"name": "Ali", "delivery": "Tok konuş.", "voice_type": "male"}},
                 "title": "Pencere", "scenes": [{"id": "oda", "ambience": "room", "lines": [
                     t("Ela", "Bana bir dakika ver. Hemen gelirim.", "Sandalyeden kalk."),
                     t("Ali", "Ne oldu?", "Cevabı bekle."),
                     t("Ela", "Neyse. Sonra giderim.", "Sandalyeye geri otur.")]}]}
        with patch.dict(scene_rehearsal.SCENES, {"prova": lambda: scene}):
            script, groups = scene_rehearsal.prepare("prova")
        turns = groups[0]["lines"][0]["turns"]
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
        parts = model.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual(script["posture_style"], p.POSTURE_STYLE)
        self.assertEqual([part["text"] for part in parts],
                         ["Bana bir dakika ver. Hemen gelirim.", "Ne oldu?", "Neyse. Sonra giderim."])
        first, other, last = (part["speechMetadata"]["style"] for part in parts)
        self.assertIn("Kalkarken", first)
        self.assertNotIn("Kalkarken", other)
        self.assertNotIn("Oturunca", other)
        self.assertIn("Oturunca", last)

    def test_cast_local_direction_without_rewriting_or_repeating(self):
        s = build(speech(note="Sandalyeden kalkıp hızla yürü."), line("B", "Peki."), speech(note="Ayağa kalk."),
                  speech(note="Sandalyeye geri otur."), speech(note="Yeniden otur."), speech(note="Ayağa kalk."))
        turns = record(s)
        self.assertEqual([(l.get("physical_beat") or {}).get("shape") for l in turns],
                         ["rise_brisk", None, None, "sit", None, "rise"])
        self.assertIn("Kalkışta", turns[0]["direction"])
        self.assertIn("Hızlı adımda", turns[0]["direction"])
        away = record(build(speech(note=ROUTE), line("B", "Peki.")))[0]
        self.assertIn("son sözü", away["direction"])
        self.assertIn("omuzların", turns[3]["direction"])
        self.assertNotIn("Ayağa kalk", turns[2]["direction"])
        self.assertNotIn("Yeniden otur", turns[4]["direction"])
        for i in (0, 3, 5):
            self.assertIn("Ses rengini koru", turns[i]["direction"])
            self.assertLessEqual(len(turns[i]["direction"]), 250)
            self.assertEqual(turns[i]["text"], s["scenes"][0]["lines"][i]["text"])
            self.assertTrue(turns[i]["_effort"])

    def test_short_and_normal_speech(self):
        for note in ["Ayağa kalk.", "Yeniden otur.", "Kapıya hızlı adımlarla yürü.", ROUTE]:
            with self.subTest(note=note):
                t, = record(build(speech("Bekle!", note)))
                self.assertIn("sözü bölme", t["direction"])
        self.assertEqual(record(build(speech(note="Yürürken konuş.")))[0]["physical_beat"]["kind"], "walking")
        self.assertEqual(record(build(speech(note="Hızla yürürken konuş.")))[0]["physical_beat"]["shape"], "brisk")

    def test_context_priority(self):
        for note in ("Ayağa kalkma.", "Sandalyeden kalkıp konuşma.", "Can ayağa kalkarken bak.",
                     "Dün sandalyeye otururken ne hissettiğini anlat.", "Sanki hızla yürü.",
                     "Sandalyeden kalk ve sandalyeye otur.", "Ayağa kalk diye emret.", "Yalın konuş."):
            with self.subTest(note=note):
                s = build(speech("Sandalyeden kalk. Hızla yürü.", note), line("B", "Tamam."))
                self.assertNotIn("physical_beat", s["scenes"][0]["lines"][0])
        for fields in [dict(physical_state="steady"), dict(action_frame="reported"), dict(pause_ms=-120),
                       dict(movement="next_room"), dict(perspective="inner"), dict(emotion="neutral")]:
            with self.subTest(fields=fields):
                s = build(speech(note="Sandalyeden kalk.", **fields))
                self.assertNotIn("physical_beat", s["scenes"][0]["lines"][0])
        t, = record(build(speech(note="Öfkeyle ayağa kalk.", emotion="anger")))
        self.assertEqual(t["physical_beat"]["kind"], "rising_angry")

    def test_legacy_and_unperformed(self):
        s = plan([speech(note="Ayağa kalk.")])
        self.assertNotIn("physical_beat", s["scenes"][0]["lines"][0])
        s = build(speech(note="Ayağa kalk."))
        p.freeze(s, [{"lines": [{}]}])
        self.assertNotIn("physical_beat", s["scenes"][0]["lines"][0])


class PhysicalStudio(TestCase):
    def test_real_gap_and_footfalls(self):
        s, rows, signal = take()
        row = rows[0]
        rest = row["_posture_rest"]
        self.assertEqual(rest["left"], round(1.3*SR))
        self.assertEqual(row["_interaction"]["rise_at"], rest["left"])
        self.assertGreater(row["motion"]["contacts"][0], rest["left"])
        _, fx = effects((rows, signal))
        chair = next(e for e in fx if e.get("cue", "").startswith("chair_"))
        self.assertAlmostEqual(chair["start_ms"], 1300, delta=30)
        self.assertLess(chair["end_ms"], rest["right"]*1000/SR)
        self.assertLess(chair["end_ms"], row["motion"]["contacts"][0]*1000/SR)
        src = np.column_stack([signal, signal])
        result = src.copy()
        event, = radio_breath.apply(result, rows)
        self.assertEqual((event["movement"], event["rest_ms"], event["breath_ms"]), ("rise_brisk", 500, 0))
        self.assertTrue(row["_keep_air"])
        self.assertLess(np.max(abs(result-src)), .01)
        self.assertGreater(np.max(abs(result-src)), .003)
        np.testing.assert_array_equal(result[rest["left"]:rest["right"]], 0.)
        np.testing.assert_array_equal(result[3*SR:], src[3*SR:])

    def test_sit_releases_only_on_the_measured_break(self):
        s, rows, signal = take("Sandalyeye geri otur.")
        radio_gesture.plan(s, rows, s["scenes"][0]["lines"], signal, find_speech_valleys, {}, set())
        r = rows[0]
        self.assertEqual(r["_gesture"]["gesture"], "sit")
        self.assertEqual(r["_details"][0][1], r["_posture_rest"]["left"] + round(.025*SR))
        stereo = np.column_stack([signal, signal])
        ev, = radio_breath.apply(stereo, rows)
        self.assertLess(ev["resume_db"], 0.)
        self.assertLess(np.max(abs(stereo[2*SR:2*SR+300])), .095)
        np.testing.assert_array_equal(stereo[3*SR:, 0], signal[3*SR:])

    def test_chair_and_door_do_not_compete_for_the_same_gap(self):
        route = ROUTE + " Dış kapıyı aç."
        _, rows, signal = take(route)
        feet = rows[0]["motion"]["contacts"]
        _, fx = effects((rows, signal))
        chair, door = (next(e for e in fx if e["cue"] == cue) for cue in ("chair_push", "open"))
        self.assertLess(chair["end_ms"], feet[0]*1000/SR)
        self.assertGreater(door["start_ms"], feet[-1]*1000/SR)
        _, late, _ = take(route, at=2.1)
        self.assertNotIn("rise_at", late[0]["_interaction"])
        self.assertNotIn("_posture_rest", late[0])

    def test_repeated_walking_note_does_not_restart_the_breath(self):
        note = "Hızla yürürken konuş."
        a, b = record(build(speech(note=note), speech(note=note)))
        self.assertIn("soluğun", a["direction"])
        self.assertNotIn("physical_beat", b)
        self.assertNotIn("yürürken", b["direction"])

    def test_wrong_word_or_multiple_candidate_gaps_are_left_alone(self):
        s, rows, signal = take("Ayağa kalk.")
        lines = s["scenes"][0]["lines"]
        row = rows[0]
        self.assertIn("_posture_rest", row)
        row["_clock"] = [(x, y, a+SR, b+SR, "word") for x, y, a, b, _ in row["_clock"]]
        radio_breath.plan_posture(rows, lines, signal)
        self.assertNotIn("_posture_rest", row)
        row.pop("_clock")
        signal[2*SR:2*SR+SR//4] = 0
        radio_breath.plan_posture(rows, lines, signal)
        self.assertNotIn("_posture_rest", row)

    def test_breath_requires_two_channels_and_recorded_air(self):
        for same, ms in ((True, 200), (False, 0)):
            _, rows, signal = take("Hızla yürü.", air=True)
            stereo = np.column_stack([signal, signal])
            where = slice(round(1.4*SR), round(1.6*SR))
            if not same:
                stereo[where, 1] = 0
            event, = radio_breath.apply(stereo, rows)
            self.assertEqual(event["breath_ms"], ms)
            original, final = np.linalg.norm(signal[where]), np.linalg.norm(stereo[where, 0])
            if same:
                self.assertGreater(final, original)
                self.assertLessEqual(final/original, 10**(.9/20))
            else:
                self.assertEqual(final, original)

    def test_no_invented_break_or_ambiguous_speaker(self):
        for args in (dict(gap=False), dict(text="Yarın ben kendim gelip bakacağım"),
                     dict(boundary="tahmini"), dict(_overlap=True), dict(reply_alignment="uncertain"),
                     dict(_attention=True), dict(action_frame="reported"), dict(_disguise=True)):
            with self.subTest(args=args):
                _, rows, signal = take(**args)
                self.assertNotIn("_posture_rest", rows[0])
                stereo = np.column_stack([signal, signal])
                self.assertEqual(radio_breath.apply(stereo, rows), [])
                np.testing.assert_array_equal(stereo[:, 0], signal)

    def test_guard_shared_edge_clipping_and_changed_audio(self):
        s, rows, signal = take()
        r = rows[0]
        r.update(boundary="tahmini", group=1)
        rows[1].update(group=1, _dialogue_pause=True)
        lines = s["scenes"][0]["lines"]
        radio_breath.plan_posture(rows, lines, signal)
        self.assertIn("_posture_rest", r)
        for samples in [(SR, 1.), (round(1.5*SR), .15)]:
            stereo = np.column_stack([signal, signal])
            stereo[samples[0]:samples[0]+100, 1] = samples[1]
            before = stereo.copy()
            self.assertEqual(radio_breath.apply(stereo, rows), [])
            np.testing.assert_array_equal(stereo, before)
        rows[1].pop("_dialogue_pause")
        radio_breath.plan_posture(rows, lines, signal)
        self.assertNotIn("_posture_rest", r)
        self.assertNotIn("rise_at", r["_interaction"])
