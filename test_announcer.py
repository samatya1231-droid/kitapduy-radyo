"""Offline acceptance tests for the presenter and the final programme clock."""
import json
import io
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import announcement_rehearsal
import pilot
import pilot_mix
import pilot_qa
import radio_announcer as ann
import radio_studio
from test_turns import MS, tone


class Presenter(unittest.TestCase):
    def test_new_book_keeps_its_title_through_the_last_episode(self):
        for header in ("Gümüş Yol\n", "# Gümüş Yol", "Eser adı: Gümüş Yol", "Gümüş Yol\r\nYazar: Deniz"):
            book = header + "\nYola çıktılar.\n=== BÖLÜM ===\nEve döndüler."
            for n, ordinal in ((1, "Birinci"), (2, "İkinci")):
                _, more = pilot.select_episode(book, n, 2, "Otomatik", auto_split=True)
                info = ann.programme(book, dict(title="Yol ayrımı", theme="macera"), n, more, {})
                for kind in ("intro", "outro"):
                    self.assertIn(f"Gümüş Yol. {ordinal} bölüm", info[kind])
                    self.assertNotIn("Sherlock", info[kind])
                self.assertEqual("sonraki" in info["outro"], n == 1)
                self.assertEqual("teşekkürler" in info["outro"], n == 2)

    def test_all_ten_arrangements_loop_without_disturbing_the_host(self):
        from radio_profiles import GENRES
        arrangements = set()
        for theme in GENRES:
            music = ann.programme_music(theme, "Ada", "intro", 25*ann.SR, ident=ann.IDENT)
            self.assertGreater(music[-3*ann.SR:-ann.SR].std(), .002)
            self.assertLess(np.abs(music).max(), .95)
            arrangements.add(music[6*ann.SR:7*ann.SR].tobytes())
        self.assertEqual(len(arrangements), len(GENRES))

    def test_same_opening_but_distinct_cadences_in_pilot_and_studio(self):
        takes = {"intro": tone(3200), "outro": tone(3600)}
        results = []
        for episode, more in ((1, True), (2, False)):
            info = ann.programme("", dict(title="Gün Işığı", theme="romantik"), episode, more, {})
            a, opening = ann.programme_audio((info, takes), "intro")
            b, closing = ann.programme_audio((info, takes), "outro")
            bus = np.zeros((len(a)+len(b)+240, 2), np.float32)
            ann.bookend_music(bus, info["theme"], info["title"], len(a), len(a)+240,
                              ident=info["ident"], continues=info["continues"])
            np.testing.assert_array_equal(bus[-4*ann.SR:], closing[-4*ann.SR:])
            results.append((opening, closing))
        (first, next_time), (second, finale) = results
        np.testing.assert_array_equal(first, second)
        np.testing.assert_array_equal(next_time[:-6*ann.SR], finale[:-6*ann.SR])
        self.assertFalse(np.allclose(next_time, finale))

    def test_first_generation_master_stays_in_time_and_mute_preserves_the_words(self):
        for ident, lead, tail in (("kitapduy-v1", 2950, 4450), ("kitapduy-v2", 3460, 5900)):
            info = dict(self.programme(), theme="dram", ident=ident)
            takes = {"intro": tone(2100), "outro": tone(3200)}
            a, _ = ann.programme_audio((info, takes), "intro")
            b, _ = ann.programme_audio((info, takes), "outro")
            self.assertEqual((len(a), len(b)), ((lead+3100)*24, (tail+4200)*24))
            dry = np.zeros((ann.SR, 2), np.float32)
            mix, offset, _ = radio_studio.score(dry, [], "kapali", "Ada", 0, presenter=(a, b), ident=ident)
            self.assertEqual(offset, 4100)
            np.testing.assert_array_equal(mix[:, 0], np.concatenate((a[(lead-1000)*24:], dry[:, 0], b[:5200*24])))

    def test_alternate_recognition_only_extends_real_pauses_and_cannot_approve_a_wrong_brand(self):
        text = "KitapDuy Radyo Tiyatrosu sunar. Sis. Birinci bölüm."
        first, second = tone(650), tone(2200)
        pcm = first + b"\0\0"*(120*MS) + second
        with patch.object(pilot_qa, "_transcript", return_value=("Kitapçoy Radyo Tiyatrosu sunar. Sis. Birinci bölüm.", "gemini")), \
                patch.object(pilot_qa, "_gemini_transcript", return_value="Kitapuy Radyo Tiyatrosu sunar. Sis. Birinci bölüm.") as review:
            with self.assertRaises(pilot_qa.QualityMismatch):
                pilot_qa.verify(pcm, text, "model", second_opinion=True)
            with wave.open(io.BytesIO(review.call_args.args[0])) as wav:
                self.assertEqual(wav.readframes(wav.getnframes()),
                                 b"\0\0"*7200 + first + b"\0\0"*(250*MS) + second + b"\0\0"*10800)
            self.assertNotIn(text, str(review.call_args.kwargs))

    def test_presenter_needs_no_word_positions(self):
        with patch.dict("os.environ", GROQ_API_KEY="mock"), patch.object(pilot_qa, "_groq_retry_at", 0), \
                patch.object(pilot_qa, "_groq_transcript", return_value="ok") as service:
            self.assertEqual(pilot_qa._transcript(b"wav", "model", presenter=True), ("ok", "groq"))
            self.assertFalse(service.call_args.kwargs["timestamps"])
            pilot_qa._transcript(b"wav", "model")
            self.assertNotIn("timestamps", service.call_args.kwargs)

    def test_signature_is_common_and_the_genre_can_change_beneath_the_host(self):
        for kind in ("intro", "outro"):
            stem = slice(0, 2*ann.SR) if kind == "intro" else slice(-3*ann.SR, None)
            common = []
            for genre, title in (("polisiye", "Sis"), ("romantik", "Bahar")):
                info = ann.programme("", dict(title=title, theme=genre), 2, True, {})
                voice, music = ann.programme_audio((info, {kind: tone(4700)}), kind)
                self.assertEqual(len(voice), len(music))
                self.assertFalse(voice[stem].any())
                self.assertGreater(music[stem].std(), .014)
                self.assertLess(abs(music).max(), .95)
                common.append(music)
            np.testing.assert_array_equal(common[0][stem], common[1][stem])
            self.assertFalse(np.allclose(*common))

    def test_theme_off_and_legacy_lengths_do_not_cut_or_double_an_ident(self):
        pcm = tone(2600)
        info = self.programme()
        voice, bed = ann.programme_audio((info, {"intro": pcm}), "intro")
        self.assertEqual(len(voice), len(pcm)//2 + 2*ann.SR)
        self.assertFalse(bed.any())
        info.pop("ident")
        info.update(theme="polisiye")
        old, _ = ann.programme_audio((info, {"intro": pcm}), "intro")
        np.testing.assert_array_equal(old, voice)

    def test_master_preserves_actor_positions_and_ident_never_overlaps_the_play(self):
        lead, tail = 8*ann.SR, 11*ann.SR
        programme = np.full((lead + 1000 + tail, 2), .004, np.float32)
        ann.bookend_music(programme, "polisiye", "Göl", lead, lead+1000, ident=ann.IDENT,
                          duck=np.full(len(programme), .14))
        self.assertTrue((programme[lead:lead+1000] == np.float32(.004)).all())
        self.assertGreater(programme[:2*ann.SR].std(), .014)
        self.assertGreater(programme[-3*ann.SR:].std(), .014)

    def test_brand_is_one_spoken_word_in_both_bookends_and_keeps_its_display_name(self):
        for continues in (True, False):
            info = ann.programme("", {"title": "Sis"}, 2, continues, {})
            for kind in ("intro", "outro"):
                self.assertIn("KitapDuy Radyo Tiyatrosu", info[kind])
                spoken = ann.speech_text(info[kind])
                self.assertEqual(spoken, info[kind].replace("KitapDuy", "Kitapduy"))
                self.assertEqual(pilot_qa._words(spoken), pilot_qa._words(info[kind]))
                self.assertIn("ortasında durma", ann.direction(kind))

    def test_interpretation_and_title_are_independent_of_the_story(self):
        for kind in ("intro", "outro"):
            self.assertLessEqual(len(ann.direction(kind)), 250)
        for invalid in ("a\nb", "a"*81, 123):
            with self.assertRaises(ValueError):
                ann.programme("", {"title": "Sis"}, 5, True, {}, prelude=invalid)
        info = ann.programme("", {"title": "Kayıp Ada"}, 5, True, {}, prelude="Güney denizlerinden")
        self.assertIn("Güney denizlerinden… Kayıp Ada. Beşinci bölüm.", info["intro"])
        self.assertNotIn("Güney", info["outro"])
        self.assertTrue(info["outro"].startswith("Kayıp Ada. Beşinci bölüm"))

    def test_audition_requests_only_the_selected_audio_and_marks_unverified_takes(self):
        with TemporaryDirectory() as tmp, patch.object(ann, "speak", return_value=tone(1900)) as speak, \
                patch.object(pilot_qa, "verify", side_effect=[None, RuntimeError("quota")]):
            folder = Path(tmp)/"prova"
            env = dict(ANNOUNCER_TITLE="Vapur", ANNOUNCER_EPISODE="2", ANNOUNCER_PART="outro",
                       ANNOUNCER_END="true")
            text, = announcement_rehearsal.rehearse(folder, env)
            self.assertIn("teşekkürler", text)
            self.assertNotIn("sonraki", text)
            speak.assert_not_called()
            with self.assertRaises(RuntimeError):
                announcement_rehearsal.rehearse(folder, env, live=True)
            self.assertEqual(speak.call_count, 1)
            self.assertEqual(speak.call_args.args[0], ann.speech_text(text))
            self.assertIn("Kitapduy Radyo", speak.call_args.args[0])
            self.assertNotIn("Kitap, Duy", speak.call_args.args[0])
            self.assertEqual(pilot_qa._words(speak.call_args.args[0]), pilot_qa._words(text))
            self.assertEqual([p.name for p in folder.glob("*.wav")], ["outro-incele.wav"])
            self.assertEqual(json.loads((folder/"anons.json").read_bytes())["verified"], {"outro": False})
            announcement_rehearsal.mix(folder)
            self.assertFalse(list(folder.glob("*.mp3")))
            folder.rename(Path(tmp)/"previous")
            with patch.object(pilot_qa, "verify"):
                announcement_rehearsal.rehearse(folder, dict(env, ANNOUNCER_SOURCE="1"), live=True)
            self.assertEqual(speak.call_count, 1)
            self.assertTrue((folder/"outro.wav").is_file())
            announcement_rehearsal.mix(folder)
            self.assertTrue((folder/"outro.mp3").is_file())
            with self.assertRaises(ValueError):
                announcement_rehearsal.read_previous(folder, dict(title="Ada", episode=2), "outro")

    def test_full_production_reuses_actors_after_an_outro_pause_and_preview_stays_free(self):
        lines = [dict(speaker=who, text=text, direction="Sakin.", before="none", pause_ms=200)
                 for who, text in (("A", "Ne oldu?"), ("B", "Gitti."))]
        script = dict(title="İskele", scenes=[dict(id="pier", ambience="none", lines=lines)])
        with TemporaryDirectory() as tmp, patch.dict("os.environ", PILOT_ANNOUNCEMENTS="1"), \
                patch.object(pilot, "adapt", return_value=script), patch.object(pilot, "verify"), \
                patch.object(pilot, "speak", return_value=tone(1000)) as actors, \
                patch.object(ann, "speak", side_effect=[tone(1500), RuntimeError("quota"), tone(1800)]) as calls:
            output = Path(tmp)/"out"
            args = ("son-vapur.txt", 2, False, Path(tmp)/"state", output)
            with self.assertRaisesRegex(RuntimeError, "quota"):
                pilot.run(*args)
            pilot.run(*args, preview=True)
            self.assertEqual(calls.call_count, 2)
            pilot.run(*args, resume=True)
            self.assertEqual(actors.call_count, 2)
            self.assertEqual(calls.call_count, 3)
            metadata = json.loads((output/"kayitlar.json").read_bytes())
            self.assertEqual(metadata["announcements"]["title"], "Son Vapur")
            self.assertGreaterEqual(metadata["takes"][0]["start_ms"], 3500)
            self.assertEqual(len(metadata["takes"]), 2)

    def programme(self, book="Boş Ev\n\nHikâye", episode=1, continues=True):
        return ann.programme(book, {"title": "Boş Ev – Birinci Bölüm", "theme": "kapali"},
                             episode, continues, {"A": "Alnilam", "N": "Schedar"})

    def test_book_heading_episode_ordinal_and_no_promise_after_the_finale(self):
        info = self.programme("Kayıp Ada\n\nUzun bir hikâye.\n\n", 21, False)
        for side in ("intro", "outro"):
            self.assertIn("KitapDuy Radyo Tiyatrosu", info[side])
            self.assertIn("Kayıp Ada. Yirmi birinci bölüm", info[side])
            self.assertNotIn("sonraki", info[side])
        self.assertIn("teşekkürler", info["outro"])
        self.assertNotIn(info["voice"], ("Schedar", "Alnilam"))
        self.assertIn("sonraki", self.programme()["outro"])
        self.assertIn("Boş Ev. İkinci bölüm.", self.programme("Boş Ev – Birinci Bölüm\n\nMetin", 2)["intro"])
        for book in ("Doğrudan öyküyle başlar.", "Yağmur yağıyordu.\n\nMetin", "— Ne oldu?\n\nBaşlangıç"):
            self.assertEqual(self.programme(book)["intro"], "KitapDuy Radyo Tiyatrosu sunar. Boş Ev. Birinci bölüm.")

    def test_brand_spacing_does_not_relax_any_other_word_or_the_number(self):
        expected = self.programme()["intro"]
        heard = "Kitap Duy Radyo Tiyatrosu sunar. Boş Ev. 1. bölüm."
        self.assertEqual(pilot_qa._words(expected), pilot_qa._words(heard))
        self.assertNotEqual(pilot_qa._words(expected), pilot_qa._words(heard.replace("1.", "2.")))

    def test_resume_quota_cache_tamper_and_qa_modes(self):
        info = self.programme()
        with TemporaryDirectory() as tmp, patch.object(ann, "speak") as speak, patch.object(pilot, "verify") as verify:
            def record(check=True):
                return ann.record(info, Path(tmp), "tts", "stt", check, pilot.save, pilot.verify_take)[1]
            speak.side_effect = [b"opening", RuntimeError("quota"), b"closing", b"fixed"]
            with self.assertRaisesRegex(RuntimeError, "quota"):
                record()
            self.assertEqual(record(), dict(intro=b"opening", outro=b"closing"))
            self.assertEqual(record(False)["outro"], b"closing")
            self.assertEqual(speak.call_count, 3)
            self.assertTrue(verify.call_args.kwargs["second_opinion"])
            (Path(tmp)/"anons-intro.pcm").write_bytes(b"wrong")
            self.assertEqual(record(False)["intro"], b"fixed")
            speak.side_effect = [b"corrected"]
            self.assertEqual(record()["intro"], b"corrected")
            self.assertEqual(speak.call_count, 5)
            self.assertEqual({call.args[2] for call in speak.call_args_list}, {info["voice"]})

    def test_transcription_pause_only_rechecks_the_pending_audio(self):
        with TemporaryDirectory() as tmp, patch.object(ann, "speak", side_effect=[b"i", b"o"]) as speak, \
                patch.object(pilot, "verify", side_effect=[None, RuntimeError("STT"), None]):
            args = self.programme(), Path(tmp), "tts", "stt", True, pilot.save, pilot.verify_take
            with self.assertRaisesRegex(RuntimeError, "STT"):
                ann.record(*args)
            self.assertEqual(ann.record(*args)[1], {"intro": b"i", "outro": b"o"})
            self.assertEqual(speak.call_count, 2)
            self.assertFalse(list(Path(tmp).glob("*.pending")))

    def test_mismatch_not_published(self):
        with TemporaryDirectory() as tmp, patch.object(ann, "speak", return_value=b"x") as speak, \
                patch.object(pilot, "verify", side_effect=pilot_qa.QualityMismatch("wrong number")):
            with self.assertRaises(pilot_qa.QualityMismatch):
                ann.record(self.programme(), Path(tmp), "tts", "stt", True, pilot.save, pilot.verify_take)
            self.assertEqual(speak.call_count, 2)
            self.assertFalse(list(Path(tmp).glob("*.ok")))

    def test_studio_round_trip_keeps_word_marks_relative_and_presenter_out_of_cast(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path/"01-01.pcm").write_bytes(tone(1100))
            scenes = [dict(ambience="none", lines=[dict(speaker="A", before="none", pause_ms=200)])]
            info = self.programme()
            info["theme"] = "dram"
            pair = info, dict(intro=tone(1101, .15), outro=tone(1250, .15))
            pilot_mix.render(scenes, path, path, announcements=pair)
            meta = json.loads((path/"kayitlar.json").read_bytes())
            self.assertEqual(len(meta["takes"]), 1)
            take = meta["takes"][0]
            take["word_frames"] = [[0, 500*MS]]
            take["bounds"] = [[take["start"], take["end"]]]
            raw = radio_studio.mono_audio(path/"dry_voices.flac")
            moved, dry, presenters = ann.separate(meta, raw)
            body = moved["takes"][0]
            self.assertEqual(body["word_frames"], take["word_frames"])
            self.assertEqual(body["bounds"], [[body["start"], body["end"]]])
            self.assertEqual(take["start"]-body["start"], len(presenters[0]))
            self.assertEqual(body["start_ms"], 250)
            self.assertEqual(len(raw), sum(map(len, presenters))+len(dry))
            mix, offset, events = radio_studio.score(np.column_stack((dry, dry)), [], "kapali", "test", 0,
                                                      voice_mono=dry, presenter=presenters)
            self.assertEqual(offset*MS, len(presenters[0]))
            self.assertEqual([e["kind"] for e in events], ["intro", "outro"])
            np.testing.assert_allclose(mix[:, 0], raw)
            self.assertGreater(np.std(presenters[0]), .02)
            self.assertGreater(np.std(presenters[1]), .02)
            meta["announcements"]["intro_frames"] = len(raw)*24
            with self.assertRaises(ValueError):
                ann.separate(meta, raw)

    def test_music_leaves_scene_samples_and_source_unchanged(self):
        for theme in ("polisiye", "romantik"):
            bus = np.full((10*ann.SR, 2), .013, np.float32)
            a, b = 4*ann.SR, 6*ann.SR
            ann.bookend_music(bus, theme, "Gece", a, b)
            self.assertTrue(np.all(bus[a:b] == np.float32(.013)))
            self.assertGreater(bus[:a].std(), .005)
            self.assertGreater(bus[b:].std(), .005)
            self.assertAlmostEqual(bus[a-1, 0], .013)
            self.assertAlmostEqual(bus[b, 0], .013)
            other = np.full_like(bus, .013)
            ann.bookend_music(other, theme, "Gece", a, b)
            np.testing.assert_array_equal(bus, other)
