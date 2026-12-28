"""Dry takes and acting notes for changing one's mind within a single line."""
import json
import unittest
from copy import deepcopy

import numpy as np

import pilot
import radio_address
import radio_delivery
import radio_exchange
import radio_perception
import radio_phrasing
import radio_quality
import radio_rethink as rt
import radio_rhythm
import radio_tone
from radio_rhythm import MS, SR
from test_interplay import ip, project, record, turn

DATE = "Salı… hayır, çarşamba."


def script(text=DATE, cue="Ona söyle.", **fields):
    return project(turn("A", cue, text, **fields), conversation_style=ip.CONVERSATION_STYLE,
                   rethink_style=rt.STYLE)


def freeze(s):
    rt.freeze(s, pilot.recording_scenes(s, "single"))


class Acting(unittest.TestCase):
    def test_three_readings_in_dialogue_and_recovery(self):
        for text, cue, kind, cut in [
                ("Ben… yok, biz kazanacağız.", "Kendini düzelt.", "correct", 1),
                ("Senin yüzünden! Bunu söylememeliydim.", "Pişmanlıkla söyle.", "regret", 2),
                ("Sana bir şey… neyse, boş ver.", "Söylemekten vazgeç.", "withdraw", 3)]:
            s = project(turn("A", text="Ne oldu?"), turn("B", cue, text),
                        conversation_style=ip.CONVERSATION_STYLE, rethink_style=rt.STYLE)
            source = deepcopy(s)
            scenes = pilot.recording_scenes(s, "gemini-3.8-flash-tts")
            b = record(s)[1]
            self.assertEqual(source, s)
            self.assertEqual((b["text"], b["speaker"]), (text, "B"))
            self.assertIn(rt.READINGS[kind].cue, b["direction"])
            self.assertIn(cue, b["direction"])
            self.assertLessEqual(len(b["direction"]), 250)
            rt.freeze(s, scenes)
            saved = s["scenes"][0]["lines"][1]["rethink"]
            self.assertEqual((saved["kind"], saved["after_word"]), (kind, cut))
            restored = record(json.loads(json.dumps(s)), "single")[1]
            self.assertEqual(saved, restored["_rethink"])
            self.assertEqual(b["direction"], restored["direction"])

    def test_known_switch_and_apology_with_evidence(self):
        for text in (DATE, "Salı, daha doğrusu çarşamba.", "Salı... pardon, çarşamba."):
            self.assertEqual(rt.identify(text, ""), ("correct", 1))
        self.assertEqual(rt.identify("Git! Özür dilerim.", "pismanlikla"), ("regret", 1))
        self.assertEqual(rt.identify("Söyleyecektim — vazgeçtim.", ""), ("withdraw", 1))
        self.assertEqual(rt.identify("Gidiyorum. Sözümü geri alıyorum.", ""), ("regret", 1))

    def test_no_guess_from_punctuation_report_questions_or_conflicts(self):
        for text in ("Dün… yok oldu.", "Git! Özür dilerim.", "Anladım… neyse ki.",
                     "Ben… ben dönerim.", "Salı… hayır, çarşamba mı?", "Gün… hayır, saat... yok, dakika.",
                     "Saat üç… hayır, 4.", "Salı… hayır, çarşamba dedi.", "“Git! Keşke demeseydim.”",
                     "Yanılmışım. Bunu söylememeliydim sanıyorsun.", "Ben…"):
            self.assertIsNone(rt.identify(text, ""), text)
        for cue in ("Tek nefeste söyle.", "Alayla söyle.", "Hiç durma.", "Vurgula.", "Pişman olma."):
            self.assertNotIn("_rethink", record(script(cue=cue))[0], cue)
        for field in ({"perspective": "narration"}, {"action_frame": "reported"}, {"emotion": "neutral"},
                      {"space": "telephone"}, {"during": "paper"}, {"pause_ms": -40}):
            self.assertNotIn("_rethink", record(script(**field))[0], field)

    def test_voice_identity_and_pace(self):
        for pace, target in [("atik", 270), ("ölçülü", 335)]:
            s = script()
            s["cast"] = {"A": {"name": "Ada", "delivery": "Net konuş.", "speech": {"pace": pace}}}
            b = record(s)[0]
            self.assertIn("Net konuş.", b["direction"])
            self.assertIn("Ses rengini koru.", b["direction"])
            self.assertEqual(b["_rethink"]["target_ms"], target)
        long = script(cue="Sözünü dinletirken gözlerini karşısındakinden ayırma. "
                          "Ona gideceğiniz tarihi hatırlatırken yanlış anlaşılmaktan korktuğunu sezdir. "
                          "Takvime baktığında tarihin değiştiğini anlamışsın.")
        freeze(long)
        self.assertNotIn("rethink", long["scenes"][0]["lines"][0])

    def test_legacy_and_locked_decisions(self):
        s = script()
        del s["rethink_style"]
        freeze(s)
        self.assertNotIn("rethink_locked", s)
        self.assertNotIn("_rethink", record(s)[0])
        self.assertTrue(radio_exchange.correction(DATE))
        self.assertTrue(radio_exchange.correction("Ben… ben dönerim.", repetitions_only=True))
        s = script()
        freeze(s)
        line = s["scenes"][0]["lines"][0]
        line["rethink"]["target_ms"] = 4000
        self.assertNotIn("_rethink", record(s)[0])
        line.pop("rethink")
        self.assertNotIn("_rethink", record(s)[0])


