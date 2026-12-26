"""Offline checks for first-time news, silent reactions and real reply boundaries."""

import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_breath
import radio_listener as listener
import radio_quality
import radio_reply_mix
from radio_rhythm import MS, SR
from test_disclosure import booth, mix, passage, sample, turn


def news(*, reply="Gerçekten mi?", cue="Şaşkınlıkla sor.", mood="surprise", style=None, gap=200, tracked=True):
    a = turn("A", "Sade ve net söyle.", "Kardeşin yarışmayı kazandı.", pause_ms=175)
    b = turn("B", cue, reply, pause_ms=155)
    if mood:
        b["emotion"] = mood
    if tracked:
        a["knowledge"] = {"event": "reveal", "topic": "yarışma sonucu"}
        b["knowledge"] = {"event": "learn", "topic": "yarışma sonucu"}
    data = sample([a, b], gap=gap, news_reaction_style=listener.NEWS_STYLE)
    if style:
        data[0]["cast"]["B"]["speech"]["surprise"] = style
    listener.prepare_news(data[0])
    return data


def intake(audio, start=40, end=120):
    size = (end-start)*MS
    spec = np.fft.rfft(np.random.default_rng(11).normal(size=size))
    hz = np.fft.rfftfreq(size, 1/SR)
    spec[(hz < 600) | (hz > 3800)] = 0
    audio[SR+start*MS:SR+end*MS] = np.fft.irfft(spec)[:, None]*.018


class NewsDirectionTests(unittest.TestCase):
    def test_same_fact_gets_one_personal_cue_and_one_gap_at_most(self):
        for habit, key in [(None, "news_breath"), ("temkinli", "news_careful"),
                           ("kolay irkilir", "news_startle"), ("soğukkanlı", "news_calm")]:
            with self.subTest(habit=habit):
                data = news(style=habit, gap=280)
                script, lines, rows, _, _ = data
                old = deepcopy(script)
                listener.prepare_news(script)
                self.assertEqual(script, old)
                self.assertEqual(listener.reading(script, lines[1]), key)
                spoken = booth(script)
                self.assertEqual([s["text"] for s in spoken], [t["text"] for t in lines])
                direction = spoken[1]["direction"]
                self.assertEqual(direction.count(listener.CUES[key]), 1)
                self.assertNotIn("yarışma sonucu", direction)
                self.assertNotIn(listener.CUES[key], spoken[0]["direction"])
                self.assertLessEqual(len(direction), 250)
                self.assertIn("Tok ve berrak", direction)
                self.assertEqual(script, old)
                gaps = mix(data)
                self.assertLessEqual(len(gaps), 1)
                info = rows[1]["listening"]
                self.assertEqual(info["target_ms"], listener.NEWS[key][1])
                self.assertEqual(info.get("added_ms", 0), {None: 140, "temkinli": 145}.get(habit, 0))
                for gap in gaps:
                    self.assertEqual(gap.response, "listening")

    def test_hesitant_answer_and_unmarked_surprise(self):
        for opts, key in [({"mood": None, "cue": "Bir an tereddüt et.",
                            "reply": "Bunu ilk kez duyuyorum."}, "news_careful"),
                          ({"tracked": False, "reply": "Sahi mi?"}, "news_breath")]:
            data = news(**opts)
            self.assertIn(listener.CUES[key], booth(data[0])[1]["direction"])
            self.assertEqual(len(mix(data)), 1)
        self.assertNotIn(news(tracked=False, cue="Teyit et.", mood=None)[1][1].get("listening"), listener.NEWS)

    def test_who_learned_what_matters(self):
        for index, change in [(0, {"listener": "C"}), (1, {"topic": "başka bir konu"}),
                              (1, {"source": 7}), (0, {"private": True}), (1, {"kind": "recognize"}),
                              (1, {"kind": "weigh"})]:
            script, lines, *_ = news()
            lines[index]["insight"].update(change)
            listener.prepare_news(script)
            self.assertNotIn(lines[1].get("listening"), listener.NEWS)

    def test_confession_deliberate_direction_and_priority_actions_keep_control(self):
        script, lines, *_ = sample(passage(), news_reaction_style=listener.NEWS_STYLE)
        listener.prepare_news(script)
        self.assertEqual(lines[1]["pace_turn"]["kind"], "admission")
        self.assertNotIn("listening", lines[1])
        for index, changes in [(0, {"pause_ms": -40}), (1, {"before": "knock"}),
                               (1, {"direction": "Hemen sor."}), (1, {"direction": "Gördüğüne şaşır."}),
                               (0, {"direction": "Şaka yap."}), (1, {"music_cue": "sting_reveal"}),
                               (1, {"action_frame": "reported"}), (1, {"perspective": "inner"}),
                               (1, {"text": "Bunu zaten biliyordum."}), (0, {"space": "telephone"}),
                               (0, {"pause_ms": 700}), (1, {"physical_beat": {"kind": "winded"}})]:
            script, lines, *_ = news()
            lines[index].update(changes)
            listener.prepare_news(script)
            self.assertNotIn(lines[1].get("listening"), listener.NEWS, changes)

    def test_no_chain_of_gasps_or_repeated_reaction_per_listener(self):
        first, second = news()[1]
        other, reply = deepcopy(first), deepcopy(second)
        other.update(text="Kardeşin bir de burs kazandı.", knowledge={"event": "reveal", "topic": "burs kararı"})
        reply.update(text="Sahi mi?", knowledge={"event": "learn", "topic": "burs kararı"})
        lines = [first, second, turn("A", text="Evet."), turn("B", text="Devam et."), other, reply]
        script, _, *_ = sample(lines, news_reaction_style=listener.NEWS_STYLE)
        self.assertEqual(reply["insight"]["kind"], "discover")
        listener.prepare_news(script)
        self.assertIn(second.get("listening"), listener.NEWS)
        self.assertNotIn(reply.get("listening"), listener.NEWS)

    def test_existing_productions_and_long_joint_rests_are_protected(self):
        script, lines, *_ = news()
        joint = np.zeros(3*SR, dtype="<i2")
        joint[:SR] = joint[2*SR:] = 4000
        pcm = joint.tobytes()
        self.assertEqual(pilot.tighten_dialogue_pauses(pcm, lines), pcm)
        script.pop("news_reaction_style")
        self.assertIsNone(listener.reading(script, lines[1]))
        listener.prepare(script)
        saved = deepcopy(script)
        listener.prepare_news(script)
        self.assertEqual(saved, script)


