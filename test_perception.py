import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

import pilot
import pilot_gemini
import radio_knowledge
import radio_perception as sense
import radio_phrasing
import radio_quality
import radio_rethink
import radio_subtext
import radio_tension
import radio_timbre
import radio_trust
from radio_rhythm import MS, SR
from test_address import mix, record
from test_knowledge import line, play


def stage(*scenes):
    script = play(*scenes)
    script.update(subtext_style=radio_subtext.STYLE, perception_style=sense.STYLE)
    radio_subtext.prepare(script)
    radio_trust.prepare(script)
    radio_knowledge.prepare(script)
    sense.prepare(script, planner=radio_tension.plan)
    return script


def hidden(kind="fear", **fields):
    return line("B", "Ben gayet iyiyim.", subtext=kind, **fields)


def ask(**fields):
    return line("A", "Emin misin?", **fields)


class UnspokenReplyTests(unittest.TestCase):
    @staticmethod
    def speaker(**changes):
        return dict(line("B", "Ben aslında… Neyse, eve dönelim.", direction="Yalın söyle."), **changes)

    @staticmethod
    def listen(*scenes):
        script = stage(*scenes)
        script.update(unsaid_style=sense.UNSAID_STYLE, redirect_style=radio_rethink.REDIRECT_STYLE,
                      rethink_style=radio_rethink.STYLE)
        sense.prepare(script, planner=radio_tension.plan)
        takes = pilot.recording_scenes(script, "single")
        radio_rethink.freeze(script, takes)
        sense.freeze(script, takes)
        return script

    def test_addressed_replies_without_inventing_a_secret(self):
        for text, kind in [("Seni dinliyorum.", "invite"), ("İsterseniz bana anlatabilirsiniz.", "invite"),
                           ("Can, ne diyecektin?", "ask_gently"), ("Ne söyleyecektiniz?", "ask_gently"),
                           ("Neden sustunuz?", "ask_gently"), ("Peki. Sormayacağım.", "let_go"),
                           ("Anlatmak zorunda değilsiniz.", "let_go")]:
            with self.subTest(text=text):
                b = line("A", text, direction="Yalın söyle.")
                s = self.listen([self.speaker(), b])
                self.assertEqual(b["perception"], {"source": 1, "kind": kind, "played": True})
                restored = record(json.loads(json.dumps(s)))[1]
                self.assertIn(sense.UNSAID[kind].cue, restored["direction"])
                self.assertEqual(restored["text"], text)
                self.assertLessEqual(len(restored["direction"]), 250)
                self.assertFalse(s.get("knowledge_end") or s.get("trust_end"))

    def test_tea_joint_take_matches_resumed_solo_without_rewriting_the_reply(self):
        import scene_rehearsal
        s, scenes = scene_rehearsal.prepare("cay")
        turns = scenes[0]["lines"][0]["turns"]
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_heard_unsaid")], [4])
        self.assertEqual(turns[4]["text"], "Çay bekler. Seni dinliyorum.")
        self.assertEqual(turns[4]["perception"], {"source": 4, "kind": "invite", "played": True})
        self.assertEqual(turns[4]["direction"], record(s)[4]["direction"])
        self.assertIn(sense.UNSAID["invite"].cue, turns[4]["direction"])

    def test_no_guess_from_punctuation_interruption_or_unrelated_conversation(self):
        for a, b in [({}, {"text": "Eve gidelim."}), ({}, {"text": "Benden ne saklıyorsun?", "notices": "probe"}),
                     ({"text": "Ben aslında… iyiyim."}, {}), ({"text": "Salı… hayır, çarşamba."}, {}),
                     ({"action_frame": "reported"}, {}), ({"perspective": "inner"}, {}),
                     ({"during": "paper"}, {}), ({}, {"direction": "Hemen sor."}),
                     ({}, {"direction": "Sertçe sor."}), ({}, {"notices": "miss"}),
                     ({}, {"notices": "tact"}), ({}, {"speaker": "B"}), ({}, {"space": "telephone"})]:
            with self.subTest(a=a, b=b):
                reply = dict(line("A", "Ne diyecektin?", direction="Yalın sor."), **b)
                s = self.listen([self.speaker(**a), reply])
                self.assertNotIn("_heard_unsaid", record(s)[1])
                self.assertIsNone(sense.reading(reply, s, studio=True))
        reply = line("A", "Seni dinliyorum.")
        self.listen([self.speaker()], [reply])
        self.assertNotIn("perception", reply)
        self.listen([self.speaker(), reply, line("C", "Geliyorum.")])
        self.assertNotIn("perception", reply)
        legacy = stage([self.speaker(), reply])
        legacy.update(rethink_style=radio_rethink.STYLE, redirect_style=radio_rethink.REDIRECT_STYLE)
        sense.prepare(legacy, planner=radio_tension.plan)
        self.assertNotIn("perception", reply)

    def test_studio_requires_both_actor_notes(self):
        a = self.speaker(text="Sana bir şey… Neyse, boş ver.")
        b = line("A", "Anlatmak ister misin?", direction="Yalın sor.")
        s = self.listen([a, b])
        self.assertEqual(a["rethink"]["kind"], "withdraw")
        self.assertEqual(mix(s)[2][1]["perception"]["kind"], "invite")
        b["perception"]["played"] = False
        self.assertNotIn("perception", mix(s)[2][1])
        b["perception"]["played"] = True
        a.pop("rethink")
        self.assertNotIn("_heard_unsaid", record(s)[1])
        self.assertNotIn("perception", mix(s)[2][1])

    def test_no_emphasis_or_pause_edit_when_a_restart_may_still_be_the_first_speaker(self):
        from test_cadence import pair
        import radio_rhythm
        a = self.speaker()
        b = line("A", "Seni dinliyorum.", direction="Yumuşak söyle.")
        s = self.listen([a, b])
        src, rows, _, meta = pair(a["text"], b["text"], gap=800)
        for row, turn in zip(rows, [a, b]):
            row.update(name=turn["character"], boundary="tahmini", group=1)
        rows[1]["reply_alignment"] = "uncertain"
        out, _, gaps = radio_rhythm.arrange(src, rows, [a, b], meta, script=s)
        self.assertFalse(gaps)
        self.assertNotIn("perception", rows[1])
        np.testing.assert_array_equal(out, src)


