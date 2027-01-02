"""Progressive recovery, isolated by scene and speaker. No model or network calls."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_breath
import radio_identity
import radio_quality
import radio_rhythm
import scene_rehearsal
import test_delivery
from test_rhythm import dialogue
from test_movement_voice import plan
from test_knowledge import line
from test_address import record
import radio_physical as body

def active(*scenes):
    s = plan(*scenes)
    s.update(recovery_style=body.RECOVERY_STYLE, posture_style=body.POSTURE_STYLE)
    body.prepare(s)
    return s

def cue(note="Merdivenleri hızla çıktın.", text="Yetiştim!", **fields):
    return line("A", text, direction=note, **fields)



def stages(s):
    return [beat and beat.get("phase", beat["stage"]) for scene in s["scenes"]
            for t in scene["lines"] for beat in [t.get("physical_beat")]]


def running(*extra):
    return active([cue("Koşarak içeri gir."), *extra])


def listen(s):
    lines = s["scenes"][0]["lines"]
    rows = [dict(scene=1, line=i, name=l["character"], radio_start_ms=i*2000, radio_end_ms=i*2000+1200)
            for i, l in enumerate(lines, 1)]
    body.mark(s, rows, lines)
    return list(radio_quality.physical_clips(rows, {}))


class RecoveryTests(TestCase):
    def test_fifth_floor_one_take_actor_only_metadata_and_review(self):
        script, groups = scene_rehearsal.prepare("besinci-kat")
        self.assertEqual(script["recovery_style"], body.RECOVERY_STYLE)
        self.assertEqual(stages(script), ["onset", None, "easing", None, "settled", None])
        take, = groups[0]["lines"]
        self.assertLessEqual(len(take["text"]), 450)
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(take["turns"], pilot_gemini.VOICES)
        model.assert_called_once()
        parts = model.call_args.args[1]["contents"][0]["parts"]
        expected = [l["text"] for l in script["scenes"][0]["lines"]]
        self.assertEqual([p["text"] for p in parts], expected)
        instructions = [p["speechMetadata"]["style"] for p in parts]
        for i, phrase in enumerate(("Tırmanışı yeni", "Soluğun hâlâ", "Soluğun artık")):
            self.assertEqual([j for j, note in enumerate(instructions) if phrase in note], [i*2])
        for i, turn in enumerate(take["turns"]):
            self.assertEqual(bool(turn.get("_effort")), i % 2 == 0)
            self.assertLessEqual(len(turn["direction"]), 250)
            if not i % 2:
                self.assertIn("Ses rengini koru", turn["direction"])
                self.assertTrue(radio_identity.protected(turn))
        clip, = listen(script)
        self.assertEqual(clip.count("data-start"), 3)
        self.assertIn("Tüm aşamaları sırayla dinle", clip)
        self.assertIn("Soluk açılıyor", clip)
        self.assertIn("Doğal ritme dönüş", clip)
        self.assertIn('data-start="9820"', clip)
        self.assertNotIn('data-start="3820"', clip)

    def test_climbing_needs_a_landing_and_can_restart(self):
        s = active([cue("Merdivenleri çıkarken konuş."), line("B", "Bekle."),
                    cue("Merdivenleri çıkmaya devam et.", "Geliyorum."),
                    line("A", "Bir kat daha."), line("B", "Oldu."),
                    cue("Sahanlıkta dur.", "Hazırım."), line("B", "Peki."),
                    line("A", "Hadi gidelim."), cue("Merdivenleri çıkarken konuş.")])
        self.assertEqual(stages(s), ["onset", None, "continuing", None, None, "easing", None, "settled", "onset"])
        self.assertEqual([t["physical_beat"]["source"] for t in record(s) if t.get("_effort")],
                         [1, 1, 1, 1, 9])
        self.assertIn("Kısa soluklarını koru", record(s)[2]["direction"])
        self.assertEqual(listen(s)[0].count("data-start"), 4)
        saved = deepcopy(s)
        body.prepare(s)
        self.assertEqual(s, saved)

    def test_no_premature_release_or_fatigue_from_ordinary_activity(self):
        for note in ("Merdivenleri çıkarken konuş.", "Yürürken konuş.", "Ağır valizi taşırken konuş."):
            s = active([cue(note), line("B", "Peki."), line("A", "Geliyorum."), line("A", "Bekle.")])
            self.assertEqual(stages(s), ["onset", None, None, None])
        self.assertEqual(stages(active([cue("Ağır yükü yere indir.", physical_state="setting_down"),
                                        line("A", "Sağ ol."), line("A", "Tamam.")])),
                         ["onset", "recovery", None])

    def test_repeated_note_does_not_restart_the_rush(self):
        s = active([cue(), cue(), cue(), cue()])
        self.assertEqual(stages(s), ["onset", "easing", "settled", None])
        for t in record(s)[1:]:
            self.assertNotIn("Merdivenleri hızla", t["direction"])
            self.assertNotIn("Tırmanışı yeni", t["direction"])
        self.assertEqual(stages(active([cue("Yokuşu koşarak çıktın."), line("A", "Dur.")])),
                         ["onset", "easing"])

    def test_two_actors_have_independent_clocks(self):
        s = running(line("C", "Buradayım.", physical_state="winded"), line("B", "Peki."),
                    line("A", "Gidelim."), line("C", "Hazırım."), line("A", "Dur."),
                    line("B", "Niye?"), line("C", "Bekle."))
        self.assertEqual(stages(s), ["onset", "onset", None, "easing", "easing", "settled", None, "settled"])
        clips = listen(s)
        self.assertEqual([c.count("data-start") for c in clips], [3, 3])
        self.assertIn("Deniz", clips[0])
        self.assertNotIn("Ada", clips[0])
        self.assertIn("Ada", clips[1])
        self.assertEqual([t["physical_beat"]["source"] for t in record(s) if t.get("_effort")],
                         [1, 2, 1, 2, 1, 2])

    def test_elapsed_speech_and_authored_pauses_replace_turn_count(self):
        for n, wait, phase in [(2, 300, "easing"), (9, 300, "settled"), (1, 7000, "settled"),
                               (19, 300, None), (1, 12800, None)]:
            with self.subTest(n=n, wait=wait):
                s = running(line("B", "Pencereye " * n, pause_ms=wait), line("A", "Buradayım."))
                self.assertEqual(stages(s), ["onset", None, phase])
        s = running(*[line("B", "Bir.") for _ in range(4)], line("A", "Hazırım."))
        self.assertEqual(stages(s)[-1], "easing")

    def test_steady_time_jump_report_phone_and_conflicts_cancel(self):
        for stop in [line("N", "Gün bitti."), line("B", "Bir saat sonra."), line("B", "Evet.", space="telephone"),
                     line("A", "Evet.", action_frame="reported"), line("A", "İyiyim.", physical_state="steady"),
                     line("A", "Evet.", perspective="inner"), line("A", "İyiyim.", direction="Nefesin düzeldi."),
                     line("A", "Evet.", direction="Soluğun normale döndü."), line("A", "Evet.", pause_ms=-100),
                     line("A", "Dur.", emotion="anger"), line("A", "Evet.", undertone="worry"),
                     line("A", "Evet.", projection={"kind":"far"}), line("A", "Evet.", body_action="laces")]:
            with self.subTest(stop=stop):
                self.assertEqual(stages(running(stop, line("A", "Peki."))), ["onset", None, None])
        s = active([cue(), line("A", "Gel.")], [line("A", "Evet.")])
        self.assertEqual(stages(s), ["onset", "easing", None])

    def test_no_action_from_dialogue_reports_third_parties_or_foley(self):
        for first in (cue("Söyle.", "Merdivenleri hızla çıktın.", before="steps"),
                      cue("Dün merdivenleri hızla çıktın."), cue("Sanki merdivenleri hızla çıktın."),
                      cue("Merdivenleri hızla çıktın mı?"), cue("Merdivenleri hızla çıkan Can'a sor."),
                      cue("Merdivenleri çıkma."), cue("Merdivenleri hızla çıktın.", action_frame="reported"),
                      cue("Hafifçe gülümse."), cue("Merdivenleri hızla çıktın.", physical_state="steady")):
            with self.subTest(first=first):
                self.assertEqual(stages(active([first, line("B", "Peki."), line("A", "Evet.")])), [None]*3)

    def test_unplayed_onset_does_not_generate_a_recovery(self):
        s = running(line("B", "Gel."), line("A", "Tamam."), line("A", "Haklısın."))
        self.assertEqual(stages(s)[-2:], ["easing", "settled"])
        s["scenes"][0]["lines"][0]["direction"] = "Sesini kıs."
        directed = pilot.recording_scenes(s, "single")
        body.freeze(s, directed)
        self.assertEqual(stages(s), [None]*4)
        self.assertFalse(any("Soluğun" in t["direction"] for t in directed[0]["lines"]))

    def test_old_scripts_are_unchanged_and_unknown_stages_rejected(self):
        s = plan([cue("Koşarak içeri gir."), line("A", "Dur."), line("A", "Gel.")])
        self.assertEqual(stages(s), ["onset", "recovery", None])
        s = running(line("A", "Peki."))
        t = s["scenes"][0]["lines"][1]
        self.assertIsNotNone(body.reading(t, s))
        self.assertIsNone(body.reading(t, dict(s, recovery_style=None)))
        for fault in [dict(phase="no"), dict(phase="continuing"), dict(stage="sustain"), dict(kind="waking")]:
            invalid = dict(t, physical_beat=dict(t["physical_beat"], **fault))
            self.assertIsNone(body.reading(invalid, s))

    def test_mix_protects_existing_breath_without_creating_a_sound(self):
        s = running(line("A", "Buradayım."), line("A", "İyiyim."))
        for t in s["scenes"][0]["lines"]:
            audio, row = test_delivery.AirTests.signal()
            before = audio.copy()
            body.mark(s, [row], [t])
            self.assertTrue(row["_keep_air"] and row["_intentional"])
            self.assertEqual(radio_breath.apply(audio, [row]), [])
            np.testing.assert_array_equal(audio, before)

    def test_pause_floor_eases_without_touching_a_syllable(self):
        s = active([cue(), line("A", "Buradayım."), line("A", "Peki.")])
        trims = []
        for t in s["scenes"][0]["lines"]:
            pair = [line("B", "Gel."), dict(t, text="Geldim.")]
            audio, rows, _, meta = dialogue(*(item["text"] for item in pair))
            body.mark(s, rows, pair)
            out, _, gaps = radio_rhythm.arrange(audio, rows, pair, meta, script=s)
            np.testing.assert_array_equal(out[out != 0], audio[audio != 0])
            trims.append(gaps[0].trim)
        self.assertTrue(0 < trims[0] < trims[1] < trims[2])
