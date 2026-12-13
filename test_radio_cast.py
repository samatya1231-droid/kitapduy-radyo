import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import pilot
import pilot_gemini
import radio_episode
from radio_cast import CastStore, bind_cast, cast_file, persist_cast


def drama(names, delivery):
    roles = dict(zip(("A", "B"), names))
    return {"title": "Mektup", "cast": {slot: {"name": name, "delivery": delivery} for slot, name in roles.items()},
            "scenes": [{"id": "oda", "ambience": "room", "lines": [
                {"character": name, "direction": "Kapıya bak.", "text": "Kim geldi?",
                 "before": "none", "pause_ms": 500} for name in [*names, "Anlatıcı"]]}]}


class SeriesTests(unittest.TestCase):
    def test_cast_by_role_and_not_position(self):
        def typed(names, kinds):
            script = drama(names, "Sakin konuş.")
            for role, kind in zip(script["cast"].values(), kinds):
                role["voice_type"] = kind
            return pilot_gemini._prepare_performances(script)

        first, roster = bind_cast(typed(["Holmes", "Watson"], ["male", "male"]), None, "model")
        self.assertEqual(first["recording"]["voices"], {"A": "Orus", "B": "Charon", "N": "Schedar"})
        second, roster = bind_cast(typed(["Watson", "Holmes"], ["male", "male"]), roster, "model")
        self.assertEqual(second["recording"]["voices"]["B"], "Orus")
        third, _ = bind_cast(typed(["Bennett", "Edith"], ["male", "female"]), roster, "model")
        self.assertEqual(third["recording"]["voices"]["A"], "Fenrir")
        self.assertEqual(third["recording"]["voices"]["B"], "Kore")
        with self.assertRaisesRegex(ValueError, "çelişiyor"):
            bind_cast(typed(["Holmes"], ["female"]), roster, "model")
        with self.assertRaisesRegex(ValueError, "ses türü"):
            typed(["Holmes"], ["Orus"])

    def test_known_roles_get_priority_and_never_spill_into_wrong_pool(self):
        from radio_cast import VOICE_POOLS
        script = drama(["Yolcu", "Edith"], "Sakin konuş.")
        script["cast"]["B"]["voice_type"] = "female"
        script = pilot_gemini._prepare_performances(script)
        play, _ = bind_cast(script, None, "model")
        self.assertEqual(play["recording"]["voices"]["B"], "Kore")
        full = {"model": "model", "narrator": "Schedar", "actors": [
            {"name": f"Rol {i}", "voice": voice, "delivery": "Kısa konuş."}
            for i, voice in enumerate(VOICE_POOLS["female"])]}
        with self.assertRaisesRegex(ValueError, "ayrı bir ses kalmadı"):
            bind_cast(script, full, "model")

    def test_separate_runners_files_role_order_model_and_newcomer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stories = root / "stories"
            stories.mkdir()
            for filename in ("mektup", "devam", "final"):
                (stories / (filename + ".txt")).write_text(filename, encoding="utf-8")
            episodes = [("mektup", ("Ayşe", "Cem"), "Sakin söyle."),
                        ("devam", ("Ali", "AYŞE"), "Hızlı konuş."),
                        ("final", ("Cem", "Ali"), "Ağır konuş.")]
            heard = []
            for i, (filename, names, delivery) in enumerate(episodes):
                out = root / f"out-{i}"
                with patch.object(pilot, "ROOT", root), patch.dict(pilot.os.environ, {
                        "PILOT_TTS_MODEL": f"model-{i}"}), patch.object(pilot_gemini, "request_json",
                        return_value=drama(names, delivery)) as writer, patch.object(
                        pilot, "speak", return_value=b"12") as tts, patch.object(pilot, "verify"), patch.object(pilot, "render"):
                    pilot.run(filename + ".txt", 2, False, root / f"state-{i}", out, series="mektup" if i else "")
                if i:
                    self.assertIn("Ayşe", writer.call_args.args[1])
                # The character keeps their delivery, voice and model across
                # episodes even as the preceding question changes their intent.
                heard.append([(c.args[1].partition(" Ses rengini koru.")[0], c.args[2], c.args[3])
                              for c in tts.call_args_list])
                if i == 1:
                    data = json.loads((out / "senaryo.json").read_text(encoding="utf-8"))
                    self.assertEqual(data["scenes"][0]["lines"][1]["character"], "Ayşe")
            self.assertEqual(heard[0][0], heard[1][1])
            self.assertEqual(heard[0][1], heard[2][0])
            self.assertEqual(heard[1][0], heard[2][1])
            self.assertEqual(heard[0][2], heard[2][2])
            self.assertEqual(len({entry[1] for entry in [*heard[0], heard[1][0]]}), 4)
            self.assertEqual(heard[1][1], ("Sakin söyle. Kapıya bak.", "Kore", "model-0"))

    def test_legacy_recording_seeds_roster_and_conflicts_preserve_audio(self):
        script = pilot_gemini._prepare_performances(drama(["Ayşe", "Cem"], "Sakin."))
        script["recording"] = {"model": "original", "voices": {"A": "Charon", "B": "Kore", "N": "Aoede"}}
        result, roster = bind_cast(script, None, "changed", recorded=True)
        self.assertEqual(result, script)
        self.assertEqual((roster["model"], roster["actors"][0]["voice"]), ("original", "Charon"))
        roster["actors"][0]["voice"] = "Leda"
        with self.assertRaisesRegex(ValueError, "çelişiyor"):
            bind_cast(script, roster, "changed", recorded=True)

    def test_concurrent_first_writers_keep_winning_cast(self):
        script = pilot_gemini._prepare_performances(drama(["Cem", "Ayşe"], "Sakin."))
        other = pilot_gemini._prepare_performances(drama(["Ayşe", "Cem"], "Ağır konuş."))
        with tempfile.TemporaryDirectory() as tmp:
            store = CastStore(Path(tmp), "mektup")
            snapshot = store.load()
            winner = persist_cast(store, other, "first-model", snapshot, recorded=False)
            result = persist_cast(store, script, "second-model", snapshot, recorded=False)
            self.assertEqual(result["recording"]["voices"]["B"], winner["recording"]["voices"]["A"])
            self.assertEqual(result["recording"]["model"], "first-model")
            self.assertEqual(result["cast"]["B"]["delivery"], "Ağır konuş.")
            self.assertEqual(len(store.load()[0]["actors"]), 2)

    def test_failed_cast_save_resumes_without_rewriting_or_recording_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories/oyun.txt").write_text("Mektup.", encoding="utf-8")
            args = ("oyun.txt", 2, False, root / "state", root / "out")
            with patch.object(pilot, "ROOT", root), patch.object(pilot_gemini, "request_json",
                    return_value=drama(["Ayşe"], "Sakin.")) as writer, patch.object(
                    pilot, "speak", return_value=b"12") as speak, patch.object(pilot, "verify"), patch.object(pilot, "render"):
                with patch.object(CastStore, "commit", side_effect=RuntimeError("depo meşgul")):
                    with self.assertRaisesRegex(RuntimeError, "depo meşgul"):
                        pilot.run(*args)
                speak.assert_not_called()
                pilot.run(*args, resume=True)
                writer.assert_called_once()
                self.assertEqual(speak.call_count, 2)
                self.assertTrue((root / "kadrolar/oyun.json").is_file())

    def test_long_next_episode_uses_cast_in_plan_and_shared_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories/oyun.txt").write_text("Giriş\n=== BÖLÜM ===\nDönüş", encoding="utf-8")
            first = pilot_gemini._prepare_performances(drama(["Ayşe", "Cem"], "Sakin."))
            store = CastStore(root, "oyun")
            persist_cast(store, first, "gemini-3.8-flash-tts", store.load(), recorded=False)
            raw = drama(["Cem", "Ayşe"], "Hızlan.")
            plan = {"title": "Dönüş", "cast": raw["cast"], "beats": ["Olay"] * 5}
            def write(model, guide, source, schema):
                if "beats" in schema["properties"]:
                    self.assertIn("Ayşe", guide)
                    return plan
                lines = []
                nuances = ("Şüpheyle sor.", "Aceleyle yanıtla.", "Sesini alçaltmadan dur.",
                           "İtiraz ederek kes.", "Yumuşayarak devam et.", "Kararlıca uyar.",
                           "Şaşırarak dön.", "Gülümseyerek takıl.", "Gerginlikle bekle.", "Sakinleşerek bitir.")
                for i in range(10):
                    line = raw["scenes"][0]["lines"][i % 2]
                    lines.append({**line, "direction": f"Kapıya bak. {nuances[i]}",
                                  "pause_ms": 100, "text": "gel " * 32})
                return {"ambience": "room", "lines": lines}
            with patch.object(pilot, "ROOT", root), patch.object(radio_episode, "request_json", side_effect=write), patch.object(
                    pilot, "speak_dialogue", side_effect=RuntimeError("kayıt sınırı")) as speak:
                with self.assertRaisesRegex(RuntimeError, "kayıt sınırı"):
                    pilot.run("oyun.txt", 15, False, root / "state", root / "out", episode=2)
            turns, voices, model = speak.call_args.args
            self.assertEqual(model, "gemini-3.8-flash-tts")
            self.assertEqual([(line["character"], voices[line["speaker"]]) for line in turns[:2]],
                             [("Cem", "Charon"), ("Ayşe", "Kore")])
            self.assertTrue(all(line["direction"].startswith("Sakin. Kapıya bak.") for line in turns))
            self.assertNotEqual(turns[0]["direction"], turns[1]["direction"])

    def test_github_storage_create_read_update_and_permission_failure(self):
        roster = {"model": "test", "narrator": "Aoede", "actors": []}
        def failure(status):
            return HTTPError("https://api.github.com", status, "", {}, io.BytesIO(b""))
        def response(payload):
            return io.BytesIO(json.dumps(payload).encode())
        encoded = base64.b64encode(json.dumps(roster).encode()).decode()
        replies = [failure(404), response({}), response({"content": encoded, "sha": "first-version"}),
                   failure(409), failure(403)]
        with patch.dict(pilot.os.environ, {"PILOT_CAST_BRANCH": "main", "PILOT_CAST_TOKEN": "test",
                        "GITHUB_REPOSITORY": "example/radio"}), patch("radio_cast.urlopen", side_effect=replies) as api:
            store = CastStore(Path("."), "Bir Kitap")
            self.assertEqual(store.load(), (None, None))
            self.assertTrue(store.commit(roster, None))
            self.assertEqual(store.load(), (roster, "first-version"))
            self.assertFalse(store.commit(roster, "first-version"))
            self.assertEqual(json.loads(api.call_args.args[0].data)["sha"], "first-version")
            with self.assertRaisesRegex(RuntimeError, "403"):
                store.commit(roster, "first-version")
            self.assertEqual(api.call_args_list[0].args[0].full_url,
                             "https://api.github.com/repos/example/radio/contents/kadrolar/bir%20kitap.json?ref=main")

    def test_distinct_series_and_safe_paths(self):
        self.assertEqual(cast_file("İSKELE"), cast_file("iskele"))
        self.assertNotEqual(cast_file("bir/kitap"), cast_file("iki/kitap"))
        self.assertEqual(cast_file("Ayşe'nin Mektubu (1)"), cast_file("ayşe'nin mektubu (1)"))
        for key in ("../other", "a//b", ".github/test", "/root", "a\\..\\b"):
            with self.assertRaises(ValueError):
                cast_file(key)

    def test_six_character_archetype_casting_persistence_and_multi_pair_scenes(self):
        from pilot_mix import _cast_gains
        from radio_cast import ARCHETYPE_POOLS, VOICE_POOLS, cast_hint, validate_roster

        specs = [
            ("A", "Nevzat", "male", "male_authority_baritone", "Ölçülü konuş.",
             "Kırk beş yaşında, hafif yorgun, tok ve kararlı bariton."),
            ("B", "Ali", "male", "male_young_agile", "Hızlı ve atik konuş.",
             "Yirmi sekiz yaşında, çevik ve enerjik İstanbul ritmi."),
            ("C", "Zeynep", "female", "female_crisp_young", "Net ve keskin konuş.",
             "Otuz yaşında, berrak diksiyonlu, hazırcevap dedektif."),
            ("D", "Rıza", "male", "male_rough_older", "Kısık ve kuşkulu konuş.",
             "Altmış yaşında, hafif Karadeniz ritmli, pürüzlü yaşlı ses."),
            ("E", "Melahat", "female", "female_warm_mature", "Sıcak ve ağırbaşlı konuş.",
             "Elli beş yaşında, anaç, yumuşak ve sabırlı tını."),
            ("F", "Kemal", "male", "male_crisp_adult", "Resmî ve düzenli konuş.",
             "Kırk yaşında, ölçülü, ciddi ve düzgün telaffuzlu."),
        ]
        cast = {
            slot: {
                "name": name, "voice_type": vtype, "archetype": arch,
                "delivery": delivery, "vocal_persona": persona, "aliases": [], "profile": "",
            }
            for slot, name, vtype, arch, delivery, persona in specs
        }
        lines = [
            {"character": "Nevzat", "perspective": "scene", "text": "Kapıyı kim açtı?",
             "direction": "Sorgulayarak sor.", "before": "none", "pause_ms": 120},
            {"character": "Rıza", "perspective": "scene", "text": "Ben açtım amirim.",
             "direction": "Tereddütle yanıtla.", "before": "none", "pause_ms": 120},
            {"character": "Nevzat", "perspective": "scene", "text": "Saat kaçtı?",
             "direction": "Baskıyı artır.", "before": "none", "pause_ms": 120},
            {"character": "Zeynep", "perspective": "scene", "text": "Dosya masada yok.",
             "direction": "Araya girerek bildir.", "before": "none", "pause_ms": 120},
            {"character": "Nevzat", "perspective": "scene", "text": "Kim almış olabilir?",
             "direction": "Hızlıca sorgula.", "before": "none", "pause_ms": 120},
            {"character": "Melahat", "perspective": "scene", "text": "Çayları getirdim.",
             "direction": "Yumuşakça seslen.", "before": "none", "pause_ms": 120},
            {"character": "Kemal", "perspective": "scene", "text": "Sağ olun hanımefendi.",
             "direction": "Nazikçe karşılık ver.", "before": "none", "pause_ms": 400},
            {"character": "Ali", "perspective": "scene", "text": "Aşağıda biri bekliyor.",
             "direction": "Nefes nefese haber ver.", "before": "footsteps", "pause_ms": 400},
            {"character": "Anlatıcı", "perspective": "narration", "text": "Koridor sessizliğe gömüldü.",
             "direction": "Durgun ve derin anlat.", "before": "none", "pause_ms": 400},
        ]
        raw = {"title": "Altı Şüpheli", "cast": cast, "scenes": [
            {"id": "scene-01", "ambience": "room", "space": "wood_room", "music_mode": "tension", "lines": lines},
        ]}
        prepared = pilot_gemini._prepare_performances(raw)
        pilot.valid_script(prepared)

        with tempfile.TemporaryDirectory() as tmp:
            store = CastStore(Path(tmp), "alti-supheli")
            bound = persist_cast(store, prepared, pilot_gemini.DEFAULT_TTS_MODEL, store.load(), recorded=False)
            roster, _ = store.load()
            validate_roster(roster)
            voices = bound["recording"]["voices"]
            self.assertEqual(set(voices), {"A", "B", "C", "D", "E", "F", "N"})
            self.assertEqual(len(set(voices.values())), 7)
            for slot, _, _, arch, _, persona in specs:
                self.assertIn(voices[slot], ARCHETYPE_POOLS[arch])
                self.assertEqual(bound["cast"][slot]["archetype"], arch)
                self.assertEqual(bound["cast"][slot]["vocal_persona"], persona)
            hint = cast_hint(roster)
            self.assertIn("male_rough_older", hint)
            self.assertIn("Karadeniz ritmli", hint)

            # Returning characters swapped into new slots keep locked voices and vocal_persona.
            ep2 = {
                "title": "İkinci Gece",
                "cast": {
                    "A": {"name": "Rıza", "voice_type": "male", "delivery": "Farklı taslak.", "aliases": [], "profile": ""},
                    "D": {"name": "Melahat", "voice_type": "female", "delivery": "Başka taslak.", "aliases": [], "profile": ""},
                },
                "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                    {"character": "Rıza", "perspective": "scene", "text": "Geri geldim.",
                     "direction": "Çekinerek konuş.", "before": "none", "pause_ms": 150},
                    {"character": "Melahat", "perspective": "scene", "text": "Hoş geldin.",
                     "direction": "Rahatlayarak karşıla.", "before": "none", "pause_ms": 300},
                ]}],
            }
            ep2_bound, _ = bind_cast(pilot_gemini._prepare_performances(ep2), roster, pilot_gemini.DEFAULT_TTS_MODEL)
            self.assertEqual(ep2_bound["recording"]["voices"]["A"], voices["D"])
            self.assertEqual(ep2_bound["recording"]["voices"]["D"], voices["E"])
            self.assertIn("Karadeniz ritmli", ep2_bound["scenes"][0]["lines"][0]["direction"])
            self.assertIn("anaç, yumuşak", ep2_bound["scenes"][0]["lines"][1]["direction"])

        # recording_scenes groups A<->D, C<->A, and E<->F cleanly into 2-speaker takes.
        bound["take_policy"] = pilot.TAKE_POLICY
        takes = pilot.recording_scenes(bound, pilot_gemini.DEFAULT_TTS_MODEL)[0]["lines"]
        self.assertEqual([
            [t["speaker"] for t in take["turns"]] if "turns" in take else [take["speaker"]]
            for take in takes
        ], [["A", "D", "A"], ["C", "A"], ["E", "F"], ["B"], ["N"]])

        # speak_dialogue accepts any 2-speaker pair inside A..F.
        chunk = {"inlineData": {"mimeType": "audio/l16;rate=24000", "data": base64.b64encode(bytes(8)).decode()}}
        with patch.object(pilot_gemini, "generate_content",
                          return_value={"candidates": [{"content": {"parts": [chunk]}}]}) as tts_call:
            pilot_gemini.speak_dialogue(takes[0]["turns"], bound["recording"]["voices"])
        cfg = tts_call.call_args.args[1]["generationConfig"]["speechConfig"]["multiSpeakerVoiceConfig"]
        self.assertEqual([s["speaker"] for s in cfg["speakerVoiceConfigs"]], ["A", "D"])

        # pilot_mix._cast_gains keeps disjoint pair (E<->F) and solo speakers (B, N) independent of (A<->D/C<->A).
        with tempfile.TemporaryDirectory() as tmp:
            import math
            import sys
            from array import array
            d = Path(tmp)
            for idx, level in enumerate((0.26, 0.24, 0.04, 0.03, 0.14), 1):
                vals = array("h", (round(32767 * level * math.sin(2 * math.pi * 220 * i / 24000)) for i in range(4800)))
                if sys.byteorder != "little":
                    vals.byteswap()
                (d / f"01-{idx:02d}.pcm").write_bytes(vals.tobytes())
            gains = _cast_gains([{"lines": takes}], d)
            self.assertEqual(gains["A"], gains["D"])
            self.assertEqual(gains["C"], gains["A"])
            self.assertEqual(gains["E"], gains["F"])
            self.assertNotEqual(gains["E"], gains["A"])
            self.assertGreater(gains["E"], gains["A"])
            self.assertNotEqual(gains["B"], gains["A"])
            self.assertNotEqual(gains["N"], gains["A"])
        self.assertGreaterEqual(len(VOICE_POOLS["male"]), 10)
        self.assertGreaterEqual(len(VOICE_POOLS["female"]), 8)

    def test_large_same_gender_ensemble_exceeding_six_never_crashes_or_spills(self):
        from radio_cast import ARCHETYPE_POOLS, VOICE_POOLS

        roster = None
        male_voices = []
        for batch in range(2):
            cast = {
                slot: {
                    "name": f"Erkek {batch}-{idx}",
                    "voice_type": "male",
                    "archetype": "male_authority_baritone" if idx % 2 == 0 else "male_rough_older",
                    "delivery": "Kısa konuş.",
                    "aliases": [], "profile": "",
                }
                for idx, slot in enumerate(("A", "B", "C", "D", "E", "F"))
            }
            script = {"title": f"Ekip {batch}", "cast": cast, "scenes": [{"id": "s1", "ambience": "room", "lines": [
                {"character": cast["A"]["name"], "text": "Tamam.", "direction": "Onayla.", "before": "none", "pause_ms": 200}
            ]}]}
            bound, roster = bind_cast(pilot_gemini._prepare_performances(script), roster, "model")
            male_voices.extend(bound["recording"]["voices"][slot] for slot in ("A", "B", "C", "D", "E", "F"))
        self.assertEqual(len(male_voices), 12)
        self.assertEqual(len(set(male_voices)), 12)
        self.assertTrue(set(male_voices) <= set(VOICE_POOLS["male"]))
        self.assertNotIn("Schedar", male_voices)
        self.assertIn(male_voices[0], ARCHETYPE_POOLS["male_authority_baritone"])
        self.assertIn(male_voices[1], ARCHETYPE_POOLS["male_rough_older"])

        female_roster = None
        female_voices = []
        for batch in range(2):
            slots = ("A", "B", "C", "D", "E")
            cast = {
                slot: {
                    "name": f"Kadın {batch}-{idx}",
                    "voice_type": "female",
                    "archetype": "female_warm_mature" if idx % 2 == 0 else "female_crisp_young",
                    "delivery": "Kısa konuş.",
                    "aliases": [], "profile": "",
                }
                for idx, slot in enumerate(slots)
            }
            script = {"title": f"Kadınlar {batch}", "cast": cast, "scenes": [{"id": "s1", "ambience": "room", "lines": [
                {"character": cast["A"]["name"], "text": "Tamam.", "direction": "Onayla.", "before": "none", "pause_ms": 200}
            ]}]}
            bound, female_roster = bind_cast(pilot_gemini._prepare_performances(script), female_roster, "model")
            female_voices.extend(bound["recording"]["voices"][slot] for slot in slots)
        self.assertEqual(len(female_voices), 10)
        self.assertEqual(len(set(female_voices)), 10)
        self.assertTrue(set(female_voices) <= set(VOICE_POOLS["female"]))

        # Mismatched gender and archetype must be rejected cleanly.
        bad = {"title": "Hata", "cast": {"A": {
            "name": "Selim", "voice_type": "male", "archetype": "female_warm_mature",
            "delivery": "Sakin konuş.", "aliases": [], "profile": "",
        }}, "scenes": []}
        with self.assertRaisesRegex(ValueError, "uyumlu"):
            pilot_gemini._prepare_performances(bad)
