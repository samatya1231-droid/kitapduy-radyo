import base64
import unittest
from unittest.mock import patch

import pilot_gemini as gemini
import pilot


class DirectionTests(unittest.TestCase):
    def test_narration_ignores_whisper_cues_but_dialogue_and_cached_takes_keep_them(self):
        line = dict(speaker="A", perspective="narration", text="Bir sır vereceğim.",
                    direction="Alçak sesle fısılda. Son sözcüğü vurgula.", before="none", pause_ms=230)
        script = dict(take_policy="scene-v2", scenes=[dict(lines=[line])])
        def delivered():
            return pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)[0]["lines"][0]
        self.assertIn("fısılda", delivered()["direction"])
        script["take_policy"] = pilot.TAKE_POLICY
        self.assertNotIn("fısılda", delivered()["direction"])
        self.assertIn("Son sözcüğü vurgula.", delivered()["direction"])
        self.assertEqual(delivered()["text"], line["text"])
        line["perspective"] = "scene"
        self.assertIn("fısılda", delivered()["direction"])

    def test_performance_carries_intent_across_perspectives_and_answers(self):
        lines = [dict(speaker=actor, perspective=mode, text=text,
                      direction="Dingin. Kararsızlığını hissettir.", pause_ms=160, before="none")
                 for actor, mode, text in (("B","narration","Dün gece kapıdaydım."),
                                           ("A","scene","Beni neden bekledin?"),
                                           ("B","scene","Döneceğini biliyordum."),
                                           ("B","inner","Öyle mi?"),
                                           ("B","narration","O zaman anladım."))]
        made = pilot.directed_lines(lines, responsive=True)
        self.assertEqual([v["text"] for v in made], [v["text"] for v in lines])
        for old, new in zip(lines, made):
            self.assertTrue(new["direction"].startswith(old["direction"]))
            self.assertIn("Ses rengini koru", new["direction"])
            self.assertLessEqual(len(new["direction"]), 250)
        self.assertIn("dinleyiciye", made[0]["direction"])
        self.assertIn("o ana dön", made[1]["direction"])
        self.assertIn("Soruyu", made[2]["direction"])
        self.assertNotIn("bekledin", made[2]["direction"])
        self.assertIn("kendine", made[3]["direction"])
        self.assertIn("paylaş", made[4]["direction"])
        self.assertEqual([v["pause_ms"] for v in made], [320, 160, 320, 320, 160])
        self.assertTrue(all(v["pause_ms"] == 160 for v in lines))
        lines[0]["direction"] = "A" * 249
        self.assertEqual(pilot.directed_lines(lines, responsive=True)[0]["direction"], "A" * 249)

    def test_cached_scene_policy_keeps_old_direction_and_cue_boundaries(self):
        lines = [dict(text="Burada mısın?", direction="Dingin.", speaker="B", pause_ms=150,
                      before="none", perspective="scene")]
        script = dict(take_policy="scene-v1", scenes=[dict(lines=lines)])
        old = pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)
        self.assertEqual(old[0]["lines"][0]["direction"], "Karşındaki kişiye anlık tepki ver. Dingin.")
        script["take_policy"] = pilot.TAKE_POLICY
        new = pilot.recording_scenes(script, gemini.DEFAULT_TTS_MODEL)
        self.assertIn("Ses rengini koru", new[0]["lines"][0]["direction"])

    def test_one_adaptation_supplies_actor_continuity_to_separate_tts_calls(self):
        cast = {"A": {"name": "Bekçi", "delivery": "Kelimelerin arasını açık bırak."},
                "B": {"name": "İsimsiz yolcu", "delivery": "Söze süratle gir."}}
        script = {"title": "İskele", "cast": cast, "scenes": [
            {"lines": [{"character": "Bekçi", "text": "Sen miydin?", "direction": "Ayak sesine şaşır."},
                       {"character": "İsimsiz yolcu", "text": "Bekledin mi?", "direction": "Vakit kazanmaya çalış."}]},
            {"lines": [{"character": "Bekçi", "text": "Yürüyelim.", "direction": "Çabuk karar ver."}]},
        ]}
        audio = {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": "audio/l16;rate=24000", "data": base64.b64encode(bytes(8)).decode(),
        }}]}}]}
        with patch.object(gemini, "request_json", return_value=script) as writer, patch.object(
                gemini, "generate_content", return_value=audio) as call:
            result = gemini.adapt("Kaynak öykü", 2)
            first, other = result["scenes"][0]["lines"]
            last = result["scenes"][1]["lines"][0]
            self.assertEqual([line["speaker"] for line in (first, other, last)], ["A", "B", "A"])
            writer.assert_called_once()
            call.assert_not_called()
            self.assertEqual(first["text"], script["scenes"][0]["lines"][0]["text"])
            self.assertEqual(first["direction"], "Kelimelerin arasını açık bırak. Ayak sesine şaşır.")
            self.assertEqual(other["direction"], "Söze süratle gir. Vakit kazanmaya çalış.")
            self.assertEqual(last["direction"], "Kelimelerin arasını açık bırak. Çabuk karar ver.")
            gemini.speak(last["text"], last["direction"], "Kore")
            part = call.call_args.args[1]["contents"][0]["parts"][0]
            self.assertEqual(part, {"text": "Yürüyelim.", "speechMetadata": {"style": last["direction"]}})

    def test_monologue_and_direction_budget(self):
        intention = "Gözünü kapayarak " + "biraz " * 24 + "bekle."
        narrator_intention = "Yağmurlu iskelenin serinliğini " + "yavaş " * 22 + "duyur."
        script = {"cast": {"A": {"name": "Yolcu", "delivery": "Konuşurken cümlenin sonuna doğru yavaşla."}},
                  "scenes": [{"lines": [{"character": "Yolcu", "direction": intention},
                                        {"character": "Anlatıcı", "direction": narrator_intention}]}]}
        first, narrator = gemini._prepare_performances(script)["scenes"][0]["lines"]
        self.assertEqual(first["direction"], script["cast"]["A"]["delivery"] + " " + intention)
        self.assertLessEqual(len(first["direction"]), 250)
        self.assertTrue(narrator["direction"].startswith(gemini.NARRATOR_DELIVERY))
        self.assertTrue(narrator["direction"].endswith(narrator_intention))
        self.assertLessEqual(len(narrator["direction"]), 250)

    def test_narrator_voice_and_acting_guide_separate_narration_from_dialogue(self):
        self.assertEqual(gemini.VOICES["N"], "Schedar")
        self.assertEqual(len(set(gemini.VOICES.values())), 3)
        guide = gemini.acting_guide(3, "İki sahne kur.", 36, gemini.FINAL_ENDING)
        self.assertIn("N için Schedar", guide)
        self.assertIn("olayın havasına göre şekil alır", guide)
        self.assertIn("sahne içindeki karakterlerin tonunu", guide)
        self.assertIn("görsel sahne tasviri yazma", guide)
        self.assertIn("asla kopyalama", guide)
        self.assertIn("ses efekti ekleme", guide)

    def test_direction_copying_or_prefixing_baseline_delivery_is_rejected(self):
        for role, line_dir in (
            ("Yolcu", "Sakin konuş."),
            ("Yolcu", "  SAKİN KONUŞ  "),
            ("Yolcu", "Sakin konuş. Yavaşça sor."),
            ("Anlatıcı", gemini.NARRATOR_DELIVERY),
            ("Anlatıcı", gemini.NARRATOR_DELIVERY + " Yavaş anlat."),
        ):
            script = {"cast": {"A": {"name": "Yolcu", "delivery": "Sakin konuş."}},
                      "scenes": [{"lines": [{"character": role, "direction": line_dir}]}]}
            with self.subTest(role=role, line_dir=line_dir), self.assertRaisesRegex(ValueError, "temel söyleyişi tekrar"):
                gemini._prepare_performances(script)

    def test_adapt_retries_on_direction_copy_repetition_and_schema_validation(self):
        bad_copy = {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                    "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                        {"character": "Derya", "text": "Geldin mi?", "direction": "Aceleci başla.",
                         "before": "none", "pause_ms": 200}]}]}
        bad_repeat = {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                      "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                          {"character": "Derya", "text": "Geldin mi?", "direction": "Sözleri hızlı uzat.",
                           "before": "none", "pause_ms": 200},
                          {"character": "Derya", "text": "Neredeydin?", "direction": "Sözleri hızlı uzat.",
                           "before": "none", "pause_ms": 200}]}]}
        bad_pause = {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                     "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                         {"character": "Derya", "text": "Geldin mi?", "direction": "Şaşkınlıkla sor.",
                          "before": "none", "pause_ms": 2500}]}]}
        def make_good():
            return {"title": "İskele", "cast": {"A": {"name": "Derya", "delivery": "Aceleci başla."}},
                    "scenes": [{"id": "scene-01", "ambience": "harbor", "lines": [
                        {"character": "Derya", "text": "Geldin mi?", "direction": "Şaşkınlıkla sor.",
                         "before": "none", "pause_ms": 200},
                        {"character": "Derya", "text": "Neredeydin?", "direction": "Rahatlayarak yumuşa.",
                         "before": "none", "pause_ms": 300}]}]}
        import pilot
        with patch.object(gemini, "request_json", side_effect=[bad_copy, bad_repeat, make_good()]) as writer:
            result = gemini.adapt("Öykü", 2, validate=lambda s: pilot.valid_script(s, 2))
        self.assertEqual(writer.call_count, 3)
        self.assertIn("temel söyleyişi tekrar", writer.call_args_list[1].args[1])
        self.assertIn("Derya repliklerinde aynı direction tekrarlanıyor", writer.call_args_list[2].args[1])
        self.assertEqual(result["scenes"][0]["lines"][0]["direction"], "Aceleci başla. Şaşkınlıkla sor.")

        with patch.object(gemini, "request_json", side_effect=[bad_pause, make_good()]) as writer:
            gemini.adapt("Öykü", 2, validate=lambda s: pilot.valid_script(s, 2))
        self.assertEqual(writer.call_count, 2)
        self.assertIn("senaryo alanları geçersiz", writer.call_args_list[1].args[1])

        with patch.object(gemini, "request_json", side_effect=[bad_copy, bad_copy, bad_copy]) as writer:
            with self.assertRaisesRegex(ValueError, "temel söyleyişi tekrar"):
                gemini.adapt("Öykü", 2)
        self.assertEqual(writer.call_count, 3)

    def test_missing_actor_is_rejected(self):
        script = {"cast": {"A": {"name": "Çırak", "delivery": "Ölçerek konuş."}},
                  "scenes": [{"lines": [{"character": "Usta", "direction": "Bekle."}]}]}
        with self.assertRaisesRegex(ValueError, "oyuncusu"):
            gemini._prepare_performances(script)

    def test_two_actors_cannot_claim_the_same_character(self):
        actor = {"name": "Kemal", "delivery": "Sakin konuş."}
        with self.assertRaisesRegex(ValueError, "benzersiz"):
            gemini._prepare_performances({"cast": {"A": actor, "B": dict(actor)}, "scenes": []})

    def test_vocal_persona_injected_into_tts_style_within_250_budget(self):
        persona = "Kırk beş yaşında, hafif Karadeniz ritmli, tok ve deneyimli bariton"
        base_delivery = "Ölçülü konuş, kelimeleri tart."
        short_dir = "Şüpheyle kapıya bak, sesini alçaltma."
        medium_dir = "Karşısındakinin sözünü tartarak " + "dikkatlice " * 11 + "sor."
        max_delivery = "A" * 64 + "."
        max_persona = "Kırk beş yaşında, hafif Karadeniz ritmli, tok ve yorgun, acele etmeden konuşan deneyimli adam."
        max_dir = "Kelimeleri tek tek tartıp " + "sabırla " * 18 + "sor."
        self.assertEqual(len(max_delivery), 65)
        self.assertLessEqual(len(max_persona), 95)
        self.assertLessEqual(len(max_dir), 175)

        script = {
            "title": "Kişilik",
            "cast": {
                "A": {"name": "Nevzat", "delivery": base_delivery, "vocal_persona": persona},
                "B": {"name": "Rıza", "delivery": max_delivery, "vocal_persona": max_persona},
            },
            "scenes": [{"lines": [
                {"character": "Nevzat", "text": "Kim o?", "direction": short_dir},
                {"character": "Nevzat", "text": "Neden geldin?", "direction": medium_dir},
                {"character": "Rıza", "text": "Söyleyemem.", "direction": max_dir},
            ]}],
        }
        prepared = gemini._prepare_performances(script)
        l1, l2, l3 = prepared["scenes"][0]["lines"]

        # 1) Comfortable budget: full delivery + full vocal_persona + full direction.
        self.assertEqual(l1["direction"], f"{base_delivery} {persona}. {short_dir}")
        self.assertLessEqual(len(l1["direction"]), 250)
        self.assertEqual(gemini.extract_local_direction(l1["direction"], prepared["cast"]["A"]), short_dir)

        # 2) Tight budget (>250 raw): compacts vocal_persona cleanly while preserving delivery & full direction.
        self.assertLessEqual(len(l2["direction"]), 250)
        self.assertTrue(l2["direction"].startswith(base_delivery + " "))
        self.assertIn("Kırk beş yaşında", l2["direction"])
        self.assertTrue(l2["direction"].endswith(medium_dir))
        self.assertEqual(gemini.extract_local_direction(l2["direction"], prepared["cast"]["A"]), medium_dir)

        # 3) Extreme budget (delivery 65 + direction 175): clean fallback without raising false errors.
        self.assertLessEqual(len(l3["direction"]), 250)
        self.assertTrue(l3["direction"].startswith(max_delivery + " "))
        self.assertTrue(l3["direction"].endswith(max_dir))
        self.assertEqual(gemini.extract_local_direction(l3["direction"], prepared["cast"]["B"]), max_dir)

        # _check_direction_variety strips vocal_persona cleanly so identical local directions still fail.
        gemini._check_direction_variety(prepared)
        dup = {
            "cast": {"A": {"name": "Nevzat", "delivery": base_delivery, "vocal_persona": persona}},
            "scenes": [{"lines": [
                {"character": "Nevzat", "direction": "Sertçe sor."},
                {"character": "Nevzat", "direction": "Sertçe sor."},
            ]}],
        }
        with self.assertRaisesRegex(ValueError, "tekrarlanıyor"):
            gemini._check_direction_variety(gemini._prepare_performances(dup))

        # Over-length vocal_persona (>95 chars) is rejected.
        too_long = {"cast": {"A": {"name": "Nevzat", "delivery": base_delivery, "vocal_persona": "x" * 96}}, "scenes": []}
        with self.assertRaisesRegex(ValueError, "95 karakter"):
            gemini._prepare_performances(too_long)

    def test_turkish_dotted_and_dotless_i_character_and_narrator_matching(self):
        # Distinct Turkish names Irmak vs İrmak must NOT collide, while İsmail/İSMAİL/Işık/İlker fold cleanly.
        script = {
            "title": "İsimler",
            "cast": {
                "A": {"name": "İsmail", "delivery": "Sakin konuş."},
                "B": {"name": "Işık", "delivery": "Hızlı konuş."},
                "C": {"name": "İlker", "delivery": "Ağır konuş."},
                "D": {"name": "Irmak", "delivery": "Sıcak konuş."},
                "E": {"name": "İrmak", "delivery": "Keskin konuş."},
            },
            "scenes": [{"id": "s1", "ambience": "room", "lines": [
                {"character": "İSMAİL", "perspective": "narration", "text": "Gece uzundu.",
                 "direction": "Hatırlayarak anlat.", "before": "none", "pause_ms": 300},
                {"character": "I\u0307smail", "perspective": "scene", "text": "Gel buraya.",
                 "direction": "Kararlıca çağır.", "before": "none", "pause_ms": 150},
                {"character": "IŞIK", "perspective": "scene", "text": "Geldim.",
                 "direction": "Aceleyle yanıtla.", "before": "none", "pause_ms": 150},
                {"character": "İLKER", "perspective": "scene", "text": "Bekleyin.",
                 "direction": "Uyarırcasına seslen.", "before": "none", "pause_ms": 200},
                {"character": "ırmak", "perspective": "scene", "text": "Kapı açık.",
                 "direction": "Fısıldamadan bildir.", "before": "none", "pause_ms": 200},
                {"character": "İrmak", "perspective": "scene", "text": "Görüyorum.",
                 "direction": "Soğukkanlıca onayla.", "before": "none", "pause_ms": 200},
            ]}],
        }
        prepared = gemini._prepare_performances(script)
        lines = prepared["scenes"][0]["lines"]
        self.assertEqual([line["speaker"] for line in lines], ["A", "A", "B", "C", "D", "E"])
        self.assertEqual([line["character"] for line in lines], ["İsmail", "İsmail", "Işık", "İlker", "Irmak", "İrmak"])
        gemini.check_narrator(prepared, "İsmail")
        gemini.check_narrator(prepared, "ismail")
        gemini.check_narrator(prepared, "I\u0307smail")
        with self.assertRaisesRegex(ValueError, "Anlatımı"):
            gemini.check_narrator(prepared, "Işık")

        # True Turkish case duplicates (İsmail/ismail, Işık/ışık, İlker/İLKER) must be rejected.
        for first, second in (("İsmail", "ismail"), ("Işık", "ışık"), ("İlker", "İLKER")):
            with self.subTest(first=first, second=second), self.assertRaisesRegex(ValueError, "benzersiz"):
                gemini._prepare_performances({
                    "cast": {
                        "A": {"name": first, "delivery": "Sakin konuş."},
                        "B": {"name": second, "delivery": "Hızlı konuş."},
                    },
                    "scenes": [],
                })

    def test_optional_space_music_during_and_negative_pause_fields(self):
        from radio_profiles import EVENTS
        self.assertEqual(gemini._LINE_FIELDS["pause_ms"]["minimum"], -250)
        self.assertEqual(gemini._LINE_FIELDS["pause_ms"]["maximum"], 1500)
        self.assertEqual(gemini._LINE_FIELDS["during"]["enum"], list(EVENTS))
        script = {
            "title": "Koridor",
            "cast": {
                "A": {"name": "Nevzat", "delivery": "Tok konuş.", "archetype": None, "vocal_persona": None},
                "B": {"name": "Ali", "delivery": "Çevik konuş."},
                "C": None,
                "D": None,
            },
            "scenes": [
                {
                    "id": "scene-01",
                    "ambience": "station",
                    "space": "stone_corridor",
                    "music_mode": "pulse",
                    "lines": [
                        {"character": "Nevzat", "perspective": "scene", "text": "Dosyayı aç.",
                         "direction": "Gerginlikle emret.", "before": "none", "during": "pages_rapid",
                         "music_cue": "sting_reveal", "pause_ms": -180},
                        {"character": "Ali", "perspective": "scene", "text": "Açtım amirim!",
                         "direction": "Sözünü keserek bildir.", "before": "none", "during": None,
                         "music_cue": "cut_to_silence", "pause_ms": 400},
                    ],
                },
                {
                    "id": "scene-02",
                    "ambience": "room",
                    "space": None,
                    "music_mode": None,
                    "lines": [
                        {"character": "Nevzat", "perspective": "narration", "text": "Sonra sustuk.",
                         "direction": "Sakin ve derin anlat.", "before": "none", "pause_ms": 500},
                    ],
                },
            ],
        }
        prepared = gemini._prepare_performances(script)
        pilot.valid_script(prepared)
        self.assertEqual(set(prepared["cast"]), {"A", "B"})
        self.assertEqual(prepared["scenes"][0]["space"], "stone_corridor")
        self.assertEqual(prepared["scenes"][0]["music_mode"], "pulse")
        self.assertEqual(prepared["scenes"][0]["lines"][0]["during"], "pages_rapid")
        self.assertEqual(prepared["scenes"][0]["lines"][0]["music_cue"], "sting_reveal")
        self.assertNotIn("space", prepared["scenes"][1])
        self.assertNotIn("during", prepared["scenes"][0]["lines"][1])

        # Invalid optional fields (including short non-EVENTS during strings) must fail validation.
        bad_during = {
            "title": "Hata",
            "cast": {"A": {"name": "Ali", "delivery": "Sakin konuş."}},
            "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                {"character": "Ali", "text": "Gel.", "direction": "Çağır.",
                 "before": "none", "during": "kapı gıcırtısı", "pause_ms": 200},
            ]}],
        }
        with self.assertRaisesRegex(ValueError, "foley"):
            gemini._prepare_performances(bad_during)
        for mutate in (
            lambda s: s["scenes"][0].__setitem__("space", "mars"),
            lambda s: s["scenes"][0].__setitem__("music_mode", "disco"),
            lambda s: s["scenes"][0]["lines"][0].__setitem__("music_cue", "fanfare"),
            lambda s: s["scenes"][0]["lines"][0].__setitem__("during", "kapı gıcırtısı"),
            lambda s: s["scenes"][0]["lines"][0].__setitem__("during", "x" * 41),
        ):
            bad = {
                "title": "Hata",
                "cast": {"A": {"name": "Ali", "delivery": "Sakin konuş."}},
                "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                    {"speaker": "A", "character": "Ali", "text": "Gel.", "direction": "Sakin konuş. Çağır.",
                     "before": "none", "pause_ms": 200},
                ]}],
            }
            mutate(bad)
            with self.assertRaises(ValueError):
                pilot.valid_script(bad)

    def test_prepared_episode_yapim_applies_during_only_and_multi_slot_cues(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        pcm = bytes([150, 0]) * 2400
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stories = root / "stories"
            stories.mkdir()
            (stories / "dava.txt").write_text("Dosya açıldı.", encoding="utf-8")
            yapim = {
                "adaptation": "abc123",
                "theme": "polisiye",
                "episodes": {
                    "1": {
                        "events": [
                            {"scene": 1, "line": 1, "text": "Dosyayı aç.", "during": "pages_rapid"},
                            {"scene": 1, "line": 2, "text": "Tamam amirim.", "before": "paper",
                             "during": "steps_corridor", "after": "door_close"},
                        ],
                    },
                },
            }
            (stories / "dava.yapim.json").write_text(json.dumps(yapim, ensure_ascii=False), encoding="utf-8")

            def make_prepared():
                return {
                    "title": "Dava",
                    "adaptation": "abc123",
                    "recording_format": "dialogue-v2",
                    "cast": {"A": {"name": "Nevzat", "delivery": "Tok konuş.", "voice_type": "male"}},
                    "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                        {"speaker": "A", "character": "Nevzat", "perspective": "scene",
                         "text": "Dosyayı aç.", "direction": "Tok konuş. Sertçe emret.",
                         "before": "none", "pause_ms": 200},
                        {"speaker": "A", "character": "Nevzat", "perspective": "scene",
                         "text": "Tamam amirim.", "direction": "Tok konuş. Sakinleşerek onayla.",
                         "before": "none", "pause_ms": 300},
                    ]}],
                }

            state, out = root / "state", root / "out"
            with patch.object(pilot, "ROOT", root), \
                    patch.object(pilot, "speak", return_value=pcm), \
                    patch.object(pilot, "verify"), \
                    patch.object(pilot, "render", return_value=out / "pilot.mp3"):
                pilot.run("dava.txt", 2, False, state, out, prepared=make_prepared(), isolated=True)
            saved = json.loads((out / "senaryo.json").read_text(encoding="utf-8"))
            l1, l2 = saved["scenes"][0]["lines"]
            self.assertEqual(l1["during"], "pages_rapid")
            self.assertNotIn("after", l1)
            self.assertEqual((l2["before"], l2["during"], l2["after"]),
                             ("paper", "steps_corridor", "door_close"))

            # Non-CUES value on `before` in yapim.json must fail cleanly.
            bad_yapim = {
                "adaptation": "abc123",
                "episodes": {"1": {"events": [
                    {"scene": 1, "line": 1, "text": "Dosyayı aç.", "before": "door_open"},
                ]}},
            }
            (stories / "dava.yapim.json").write_text(json.dumps(bad_yapim, ensure_ascii=False), encoding="utf-8")
            with patch.object(pilot, "ROOT", root), self.assertRaisesRegex(ValueError, "Efekt işareti"):
                pilot.run("dava.txt", 2, False, root / "state2", root / "out2",
                          prepared=make_prepared(), isolated=True)

    def test_targeted_single_word_retake_preserves_emotion_across_solo_and_joint(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        exc_word = pilot.QualityMismatch("Uyuşmuyor")
        exc_word.expected_word = "papağan"
        exc_word.heard_word = "babağan"
        note = pilot.retake_direction("Tok konuş. Öfkeyle bağır.", exc_word)
        self.assertEqual(note, "Tok konuş. Öfkeyle bağır. «papağan» sözcüğünü yutmadan, aynı duyguyla söyle.")
        self.assertNotIn("birbirine bağlamadan", note)

        # Long direction still respects the 250-char limit.
        long_note = pilot.retake_direction("Tok konuş. " + "Heyecanlan. " * 20, exc_word)
        self.assertLessEqual(len(long_note), 250)
        self.assertIn("«papağan» sözcüğünü yutmadan, aynı duyguyla söyle.", long_note)

        # Missing or empty-symbol expected_word falls back cleanly to generic clear_delivery.
        exc_empty = pilot.QualityMismatch("Eksik")
        exc_empty.expected_word = "∅"
        self.assertIn("birbirine bağlamadan", pilot.retake_direction("Tok konuş. Sor.", exc_empty))
        self.assertIn("birbirine bağlamadan", pilot.retake_direction("Tok konuş. Sor.", pilot.QualityMismatch("x")))

        # Integrated check in recover_exchange(): retry receives the targeted single-word nudge.
        pcm = bytes([150, 0]) * 2400
        turns = [
            {"speaker": "A", "text": "Papağan nerede?", "direction": "Tok konuş. Telaşla sor.", "pause_ms": 150},
            {"speaker": "B", "text": "Kafeste.", "direction": "Sakin konuş. Yatıştır.", "pause_ms": 300},
        ]
        with TemporaryDirectory() as tmp, \
                patch("pilot.speak", return_value=pcm) as speak, \
                patch("pilot.verify", side_effect=[exc_word, None, None]):
            pilot.recover_exchange(turns, "01-01", "sig", Path(tmp), gemini.DEFAULT_TTS_MODEL, "test", True, gemini.VOICES)
        self.assertIn("«papağan» sözcüğünü yutmadan, aynı duyguyla söyle.", speak.call_args_list[1].args[1])
        self.assertNotIn("birbirine bağlamadan", speak.call_args_list[1].args[1])

        # Multi-turn joint_retry nudges only the turn containing the missed word.
        joint = pilot._joint_retake_turns(turns, "papağan")
        self.assertIn("«papağan» sözcüğünü yutmadan, aynı duyguyla söyle.", joint[0]["direction"])
        self.assertEqual(joint[1]["direction"], turns[1]["direction"])

        # Integrated check in pilot.run() solo take: retry receives the targeted single-word nudge.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stories").mkdir()
            (root / "stories" / "tek.txt").write_text("Papağan.", encoding="utf-8")
            script = {
                "title": "Kafes",
                "recording_format": "dialogue-v2",
                "cast": {"A": {"name": "Nevzat", "delivery": "Tok konuş.", "voice_type": "male"}},
                "scenes": [{"id": "scene-01", "ambience": "room", "lines": [
                    {"speaker": "A", "character": "Nevzat", "perspective": "scene",
                     "text": "Papağan nerede?", "direction": "Tok konuş. Telaşla sor.",
                     "before": "none", "pause_ms": 200},
                ]}],
            }
            with patch.object(pilot, "ROOT", root), \
                    patch.object(pilot, "adapt", return_value=script), \
                    patch.object(pilot, "speak", return_value=pcm) as solo_speak, \
                    patch.object(pilot, "verify", side_effect=[exc_word, None]), \
                    patch.object(pilot, "render", return_value=root / "out" / "pilot.mp3"):
                pilot.run("tek.txt", 2, True, root / "state", root / "out", isolated=True)
            self.assertEqual(solo_speak.call_count, 2)
            self.assertIn("«papağan» sözcüğünü yutmadan, aynı duyguyla söyle.", solo_speak.call_args_list[1].args[1])
            self.assertNotIn("birbirine bağlamadan", solo_speak.call_args_list[1].args[1])

    def test_acting_guide_contains_ntv_radyo_dramaturgy_rules_compactly(self):
        guide = gemini.acting_guide(3, "İki sahne kur.", 36, gemini.FINAL_ENDING)
        for phrase in (
            "during/after",
            "yanlarına gidip dedim ki",
            "sting_bridge",
            'perspective: "scene"',
            "-160..-80",
            "Hıh...",
            "P... p-p-papağan",
            "sting_reveal",
            "theme_enter",
            "cut_to_silence",
            "music_mode",
            "none/drone/pulse/theme/tension",
        ):
            self.assertIn(phrase, guide)
        self.assertLess(len(guide), 9500)

    def test_adapt_optional_two_stage_mode_and_env_toggle(self):
        import json
        import os
        import pilot_writer

        plan_response = {
            "theme": "polisiye",
            "music_arc": "Girişte nabız, keşifte sting_reveal, finalde cut_to_silence.",
            "scenes": [
                {
                    "id": "scene-01",
                    "location": "Arşiv koridoru",
                    "scene_tone": "gerilim",
                    "space": "stone_corridor",
                    "music_mode": "pulse",
                    "sound_bridge": "steps_corridor -> sting_bridge",
                    "emotional_turn": "Şüphe yerini keskin keşfe bırakır.",
                }
            ],
        }
        good_script = {
            "title": "Kayıp Dosya",
            "theme": "polisiye",
            "continuity": "Dosya koridorda bulundu.",
            "cast": {
                "A": {"name": "Nevzat", "delivery": "Tok ve ölçülü konuş."},
                "B": {"name": "Ali", "delivery": "Çevik ve canlı konuş."},
            },
            "scenes": [
                {
                    "id": "scene-01",
                    "ambience": "station",
                    "space": "stone_corridor",
                    "music_mode": "pulse",
                    "lines": [
                        {
                            "character": "Nevzat",
                            "perspective": "narration",
                            "text": "Koridorun sonunda sarı bir zarf parlıyordu.",
                            "direction": "Gördüğü ayrıntıyı sakin ama dikkatli aktar.",
                            "before": "none",
                            "during": "steps_corridor",
                            "after": "none",
                            "music_cue": "sting_bridge",
                            "pause_ms": 340,
                        },
                        {
                            "character": "Ali",
                            "perspective": "scene",
                            "text": "Başkomserim, şu imzaya bakın!",
                            "direction": "Keşfin heyecanıyla hemen seslen.",
                            "before": "none",
                            "during": "pages_rapid",
                            "after": "none",
                            "music_cue": "sting_reveal",
                            "pause_ms": -120,
                        },
                    ],
                }
            ],
        }

        # Strict schema compatibility for Stage 1 plan schema.
        strict_plan = pilot_writer._strict_schema(gemini._SHORT_PLAN_SCHEMA)
        scene_props = strict_plan["properties"]["scenes"]["items"]["properties"]
        self.assertTrue({"location", "space", "music_mode", "sound_bridge", "emotional_turn"} <= set(scene_props))

        # 1) Explicit two_stage=True runs Stage 1 plan -> Stage 2 script passing plan + story.
        with patch.object(gemini, "request_json", side_effect=[plan_response, json.loads(json.dumps(good_script))]) as writer:
            result = gemini.adapt("Kaynak öykü metni.", 2, two_stage=True)
        self.assertEqual(result["scenes"][0]["scene_tone"], "gerilim")
        self.assertEqual(writer.call_count, 2)
        self.assertEqual(writer.call_args_list[0].args[3], gemini._SHORT_PLAN_SCHEMA)
        self.assertEqual(writer.call_args_list[1].args[3], gemini._SCRIPT_SCHEMA)
        stage2_payload = json.loads(writer.call_args_list[1].args[2])
        self.assertEqual(stage2_payload["sahne_plani"], plan_response)
        self.assertEqual(stage2_payload["kaynak"], "Kaynak öykü metni.")
        self.assertIn("during/before/after", writer.call_args_list[1].args[1])
        self.assertEqual(result["scenes"][0]["music_mode"], "pulse")
        self.assertEqual(result["scenes"][0]["lines"][1]["music_cue"], "sting_reveal")

        # 2) Stage 2 retry reuses Stage 1 plan without re-calling Stage 1.
        bad_draft = json.loads(json.dumps(good_script))
        bad_draft["scenes"][0]["lines"][0]["direction"] = "Tok ve ölçülü konuş."
        with patch.object(
            gemini, "request_json", side_effect=[plan_response, bad_draft, json.loads(json.dumps(good_script))]
        ) as writer:
            gemini.adapt("Kaynak öykü metni.", 2, two_stage=True)
        self.assertEqual(writer.call_count, 3)
        self.assertEqual(writer.call_args_list[0].args[3], gemini._SHORT_PLAN_SCHEMA)
        self.assertEqual(writer.call_args_list[1].args[3], gemini._SCRIPT_SCHEMA)
        self.assertEqual(writer.call_args_list[2].args[3], gemini._SCRIPT_SCHEMA)

        # 3) PILOT_TWO_STAGE=1 enables two-stage by default; explicit two_stage=False stays single-stage.
        with patch.dict(os.environ, {"PILOT_TWO_STAGE": "1"}):
            with patch.object(gemini, "request_json", side_effect=[plan_response, json.loads(json.dumps(good_script))]) as w_env:
                gemini.adapt("Öykü", 2)
            self.assertEqual(w_env.call_count, 2)
            with patch.object(gemini, "request_json", return_value=json.loads(json.dumps(good_script))) as w_off:
                gemini.adapt("Öykü", 2, two_stage=False)
            self.assertEqual(w_off.call_count, 1)

    def test_radio_studio_music_mode_and_music_cue_audio_and_zamanlama(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import numpy as np
        import pilot_mix
        import radio_score as rs
        from radio_studio import render_studio, score, write
        from test_radio_mix import tone

        sr = rs.SR
        total_s = 14.5
        total_frames = round(total_s * sr)
        voice = np.zeros(total_frames, dtype=np.float32)

        def fill_voice(t0_s, t1_s, freq=145.0):
            i0, i1 = round(t0_s * sr), round(t1_s * sr)
            t = np.arange(i1 - i0, dtype=np.float32) / sr
            voice[i0:i1] = 0.14 * np.sin(2.0 * np.pi * freq * t)

        # Scene 1 (music_mode="pulse"): Line 1 sting_bridge, Line 2 cut_to_silence, Line 3 silent, Line 4 theme_enter.
        # Scene 2 (music_mode="none"): Line 5 plain silent tension, Line 6 sting_reveal out of silence.
        spans = [
            (0.4, 2.2),
            (2.8, 4.6),
            (5.1, 6.9),
            (7.5, 9.5),
            (10.3, 11.7),
            (12.2, 13.8),
        ]
        for idx, (a, b) in enumerate(spans):
            fill_voice(a, b, 135.0 + idx * 7.0)

        stereo = np.stack([voice, voice], axis=1)
        rows = [
            {"line": 1, "scene": 1, "mode": "scene", "music_mode": "pulse", "music_cue": "sting_bridge",
             "start_frame": round(0.4 * sr), "end_frame": round(2.2 * sr), "start_ms": 400, "end_ms": 2200, "after": "none"},
            {"line": 2, "scene": 1, "mode": "scene", "music_mode": "pulse", "music_cue": "cut_to_silence",
             "start_frame": round(2.8 * sr), "end_frame": round(4.6 * sr), "start_ms": 2800, "end_ms": 4600, "after": "none"},
            {"line": 3, "scene": 1, "mode": "scene", "music_mode": "pulse", "music_cue": "none",
             "start_frame": round(5.1 * sr), "end_frame": round(6.9 * sr), "start_ms": 5100, "end_ms": 6900, "after": "none"},
            {"line": 4, "scene": 1, "mode": "scene", "music_mode": "pulse", "music_cue": "theme_enter",
             "start_frame": round(7.5 * sr), "end_frame": round(9.5 * sr), "start_ms": 7500, "end_ms": 9500, "after": "none"},
            {"line": 5, "scene": 2, "mode": "scene", "music_mode": "none", "music_cue": "none",
             "start_frame": round(10.3 * sr), "end_frame": round(11.7 * sr), "start_ms": 10300, "end_ms": 11700, "after": "none"},
            {"line": 6, "scene": 2, "mode": "scene", "music_mode": "none", "music_cue": "sting_reveal",
             "start_frame": round(12.2 * sr), "end_frame": round(13.8 * sr), "start_ms": 12200, "end_ms": 13800, "after": "none"},
        ]
        mix, lead_ms, events = score(stereo, rows, "polisiye", "DramaturgyTest", 0, voice_mono=voice)
        lead_s = lead_ms / 1000.0
        padded_dry = np.pad(stereo, ((round(lead_s * sr), len(mix) - round(lead_s * sr) - len(stereo)), (0, 0)))
        music_only = mix - padded_dry

        def rms_between(t0_s, t1_s):
            seg = music_only[round(t0_s * sr) : round(t1_s * sr)]
            return float(np.sqrt(np.mean(seg * seg)))

        # Before cut_to_silence (Line 1): music is clearly active.
        self.assertGreater(rms_between(lead_s + 0.5, lead_s + 2.2), 0.002)
        # After 120 ms fade-out on Line 2 through all of Line 3: strictly muted (0.0).
        self.assertEqual(rms_between(lead_s + 2.95, lead_s + 7.10), 0.0)
        # Line 4 theme_enter releases silence and brings warm theme back.
        self.assertGreater(rms_between(lead_s + 7.6, lead_s + 9.4), 0.002)
        # Scene 2 has music_mode="none": Line 5 bed is strictly silent, while Line 6 sting_reveal strikes cleanly.
        self.assertEqual(rms_between(lead_s + 10.35, lead_s + 11.70), 0.0)
        self.assertGreater(rms_between(lead_s + 12.20, lead_s + 13.80), 0.002)

        # Verify all 4 music cues are logged with when=="music", cue, start_ms, end_ms, line.
        music_ev = [e for e in events if e.get("when") == "music"]
        self.assertEqual(
            [(e["line"], e["cue"]) for e in music_ev],
            [(1, "sting_bridge"), (2, "cut_to_silence"), (4, "theme_enter"), (6, "sting_reveal")],
        )
        cut_ev = music_ev[1]
        self.assertEqual(cut_ev["end_ms"] - cut_ev["start_ms"], 120)
        for ev in music_ev:
            self.assertGreater(ev["end_ms"], ev["start_ms"])

        # Verify music_mode="drone" is quieter & darker than music_mode="pulse", and sting_reveal is brighter than sting_bridge.
        from radio_studio import _render_mode_bed, _render_music_cue

        drone_clip = _render_mode_bed("polisiye", "ModeTest", "drone", 4.0)
        pulse_clip = _render_mode_bed("polisiye", "ModeTest", "pulse", 4.0)
        self.assertLess(float(np.sqrt(np.mean(drone_clip ** 2))), float(np.sqrt(np.mean(pulse_clip ** 2))) * 0.65)
        bridge_clip = _render_music_cue("polisiye", "ModeTest", "sting_bridge", 3.0).mean(axis=1)
        reveal_clip = _render_music_cue("polisiye", "ModeTest", "sting_reveal", 3.0).mean(axis=1)

        def centroid_hz(sig):
            spec = np.abs(np.fft.rfft(sig * np.hanning(len(sig)))) ** 2
            freqs = np.fft.rfftfreq(len(sig), 1.0 / sr)
            return float(np.sum(freqs * spec) / max(1e-12, np.sum(spec)))

        self.assertGreater(centroid_hz(reveal_clip), centroid_hz(bridge_clip) * 1.15)

        # End-to-end render_studio check: zamanlama.json logs scene space, music_mode, music_cue, and when=="music" events.
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            tone(d / "01-01.pcm", 0.14, seconds=2.0)
            tone(d / "01-02.pcm", 0.14, seconds=2.0)
            tone(d / "02-01.pcm", 0.14, seconds=2.0)
            scenes = [
                {
                    "id": "scene-01",
                    "ambience": "station",
                    "space": "stone_corridor",
                    "music_mode": "pulse",
                    "lines": [
                        {"character": "Nevzat", "speaker": "A", "perspective": "scene", "before": "none",
                         "pause_ms": 250, "text": "Dosyada başka bir isim var.", "after": "none",
                         "music_cue": "sting_reveal"},
                        {"character": "Ali", "speaker": "B", "perspective": "scene", "before": "none",
                         "pause_ms": 350, "text": "Bunu hemen susturmamız gerek.", "after": "none",
                         "music_cue": "cut_to_silence"},
                    ],
                },
                {
                    "id": "scene-02",
                    "ambience": "room",
                    "space": "wood_room",
                    "music_mode": "none",
                    "lines": [
                        {"character": "Nevzat", "speaker": "A", "perspective": "narration", "before": "none",
                         "pause_ms": 400, "text": "Oda bir anda sessizliğe gömüldü.", "after": "none",
                         "music_cue": "none"},
                    ],
                },
            ]
            write(d / "senaryo.json", {"title": "Sessiz Gerilim", "scenes": scenes, "theme": "polisiye"})
            pilot_mix.render(scenes, d, d)
            report = render_studio(d)
            self.assertTrue(-19 < report["master"]["LUFS"] < -13)
            self.assertLess(report["master"]["dBTP"], 0)
            zam = json.loads((d / "zamanlama.json").read_text(encoding="utf8"))
            self.assertEqual(zam["lines"][0]["space"], "stone_corridor")
            self.assertEqual(zam["lines"][0]["music_mode"], "pulse")
            self.assertEqual(zam["lines"][0]["music_cue"], "sting_reveal")
            self.assertEqual(zam["lines"][1]["music_cue"], "cut_to_silence")
            self.assertEqual(zam["lines"][2]["space"], "wood_room")
            self.assertEqual(zam["lines"][2]["music_mode"], "none")
            logged = [(e["line"], e["cue"]) for e in zam["events"] if e.get("when") == "music"]
            self.assertEqual(logged, [(1, "sting_reveal"), (2, "cut_to_silence")])
