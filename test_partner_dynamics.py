"""Partner-dependent delivery, verified silence and gentle onset control."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

import pilot
import radio_attunement
import radio_emotion
import radio_joint
import radio_quality
import radio_reaction
import radio_reply_mix
import radio_rhythm
import radio_tension
import scene_rehearsal
from radio_rhythm import MS
from test_attunement import scene
from test_final import tone
from test_impulse import booth
from test_rhythm import dialogue


def pair(mood="sorrow", *, pace="ölçülü", pause=155):
    script = scene(mood)
    script["attunement_style"] = radio_attunement.DYNAMIC
    script["cast"]["B"]["speech"]["pace"] = pace
    first, reply = script["scenes"][0]["lines"]
    first.update(text="Bugün buradasın.", pause_ms=pause)
    reply["text"] = "Biraz burada kalırım."
    return script


def tracks(script, *, rest=600, breath=False, estimated=False, marks=False):
    radio_reaction.freeze_replies(script, pilot.recording_scenes(script, "gemini-3.8-flash-tts"))
    lines = script["scenes"][0]["lines"]
    audio, rows, _, meta = dialogue(*(t["text"] for t in lines))
    audio[:] = .13
    audio[(1000-rest//2)*MS:(1000+rest//2)*MS] = 0
    for r, line in zip(rows, lines, strict=True):
        r.update(name=line["character"], boundary="tahmini" if estimated else "tek")
    if marks:
        rows[0]["_word_frames"] = [[0, 810*MS]]
        rows[1]["_word_frames"] = [[290*MS, 920*MS]]
    if breath:
        audio[1000*MS:1008*MS, 1] = .027
    radio_emotion.mark(rows, script, planner=radio_tension.plan)
    base, _, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
    return base, rows, gaps


class PartnerDynamics(unittest.TestCase):
    def test_identical_words_have_distinct_delivery_without_voice_or_text_changes(self):
        for mood, kind in (("sorrow", "comfort"), ("shame", "considerate"), ("anger", "contain"),
                           ("fear", "ground"), ("worry", "ground"), ("urgency", "brisk"), ("joy", "share")):
            with self.subTest(mood=mood):
                script = pair(mood)
                before = deepcopy(script)
                answer = booth(script)[1]
                self.assertEqual(script, before)
                self.assertEqual(answer["text"], "Biraz burada kalırım.")
                self.assertEqual(answer["_reply_shape"], kind)
                for phrase in ("Olgun erkek sesiyle", "Son heceyi net", "Yaşın ve aksanın",
                               radio_reaction.ADAPTIVE[kind].cue):
                    self.assertIn(phrase, answer["direction"])
                self.assertLessEqual(len(answer["direction"]), 250)
                self.assertEqual("mizahla" in answer["direction"], mood == "joy")

    def test_do_not_override_other_acting_or_guess_a_feeling(self):
        for first, answer in [
                ({"emotion": "neutral"}, {}), ({"emotion": None, "text": "Korku nedir?"}, {}),
                ({"direction": "Hüznünü gizle."}, {}), ({"perspective": "inner"}, {}),
                ({"text": "«Gelemem» dedi."}, {}), ({"after": "bell"}, {}), ({"pause_ms": 900}, {}),
                ({"speaker": "N"}, {}), ({"space": "telephone"}, {}), ({}, {"emotion": "anger"}),
                ({}, {"emotion": "neutral"}), ({}, {"direction": "Hızlı ve yüksek sesle söyle."}),
                ({}, {"direction": "Söze yavaş gir."}), ({}, {"notices": "miss"}),
                ({}, {"text": "Umurumda değil."}), ({}, {"character": "Mert"})]:
            with self.subTest(first=first, answer=answer):
                s = pair()
                a, b = s["scenes"][0]["lines"]
                a.update(first)
                b.update(answer)
                self.assertNotIn(booth(s)[1].get("_reply_shape"), radio_reaction.ADAPTIVE)

    def test_version_and_direction_are_stable_on_resume(self):
        script = pair()
        takes = booth(script)
        tracks(script)
        self.assertEqual(script["scenes"][0]["lines"][1]["reply_shape"], "comfort")
        self.assertEqual([t["direction"] for t in takes], [t["direction"] for t in booth(script)])
        script["attunement_style"] = radio_attunement.STYLE
        self.assertEqual(booth(script)[1]["_reply_shape"], "sympathy")
        self.assertNotIn("partner_reply", tracks(script)[1][1])

    def test_explicit_change_of_heart_and_remorse_take_priority(self):
        for key, index, flag in (("ilk-tren", 2, "gülümseme hafifçe silinsin"),
                                 ("bir-cumle", 1, None)):
            _, takes = scene_rehearsal.prepare(key)
            turn = takes[0]["lines"][0]["turns"][index]
            self.assertNotIn(turn.get("_reply_shape"), radio_reaction.ADAPTIVE)
            if flag:
                self.assertIn(flag, turn["direction"])
            else:
                self.assertIn("_rethink", turn)

    def test_timing_depends_on_actors_mood_pace_and_recorded_pulse(self):
        def interval(*args, **kwargs):
            base, rows, gaps = tracks(pair(*args, **kwargs))
            self.assertEqual([g.response for g in gaps], ["partner"])
            ms = rows[1]["partner_reply"]["gap_ms"]
            self.assertEqual(len(base), (1400+ms)*MS)
            return ms
        self.assertGreater(interval("sorrow"), interval("worry"))
        self.assertGreater(interval("worry"), interval("urgency"))
        self.assertGreater(interval("sorrow"), interval("sorrow", pace="atik"))
        self.assertGreaterEqual(interval("urgency", pause=380), 380)
        with patch.object(radio_rhythm.radio_cadence, "pulse_at", return_value=(145, False, False)):
            fast = interval("worry")
        with patch.object(radio_rhythm.radio_cadence, "pulse_at", return_value=(255, False, False)):
            self.assertGreater(interval("worry"), fast)

    def test_short_gap_is_padded_once_and_words_breath_and_ambiguous_seams_are_safe(self):
        base, rows, gaps = tracks(pair(), rest=180)
        self.assertEqual(len(gaps), 1)
        self.assertTrue(0 < rows[1]["partner_reply"]["change_ms"] <= 115)
        self.assertEqual(np.count_nonzero(base[:, 0]), 1820*MS)
        for changes in (dict(rest=480), dict(estimated=True), dict(breath=True), dict(marks=True)):
            with self.subTest(changes=changes):
                base, rows, gaps = tracks(pair(), **changes)
                self.assertFalse(gaps)
                self.assertEqual(len(base), 2000*MS)
                self.assertNotIn("change_ms", rows[1]["partner_reply"])
        self.assertFalse(tracks(pair(pause=530))[2])

    def test_level_is_measured_never_boosted_or_applied_twice(self):
        for scale, joint, change in ((1., False, True), (.62, False, False), (1., True, False)):
            script = pair()
            audio, rows, _ = tracks(script)
            if not joint:
                rows[1]["group"] = 2
            a = rows[1]["start_frame"]
            audio[a:] *= scale
            raw = audio.copy()
            for _ in range(2):
                radio_reply_mix.balance(audio, rows, script["scenes"][0]["lines"])
            np.testing.assert_array_equal(audio[:a], raw[:a])
            self.assertEqual("reply_balance" in rows[1], change)
            if change:
                balance = rows[1]["reply_balance"]
                self.assertAlmostEqual(balance["gain_db"] + balance["difference_db"], -.8, places=2)
                self.assertAlmostEqual(float(audio[a:].min()), 0.)
                self.assertAlmostEqual(float(audio[-1, 1]), float(raw[-1, 1]))
                self.assertTrue(np.any(audio < raw))
                np.testing.assert_array_equal(audio[:, 0], audio[:, 1])
            else:
                np.testing.assert_array_equal(audio, raw)

    def test_rehearsal_and_review_compare_three_real_pairs(self):
        script, takes = scene_rehearsal.prepare("son-otobus")
        self.assertEqual(len(takes[0]["lines"]), 1)
        turns = takes[0]["lines"][0]["turns"]
        self.assertEqual([t.get("_reply_shape") for t in turns], [None, "comfort", None, "brisk", None, "share"])
        self.assertEqual([l["text"] for l in scene_rehearsal._last_bus()["scenes"][0]["lines"]],
                         [t["text"] for t in turns])
        rows = []
        for i, t in enumerate(turns, 1):
            r = dict(line=i, scene=1, name="<Ad>", radio_start_ms=1000*i, radio_end_ms=1000*i+900)
            if t.get("_reply_shape"):
                r["partner_reply"] = dict(kind=t["_reply_shape"], from_line=i-1, gap_ms=275)
            rows.append(r)
        inspection = dict(endings=[dict(line=1, reply_gap_ms=460, status="present")],
                          speech=dict(measurements=[
                              dict(first_line=2, last_line=2, method="speech", syllables_per_second=6.1),
                              dict(first_line=4, last_line=6, method="group", syllables_per_second=8.2)]))
        rows[1]["reply_balance"] = dict(from_line=1, gain_db=-1.2)
        cards = "".join(radio_quality.partner_clips(rows, inspection))
        self.assertEqual(cards.count("İkisini dinle"), 3)
        self.assertIn("460 ms ara · 6,1 hece/sn · Giriş -1,2 dB", cards)
        self.assertNotIn("275 ms", cards)
        self.assertNotIn("8,2 hece", cards)
        self.assertIn('data-start="920" data-end="2900"', cards)
        self.assertIn("&lt;Ad&gt;", cards)
        self.assertNotIn(turns[0]["text"], cards)

    def test_shared_take_only_softens_a_measured_handoff_with_matching_words(self):
        for mood in ("urgency", "anger"):
            script = pair(mood)
            audio, rows, _ = tracks(script)
            for row in rows:
                row["_word_frames"] = [[300*MS, 640*MS]]
            audio[rows[1]["start_frame"]:] *= 1.6
            radio_reply_mix.balance(audio, rows, script["scenes"][0]["lines"])
            self.assertEqual(rows[1]["reply_balance"]["gain_db"], -1.2)

    def test_short_clause_is_not_a_new_speaker_and_room_noise_is_not_a_breath(self):
        script = pair("urgency")
        lines = script["scenes"][0]["lines"]
        lines[1]["text"] = "Bak, burada yer var."
        radio_reaction.freeze_replies(script, pilot.recording_scenes(script, "gemini-3.8-flash-tts"))
        for case in ("room", "breath", "partial", "ambiguous"):
            with self.subTest(case=case):
                audio, rows, _, meta = dialogue(*(l["text"] for l in lines))
                for r, l in zip(rows, lines, strict=True):
                    r.update(name=l["character"])
                audio[:] = tone()[:, None]
                audio[700*MS:1300*MS] *= .004
                # Short interjection and a separate internal pause.
                audio[1450*MS:1660*MS] = 0
                self.assertIsNone(radio_joint.dialogue_pauses(audio[:, 0], lines))
                if case == "breath":
                    audio[945*MS:959*MS, 1] = .03
                if case == "partial":
                    rows[0]["_word_frames"] = [[0, 580*MS]]
                if case == "ambiguous":
                    rows[1]["reply_alignment"] = "uncertain"
                radio_emotion.mark(rows, script, planner=radio_tension.plan)
                base, _, gaps = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
                if case == "room":
                    self.assertEqual([g.response for g in gaps], ["partner"])
                    self.assertEqual(rows[1]["partner_reply"]["alignment"], "speech")
                    np.testing.assert_array_equal(base[-700*MS:], audio[-700*MS:])
                else:
                    self.assertFalse(gaps)
                    np.testing.assert_array_equal(base, audio)
