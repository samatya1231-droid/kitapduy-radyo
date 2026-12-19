from copy import deepcopy
import unittest

import numpy as np
import pilot
import pilot_mix
import radio_delivery
import radio_dialogue
import radio_emotion
import radio_exchange as exchange
from radio_rhythm import MS, arrange, events
from test_emotion import turn
from test_radio_actions import setup
from test_rhythm import dialogue
from test_turns import tone


def script(lines, **kw):
    return dict(take_policy=pilot.TAKE_POLICY, recording_format="dialogue-v2", turn_style=exchange.STYLE,
                emotion_style=radio_emotion.STYLE, response_style="responsive-v2", voice_style=radio_delivery.STYLE,
                scenes=[dict(lines=lines)], **kw)


def record(s, model="gemini-3.8-flash-tts"):
    return [t for group in pilot.recording_scenes(s, model)[0]["lines"] for t in group.get("turns", [group])]


class ExchangeTests(unittest.TestCase):
    def test_listening_then_return_across_takes_same_words_and_same_actor(self):
        lines = [turn("E", text="Kıyıya geldiğimizde…"), turn("D", text="Hı hı."),
                 turn("E", text="İskelede kimse kalmamıştı.")]
        original = deepcopy(lines)
        for model in ("single", "gemini-3.8-flash-tts"):
            out = record(script(lines), model)
            self.assertEqual([t.get("_response") for t in out], [None, "listen", "keep_floor"])
            self.assertIn("sözü ona bırak", out[1]["direction"])
            self.assertIn("ritmini bozmadan", out[2]["direction"])
            self.assertEqual([t["text"] for t in out], [t["text"] for t in lines])
            self.assertTrue(all(len(t["direction"]) <= 250 for t in out))
        self.assertEqual(lines, original)

    def test_no_fake_backchannel_after_question_or_when_the_listener_changes(self):
        for i, change in [(0, dict(text="Yarın mı?")), (0, dict(pause_ms=800)),
                          (1, dict(after="door_open")), (1, dict(direction="Önce bekle.")),
                          (1, dict(perspective="inner")), (1, dict(action_frame="reported")),
                          (2, dict(character="Yeni kişi")), (2, dict(speaker="C")), (2, dict(before="knock"))]:
            lines = [turn("A", text="Eve dönerken…"), turn("B", text="Hı hı."), turn("A", text="Yağmur başladı.")]
            lines[i].update(change)
            out = record(script(lines))
            self.assertFalse({"listen", "keep_floor"} & {t.get("_response") for t in out}, change)

    def test_complete_sentence_is_different_from_a_cut_and_resume(self):
        lines = [turn("A", text="İçeriden biri—", pause_ms=-110),
                 turn("B", "Cümlesini tamamla.", "…kilitlemiş olmalı.")]
        a, b = record(script(lines))
        self.assertEqual(b["_response"], "finish")
        self.assertNotIn("_interrupted", a)
        self.assertGreater(a["pause_ms"], 0)
        self.assertIn("Son heceyi duyup", b["direction"])
        lines[1] = turn("B", "Sözünü kes.", "Dur!")
        lines.append(turn("A", text="…kilitlemiş olmalı."))
        a, b, c = record(script(lines))
        self.assertTrue(a["_interrupted"])
        self.assertTrue(b["_protect_edge"])
        self.assertEqual(c["_response"], "resume")
        self.assertLess(a["pause_ms"], 0)

    def test_weak_consonant_under_loud_answer_has_priority(self):
        left = tone(480) + tone(75, .013)
        right = tone(600)
        self.assertEqual(pilot_mix._clear_overlap(left, right, 110*MS, protect_edge=True), 0)
        lead = tone(30, 0.)+right
        tail = left+tone(60, 0.)
        self.assertEqual(pilot_mix._clear_overlap(tail, lead, 110*MS, protect_edge=True), 80*MS)
        self.assertEqual(pilot_mix._clear_overlap(tail, lead, 50*MS, protect_edge=True), 50*MS)

    def test_timing_is_local_and_negated_hesitation_is_not_doubt(self):
        lines = [turn("A", text="Dönecek misin?"), turn("B", "Keskin ses. Son sözü tart.", "Evet.")]
        data = script(lines, cast={"B": dict(delivery="Keskin ses.")})
        a, b = record(data)
        self.assertNotIn("_handoff", b)
        self.assertEqual(a["pause_ms"], 200)
        for cue in ("Tereddüt etme.", "Duraksamadan söyle.", "Tereddütsüz cevap ver."):
            lines[1]["direction"] = "Keskin ses. "+cue
            a, b = record(data)
            self.assertNotIn("_response", b)
            self.assertEqual(b["_handoff"], "quick_answer")
            self.assertNotIn("Sözü arayarak", b["direction"])
        lines[1]["direction"] = "Keskin ses. Tereddütle cevap ver."
        self.assertEqual(record(data)[1]["_response"], "decide")
        lines[1]["direction"] = "Keskin ses. Bitirmesini bekle."
        a, b = record(data)
        self.assertNotIn("hemen", b["direction"])
        self.assertEqual(a["pause_ms"], 200)

    def test_legacy_take_is_unchanged(self):
        lines = [turn("A", text="İçeriden biri—", pause_ms=-110), turn("B", text="…kilitlemiş olmalı.")]
        legacy = dict(script(lines), turn_style=radio_dialogue.STYLE)
        before = record(legacy)
        self.assertEqual(before[1]["_handoff"], "cut_in")
        self.assertNotIn("_protect_edge", before[1])
        self.assertEqual(record(script(lines))[1]["_response"], "finish")
        self.assertEqual(record(legacy), before)

    def test_only_the_silent_middle_moves_with_audio_and_speaker_pace(self):
        for pace, ms in (("atik", 160), ("ölçülü", 200)):
            base, rows, lines, meta = dialogue("Biz o gün…", "Hı hı.", "Kıyıda buluştuk.")
            data = script(lines, cast={"B": dict(speech=dict(pace=pace))})
            out, new, gaps = arrange(base, rows, lines, meta, script=data)
            self.assertEqual([g.response for g in gaps], ["listen", "keep_floor"])
            self.assertEqual((gaps[0].right-gaps[0].left-gaps[0].trim)//MS, ms)
            self.assertEqual(rows[2]["exchange_from"], 1)
            self.assertEqual(new["takes"][0]["end"], len(out))
            np.testing.assert_array_equal(out[out[:,0] != 0], base[base[:,0] != 0])

    def test_deliberate_silence_scene_change_and_second_channel_are_protected(self):
        for mode in ("wait", "breath", "cut", "scene", "reported"):
            base, rows, lines, meta = dialogue("Ben sadece…", "Hı hı.", "Açıklamak istiyorum.")
            if mode == "wait":
                lines[1]["direction"] = "Önce bekle."
            elif mode == "breath":
                base[985*MS:1015*MS,1] = .04
            elif mode == "cut":
                rows[1]["_overlap"] = True
            elif mode == "scene":
                rows[1]["scene"] = 2
            else:
                rows[1]["action_frame"] = "reported"
            _, _, gaps = arrange(base, rows, lines, meta, script=script(lines))
            self.assertFalse(any(g.response in ("listen", "keep_floor") and g.line == 2 for g in gaps), mode)

    def test_correcting_oneself_does_not_delay_the_whole_answer(self):
        lines = [turn("A", text="Ne zaman gördün?"), turn("B", text="Salı… hayır, çarşamba.")]
        a, b = record(script(lines))
        self.assertEqual(b["_response"], "repair")
        self.assertLessEqual(a["pause_ms"], 245)
        self.assertIn("düzeltmeden önce", b["direction"])
        raw = tone(600) + tone(560, 0.) + tone(600)
        self.assertEqual(pilot.tighten_dialogue_pauses(raw, [a, b]), raw)
        for text in ("Salı…", "Salı, çarşamba.", "İki… üç… dört.", "Bir ara… ağladım."):
            self.assertIsNone(exchange.correction(text))

    def test_independent_takes_do_not_need_totals_divisible_by_five_ms(self):
        from test_entry import recording
        voice, rows, lines, meta = recording(pause=421)
        _, _, gaps = arrange(voice, rows, lines, meta, script=script(lines))
        self.assertTrue(any(g.response == "hearing" for g in gaps))

    def test_correction_requires_one_unambiguous_break_in_a_solo_line(self):
        for mode in ("ok", "estimated", "reported", "old", "two", "noise", "long"):
            rows, lines, voice = setup(["Salı… hayır, çarşamba."], seconds=3,
                                       boundary="tahmini" if mode=="estimated" else "tek", group=1, name="Ada")
            voice[:] = .11
            voice[900*MS:(1450 if mode=="long" else 1100)*MS] = 0
            if mode == "two":
                voice[1600*MS:1800*MS] = 0
            if mode == "reported":
                lines[0]["action_frame"] = "reported"
            base = np.column_stack((voice, voice))
            if mode == "noise":
                base[960*MS:1060*MS,1] = .02
            out, _, gaps = arrange(base, rows, lines, {"takes": []}, script=script(lines) if mode!="old" else None)
            if mode == "ok":
                self.assertEqual(rows[0]["rest"]["duration_ms"], 365)
                self.assertEqual(list(events(gaps, 0))[0]["response"], "rethink")
                self.assertEqual(len(out)-len(base), 165*MS)
                np.testing.assert_array_equal(out[out[:,0] != 0], base[base[:,0] != 0])
            else:
                self.assertIs(out, base, mode)
