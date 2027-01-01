"""Regressions for scene-specific detail on the dry studio path."""
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import radio_environment as env
import radio_studio as studio
from radio_score import SR


def scene(*texts, seconds=4, **extra):
    rows, lines = [], []
    voice = np.zeros((seconds+1)*len(texts)*SR, np.float32)
    for i, text in enumerate(texts):
        a = i*(seconds+1)*SR
        b = a+seconds*SR
        rows.append(dict(dict(line=i+1, scene=1, mode="narration", start_frame=a, end_frame=b,
                              action_frame="present", space="wood_room", ambience="room"), **extra))
        lines.append(dict(text=text))
        voice[a:b] = .16*np.sin(np.arange(b-a)*.071)
    return rows, lines, voice


def render(data, cues=(), plan=None):
    rows, lines, voice = data
    mix = np.zeros((len(voice)+2*SR, 2), np.float32)
    events = list(cues)
    actions = env.plan(rows, lines, plan or {}, voice)
    env.mix(mix, voice, rows, SR, events, actions, "Öykü")
    return mix, [e for e in events if e.get("source") == "environment"]


class EnvironmentTests(TestCase):
    def test_multiple_actions_on_a_long_line_do_not_replace_the_door(self):
        data = scene("Kapıyı kapattım. Elimde duvar kâğıdından bir parça kaldı. "
                     "Tam dönerken kolumu tuttu. Taş koridorda sessizce yürüdük. Sonunda oradaydık.",
                     seconds=17, during="door_close")
        door = dict(line=1, when="during", cue="door_close", start_ms=1500, end_ms=1990)
        signal, events = render(data, [door])
        self.assertEqual([e["cue"] for e in events], ["paper_tear", "sleeve", "stone_steps"])
        self.assertEqual(events[-1]["surface"], "stone")
        self.assertTrue(all(a["end_ms"] < b["start_ms"] for a, b in zip(events, events[1:])))
        self.assertFalse(signal[:SR].any() or signal[-SR:].any())
        self.assertTrue(signal.any())
        self.assertTrue(np.isfinite(signal).all())
        self.assertLess(np.abs(signal).max(), .2)

    def test_place_and_material_survive_different_books(self):
        for phrase, room, surface in (("Koridorda ilerledik.", "wood_room", "wood"),
                                      ("Koridordan geçtim.", "stone_corridor", "stone"),
                                      ("Halı kaplı koridorda yürüdüm.", "wood_room", "carpet"),
                                      ("Ahşap koridorda yürüdük.", "stone_corridor", "wood")):
            with self.subTest(phrase=phrase):
                _, events = render(scene(phrase, space=room))
                self.assertEqual([e["surface"] for e in events], [surface])

    def test_silence_memory_negation_and_user_instructions_win(self):
        for text in ["Dün kolumu tuttu.", "Kolumu tuttu mu?", "Mektubu yırtmadı.",
                     "Mektubu yırttı sanıyordum, ama öyle değildi.", "Bileğimi tut!",
                     "Sanki şömine yanıyordu.", "Çay soğuyor."]:
            self.assertFalse(render(scene(text))[1], text)
        for setting in [dict(action_frame="reported"), dict(space="telephone"), dict(_overlap=True),
                        dict(_directed_cues=["during"]), dict(mode="inner"), dict(mode="scene"),
                        dict(music_cue="cut_to_silence"), dict(ambient_state="quiet"), dict(boundary="tahmini")]:
            self.assertFalse(render(scene("Kolumu tuttu. Birlikte döndük.", **setting))[1], setting)
        skipped = {"effects": [dict(line=1, cue="cloth", distance="skip")]}
        self.assertFalse(render(scene("Kolumu tuttu."), plan=skipped)[1])

    def test_an_existing_effect_and_its_tail_take_precedence(self):
        data = scene("Kolumu tuttu. Bekledik.")
        for cue, start, stop in [("cloth", 1050, 1180), ("lock_click", 1000, 4900)]:
            self.assertFalse(render(data, [dict(line=1, when="during", cue=cue, start_ms=start, end_ms=stop)])[1])
        with patch.object(env, "_sample", return_value=None):
            self.assertFalse(render(data)[1])

    def test_real_word_clock_and_announcement_offset(self):
        data = scene("Bileğimi tuttu. Odaya girdik.")
        data[0][0]["_clock"] = [(0, 8, 0, 9000, "word"), (9, 14, SR, 2*SR, "word")]
        mix, events = render(data)
        event, = events
        self.assertEqual((event["timing"], event["word_index"], event["start_ms"]), ("word", 2, 2600))
        self.assertFalse(mix[:round(2.6*SR)].any())

    def test_key_needs_a_real_gap_and_a_following_lock(self):
        data = scene("Geldik.", "Anahtar sende mi?", "Bekle.", mode="scene")
        rows, _, voice = data
        self.assertFalse(render(data)[1])
        rows[2]["during"] = "lock_click"
        _, cues = render(data)
        self.assertEqual([c["cue"] for c in cues], ["key_hand"])
        self.assertLess(cues[0]["end_ms"], 6000)
        voice[4*SR:5*SR] = .06
        self.assertFalse(render(data)[1])
        voice[4*SR:5*SR] = 0
        rows[2]["scene"] = 2
        self.assertFalse(render(data)[1])

    def test_carriage_does_not_follow_a_modern_car_or_duplicate_the_period_pass(self):
        data = scene("Arabaya bindik.", "Biraz bekle.", "Araba durdu.", space="exterior_open", ambience="none")
        rows = data[0]
        rows[0]["_period"] = "modern"
        self.assertFalse(render(data)[1])
        rows[0].update(_period="horse_age", _setting=("carriage", SR, 3*SR))
        _, events = render(data)
        self.assertNotIn("_setting", rows[0])
        self.assertEqual([e["cue"] for e in events], ["carriage"])
        self.assertLessEqual(events[0]["end_ms"], 11000)
        rows[0]["_setting"] = ("carriage", SR, 3*SR)
        with patch.object(env, "_sample", return_value=None):
            self.assertFalse(render(data)[1])
        self.assertIn("_setting", rows[0])

    def test_no_water_under_a_retelling_or_heat_from_a_mention(self):
        self.assertFalse(render(scene("Şelale yanımızda gürlüyordu."))[1])
        self.assertFalse(render(scene("Soba yoktu. Şömine de sönüktü."))[1])
        self.assertFalse(render(scene("Şelale gürlüyordu.", space="exterior_open", action_frame="reported"))[1])
        for text, space, cue in [("Şelale gürlüyordu.", "exterior_open", "water"),
                                 ("Şöminede odunlar çıtırdıyordu.", "wood_room", "fire")]:
            data = scene(text, "Seni dinliyorum.", "Bekle.", space=space)
            data[0][2]["scene"] = 2
            _, events = render(data)
            self.assertEqual([e["cue"] for e in events], [cue])
            self.assertGreater(events[0]["end_ms"], 5200)
            self.assertLessEqual(events[0]["end_ms"], 10000)

    def test_air_is_deterministic_varied_and_protects_quiet_lines(self):
        rows, lines, voice = scene("Beni bekle.", seconds=23)
        def bed(scale):
            out = np.zeros_like(voice)
            env.ambience(out, rows, lines, voice*scale, "Sel")
            return out
        a = bed(1)
        np.testing.assert_array_equal(a, bed(1))
        self.assertGreater(a.std(), 1.6*bed(.15).std())
        self.assertFalse(np.array_equal(a[SR:3*SR], a[9*SR:11*SR]))
        self.assertFalse(a[23*SR:].any())
        for settings in (dict(ambient_state="quiet"), dict(ambience="none"), dict(_window_bed=True),
                         dict(mode="inner"), dict(music_cue="cut_to_silence")):
            test_rows = [dict(rows[0], **settings)]
            out = np.zeros_like(voice)
            env.ambience(out, test_rows, lines, voice, "Sel")
            self.assertFalse(out.any())

    def test_air_keeps_authored_beds_and_station_perspective(self):
        rows, lines, voice = scene("Gel!", ambience="station", space="exterior_open")
        original = voice*.03
        bed = original.copy()
        env.ambience(bed, rows, lines, voice, "Sel", onsite=True)
        np.testing.assert_array_equal(bed, original)
        env.ambience(bed, rows, lines, voice, "Sel")
        self.assertGreater(bed.std(), original.std())
        self.assertLess(bed.std(), 2*original.std())
        self.assertFalse(bed[4*SR:].any())

    def test_boost_never_touches_overlaps_directed_or_distant_cues(self):
        rows, _, voice = scene("Yürüdük.")
        for flags, count in [({}, 1), ({"distance": "far"}, 0), ({"force":"soft"}, 0)]:
            event = dict(line=1, when="during", cue="steps", start_ms=150, end_ms=900, **flags)
            out = np.full((len(voice), 2), .025, np.float32)
            env.mix(out, voice, rows, 0, [event], [], "Ada")
            self.assertEqual(int("detail_gain_db" in event), count)
            self.assertLessEqual(np.max(out), .071)
            self.assertEqual(out[-1, 1], np.float32(.025))
        cues = [dict(line=1, when="during", cue="steps", start_ms=a, end_ms=a+300) for a in (300, 500)]
        out = np.full((len(voice), 2), .025, np.float32)
        env.mix(out, voice, rows, 0, cues, [], "Ada")
        self.assertFalse(any("detail_gain_db" in e for e in cues))

    def test_final_bus_preserves_dialogue_and_lead_in(self):
        rows, lines, voice = scene("Mektubu yırttı. Bekledi.")
        row = rows[0]
        row.update(before="none", after="none", during="none", music_cue="none", name="A",
                   start_ms=0, end_ms=4000, music_mode="none")
        stereo = np.column_stack([voice, voice])
        original = stereo.copy()
        mix, _, events = studio.score(stereo, rows, "kapali", "Sel", 0, voice_mono=voice,
                                      environment=env.plan(rows, lines, {}, voice))
        np.testing.assert_array_equal(stereo, original)
        self.assertEqual(len(mix), len(voice))
        self.assertTrue(any(e.get("cue") == "paper_tear" for e in events))
        self.assertGreater(np.std(mix-stereo), 0.)

    def test_street_needs_current_evidence_and_never_spills_into_next_scene(self):
        for text, expected in [("Dar sokakta bekledim.", True), ("Geçen ay sokakta bekledim.", False),
                               ("Ormanda durdu.", False)]:
            rows, lines, voice = scene(text, "Gel!", ambience="none", space="exterior_open")
            rows[1]["scene"] = 2
            bed = np.zeros_like(voice)
            env.ambience(bed, rows, lines, voice, "Yolculuk")
            self.assertEqual(bool(bed.any()), expected)
            self.assertFalse(bed[4*SR:].any())

    def test_a_landing_is_heard_in_a_gap_only(self):
        data = scene("Faytona bindim.", "Burada iniyoruz.", "Tamam.", space="exterior_open")
        self.assertEqual([e["cue"] for e in render(data)[1]], ["carriage", "dismount"])
        data[0][2]["music_cue"] = "cut_to_silence"
        self.assertEqual([e["cue"] for e in render(data)[1]], ["carriage"])

    def test_leading_touch_can_delay_but_not_extend_steps(self):
        data = scene("Kolumu tuttu. Koridorda yürüdük. Sonra durduk.", seconds=8)
        rows, _, voice = data
        actions = [(rows[0], "sleeve", SR, 2*SR), (rows[0], "boards", SR+6000, 6*SR)]
        mix = np.zeros((len(voice), 2), np.float32)
        events = []
        env.mix(mix, voice, rows, 0, events, actions, "Yolculuk")
        self.assertEqual([e["cue"] for e in events], ["sleeve", "boards"])
        self.assertGreater(events[1]["shift_ms"], 0)
        self.assertLessEqual(events[1]["end_ms"], 6000)

    def test_one_board_and_a_directors_soft_touch(self):
        self.assertEqual(render(scene("Döşeme hafifçe gıcırdadı. Durduk."))[1][0]["cue"], "floor_creak")
        rows, _, voice = scene("Çayı masaya bıraktım.")
        cue = dict(line=1, when="during", cue="glass_set", source="prop", force="gentle",
                   start_ms=300, end_ms=760)
        mix = np.full((len(voice), 2), .014, np.float32)
        env.mix(mix, voice, rows, 0, [cue], [], "Yolculuk")
        self.assertNotIn("detail_gain_db", cue)

    def test_all_audio_assets_decode_at_studio_rate(self):
        for name in [*env.LEVELS, "interior", "outside"]:
            if name.endswith("_steps"):
                continue
            with self.subTest(name=name):
                sample = env._sample(name)
                self.assertIsNotNone(sample)
                self.assertGreater(len(sample), SR//10)
                self.assertLess(np.max(abs(sample)), 1.)
