import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import daily
import pilot
import pilot_gemini as g
import pilot_qa as qa
import radio_cast
import radio_episode
from radio_profiles import EVENTS, THEMES, align_cast, actor_index, story_guide

ROOT = Path(__file__).resolve().parent
STORY = "sherlocl1.bölüm.txt"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


def prepared():
    count, plan = daily.check_plan(STORY, 2, True)
    return daily.prepared_episode(
        dict(
            story=STORY,
            minutes=2,
            split=True,
            narrator="Watson",
            series="",
            episode=1,
            plan=plan,
            count=count,
            checkpoint=False,
        )
    )


class DirectorTests(unittest.TestCase):
    def test_canonical_cast_and_stable_slots(self):
        roster = read("kadrolar/sherlocl1.bölüm.json")
        script = prepared()
        script["cast"]["A"]["name"] = "Sherlock Holmes"
        script["cast"]["B"]["name"] = "Dr. Watson"
        s, r = radio_cast.bind_cast(script, roster, "no")
        self.assertEqual(s["recording"]["voices"], {"A": "Orus", "B": "Charon", "N": "Schedar"})
        self.assertEqual(roster, r)
        align_cast(script, roster)
        self.assertEqual(script["cast"]["B"]["name"], "Watson")
        self.assertEqual(script["cast"]["A"]["name"], "Holmes")
        self.assertNotIn("mycroft holmes", actor_index(roster["actors"]))
        with self.assertRaisesRegex(ValueError, "İki karakter"):
            actor_index(roster["actors"] + [{"name": "Mycroft Holmes", "aliases": ["Bay Holmes"]}])

    def test_unresolved_voice_never_defaults_to_first_slot(self):
        script = prepared()
        script["cast"]["A"]["voice_type"] = "unknown"
        with self.assertRaisesRegex(ValueError, "belirsiz"):
            radio_cast.bind_cast(script, None, "test")

    def test_original_directions_are_heard_in_the_new_policy(self):
        script = prepared()
        pilot.apply_studio_notes(script, Path(STORY), 1)

        def turns(policy):
            s = pilot.recording_scenes({**script, "take_policy": policy}, pilot.DEFAULT_TTS_MODEL)
            return [t for scene in s for l in scene["lines"] for t in l.get("turns", [l])]

        new = turns(pilot.TAKE_POLICY)
        legacy = turns("scene-v3")
        self.assertIn("Son cümleyi açık, kararlı", new[2]["direction"])
        self.assertIn("eski bir tanıdığı", new[3]["direction"])
        self.assertNotIn("eski bir tanıdığı", legacy[3]["direction"])
        self.assertTrue(all(len(x["direction"]) <= 250 for x in new))
        self.assertEqual([x["text"] for x in legacy], [x["text"] for x in new])

    def test_pilot_and_daily_adaptation_match_and_fragment_continues(self):
        with TemporaryDirectory() as tmp:
            state = Path(tmp)
            self.assertEqual(
                daily.match_pilot(STORY, 2, True, 1, "Watson", "", "Otomatik", state), prepared()
            )
            self.assertIsNone(daily.match_pilot(STORY, 3, True, 1, "Watson", "", "Otomatik", state))
            with patch("builtins.print") as logs:
                pilot.show_plan(STORY, 2, True)
            self.assertNotIn("Final", logs.call_args.args[0])
            self.assertIn("Devamı var", logs.call_args.args[0])

    def test_preview_matches_prepared_script_before_requiring_narrator_again(self):
        with TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "source-mode.txt").write_text("auto-v1", encoding="ascii")
            (state / "narrator.txt").write_text("Watson", encoding="utf8")
            (state / "episode.json").write_text(json.dumps(prepared()), encoding="utf8")
            self.assertEqual(daily.match_pilot(STORY, 2, False, 1, "", "", "Otomatik", state), prepared())
            self.assertIsNone(daily.match_pilot(STORY, 3, False, 1, "", "", "Otomatik", state))
            (state / "episode.json").write_text("{}", encoding="utf8")
            self.assertIsNone(daily.match_pilot(STORY, 2, True, 1, "Watson", "", "Otomatik", state))

    def test_slicing_preserves_every_word_and_limits_context(self):
        for count in (5, 6):
            text = "".join(f"Paragraf {i} sona erdi. " for i in range(150))
            source = json.dumps(
                {"uyarlanacak_metin": text, "önceki_bölümün_sonu": "Önce", "sonraki_bölümün_başı": "Sonra"}
            )
            slices = radio_episode.scene_sources(source, count)
            self.assertEqual("".join(p["uyarlanacak_metin"] for p in slices), text)
            self.assertTrue(all(len(p["uyarlanacak_metin"]) < len(text) * 0.3 for p in slices))
            self.assertFalse(any("önceki_bölümün_sonu" in chunk for chunk in slices[1:]))
            self.assertFalse(any("sonraki_bölümün_başı" in chunk for chunk in slices[:-1]))
            self.assertEqual(slices[-1]["aralık"][1], len(text))
            self.assertEqual(slices[0]["aralık"][0], 0)

    def test_very_short_draft_is_rejected_before_tts(self):
        def draft(*args):
            return {
                "title": "Kısacık",
                "cast": {"A": {"name": "Zeynep", "delivery": "Net konuş."}},
                "scenes": [
                    {
                        "id": "ev",
                        "ambience": "room",
                        "lines": [
                            {
                                "text": "Kapı açık mı?",
                                "direction": "Şaşır.",
                                "character": "Zeynep",
                                "before": "none",
                                "pause_ms": 100,
                            }
                        ],
                    }
                ],
            }

        with patch.object(g, "request_json", side_effect=draft), self.assertRaisesRegex(ValueError, "sözcük"):
            g.adapt("Bir gün eve gittim. " * 90, 2, validate=lambda s: pilot.valid_script(s, 2))

    def test_continuity_is_for_the_immediately_following_episode_only(self):
        roster = {"previous": {"episode": 1, "notes": "Kapının anahtarı kimde?"}}
        self.assertIn("anahtarı", story_guide(roster, 2))
        self.assertEqual(story_guide(roster, 1), "")
        self.assertEqual(story_guide(roster, 3), "")

    def test_only_known_contractions(self):
        for a, b in [("Ne yapacaksın?", "Napacaksın?"), ("Bir şey", "Bişey"), ("Köpeği ise", "Köpeğiyse")]:
            qa._compare_transcript(a, b)
        for a, b in [("O da boş.", "Oda boş."), ("Unutmuyordur.", "Unutuyordur."), ("Bu da var", "Bu var")]:
            with self.assertRaises(qa.QualityMismatch):
                qa._compare_transcript(a, b)


