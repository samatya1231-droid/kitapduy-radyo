"""Offline checks for scene grouping, prompt continuity and the studio listening sheet."""
import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pilot
import radio_scene_flow as flow
import scene_rehearsal as rehearsal


def line(role, text="Söz.", pause=240, **fields):
    return dict(speaker=role, text=text, before="none", direction="Net söyle.", pause_ms=pause) | fields


def regroup(takes):
    return flow.regroup(takes, set(pilot.CAST_SLOTS), pilot._joint_take)


def flatten(takes):
    return [t for take in takes for t in take.get("turns", [take])]


def signature(scenes):
    return [[[(t["speaker"], t["text"], t["direction"]) for t in take.get("turns", [take])]
             for take in scene["lines"]] for scene in scenes]


class RecordingPlan(unittest.TestCase):
    def test_question_with_short_wait_keeps_both_reactions(self):
        a, b, c = line("A", "Orada mısın?", 440), line("B", "Evet?"), line("A", "Gerçekten sensin!")
        plan = regroup([a, pilot._joint_take([b, c])])
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["turns"], [a, b, c])
        self.assertEqual(plan[0]["turns"][0]["pause_ms"], 440)

    def test_move_boundary_around_a_question_at_equal_cost(self):
        lines = [line("AB"[i%2], f"Sıra {i}.") for i in range(8)]
        lines[5]["text"] = "Kimin sesi?"
        plan = regroup([pilot._joint_take(lines[:6]), pilot._joint_take(lines[6:])])
        self.assertEqual(len(plan), 2)
        self.assertIn(lines[5], plan[1]["turns"])
        self.assertEqual(flatten(plan), lines)

    def test_boundaries_and_protected_readings(self):
        for key, value in [("after", "knock"), ("pause_ms", -40), ("pause_ms", 480),
                           ("speaker", "N"), ("perspective", "narration"),
                           ("perspective", "inner"), ("action_frame", "reported"),
                           ("_wait", True), ("music_cue", "cut_to_silence"),
                           ("direction", "Bilerek bekle."), ("during", "steps")]:
            with self.subTest(key=key):
                a, b = line("A", "Emin misin?", 440), line("B", "Eminim.")
                a[key] = value
                self.assertEqual(regroup([a, b]), [a, b])
        a = line("A", "Emin misin?")
        for b in [line("B", before="knock"), line("A"), line("B", "X"*450)]:
            self.assertEqual(regroup([a,b]), [a,b])

    def test_length_and_alternation_budget(self):
        for names in ("ABABABABABA", "ABACBABCBCBA", "ACAADADABAB", "ABNABA", "ABABABAB"):
            for length in [14, 110, 149, 224, 225]:
                turns = [line(n, str(i)+"a"*(length-2)) for i,n in enumerate(names)]
                plan = regroup(turns)
                self.assertLessEqual(len(plan), len(turns))
                self.assertEqual(flatten(plan), turns)
                for take in plan:
                    self.assertLessEqual(len(take["text"]), 450)
                    if "turns" in take:
                        cast = [t["speaker"] for t in take["turns"]]
                        self.assertLessEqual(len(cast), 6)
                        self.assertEqual(len(set(cast)), 2)
                        self.assertNotIn("N", cast)
                        self.assertTrue(all(x != y for x,y in zip(cast, cast[1:])))

    def test_legacy_slots_unchanged_new_plans_replay_unchanged(self):
        fresh, recorded = rehearsal.prepare("kapidaki-cizgi")
        model = fresh["recording"]["model"]
        legacy = deepcopy(fresh)
        del legacy["scene_flow_style"]
        legacy["scenes"][0]["lines"][0]["pause_ms"] = 440
        legacy["scenes"][0]["lines"][2]["pause_ms"] = 260
        old = pilot.recording_scenes(legacy, model)
        self.assertEqual(len(old[0]["lines"]), 2)
        self.assertFalse(any("_scene_flow" in l for l in flatten(old[0]["lines"])))
        self.assertEqual(signature(recorded), signature(pilot.recording_scenes(json.loads(json.dumps(fresh)), model)))
        single = pilot.recording_scenes(fresh, "single")
        self.assertEqual(len(single[0]["lines"]), 6)
        self.assertFalse(any("turns" in t for t in single[0]["lines"]))


