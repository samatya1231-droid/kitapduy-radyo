"""Test one dramatic rest from story evidence to the final music clock."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_disclosure as disclosure
import radio_dynamics
import radio_quality
import radio_rhythm
import radio_studio
from radio_rhythm import MS, SR
from test_disclosure import TOPIC, booth, mix, passage, sample


def scene(gap=310, count=2, **options):
    lines = passage()[:count]
    lines[0]["direction"] = "Ağır bir gerçeği itiraf et."
    return sample(lines, gap, admission_pause_style=disclosure.PAUSE_STYLE, **options)


def bus_case(gap=470):
    data = scene(gap)
    mix(data)
    rows = data[2]
    lead = 1350*MS
    a, b = (lead + edge for edge in rows[1]["_admission_window"])
    n = lead + rows[-1]["end_frame"]
    voice = np.full(n, .08, np.float32)
    voice[a:b] = 0
    duck, _ = radio_studio.speech_duck_envelope(voice, rows, lead_s=1.35, sr=SR)
    return np.ones((n, 2), np.float32), rows, lead, duck, a, b


class AdmissionPauseTests(unittest.TestCase):
    def test_one_actor_specific_pause_then_ordinary_reflection(self):
        for trait, duration in (("kolay irkilir", 620), ("soğukkanlı", 675), ("temkinli", 765)):
            data = scene(gap=470, count=4)
            script, lines, rows, *_ = data
            script["cast"]["B"]["speech"]["surprise"] = trait
            self.assertTrue(disclosure.grave(script, lines[1]))
            self.assertFalse(disclosure.grave(script, lines[3]))
            takes = booth(script)
            self.assertEqual([t["text"] for t in takes], [t["text"] for t in lines])
            self.assertEqual([t["direction"].count("Sözün ağırlığını hisset.") for t in takes], [0, 1, 0, 0])
            self.assertLessEqual(len(takes[1]["direction"]), 250)
            gaps = mix(data)
            self.assertEqual([g.line for g in gaps].count(2), 1)
            self.assertEqual(rows[1]["pace_turn"]["final_ms"], duration)
            self.assertNotIn("_admission_window", rows[3])
            event, = [e for e in radio_rhythm.events(gaps, 1350) if e["when"] == "dramatic_pause"]
            self.assertEqual(event["end_ms"]-event["start_ms"], duration)
            self.assertEqual(event["added_ms"], duration-470)

    def test_short_and_existing_pauses_are_not_stacked(self):
        for recorded, final in [(160, 510), (310, 660), (820, 820)]:
            data = scene(recorded)
            gaps = mix(data)
            info = data[2][1]["pace_turn"]
            self.assertEqual((info["recorded_ms"], info["final_ms"]), (recorded, final))
            self.assertEqual(len(gaps), int(final != recorded))
            self.assertLessEqual(final-recorded, 350)

    def test_no_extra_dramatic_beat_on_legacy_or_ordinary_admission(self):
        for style, cue in [(None, "Ağır bir gerçeği itiraf et."), (disclosure.PAUSE_STYLE, "İtiraf et.")]:
            lines = passage()[:2]
            lines[0]["direction"] = cue
            data = sample(lines, admission_pause_style=style)
            self.assertNotIn("Sözün ağırlığını", booth(data[0])[1]["direction"])
            gap, = mix(data)
            self.assertEqual(gap.response, "pace_admission")
            self.assertEqual(data[2][1]["pace_turn"]["final_ms"], 490)
            self.assertNotIn("_admission_window", data[2][1])

    def test_no_inference_from_spoken_words_known_information_or_blocked_scene(self):
        for state in ("known", "suspects"):
            data = scene(knowledge_start=[{"name": "B", "topic": TOPIC, "state": state}])
            self.assertFalse(disclosure.grave(data[0], data[1][1]))
        for i, change in ((0, {"text": "Ağır bir gerçeği itiraf et.", "direction": "Ona bak."}),
                          (0, {"direction": "Ağır bir gerçeği itiraf et gibi yap."}),
                          (0, {"action_frame": "reported"}), (0, {"after": "knock"}),
                          (1, {"direction": "Hemen cevap ver."}), (1, {"text": "Bunu biliyordum."}),
                          (1, {"music_cue": "theme_enter"}), (1, {"perspective": "inner"}),
                          (1, {"direction": "Sözünü kes."})):
            with self.subTest(change=change):
                lines = passage()[:2]
                lines[0]["direction"] = "Ağır bir gerçeği itiraf et."
                lines[i].update(change)
                data = sample(lines, admission_pause_style=disclosure.PAUSE_STYLE)
                self.assertFalse(disclosure.grave(data[0], lines[1]))

    def test_uncertain_audio_and_a_performed_hesitation_protect_voice_and_music(self):
        for case in ("left", "right", "word", "unknown", "overlap", "hesitation", "no_pulse"):
            with self.subTest(case=case):
                data = scene()
                _, _, rows, audio, _ = data
                if case in ("left", "right"):
                    audio[SR-100:SR+100, int(case == "right")] = .03
                elif case == "word":
                    rows[0]["_word_frames"] = [[0, SR-1]]
                elif case == "unknown":
                    rows[1].update(group=rows[0]["group"], boundary="tahmini")
                elif case == "overlap":
                    rows[1]["_overlap"] = True
                elif case == "hesitation":
                    audio[SR+350*MS:SR+680*MS] = 0
                elif case == "no_pulse":
                    audio[:SR//2] = .04
                    audio[SR+160*MS:] = .04
                self.assertFalse(mix(data))
                self.assertNotIn("_admission_window", rows[1])

    def test_earlier_edits_move_the_music_to_the_actual_pause(self):
        lines = passage()[:2] + passage()[:2]
        lines[2]["direction"] = "Ağır bir gerçeği itiraf et."
        for line in lines[2:]:
            line["knowledge"]["topic"] = "mektup"
        data = sample(lines, admission_pause_style=disclosure.PAUSE_STYLE)
        gaps = mix(data)
        self.assertTrue(any(g.line == 2 and g.trim < 0 for g in gaps))
        a, b = data[2][3]["_admission_window"]
        event, = [e for e in radio_rhythm.events(gaps, 0) if e["when"] == "dramatic_pause"]
        self.assertEqual((event["start_ms"], event["end_ms"]), (a//MS, b//MS))

    def test_pause_swell_is_removed_only_on_the_existing_bed(self):
        bed, rows, lead, duck, a, b = bus_case()
        self.assertGreater(np.max(duck[a:b]), .15)
        duck_before = duck.copy()
        bed[a+12*MS:a+95*MS] = 0.
        events = []
        radio_dynamics.after_admission(bed, rows, lead, duck, events)
        np.testing.assert_array_equal(duck_before, duck)
        np.testing.assert_array_equal(bed[a+12*MS:a+95*MS], 0.)
        event, = events
        self.assertEqual(event["cue"], "after_admission")
        self.assertEqual((event["quiet_ms"], event["reply_ms"]), (a//MS, b//MS))
        self.assertEqual(event["dip_db"], -4.5)
        self.assertEqual(rows[1]["pace_turn"]["music_dip_db"], -4.5)
        np.testing.assert_allclose(bed[a+100*MS:b, 0]*duck[a+100*MS:b], 10**(-22.5/20), atol=1e-6)
        np.testing.assert_array_equal(bed[:a-320*MS], 1.)
        np.testing.assert_array_equal(bed[b+660*MS:], 1.)
        np.testing.assert_array_equal(bed[:, 0], bed[:, 1])
        self.assertIn("Fon müziği geri çekildi", next(radio_quality.pace_clips(rows)))
        self.assertIn("İtirafın ardından müziğin geri çekilmesi", next(radio_quality.music_clips(rows, events)))

    def test_music_off_existing_fades_and_explicit_cues_win(self):
        for case in ("silent", "no_bed", "hold", "cut", "sting", "earlier_admission"):
            with self.subTest(case=case):
                bed, rows, lead, duck, a, b = bus_case(gap=820)
                events = []
                if case == "silent":
                    rows[0]["music_mode"] = "none"
                if case == "no_bed":
                    bed[:] = 0
                if case == "hold":
                    rows[0]["_holds"] = ("stillness", a-lead, b-lead)
                if case == "cut":
                    rows[1]["music_cue"] = "cut_to_silence"
                if case in ("sting", "earlier_admission"):
                    events.append({"when": "music", "cue": "admission" if case == "earlier_admission" else "sting_reveal",
                                   "start_ms": a//MS-1000, "end_ms": b//MS})
                before = bed.copy()
                original = deepcopy(events)
                radio_dynamics.after_admission(bed, rows, lead, duck, events)
                np.testing.assert_array_equal(before, bed)
                self.assertEqual(events, original)
                self.assertNotIn("music_dip_db", rows[1]["pace_turn"])

    def test_new_production_and_resume_reuse_two_approved_lines(self):
        script, lines, *_ = scene()
        draft = {"title": "Sır", "cast": script["cast"], "scenes": [{"id": "oda", "ambience": "room", "lines": lines}]}
        for line in lines:
            line.pop("insight", None)
            line.pop("pace_turn", None)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"stories").mkdir()
            (root/"stories"/"sir.txt").write_text("O sayfayı ben kopardım. Bunu bilmiyordum.", "utf8")
            args = ("sir.txt", 2, False, root/"state", root/"out")
            with (patch.object(pilot, "ROOT", root),
                  patch.dict(pilot.os.environ, {"PILOT_TTS_MODEL": "single", "PILOT_TWO_STAGE": "0"}),
                  patch.object(pilot_gemini, "request_json", return_value=draft) as writer,
                  patch.object(pilot, "speak", return_value=b"12") as tts,
                  patch.object(pilot, "verify"), patch.object(pilot, "render")):
                pilot.run(*args)
                pilot.run(*args, resume=True)
            built = json.loads((root/"out"/"senaryo.json").read_text("utf8"))
        self.assertEqual(writer.call_count, 1)
        self.assertIn("Ağır bir gerçeği itiraf et.", writer.call_args.args[1])
        self.assertEqual(tts.call_count, 2)
        self.assertIn("Sözün ağırlığını hisset.", tts.call_args.args[1])
        self.assertTrue(disclosure.grave(built, built["scenes"][0]["lines"][1]))
        self.assertEqual(built["reaction_bed_style"], pilot.radio_listener.REACTION_STYLE)