class UnsaidThought(unittest.TestCase):
    @staticmethod
    def staged(text="Ben aslında… Çayın soğuyor.", cue=rt.REDIRECT_NOTE, **fields):
        s = script(text, cue, **fields)
        s["redirect_style"] = rt.REDIRECT_STYLE
        return s

    def test_restart_in_the_same_voice_with_or_without_an_explicit_note(self):
        for text, cue, cut in [
                ("Ben aslında… Çayın soğuyor.", rt.REDIRECT_NOTE, 2),
                ("Size söylemem gereken… Şu pencereyi açar mısınız?", rt.REDIRECT_NOTE, 3),
                ("Ben sana — Neyse, hava serinledi.", "Yalın söyle.", 2),
                ("Sana bir şey... Neyse, eve gidelim mi?", "Konuş.", 3)]:
            with self.subTest(text=text):
                s = self.staged(text, cue)
                turn = record(s)[0]
                self.assertEqual(turn["text"], text)
                self.assertEqual(turn["_rethink"], {"kind": "redirect", "after_word": cut, "target_ms": 360})
                self.assertNotIn(rt.REDIRECT_NOTE, turn["direction"])
                self.assertIn(rt.READINGS["redirect"].cue, turn["direction"])
                self.assertIn("Yaşın ve aksanın aynı", turn["direction"])
                self.assertLessEqual(len(turn["direction"]), 250)
                freeze(s)
                self.assertEqual(record(json.loads(json.dumps(s)))[0]["direction"], turn["direction"])

    def test_rehearsal_has_one_change_inside_a_single_joint_take(self):
        import scene_rehearsal
        s, scenes = scene_rehearsal.prepare("cay")
        take, = scenes[0]["lines"]
        turns = take["turns"]
        self.assertEqual([t["speaker"] for t in turns], list("ABABAB"))
        self.assertEqual([i for i, t in enumerate(turns) if t.get("_rethink")], [3])
        self.assertEqual(turns[3]["_rethink"], {"kind": "redirect", "after_word": 3, "target_ms": 395})
        self.assertEqual(turns[3]["direction"], record(s, "single")[3]["direction"])
        self.assertEqual(turns[3]["text"], "Sana söylemem gereken… Neyse, çayın soğuyor.")
        self.assertFalse(any(t.get("insight") or t.get("intake") for t in turns))

    def test_writer_tag_and_a_suitable_restart_are_both_needed_for_an_ambiguous_opening(self):
        for text in ("Ben aslında… Çayın soğuyor.", "Bir an… Neyse, özür dilerim.",
                     "Ben aslında… Neyse ki yetiştik.", "Sana bir şey… Neyse, ben aslında…",
                     "Sana bir şey… Neyse, hemen koş.", "Ben aslında… Neyse, çayın soğuyor dedi.",
                     "Sana bir şey… Neyse, önemli değil artık.", "Sana bir şey… Neyse, daha doğrusu yarın.",
                     "Ben aslında… Neyse, çayın soğuyor. Kapıyı kapat.", "Ben aslında…", "Ben aslında."):
            with self.subTest(text=text):
                self.assertIsNone(rt.redirect(text, ""))
        for text in ("“Ben aslında… Çayın soğuyor.”", "Bana dedi ki… Çayın soğuyor.",
                     "Lokma… lokma.", "Ben aslında… Neyse ki geldim.", "Ben aslında… Ben aslında iyiyim.",
                     "Ben aslında… Neyse, boş ver.", "Ben aslında… Hayır, ben istemem."):
            self.assertIsNone(rt.redirect(text, rt.plain(rt.REDIRECT_NOTE)), text)
        self.assertEqual(record(self.staged("Sana bir şey… Neyse, boş ver."))[0]["_rethink"]["kind"], "withdraw")
        self.assertEqual(record(self.staged("Nasıl desem… Yoruldum.", "Sözü ara."))[0]["_rethink"]["kind"],
                         "find_word")

    def test_director_notes_urgency_and_existing_projects(self):
        for fields in ({"perspective": "inner"}, {"action_frame": "reported"}, {"space": "telephone"},
                       {"emotion": "anger"}, {"pause_ms": -80}, {"during": "knock"}, {"before": "paper"},
                       {"subtext": "deception"}, {"word_reaction": "hurt"}, {"notices": "miss"}):
            self.assertNotIn("_rethink", record(self.staged(**fields))[0], fields)
        for cue in ("Tek nefeste söyle.", "Konuyu değiştirme.", "Sözünü tamamla.",
                    "Hiç durma.", "Alayla konuş.", "Hemen karşılık ver."):
            turn = record(self.staged(cue=rt.REDIRECT_NOTE+" "+cue))[0]
            self.assertNotIn("_rethink", turn, cue)
            self.assertNotIn(rt.REDIRECT_NOTE, turn["direction"])
        searching = record(self.staged(cue=rt.REDIRECT_NOTE+" Sözü ara."))[0]
        self.assertEqual(searching["_rethink"]["kind"], "find_word")
        self.assertNotIn(rt.REDIRECT_NOTE, searching["direction"])
        spoken = record(self.staged(cue=rt.REDIRECT_NOTE+" Bir an dur. Son sözü net söyle."))[0]
        self.assertEqual(spoken["direction"].count("dur."), 1)
        self.assertIn("Son sözü net söyle.", spoken["direction"])
        old = self.staged()
        old.pop("redirect_style")
        freeze(old)
        old["redirect_style"] = rt.REDIRECT_STYLE
        self.assertNotIn("_rethink", record(old)[0])
        long_note = rt.REDIRECT_NOTE+" "+("Sözcükleri tane tane söyle, "*6).strip(", ")+"."
        self.assertNotIn("_rethink", record(self.staged(cue=long_note))[0])

    def test_abandoned_disclosure_does_not_transfer_knowledge(self):
        from test_knowledge import TOPIC, history, line, play
        lines = [line("B", "Ben aslında… Neyse, çayın soğuyor.", "reveal", direction=rt.REDIRECT_NOTE),
                 line("A", "Seni dinliyorum.", "learn")]
        s = play(lines)
        s["redirect_style"] = rt.REDIRECT_STYLE
        marks, end = pilot.radio_knowledge.track(s, history("known"))
        self.assertEqual(marks, [None, None])
        self.assertEqual(end, history("known"))
        lines.extend([line("B", "Mektubu Ada yazdı.", "reveal"), line("A", "Bunu bilmiyordum.", "learn")])
        marks, end = pilot.radio_knowledge.track(s, history("known"))
        self.assertEqual(marks[3]["kind"], "discover")
        self.assertEqual(marks[3]["topic"], TOPIC)

    def test_only_trim_confirmed_silence_around_a_real_breath(self):
        for mode in ("clear", "breath", "noise", "no_marks", "legacy", "deliberate", "too_long", "short"):
            with self.subTest(mode=mode):
                pause = {"too_long": 2050, "short": 800}.get(mode, 1400)
                _, row, base = take(pause, boundary="tahmini", marked=False)
                s = self.staged()
                if mode != "legacy":
                    s["unsaid_style"] = radio_perception.UNSAID_STYLE
                freeze(s)
                if mode != "no_marks":
                    row["_word_frames"] = [[0, 250*MS], [280*MS, 690*MS],
                                           [(710+pause)*MS, (1200+pause)*MS], [(1240+pause)*MS, len(base)]]
                if mode == "breath":
                    base[1400*MS:1560*MS, 1] = .02
                if mode == "noise":
                    base[700*MS:(700+pause)*MS, 1] = .0005
                if mode == "deliberate":
                    row["_intentional"] = True
                out, meta, gaps, _ = mix(s, row, base)
                if mode not in ("clear", "breath"):
                    self.assertFalse(gaps)
                    np.testing.assert_array_equal(out, base)
                    continue
                self.assertEqual(len(gaps), 1)
                self.assertEqual(row["rethink"]["removed_ms"], 280)
                self.assertEqual(row["rethink"]["duration_ms"], 1140)
                self.assertEqual(len(out), len(base)-280*MS)
                self.assertEqual(meta["takes"][0]["end"], len(out))
                self.assertEqual(row["_word_frames"][2][0], (710+pause-280)*MS)
                np.testing.assert_array_equal(out[out != 0], base[base != 0])
                row.update(radio_start_ms=0, radio_end_ms=row["end_ms"])
                self.assertIn("1420 ms → 1140 ms", "".join(radio_quality.rethink_clips([row])))

    def test_protect_the_last_syllable_and_any_real_inhale(self):
        for reason in ("clear", "missing", "breath", "word", "long"):
            with self.subTest(reason=reason):
                pause = 540 if reason == "long" else 200
                _, row, base = take(pause, boundary="tahmini")
                s = self.staged()
                freeze(s)
                row["_word_frames"] = [[0, 250*MS], [280*MS, 690*MS],
                                       [(710+pause)*MS, 1500*MS], [1510*MS, (2010+pause)*MS]]
                if reason == "missing":
                    row.pop("_word_frames")
                if reason == "breath":
                    base[790*MS:810*MS, 1] = .025
                if reason == "word":
                    row["_word_frames"][1][1] = 740*MS
                out, _, gaps, shaped = mix(s, row, base)
                if reason == "clear":
                    self.assertEqual(row["rethink"]["added_ms"], 90)
                    self.assertEqual(len(gaps), 1)
                    self.assertLess(np.std(shaped[:700*MS]), np.std(out[:700*MS, 0]))
                    self.assertGreater(np.std(shaped[-1320*MS:]), np.std(out[-1320*MS:, 0]))
                    np.testing.assert_array_equal(out[out != 0], base[base != 0])
                else:
                    self.assertFalse(gaps)
                    np.testing.assert_array_equal(out, base)


