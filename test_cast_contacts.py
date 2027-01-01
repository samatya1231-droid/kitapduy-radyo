import json
from pathlib import Path
import re
from unittest import TestCase, mock

import numpy as np

import radio_cast_guard as guard
import radio_contacts as contacts
import radio_identity as identity
import radio_joint
import radio_tone
from radio_score import SR
from test_mic_balance import reading, row


class CastContinuity(TestCase):
    def test_brief_answer_belongs_to_the_listener_not_the_question(self):
        pair = [dict(text="Yola bugün mü çıktın?", speaker="A"),
                dict(text="Evet. Nereden anladın?", speaker="B")]
        def vowel(hz, ms):
            return .14*np.sin(2*np.pi*hz*np.arange(ms*24)/SR)
        x = np.r_[vowel(130, 1360), np.zeros(600*24), vowel(225, 410),
                  np.zeros(340*24), vowel(215, 800)]
        before = x.copy()
        edge = radio_joint.short_answer_edge(x, pair, 2300*24)
        self.assertTrue(1370*24 < edge < 1950*24)
        np.testing.assert_array_equal(x, before)
        self.assertIsNone(radio_joint.short_answer_edge(x, pair, 1600*24))
        for changes in ({"text": "Biraz. Nereden anladın?"}, {"speaker": "A"},
                        {"pause_ms": -120}, {"perspective": "inner"}):
            self.assertIsNone(radio_joint.short_answer_edge(x, [pair[0], {**pair[1], **changes}], 2300*24))
        # Another plausible break or an unvoiced gap cannot establish a speaker change.
        self.assertIsNone(radio_joint.short_answer_edge(np.r_[x, np.zeros(SR), x], pair, 2300*24))
        self.assertIsNone(radio_joint.short_answer_edge(np.zeros_like(x), pair, 2300*24))

    def check_cast(self, rows, samples, alerts=()):
        check = dict(enabled=True, findings=[])
        signal = np.tile(reading(0), len(rows))
        with mock.patch.object(identity, "vector", side_effect=[np.eye(3)[i] for i in samples]):
            targets = guard.plan(signal, rows, [{}]*len(rows), check, alerts)
        json.dumps(check)
        return targets, check

    def test_a_take_never_votes_for_itself_or_another_mode(self):
        for change in ({"group": 2}, {"mode": "scene"}, {"name": "Emre"}):
            targets, check = self.check_cast([row(0), row(1), {**row(2), **change}], [0, 0, 0])
            self.assertNotIn(2, targets)
            self.assertEqual([], check["findings"])

    def test_independent_joint_turns_separate_role_confusion_from_colour(self):
        rows = [row(i) for i in range(5)]
        for r in rows[2:4]:
            r["name"] = "Emre"
        rows[-1].update(boundary="tahmini", _clock=[(0, 1, 24*SR, 30*SR, "word")])
        targets, check = self.check_cast(rows, [0, 0, 1, 1, 1])
        self.assertIsNone(targets[4])
        self.assertEqual([(5, "role")], [(h["line"], h["kind"]) for h in check["findings"]])
        rows[-1].pop("_clock")
        targets, check = self.check_cast(rows, [0, 0, 1, 1])
        self.assertEqual([], check["findings"])

    def test_short_replies_only_flagged_within_one_take(self):
        rows = [row(i) for i in range(4)]
        for r in rows[2:]:
            r.update(group=3, words=3, end_frame=r["start_frame"]+SR+50)
        targets, check = self.check_cast(rows, [0, 0, 1])
        self.assertEqual(1, check["continuity"]["pooled"])
        self.assertIsNone(targets[2])
        self.assertEqual("continuity", check["findings"][0]["kind"])
        rows[3]["scene"] = 2
        self.assertEqual([], self.check_cast(rows, [0, 0])[1]["findings"])

    def test_uncertain_boundaries_overlap_disguise_and_projection_never_teach(self):
        for flags in ({"reply_alignment": "uncertain"}, {"_disguise": True}, {"_overlap": True},
                      {"_projected": True}, {"space": "telephone"}):
            targets, check = self.check_cast([row(0), row(1), {**row(2), **flags}], [0, 0])
            self.assertFalse(targets)
            self.assertFalse(check["findings"])
        self.assertFalse(self.check_cast([row(i) for i in range(3)], [0], [dict(anchor=2, line=3)])[0])

    def test_actor_match_must_survive_two_halves_and_remeasurement(self):
        targets, _ = self.check_cast([row(i) for i in range(3)], [0, 0, 0])
        x = reading(5)
        y, gain = guard.refine(x, targets[2], radio_tone._fft_eq)
        self.assertTrue(-1.1 <= gain < 0)
        np.testing.assert_array_equal(x[[0, -1]], y[[0, -1]])
        self.assertEqual(len(x), len(y))
        self.assertLess(identity.brightness(y), identity.brightness(x))
        for trial in (reading(0), reading(6, highs_only=True), np.r_[reading(0, 3), reading(6, 3)]):
            self.assertIs(guard.refine(trial, targets[2], radio_tone._fft_eq)[0], trial)
        self.assertIs(guard.refine(x, targets[2], lambda w, *args: w.copy())[0], x)

    def test_full_preview_loads_the_pinned_model_before_render(self):
        yml = (Path(__file__).parent/".github/workflows/radyo.yml").read_text(encoding="utf8")
        self.assertLess(yml.index("bash scripts/voice-model.sh"), yml.index("--full-preview"))