class PerceptionTests(unittest.TestCase):
    def test_speaker_history_to_follow_up_and_no_second_guess(self):
        lines = [line("B", "Buradan gidelim.", emotion="fear"), line("A", "İyi misin?"),
                 line("B", "Ben gayet iyiyim."), ask(), line("B", "Evet."), ask()]
        script = stage(lines)
        self.assertEqual(lines[2]["undertone"], "fear")
        self.assertEqual(lines[3]["perception"], {"source": 3, "kind": "probe"})
        self.assertEqual(sum("perception" in t for t in lines), 1)
        self.assertFalse(script.get("knowledge_end") or script.get("trust_end"))
        self.assertIn(sense.READINGS["probe"].cue, record(script)[3]["direction"])
        self.assertNotIn(sense.READINGS["probe"].cue, record(script)[5]["direction"])

    def test_no_hidden_cue_no_notice_or_unrelated_reply(self):
        for a, b in ((line("B", "Ben gayet iyiyim."), ask(notices="probe")),
                     (hidden(), ask(notices="miss")), (hidden(), line("A", "Tren ne zaman gelir?")),
                     (hidden(), line("A", "Biliyorum.", notices="probe")),
                     (hidden("deception"), line("A", "Yanındayım.")),
                     (hidden("jealousy"), line("A", "İstersen konuşabiliriz.")),
                     (hidden(), ask(direction="Hiç fark etmeden sor.")),
                     (hidden(), ask(direction="Şüphelenmeden sor.")),
                     (hidden(), line("B", "Gerçekten iyi misin?")),
                     (hidden(), ask(subtext="fear")), (hidden(), ask(emotion="neutral"))):
            with self.subTest(b=b):
                stage([a, b])
                self.assertNotIn("perception", b)

    def test_one_direction_for_joint_single_and_recovered_takes(self):
        for source, reply, expected in (
                (hidden(), ask(), "probe"), (hidden("deception"), ask(), "verify"),
                (hidden("sorrow"), line("A", "İstersen konuşabiliriz."), "comfort"),
                (hidden("jealousy"), line("A", "Anlatmak zorunda değilsin."), "tact"),
                (hidden(), line("A", "Soruşturma nerede kaldı?", notices="probe"), "probe")):
            script = stage([source, reply])
            frozen = deepcopy(script)
            solo = record(script)[1]
            joint = pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]["lines"][0]["turns"]
            self.assertEqual(solo["text"], reply["text"])
            self.assertEqual(script, frozen)
            self.assertEqual(solo["direction"], joint[1]["direction"])
            self.assertLessEqual(len(solo["direction"]), 250)
            self.assertTrue(solo["direction"].startswith("Berrak söyle. Ses rengini koru."))
            self.assertTrue(solo["_expressive"])
            self.assertIn(sense.READINGS[expected].cue, pilot.solo_direction(joint, 1, False))
            if "Soruşturma" in reply["text"]:
                self.assertIn("Ş sesini net söyle.", solo["direction"])
            with patch.object(pilot_gemini, "generate_content", return_value={}) as speak, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(joint, {"A": "Orus", "B": "Charon"})
                parts = speak.call_args.args[1]["contents"][0]["parts"]
                self.assertEqual(parts[1]["text"], reply["text"])
                self.assertEqual(parts[1]["speechMetadata"]["style"], solo["direction"])
                self.assertNotIn("perception", json.dumps(parts))

    def test_adjacent_scenes_narration_and_private_thoughts_break_the_pair(self):
        for middle in (line("N", "O akşam."), line("A", "Bir şey var.", perspective="inner"),
                       line("B", "Eve geçelim."), line("C", "Ben gidiyorum.")):
            lines = [hidden(), middle, ask(notices="probe")]
            stage(lines)
            self.assertNotIn("perception", lines[-1])
        scenes = [[hidden()], [ask()], [hidden(), ask()]]
        stage(*scenes)
        self.assertNotIn("perception", scenes[1][0])
        self.assertEqual(scenes[2][1]["perception"], {"kind": "probe", "source": 3})

    def test_both_addressees_required_in_a_crowd(self):
        for first, second, expected in (("İyiyim.", "Emin misin?", False),
                                        ("Ada, iyiyim.", "Can, emin misin?", False),
                                        ("Deniz, iyiyim.", "Ada, emin misin?", False),
                                        ("Deniz, iyiyim.", "Can, emin misin?", True)):
            lines = [line("B", first, subtext="fear"), line("A", second), line("C", "Bekliyorum.")]
            stage(lines)
            self.assertEqual("perception" in lines[1], expected)

    def test_preserve_other_dramatic_and_sound_cues(self):
        for overrides in ({"pause_ms": -80}, {"before": "knock"}, {"during": "steps"},
                          {"action_frame": "reported"}, {"space": "telephone"}, {"emotion": "anger"},
                          {"direction": "Hemen sor."}, {"direction": "Fısılda."}, {"direction": "Uzun bir es ver."},
                          {"direction": "Sözünü kes."}, {"music_cue": "reveal"}):
            with self.subTest(overrides=overrides):
                b = ask(notices="probe", **overrides)
                stage([hidden(), b])
                self.assertNotIn("perception", b)
        for a in (hidden(pause_ms=650), hidden(after="knock"), hidden(direction="Fısılda."),
                  line("B", "“İyiyim” dedi.", subtext="fear")):
            b = ask()
            stage([a, b])
            self.assertNotIn("perception", b)

    def test_caution_does_not_create_a_fact_or_change_trust(self):
        lines = [line("B", "Mektubu Deniz yazdı.", "reveal", subtext="deception", action_frame="present"),
                 ask(notices="probe")]
        script = stage(lines)
        self.assertEqual(lines[1]["perception"]["kind"], "verify")
        self.assertFalse(script.get("knowledge_end") or script.get("trust_end"))
        lines = [hidden(), line("A", "Sana güvenmiyorum.", notices="tact")]
        stage(lines)
        self.assertNotIn("perception", lines[1])
        self.assertEqual(lines[1]["trust"]["event"], "lost")

    def test_strict_writer_data_and_old_signature(self):
        bad = play([hidden(), ask(notices={"foo": "bar"}, perception={"kind": "probe"})])
        for t in bad["scenes"][0]["lines"]:
            t.pop("speaker")
        pilot_gemini._prepare_performances(bad)
        self.assertNotIn("notices", json.dumps(bad))
        self.assertNotIn("perception", json.dumps(bad))
        old = play([hidden(), ask()])
        old["subtext_style"] = radio_subtext.STYLE
        radio_subtext.prepare(old)
        before = deepcopy(old)
        sense.prepare(old, planner=radio_tension.plan)
        self.assertEqual(before, old)
        self.assertNotIn(sense.READINGS["probe"].cue, record(old)[1]["direction"])
        self.assertNotIn("perception", mix(old)[2][1])

    def test_studio_protects_the_response_without_stacking_gains(self):
        lines = [hidden(pause_ms=210), ask()]
        script = stage(lines)
        _, out, rows, (gap,) = mix(script, gap=740)
        self.assertEqual((gap.right-gap.left-gap.trim)//MS, 305+sense.READINGS["probe"].wait_ms)
        r = rows[1]
        self.assertTrue(r["_keep_air"] and radio_timbre.expressive(r))
        self.assertFalse(set(r) & {"impulse", "address", "response", "handoff", "subtext"})
        radio_phrasing.mark(rows, lines, out[:, 0], SR)
        samples = out[r["start_frame"]:r["end_frame"], 0]
        shaped = radio_phrasing.shape(samples, r, SR)
        self.assertEqual(r["phrasing"]["kind"], "perception")
        np.testing.assert_array_equal(samples[samples == 0], shaped[samples == 0])
        db = 20*np.log10(shaped[samples != 0]/samples[samples != 0])
        # Shared takes have estimated boundaries. The studio scales the envelope to 72%.
        self.assertEqual(r["boundary"], "tahmini")
        for level, target in zip((db.min(), db.max()), sense.READINGS["probe"].edges_db, strict=True):
            self.assertAlmostEqual(float(level), .72*target, delta=.015)
        self.assertFalse(mix(script, gap=160, breath=True)[3])
        self.assertTrue(mix(script, gap=160)[3][0].trim < 0)
        sound = (9000*np.sin(np.arange(SR*2//5)*.07)).astype("<i2").tobytes()
        raw = sound + bytes(680*MS*2) + sound
        self.assertEqual(pilot.tighten_dialogue_pauses(raw, record(script)), raw)

    def test_review_starts_with_the_hidden_line_and_escapes_names(self):
        rows = [{"name": name, "scene": 1, "line": i, "radio_start_ms": i*2000, "radio_end_ms": i*2000+1800}
                for i, name in enumerate(("Can <B>", "A & B"), 1)]
        rows[1]["perception"] = {"source": 1, "kind": "verify"}
        (card,) = radio_quality.perception_clips(rows, {})
        self.assertIn("Can &lt;B&gt; → A &amp; B", card)
        self.assertIn('data-start="1920" data-end="5800"', card)
        rows[0]["scene"] = 0
        self.assertFalse(list(radio_quality.perception_clips(rows, {})))
