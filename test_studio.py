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