class ThinkingAloud(unittest.TestCase):
    def test_the_thought_changes_inside_the_line_in_several_genres(self):
        for text, cue, kind, cut in [
                ("Nasıl desem… Kırıcı oldu.", "Sözü ara.", "find_word", 2),
                ("Adı neydi? Leyla.", "Adını hatırla.", "find_word", 2),
                ("Bu biraz… tuhaf bir teklif.", "Doğru kelimeyi ara.", "find_word", 2),
                ("Hatta bir ara... Dur bakayım. O gezgin sen miydin?", "Oyununu çöz.", "connect", 3),
                ("Kırık saat! Demek bu yüzden kaçtı.", "İki olayı birleştir.", "connect", 2),
                ("Seçebildiğim kadarıyla… Karşı kıyı burası.", "Cevabından emin ol.", "settle", 2),
                ("Sanırım… Evet, doğru yol bu.", "Son söze doğru netleş.", "settle", 1),
                ("Burada kalalım. Yok, en iyisi yola çıkalım.", "Fikrini değiştir.", "revise", 2)]:
            with self.subTest(text=text):
                s = project(turn("A", text="Ne oldu?"), turn("B", cue, text),
                            conversation_style=ip.CONVERSATION_STYLE, rethink_style=rt.STYLE)
                old = deepcopy(s)
                answer = record(s)[1]
                self.assertEqual(s, old)
                self.assertEqual(answer["text"], text)
                self.assertNotIn("_response", answer)
                self.assertIn(rt.READINGS[kind].cue, answer["direction"])
                self.assertIn(cue, answer["direction"])
                self.assertIn("Yaşın ve aksanın aynı kalsın.", answer["direction"])
                self.assertLessEqual(len(answer["direction"]), 250)
                freeze(s)
                saved = s["scenes"][0]["lines"][1]["rethink"]
                self.assertEqual((saved["kind"], saved["after_word"]), (kind, cut))
                again = record(json.loads(json.dumps(s)), "single")[1]
                self.assertEqual(answer["direction"], again["direction"])
                self.assertEqual(again["_rethink"], saved)

    def test_a_realization_replaces_only_an_ordinary_familiar_greeting(self):
        s = project(turn("A", text="Saat durmuş."), turn("B", "İki olayı birleştir.",
                    "Kırık saat! Demek bu yüzden kaçtı."), rethink_style=rt.STYLE,
                    address_style=radio_address.STYLE)
        s["cast"] = {"A": {"name": "Ada"}, "B": {"name": "Can", "delivery": "Tok konuş.",
                     "speech": {"pace": "atik", "address": [{"name": "Ada", "form": "samimi"}]}}}
        b = record(s)[1]
        self.assertIn("Tok konuş.", b["direction"])
        self.assertNotIn("Sözü rahatça karşıla", b["direction"])
        self.assertEqual(b["_rethink"]["target_ms"], 225)
        s["scenes"][0]["lines"][1]["trust"] = {"event": "lost"}
        self.assertNotIn("_rethink", record(s)[1])

    def test_preserves_fading_feeling_and_one_directed_stop(self):
        line = turn("A", "Anının ortasında dur, bağlantıyı kur.",
                    "Okudum elbette. Hatta bir ara... Dur bakayım. O gezgin sen miydin?")
        beat = dict(source="memory", stage="carry", emotion="sorrow", strength=.38, replies=5)
        s = script()
        t = radio_delivery.stable(line, line, s, beat)
        self.assertEqual(t["_rethink"]["after_word"], 5)
        self.assertIn("Hüznünü", t["direction"])
        self.assertIn("sesin hafifçe canlansın", t["direction"])
        self.assertNotIn("Kısa bir es", t["direction"])
        for strong in (dict(beat, strength=.9), dict(beat, stage="held"), dict(beat, unresolved=True)):
            self.assertNotIn("_rethink", radio_delivery.stable(line, line, s, strong))

    def test_ambiguous_or_urgent_speech_and_staged_cues_are_left_alone(self):
        for text, cue in [("Yarın… belki.", "Ona söyle."), ("Adı neydi?", "Hatırla."),
                          ("Adı neydi? Soyadını da yaz.", "Ona sor."), ("Nasıl desem… Çabuk kaç!", "Sözü ara."),
                          ("Yani… Dur! Orada kal.", "Uyar."), ("Şimdi… buradayım.", "Netleş."),
                          ("Peki. Demek yarın.", "Net konuş."), ("Nasıl desem… bunu… kırıldım.", "Sözü ara."),
                          ("“Nasıl desem… Kırıldım.”", "Sözü ara."), ("Nasıl desem… unuttum dedi.", "Anlat."),
                          ("Nasıl desem… Kırıldım.", "Tek nefeste söyle."),
                          ("Nasıl desem… Kırıldım.", "Hiç düşünmeden söyle."),
                          ("Hemen… evet, yap.", "Hemen netleş."), ("Nasıl desem… Kırıldım.", "Sözü arama.")]:
            self.assertNotIn("_rethink", record(script(text, cue))[0], text)
        for fields in (dict(emotion="anger"), dict(perspective="inner"), dict(affection={"kind": "love"}),
                       dict(action_frame="reported"), dict(during="door"), dict(focus_word="kırıldım")):
            self.assertNotIn("_rethink", record(script("Nasıl desem… Kırıldım.", **fields))[0], fields)

    def test_old_and_locked_scripts_never_gain_a_new_pause(self):
        old = script("Nasıl desem… Kırıldım.")
        old["rethink_style"] = rt.LEGACY_STYLE
        freeze(old)
        self.assertNotIn("_rethink", record(old)[0])
        old["rethink_style"] = rt.STYLE
        self.assertNotIn("_rethink", record(old)[0])
        old = script()
        old["rethink_style"] = rt.LEGACY_STYLE
        freeze(old)
        self.assertEqual(record(old)[0]["_rethink"]["kind"], "correct")


