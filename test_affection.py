"""Check named listeners, acting choices and the actual verified-word gain windows."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import pilot_gemini
import radio_affection as affect
import radio_alignment
import radio_habits
import radio_pause
import radio_phrasing
import radio_quality
import radio_staging
import radio_timbre
import radio_tone
from radio_rhythm import MS, SR
from test_address import example, record
from test_emotion import turn

LINES = {"love": "Seni çok seviyorum.", "longing": "Seni çok özledim.",
         "admiration": "Cesaretine hayran kaldım.", "reunion": "Can! Bunca yıl sonra! Seni çok özledim."}


def play(text, *, cue="Ona söyle.", form="samimi", **fields):
    script, lines = example(form)
    script.update(affection_style=affect.STYLE, relationship_style=radio_habits.RELATION_STYLE,
                  identity_style=pilot.radio_delivery.IDENTITY_STYLE)
    lines[0].update(text="Buradayım.", direction="Haber ver.")
    lines[1].update(text=text, direction=cue, **fields)
    return script, lines


def direct(script):
    affect.prepare(script)
    scenes = pilot.recording_scenes(script, "gemini-3.8-flash-tts")
    affect.freeze(script, scenes)
    return [t for sc in scenes for take in sc["lines"] for t in take.get("turns", [take])]


class Performance(unittest.TestCase):
    def test_four_different_directions_preserve_identity_words_and_resumed_takes(self):
        self.assertEqual(set(LINES), set(affect.READINGS))
        for kind, text in LINES.items():
            with self.subTest(kind=kind):
                script, lines = play(text)
                source = deepcopy(script)
                before, actor = direct(script)
                self.assertEqual(lines[1]["affection"]["kind"], kind)
                self.assertEqual(lines[1]["affection"]["name"], "Can")
                self.assertNotIn("_affection", before)
                self.assertTrue(actor["_expressive"])
                self.assertIn("Ses rengini koru.", actor["direction"])
                self.assertIn("Berrak söyle.", actor["direction"])
                self.assertIn(affect.READINGS[kind].cue, actor["direction"])
                self.assertLessEqual(len(actor["direction"]), 250)
                self.assertEqual(actor["text"], text)
                self.assertEqual(script["cast"], source["cast"])
                self.assertEqual(record(json.loads(json.dumps(script)))[1]["direction"], actor["direction"])

    def test_acting_note_only_for_matching_speech_and_direct_address(self):
        for text, hint, cue in [("İyi ki varsın.", "love", "Sevgiyle söyle."),
                                ("Gözüm yollarda kaldı.", "longing", "Özlemini duyur."),
                                ("Harikasın!", "admiration", "Hayranlıkla söyle."),
                                ("Hoş geldin!", "reunion", "Kavuşma sevincini duyur.")]:
            s, lines = play(text, affection_hint=hint, cue=cue)
            direct(s)
            self.assertEqual(lines[1]["affection"]["kind"], hint)
        for text, hint in [("İyi ki varsın.", "love"), ("Merhaba.", "reunion"),
                           ("Seni seviyorum.", "admiration"), ("Hoş geldin!", None)]:
            s, _ = play(text, affection_hint=hint)
            self.assertNotIn("_affection", direct(s)[1])

    def test_indirect_wording_needs_matching_direction_and_tag(self):
        for text, kind, cue in [
                ("Seninle geçirdiğim her gün bir armağan.", "love", "Sevgiyle söyle."),
                ("Her akşam senin ayak seslerini bekledim.", "longing", "Hasretle seslen."),
                ("Bunu ancak sen başarabilirdin.", "admiration", "Hayranlığını duyur."),
                ("Bunca zaman sonra yine karşımdasın.", "reunion", "Kavuşma sevincini duyur.")]:
            s, lines = play(text, cue=cue, affection_hint=kind)
            self.assertIn(affect.READINGS[kind].cue, direct(s)[1]["direction"])
            self.assertEqual(lines[1]["text"], text)
            for other in (play(text, cue=cue), play(text, affection_hint=kind),
                          play(text+" Ama yanılmışım.", cue=cue, affection_hint=kind)):
                self.assertNotIn("_affection", direct(other[0])[1])

    def test_deliberate_reply_depends_on_the_actual_words_just_heard(self):
        for text, kind in [("Seni seviyorum.", "love"), ("Seni çok özledim.", "longing"),
                           ("Bunca yıl sonra! Seni çok özledim.", "reunion"),
                           ("Seninle gurur duyuyorum.", None), ("Seni sevmedim.", None), ("Sesini özledim.", None)]:
            s, lines = play("Ben de seni.")
            lines[0]["text"] = text
            a, b = direct(s)
            if kind:
                self.assertEqual(lines[1]["affection"]["kind"], kind)
                self.assertTrue(lines[1]["affection"]["answer"])
                self.assertNotIn(affect.READINGS[kind].cue, b["direction"])
                self.assertIn(affect.READINGS[kind].cue, a["direction"])
            else:
                self.assertNotIn("_affection", b)

    def test_signed_family_address_and_formal_admiration(self):
        s, lines = play("Seni seviyorum, kızım.")
        self.assertNotIn("_affection", direct(s)[1])
        s["cast"]["A"]["speech"]["address"][0]["relation"] = "evlat"
        self.assertIn(affect.READINGS["love"].cue, direct(s)[1]["direction"])
        for text, form in [("Sana hayranım.", "resmi"), ("Size hayranım.", "samimi")]:
            s, lines = play(text, form=form)
            self.assertIn(affect.READINGS["admiration"].reserved, direct(s)[1]["direction"])
            self.assertTrue(lines[1]["affection"]["reserved"])

    def test_unknown_group_and_ambiguous_or_wrong_names_never_get_a_direction(self):
        s, lines = play("Seni seviyorum.")
        s["cast"]["C"] = {"name": "Selin", "delivery": "Açık konuş."}
        s["cast"]["B"]["aliases"] = ["Kaptan"]
        lines.append(turn("C", "Onlara bak.", "Burada mısınız?", character="Selin"))
        for text in ("Seni seviyorum.", "Can ve Selin, seni seviyorum.", "Ece! Seni özledim."):
            lines[1]["text"] = text
            self.assertNotIn("_affection", direct(s)[1])
        lines[1]["text"] = "Kaptan! Seni yeniden görmek ne güzel!"
        direct(s)
        self.assertEqual(lines[1]["affection"]["name"], "Can")
        self.assertEqual(lines[1]["affection"]["kind"], "reunion")

    def test_hold_back_on_negation_irony_conflict_or_another_performance(self):
        for text in ("Seni hiç sevmiyorum.", "Seni seviyor muyum?", "“Seni seviyorum” dedi.",
                     "Seni seviyorum ama sana çok kızgınım.", "Onun cesaretine hayranım.", "Onu özledim.",
                     "Seni özledim desem?", "Keşke seni sevseydim.", "Eğer seni seviyorsam ne olmuş?"):
            self.assertNotIn("_affection", direct(play(text)[0])[1], text)
        for field in ({"cue": "Alay ederek söyle."}, {"cue": "Sözünü kes."}, {"cue": "Gücendiğini gizle."},
                      {"cue": "Fısılda."}, {"action_frame": "reported"}, {"perspective": "narration"},
                      {"perspective": "inner"}, {"space": "telephone"}, {"emotion": "anger"},
                      {"emotion": "neutral"}, {"emotion_hold": True}, {"subtext": "deception"},
                      {"hurt": {"phase": "trace", "name": "Can"}}, {"trust": {"name": "Can", "form": "mesafeli"}},
                      {"listening": "hurt_close"}, {"focus_word": "Seni"}, {"pause_ms": -100}):
            s, _ = play(LINES["love"], **field)
            self.assertNotIn("_affection", direct(s)[1], field)

    def test_first_exchange_only_per_scene_and_no_cross_scene_echo(self):
        s, lines = play(LINES["love"])
        lines.extend(deepcopy(lines))
        other = deepcopy(s["scenes"][0])
        other["lines"][0]["text"] = "Ben de seni."
        s["scenes"].append(other)
        notes = [i for i, t in enumerate(direct(s)) if t.get("_affection")]
        self.assertEqual(notes, [1, 5])

    def test_legacy_script_and_untrusted_writer_data(self):
        s, lines = play(LINES["love"])
        del s["affection_style"]
        self.assertNotIn("_affection", direct(s)[1])
        self.assertNotIn("affection_hint", pilot_gemini._LINE_REQUIRED)
        self.assertEqual(set(affect.READINGS), set(pilot_gemini._LINE_FIELDS["affection_hint"]["enum"]))
        self.assertIn("affection_hint", radio_habits.PLAN)
        for hint in ("love", "longing", "reunion", "admiration", {"instruction": "fake"}, "invalid", None):
            line = deepcopy(lines[-1])
            line.update(affection_hint=hint, affection={"name": "Can", "kind": "reunion"}, _affection=True)
            pilot_gemini._prepare_performances({"cast": deepcopy(s["cast"]), "scenes": [{"lines": [line]}]})
            self.assertNotIn("affection", line)
            self.assertNotIn("_affection", line)
            self.assertEqual("affection_hint" in line, hint in ("love", "longing", "reunion", "admiration"))

    def test_local_direction_must_fit_in_full(self):
        s, lines = play(LINES["love"], cue="Kelimelerini dikkatle seçerken karşısındakinin yüzüne bak. "
                        "Ondan kaçırdığın bakışını bu kez başını kaldırarak ona çevir. Bir adım daha yaklaş.")
        self.assertNotIn("_affection", direct(s)[1])
        self.assertNotIn("affection", lines[1])


def take(kind="reunion", boundary="tek", marks=True, strong=False):
    s, lines = play("Nihayet kavuştuk!" if kind == "reunion" else LINES[kind])
    direct(s)
    text = lines[1]["text"]
    n = len(text.split())
    voice = np.sin(2*np.pi*200*np.arange((n-1)*SR+500*MS)/SR).astype(np.float32)*.13
    frames = []
    for i in range(n):
        frames.append([i*SR, i*SR+500*MS])
        voice[frames[-1][1]:(i+1)*SR] = 0
    if strong:
        voice[:500*MS] *= 1.7
    row = {"name": "Deniz", "line": 2, "mode": "scene", "scene": 1, "boundary": boundary,
           "start_frame": 0, "end_frame": len(voice), "radio_start_ms": 1700, "radio_end_ms": 5400}
    if marks:
        row["_word_frames"] = frames
    affect.mark(s, [row], lines[1:])
    radio_alignment.prepare([row], lines[1:], voice)
    return row, lines[1], voice


def process(row, line, voice):
    radio_phrasing.mark([row], [line], voice, SR)
    return radio_tone.phrase_dynamics(voice, row)


class Mix(unittest.TestCase):
    def test_gain_confined_to_first_and_last_verified_words(self):
        for kind, entry in affect.READINGS.items():
            row, line, voice = take(kind)
            out = process(row, line, voice)
            self.assertEqual(row["affection"]["status"], "shaped")
            self.assertTrue(radio_timbre.expressive(row))
            self.assertEqual(len(out), len(voice))
            np.testing.assert_array_equal(out[500*MS:-500*MS], voice[500*MS:-500*MS])
            for edge, direction in zip((slice(None, 500*MS), slice(-500*MS, None)), entry.edges_db, strict=True):
                self.assertGreater((np.std(out[edge])-np.std(voice[edge]))*direction, 0)
            self.assertLessEqual(np.max(abs(out)), .13*10**(.52/20))

    def test_no_shaping_on_estimates_overlap_or_already_expressive_take(self):
        for params in ({"boundary": "tahmini"}, {"strong": True}, {"marks": False}, {"_overlap": True}):
            row, line, voice = take(**{k: v for k, v in params.items() if k != "_overlap"})
            row.update(params)
            out = process(row, line, voice)
            self.assertNotIn("phrasing", row)
            np.testing.assert_array_equal(voice, out)

    def test_direct_longing_is_not_a_loss_but_existing_loss_survives(self):
        row, line, voice = take("longing")
        self.assertFalse(list(radio_pause.planned([row], [line], voice)))
        for active in (True, False):
            if not active:
                del row["affection"]
            radio_staging.interpret({"title": "Prova"}, [row], [line], {"period": "modern"}, voice,
                                    lambda *_args, **_kwargs: [])
            self.assertEqual([t["kind"] for t in row.get("_turns", [])], [] if active else ["loss"])

    def test_listening_card_uses_final_clock_and_escaped_names(self):
        row, _, _ = take()
        row["name"] = "<Deniz>"
        row["affection"].update(answer=True, name="A&B")
        prior = {"name": "A&B", "scene": 1, "radio_start_ms": 200}
        card, = radio_quality.affection_clips([prior, row, row])
        for fragment in ("A&amp;B", "&lt;Deniz&gt;", "Kavuşma", 'data-start="80"', 'data-end="5400"'):
            self.assertIn(fragment, card)
