"""A completion is a shared sentence, never permission to cut a voiced edge."""

import unittest
from copy import deepcopy

import radio_completion as completion
import radio_interplay
import radio_quality
from radio_rhythm import MS, SR, events
from test_exchange import record, script, turn
from test_pacing import mix, recording


def pair(tone="Aceleyi hissettir.", end="…son trene yetişebiliriz.", cue="Cümlesini tamamla.",
         first="Şimdi çıkarsak…"):
    return [turn("A", tone, first, pause_ms=190), turn("B", cue, end, pause_ms=180)]


def story(**options):
    return script(pair(**options), completion_style=completion.STYLE, interplay_style=radio_interplay.STYLE,
                  conversation_style=radio_interplay.CONVERSATION_STYLE,
                  interruption_style=radio_interplay.INTERRUPTION_STYLE,
                  cast={"A": {"name": "A", "delivery": "Tok bir sesle konuş."},
                        "B": {"name": "B", "delivery": "Berrak bir sesle konuş."}})


def case(gap=380, period=200, **options):
    return recording(pair(**options), gap, period=period, completion_style=completion.STYLE)


class SharedSentenceTests(unittest.TestCase):
    def test_both_roles_keep_words_and_actor_cards_in_single_and_joint_takes(self):
        for tone, key in [("Çevik bir öneri sun.", "together"), ("Öfkeyle söyle.", "argument"),
                          ("Heyecanla başla.", "excited"), ("Aceleyle söyle.", "urgent")]:
            data = story(tone=tone)
            original = deepcopy(data)
            for model in ("single", "gemini-3.8-flash-tts"):
                with self.subTest(tone=tone, model=model):
                    a, b = record(data, model)
                    self.assertEqual([a["text"], b["text"]], [t["text"] for t in pair()])
                    self.assertEqual(data, original)
                    self.assertEqual(b.get("_response"), "finish")
                    self.assertNotIn("_interrupted", a)
                    self.assertNotIn("_handoff", b)
                    direction = completion.READINGS[key]
                    self.assertIn(direction.opening, a["direction"])
                    self.assertIn(direction.ending, b["direction"])
                    self.assertIn("Tok bir sesle", a["direction"])
                    self.assertIn("Berrak bir sesle", b["direction"])
                    self.assertLessEqual(max(len(t["direction"]) for t in (a, b)), 250)
                    self.assertEqual(a["pause_ms"], direction.gap_ms)

    def test_a_continuation_needs_two_sided_evidence(self):
        a, b = record(story(first="Gideceğimiz son…", end="…durak burası.", cue="Sürdür."))
        self.assertEqual(a["_offer_sentence"], b["_finish_sentence"])
        for options in [{"cue": "Sadece sor.", "end": "…Nasıl yani?"},
                        {"cue": "Bekle. Cümlesini tamamla."}, {"end": "…Hayır, bir dakika!"},
                        {"end": "…belki de…"}, {"first": "Buraya geldi."},
                        {"first": "Ben…"}, {"cue": "Kendi cümlesini tamamla."}]:
            self.assertNotIn("_finish_sentence", record(story(**options))[1], options)

    def test_explicit_interruption_and_signed_productions_are_independent(self):
        a, b = record(story(first="O dosyayı sen—", cue="Sözünü kes.", end="Dur!"))
        self.assertLess(a["pause_ms"], 0)
        self.assertEqual(b["_handoff"], "cut_in")
        self.assertNotIn("_offer_sentence", a)
        saved = story()
        saved.pop("completion_style")
        a, b = record(saved)
        self.assertEqual(a["pause_ms"], 145)
        self.assertIn("Son heceyi duyup", b["direction"])
        self.assertNotIn("_finish_sentence", b)

    def test_unaddressed_third_party_and_protected_actions(self):
        data = story()
        data["scenes"][0]["lines"].append(turn("C"))
        self.assertNotIn("_finish_sentence", record(data)[1])
        for index, change in [(0, {"pause_ms": 650}), (0, {"pause_ms": 340}), (1, {"perspective": "inner"}),
                              (0, {"speaker": "N"}), (1, {"character": "A"}),
                              (0, {"space": "telephone"}), (1, {"action_frame": "reported"}),
                              (1, {"before": "knock"}), (0, {"music_cue": "sting_reveal"}),
                              (1, {"movement": "leave_room"}), (0, {"after": "door_open"})]:
            data = story()
            data["scenes"][0]["lines"][index].update(change)
            self.assertNotIn("_finish_sentence", record(data)[1], change)


