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
