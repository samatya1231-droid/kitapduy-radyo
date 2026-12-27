"""A quick exchange from the actors' notes through the two recorded word edges."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import pilot
import pilot_mix
import radio_interplay as ip
import radio_quality
import radio_rhythm
import radio_studio
import radio_wordmarks
import scene_rehearsal
from radio_rhythm import MS, SR
from test_interplay import project, record, turn
from test_news_reactions import intake
from test_rhythm import dialogue
from test_turns import tone


def case(first="Oyun bitti.", answer="Hayır, devam ediyor.", cue="Hemen itiraz et.", **opts):
    return project(turn("A", "Ona söyle.", first), turn("B", cue, answer),
                   conversation_style=ip.CONVERSATION_STYLE, interruption_style=ip.INTERRUPTION_STYLE,
                   spontaneous_style=ip.SPONTANEOUS_STYLE, **opts)


def joint():
    data = case()
    lines = data["scenes"][0]["lines"]
    audio, rows, _, meta = dialogue(*(line["text"] for line in lines))
    rows[0]["_word_frames"] = [[0, 220*MS], [340*MS, 700*MS]]
    rows[1]["_word_frames"] = [[300*MS, 470*MS], [490*MS, 710*MS], [760*MS, 940*MS]]
    return data, lines, rows, audio, meta


class QuickActingTests(unittest.TestCase):
    def test_complementary_notes_and_unchanged_words_and_grouping(self):
        for reply, cue, kind in [("Hayır, öyle olmadı.", "Hemen itiraz et.", "protest"),
                                 ("Harika, ben de geliyorum!", "Heyecanla söze atıl.", "eager"),
                                 ("Çabuk, buradan çık!", "Aceleyle uyar.", "hurry")]:
            script = case(answer=reply, cue=cue)
            original = deepcopy(script)
            take, = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
            a, b = take["turns"]
            self.assertEqual(b["_entrance"], kind)
            self.assertIn(ip.YIELD_CUE, a["direction"])
            self.assertIn(ip.CUES[kind], b["direction"])
            self.assertIn(cue, b["direction"])
            self.assertEqual([a["text"], b["text"]], ["Oyun bitti.", reply])
            self.assertLessEqual(max(len(t["direction"]) for t in (a, b)), 250)
            self.assertEqual(script, original)
            self.assertEqual(record(script, "single"), [a, b])

    def test_a_word_alone_or_a_direction_alone_cannot_interrupt(self):
        for script in (case(cue="Sade söyle."), case(answer="Belki gelecektir."),
                       case(cue="Hemen itiraz etmeden bekle."), case(cue="Sözünü kesmeden itiraz et."),
                       case(cue="Fısıldayarak itiraz et."), case(cue="Alayla itiraz et."),
                       case(cue="İtiraz etme."), case("Oyun bitti mi?"), case("Bunu yapma."),
                       case("Seni unutmadım."), case("Orada değilim."), case("Saat on iki."),
                       case("Gelen Ayşe."), case("Tren 18.30'da."), case("Onu tanıyamam."),
                       case("Oyun bitti…"), case("Oyun bitti.", "“Hayır, bu olamaz” dedi.")):
            self.assertNotIn(record(script)[1].get("_entrance"), ip.QUICK_MS, script)

    def test_character_and_real_addressee_matter(self):
        for change in ({"pause_ms": 500}, {"speaker": "N"}, {"perspective": "inner"},
                       {"physical_beat": {"kind": "stairs"}}, {"after": "knock"},
                       {"music_cue": "sting_reveal"}, {"action_frame": "reported"},
                       {"movement": "to_door"}):
            script = case()
            script["scenes"][0]["lines"][0].update(change)
            self.assertNotIn(record(script)[1].get("_entrance"), ip.QUICK_MS, change)
        crowd = case()
        crowd["scenes"][0]["lines"].append(turn("C", text="Peki."))
        telephone = case()
        telephone["scenes"][0]["space"] = "telephone"
        shy = case(cast={"B": {"speech": {"conflict": "çekinir"}}})
        calm = case(answer="Harika, gidiyoruz!", cue="Sevinçle söyle.",
                    cast={"B": {"speech": {"surprise": "soğukkanlı"}}})
        for data in (crowd, telephone, shy, calm):
            self.assertNotIn(record(data)[1].get("_entrance"), ip.QUICK_MS)
        measured = case(cast={"B": {"speech": {"pace": "ölçülü"}}})
        self.assertNotIn("_quick_edge", record(measured)[1])
        self.assertGreater(ip.quick_target("protest", measured["cast"]["B"], 235),
                           ip.quick_target("protest", {"speech": {"pace": "atik"}}, 150))

    def test_spaced_and_versioned(self):
        script = case()
        lines = script["scenes"][0]["lines"]
        lines.extend(deepcopy(lines))
        self.assertEqual(sum(t.get("_entrance") in ip.QUICK_MS for t in record(script)), 1)
        script.pop("spontaneous_style")
        for take in record(script):
            self.assertNotIn("_quick_edge", take)
            self.assertNotIn("_yield_floor", take)
            self.assertNotIn(take.get("_entrance"), ip.QUICK_MS)
        prepared, _ = scene_rehearsal.prepare("bos-sandalye")
        self.assertEqual(prepared["spontaneous_style"], ip.SPONTANEOUS_STYLE)
        self.assertEqual(prepared["anticipation_style"], ip.ANTICIPATION_STYLE)


def anticipated(first="Hazır mısın?", answer="Hazırım!", cue="Heyecanla cevap ver.", **opts):
    return case(first, answer, cue, anticipation_style=ip.ANTICIPATION_STYLE, **opts)


class AnticipationTests(unittest.TestCase):
    def test_both_sides_of_a_ready_answer_anticipate_the_handoff(self):
        for question, answer, cue, kind in [
                ("Hazır mısın?", "Hazırım!", "Heyecanla cevap ver.", "ready"),
                ("Yola çıkıyor muyuz?", "Elbette!", "Cevabın hazır.", "ready"),
                ("Beni dinliyor musun?", "Dinliyorum.", "Sözünü kesmeden hemen cevap ver.", "ready"),
                ("Sesimi duydun mu?", "Duydum.", "Duraksamadan söyle.", "ready"),
                ("Oyun bitti.", "Tam tersine, başlıyoruz!", "Karşı çık.", "counterpoint"),
                ("Şimdi sıra sende.", "Harika, başardık!", "Sevinçle söyle.", "eager"),
                ("Kapı açıldı.", "Çabuk, buradan çık!", "Aceleyle uyar.", "hurry")]:
            with self.subTest(answer=answer):
                script = anticipated(question, answer, cue)
                script["scenes"][0]["lines"][1]["action_frame"] = "present"
                original = deepcopy(script)
                left, right = record(script)
                self.assertEqual(script, original)
                self.assertEqual([left["text"], right["text"]], [question, answer])
                self.assertIn(ip.PASS_CUE, left["direction"])
                self.assertIn(ip.AFTER_END[kind], right["direction"])
                self.assertIn(cue, right["direction"])
                self.assertLessEqual(max(len(t["direction"]) for t in (left, right)), 250)
                self.assertEqual(right["_entrance"], kind)
                self.assertTrue(right["_anticipation"])
                self.assertNotIn("_quick_edge", right)
                self.assertNotIn("_interrupted", left)
                self.assertEqual([left, right], record(json.loads(json.dumps(script)), "single"))

    def test_no_inference_from_only_a_fast_cue_or_an_ambiguous_ending(self):
        for s in (anticipated(cue="Ona söyle."), anticipated(answer="Belki yarın."),
                  anticipated(cue="Cevabın hazır değil."), anticipated(cue="Hemen cevap verme."),
                  anticipated(cue="Sözünü kesmeden bekle."), anticipated(cue="Tereddütle cevap ver."),
                  anticipated("Gelen Ayşe mi?", "Evet!", "Cevabın hazır."),
                  anticipated("Saat on iki mi?", "Evet!", "Hemen söyle."),
                  anticipated("Sen de gelmiyor musun?", "Hayır!", "Hemen itiraz et."),
                  anticipated("Bununla işimiz bitti.", "Tam tersine!", "Karşı çık.",
                              cast={"B": {"speech": {"conflict": "çekinir"}}})):
            self.assertNotIn("_anticipation", record(s)[1])
        for field in ({"pause_ms": 480}, {"perspective": "inner"}, {"after": "knock"},
                      {"direction": "Cevabından kork."}, {"action_frame": "reported"},
                      {"physical_beat": {"kind": "holding_tears"}}, {"music_cue": "sting_reveal"}):
            s = anticipated()
            s["scenes"][0]["lines"][0].update(field)
            self.assertNotIn("_anticipation", record(s)[1], field)
        s = anticipated()
        s["scenes"][0]["lines"].append(turn("C", text="Bir dakika."))
        self.assertNotIn("_anticipation", record(s)[1])

    def test_preserves_explicit_cuts_and_previous_versions(self):
        s = anticipated("Yola çıkıyorum.", "Dur!", "Sözünü kes.")
        left, right = record(s)
        self.assertEqual(right["_handoff"], "cut_in")
        self.assertLess(left["pause_ms"], 0)
        self.assertNotIn("_anticipation", right)
        legacy = case()
        new = dict(legacy, anticipation_style=ip.ANTICIPATION_STYLE)
        self.assertTrue(record(legacy)[1]["_quick_edge"])
        self.assertNotIn("_quick_edge", record(new)[1])
        self.assertEqual(len(pilot.recording_scenes(legacy, "single")[0]["lines"]),
                         len(pilot.recording_scenes(new, "single")[0]["lines"]))
        new["scenes"][0]["lines"][0]["pause_ms"] = 0
        self.assertEqual(record(new, "single")[0]["pause_ms"], 100)

    def test_tempo_and_cadence_control_the_target_within_limits(self):
        fast = {"speech": {"pace": "atik"}}
        slow = {"speech": {"pace": "ölçülü"}}
        for kind in ip.AFTER_END:
            lower = ip.quick_target(kind, fast, 145, anticipate=True)
            upper = ip.quick_target(kind, slow, 280, anticipate=True)
            self.assertTrue(100 <= lower < upper <= 200)
        held = anticipated(cue="Sözünü kesmeden hemen cevap verme, biraz bekle.")
        self.assertTrue(record(held)[1]["_wait"])
        self.assertNotIn("_anticipation", record(held)[1])

    def test_studio_alone_owns_the_gap_in_a_joint_take(self):
        script = anticipated()
        pcm = tone(550) + tone(560, 0) + tone(680)
        self.assertEqual(pilot.tighten_dialogue_pauses(pcm, record(script)), pcm)
        for problem in ("none", "channel", "bad_mark", "missing_mark", "breath", "overlap", "short"):
            with self.subTest(problem=problem):
                s, lines, rows, audio, meta = joint()
                s["anticipation_style"] = ip.ANTICIPATION_STYLE
                audio[:800*MS] = audio[1200*MS:] = .13
                if problem == "channel":
                    audio[990*MS:1010*MS, 1] = .02
                elif problem == "bad_mark":
                    rows[0]["_word_frames"][-1][1] = 930*MS
                elif problem == "missing_mark":
                    rows[1].pop("_word_frames")
                elif problem == "breath":
                    intake(audio)
                elif problem == "overlap":
                    rows[0]["_overlap"] = True
                elif problem == "short":
                    audio[:960*MS] = audio[1040*MS:] = .13
                out, clock, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=s)
                if problem in ("none", "short"):
                    info = rows[1]["quick_entry"]
                    self.assertEqual(info["final_ms"], 125 if problem == "none" else 100)
                    self.assertEqual(rows[1]["start_frame"]+rows[1]["_word_frames"][0][0],
                                     1300*MS-gaps[0].trim)
                    self.assertEqual(clock["takes"][0]["end"], len(out))
                    np.testing.assert_array_equal(out[out.any(axis=1)], audio[audio.any(axis=1)])
                else:
                    self.assertFalse(gaps)
                    np.testing.assert_array_equal(out, audio)
                self.assertFalse(list(radio_rhythm.interruptions(rows, 0)))

    def test_separate_takes_keep_the_last_vowel_and_first_consonant(self):
        s = dict(case(), title="Oyun", theme="kapali", anticipation_style=ip.ANTICIPATION_STYLE)
        scenes = pilot.recording_scenes(s, "single")
        tail = tone(900)+tone(30, .012)+tone(20, .006)+tone(10, .003)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            radio_studio.write(folder/"senaryo.json", s)
            for i, (pcm, marks) in enumerate([(tail, [[0, 440], [500, 930]]),
                                              (tone(950), [[0, 210], [260, 480], [520, 890]])]):
                path = folder/f"01-0{i+1}.pcm"
                path.write_bytes(pcm)
                radio_wordmarks.store(path, pcm, scenes[0]["lines"][i]["text"],
                                      [[a*MS, b*MS] for a, b in marks], pilot.save)
            pilot_mix.render(scenes, folder, folder)
            left, right = json.loads((folder/"kayitlar.json").read_bytes())["takes"]
            self.assertGreaterEqual(right["start"]-left["end"], 100*MS)
            radio_studio.render_studio(folder, theme="kapali")
            result = json.loads((folder/"zamanlama.json").read_bytes())
            self.assertFalse([e for e in result["events"] if e["when"] == "interruption"])
            info = result["lines"][1]["quick_entry"]
            self.assertNotIn("word_overlap_ms", info)
            self.assertGreaterEqual(info["final_ms"], 100)
            for page in ("dinle.html", "ses-kontrol.html"):
                self.assertIn(ip.LABELS["counterpoint"], (folder/page).read_text(encoding="utf8"))


class QuickAudioTests(unittest.TestCase):
    def test_joint_take_shifts_only_clean_silence_and_syncs_word_marks(self):
        data, lines, rows, stereo, meta = joint()
        stereo[:800*MS] = stereo[1200*MS:] = .13
        out, clock, gaps = radio_rhythm.arrange(stereo, rows, lines, meta, script=data)
        gap, = gaps
        self.assertEqual(gap.response, "protest")
        self.assertEqual(gap.trim, 325*MS)
        self.assertEqual(rows[1]["quick_entry"]["final_ms"], 75)
        self.assertEqual(rows[1]["start_frame"]+rows[1]["_word_frames"][0][0], 1300*MS-gap.trim)
        self.assertEqual(clock["takes"][0]["end"], len(out))
        np.testing.assert_array_equal(out[out.any(axis=1)], stereo[stereo.any(axis=1)])
        self.assertFalse(list(radio_rhythm.interruptions(rows, 0)))
        for row in rows:
            row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
        self.assertIn("400 ms → 75 ms", next(radio_quality.conversations(rows)))

    def test_no_generic_trim_after_stereo_or_word_veto(self):
        for reason in ("other channel", "unknown", "word", "malformed", "breath", "short"):
            data, lines, rows, stereo, meta = joint()
            if reason == "other channel":
                stereo[SR-10*MS:SR+10*MS, 1] = .03
            elif reason == "unknown":
                rows[1].pop("_word_frames")
            elif reason == "word":
                rows[0]["_word_frames"][-1][1] = 980*MS
            elif reason == "malformed":
                rows[0]["_word_frames"] = [[0, 230*MS]]
            elif reason == "breath":
                intake(stereo)
            else:
                stereo[:955*MS] = stereo[1045*MS:] = .13
            out, _, gaps = radio_rhythm.arrange(stereo, rows, lines, meta, script=data)
            self.assertFalse(gaps, reason)
            np.testing.assert_array_equal(out, stereo)

    def test_two_takes_need_a_weak_falling_vowel_and_valid_word_times(self):
        previous = {"start": 0, "end": 960*MS, "word_frames": [[0, 440*MS], [500*MS, 930*MS]]}
        marks = [[0, 210*MS]]
        soft = tone(900)+tone(30, .012)+tone(20, .006)+tone(10, .003)
        self.assertEqual(pilot_mix._quick_overlap(soft, tone(950), previous, marks), (60*MS, 30*MS))
        for tail, frames in ((tone(960), marks), (tone(900)+tone(60, 0), marks),
                             (tone(900)+tone(30, .012)+tone(10, .003)+tone(10, .012)+tone(10, .001), marks),
                             (soft, None), (soft, [[0, 75*MS]]), (soft, [[60*MS, 250*MS]])):
            self.assertEqual(pilot_mix._quick_overlap(tail, tone(950), previous, frames), (0, 0))

    def test_final_mix_distinguishes_take_overlap_from_shared_word_time(self):
        script = case()
        script.update(title="Oyun", theme="kapali")
        scenes = pilot.recording_scenes(script, "single")
        tail = tone(900)+tone(30, .012)+tone(20, .006)+tone(10, .003)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            radio_studio.write(folder/"senaryo.json", script)
            for i, (pcm, words) in enumerate([(tail, [[0, 440], [500, 930]]),
                                              (tone(950), [[0, 210], [260, 480], [520, 890]])]):
                path = folder/f"01-0{i+1}.pcm"
                path.write_bytes(pcm)
                text = scenes[0]["lines"][i]["text"]
                radio_wordmarks.store(path, pcm, text, [[a*MS, b*MS] for a, b in words], pilot.save)
            pilot_mix.render(scenes, folder, folder)
            radio_studio.render_studio(folder, theme="kapali")
            result = json.loads((folder/"zamanlama.json").read_bytes())
            entry = result["lines"][1]["quick_entry"]
            self.assertEqual(entry["word_overlap_ms"], 30)
            event, = [e for e in result["events"] if e["when"] == "interruption"]
            self.assertEqual(event["overlap_ms"], 60)
            for page in ("dinle.html", "ses-kontrol.html"):
                self.assertIn("Son ünlüde 30 ms", (folder/page).read_text(encoding="utf8"))
            path.write_bytes(tone(950, hz=230))
            pilot_mix.render(scenes, folder, folder)
            left, right = json.loads((folder/"kayitlar.json").read_bytes())["takes"]
            self.assertNotIn("quick_entry", right)
            self.assertEqual(right["start"]-left["end"], 200*MS)
