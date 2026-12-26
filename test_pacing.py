"""Dialogue tempo in independent scenes, without TTS or network access."""
import unittest
from copy import deepcopy
from itertools import pairwise

import numpy as np

import pilot
import radio_emotion
import radio_knowledge
import radio_pacing as pacing
import radio_quality
import radio_rhythm
from radio_rhythm import MS, SR
from test_impulse import booth, play
from test_reply_mix import turn
from test_rhythm import dialogue


def debate(*, gap=470, reveal=True, period=200):
    script = [
        ("Beni dinlemeni istiyorum.", "Konuya gir."),
        ("Bana hesabı göstermedin.", "Hesap sor."),
        ("Defter başından beri sende.", "İddianı savun."),
        ("Bana başka defter verdin.", "Üstele."),
        ("Bütün sayfalar yerinde.", "Israr et."),
        ("Aradığım kayıt orada yok.", "Üstele."),
    ]
    if reveal:
        script.extend([("O sayfayı ben kopardım.", "Gerçeği açıkla."),
                       ("Bunu bilmiyordum.", "Yüzüne bak.")])
    lines = [turn("AB"[i % 2], cue, text, pause_ms=140) for i, (text, cue) in enumerate(script)]
    return recording(lines, gap, period)


def recording(lines, gap, period=200, **styles):
    js = play(*lines)
    js["cast"]["A"] = {"name": "A", "delivery": "Tok konuş."}
    js.update(pace_style=pacing.STYLE, interplay_style=pilot.radio_interplay.STYLE,
              conversation_style=pilot.radio_interplay.CONVERSATION_STYLE,
              rhythm_style=pilot.radio_habits.RHYTHM_STYLE, listening_style=pilot.radio_listener.STYLE,
              return_style=pilot.radio_rejoin.STYLE, knowledge_style=radio_knowledge.STYLE, **styles)
    if js.get("disclosure_style"):
        radio_knowledge.prepare(js)
    pilot.radio_listener.prepare(js)
    pilot.radio_rejoin.prepare(js)
    pacing.prepare(js)
    audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
    for i, row in enumerate(rows, 1):
        row.update(group=i, boundary="tek", name=lines[i-1]["character"])
    meta["takes"] = [{"start": r["start_frame"], "end": r["end_frame"]} for r in rows]
    radio_emotion.mark(rows, js, planner=pilot.radio_tension.plan)
    t = np.arange(len(audio))/SR
    audio[:] = (.16*np.sin(2*np.pi*t*230)*(.62+.3*np.sin(2*np.pi*t*1000/period)))[:, None]
    for i in range(1, len(lines)):
        audio[i*SR-gap*MS//2:i*SR+gap*MS//2] = 0
    return js, lines, rows, audio, meta


def mix(data):
    script, lines, rows, audio, meta = data
    saved = deepcopy(script)
    out, times, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
    assert saved == script
    np.testing.assert_array_equal(audio[audio.any(axis=1)], out[out.any(axis=1)])
    assert rows[-1]["end_frame"] == times["takes"][-1]["end"] == len(out)
    for row in rows:
        row.update(radio_start_ms=row["start_ms"]+1350, radio_end_ms=row["end_ms"]+1350)
    return gaps


class DialogueTempoTests(unittest.TestCase):
    def test_disagreement_gathers_speed_then_the_admission_lands(self):
        data = debate()
        js, lines, rows, *_ = data
        self.assertEqual([pacing.reading(js, line) for line in lines],
                         [None, None, None, "build", "push", "peak", None, "reveal"])
        gaps = mix(data)
        info = [r["pace_turn"] for r in rows if "pace_turn" in r]
        self.assertEqual([m["ordinary_ms"] for m in info], [365]*4)
        self.assertEqual([m["final_ms"] for m in info], [320, 270, 220, 505])
        self.assertEqual(len({g.line for g in gaps}), len(gaps))
        self.assertTrue(all(g.right <= h.left for g, h in pairwise(gaps)))
        self.assertEqual([e["end_ms"]-e["start_ms"] for e in radio_rhythm.events(gaps, 1350)
                          if e["response"].startswith("pace_")], [320, 270, 220, 505])

    def test_peak_uses_measured_voice_instead_of_a_fixed_gap(self):
        times = []
        for period in (140, 260):
            data = debate(period=period)
            mix(data)
            times.append(data[2][5]["pace_turn"]["final_ms"])
        self.assertLess(times[0], times[1])

    def test_joint_recording_keeps_the_original_gap_until_the_studio(self):
        js, lines, _, audio, _ = debate()
        pcm = (audio[2*SR:4*SR, 0]*32767).astype("<i2").tobytes()
        turns = booth(js)[2:4]
        self.assertEqual(pilot.tighten_dialogue_pauses(pcm, turns), pcm)
        self.assertEqual(turns[-1].get("pace_turn"), lines[3]["pace_turn"])

    def test_new_direction_preserves_cast_text_and_grouping(self):
        js, lines, *_ = debate()
        saved = deepcopy(js)
        pacing.prepare(js)
        self.assertEqual(saved, js)
        directed = booth(js)
        for i, t in enumerate(directed):
            self.assertEqual(t["text"], lines[i]["text"])
            self.assertEqual(t["speaker"], lines[i]["speaker"])
            change = pacing.reading(js, lines[i])
            if change:
                self.assertIn(pacing.CUES[change], t["direction"])
                self.assertIn(lines[i]["direction"], t["direction"])
                self.assertIn(js["cast"][t["speaker"]]["delivery"], t["direction"])
                self.assertLessEqual(len(t["direction"]), 250)

        def groups(script):
            takes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"]
            return [[t["speaker"] for t in take.get("turns", [take])] for take in takes]

        before = groups(js)
        del js["pace_style"]
        self.assertEqual(before, groups(js))
        self.assertTrue(all(pacing.CUES["peak"] not in t["direction"] for t in booth(js)))

    def test_no_pace_changes_when_resuming_existing_scripts(self):
        data = debate()
        js, lines, rows, *_ = data
        del js["pace_style"]
        for line in lines:
            line.pop("pace_turn", None)
        saved = deepcopy(js)
        pacing.prepare(js)
        self.assertEqual(js, saved)
        edits = mix(data)
        self.assertFalse(any(g.response.startswith("pace_") for g in edits))
        self.assertFalse(list(radio_quality.pace_clips(rows)))

    def test_both_parties_must_push_even_with_exclamations(self):
        for unilateral in (True, False):
            js, lines, *_ = debate(reveal=False)
            for i, line in enumerate(lines):
                line["text"] = "Duydun mu?!" if i % 2 else "Duydum!"
                if not unilateral or i % 2:
                    line["direction"] = "Konuş."
            pacing.prepare(js)
            self.assertFalse(any("pace_turn" in t for t in lines))

    def test_breaks_new_partners_apologies_and_manual_cues(self):
        for fields in (
            {"speaker": "N"}, {"speaker": "C", "character": "C"},
            {"perspective": "inner"}, {"action_frame": "reported"}, {"movement": "away"},
            {"direction": "Karşındakinin sözünü kes."}, {"direction": "Önce bekle."},
            {"before": "door_open"}, {"during": "steps"}, {"text": "Haklısın."},
            {"text": "Özür dilerim."}, {"pause_ms": 780}, {"pause_ms": -1},
            {"text": "“Beni suçlama!” dedi."}, {"space": "telephone"},
            {"direction": "Yumuşayarak uzlaş."}, {"emotion": "neutral"},
        ):
            with self.subTest(fields=fields):
                js, lines, *_ = debate(reveal=False)
                lines[2].update(fields)
                pacing.prepare(js)
                self.assertFalse(any("pace_turn" in t for t in lines))

    def test_each_scene_builds_separately(self):
        js, lines, *_ = debate(reveal=False)
        js["scenes"] = [{"lines": lines[:3]}, {"lines": lines[3:]}]
        pacing.prepare(js)
        self.assertFalse(any("pace_turn" in t for t in lines))

    def test_reveal_checks_what_the_listener_already_knows(self):
        for known in (True, False):
            js, lines, *_ = debate()
            if known:
                js["knowledge_start"] = [{"topic": "eksik sayfa", "name": "B", "state": "known"}]
            lines[-2].update(knowledge={"event": "reveal", "topic": "eksik sayfa"}, direction="Söyle.")
            lines[-1]["knowledge"] = {"event": "learn", "topic": "eksik sayfa"}
            radio_knowledge.prepare(js)
            pacing.prepare(js)
            self.assertEqual(lines[-1]["insight"]["kind"], "recognize" if known else "discover")
            self.assertEqual(pacing.reading(js, lines[-1]), None if known else "reveal")

    def test_false_disclosures_and_denied_reactions(self):
        for pos, fields in ((-2, {"text": "Sana söyleyemem."}), (-2, {"text": "O sayfayı ben mi kopardım?"}),
                            (-1, {"text": "Zaten biliyordum."}), (-1, {"insight": {"private": True}}),
                            (-2, {"direction": "Gerçeği açıkla gibi yap."})):
            with self.subTest(fields=fields):
                js, lines, *_ = debate()
                lines[pos].update(fields)
                pacing.prepare(js)
                self.assertNotIn("pace_turn", lines[-1])

    def test_breath_word_boundaries_and_approximate_splits_are_off_limits(self):
        for flag in ("right", "left", "word", "estimate", "overlap", "reaction"):
            with self.subTest(flag=flag):
                data = debate()
                _, _, rows, audio, _ = data
                if flag in ("right", "left"):
                    audio[3*SR:3*SR+180, int(flag == "right")] = .04
                if flag == "word":
                    rows[3]["_word_frames"] = [[90*MS, 700*MS]]
                if flag == "estimate":
                    rows[3].update(group=rows[2]["group"], boundary="tahmini")
                if flag == "overlap":
                    rows[3]["_overlap"] = True
                if flag == "reaction":
                    rows[3]["_keep_air"] = True
                edits = mix(data)
                self.assertNotEqual(rows[3]["pace_turn"]["status"], "changed")
                self.assertFalse(any(g.line == 4 and g.response.startswith("pace_") for g in edits))
                if flag in ("right", "left", "word", "estimate"):
                    self.assertFalse(any(g.line == 4 for g in edits))

    def test_existing_pause_is_not_stacked_or_reduced_at_a_reveal(self):
        for gap in (170, 640):
            data = debate(gap=gap)
            mix(data)
            info = data[2][-1]["pace_turn"]
            self.assertEqual(info["final_ms"], min(gap+180, max(505, gap)))

    def test_music_and_disbelief_keep_their_own_handoff(self):
        data = debate()
        js, lines, rows, *_ = data
        lines[-1].update(listening="disbelief", music_cue="sting_bridge")
        rows[-1]["music_cue"] = "sting_bridge"
        pacing.prepare(js)
        edits = mix(data)
        self.assertEqual(rows[-1]["pace_turn"]["status"], "directed")
        self.assertNotIn(pacing.CUES["reveal"], booth(js)[-1]["direction"])
        self.assertFalse(any(g.line == 8 and g.response.startswith("pace_") for g in edits))

    def test_honor_pause_floor_and_actor_tempo(self):
        data = debate()
        data[1][4]["pause_ms"] = 315
        mix(data)
        self.assertEqual(data[2][5]["pace_turn"]["final_ms"], 315)
        values = []
        for pace in ("atik", "ölçülü"):
            data = debate()
            data[0]["cast"]["B"]["speech"] = {"pace": pace}
            mix(data)
            values.append(data[2][5]["pace_turn"]["final_ms"])
        self.assertLess(values[0], values[1])

    def test_review_uses_one_continuous_clip_on_the_radio_clock(self):
        data = debate()
        rows = data[2]
        rows[-1]["_word_frames"] = [[330*MS, 630*MS]]
        edits = mix(data)
        self.assertEqual(rows[-1]["start_frame"]+rows[-1]["_word_frames"][0][0],
                         7*SR+330*MS-sum(g.trim for g in edits))
        for row in rows[1::2]:
            row["name"] = "<B>"
        [html] = radio_quality.pace_clips(rows)
        self.assertIn("A ve &lt;B&gt;", html)
        self.assertIn(f'data-start="{rows[0]["radio_start_ms"]}"', html)
        self.assertIn(f'data-end="{rows[-1]["radio_end_ms"]}"', html)
        self.assertIn("365 ms → 220 ms", html)
        self.assertIn("365 ms → 505 ms", html)
