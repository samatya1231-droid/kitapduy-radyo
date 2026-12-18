"""Offline checks for story continuity, take compatibility and the listening page."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import radio_emotion as acting
import radio_episode
import radio_quality
from radio_reaction import play
from radio_tone import SR, phrase_dynamics
from test_emotion import turn
from test_episode import plan, scene


def script(*lines):
    return dict(recording_format="dialogue-v2", take_policy=pilot.TAKE_POLICY, emotion_style=acting.STYLE,
                response_style="responsive-v2", scenes=[dict(lines=list(lines))])


def flat(data):
    return [b for beats in acting.arc(data) for b in beats]


class EmotionalArc(unittest.TestCase):
    def test_loss_affects_only_listener_not_sender_or_text(self):
        news = turn("A", text="Çok üzgünüm. Babanızı kaybettik.")
        reply = turn("B", text="Ne zaman?")
        data = script(news, reply, turn("A"), turn("B"), turn("A"), turn("B", "Gülerek geçiştir."))
        original = deepcopy(data)
        beats = flat(data)
        self.assertEqual(beats[::2], [None]*3)
        self.assertEqual((beats[1]["emotion"], beats[1]["source"]), ("sorrow", "news"))
        self.assertEqual(play(news, reply, beats[0], beats[1]), "absorb")
        self.assertEqual(beats[3]["from_line"], 2)
        self.assertEqual(beats[5]["stage"], "held")
        self.assertEqual(beats[5]["source"], "mask")
        self.assertEqual(data, original)

    def test_no_trigger_from_quotes_ambiguity_report_or_word_folding(self):
        for text in ("Annen oldu.", "Baban vefat etti mi?", "Annen ölmedi.", "«Kardeşini kaybettik.»",
                     "Babam öldü.", "Annen öldü, dedi.", "Öldü sandım ama yaşıyormuş."):
            self.assertIsNone(flat(script(turn("A", text=text), turn("B")))[1], text)
        for change in (dict(speaker="N"), dict(perspective="inner"), dict(perspective="narration"),
                       dict(pause_ms=-100), dict(action_frame="reported")):
            first = dict(turn("A", text="Baban öldü."), **change)
            self.assertIsNone(flat(script(first, turn("B")))[1], change)
        first = turn("A", text="Kardeşin öldü.")
        self.assertIsNone(flat(script(first, turn("B"), turn("C")))[1])
        self.assertIsNone(flat(script(first, turn("B", emotion="neutral")))[1])
        self.assertEqual(flat(script(first, turn("B", emotion="anger")))[1]["emotion"], "anger")

    def test_decay_counts_only_the_actors_own_replies(self):
        data = script(turn("A", "Panikle bağır.", emotion="fear"), *[turn("B") for _ in range(7)],
                      *[turn("A") for _ in range(4)])
        tail = flat(data)[8:]
        self.assertEqual([b["replies"] for b in tail[:-1]], [1, 2, 3])
        self.assertGreater(tail[0]["strength"], tail[2]["strength"])
        self.assertIn("gerilim", acting.note(tail[0]))
        self.assertIn("hafif", acting.note(tail[2]))
        self.assertIsNone(tail[-1])

    def test_explicit_release_and_time_change(self):
        data = script(turn("A", emotion="sorrow"), turn("B", emotion="worry"),
                      turn("A", emotion="relief"), turn("A"), turn("B"),
                      turn("N", text="Ertesi gün geldik."), turn("B"))
        beats = flat(data)
        self.assertEqual(beats[2]["stage"], "release")
        self.assertIsNone(beats[3])
        self.assertEqual(beats[4]["emotion"], "worry")
        self.assertIsNone(beats[-1])
        self.assertFalse(acting.closing_moods(data["scenes"], {}))

    def test_connected_scene_and_actor_isolation(self):
        data = script(turn("A", emotion="fear"), turn("B", emotion="joy"))
        data["scenes"].append(dict(continues=True, lines=[turn("A"), turn("B", character="Yeni kişi")]))
        self.assertEqual(flat(data)[2]["source"], "previous_scene")
        self.assertIsNone(flat(data)[3])
        data["scenes"][1]["continues"] = False
        self.assertIsNone(flat(data)[2])
        data = script(turn("A", text="Annen vefat etti."))
        data["scenes"].append(dict(continues=True, lines=[turn("B")]))
        self.assertEqual(flat(data)[1]["source"], "news")
        data["scenes"][1]["continues"] = False
        self.assertIsNone(flat(data)[1])

    def test_previous_recording_direction_and_grouping_unchanged(self):
        data = script(turn("A", text="Babanı kaybettik."), turn("B", text="Şimdi mi?"),
                      turn("A"), turn("B", text="Soruşturma nasıl gidiyor?", emotion="resolve"))
        data["diction_style"] = "tr-v1"
        old = dict(data, emotion_style="dialogue-v2")
        def takes(version):
            return pilot.recording_scenes(version, "gemini-3.8-flash-tts")[0]["lines"]
        prior = takes(old)
        new = takes(data)
        self.assertEqual([x["text"] for x in new], [x["text"] for x in prior])
        self.assertEqual(prior, takes(old))
        self.assertNotIn("Haberi sindir", str(prior))
        self.assertEqual(new[0]["turns"][1]["_response"], "absorb")
        self.assertIn("Haberi sindir", new[0]["turns"][1]["direction"])
        last = new[0]["turns"][-1]
        self.assertIn("Hüzün ilk sözde", last["direction"])
        self.assertIn("Türkçe ş", last["direction"])
        self.assertTrue(last["_expressive"])
        self.assertTrue(all(len(t["direction"]) <= 250 for t in new[0]["turns"]))

    def test_overlong_cue_preserves_delivery_and_word_check(self):
        delivery = "Sakin konuş."
        data = script(turn("A", delivery+" "+"Gözlerini kapat. "*13, text="Soruşturma nasıl?", emotion="sorrow"))
        data.update(cast={"A":{"delivery":delivery}}, diction_style="tr-v1")
        row = pilot.recording_scenes(data, "gemini-3.8-flash-tts")[0]["lines"][0]
        self.assertTrue(row["direction"].startswith(delivery))
        self.assertIn("Hüzün", row["direction"])
        self.assertIn("Türkçe ş", row["direction"])
        self.assertLessEqual(len(row["direction"]),250)

    def test_draft_restores_writer_context_without_more_requests(self):
        with tempfile.TemporaryDirectory() as root:
            first = scene(275)
            first["lines"][-1].update(emotion="worry")
            args = ("Hikâye.", 10, "model", "Son.", Path(root)/"plan.json", pilot.valid_script)
            with patch.object(radio_episode,"request_json",side_effect=[plan(4),first,RuntimeError("pause")]) as write:
                with self.assertRaisesRegex(RuntimeError,"pause"):
                    radio_episode.long_script(*args)
                original = json.loads(write.call_args.args[2])
                self.assertEqual(original["önceki_sahnenin_duyguları"], {"Elif":"Kaygı başlıyor"})
            with patch.object(radio_episode,"request_json",side_effect=[scene(275) for _ in range(3)]) as write:
                radio_episode.long_script(*args)
                self.assertEqual(write.call_count,3)
                self.assertEqual(original, json.loads(write.call_args_list[0].args[2]))

    def test_gentle_transition_and_ordered_listening_card(self):
        data = script(turn("A",emotion="sorrow"),turn("B"),turn("A",emotion="resolve"),
                      turn("A",emotion="neutral"),turn("A",emotion="joy"))
        rows = [dict(line=i+1, mode="scene", name="<Ada>" if i!=1 else "Ege",
                     radio_start_ms=2000*i,radio_end_ms=2000*i+1500) for i in range(5)]
        acting.mark(rows,data)
        beat = rows[2]["acting"]
        self.assertEqual(beat["from_emotion"],"sorrow")
        raw = .13*np.sin(np.arange(SR)*.073)
        modified = phrase_dynamics(raw,rows[2])
        self.assertEqual(beat["gain_db"],[-.65,.55])
        self.assertEqual(len(modified),len(raw))
        np.testing.assert_array_equal(np.sign(modified),np.sign(raw))
        self.assertEqual(radio_quality.performances(rows),[[rows[0],rows[2]]])
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/"index.html"
            radio_quality.page(output,rows,dict(comparisons=[],pronunciation=[]))
            html=output.read_text(encoding="utf8")
            self.assertIn("Hüzün → Kararlılık",html)
            self.assertIn("&lt;Ada&gt;",html)
            self.assertNotIn("<Ada>",html)
            self.assertNotIn("Dinliyorum.",html)
            self.assertEqual(html.count("Geçişi sırayla dinle"),1)