def take(pause=180, *, marked=True, boundary="tek", text=DATE):
    s = script(text)
    freeze(s)
    length = 2020+pause
    waves = np.sin(2*np.pi*200*np.arange(length*MS)/SR).astype(np.float32)*.13
    waves[700*MS:(700+pause)*MS] = 0
    base = np.column_stack((waves, waves))
    row = {"start_frame": 0, "end_frame": len(base), "start_ms": 0, "end_ms": length,
           "scene": 1, "line": 1, "group": 1, "name": "Ada", "boundary": boundary, "mode": "scene",
           "before": "none", "during": "none", "after": "none", "music_cue": "none"}
    if marked:
        row["_word_frames"] = [[0, 690*MS], [(710+pause)*MS, 1300*MS], [1400*MS, (length-10)*MS]]
    return s, row, base


def mix(s, row, base):
    lines = s["scenes"][0]["lines"]
    out, meta, gaps = radio_rhythm.arrange(base, [row], lines, {"takes": [{"start": 0, "end": len(base)}]}, script=s)
    radio_phrasing.mark([row], lines, out[:, 0], SR)
    return out, meta, gaps, radio_tone.phrase_dynamics(out[:, 0], row)


class Studio(unittest.TestCase):
    def test_only_verified_thought_pauses_receive_a_small_extension(self):
        for ms, added in [(150, 90), (200, 75), (260, 0), (400, 0)]:
            with self.subTest(ms=ms):
                s, row, base = take(ms, text="Nasıl desem… Kırıldım.")
                row["_word_frames"] = [[0, 300*MS], [310*MS, 690*MS], [(710+ms)*MS, len(base)-10*MS]]
                out, meta, gaps, shaped = mix(s, row, base)
                self.assertEqual(row["rethink"]["kind"], "find_word")
                self.assertEqual(row["rethink"]["added_ms"], added)
                self.assertEqual(row["rethink"]["duration_ms"], ms+added)
                self.assertEqual(row["_word_frames"][2][0], (710+ms+added)*MS)
                self.assertEqual(len(out), meta["takes"][0]["end"])
                self.assertEqual(len(gaps), int(added > 0))
                np.testing.assert_array_equal(out[:700*MS], base[:700*MS])
                np.testing.assert_array_equal(out[(700+ms+added)*MS:], base[(700+ms)*MS:])
                self.assertFalse(shaped[700*MS:(700+ms+added)*MS].any())

    def test_never_guess_a_word_boundary_or_extend_a_breath(self):
        for problem in ("missing", "wrong_word", "breath", "overlap", "unsafe"):
            s, row, base = take(text="Nasıl desem… Kırıldım.", marked=False)
            if problem != "missing":
                row["_word_frames"] = [[0, 300*MS], [310*MS, 690*MS], [890*MS, len(base)-10*MS]]
            if problem == "wrong_word":
                row["_word_frames"][1][1] = 815*MS
            if problem == "breath":
                base[790*MS:795*MS, 1] = .02
            if problem == "overlap":
                row["_overlap"] = True
            if problem == "unsafe":
                row["during"] = "knock"
            out, _, gaps, shaped = mix(s, row, base)
            self.assertFalse(gaps, problem)
            self.assertEqual(row["rethink"]["status"], "directed", problem)
            np.testing.assert_array_equal(out, base)
            np.testing.assert_array_equal(shaped, base[:, 0])

    def test_only_lengthens_the_pause_and_remaps_the_next_word(self):
        s, row, base = take()
        out, meta, gaps, shaped = mix(s, row, base)
        self.assertEqual(row["rethink"]["status"], "shaped")
        self.assertEqual([g.response for g in gaps], ["self_edit"])
        self.assertEqual(row["rethink"]["added_ms"], 120)
        self.assertEqual(row["_word_frames"][1][0], 1010*MS)
        self.assertEqual(row["end_ms"], 2320)
        self.assertEqual(len(out), meta["takes"][0]["end"])
        np.testing.assert_array_equal(out[:700*MS], base[:700*MS])
        np.testing.assert_array_equal(out[1000*MS:], base[880*MS:])
        self.assertFalse(shaped[700*MS:1000*MS].any())
        self.assertLess(np.std(shaped[:700*MS]), np.std(out[:700*MS, 0]))
        self.assertGreater(np.std(shaped[1000*MS:]), np.std(out[1000*MS:, 0]))
        self.assertLessEqual(np.max(abs(shaped)), .13*10**(.65/20))
        np.testing.assert_array_equal(shaped[1480*MS:], out[1480*MS:, 0])
        row.update(name="<Ada>", radio_start_ms=200, radio_end_ms=2520)
        clips = list(radio_quality.rethink_clips([row, row]))
        self.assertEqual(len(clips), 1)
        self.assertIn("&lt;Ada&gt;", clips[0])
        self.assertIn("180 ms → 300 ms", clips[0])
        self.assertIn('data-end="2520"', clips[0])

    def test_never_compress_or_exaggerate(self):
        for pause, added in [(150, 145), (260, 0), (420, 0)]:
            s, row, base = take(pause, marked=False)
            base[700*MS+pause*MS:] *= 1.6
            out, _, _, shaped = mix(s, row, base)
            self.assertEqual(row["rethink"]["added_ms"], added)
            self.assertEqual(len(out)-len(base), added*MS)
            np.testing.assert_array_equal(out[:, 0], shaped)

    def test_regret_and_withdrawal_have_different_contours(self):
        for text, kind, emphasis in [("Senin yüzünden! Bunu söylememeliydim.", "regret", 1),
                                     ("Sana… neyse, boş ver.", "withdraw", -1)]:
            s, row, base = take(310, marked=False, text=text)
            out, _, _, shaped = mix(s, row, base)
            self.assertEqual(row["rethink"]["kind"], kind)
            self.assertEqual(row["rethink"]["duration_ms"], rt.READINGS[kind].wait_ms)
            delta = np.std(shaped[:700*MS])-np.std(out[:700*MS, 0])
            self.assertGreater(delta*emphasis, 0)
            self.assertLess(np.std(shaped[-1320*MS:]), np.std(out[-1320*MS:, 0]))

    def test_shared_take_with_verified_words_and_edit_limit(self):
        s, row, base = take(boundary="tahmini")
        other = deepcopy(row)
        other.update(line=2, start_frame=len(base), end_frame=2*len(base), start_ms=2200, end_ms=4400)
        lines = s["scenes"][0]["lines"]
        lines.append(deepcopy(lines[0]))
        both = np.concatenate((base, base))
        out, _, gaps = radio_rhythm.arrange(both, [row, other], lines,
                                            {"takes": [{"start": 0, "end": len(both)}]}, script=s)
        self.assertEqual([g.line for g in gaps], [1])
        self.assertEqual(row["rethink"]["duration_ms"], 300)
        self.assertEqual(other["rethink"]["status"], "directed")
        self.assertEqual(other["start_ms"], 2320)
        np.testing.assert_array_equal(out[other["start_frame"]:], base)

    def test_veto_when_consonant_breath_or_timing_is_in_doubt(self):
        for reason in ("noise", "missing", "ambiguous", "marks", "overlap", "short", "changed", "effect"):
            s, row, base = take(95 if reason == "short" else 180, marked=reason not in ("missing", "ambiguous"))
            if reason == "noise":
                base[735*MS:747*MS, 1] = .03
            if reason == "missing":
                row["boundary"] = "tahmini"
            if reason == "ambiguous":
                base[1350*MS:1600*MS] = 0
            if reason == "marks":
                row["_word_frames"][0][1] = 800*MS
            if reason == "overlap":
                row["_overlap"] = True
            if reason == "effect":
                row["during"] = "paper"
            if reason == "changed":
                s["scenes"][0]["lines"][0]["text"] = "Salı günü gel."
            out, _, gaps, shaped = mix(s, row, base)
            self.assertFalse(gaps, reason)
            self.assertNotIn("phrasing", row, reason)
            self.assertNotIn("duration_ms", row.get("rethink", {}), reason)
            np.testing.assert_array_equal(out, base)
            np.testing.assert_array_equal(shaped, base[:, 0])
