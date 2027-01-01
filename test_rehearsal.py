"""Offline cast rehearsals for an unrelated book. No network or TTS keys."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pilot
import pilot_gemini
import radio_rehearsal as rehearsal
from pilot_writer import QuotaPause
from radio_cast import CastStore
from radio_voice import VoiceCoach, read_profiles
from test_voice import voice


def play():
    def turn(name, text, local):
        return dict(character=name, text=text, perspective="scene", before="none",
                    after="none", pause_ms=180, direction=local)
    return {
        "title": "Gölün Ötesi",
        "cast": {"A": dict(name="Suna", voice_type="female", delivery="Sıcak ve açık konuş."),
                 "B": dict(name="Mert", voice_type="male", delivery="Tok bir sesle konuş.")},
        "scenes": [dict(id="göl", ambience="room", lines=[
            turn("Suna", "Duydun mu?", "Merakla sor."),
            turn("Mert", "Neyi?", "Soruyu ona geri sor."),
            turn("Mert", "Gölde küçük bir tekne gördüm.", "Karşındakine dön."),
            turn("Mert", "Geceleri buraya sık sık gelirim.", "Son sözü açık bitir.")])],
    }


class ProductionTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.state, self.out = self.root / "state", self.root / "out"
        (self.root / "stories").mkdir()
        self.book = "Gölün Ötesi.txt"
        (self.root / "stories" / self.book).write_text("Suna sordu. Mert göle baktı.", encoding="utf8")
        self.enterContext(patch.dict(os.environ, PILOT_CAST_BRANCH="", PILOT_CAST_TOKEN="",
                                     PILOT_TTS_MODEL="gemini-3.8-flash-tts", PILOT_REHEARSAL="auto",
                                     PILOT_TWO_STAGE="", RADIO_DIRECTOR="local"))
        self.enterContext(patch.object(pilot, "ROOT", self.root))
        self.writer = self.enterContext(patch.object(pilot_gemini, "request_json", side_effect=lambda *_: play()))
        self.verify = self.enterContext(patch.object(pilot, "verify"))
        # Each distinct line must be an independent recording. Replaying a checkpoint
        # returns the same bytes and can never count as two agreeing performances.
        lines = [l["text"] for l in play()["scenes"][0]["lines"]]+list(rehearsal.PROBES)
        self.solo = self.enterContext(patch.object(
            pilot, "speak", side_effect=lambda text, *args: voice(125+lines.index(text))))
        self.pair = self.enterContext(patch.object(pilot, "speak_dialogue", return_value=voice(127)))
        self.enterContext(patch("radio_director.prepare"))

    def produce(self, **kwargs):
        def render(scenes, state, output):
            (output / "pilot.mp3").write_bytes(b"episode")
            return output / "pilot.mp3"
        with patch.object(pilot, "render", side_effect=render):
            return pilot.run(self.book, 2, kwargs.pop("words", True), self.state, self.out, **kwargs)

    def test_new_book_uses_its_own_cast_and_solo_lines_once(self):
        self.produce()
        script = json.loads((self.out / "senaryo.json").read_bytes())
        self.assertIn("Suna sordu", self.writer.call_args.args[2])
        self.assertEqual(set(read_profiles(script, script["voice_profiles"])),
                         {("Suna", "scene"), ("Mert", "scene")})
        self.assertEqual([a.args[0] for a in self.solo.call_args_list],
                         ["Gölde küçük bir tekne gördüm.", "Geceleri buraya sık sık gelirim.", *rehearsal.PROBES])
        self.assertEqual(self.solo.call_args_list[2].args[2], script["recording"]["voices"]["A"])
        self.assertEqual(self.pair.call_count, 1)
        self.assertEqual(self.verify.call_count, 5)
        self.assertTrue(all(c.kwargs["transcribe"] and c.kwargs["second_opinion"] for c in self.verify.call_args_list))
        self.assertEqual({f.name for f in self.state.glob("*.pcm")}, {"01-01.pcm", "01-02.pcm", "01-03.pcm"})
        self.assertEqual([t["text"] for t in script["scenes"][0]["lines"]],
                         [t["text"] for t in play()["scenes"][0]["lines"]])
        self.assertNotIn(rehearsal.PROBES[0], str(script))
        page = (self.out / rehearsal.PAGE).read_text(encoding="utf8")
        self.assertEqual(page.count("data:audio/wav"), 2)
        self.assertNotIn("Watson", page)
        self.assertEqual(CastStore(self.root, "Gölün Ötesi").load()[0]["voice_profiles"],
                         script["voice_profiles"])
        self.state = self.root / "next"
        self.solo.reset_mock()
        self.produce()
        self.assertEqual(self.solo.call_count, 2)
        self.assertNotIn(rehearsal.PROBES[0], str(self.solo.call_args_list))
        self.state = self.root / "other"
        self.book = "Başka Öykü.txt"
        (self.root / "stories" / self.book).write_text("Başka bir göl.", encoding="utf8")
        self.solo.reset_mock()
        self.produce()
        self.assertEqual(self.solo.call_count, 4)

    def test_new_story_through_real_studio_mix(self):
        from radio_studio import render_studio
        self.pair.return_value = voice(198) + bytes(24000) + voice(127)
        self.solo.side_effect = lambda text, *args: voice(
            198+rehearsal.PROBES.index(text) if text in rehearsal.PROBES else 127+int(text.startswith("Gölde")))
        pilot.run(self.book, 2, True, self.state, self.out)
        self.assertEqual((self.state / "selected-story.txt").read_text(encoding="utf8"), self.book)
        report = render_studio(self.out)
        self.assertEqual(report["source_stem"], "dry_voices.flac")
        self.assertTrue((self.out / "radyo.mp3").stat().st_size)
        timeline = json.loads((self.out / "zamanlama.json").read_bytes())
        self.assertEqual([(t["name"], t["words"]) for t in timeline["lines"]],
                         [(t["character"], len(t["text"].split())) for t in play()["scenes"][0]["lines"]])
        self.assertEqual(len(report["voice_profiles"]), 2)

    def test_one_usable_solo_requires_only_one_new_recording(self):
        script = play()
        script["scenes"][0]["lines"].pop()
        self.writer.side_effect = lambda *_: script
        self.produce()
        texts = [a.args[0] for a in self.solo.call_args_list]
        self.assertEqual(texts.count(rehearsal.PROBES[0]), 2)
        self.assertEqual(texts.count(rehearsal.PROBES[1]), 1)

    def test_quota_during_transcription_and_after_proof(self):
        self.verify.side_effect = [None, None, QuotaPause("quota")]
        with self.assertRaises(QuotaPause):
            self.produce()
        self.assertEqual(self.solo.call_count, 3)
        self.verify.side_effect = None
        self.pair.side_effect = QuotaPause("quota")
        with self.assertRaises(QuotaPause):
            self.produce(resume=True)
        self.assertEqual(self.solo.call_count, 4)
        self.assertTrue((self.out / rehearsal.PAGE).exists())
        (self.out / rehearsal.PAGE).unlink()
        self.pair.side_effect = None
        self.produce(resume=True)
        self.assertTrue((self.out / rehearsal.PAGE).exists())
        self.assertEqual(self.solo.call_count, 4)
        self.assertEqual(self.writer.call_count, 1)
        self.assertIn("voice_profiles", CastStore(self.root, "Gölün Ötesi").load()[0])
        self.solo.side_effect = self.pair.side_effect = AssertionError("preview must not synthesize")
        self.produce(preview=True)

    def test_disabled_technical_and_old_resumes_have_no_probes(self):
        self.produce(words=False)
        self.assertFalse((self.out / rehearsal.PAGE).exists())
        self.assertEqual(self.solo.call_count, 2)
        self.state = self.root / "other"
        with patch.dict(os.environ, PILOT_REHEARSAL=""):
            self.produce()
        self.solo.side_effect = AssertionError("unexpected probe")
        self.produce(resume=True)
        self.assertNotIn("rehearsal_style", json.loads((self.out / "senaryo.json").read_bytes()))

    def test_rejected_probes_cannot_be_learned_or_charged_twice(self):
        def check(pcm, text, *args, **kwargs):
            if text in rehearsal.PROBES:
                raise pilot.QualityMismatch("yanlış söz")
        self.verify.side_effect = check
        self.produce()
        self.assertEqual(self.solo.call_count, 4)
        self.assertEqual((self.out / rehearsal.PAGE).read_text(encoding="utf8").count("data:audio/wav"), 1)
        data = json.loads((self.out / "senaryo.json").read_bytes())
        self.assertNotIn(("Suna", "scene"), read_profiles(data, data["voice_profiles"]))
        self.produce(resume=True)
        self.assertEqual(self.solo.call_count, 4)

    def test_duplicated_probe_audio_does_not_establish_a_reference_or_expand_budget(self):
        self.solo.side_effect = lambda *args: voice(127)
        self.produce()
        script = json.loads((self.out / "senaryo.json").read_bytes())
        self.assertFalse(read_profiles(script, script.get("voice_profiles")))
        self.assertEqual(self.solo.call_count, 6)

    def test_shared_actor_has_one_budget_across_modes(self):
        script = dict(recording={"model": "test", "voices": {"A": "Kore"}},
                      cast={"A": {"name": "Suna", "delivery": "Sakin konuş."}})
        lines = [dict(speaker="A", character="Suna", perspective=m, text="Buradayım.")
                 for m in ("narration", "scene", "inner")]
        script["scenes"] = [dict(lines=lines)]
        roles, early, rest = rehearsal.plan([(1, i, t) for i, t in enumerate(lines, 1)], {})
        self.assertFalse(early)
        self.assertEqual(len(rest), 3)
        coach = VoiceCoach(script, self.root)
        rehearsal.rehearse(script, coach, roles, self.root / "cast", "qa", self.solo, self.verify, pilot.save)
        self.assertEqual(self.solo.call_count, 2)
        self.assertEqual(set(coach.refs), {("Suna", "scene")})

    def test_missing_perspective_defaults_to_dialogue_except_external_narrator(self):
        lines = [dict(speaker=s, character=name, perspective=None, text="Evden biraz erken çıktım.")
                 for s, name in (("A", "Suna"), ("N", "Anlatıcı"))]
        roles, early, rest = rehearsal.plan([(1, i, t) for i, t in enumerate(lines, 1)], {})
        self.assertEqual(set(roles), {("Suna", "scene"), ("Anlatıcı", "narration")})
        self.assertEqual(len(early), 2)
        self.assertFalse(rest)

    def test_rehearsal_html_escapes_names(self):
        markup = rehearsal._card(("<script>", "scene"), "Doğrulandı.", None)
        self.assertNotIn("<script>", markup)
        self.assertIn("&lt;script&gt;", markup)