class SentenceTimingTests(unittest.TestCase):
    def test_measured_target_follows_tempo_and_retains_every_voiced_sample(self):
        for period, expected in ((150, 100), (200, 110), (260, 131)):
            data = case(period=period)
            gap, = mix(data)
            info = data[2][-1]["completion"]
            self.assertEqual(gap.response, "finish")
            self.assertEqual(info["final_ms"], expected)
            self.assertEqual(info["pulse_ms"], period)
            self.assertEqual(info["recorded_ms"]-gap.trim//MS, expected)
            event, = events([gap], 900)
            self.assertEqual(event["end_ms"]-event["start_ms"], expected)
            html = "".join(radio_quality.conversations(data[2]))
            self.assertIn("Cümleyi tamamlama · Acele", html)
            self.assertIn(f"380 ms → {expected} ms", html)

    def test_character_pace_and_upper_limit(self):
        data = case(gap=360, tone="Konuş.")
        data[0]["cast"]["B"]["speech"]["pace"] = "ölçülü"
        mix(data)
        self.assertEqual(data[2][-1]["completion"]["final_ms"], 185)
        gap, = mix(case(gap=650))
        self.assertEqual(gap.trim, 320*MS)
        gap, = mix(case(gap=80))
        self.assertEqual(gap.trim, -20*MS)
        for duration in (60, 110, 130, 850):
            self.assertEqual(mix(case(gap=duration)), [])

    def test_short_breath_wrong_channel_and_word_marks_veto_generic_trimming(self):
        for risk in ("left", "right", "skew", "breath", "first_word", "last_word", "invalid", "unmarked", "overlap"):
            data = case()
            _, _, rows, audio, _ = data
            if risk in ("left", "right"):
                audio[SR-15*MS:SR+15*MS, int(risk == "right")] = .004
            elif risk == "skew":
                audio[SR+115*MS:SR+180*MS, 1] = .06
            elif risk == "breath":
                audio[SR+45*MS:SR+130*MS] = .002
            elif risk == "first_word":
                rows[1]["_word_frames"] = [[80*MS, 200*MS], [230*MS, 400*MS], [410*MS, 570*MS]]
            elif risk == "last_word":
                rows[0]["_word_frames"] = [[20*MS, 140*MS], [180*MS, 950*MS]]
            elif risk == "invalid":
                rows[0]["_word_frames"] = [[0, 1]]
            elif risk == "unmarked":
                rows[1].update(group=1, boundary="tahmini")
            else:
                rows[0]["_overlap"] = True
            self.assertEqual(mix(data), [], risk)

    def test_marked_joint_take_remaps_verified_words_on_the_correct_side(self):
        data = case(gap=380)
        _, _, rows, _, meta = data
        meta["takes"] = [{"start": 0, "end": 2*SR}]
        for row in rows:
            row.update(group=1, boundary="tahmini")
        rows[0]["_word_frames"] = [[0, 300*MS], [320*MS, 800*MS]]
        rows[1]["_word_frames"] = [[200*MS, 350*MS], [380*MS, 580*MS], [600*MS, 900*MS]]
        gap, = mix(data)
        left = rows[0]["_word_frames"][-1][1]
        right = rows[1]["start_frame"]+rows[1]["_word_frames"][0][0]
        self.assertEqual(left, 800*MS)
        self.assertEqual(right, 1200*MS-gap.trim)
        self.assertGreaterEqual(right-left, 100*MS)
