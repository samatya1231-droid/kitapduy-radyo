"""Listen to the previous performed cue, never infer laughter from the words."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_smile as smile
import radio_quality
import scene_rehearsal
from radio_rhythm import MS
from test_address import record
from test_knowledge import line, play
from test_pacing import recording, mix


def pair(link="banter"):
    return [line("A", "Çayını da ben mi içeyim?", smile_hint="warm"),
            line("B", "Şekeri sana bırakırım.", smile_exchange=link)]


def story(link="banter"):
    s = play(pair(link))
    s.update(smile_style=smile.STYLE, smile_exchange_style=smile.EXCHANGE_STYLE)
    return s


def studio(link="banter", gap=380):
    data = recording(pair(link), gap, smile_style=smile.STYLE, smile_exchange_style=smile.EXCHANGE_STYLE)
    script, lines, rows, *_ = data
    smile.freeze(script, pilot.recording_scenes(script, "single"))
    smile.mark(script, rows, lines)
    return data


class SmileExchangeTests(unittest.TestCase):
    def test_all_three_replies_keep_cast_words_and_existing_take_size(self):
        for link, expression in smile.EXPRESSIONS.items():
            s = story(link)
            before = deepcopy(s)
            a, b = record(s)
            self.assertEqual(before, s)
            self.assertEqual([a["text"], b["text"]], [t["text"] for t in pair(link)])
            self.assertEqual(a["_smile"], "warm")
            self.assertEqual(b["_smile"], expression)
            self.assertIn(smile.REPLIES[link], b["direction"])
            self.assertIn("Ses rengini koru", b["direction"])
            self.assertLessEqual(len(b["direction"]), 250)
            s.pop("smile_exchange_style")
            self.assertNotIn("_smile", record(s)[1])

    def test_stage_rehearsal_is_one_take_without_extra_speech(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            s, scenes = scene_rehearsal.prepare("toren")
            take, = scenes[0]["lines"]
            lines = s["scenes"][0]["lines"]
            self.assertEqual(len(take["turns"]), 6)
            self.assertEqual([t["text"] for t in take["turns"]], [t["text"] for t in lines])
            self.assertEqual(lines[-2]["smile_reading"], "fleeting")
            self.assertEqual(lines[-1]["smile_reading"], "held")
            self.assertEqual(lines[-1]["smile_exchange_reading"], "compose")
            self.assertIn("Ciddiyetini koru.", take["turns"][-1]["direction"])
            self.assertEqual(pilot.recording_scenes(s, s["recording"]["model"]), scenes)
            with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(take["turns"], s["recording"]["voices"], s["recording"]["model"])
            self.assertEqual(api.call_count, 1)
            parts = api.call_args.args[1]["contents"][0]["parts"]
            self.assertEqual([p["text"] for p in parts], [t["text"] for t in lines])
            self.assertIn(smile.REPLIES["compose"], parts[-1]["speechMetadata"]["style"])

    def test_no_second_smile_without_actual_source_or_shared_moment(self):
        for change in (dict(smile_hint=None), dict(direction="Alayla söyle."), dict(emotion="sorrow"),
                       dict(text="Bu sabah annemi kaybettim."),
                       dict(direction="Gülümsemeden konuş."), dict(pause_ms=590), dict(after="knock"),
                       dict(action_frame="reported"), dict(perspective="inner"), dict(hurt={"phase": "onset"})):
            s = story()
            s["scenes"][0]["lines"][0].update(change)
            self.assertNotIn("_smile", record(s)[1], change)
        s = story()
        s["scenes"][0]["space"] = "telephone"
        self.assertNotIn("_smile", record(s)[1])
        s = play(pair()+[line("C", "Ben geldim.")])
        s.update(smile_style=smile.STYLE, smile_exchange_style=smile.EXCHANGE_STYLE)
        self.assertNotIn("_smile", record(s)[1])

    def test_no_forced_humor_or_conflict_with_author(self):
        for change in (dict(direction="Ciddi kal."), dict(direction="Zoraki gülümse."),
                       dict(text="Başınız sağ olsun."),
                       dict(direction="Sitemle söyle."), dict(emotion="anger"), dict(before="bell"),
                       dict(smile_exchange="bogus"), dict(smile_exchange=[])):
            s = story()
            s["scenes"][0]["lines"][1].update(change)
            self.assertNotIn("_smile", record(s)[1], change)
        s = story()
        s["cast"]["B"]["speech"] = {"humor": "kuru mizah"}
        self.assertIn(smile.DRY_REPLIES["banter"], record(s)[1]["direction"])
        s["cast"]["B"]["speech"] = {"humor": "şaka yapmaz"}
        self.assertNotIn("_smile", record(s)[1])
        s["cast"]["B"]["speech"] = {}
        s["cast"]["A"]["speech"]["address"][0]["form"] = "mesafeli"
        self.assertNotIn("_smile", record(s)[1])

    def test_writer_cannot_approve_its_own_exchange(self):
        lines = scene_rehearsal._ceremony()
        t = lines["scenes"][0]["lines"][-1]
        t.update(smile_exchange=[], _shared_smile="compose", smile_exchange_reading="compose",
                 smile_reading="held")
        parsed = pilot_gemini._prepare_performances(lines)["scenes"][0]["lines"][-1]
        self.assertFalse({"_shared_smile", "smile_exchange_reading", "smile_exchange", "smile_reading"} & parsed.keys())
        s = story()
        scenes = pilot.recording_scenes(s, "single")
        scenes[0]["lines"][0]["direction"] = "Bu kez ciddi kal."
        smile.freeze(s, scenes)
        self.assertFalse(any(t.get("smile_reading") for t in s["scenes"][0]["lines"]))

    def test_keep_both_sides_in_one_take_only_without_extra_requests(self):
        for count, sizes in ((8, [5, 3]), (12, [6, 6])):
            s = story()
            s.update(recording_format="dialogue-v2", completion_style=pilot.radio_completion.FAMILIAR)
            lines = [line("AB"[i % 2], "Bunu masaya koydum.") for i in range(count)]
            lines[5].update(text="Çayını da ben mi içeyim?", smile_hint="warm")
            lines[6].update(text="Şekeri sana bırakırım.", smile_exchange="banter")
            s["scenes"][0]["lines"] = lines
            groups = pilot.recording_scenes(s, "gemini-3.8-flash-tts")[0]["lines"]
            self.assertEqual([len(g["turns"]) for g in groups], sizes)
            self.assertTrue(all(len(g["text"]) <= 450 for g in groups))
            self.assertEqual([t["text"] for g in groups for t in g["turns"]], [t["text"] for t in lines])
            s.pop("smile_exchange_style")
            old = pilot.recording_scenes(s, "gemini-3.8-flash-tts")[0]["lines"]
            self.assertEqual([len(g["turns"]) for g in old], [6, count-6])

    def test_no_chain_of_reactions(self):
        s = story()
        lines = s["scenes"][0]["lines"]
        lines.extend([line("A", "Yine ben mi?", smile_exchange="share"), line("B", "Evet, yine sen."),
                      line("A", "Bir de sen dene.", smile_hint="fleeting"),
                      line("B", "Zaten ben yaptım.", smile_exchange="compose")])
        self.assertEqual([t.get("_shared_smile") for t in record(s)],
                         [None, "banter", None, None, None, None])

    def test_comic_timing_keeps_all_voiced_samples(self):
        pauses = []
        for link in ("share", "banter"):
            data = studio(link)
            rows = data[2]
            gap, = mix(data)
            self.assertEqual(gap.response, "smile_"+link)
            self.assertLessEqual(gap.trim, 110*MS)
            pauses.append(rows[1]["smile_timing"]["final_ms"])
            for i, row in enumerate(rows):
                row.update(radio_start_ms=1000*(i+1), radio_end_ms=1000*(i+1)+700)
            cards = "".join(radio_quality.smile_clips(rows))
            self.assertIn(smile.EXCHANGES[link], cards)
            self.assertIn("Önceki sözle dinle", cards)
            self.assertIn("380 ms →", cards)
        self.assertGreater(pauses[0], pauses[1])
        self.assertGreater(smile.target("banter", {"speech": {"pace": "ölçülü"}}, 180),
                           smile.target("banter", {"speech": {"pace": "atik"}}, 180))

    def test_breath_uncertainty_and_composure_leave_pauses_alone(self):
        for case in ("breath", "uncertain", "long", "compose", "overlap", "short"):
            data = studio("compose" if case == "compose" else "banter",
                          580 if case == "long" else 150 if case == "short" else 380)
            _, _, rows, audio, _ = data
            if case == "breath":
                audio[990*MS:1010*MS, 1] = .03
            elif case == "uncertain":
                rows[1]["reply_alignment"] = "uncertain"
            elif case == "overlap":
                rows[0]["_overlap"] = True
            elif case == "compose":
                self.assertTrue(rows[1]["_keep_air"])
            before = audio.copy()
            self.assertEqual(mix(data), [], case)
            np.testing.assert_array_equal(audio, before)