class StudioTests(unittest.TestCase):
    def test_foley_variants_and_musical_themes(self):
        import numpy as np
        import radio_score as score

        for name in EVENTS[1:]:
            values = [score.effect(name, i) for i in range(3)]
            self.assertEqual(len({hashlib.sha256(x.tobytes()).digest() for x in values}), 3, name)
            self.assertTrue(all(0.02 < np.abs(x).max() < 0.12 and abs(x[-1]) < 0.001 for x in values), name)
        self.assertEqual(set(THEMES) - {"kapali"}, set(score.PALETTES))
        self.assertTrue(
            np.array_equal(score.motif("dram", "x", "bridge", 4), score.motif("dram", "x", "bridge", 4))
        )

    def test_scene_markers_and_recovered_bounds(self):
        import numpy as np
        from radio_listen import split_turns

        signal = np.ones(48000)
        signal[21000:25000] = 0
        take = {"start": 0, "end": 48000, "bounds": []}
        lines = [{"text": "Sahi?"}, {"text": "Evet."}]
        parts = split_turns(signal, take, lines)
        self.assertTrue(21000 < parts[0][1] < 25000)
        self.assertEqual(parts[0][2], "tahmini")
        take["bounds"] = [[0, 21000], [25000, 48000]]
        self.assertEqual(split_turns(signal, take, lines), [(0, 21000, "ayrı"), (25000, 48000, "ayrı")])

    def test_speaker_drift_is_advisory(self):
        from radio_listen import review

        rows = [
            {
                "name": name,
                "line": i,
                "boundary": "tek",
                "start_ms": 1000 * i,
                "words": 8,
                "measure": {"level": -22, "wpm": 105, "pitch": pitch, "color": color, "silence_s": 0},
            }
            for i, (name, pitch, color) in enumerate(
                [("A", 105, [1, 3]), ("B", 190, [7, 12]), ("A", 185, [7, 11])], 1
            )
        ]
        report = review(rows)
        self.assertEqual(report["references"], {"A": 1, "B": 2})
        self.assertEqual(report["listen"][0]["line"], 3)

    def test_local_studio_without_network_and_tampered_input(self):
        from test_radio_mix import tone
        from radio_studio import render_studio, write
        import pilot_mix

        with (
            TemporaryDirectory() as tmp,
            patch("socket.create_connection", side_effect=AssertionError("network")),
        ):
            d = Path(tmp)
            lines = []
            for i in range(1, 4):
                tone(d / f"01-{i:02}.pcm", 0.12, 2)
                lines.append(
                    dict(
                        character="Ali",
                        speaker="A",
                        before="none",
                        pause_ms=420,
                        text="Geliyor musun?",
                        after="clock" if i == 1 else "none",
                    )
                )
            scenes = [{"ambience": "room", "lines": lines}]
            write(d / "senaryo.json", {"title": "<Ev>", "scenes": scenes, "theme": "dram"})
            pilot_mix.render(scenes, d, d)
            original = (d / "pilot.mp3").read_bytes()
            report = render_studio(d)
            self.assertTrue(-19 < report["master"]["LUFS"] < -13)
            self.assertLess(report["master"]["dBTP"], 0)
            self.assertEqual((d / "pilot.mp3").read_bytes(), original)
            self.assertIn("&lt;Ev&gt;", (d / "dinle.html").read_text(encoding="utf8"))
            timeline = json.loads((d / "zamanlama.json").read_text(encoding="utf8"))
            self.assertEqual(timeline["offset_ms"], 1350)
            self.assertEqual(timeline["events"][0]["after"], "clock")
            self.assertEqual(len(timeline["lines"]), 3)
            (d / "pilot.mp3").write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "değişmiş"):
                render_studio(d)

    def test_five_and_six_turn_shared_takes_dialogue_bridge_and_overlap(self):
        import subprocess
        import numpy as np
        import pilot_mix
        from radio_score import SR
        from radio_studio import digest, render_studio, score, write
        from test_radio_mix import tone

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            # Scene 1: 6-turn shared dialogue take (`scene-v5` max_turns=6) + 5-turn shared take.
            turns_6 = [
                {
                    "character": "Nevzat" if i % 2 == 0 else "Ali",
                    "speaker": "A" if i % 2 == 0 else "B",
                    "perspective": "scene",
                    "before": "none",
                    "pause_ms": 140,
                    "text": f"Altılı ortak diyalog satırı numara {i + 1} burada konuşuluyor.",
                    "after": "none",
                }
                for i in range(6)
            ]
            turns_5 = [
                {
                    "character": "Ali" if i % 2 == 0 else "Nevzat",
                    "speaker": "B" if i % 2 == 0 else "A",
                    "perspective": "scene",
                    "before": "none",
                    "pause_ms": 160,
                    "text": f"Beşli hızlı karşılıklı atışma cümlesi {i + 1} devam ediyor.",
                    "after": "none",
                }
                for i in range(5)
            ]
            # Scene 2 starts with `scene` dialogue (NOT `narration`) to verify dialogue-led scene bridge.
            sc2_lines = [
                {
                    "character": "Nevzat",
                    "speaker": "A",
                    "perspective": "scene",
                    "before": "knock",
                    "pause_ms": 400,
                    "text": "İyi geceler komiserim, kapının kilidi içeriden zorlanmış görünüyor.",
                    "after": "none",
                },
                {
                    "character": "Ali",
                    "speaker": "B",
                    "perspective": "scene",
                    "before": "none",
                    "pause_ms": 500,
                    "text": "Evet başkomserim, merdiven boşluğunda da taze çamur izleri bulduk.",
                    "after": "none",
                },
            ]
            # Build PCM files for `pilot_mix.render` (grouped takes for Scene 1, solo takes for Scene 2).
            tone(d / "01-01.pcm", 0.14, seconds=13)
            tone(d / "01-02.pcm", 0.13, seconds=12)
            tone(d / "02-01.pcm", 0.15, seconds=8)
            tone(d / "02-02.pcm", 0.14, seconds=9)

            mix_scenes = [
                {
                    "ambience": "room",
                    "space": "wood_room",
                    "lines": [
                        {"speaker": "AB", "turns": turns_6, "before": "none", "pause_ms": 300},
                        {"speaker": "AB", "turns": turns_5, "before": "none", "pause_ms": 450},
                    ],
                },
                {"ambience": "station", "space": "stone_corridor", "lines": sc2_lines},
            ]
            flat_scenes = [
                {"ambience": "room", "space": "wood_room", "lines": turns_6 + turns_5},
                {"ambience": "station", "space": "stone_corridor", "lines": sc2_lines},
            ]
            write(d / "senaryo.json", {"title": "Altılı Sahne", "scenes": flat_scenes, "theme": "polisiye"})
            pilot_mix.render(mix_scenes, d, d)

            # Simulate a -180 ms interruption overlap on Scene 2 Take 2 in kayitlar.json.
            kayitlar = json.loads((d / "kayitlar.json").read_text(encoding="utf8"))
            self.assertEqual([t["count"] for t in kayitlar["takes"]], [6, 5, 1, 1])
            kayitlar["takes"][3]["start"] = kayitlar["takes"][2]["end"] - round(0.18 * SR)
            kayitlar["script_sha256"] = digest(d / "senaryo.json")
            write(d / "kayitlar.json", kayitlar)

            report = render_studio(d)
            self.assertTrue(-19 < report["master"]["LUFS"] < -13)
            zamanlama = json.loads((d / "zamanlama.json").read_text(encoding="utf8"))
            self.assertEqual(len(zamanlama["lines"]), 13)
            music_kinds = [e["music"] for e in zamanlama["events"] if "music" in e]
            self.assertIn("bridge", music_kinds)

            # Guard check: line 1 (`r["line"] == 1`) starting late never indexes `rows[-1]`.
            short_mix = np.zeros((SR * 60, 2), dtype=np.float32)
            late_first_row = [
                {
                    "line": 1,
                    "scene": 1,
                    "mode": "narration",
                    "start_ms": 26000,
                    "end_ms": 29000,
                    "start_frame": 26 * SR,
                    "end_frame": 29 * SR,
                    "after": "none",
                }
            ]
            _, _, ev = score(short_mix, late_first_row, "polisiye", "TestSeri", 0)
            self.assertFalse(any(e.get("music") == "bridge" for e in ev))

            # Ensure >6 turns is still rejected cleanly.
            kayitlar["takes"][0]["count"] = 7
            write(d / "kayitlar.json", kayitlar)
            with self.assertRaisesRegex(ValueError, "eşleşmiyor"):
                render_studio(d)

    def test_dry_stem_pipeline_vs_wet_fallback_and_inner_ambience_ducking(self):
        import subprocess
        import numpy as np
        import pilot_mix
        from radio_score import SR
        from radio_studio import audio, digest, render_studio, write
        from test_radio_mix import tone

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            lines = [
                {
                    "character": "Watson",
                    "speaker": "B",
                    "perspective": "inner",
                    "before": "paper",
                    "pause_ms": 700,
                    "text": "Elimdeki sararmış zarfın mührüne sessizce baktım ve düşündüm.",
                    "after": "none",
                },
                {
                    "character": "Holmes",
                    "speaker": "A",
                    "perspective": "scene",
                    "before": "knock",
                    "pause_ms": 400,
                    "text": "İçeri gelin doktor, bu mektubun mürekkebi henüz kurumamış bile.",
                    "after": "door_close",
                },
            ]
            tone(d / "01-01.pcm", 0.16, seconds=2.5)
            tone(d / "01-02.pcm", 0.15, seconds=2.5)
            scenes = [{"ambience": "rain", "space": "wood_room", "lines": lines}]
            write(d / "senaryo.json", {"title": "Kuru Kanal", "scenes": scenes, "theme": "dram"})
            pilot_mix.render(scenes, d, d)

            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf8"))
            wet_stereo = audio(d / "pilot.mp3")
            total_frames = len(wet_stereo)

            # Create a deterministic 24 kHz mono lossless `dry_voices.flac` aligned 1:1 with `kayitlar.json`.
            dry = np.zeros(total_frames, dtype=np.float32)
            for idx, take in enumerate(meta["takes"]):
                a, b = take["start"], take["end"]
                t = np.arange(b - a, dtype=np.float32) / SR
                f0 = 130.0 if idx == 0 else 155.0
                dry[a:b] = 0.16 * np.sin(2.0 * np.pi * f0 * t)
            pcm16 = np.clip(np.round(dry * 32767.0), -32768, 32767).astype("<i2")
            dry_flac = d / "dry_voices.flac"
            if not dry_flac.is_file():
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-v",
                        "error",
                        "-nostdin",
                        "-f",
                        "s16le",
                        "-ar",
                        str(SR),
                        "-ac",
                        "1",
                        "-i",
                        "pipe:0",
                        str(dry_flac),
                    ],
                    input=pcm16.tobytes(),
                    check=True,
                )
            meta["dry_voices_sha256"] = digest(dry_flac)
            meta["script_sha256"] = digest(d / "senaryo.json")
            write(d / "kayitlar.json", meta)

            dry_report = render_studio(d, theme="kapali")
            self.assertEqual(dry_report["source_stem"], "dry_voices.flac")
            self.assertTrue(dry_report["final_check"]["isolated"])
            self.assertIn("Son dinleme", (d/"ses-kontrol.html").read_text(encoding="utf8"))
            self.assertNotIn("_final_voice", (d/"zamanlama.json").read_text(encoding="utf8"))
            self.assertTrue(-19 < dry_report["master"]["LUFS"] < -13)
            rendered = audio(d / "radyo.mp3")
            # Above 3.5 kHz, synthetic voice sines (130/155 Hz) have zero energy -> pure CC0 rain bed.
            # Inner monologue (take 0) must duck rain deeper than scene dialogue (take 1).
            t0, t1 = meta["takes"][0], meta["takes"][1]
            spec_filter = lambda seg: np.fft.irfft(
                np.fft.rfft(seg) * (np.fft.rfftfreq(len(seg), 1.0 / SR) > 3600.0), n=len(seg)
            )
            rain_inner = float(np.mean(spec_filter(rendered[t0["start"] + 2400 : t0["end"] - 2400, 0]) ** 2))
            rain_scene = float(np.mean(spec_filter(rendered[t1["start"] + 2400 : t1["end"] - 2400, 0]) ** 2))
            self.assertGreater(rain_scene, 0.0)
            self.assertLess(rain_inner, rain_scene * 0.72)

            # Tampered dry_voices.flac is caught when dry_voices_sha256 is present.
            saved_dry = dry_flac.read_bytes()
            dry_flac.write_bytes(saved_dry[:-16] + bytes(16))
            with self.assertRaisesRegex(ValueError, "değişmiş"):
                render_studio(d)

            # Removing dry_voices.flac seamlessly falls back to legacy pilot.mp3 mode.
            dry_flac.unlink()
            meta.pop("dry_voices_sha256", None)
            write(d / "kayitlar.json", meta)
            wet_report = render_studio(d)
            self.assertEqual(wet_report["source_stem"], "pilot.mp3")
            self.assertFalse(wet_report["final_check"]["isolated"])
            self.assertIn("Ayrı konuşma kanalı yok", (d/"ses-kontrol.html").read_text(encoding="utf8"))
            self.assertTrue(-19 < wet_report["master"]["LUFS"] < -13)

    def test_long_after_cues_fade_before_next_speech_onset(self):
        import numpy as np
        from radio_score import SR
        from radio_studio import score

        for cue_name in ("telephone", "door_close", "thunder", "stairs"):
            silent = np.zeros((SR * 6, 2), dtype=np.float32)
            tight_rows = [
                {"line": 1, "scene": 1, "mode": "scene", "start_ms": 200, "end_ms": 1200, "after": cue_name},
                {"line": 2, "scene": 1, "mode": "scene", "start_ms": 1350, "end_ms": 3800, "after": "none"},
            ]
            open_rows = [
                {"line": 1, "scene": 1, "mode": "scene", "start_ms": 200, "end_ms": 1200, "after": cue_name},
                {"line": 2, "scene": 1, "mode": "scene", "start_ms": 4800, "end_ms": 5500, "after": "none"},
            ]
            tight_mix, _, _ = score(silent, tight_rows, "kapali", "Seri", 0)
            open_mix, _, _ = score(silent, open_rows, "kapali", "Seri", 0)
            # Compare cue energy overlaid across Line 2's speech body [1.55s .. 3.20s].
            s0, s1 = round(1.55 * SR), round(3.20 * SR)
            tight_energy = float(np.mean(tight_mix[s0:s1] ** 2))
            open_energy = float(np.mean(open_mix[s0:s1] ** 2))
            self.assertGreater(open_energy, 1e-8, cue_name)
            attenuation_db = 10.0 * np.log10((tight_energy + 1e-12) / open_energy)
            self.assertLess(attenuation_db, -12.0, f"{cue_name} overpowered next speech ({attenuation_db:.1f} dB)")

    def test_rich_music_harmonics_loop_cache_and_drop_in_stems(self):
        import wave
        import numpy as np
        import radio_score

        radio_score.clear_music_cache()
        for theme in ("polisiye", "dram", "gerilim"):
            clip = radio_score.motif(theme, "Nevzat", "underscore", 8.2, variation=0).mean(axis=1)
            spec = np.abs(np.fft.rfft(clip * np.hanning(len(clip)))) ** 2
            freqs = np.fft.rfftfreq(len(clip), 1.0 / radio_score.SR)
            total_db = 10.0 * np.log10(float(spec[freqs >= 30.0].sum()) + 1e-18)
            upper_db = 10.0 * np.log10(float(spec[(freqs >= 1000.0) & (freqs <= 5000.0)].sum()) + 1e-18)
            sub_db = 10.0 * np.log10(float(spec[(freqs >= 35.0) & (freqs <= 130.0)].sum()) + 1e-18)
            # Must NOT be dead above 1 kHz (previously <-65 dB relative; now rich >-26 dB relative) + sub-bass.
            self.assertGreater(upper_db - total_db, -26.0, theme)
            self.assertGreater(sub_db - total_db, -18.0, theme)

        # Verify bucketed caching reuses rendered buffers for same (theme, duration_bucket, kind).
        radio_score.clear_music_cache()
        a = radio_score.motif("polisiye", "SeriA", "underscore", 15.12, variation=2)
        b = radio_score.motif("polisiye", "SeriA", "underscore", 15.38, variation=10)  # 10 % 8 == 2, bucket 15.5
        self.assertEqual(len(radio_score._MOTIF_CACHE), 1)
        self.assertEqual(len(a), round(15.12 * radio_score.SR))
        self.assertEqual(len(b), round(15.38 * radio_score.SR))

        # Verify drop-in CC0 stem loader (`audio/music/<theme>/{pad,pulse,sting_bridge}.wav`).
        with TemporaryDirectory() as tmp:
            mdir = Path(tmp)
            tdir = mdir / "polisiye"
            tdir.mkdir(parents=True)
            t = np.arange(radio_score.SR * 2, dtype=np.float32) / radio_score.SR
            for stem_name, freq in (("pad", 220.0), ("pulse", 110.0), ("sting_bridge", 1760.0)):
                pcm = (np.sin(2.0 * np.pi * freq * t) * 9000.0).astype("<i2")
                with wave.open(str(tdir / f"{stem_name}.wav"), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(radio_score.SR)
                    wf.writeframes(pcm.tobytes())
            bridge = radio_score.motif("polisiye", "SeriA", "bridge", 4.0, music_dir=mdir).mean(axis=1)
            self.assertEqual(len(bridge), 4 * radio_score.SR)
            spec = np.abs(np.fft.rfft(bridge[: radio_score.SR * 2]))
            freqs = np.fft.rfftfreq(radio_score.SR * 2, 1.0 / radio_score.SR)
            peak_hz = float(freqs[int(np.argmax(spec[(freqs > 1500) & (freqs < 2000)]) + np.searchsorted(freqs, 1500))])
            self.assertAlmostEqual(peak_hz, 1760.0, delta=5.0)

    def test_listen_review_keys_speaker_reference_by_name_and_mode(self):
        from radio_listen import review

        rows = [
            {
                "name": "Watson",
                "mode": "narration",
                "line": 1,
                "boundary": "tek",
                "start_ms": 500,
                "words": 9,
                "measure": {"level": -21, "wpm": 118, "pitch": 99.5, "color": [19, 13, -4, -3, -6, -20], "silence_s": 0.1},
            },
            {
                "name": "Watson",
                "mode": "scene",
                "line": 2,
                "boundary": "tek",
                "start_ms": 4000,
                "words": 8,
                "measure": {"level": -20, "wpm": 132, "pitch": 128.0, "color": [17, 11, -7, -3, -5, -14], "silence_s": 0.1},
            },
            {
                "name": "Watson",
                "mode": "scene",
                "line": 3,
                "boundary": "tek",
                "start_ms": 7500,
                "words": 8,
                "measure": {"level": -20, "wpm": 130, "pitch": 126.5, "color": [17, 11, -7, -3, -5, -14], "silence_s": 0.1},
            },
            {
                "name": "Watson",
                "mode": "narration",
                "line": 4,
                "boundary": "tek",
                "start_ms": 11000,
                "words": 8,
                "measure": {"level": -21, "wpm": 120, "pitch": 152.0, "color": [10, 5, 1, 2, -1, -8], "silence_s": 0.1},
            },
        ]
        report = review(rows)
        self.assertEqual(report["references"], {"Watson:narration": 1, "Watson": 2})
        # Lines 1, 2, 3 have zero false drift between narration (99.5 Hz) and scene (128 Hz);
        # only Line 4 (narration jumping to 152 Hz) triggers a drift warning!
        self.assertEqual([w["line"] for w in report["listen"]], [4])

    def test_expanded_foley_vocabulary_and_yapim_during_overrides(self):
        from radio_profiles import (
            DURING_CONTINUOUS_EVENTS,
            DURING_PUNCTUATED_EVENTS,
            apply_production_cues,
            settings,
            validate_production_settings,
        )

        self.assertEqual(EVENTS[0], "none")
        required_events = {
            "clock",
            "door_open",
            "door_close",
            "steps",
            "keys",
            "pages",
            "drawer",
            "chair",
            "telephone",
            "bell",
            "knock",
            "footsteps",
            "paper",
            "steps_wood",
            "steps_gravel",
            "steps_corridor",
            "keys_jingle",
            "lock_click",
            "handle_rattle",
            "door_creak_open",
            "elevator_ding",
            "elevator_ride",
            "light_switch",
            "drawer_wood",
            "desk_rummage",
            "chair_sit",
            "pages_rapid",
            "page_single",
            "glass_set",
            "outside_walk",
        }
        self.assertTrue(required_events.issubset(set(EVENTS)))
        self.assertEqual(set(DURING_CONTINUOUS_EVENTS) & set(DURING_PUNCTUATED_EVENTS), set())
        self.assertEqual(set(DURING_CONTINUOUS_EVENTS) | set(DURING_PUNCTUATED_EVENTS), set(EVENTS[1:]))

        # Existing checked-in *.yapim.json remains 100% valid.
        checked_in = settings(ROOT / "stories" / STORY)
        self.assertEqual(checked_in["theme"], "polisiye")

        # Optional `during` alongside `before` and `after` in *.yapim.json overrides.
        sample_script = {
            "adaptation": "abc123",
            "episode": {"number": 1},
            "scenes": [
                {
                    "ambience": "room",
                    "lines": [
                        {"text": "Koridordan geçiyorum.", "before": "none", "after": "none"},
                        {"text": "Defteri hızla karıştırdı.", "before": "none", "after": "none"},
                    ],
                }
            ],
        }
        cfg = validate_production_settings(
            {
                "complete": False,
                "theme": "gerilim",
                "adaptation": "abc123",
                "episodes": {
                    "1": {
                        "events": [
                            {
                                "scene": 1,
                                "line": 1,
                                "during": "steps_corridor",
                                "text": "Koridordan geçiyorum.",
                            },
                            {
                                "scene": 1,
                                "line": 2,
                                "before": "knock",
                                "during": "pages_rapid",
                                "after": "lock_click",
                                "text": "Defteri hızla karıştırdı.",
                            },
                        ]
                    }
                },
            }
        )
        apply_production_cues(sample_script, cfg)
        self.assertEqual(sample_script["theme"], "gerilim")
        self.assertEqual(sample_script["scenes"][0]["lines"][0]["during"], "steps_corridor")
        self.assertEqual(
            (
                sample_script["scenes"][0]["lines"][1]["before"],
                sample_script["scenes"][0]["lines"][1]["during"],
                sample_script["scenes"][0]["lines"][1]["after"],
            ),
            ("knock", "pages_rapid", "lock_click"),
        )
        with self.assertRaisesRegex(ValueError, "efekt"):
            validate_production_settings(
                {"episodes": {"1": {"events": [{"scene": 1, "line": 1, "during": "spaceship_laser"}]}}}
            )

    def test_sfx_sample_loader_aliases_deterministic_variation_and_space_reflections(self):
        import subprocess
        import wave
        import numpy as np
        import radio_score

        radio_score.clear_music_cache()
        # 1. Alias fallback: steps_wood -> footsteps.wav, page_single -> paper.wav when audio/sfx/<name> absent.
        with TemporaryDirectory() as empty_sfx:
            wood = radio_score.load_sfx_sample("steps_wood", sfx_dir=empty_sfx)
            foot = radio_score.load_sfx_sample("footsteps", sfx_dir=empty_sfx)
            page = radio_score.load_sfx_sample("page_single", sfx_dir=empty_sfx)
            paper = radio_score.load_sfx_sample("paper", sfx_dir=empty_sfx)
            np.testing.assert_allclose(wood, foot)
            np.testing.assert_allclose(page, paper)

        # 2. Dedicated audio/sfx/<name>.{wav,flac} overrides alias and procedural synthesis.
        with TemporaryDirectory() as tmp_sfx:
            sdir = Path(tmp_sfx)
            t = np.arange(radio_score.SR // 2, dtype=np.float32) / radio_score.SR
            wav_pcm = (np.sin(2.0 * np.pi * 1320.0 * t) * 14000.0).astype("<i2")
            with wave.open(str(sdir / "steps_wood.wav"), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(radio_score.SR)
                wf.writeframes(wav_pcm.tobytes())

            flac_pcm = (np.sin(2.0 * np.pi * 1980.0 * t) * 14000.0).astype("<i2")
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-nostdin",
                    "-f",
                    "s16le",
                    "-ar",
                    str(radio_score.SR),
                    "-ac",
                    "1",
                    "-i",
                    "pipe:0",
                    str(sdir / "pages_rapid.flac"),
                ],
                input=flac_pcm.tobytes(),
                check=True,
            )
            custom_wood = radio_score.load_sfx_sample("steps_wood", sfx_dir=sdir)
            custom_pages = radio_score.load_sfx_sample("pages_rapid", sfx_dir=sdir)
            freqs = np.fft.rfftfreq(len(custom_wood), 1.0 / radio_score.SR)
            self.assertAlmostEqual(float(freqs[int(np.argmax(np.abs(np.fft.rfft(custom_wood))))]), 1320.0, delta=4.0)
            freqs_p = np.fft.rfftfreq(len(custom_pages), 1.0 / radio_score.SR)
            self.assertAlmostEqual(float(freqs_p[int(np.argmax(np.abs(np.fft.rfft(custom_pages))))]), 1980.0, delta=4.0)

        # 3. Procedural fallback synthesis for all 15 unbundled physical foley cues + deterministic micro-variation.
        procedural_new = (
            "steps_gravel",
            "steps_corridor",
            "keys_jingle",
            "lock_click",
            "handle_rattle",
            "door_creak_open",
            "elevator_ding",
            "elevator_ride",
            "light_switch",
            "drawer_wood",
            "desk_rummage",
            "chair_sit",
            "pages_rapid",
            "glass_set",
            "outside_walk",
        )
        with TemporaryDirectory() as isolated_dir:
            for cue in procedural_new:
                sig = radio_score.load_sfx_sample(cue, sfx_dir=isolated_dir, audio_dir=isolated_dir)
                self.assertTrue(0.02 < float(np.max(np.abs(sig))) < 0.12, cue)
                self.assertLess(abs(float(sig[-1])), 1e-4, cue)

        for cue in ("steps_wood", "pages_rapid", "drawer_wood"):
            base_clip = radio_score.load_sfx_sample(cue)
            v1_a = radio_score.vary_sfx(base_clip, "Nevzat", 1, 1, cue, max_jitter_ms=0.0)
            v1_b = radio_score.vary_sfx(base_clip, "Nevzat", 1, 1, cue, max_jitter_ms=0.0)
            np.testing.assert_array_equal(v1_a, v1_b)
            variants = [radio_score.vary_sfx(base_clip, "Nevzat", 1, ln, cue) for ln in range(1, 5)]
            hashes = {hashlib.sha256(v.tobytes()).digest() for v in variants}
            self.assertEqual(len(hashes), 4, cue)
            for ln in range(1, 5):
                no_pad = radio_score.vary_sfx(base_clip, "Nevzat", 1, ln, cue, max_jitter_ms=0.0)
                ratio = len(no_pad) / len(base_clip)
                self.assertTrue(0.94 <= ratio <= 1.06, f"{cue} ratio={ratio}")

        # 4. Space matching early reflections (`wood_room`, `stone_corridor`, `exterior_open`, `harbor_open`, `small_cabin`).
        impulse = np.zeros(round(0.05 * radio_score.SR), dtype=np.float32)
        impulse[10:90] = 0.09 * np.hanning(80).astype(np.float32)
        dry_left = radio_score.apply_space_to_sfx(impulse, "none", pan=-0.22)
        dry_right = radio_score.apply_space_to_sfx(impulse, "none", pan=0.22)
        self.assertEqual(len(dry_left), len(impulse))
        self.assertGreater(float(np.sum(dry_left[:, 0] ** 2)), float(np.sum(dry_left[:, 1] ** 2)) * 1.35)
        self.assertGreater(float(np.sum(dry_right[:, 1] ** 2)), float(np.sum(dry_right[:, 0] ** 2)) * 1.35)

        tail_energy = {}
        for sp in ("wood_room", "stone_corridor", "exterior_open", "harbor_open", "small_cabin"):
            placed = radio_score.apply_space_to_sfx(impulse, sp, pan=0.22)
            self.assertGreater(len(placed), len(impulse), sp)
            tail = placed[len(impulse) :]
            tail_energy[sp] = float(np.sum(tail ** 2))
            self.assertGreater(tail_energy[sp], 1e-8, sp)
        self.assertGreater(tail_energy["stone_corridor"], tail_energy["exterior_open"] * 2.5)
        corridor_late = radio_score.apply_space_to_sfx(impulse, "stone_corridor", pan=0.0)[
            len(impulse) + round(0.025 * radio_score.SR) :
        ]
        self.assertGreater(float(np.sum(corridor_late ** 2)), 1e-8)

    def test_during_continuous_and_intra_line_valley_aligned_foley_and_zamanlama(self):
        import numpy as np
        from radio_score import SR
        from radio_studio import find_speech_valleys, score

        total_s = 10.2
        total_frames = round(total_s * SR)
        voice = np.zeros(total_frames, dtype=np.float32)

        def fill_speech(t0_s, t1_s, freq=145.0, amp=0.14):
            i0, i1 = round(t0_s * SR), round(t1_s * SR)
            t = np.arange(i1 - i0, dtype=np.float32) / SR
            env = np.ones_like(t)
            f = min(round(0.015 * SR), len(t) // 4)
            if f > 1:
                env[:f] = np.linspace(0.0, 1.0, f, dtype=np.float32)
                env[-f:] = env[:f][::-1]
            voice[i0:i1] = amp * np.sin(2.0 * np.pi * freq * t) * env

        # Line 1 [0.30s .. 3.70s]: continuous speech while walking down corridor (`steps_corridor`).
        fill_speech(0.30, 3.70, freq=135.0)

        # Line 2 [4.20s .. 7.20s]: clause 1 [4.20..4.70], 90 ms micro-stop [4.70..4.79] (< 160 ms, ignored!),
        # clause 1b [4.79..5.35], 230 ms natural clause valley [5.35..5.58] (>= 200 ms!), clause 2 [5.58..7.20].
        fill_speech(4.20, 4.70, freq=150.0)
        fill_speech(4.79, 5.35, freq=150.0)
        fill_speech(5.58, 7.20, freq=148.0)

        # Line 3 [7.60s .. 9.40s]: unbroken speech (only an 80 ms micro-dip [8.30..8.38], no >= 160 ms valley).
        fill_speech(7.60, 8.30, freq=160.0)
        fill_speech(8.38, 9.40, freq=160.0)

        # Verify valley detector precision directly on Line 2 and Line 3 slices.
        l2_valleys = find_speech_valleys(voice[round(4.20 * SR) : round(7.20 * SR)], sr=SR, min_ms=160, thresh_db=-44.0)
        self.assertEqual(len(l2_valleys), 1)
        v0_ms = 4200 + 1000.0 * l2_valleys[0][0] / SR
        v1_ms = 4200 + 1000.0 * l2_valleys[0][1] / SR
        self.assertAlmostEqual(v0_ms, 5350.0, delta=18.0)
        self.assertAlmostEqual(v1_ms, 5580.0, delta=18.0)
        self.assertEqual(find_speech_valleys(voice[round(7.60 * SR) : round(9.40 * SR)], sr=SR), [])

        stereo_voice = np.stack([voice, voice], axis=1)
        rows = [
            {
                "line": 1,
                "scene": 1,
                "mode": "scene",
                "space": "stone_corridor",
                "start_frame": round(0.30 * SR),
                "end_frame": round(3.70 * SR),
                "start_ms": 300,
                "end_ms": 3700,
                "during": "steps_corridor",
                "after": "none",
            },
            {
                "line": 2,
                "scene": 1,
                "mode": "scene",
                "space": "wood_room",
                "start_frame": round(4.20 * SR),
                "end_frame": round(7.20 * SR),
                "start_ms": 4200,
                "end_ms": 7200,
                "during": "pages_rapid",
                "after": "none",
            },
            {
                "line": 3,
                "scene": 1,
                "mode": "scene",
                "space": "small_cabin",
                "start_frame": round(7.60 * SR),
                "end_frame": round(9.40 * SR),
                "start_ms": 7600,
                "end_ms": 9400,
                "during": "lock_click",
                "after": "none",
            },
        ]
        mixed, offset_ms, events = score(stereo_voice, rows, "kapali", "FoleyTest", 0, voice_mono=voice)
        self.assertEqual(offset_ms, 0)
        foley_only = mixed - stereo_voice
        during_events = [e for e in events if e.get("when") == "during"]
        self.assertEqual(len(during_events), 3)

        # 1) Continuous `steps_corridor`: starts at 300 + 80 = 380 ms, runs across line to 3700 ms, stereo panned, cosine faded.
        ev1, ev2, ev3 = during_events
        self.assertEqual((ev1["cue"], ev1["aligned"], ev1["start_ms"], ev1["end_ms"]), ("steps_corridor", "continuous", 380, 3700))
        seg1 = foley_only[round(0.38 * SR) : round(3.70 * SR)]
        self.assertGreater(float(np.mean(seg1 ** 2)), 1e-7)
        #Stereo pan != 0 -> Left and Right energy differ.
        self.assertNotAlmostEqual(float(np.mean(seg1[:, 0] ** 2)), float(np.mean(seg1[:, 1] ** 2)), places=7)
        # 80 ms cosine fade-in: first 12 ms energy is far gentler than steady body.
        self.assertLess(float(np.mean(seg1[: round(0.012 * SR)] ** 2)), float(np.mean(seg1[round(0.20 * SR) : round(1.50 * SR)] ** 2)) * 0.15)
        # Looped smoothly into the second half of the 3.4s line (longer than single 1.8s clip).
        self.assertGreater(float(np.mean(seg1[round(2.00 * SR) : round(3.10 * SR)] ** 2)), 1e-7)

        # 2) Valley-aligned `pages_rapid`: snaps cleanly into the [5350..5580 ms] >= 200 ms clause pause!
        self.assertEqual((ev2["cue"], ev2["aligned"]), ("pages_rapid", "valley"))
        self.assertTrue(5340 <= ev2["start_ms"] <= 5560, ev2)
        self.assertGreater(ev2["end_ms"], ev2["start_ms"] + 120)
        pre_valley_foley = float(np.max(np.abs(foley_only[round(4.20 * SR) : round(5.33 * SR)])))
        in_valley_foley = float(np.sqrt(np.mean(foley_only[round(5.35 * SR) : round(5.58 * SR)] ** 2)))
        self.assertEqual(pre_valley_foley, 0.0)
        self.assertGreater(in_valley_foley, 0.004)

        # 3) Fallback `lock_click`: no >= 160 ms valley -> subtle -9.5 dB mid-line placement.
        self.assertEqual((ev3["cue"], ev3["aligned"]), ("lock_click", "fallback"))
        self.assertTrue(7650 <= ev3["start_ms"] <= 9200, ev3)
        fb_peak = float(np.max(np.abs(foley_only[round(7.60 * SR) : round(9.50 * SR)])))
        valley_peak = float(np.max(np.abs(foley_only[round(5.35 * SR) : round(5.58 * SR)])))
        self.assertGreater(fb_peak, 0.004)
        self.assertLess(fb_peak, valley_peak * 0.75)

    def test_end_to_end_render_studio_with_during_foley_and_yapim_override(self):
        import subprocess
        import numpy as np
        import pilot_mix
        from radio_score import SR
        from radio_studio import audio, digest, render_studio, write
        from test_radio_mix import tone

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            lines = [
                {
                    "character": "Nevzat",
                    "speaker": "A",
                    "perspective": "scene",
                    "before": "none",
                    "pause_ms": 350,
                    "text": "Taş koridorun sonundaki arşiv odasına doğru sessizce yürüyorum.",
                    "after": "none",
                },
                {
                    "character": "Ali",
                    "speaker": "B",
                    "perspective": "scene",
                    "before": "none",
                    "pause_ms": 400,
                    "text": "Başkomserim şu eski dosyaya bakın, sayfaların arasında bir mektup kalmış.",
                    "after": "door_creak_open",
                },
            ]
            tone(d / "01-01.pcm", 0.15, seconds=2.6)
            tone(d / "01-02.pcm", 0.15, seconds=2.8)
            scenes = [{"ambience": "station", "space": "stone_corridor", "lines": lines}]
            write(
                d / "senaryo.json",
                {"title": "Koridor Arşivi", "adaptation": "lock-p1", "scenes": scenes, "theme": "polisiye"},
            )
            pilot_mix.render(scenes, d, d)

            meta = json.loads((d / "kayitlar.json").read_text(encoding="utf8"))
            total_frames = len(audio(d / "pilot.mp3"))
            dry = np.zeros(total_frames, dtype=np.float32)

            # Take 0: continuous spoken line; Take 1: two clauses separated by a 240 ms pause valley!
            a0, b0 = meta["takes"][0]["start"], meta["takes"][0]["end"]
            t0 = np.arange(b0 - a0, dtype=np.float32) / SR
            dry[a0:b0] = 0.15 * np.sin(2.0 * np.pi * 132.0 * t0)

            a1, b1 = meta["takes"][1]["start"], meta["takes"][1]["end"]
            t1 = np.arange(b1 - a1, dtype=np.float32) / SR
            dry[a1:b1] = 0.15 * np.sin(2.0 * np.pi * 148.0 * t1)
            gap_start = a1 + round(1.10 * SR)
            gap_end = gap_start + round(0.24 * SR)  # 240 ms >= 160 ms intra-line clause pause
            dry[gap_start:gap_end] = 0.0

            dry_flac = d / "dry_voices.flac"
            pcm16 = np.clip(np.round(dry * 32767.0), -32768, 32767).astype("<i2")
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-nostdin",
                    "-f",
                    "s16le",
                    "-ar",
                    str(SR),
                    "-ac",
                    "1",
                    "-i",
                    "pipe:0",
                    str(dry_flac),
                ],
                input=pcm16.tobytes(),
                check=True,
            )
            meta["dry_voices_sha256"] = digest(dry_flac)
            meta["script_sha256"] = digest(d / "senaryo.json")
            write(d / "kayitlar.json", meta)

            # Supply `during` cue overrides via local yapim.json without touching locked senaryo.json sha256!
            write(
                d / "yapim.json",
                {
                    "complete": True,
                    "theme": "polisiye",
                    "adaptation": "lock-p1",
                    "episodes": {
                        "1": {
                            "events": [
                                {
                                    "scene": 1,
                                    "line": 1,
                                    "during": "steps_wood",
                                    "text": lines[0]["text"],
                                },
                                {
                                    "scene": 1,
                                    "line": 2,
                                    "during": "pages_rapid",
                                    "text": lines[1]["text"],
                                },
                            ]
                        }
                    },
                },
            )

            report = render_studio(d)
            self.assertEqual(report["source_stem"], "dry_voices.flac")
            self.assertTrue(-19 < report["master"]["LUFS"] < -13)
            self.assertLess(report["master"]["dBTP"], 0)

            zamanlama = json.loads((d / "zamanlama.json").read_text(encoding="utf8"))
            self.assertEqual(zamanlama["lines"][0]["during"], "steps_wood")
            self.assertEqual(zamanlama["lines"][1]["during"], "pages_rapid")
            during_ev = [e for e in zamanlama["events"] if e.get("when") == "during"]
            self.assertEqual([(e["cue"], e["aligned"]) for e in during_ev], [("steps_wood", "continuous"), ("pages_rapid", "valley")])
            offset_ms = zamanlama["offset_ms"]
            expected_valley_start = offset_ms + round(1000 * gap_start / SR)
            expected_valley_end = offset_ms + round(1000 * gap_end / SR)
            self.assertTrue(
                expected_valley_start - 15 <= during_ev[1]["start_ms"] <= expected_valley_end,
                (during_ev[1], expected_valley_start, expected_valley_end),
            )

    def test_player_multitrack_timeline_foley_music_overlap_and_yapim_helper(self):
        import re
        from radio_player import player
        from radio_profiles import apply_production_cues, validate_production_settings
        from radio_studio import write

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "pilot.mp3").write_bytes(b"ID3-pilot-test")
            (d / "radyo.mp3").write_bytes(b"ID3-radyo-test")

            script = {
                "title": "Gece İskelesi",
                "adaptation": "adapt-p2-lock",
                "theme": "polisiye",
                "complete": False,
                "episode": {"number": 2},
                "scenes": [
                    {
                        "id": "oda",
                        "ambience": "room",
                        "space": "wood_room",
                        "music_mode": "drone",
                        "lines": [
                            {
                                "character": "Watson",
                                "speaker": "N",
                                "perspective": "narration",
                                "before": "paper",
                                "during": "steps_wood",
                                "after": "none",
                                "text": "O akşam defterimi açıp eski notlara baktım.",
                            },
                            {
                                "character": "Holmes",
                                "speaker": "A",
                                "perspective": "scene",
                                "before": "none",
                                "during": "pages_rapid",
                                "after": "lock_click",
                                "music_cue": "sting_reveal",
                                "text": "Şu zarfın üzerindeki Prag damgasını görüyor musunuz?",
                            },
                            {
                                "character": "Watson",
                                "speaker": "B",
                                "perspective": "scene",
                                "before": "knock",
                                "during": "none",
                                "after": "none",
                                "text": "Bir dakika Holmes, mühür kırılmış!",
                            },
                        ],
                    },
                    {
                        "id": "koridor",
                        "ambience": "station",
                        "space": "stone_corridor",
                        "music_mode": "tension",
                        "lines": [
                            {
                                "character": "Watson",
                                "speaker": "B",
                                "perspective": "inner",
                                "before": "none",
                                "during": "none",
                                "after": "none",
                                "music_cue": "cut_to_silence",
                                "text": "İçimden bir ses kapının ardında birinin beklediğini söylüyordu.",
                            }
                        ],
                    },
                ],
            }
            offset = 1350
            rows = [
                {
                    "line": 1,
                    "scene": 1,
                    "name": "Watson",
                    "mode": "narration",
                    "space": "wood_room",
                    "boundary": "tek",
                    "start_ms": 200,
                    "end_ms": 2200,
                    "before": "paper",
                    "during": "steps_wood",
                    "after": "none",
                },
                {
                    "line": 2,
                    "scene": 1,
                    "name": "Holmes",
                    "mode": "scene",
                    "space": "wood_room",
                    "boundary": "tek",
                    "start_ms": 3050,  # 850 ms >= 580 ms pause-swell gap after Line 1!
                    "end_ms": 5400,
                    "before": "none",
                    "during": "pages_rapid",
                    "after": "lock_click",
                },
                {
                    "line": 3,
                    "scene": 1,
                    "name": "Watson",
                    "mode": "scene",
                    "space": "wood_room",
                    "boundary": "ayrı",
                    "start_ms": 5240,  # -160 ms interruption overlap (< prev_end_ms 5400)!
                    "end_ms": 6700,
                    "before": "knock",
                    "during": "none",
                    "after": "none",
                },
                {
                    "line": 4,
                    "scene": 2,
                    "name": "Watson",
                    "mode": "inner",
                    "space": "stone_corridor",
                    "boundary": "tahmini",
                    "start_ms": 7100,  # 400 ms (< 580 ms, not a pause swell)
                    "end_ms": 9400,
                    "before": "none",
                    "during": "none",
                    "after": "none",
                },
            ]
            events = [
                {"line": 1, "when": "before", "cue": "paper", "start_ms": 1150, "end_ms": 1550},
                {
                    "line": 1,
                    "when": "during",
                    "cue": "steps_wood",
                    "aligned": "continuous",
                    "start_ms": 1630,
                    "end_ms": 3550,
                },
                {
                    "line": 2,
                    "when": "during",
                    "cue": "pages_rapid",
                    "aligned": "valley",
                    "start_ms": 5200,
                    "end_ms": 5580,
                },
                {"line": 2, "after": "lock_click", "variant": 1, "start_ms": 6830},
                {"line": 2, "when": "music", "cue": "sting_reveal", "start_ms": 4400, "end_ms": 5900},
                {"line": 3, "when": "music", "cue": "sting_bridge", "start_ms": 8050, "end_ms": 9200},
                {"line": 4, "when": "music", "cue": "theme_enter", "start_ms": 8300, "end_ms": 9800},
                {"line": 4, "when": "music", "cue": "cut_to_silence", "start_ms": 10750, "end_ms": 10870},
            ]
            write(d / "zamanlama.json", {"lines": rows, "events": events, "offset_ms": offset})
            report = {"duration_s": 12.5, "music": "polisiye", "listen": [{"line": 3, "notes": ["Perde kontrolü"]}]}

            player(d, script, rows, report, offset)
            html_doc = (d / "dinle.html").read_text(encoding="utf-8")

            # Offline self-contained guarantee (zero external URLs / CDNs) + base64 embedded tracks <= 240s.
            self.assertNotIn("http://", html_doc)
            self.assertNotIn("https://", html_doc)
            self.assertIn("data:audio/mpeg;base64,", html_doc)
            self.assertIn('id="mix"', html_doc)
            self.assertIn('id="base"', html_doc)
            self.assertIn('id="playhead"', html_doc)

            # 3 distinct visual tracks: voice/perspective, foley, music/pauses.
            for track_name in ("voice", "foley", "music"):
                self.assertIn(f'data-track="{track_name}"', html_doc)

            # Track 1: narration, scene, inner perspectives + overlap strictly on Line 3.
            for persp in ("narration", "scene", "inner"):
                self.assertIn(f'data-perspective="{persp}"', html_doc)
            self.assertRegex(html_doc, r'data-line="3"[^>]*data-overlap="1"')
            for non_ov in (1, 2, 4):
                self.assertRegex(html_doc, rf'data-line="{non_ov}"[^>]*data-overlap="0"')

            # Track 2: before (explicit `paper` + row-derived `knock`), during (`continuous` vs `valley`), after (`lock_click`).
            self.assertRegex(html_doc, r'data-when="before" data-cue="paper"')
            self.assertRegex(html_doc, r'data-when="before" data-cue="knock"')
            self.assertRegex(html_doc, r'data-when="during" data-cue="steps_wood" data-aligned="continuous"')
            self.assertRegex(html_doc, r'data-when="during" data-cue="pages_rapid" data-aligned="valley"')
            self.assertRegex(html_doc, r'data-when="after" data-cue="lock_click"')

            # Track 3: music cues, scene space/music_mode pills, and >=580 ms pause-swell gap (850 ms only).
            for m_cue in ("sting_reveal", "sting_bridge", "theme_enter", "cut_to_silence"):
                self.assertIn(f'data-when="music" data-cue="{m_cue}"', html_doc)
            self.assertIn('data-space="wood_room" data-music-mode="drone"', html_doc)
            self.assertIn('data-space="stone_corridor" data-music-mode="tension"', html_doc)
            self.assertIn('data-gap-ms="850"', html_doc)
            self.assertNotIn('data-gap-ms="400"', html_doc)

            # `.yapim.json` collapsible draft helper metadata maps Scene 2 Line 1 (global #4) to scene=2, line=1.
            self.assertIn('id="yapim-helper"', html_doc)
            for ctrl in ("draft-line", "draft-before", "draft-during", "draft-after", "draft-note", "draft-json"):
                self.assertIn(f'id="{ctrl}"', html_doc)
            match = re.search(r"draftMeta=(\{.*?\});", html_doc)
            self.assertIsNotNone(match)
            meta_obj = json.loads(match.group(1))
            self.assertEqual(meta_obj["episode"], "2")
            self.assertEqual(meta_obj["adaptation"], "adapt-p2-lock")
            self.assertEqual((meta_obj["lines"][3]["scene"], meta_obj["lines"][3]["line"]), (2, 1))

            # Simulated export from `draftMeta` validates cleanly via `validate_production_settings` & `apply_production_cues`.
            target = meta_obj["lines"][3]
            exported_yapim = {
                "complete": meta_obj["complete"],
                "theme": meta_obj["theme"],
                "adaptation": meta_obj["adaptation"],
                "episodes": {
                    meta_obj["episode"]: {
                        "events": [
                            {
                                "scene": target["scene"],
                                "line": target["line"],
                                "during": "steps_corridor",
                                "after": "door_close",
                                "text": target["text"],
                            }
                        ],
                        "notes": [{"scene": target["scene"], "line": target["line"], "character": target["speaker"], "note": "Vurgu"}],
                    }
                },
            }
            validate_production_settings(exported_yapim)
            script_copy = json.loads(json.dumps(script))
            apply_production_cues(script_copy, exported_yapim)
            self.assertEqual(script_copy["scenes"][1]["lines"][0]["during"], "steps_corridor")
            self.assertEqual(script_copy["scenes"][1]["lines"][0]["after"], "door_close")

            # Over 240s keeps external relative MP3 links instead of base64 embedding.
            report["duration_s"] = 245.0
            player(d, script, rows, report, offset)
            long_html = (d / "dinle.html").read_text(encoding="utf-8")
            self.assertNotIn("data:audio/mpeg;base64,", long_html)
            self.assertIn('["pilot.mp3", "radyo.mp3"]', json.dumps(json.loads(re.search(r"files=(\[.*?\])", long_html).group(1))))

    def test_player_strict_xss_and_script_breakout_escaping(self):
        import re
        from radio_player import player

        hostile_speaker = '</script><script>alert("spk")</script><img src=x onerror=alert(1)>'
        hostile_text = 'Merhaba "</button><svg onload=alert(2)> & \u2028\u2029 <!--'
        hostile_note = "</script><b onmouseover=alert(3)>tını</b>"
        hostile_cue = '"><script>alert(4)</script>'
        hostile_space = "' onclick='alert(5)"
        hostile_title = '<script>alert("title")</script> & "Oyun"'

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "pilot.mp3").write_bytes(b"mp3")
            (d / "radyo.mp3").write_bytes(b"mp3")
            script = {
                "title": hostile_title,
                "adaptation": "</script><script>alert(9)</script>",
                "theme": "dram",
                "scenes": [
                    {
                        "id": "s1",
                        "ambience": "room",
                        "space": hostile_space,
                        "music_mode": hostile_cue,
                        "lines": [
                            {
                                "character": hostile_speaker,
                                "speaker": "A",
                                "perspective": "scene",
                                "before": hostile_cue,
                                "during": hostile_cue,
                                "after": hostile_cue,
                                "text": hostile_text,
                            }
                        ],
                    }
                ],
            }
            rows = [
                {
                    "line": 1,
                    "scene": 1,
                    "name": hostile_speaker,
                    "mode": "scene",
                    "space": hostile_space,
                    "boundary": "tek",
                    "start_ms": 100,
                    "end_ms": 1800,
                    "before": hostile_cue,
                    "during": hostile_cue,
                    "after": hostile_cue,
                }
            ]
            events = [
                {"line": 1, "when": "during", "cue": hostile_cue, "aligned": hostile_space, "start_ms": 300, "end_ms": 900},
                {"line": 1, "when": "music", "cue": hostile_cue, "start_ms": 400, "end_ms": 1100},
            ]
            report = {"duration_s": 4.0, "listen": [{"line": 1, "notes": [hostile_note]}]}

            player(d, script, rows, report, offset=0, events=events)
            raw = (d / "dinle.html").read_text(encoding="utf-8")

            # Must contain exactly ONE <script> opening and ONE </script> closing tag (zero breakout!).
            self.assertEqual(len(re.findall(r"<script\b", raw, flags=re.I)), 1)
            self.assertEqual(len(re.findall(r"</script", raw, flags=re.I)), 1)

            # Zero unescaped hostile tags or HTML comments anywhere in raw HTML.
            for forbidden in (
                "<script>alert",
                "<img ",
                "<svg ",
                "<b onmouseover=",
                "<!--",
            ):
                self.assertNotIn(forbidden, raw)

            # Parse full DOM with HTMLParser: zero injected tags and zero inline `on*` attributes on any element!
            from html.parser import HTMLParser

            parsed_tags = []
            event_attrs = []

            class AuditParser(HTMLParser):
                def handle_starttag(self, tag, attrs):
                    parsed_tags.append(tag.lower())
                    for k, _ in attrs:
                        if k and k.lower().startswith("on"):
                            event_attrs.append((tag, k))

            AuditParser().feed(raw)
            self.assertEqual(parsed_tags.count("script"), 1)
            self.assertNotIn("img", parsed_tags)
            self.assertNotIn("svg", parsed_tags)
            self.assertEqual(event_attrs, [])

            # Embedded JSON inside <script> round-trips every hostile string losslessly.
            meta_match = re.search(r"draftMeta=(\{.*?\});", raw)
            self.assertIsNotNone(meta_match)
            parsed_meta = json.loads(meta_match.group(1))
            self.assertEqual(parsed_meta["adaptation"], "</script><script>alert(9)</script>")
            self.assertEqual(parsed_meta["lines"][0]["speaker"], hostile_speaker)
            self.assertEqual(parsed_meta["lines"][0]["text"], hostile_text)