class PhysicalContacts(TestCase):
    def stage(self, text, after="none", *, gaps=True, direction=None, **extra):
        words = contacts.words(text)
        clock = [(m.start(), m.end(), i*SR, (i+.55)*SR, "word")
                 for i, m in enumerate(re.finditer(r"\S+", words))]
        n = len(clock)*SR
        r = dict(start_frame=0, end_frame=n, line=1, mode="narration", after=after, _clock=clock)
        r.update(extra)
        pauses = [(round(end)+120, (i+1)*SR) for i, (_, _, _, end, _) in enumerate(clock)]
        contacts.stage([r], [{"text": text}], np.zeros(n), lambda *a, **kw: pauses if gaps else [], direction or {})
        return r

    def test_cup_lands_in_one_pause_and_no_later_echo(self):
        r = self.stage("Fincanı sehpaya koydu. Gözünü pencereden ayırmadı.", "glass_set")
        self.assertEqual("none", r["after"])
        (cue, at, mono, *rest), = r["_details"]
        self.assertEqual("glass_set", cue)
        self.assertTrue(2.55*SR < at < at+len(mono) < 3*SR)
        self.assertEqual(3, r["_hits"][at][0])
        self.assertEqual("glass_set", self.stage("Bardağı masaya koydum. Bekledim.", "glass_set", gaps=False)["after"])

    def test_lost_breath_recovers_only_at_one_confirmed_clause(self):
        text = "Fincanı masaya koydum. Fincanı bana kim verdi?"
        tokens = contacts.words(text).split()
        ratio = sum(map(contacts.radio_alignment.speech_weight, tokens[:3]))/sum(
            map(contacts.radio_alignment.speech_weight, tokens))
        a, b = round(ratio*4*SR), round((ratio*4+.6)*SR)
        signal = np.r_[reading(0, 4)[:a], np.zeros(b-a), reading(0, 4)[a:]]
        clock = [(m.start(), m.end(), i*SR//3, (i+1)*SR//3, "speech")
                 for i, m in enumerate(re.finditer(r"\S+", contacts.words(text)))]
        row = dict(start_frame=0, end_frame=len(signal), _clock=clock)
        match = contacts._CUP.search(contacts.words(text))
        hit = contacts._clause(row, match, text, signal, [(a, b)])
        self.assertEqual("clause", hit[-1])
        self.assertTrue(a < hit[1] < b)
        self.assertIsNone(contacts._clause(row, match, text, signal, [(SR//2, SR)]))
        self.assertIsNone(contacts._clause(row, match, text, signal, [(a, a+SR//5)]))
        row["_clock"] = [(*m[:-1], "word") for m in clock]
        self.assertIsNone(contacts._clause(row, match, text, signal, [(a, b)]))

    def test_guarded_busy_or_reported_actions_are_untouched(self):
        for extra in (dict(_overlap=True), dict(_directed_cues=["after"]), dict(action_frame="reported"),
                      dict(direction={"effects": [dict(line=1, distance="skip")]}), dict(space="telephone"),
                      dict(reaction={"slot": "after"}), dict(_actions=[("other", 120, 1)])):
            r = self.stage("Bardağı masaya koydum. Bekledim.", "glass_set", **extra)
            self.assertNotIn("_contact", r)
        for text in ("Çayı kaşıkla karıştırmadım.", "Çayı kaşıkla karıştırdım mı?",
                     "Dün çayı kaşıkla karıştırdım.", "Kaşığı bardağa düşürdüğümü hatırladım."):
            self.assertNotIn("_details", self.stage(text))

    def test_movement_phases_use_recordings_without_modifying_the_bank(self):
        x = contacts.radio_foley.read_sample("glass", 7)
        original = x.copy()
        r = self.stage("Kahveyi kaşıkla karıştırdı.")
        self.assertEqual("contact", r["_details"][0][-1])
        np.testing.assert_array_equal(original, x)
        r = self.stage("Anahtarı kilide taktım. Sonra çevirdim.", "lock_click")
        self.assertEqual("turn", r["_contact"])
        self.assertEqual("key_insert", r["_details"][0][0])
        r = self.stage("Anahtarı kilide taktım. Çevirdim ama açılmadı.", "lock_click")
        self.assertNotIn("_contact", r)

    def test_one_key_and_missing_sample_fallback(self):
        self.assertEqual("single", self.stage("Bir anahtar yere düştü.", "keys")["_contact"])
        self.assertNotIn("_contact", self.stage("İki anahtar düştü.", "keys"))
        with mock.patch.object(contacts.radio_foley, "read_sample", side_effect=OSError):
            r = self.stage("Bardağı masaya koydum. Bekledim.", "glass_set")
            self.assertEqual("glass_set", r["after"])
            self.assertNotIn("_details", r)
