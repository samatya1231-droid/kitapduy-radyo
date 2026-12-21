"""Check recording decisions and the actual PCM mix independently of cloud services."""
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
import radio_wordmarks
from radio_rhythm import MS, arrange, interruptions
from test_emotion import turn
from test_exchange import record, script
from test_rhythm import dialogue
from test_turns import tone


def project(*lines, **kw):
    result = script(list(lines), interplay_style=ip.STYLE, **kw)
    result["scenes"][0]["ambience"] = "none"
    return result


class LiveReplies(unittest.TestCase):
    def test_reaction_types_stay_in_the_same_two_actor_take(self):
        for text, cue, kind in [("Dur! Kapı açık.", "Panikle uyar.", "warning"),
                                ("Olur mu hiç?", "Hemen itiraz et.", "objection"),
                                ("Ne diyorsun?", "Birden şaşır.", "surprise")]:
            data = project(turn("A", text="Artık gidiyorum."), turn("B", cue, text))
            old = deepcopy(data)
            takes = pilot.recording_scenes(data, "gemini-3.8-flash-tts")[0]["lines"]
            self.assertEqual(len(takes), 1)
            first, answer = takes[0]["turns"]
            self.assertGreater(first["pause_ms"], 0)
            self.assertEqual(answer["_entrance"], kind)
            self.assertIn(ip.CUES[kind], answer["direction"])
            self.assertEqual(answer["text"], text)
            self.assertLessEqual(len(answer["direction"]), 250)
            self.assertEqual(data, old)

    def test_no_guess_from_just_text_an_actor_trait_or_a_crowd(self):
        a = turn("A", text="Ben bunu yaparım.")
        b = turn("B", "Hemen itiraz et.", "Hayır!")
        for data in (project(a, dict(b, direction="Sakince söyle.")),
                     project(a, dict(b, direction="Hemen atıl. Düşün."),
                             cast={"B": {"delivery": "Hemen atıl."}}),
                     project(a, b, turn("C")), project(dict(a, text="Yapacak mısın?"), b),
                     project(a, dict(b, direction="Hemen itiraz etme.")),
                     project(a, dict(b, text="Kaç gün kaldı?")),
                     project(a, dict(b, text="Hayır! diye bağırdı."))):
            self.assertNotIn("_entrance", record(data)[1])

    def test_no_cut_on_a_flashback_telephone_or_physical_business(self):
        a = turn("A", text="Kapıyı açarken—", pause_ms=-110)
        b = turn("B", "Sözünü kes.", "Dur!")
        for left, right, room in ((a, b, "telephone"), (dict(a, text="Dün onu gördüm—"), b, "room"),
                                  (a, dict(b, action_frame="reported"), "room"),
                                  (dict(a, movement="to_door"), b, "room"),
                                  (a, dict(b, projection={"kind": "room"}), "room"),
                                  (a, dict(b, before="knock"), "room"),
                                  (a, dict(b, perspective="inner"), "room"),
                                  (a, dict(b, direction="Bitirmesini bekle."), "room"),
                                  (dict(a, speaker="N"), b, "room")):
            data = project(left, right)
            data["scenes"][0]["space"] = room
            first, reply = record(data)
            self.assertNotIn("_entrance", reply)
            self.assertGreaterEqual(first["pause_ms"], 0)

    def test_old_script_and_approved_prompts_are_stable(self):
        a, b = turn("A", text="O sadece—"), turn("B", "Sözünü kes.", "Hayır!")
        before = record(script([a, b]))
        self.assertNotIn("_entrance", before[1])
        left, right = record(project(a, b))
        self.assertEqual(left["pause_ms"], before[0]["pause_ms"])
        self.assertEqual(right["_entrance"], "cut")
        self.assertIn(ip.CUES["cut"], right["direction"])
        self.assertEqual(before, record(script([a, b])))

    def test_no_sequence_of_automatic_interruptions(self):
        lines = [turn("A", text="Kapıyı açıyorum."), turn("B", "Panikle uyar.", "Dur!"),
                 turn("A", "Birden şaşır.", "Ne diyorsun?")]
        self.assertEqual([t.get("_entrance") for t in record(project(*lines))], [None, "warning", None])

    def test_both_tracks_and_word_timestamps_veto_a_gap_edit(self):
        for reason in ("word_end", "word_start", "breath", "other_channel"):
            base, rows, lines, meta = dialogue("Gidiyorum.", "Dikkat!")
            lines[1]["direction"] = "Hemen uyar."
            if reason == "word_end":
                rows[0]["_word_frames"] = [[5*MS, 980*MS]]
            elif reason == "word_start":
                rows[1]["_word_frames"] = [[30*MS, 900*MS]]
            else:
                base[995*MS:1010*MS, int(reason == "other_channel")] = .02
            out, _, gaps = arrange(base, rows, lines, meta, script=project(*lines))
            self.assertFalse(gaps, reason)
            np.testing.assert_array_equal(out, base)

    def test_joint_dialogue_shortens_only_the_measured_gap_and_labels_the_reaction(self):
        for text, kind in (("Dikkat!", "warning"), ("Hayır!", "objection"), ("Nasıl?", "surprise")):
            base, rows, lines, meta = dialogue("Gidiyorum.", text)
            base[:780*MS] = base[1220*MS:] = .13
            lines[1]["direction"] = "Hemen karşılık ver."
            rows[1]["_word_frames"] = [[230*MS, 900*MS]]
            out, meta, gaps = arrange(base, rows, lines, meta, script=project(*lines))
            self.assertEqual([g.response for g in gaps], [kind])
            self.assertEqual(len(out)-1560*MS, ip.REST_MS[kind]*MS)
            self.assertEqual(len(out), meta["takes"][0]["end"])
            onset = rows[1]["start_frame"] + rows[1]["_word_frames"][0][0]
            self.assertEqual(onset, 1230*MS-gaps[0].trim)
            np.testing.assert_array_equal(out[out[:, 0] != 0], base[base[:, 0] != 0])
            for row in rows:
                row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
            self.assertIn(ip.LABELS[kind], next(radio_quality.conversations(rows)))
            self.assertFalse(list(interruptions(rows, 0)))


