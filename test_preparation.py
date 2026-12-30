"""The listener can prepare to answer while the speaker keeps every syllable."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import pilot_mix
import radio_preparation as preparation
import radio_quality
import radio_reply_mix as reply
import radio_rhythm
import radio_studio
import radio_wordmarks
import scene_rehearsal as scene
from radio_rhythm import MS, SR
from radio_studio import find_speech_valleys
from test_privacy import prepare, record
from test_reception import studio
from test_turns import tone


def sample(kind="impatient", **changes):
    x = scene._two_seats()
    lines = x["scenes"][0]["lines"]
    lines[4].update(listener_beat=kind, **changes)
    return x


def audition(kind="impatient", *, inside=True, change=None, busy=False, handoff=480, mark=True):
    """Take a real pair of prepared lines through the stereo placement and effects passes."""
    script = prepare(sample(kind))
    lines = script["scenes"][0]["lines"][3:5]
    rows = [dict(line=i+4, name=line["character"], scene=1, group=1, mode="scene",
                 space="wood_room", boundary="kelime", start_frame=i*2*SR, end_frame=(i+1)*2*SR,
                 before="none", after="none", _seat=(-.24, .24)[i],
                 radio_start_ms=i*2000+500, radio_end_ms=(i+1)*2000+500)
            for i, line in enumerate(lines)]
    first, second = rows
    half = handoff//2*MS
    first["_word_frames"] = [[100*MS, 550*MS], [1100*MS, 2*SR-half]]
    second["_word_frames"] = [[half, 1800*MS]]
    dry = .09*np.sin(np.arange(4*SR)*.1)
    if inside:
        dry[600*MS:1050*MS] = 0
    dry[2*SR-half:2*SR+half] = 0
    stereo = np.column_stack([dry, dry])
    if change:
        change(rows, stereo, dry)
    if mark:
        preparation.mark(script, rows, lines)
    original = stereo.copy()
    reply.listeners(rows, lines, stereo, dry, radio_rhythm.shared_quiet, find_speech_valleys, preparation=True)
    np.testing.assert_array_equal(stereo, original)
    lead = 500*MS
    mix = np.zeros((lead+len(dry), 2))
    events = [dict(when="during", start_ms=0, end_ms=5000)] if busy else []
    reply.mix_listeners(mix, rows, lead, events)
    assert not np.any(mix[lead:][dry != 0])
    return [e for e in events if e.get("listener_beat")], mix, rows


class PreparationTests(unittest.TestCase):
    def test_single_take_text_identity_and_resume(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene.prepare("iki-kisilik")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), script["recording"]["model"]))
        source = scene._two_seats()["scenes"][0]["lines"]
        self.assertEqual([t["text"] for t in turns], [t["text"] for t in source])
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertEqual(turns[3]["pause_ms"], source[3]["pause_ms"])
        self.assertTrue(script["scenes"][0]["lines"][4]["reply_preparation"]["played"])
        self.assertFalse(turns[3].get("_interrupted"))
        self.assertEqual(turns[4]["_preparing"], "impatient")
        self.assertIn("Ses rengini koru", turns[4]["direction"])
        self.assertIn("Sabırsızlığın", turns[4]["direction"])

    def test_three_readings_protect_the_handoff_without_adding_a_word(self):
        for kind, cue in preparation.CUES.items():
            with self.subTest(kind=kind):
                script = prepare(sample(kind))
                t = record(script)[4]
                self.assertIn(kind, pilot_gemini._LINE_FIELDS["listener_beat"]["enum"])
                self.assertIn(kind, pilot_gemini.PHYSICAL_GUIDE)
                self.assertIn(cue, t["direction"])
                self.assertLessEqual(len(t["direction"]), 250)
                self.assertTrue(t["_wait"])
                self.assertFalse(any(t.get(k) for k in ("_response", "_entrance", "_handoff", "_intake")))
                rows, gaps = studio(script, gap=330)
                self.assertEqual(rows[4]["reply_preparation"]["status"], "acting")
                self.assertFalse(any(g.line == 5 for g in gaps))

    def test_do_not_guess_or_override_specific_staging(self):
        for kind in (None, "shift", "catch", "breath", "unknown"):
            self.assertNotIn("_preparing", record(prepare(sample(kind)))[4])
        for change in (dict(perspective="inner"), dict(action_frame="reported"), dict(space="telephone"),
                       dict(direction="Sözünü kes."), dict(direction="Fısıldayarak söyle."),
                       dict(direction="Önce bekle."), dict(before="knock"), dict(emotion="surprise"),
                       dict(during="paper"), dict(pause_ms=-30), dict(physical_state="winded")):
            with self.subTest(change=change):
                self.assertNotIn("_preparing", record(prepare(sample(**change)))[4])

    def test_only_the_actual_addressee_and_only_once(self):
        s = prepare(sample())
        lines = s["scenes"][0]["lines"]
        lines[1]["listener_beat"] = "prepare"
        preparation.prepare(s)
        self.assertEqual(sum("reply_preparation" in t for t in lines), 1)
        for flag in ("other", "cut", "reported", "time"):
            with self.subTest(flag=flag):
                s = prepare(sample())
                lines = s["scenes"][0]["lines"]
                if flag == "other":
                    s["cast"]["C"] = dict(s["cast"]["A"], name="Duru")
                    lines[0].update(speaker="C", character="Duru")
                elif flag == "cut":
                    lines[3]["text"] = "Şoförle biraz konuştum ama—"
                elif flag == "reported":
                    lines[3]["action_frame"] = "reported"
                else:
                    lines[3]["pause_ms"] = 970
                preparation.prepare(s)
                self.assertNotIn("reply_preparation", lines[4])

    def test_prefer_pause_between_verified_words_from_listener_side(self):
        for kind, duration in (("prepare", 225), ("impatient", 135), ("withhold", 195)):
            with self.subTest(kind=kind):
                events, mix, rows = audition(kind, handoff=180)
                e, = events
                self.assertEqual((e["actor"], e["line"], e["listener_beat"]), ("Ece", 5, kind))
                self.assertTrue(1100 < e["start_ms"] < e["end_ms"] < 1550)
                self.assertEqual(e["end_ms"]-e["start_ms"], duration)
                self.assertEqual(rows[1]["reply_preparation"]["placement"], "inside")
                self.assertTrue(0 < mix[:, 0].std() < mix[:, 1].std())
                self.assertLess(abs(mix).max(), .035)
                html = "".join(radio_quality.listening_clips(rows, {}))
                self.assertIn(f"Konuşanın duraklamasına {duration} ms soluk eklendi", html)

    def test_safe_handoff_only_when_there_is_room(self):
        events, _, rows = audition(inside=False)
        self.assertEqual(rows[1]["reply_preparation"]["placement"], "handoff")
        self.assertTrue(2260 < events[0]["start_ms"] < events[0]["end_ms"] < 2740)
        self.assertFalse(audition(inside=False, handoff=120)[0])
        self.assertFalse(audition(mark=False)[0])
        events, _, rows = audition(busy=True)
        self.assertFalse(events)
        self.assertIn("Ek soluk kullanılmadı", "".join(radio_quality.listening_clips(rows, {})))
        self.assertNotIn("placement", rows[1]["reply_preparation"])

    def test_never_cover_a_word_an_effect_or_a_recorded_breath(self):
        for case in ("words", "missing", "channel", "breath", "intake", "uncertain", "name", "motion"):
            def change(rows, stereo, dry):
                first, second = rows
                if case == "words":
                    first["_word_frames"][0][1] = 1000*MS
                elif case == "missing":
                    first.pop("_word_frames")
                elif case == "channel":
                    stereo[775*MS:780*MS, 1] = .01
                elif case == "breath":
                    stereo[1990*MS:2010*MS] = .014
                elif case == "intake":
                    second["listening"] = {"recorded_air_ms": 140}
                elif case == "uncertain":
                    second["reply_alignment"] = "uncertain"
                elif case == "name":
                    second["name"] = "Duru"
                else:
                    first["motion"] = {"kind": "left"}
            with self.subTest(case=case):
                self.assertFalse(audition(change=change, handoff=160)[0])
        with patch.object(reply.radio_breath, "leading_air", return_value=180):
            self.assertFalse(audition()[0])

    def test_full_studio_uses_the_approved_clock_and_the_correct_actor(self):
        script, scenes = scene.prepare("iki-kisilik")
        take, = scenes[0]["lines"]
        pcm, frames = bytearray(), []
        for i, turn in enumerate(take["turns"]):
            if i:
                pcm.extend(bytes(2*480*MS))
            for j, _ in enumerate(radio_wordmarks.words(turn["text"]).split()):
                if j:
                    pcm.extend(bytes(2*MS*(520 if i == 3 and j == 3 else 45)))
                start = len(pcm)//2
                pcm.extend(tone(285, .16, 175+i%2*64))
                frames.append([start+10*MS, len(pcm)//2-10*MS])
        with TemporaryDirectory() as tmp, patch("socket.create_connection", side_effect=AssertionError):
            folder = Path(tmp)
            radio_studio.write(folder/"senaryo.json", script)
            path = folder/"01-01.pcm"
            path.write_bytes(pcm)
            radio_wordmarks.store(path, pcm, take["text"], frames, pilot.save)
            pilot_mix.render(scenes, folder, folder)
            radio_studio.render_studio(folder, theme="kapali")
            timeline = json.loads((folder/"zamanlama.json").read_bytes())
            event, = [e for e in timeline["events"] if e.get("listener_beat")]
            speaker, listener = timeline["lines"][3:5]
            self.assertEqual((event["actor"], event["line"]), ("Ece", 5))
            self.assertTrue(speaker["radio_start_ms"] < event["start_ms"] < event["end_ms"] < speaker["radio_end_ms"])
            self.assertEqual(listener["reply_preparation"]["placement"], "inside")
            self.assertEqual(listener["reply_preparation"]["start_ms"], event["start_ms"])
            html = (folder/"ses-kontrol.html").read_text(encoding="utf8")
            self.assertIn("Konuşanın duraklamasına 135 ms soluk eklendi", html)

    def test_overlong_direction_preserves_the_same_rest_on_resume_without_foley(self):
        long = ("Bilete bak. Kaldırımda beklediğin akşamları hatırla. "
                "Yapacak başka bir şey olmadığını belli etmeden soru sor. Kısa tut.")
        with patch.dict(scene.SCENES, {"long": lambda: sample(direction=long)}):
            script, takes = scene.prepare("long")
        resumed = pilot.recording_scenes(json.loads(json.dumps(script)), script["recording"]["model"])
        def plan(groups):
            return [[(t["text"], t["direction"], t.get("_wait")) for t in take.get("turns", [take])]
                    for take in groups[0]["lines"]]
        self.assertEqual(plan(takes), plan(resumed))
        self.assertFalse(script["scenes"][0]["lines"][4]["reply_preparation"]["played"])
        self.assertNotIn("reply_preparation", studio(script)[0][4])

    def test_legacy_scripts_and_forged_markers(self):
        x = sample(None, reply_preparation={"played": True}, _preparing="impatient")
        line = pilot_gemini._prepare_performances(x)["scenes"][0]["lines"][4]
        self.assertNotIn("reply_preparation", line)
        self.assertNotIn("_preparing", line)
        script = prepare(sample())
        del script["preparation_style"]
        self.assertNotIn("_preparing", record(script)[4])
        self.assertNotIn("reply_preparation", studio(script)[0][4])


if __name__ == "__main__":
    unittest.main()