class Direction(unittest.TestCase):
    def test_two_actors_have_different_memory_and_never_speak_notes(self):
        script, scenes = rehearsal.prepare("kapidaki-cizgi")
        takes = scenes[0]["lines"]
        self.assertEqual(list(map(lambda t: len(t["turns"]), takes)), [3,3])
        roles = flatten(takes)
        self.assertEqual([r["text"] for r in roles], [r["text"] for r in script["scenes"][0]["lines"]])
        self.assertIn("Gülümsemen silinirken", roles[3]["direction"])
        self.assertIn("Merakın son söze", roles[4]["direction"])
        self.assertIn("kararlılığını", roles[5]["direction"])
        self.assertEqual([r["_scene_flow"]["own"] for r in roles[3:]], [2,3,4])
        self.assertTrue(all(len(r["direction"]) <= 250 for r in roles))

    def test_not_inferred_from_script_actor_or_negative_orders(self):
        for word in ["Korkma.", "Belli etme.", "Kaygını gizle.", "Fısıldayarak korkunu söyle.",
                     "Karşındakinin korkusunu yatıştır.", "Korkusunu belli etmeden yanıtla.",
                     "Kaygını gizleyerek konuş."]:
            self.assertIsNone(flow.intent(word))
        self.assertEqual(flow.intent("En ufak bir şüphe bırakma."), "resolve")
        self.assertEqual(flow.intent("Hayranlığını gizlemeden sırrını sor."), "awe")
        self.assertEqual(flow.intent("İhtimalin gerçek olmasından çekin."), "worry")

    def test_new_scene_narration_and_actor_changes(self):
        a = line("A", "Burada mısın?", direction="Merakla sor.")
        b = line("B", "Evet.", direction="Kararlı ol.")
        c = line("A", "Kaygılandım.", direction="Endişeyle sor.")
        for sep in [line("N", perspective="narration", text="Ertesi gün yola çıktılar."),
                    line("A", perspective="inner"), line("C"), line("B", space="telephone"),
                    line("N", perspective="narration", text="Sonra aradan üç yıl geçti.")]:
            original = [a, b, sep, b, c]
            result = [dict(r, direction=pilot.radio_delivery._VOICE) for r in original]
            flow.direct(result, {}, {}, original, [None]*5)
            self.assertNotEqual(result[-1].get("_scene_flow", {}).get("kind"), "pivot")

    def test_all_auditions_are_deterministic_and_offline(self):
        with patch("socket.create_connection", side_effect=AssertionError("network")):
            for name in rehearsal.SCENES:
                with self.subTest(name=name):
                    script, scenes = rehearsal.prepare(name)
                    replay = pilot.recording_scenes(json.loads(json.dumps(script)), script["recording"]["model"])
                    self.assertEqual(signature(scenes), signature(replay))
                    solo = pilot.recording_scenes(json.loads(json.dumps(script)), "single")
                    self.assertEqual([t["direction"] for t in flatten(scenes[0]["lines"])],
                                     [t["direction"] for t in flatten(solo[0]["lines"])])
                    self.assertTrue(all(len(t["direction"]) <= 250 for t in flatten(scenes[0]["lines"])))
                    expected = {"kapidaki-cizgi": 2, "iki-iskele": 3}.get(name, 1)
                    self.assertEqual(len(scenes[0]["lines"]), expected)

    def test_both_approved_takes_reach_one_mix(self):
        def render(scenes, work, output):
            self.assertEqual([p.name for p in sorted(work.glob("*.pcm"))], ["01-01.pcm", "01-02.pcm"])
            self.assertEqual(len(scenes[0]["lines"]), 2)
            self.assertTrue((output / "senaryo.json").is_file())

        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                patch("socket.create_connection", side_effect=AssertionError("network")), \
                patch.object(rehearsal.pilot_gemini, "speak_dialogue", return_value=b"\0"*48000) as speak, \
                patch.object(rehearsal.pilot_qa, "verify", return_value=None) as verify, \
                patch.object(rehearsal.pilot_mix, "render", side_effect=render) as mix, \
                patch.object(rehearsal.radio_studio, "render_studio", return_value={"master": {}}) as master:
            rehearsal.rehearse(Path(tmp) / "audio", live=True, scene="kapidaki-cizgi")
            self.assertEqual(speak.call_count, 2)
            self.assertEqual([c.kwargs["transcribe"] for c in verify.call_args_list], [False, True]*2)
            mix.assert_called_once()
            master.assert_called_once()

    def test_old_room_tracking_can_be_updated_without_changing_script(self):
        import pilot_mix
        import radio_distance
        import radio_studio
        from test_room_tracking import production, narration, line as speech
        from test_radio_mix import tone

        script = production([narration("Geniş bir odaya girdik."), speech("B", "Dur."),
                             speech("A", "Ev bomboş.")])
        script.update(title="Oda denemesi", theme="dram")
        del script["room_tracking_style"]
        radio_distance.prepare(script)
        with TemporaryDirectory() as tmp, patch("socket.create_connection", side_effect=AssertionError("network")):
            folder = Path(tmp)
            for i in range(1, 4):
                tone(folder / f"01-{i:02}.pcm", .12, 2, 175+i*15)
            source = folder / "senaryo.json"
            radio_studio.write(source, script)
            pilot_mix.render(script["scenes"], folder, folder)
            original = source.read_bytes()
            radio_studio.render_studio(folder, refresh_rooms=True)
            self.assertEqual(source.read_bytes(), original)
            rows = json.loads((folder / "zamanlama.json").read_bytes())["lines"]
            self.assertEqual(rows[-1]["room_position"]["place"], "oda")

    def test_audition_requires_explicit_live_and_both_checked_takes(self):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                patch.object(rehearsal.pilot_gemini, "speak_dialogue", return_value=b"\0"*48000) as speak, \
                patch.object(rehearsal.pilot_qa, "verify", side_effect=[None,None,None,RuntimeError("QA")]), \
                patch.object(rehearsal.pilot_mix, "render") as render, \
                patch.object(rehearsal.radio_studio, "render_studio") as studio:
            target = Path(tmp)/"mix"
            rehearsal.rehearse(target, scene="kapidaki-cizgi")
            self.assertFalse(target.exists())
            speak.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "QA"):
                rehearsal.rehearse(target, live=True, scene="kapidaki-cizgi")
            self.assertEqual(speak.call_count, 2)
            render.assert_not_called()
            studio.assert_not_called()
            self.assertFalse((target/"radyo.mp3").exists())
            self.assertTrue((target/"kontrol-bekleyen-ses.wav").exists())

    def test_review_pairs_same_actor_and_avoids_estimated_measurements(self):
        sc, scenes = rehearsal.prepare("kapidaki-cizgi")
        rows = [dict(name=t["character"], mode="scene", line=i+1, start_frame=i*48000, end_frame=(i+1)*48000,
                     group=i//3+1, boundary="ayrı", words=6, measure={"pitch": 100+i*12})
                for i,t in enumerate(flatten(scenes[0]["lines"]))]
        report = flow.review(rows, sc)
        self.assertEqual(report["linked"], 2)
        self.assertTrue(any((p["anchor"],p["line"]) == (2,4) for p in report["examples"]))
        rows[3]["boundary"] = "tahmini"
        example = next(e for e in flow.review(rows,sc)["examples"] if e["line"] == 4)
        self.assertIsNone(example["dry_shift"])
        self.assertTrue(example["estimated"])
