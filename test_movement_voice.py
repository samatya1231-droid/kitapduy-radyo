"""Actor direction, delivery, identity protection and dry-voice safety. No API calls."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_alignment
import radio_breath
import radio_identity
import radio_physical as body
import radio_quality
import scene_rehearsal
from radio_score import SR
from test_address import record
from test_effort import stage
from test_knowledge import line
from test_physical import marks


def plan(*scenes):
    script = stage(*scenes)
    script["movement_voice_style"] = body.MOVEMENT_VOICE_STYLE
    body.prepare(script)
    return script


def speech(text="Bir ucundan tut. Sonra beraber indiririz.", note="Ağır sandığı kaldırırken konuş.", **kw):
    return line("A", text, direction=note, **kw)


class MovingActors(TestCase):
    def test_own_local_direction_including_consonant_softening(self):
        for note, kind in [
            ("Ağır sandığı kaldırırken konuş.", "lifting"),
            ("İki elinle koliyi taşırken konuş.", "carrying"),
            ("Ağırlığı hissederek konuş. Bavulu ona uzat.", "setting_down"),
            ("Ağır bavulu Can'a uzat.", "setting_down"),
            ("Yükü indirirken biraz yavaşla.", "setting_down"),
            ("Ağır valizi bırakınca rahatla.", "setting_down"),
            ("Yokuşu tırmanırken sor.", "climbing"),
            ("Merdivenleri çıkarken konuş.", "climbing"),
            ("Yürürken yanıt ver.", "walking"),
        ]:
            with self.subTest(note=note):
                s = plan([speech(note=note)])
                t, = record(s)
                self.assertEqual(t["physical_beat"]["kind"], kind)
                self.assertTrue(t["_effort"] and t["_expressive"])
                self.assertTrue(radio_identity.protected(t))
                self.assertLessEqual(len(t["direction"]), 250)
                self.assertIn("Ses rengini koru", t["direction"])
                self.assertIn(body.performance(t["physical_beat"]).onset, t["direction"])

    def test_relief_at_handoff_and_last_minute_projection(self):
        s = plan([speech(note="Yükü devredince rahatla.", emotion="relief"), line("A", "İyi.")])
        self.assertEqual(marks(s), ["onset", "recovery"])
        s["scenes"][0]["lines"][0]["projection"] = {"kind": "call"}
        body.freeze(s, pilot.recording_scenes(s, "single"))
        self.assertEqual(marks(s), [None, None])

    def test_named_partner_performs_the_action(self):
        s = plan([speech(note="Can ağır sandığı kaldırırken yanıt ver."), line("B", "Tamam.")])
        self.assertEqual(marks(s), [None, None])
        self.assertEqual(marks(plan([speech(note="Can yükü indirirken konuş.")])), [None])

    def test_three_phases_and_release_only_after_setting_down(self):
        s = plan([speech(note="Sandığı kaldır.", physical_state="lifting"),
                  line("B", "Bendeyim."), speech(note="Adımını dikkatle at.", physical_state="carrying"),
                  speech(note="Yere indir.", physical_state="setting_down"),
                  line("B", "Buraya mı?"), line("A", "Tam buraya.")])
        self.assertEqual(marks(s), ["onset", None, "onset", "onset", None, "recovery"])
        turns = record(s)
        self.assertEqual(turns[-1]["physical_beat"]["source"], 4)
        self.assertIn("Omuzların rahatladı", turns[-1]["direction"])
        self.assertFalse(any(turns[i].get("_effort") for i in (1, 4)))

    def test_a_pause_alone_does_not_drop_the_load_or_stop_the_climb(self):
        for kind in ("lifting", "carrying", "climbing", "walking"):
            t = speech(note="Söyle.", physical_state=kind)
            self.assertEqual(marks(plan([t, line("B", "Evet."), line("A", "Geliyorum.")])),
                             ["onset", None, None])
        for note in ("Yürürken konuş.", "Merdivenleri çıkarken konuş."):
            s = plan([speech(note=note), line("B", "Bekle."), line("A", "Ne var?", direction="Durup sor.")])
            self.assertEqual(marks(s), ["onset", None, "recovery"])

    def test_duplicate_notes_do_not_repeat_the_first_exertion(self):
        s = plan([speech(), line("B", "Biraz daha."), speech("Tamam."), speech("Geldi.")])
        self.assertEqual(marks(s), ["onset", None, None, None])
        for t in record(s)[2:]:
            self.assertNotIn("kaldırırken", t["direction"].lower())

    def test_distance_scene_and_other_actor_reset_recovery(self):
        for middle in (line("B", "Bekle.", pause_ms=1000), line("N", "Bir hafta geçti."),
                       line("B", "Bir " * 31), line("B", "Anlattı.", action_frame="reported")):
            s = plan([speech(note="Yükü yere indir."), middle, line("A", "Hazır.")])
            self.assertEqual(marks(s), ["onset", None, None])
        s = plan([speech(note="Yükü yere indir.")], [line("A", "Evet.")])
        self.assertEqual(marks(s), ["onset", None])

    def test_no_inference_from_spoken_text_other_people_or_non_physical_load(self):
        for t in (speech("Ağır bavulu kaldırırken konuş.", note="Sakince sor."),
                  speech(note="Başını kaldırırken konuş."), speech(note="Bardağı kaldırırken konuş."),
                  speech(note="Ağır bavulu görünce başını kaldır.", physical_state="lifting"),
                  speech(note="Ağır sandığı kaldıran adama seslen."),
                  speech(note="Hafif kutuyu tut.", physical_state="carrying"),
                  speech(note="Ağır sandığı kaldırma.", physical_state="lifting"),
                  speech(note="Dün yükü taşırken ne yaptığını hatırla."),
                  speech(note="Koşan kadını izle.", physical_state="climbing"),
                  speech(note="Merdivenleri çıkarken konuş.", physical_state="lifting"),
                  speech(note="Bavulu sanki zorlanarak kaldır.", physical_state="lifting"),
                  speech(note="Sözünü kes.", physical_state="carrying"),
                  speech(note="Ağır sandığı kaldırırken konuş.", projection={"kind":"far"}),
                  speech(action_frame="reported"), speech(perspective="inner"), speech(pause_ms=-20),
                  speech(space="telephone"), speech(physical_state="steady"), speech(undertone="fear"),
                  line("N", "Neler oldu?", physical_state="carrying")):
            with self.subTest(t=t):
                self.assertEqual(marks(plan([t])), [None])

    def test_resume_and_unplayed_hints(self):
        old = stage([speech()])
        self.assertEqual(marks(old), [None])
        s = plan([speech(note="Sesini kıs.", physical_state="setting_down"), line("A", "Hazırım.")])
        body.freeze(s, pilot.recording_scenes(s, "single"))
        self.assertEqual(marks(s), [None, None])

    def test_joint_speech_in_real_production_path_uses_only_actors_style_metadata(self):
        t = scene_rehearsal.turn
        scene = {"cast": {"A": {"name": "Rana", "delivery": "Berrak konuş.", "voice_type": "female"},
                          "B": {"name": "Kaya", "delivery": "Tok konuş.", "voice_type": "male"}},
                 "title": "Taşınma", "scenes": [{"id": "oda", "ambience": "room", "lines": [
                     t("Rana", "Bir ucunu tut. Yavaşça bırakalım.", "Yükü indirirken konuş.", physical_state="setting_down"),
                     t("Kaya", "Oldu mu?", "Cevabı bekle."), t("Rana", "İyi böyle.", "Söyle.")]}]}
        with patch.dict(scene_rehearsal.SCENES, {"prova": lambda: scene}):
            s, groups = scene_rehearsal.prepare("prova")
        turns = groups[0]["lines"][0]["turns"]
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
        parts = model.call_args.args[1]["contents"][0]["parts"]
        self.assertEqual([p["text"] for p in parts], ["Bir ucunu tut. Yavaşça bırakalım.", "Oldu mu?", "İyi böyle."])
        a, b, c = [p["speechMetadata"]["style"] for p in parts]
        self.assertIn("Yük elinden çıkınca", a)
        self.assertNotIn("Yük", b)
        self.assertIn("Omuzların rahatladı", c)
        self.assertTrue(all(len(p) <= 250 for p in (a, b, c)))
        lines = s["scenes"][0]["lines"]
        rows = [dict(scene=1, line=i, name=l["character"], radio_start_ms=i*2000, radio_end_ms=i*2000+1200)
                for i,l in enumerate(lines, 1)]
        body.mark(s, rows, lines)
        clip, = radio_quality.physical_clips(rows, {})
        self.assertIn("Yükü bırakıyor", clip)
        self.assertIn("İkisini sırayla dinle", clip)
        self.assertNotIn("_keep_air", rows[1])


class EffortMix(TestCase):
    def setUp(self):
        self.row = dict(line=1, mode="scene", boundary="tek", start_frame=0, end_frame=3*SR, name="Deniz")
        s = plan([speech()])
        lines = s["scenes"][0]["lines"]
        body.mark(s, [self.row], lines)
        time = np.arange(3*SR)/SR
        v = .2*np.sin(2*np.pi*140*time)
        v[SR:SR+SR//3] *= .001
        self.audio = np.stack([v, .9*v], axis=1)
        radio_alignment.prepare([self.row], lines, v)

    def test_entire_rest_edges_and_stereo_are_untouched(self):
        for kind in body.MOVING_STATES:
            row = deepcopy(self.row)
            row["physical_beat"]["kind"] = kind
            x = self.audio.copy()
            move, = radio_breath.apply(x, [row])
            self.assertEqual(move["movement"], kind)
            self.assertEqual(move["when"], "movement_voice")
            self.assertEqual(move["rest_ms"], 330)
            np.testing.assert_array_equal(self.audio[SR:SR+SR//3], x[SR:SR+SR//3])
            np.testing.assert_array_equal(self.audio[-SR:], x[-SR:])
            np.testing.assert_allclose(x[:,1], .9*x[:,0], atol=1e-12)
            np.testing.assert_array_equal(np.signbit(x), np.signbit(self.audio))
            self.assertGreater(np.max(np.abs(x-self.audio)), .001)
            self.assertLessEqual(np.max(abs(x)), .2*10**(.86/20))

    def test_no_invented_pause_or_effect_on_a_busy_reading(self):
        for props in [dict(_overlap=True), dict(_projected=True), dict(space="telephone"), dict(_effort_cuts=[]),
                      dict(boundary="tahmini"), dict(response="answer"), dict(_clock=[]), dict(acting={"stage":"peak"})]:
            x = self.audio.copy()
            self.assertFalse(radio_breath.apply(x, [{**self.row, **props}]))
            np.testing.assert_array_equal(x, self.audio)
        for v in (np.zeros_like(self.audio), np.full_like(self.audio, .09), self.audio*4.9):
            copy = v.copy()
            self.assertFalse(radio_breath.apply(copy, [self.row]))
            np.testing.assert_array_equal(copy, v)
        one_sided = self.audio.copy()
        one_sided[SR:SR+SR//3, 1] = .15
        self.assertFalse(radio_breath.apply(one_sided, [self.row]))
