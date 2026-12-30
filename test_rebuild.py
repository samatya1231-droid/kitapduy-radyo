"""Trust returns in the injured speaker's own voice, only towards the right listener."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_address as address
import radio_profiles
import radio_quality
import radio_rapport
import radio_trust
import scene_rehearsal
from radio_rhythm import MS
from test_address import mix, record
from test_emotion import turn
from test_trust import dialogue, replies


REPLY = "Sabah gelirim."
LOST = "Bana yalan söyledin."
STEP = "Bu kez sözünü tuttun."
RETURN = "Sana yeniden güveniyorum."
PAIR = {"speaker": "Deniz", "listener": "Can"}


def direct(script):
    script.update(rebuild_style=address.REBUILD_STYLE, rapport_style=address.RAPPORT_STYLE)
    initial = script.get("trust_start", [])
    radio_trust.prepare(script)
    radio_rapport.prepare(script, initial)
    takes = pilot.recording_scenes(script, "single")
    radio_trust.freeze(script, takes)
    radio_rapport.freeze(script, takes)
    return script


def stages(script):
    return [t.get("_trust_form") for t in record(script)[1::2]]


class RebuildTests(unittest.TestCase):
    def test_voice_returns_to_each_existing_relationship_over_two_replies(self):
        for form, cue in (("samimi", "eski sıcaklığın"), ("resmi", "saygılı ve ölçülü"),
                          ("şefkatli", "Eskisi gibi özenle"), ("mesafeli", "alıştığın konuşma ritmine")):
            s = dialogue(REPLY, LOST, REPLY, REPLY, STEP, REPLY, RETURN, REPLY, REPLY, REPLY, form=form)
            original = deepcopy(s)
            direct(s)
            turns = record(s)[1::2]
            self.assertEqual(stages(s), [None, "lost", "temkinli", "mesafeli", "repair", "ölçülü",
                                         "restored", "yumuşayan", "rahatlayan", None])
            self.assertIn(cue, turns[-2]["direction"])
            self.assertEqual(turns[0]["direction"], turns[-1]["direction"])
            self.assertEqual(turns[0]["direction"], record(original)[1]["direction"])
            self.assertEqual([t["text"] for t in turns], [t["text"] for t in replies(original)])
            self.assertEqual(original["cast"], s["cast"])
            self.assertFalse(s["trust_end"])
            self.assertTrue(all(len(t["direction"]) <= 250 for t in turns))

    def test_no_automatic_reconciliation_from_time_apologies_or_repeated_promises(self):
        s = direct(dialogue(LOST, REPLY, "Özrünü kabul ediyorum.", REPLY, STEP, REPLY, STEP,
                            "Beni yalnız bırakmadın.", REPLY, REPLY))
        self.assertEqual(stages(s)[:4], ["lost", "temkinli", "mesafeli", "mesafeli"])
        self.assertEqual(stages(s)[-2:], ["ölçülü", "ölçülü"])
        self.assertEqual(s["trust_end"], [dict(PAIR, form="ölçülü")])
        self.assertFalse(s.get("rapport_end"))
        for phrase in (STEP, "Sana tekrar güvenmeye başladım.", "Bu sefer bana doğruyu söyledin."):
            self.assertNotIn("trust_end", direct(dialogue(phrase, REPLY)))
            self.assertEqual(stages(direct(dialogue(LOST, phrase, REPLY)))[-1], "ölçülü")
        for point in ((STEP,), (RETURN,), (RETURN, REPLY)):
            s = direct(dialogue(LOST, *point, LOST, REPLY, REPLY))
            self.assertEqual(stages(s)[-3:], ["lost", "temkinli", "mesafeli"])

    def test_only_an_unambiguous_direct_statement_can_begin_repair(self):
        for change in ({"text": "Bu kez sözünü tutmadın."}, {"text": "Bu kez sözünü tuttun mu?"},
                       {"text": "Sözünü tuttun ama artık çok geç."}, {"text": "“Bu kez sözünü tuttun” dedi."},
                       {"text": "Peki."}, {"direction": "Şaka yap."}, {"perspective": "inner"},
                       {"subtext": "deception"}, {"action_frame": "reported"}, {"space": "telephone"}):
            with self.subTest(change=change):
                s = dialogue(LOST, REPLY, STEP, REPLY)
                replies(s)[2].update(trust_change="repair", **change)
                self.assertEqual(stages(direct(s))[-1], "mesafeli")
        for hint, expected in ((None, "mesafeli"), ("repair", "ölçülü")):
            s = dialogue(LOST, REPLY, "Sözünü tuttun.", REPLY)
            replies(s)[2]["trust_change"] = hint
            self.assertEqual(stages(direct(s))[-1], expected)

    def test_everyday_turkish_distinguishes_recovery_from_hope_and_negation(self):
        for loss, repair in (
            ("Sana artık güvenim kalmadı.", "Artık sana güvenebileceğimi biliyorum."),
            ("Can, sana olan güvenim sarsıldı.", "Sana güvenebileceğimi artık biliyorum."),
            ("Size bir daha güvenemeyeceğim.", "Size yeniden güvenebileceğimi biliyorum."),
        ):
            s = direct(dialogue(loss, REPLY, repair, REPLY, REPLY))
            self.assertEqual(stages(s), ["lost", "temkinli", "restored", "yumuşayan", "rahatlayan"])
        for text in ("Sana güvenebileceğimi bilmiyorum.", "Sana güvenebileceğimi biliyor muyum?",
                     "Bu kez beni bırakmadın.", "Sana güvenebileceğimi bilmek isterdim."):
            self.assertEqual(stages(direct(dialogue(LOST, REPLY, text, REPLY)))[-1], "mesafeli")
        self.assertNotIn("trust_end", direct(dialogue("Sana olan güvenim sarsılmadı.", REPLY)))

    def test_actor_and_listener_do_not_swap_and_an_unidentified_third_party_does_not_count(self):
        s = dialogue(LOST, STEP, RETURN, REPLY)
        s["cast"]["C"] = {"name": "Ece", "delivery": "Berrak konuş."}
        s["cast"]["B"]["aliases"] = ["Kaptan"]
        s["cast"]["A"]["speech"]["address"].append({"name": "Ece", "form": "samimi"})
        other = turn("C", character="Ece", text="Yarın gelir misin?")
        lines = s["scenes"][0]["lines"]
        lines[1]["text"] = "Kaptan, bana yalan söyledin."
        lines.extend([other, turn("A", character="Deniz", text="Ece, sabah gelirim.")])
        s["scenes"][1]["lines"][0]["text"] = RETURN
        s["scenes"][1]["lines"].append(other.copy())
        replies(s)[2]["text"] = "Ece, sana yeniden güveniyorum."
        s["scenes"][2]["lines"].append(other.copy())
        direct(s)
        self.assertNotIn("trust", lines[-1])
        self.assertNotIn("trust", s["scenes"][1]["lines"][0])
        self.assertNotIn("trust", replies(s)[1])
        self.assertNotIn("trust", replies(s)[2])
        self.assertEqual(replies(s)[3]["trust"], {"name": "Can", "form": "temkinli"})
        self.assertEqual(s["trust_end"], [dict(PAIR, form="mesafeli")])

    def test_prior_closeness_goes_quiet_then_returns_across_episodes(self):
        s = dialogue(LOST, REPLY, STEP, REPLY, form="mesafeli")
        old = dict(PAIR, state="close")
        s["rapport_start"] = [old]
        direct(s)
        self.assertFalse(any(t.get("_rapport") for t in record(s)))
        self.assertEqual(s["rapport_end"], [old])
        note = {"episode": 1, "trust": s["trust_end"], "rapport": s["rapport_end"]}
        roster = {"actors": [{"name": "Can"}, {"name": "Deniz"}], "previous": note}
        self.assertNotIn('"close"', radio_profiles.story_guide(roster, 2))
        self.assertEqual(note["rapport"], [old])
        self.assertFalse(radio_trust.opening(roster, 3))
        self.assertFalse(radio_trust.opening(roster, 1))
        b = dialogue(REPLY, RETURN, REPLY, form="mesafeli")
        b["trust_start"] = radio_trust.opening(roster, 2)
        b["rapport_start"] = radio_rapport.opening(roster, 2)
        self.assertEqual(stages(direct(b)), ["ölçülü", "restored", "yumuşayan"])
        note.update(episode=2, trust=b["trust_end"], rapport=b["rapport_end"])
        c = dialogue(REPLY, REPLY, form="mesafeli")
        c["trust_start"] = radio_trust.opening(roster, 3)
        c["rapport_start"] = radio_rapport.opening(roster, 3)
        self.assertEqual(stages(direct(c)), ["rahatlayan", None])
        self.assertEqual(record(c)[-1]["_rapport"], "easy")
        self.assertEqual(c["trust_end"], [])
        note["trust"] *= 2
        self.assertEqual(radio_trust.opening(roster, 3), [])

    def test_protected_lines_neither_hasten_repair_nor_revert_to_warm_defaults(self):
        for change in (dict(direction="Sesini kıs."), dict(emotion="fear"), dict(physical_state="winded"),
                       dict(before="knock"), dict(direction="Sözünü kes."), dict(pause_ms=-100)):
            s = dialogue(LOST, RETURN, REPLY, REPLY, REPLY)
            replies(s)[2].update(change)
            self.assertEqual(stages(direct(s))[-3:], [None, "yumuşayan", "rahatlayan"])
            self.assertNotIn(address.manner("samimi").cue, record(s)[5]["direction"])
        s = dialogue(LOST, REPLY)
        cue = ("Sözcükleri tane tane aktar, " * 6).rstrip(", ") + "."
        replies(s)[1]["direction"] = cue
        direct(s)
        self.assertIn(cue, record(s)[3]["direction"])
        self.assertFalse(replies(s)[1]["trust_played"])
        self.assertNotIn("address", mix(dict(s, scenes=s["scenes"][-1:]))[2][1])

    def test_only_approved_silence_and_cues_are_used_in_the_listening_report(self):
        s = direct(dialogue(LOST, REPLY, REPLY, STEP, REPLY, RETURN, REPLY, REPLY))
        rows = []
        for n, item in enumerate(s["scenes"]):
            part = dict(s, scenes=[item])
            _, _, pair, gaps = mix(part, gap=160)
            self.assertFalse(mix(part, gap=160, breath=True)[-1])
            for gap in gaps:
                self.assertEqual(gap.trim, -{1: 65, 2: 135, 4: 100, 6: 60}[n]*MS)
            pair[1].update(line=n+1, radio_start_ms=n*6000+1250, radio_end_ms=n*6000+3400)
            rows.append(pair[1])
        self.assertEqual([rows[i]["address"]["gap_change_ms"] for i in (2, 4, 6)], [135, 100, 60])
        html = "".join(radio_quality.trust_clips(rows, {}))
        labels = ("Güven sarsıldı", "Mesafe sürüyor", "İlk güven işareti", "Temkinli yakınlaşma",
                  "Güven geri döndü", "İlk yumuşama", "Eski konuşma tonuna dönüş")
        offsets = [html.index(label) for label in labels]
        self.assertEqual(offsets, sorted(offsets))

    def test_workshop_rehearsal_resumes_as_one_take_with_unchanged_speech(self):
        with patch("socket.create_connection", side_effect=AssertionError):
            script, scenes = scene_rehearsal.prepare("dukkan")
            take, = scenes[0]["lines"]
            turns = take["turns"]
            self.assertEqual(len(turns), 6)
            self.assertEqual([t.get("_trust_form") for t in turns[1::2]], ["restored", "yumuşayan", "rahatlayan"])
            self.assertTrue(all(not t.get("_trust_form") for t in turns[::2]))
            engine = script["recording"]
            self.assertEqual(scenes, pilot.recording_scenes(json.loads(json.dumps(script)), engine["model"]))
            with patch.object(pilot_gemini, "generate_content", return_value={}) as api, \
                    patch.object(pilot_gemini, "_pcm", return_value=b""):
                pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
            self.assertEqual(api.call_count, 1)
            parts = api.call_args.args[1]["contents"][0]["parts"]
            self.assertEqual([p["text"] for p in parts], [t["text"] for t in scene_rehearsal._workshop()["scenes"][0]["lines"]])
            self.assertIn("eski sıcaklığın", parts[5]["speechMetadata"]["style"])
            self.assertIn("Ses rengini koru", parts[5]["speechMetadata"]["style"])
            self.assertIn("Kapıdan ona dön.", parts[5]["speechMetadata"]["style"])
            self.assertNotIn("eski sıcaklığın", parts[3]["speechMetadata"]["style"])
            legacy = dialogue(LOST, STEP, RETURN, REPLY, REPLY)
            radio_trust.prepare(legacy)
            self.assertEqual(replies(legacy)[3]["trust"]["form"], "yumuşayan")
            self.assertNotIn("trust", replies(legacy)[4])
            self.assertFalse(any(stages(legacy)))