class GuardedOverlap(unittest.TestCase):
    def test_interruption_needs_addressed_open_vowel_not_a_name_or_negative(self):
        for text in ("Ben sadece—", "Bir dakika—", "Ama gelmedi—", "Gelen Derya—", "Saat iki—",
                     "Oraya gitme—", "Seni yarın—", "Hiç unutmuyordu—"):
            data = project(turn("A", text=text), turn("B", "Sözünü kes.", "Dur!"),
                           conversation_style=ip.CONVERSATION_STYLE, interruption_style=ip.INTERRUPTION_STYLE)
            self.assertEqual(bool(record(data)[1].get("_takeover")), text == "Ben sadece—", text)
            data.pop("interruption_style")
            self.assertNotIn("_takeover", record(data)[1])

    def test_fading_vowel_keeps_both_recordings_and_all_loud_syllables(self):
        def overlap(left, edges, active=True):
            return pilot_mix._clear_overlap(left, tone(900), 110*MS, protect_edge=True,
                                             word_edges=edges, takeover=active)//MS
        soft = tone(900) + tone(30, .012) + tone(20, .006) + tone(10, .003)
        self.assertEqual(overlap(soft, (30*MS, 0)), 60)
        self.assertEqual(overlap(soft, (30*MS, 0), False), 0)
        self.assertEqual(overlap(soft, None), 0)
        self.assertEqual(overlap(tone(900), (30*MS, 0)), 0)
        self.assertEqual(overlap(soft + tone(10, .10), (30*MS, 0)), 0)

    def test_only_verified_long_words_allow_the_overlap_in_the_render(self):
        data = project(turn("A", text="Ben sadece—"), turn("B", "Sözünü kes.", "Dur!"),
                       conversation_style=ip.CONVERSATION_STYLE, interruption_style=ip.INTERRUPTION_STYLE)
        scenes = pilot.recording_scenes(data, "single")
        soft = tone(900) + tone(30, .012) + tone(20, .006) + tone(10, .003)
        for reason in ("verified", "stale", "short"):
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                for i, (pcm, words) in enumerate([(soft, [[0, 440], [500, 930]]),
                                                  (tone(900), [[0, 95 if reason == "short" else 860]])]):
                    path = folder/f"01-0{i+1}.pcm"
                    path.write_bytes(pcm)
                    text = scenes[0]["lines"][i]["text"]
                    radio_wordmarks.store(path, pcm, "Eski" if i and reason == "stale" else text,
                                          [[a*MS, b*MS] for a, b in words], pilot.save)
                pilot_mix.render(scenes, folder, folder)
                left, right = json.loads((folder/"kayitlar.json").read_bytes())["takes"]
                self.assertEqual((left["end"]-right["start"])//MS, 60 if reason == "verified" else 0)
                self.assertEqual(left["end"]-left["start"], len(soft)//2)
                self.assertEqual(right["end"]-right["start"], 900*MS)

    def test_distressed_warning_can_shorten_silence_even_in_disguise(self):
        for cue, disguise, expected in (("Telaşla uyar.", True, True), ("Telaşla uyar.", False, False),
                                       ("Sözü bitirmesini bekle, telaşla uyar.", True, False),
                                       ("Sakince anlat.", True, False)):
            base, rows, lines, meta = dialogue("Ben alayım.", "Sakın dokunmayın!")
            lines[1]["direction"] = cue
            rows[1].update(_intentional=True, _disguise=disguise)
            script = project(*lines, conversation_style=ip.CONVERSATION_STYLE,
                             interruption_style=ip.INTERRUPTION_STYLE)
            out, _, gaps = arrange(base, rows, lines, meta, script=script)
            self.assertEqual(any(g.response == "warning" for g in gaps), expected, cue)
            np.testing.assert_array_equal(out[out[:, 0] != 0], base[base[:, 0] != 0])

    def test_soft_edges_are_bounded_by_the_word_gap_and_never_cross_a_syllable(self):
        quiet = tone(100, .004)
        left = tone(900) + quiet
        right = quiet + tone(900)
        def mix(a, b, edges):
            return pilot_mix._clear_overlap(a, b, 110*MS, protect_edge=True, word_edges=edges)//MS
        self.assertEqual(mix(left, right, None), 0)
        self.assertEqual(mix(left, right, (100*MS, 100*MS)), 90)
        self.assertEqual(mix(left, right, (30*MS, 10*MS)), 0)
        self.assertEqual(mix(left, tone(900), (100*MS, 0)), 40)
        self.assertEqual(mix(tone(950)+tone(50, .013), tone(900), (100*MS, 0)), 0)
        self.assertEqual(mix(tone(1000), tone(1000), (200*MS, 200*MS)), 0)

    def test_real_mixer_only_accepts_marks_matching_the_audio_and_text(self):
        data = project(turn("A", text="Ben sadece—"), turn("B", "Sözünü kes.", "Dur!"))
        scenes = pilot.recording_scenes(data, "single")
        for stale in (False, True):
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                for i, (pcm, words) in enumerate([(tone(900)+tone(100, .004), [[0, 500], [510, 900]]),
                                                  (tone(100, .004)+tone(900), [[100, 980]])]):
                    path = folder/f"01-0{i+1}.pcm"
                    path.write_bytes(pcm)
                    text = scenes[0]["lines"][i]["text"]
                    radio_wordmarks.store(path, pcm, "Eski" if i and stale else text,
                                          [[a*MS, b*MS] for a, b in words], pilot.save)
                pilot_mix.render(scenes, folder, folder)
                left, right = json.loads((folder/"kayitlar.json").read_bytes())["takes"]
                self.assertEqual((left["end"]-right["start"])//MS, 0 if stale else 90)
                self.assertTrue(all(t["end"]-t["start"] == 1000*MS for t in (left, right)))