class ListeningAirTests(unittest.TestCase):
    def test_soft_air_protects_answer_without_a_second_pause(self):
        data = news(style="temkinli", gap=360)
        _, _, rows, audio, _ = data
        intake(audio)
        self.assertEqual(mix(data), [])
        self.assertEqual(rows[1]["listening"]["recorded_air_ms"], 80)
        self.assertNotIn("added_ms", rows[1]["listening"])
        event, = radio_reply_mix.events(rows, 1350)
        self.assertEqual(event["start_ms"], rows[1]["radio_start_ms"])
        self.assertEqual(event["recorded_air_ms"], 80)
        html = "".join(radio_quality.listening_clips(rows, {}))
        self.assertIn("80 ms olası nefes korundu", html)
        self.assertIn("Temkinli karşılık", html)

    def test_do_not_label_a_vowel_sibilant_click_word_or_one_channel_as_air(self):
        for kind in ("tone", "hiss", "click", "left", "word"):
            data = news(gap=360)
            _, _, rows, audio, _ = data
            intake(audio)
            part = audio[SR+40*MS:SR+120*MS]
            if kind in ("tone", "hiss"):
                freq = 220 if kind == "tone" else 6800
                part[:] = .012*np.sin(2*np.pi*freq*np.arange(len(part))/SR)[:, None]
            elif kind == "left":
                part[:, 1] = 0.
            elif kind == "click":
                part[10:] = 0.
            else:
                rows[1]["_word_frames"] = [[40*MS, 470*MS]]
            self.assertEqual(mix(data), [], kind)
            self.assertNotIn("recorded_air_ms", rows[1]["listening"])

    def test_preserve_air_attached_to_a_word_or_an_existing_rest(self):
        data = news(gap=320)
        intake(data[3], end=160)
        self.assertEqual(mix(data), [])
        self.assertNotIn("recorded_air_ms", data[2][1]["listening"])
        data = news(gap=200)
        data[3][SR+310*MS:SR+620*MS] = 0.
        self.assertEqual(mix(data), [])
        self.assertEqual(data[2][1]["listening"]["recorded_rest_ms"], 310)
        self.assertFalse(mix(news(gap=740)))

    def test_no_spurious_air_on_empty_or_short_audio(self):
        for n in (0, 12, SR//4, 2*SR):
            self.assertFalse(radio_breath.leading_air(np.zeros((n, 2))))
