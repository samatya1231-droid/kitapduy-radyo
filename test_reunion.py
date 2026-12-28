"""Recognition, longing and an old grievance need separate evidence."""
import json
import unittest

import numpy as np

import radio_affection as affect
import radio_habits
import radio_joint
import radio_quality
import radio_studio
import scene_rehearsal
from test_address import record
from test_affection import direct, process, take
from test_knowledge import line, play
from test_turns import tone


def encounter(*scenes):
    return dict(play(*scenes), affection_style=affect.STYLE, reunion_style=affect.REUNION_STYLE)


def moments(lines):
    return [t.get("affection", {}).get("moment") for t in lines]


def opening():
    return [line("A", "Can, sen misin?"), line("B", "Deniz. On yıl olmuş.")]


class Reunion(unittest.TestCase):
    def test_one_joint_audition_with_the_same_actors_and_resumable_directions(self):
        s, scenes = scene_rehearsal.prepare("yillar-sonra")
        group, = scenes[0]["lines"]
        self.assertLessEqual(len(group["text"]), 450)
        self.assertEqual(s["cast"], scene_rehearsal.prepare("peron")[0]["cast"])
        lines = s["scenes"][0]["lines"]
        self.assertEqual(moments(lines), ["recognition", "elapsed", "missed", None, "grievance", None])
        restored = record(json.loads(json.dumps(s)))
        for source, t, saved, moment in zip(lines, group["turns"], restored, moments(lines), strict=True):
            self.assertEqual(source["text"], t["text"])
            self.assertEqual(saved["direction"], t["direction"])
            self.assertLessEqual(len(t["direction"]), 250)
            self.assertEqual(bool(t.get("_affection")), bool(moment))
            if moment:
                self.assertTrue(t["_expressive"])
                self.assertIn("Yaşın ve aksanın aynı kalsın.", t["direction"])
                self.assertIn(affect.MOMENTS[moment].cue, t["direction"])
            for tag in (affect.RECOGNITION_NOTE, affect.GRIEVANCE_NOTE):
                self.assertNotIn(tag, t["direction"])
                self.assertIn(tag, radio_habits.WRITE)

    def test_recognition_needs_long_absence_and_an_identified_listener(self):
        for text, reply, expected in [
                ("Can, sen misin?", "Benim.", None), ("Can!", "Yıllar geçmiş.", "recognition"),
                ("Can? Gerçekten sen misin?", "Aradan yirmi beş yıl geçmiş.", "recognition"),
                ("Can! Bunca yıl sonra!", "Benim.", "recognition"),
                ("Hoş geldin.", "İki yıl olmuş.", None),
                ("Bunca yıl sonra sen misin?", "Benim.", "recognition"),
                ("Neredesin?", "On yıl olmuş.", None), ("Ece, sen misin?", "On yıl olmuş.", None),
                ("Gözlerime inanamıyorum!", "Üç gün olmuş.", None),
                ("Can, sen misin?", "On yıl olmuş dedi.", None)]:
            lines = [line("A", text), line("B", reply)]
            direct(encounter(lines))
            self.assertEqual(moments(lines)[0], expected, text)

    def test_source_tag_is_insufficient_alone_and_formal_address_stays_reserved(self):
        for hint, cue, text, expected in [
                ("reunion", affect.RECOGNITION_NOTE, "Can Bey, siz misiniz?", True),
                ("reunion", affect.RECOGNITION_NOTE, "Başlayalım.", False),
                ("reunion", "Sor.", "Siz misiniz?", False), (None, affect.RECOGNITION_NOTE, "Sen misin?", False)]:
            lines = [line("A", text, direction=cue, affection_hint=hint), line("B", "Evet.")]
            turns = direct(encounter(lines))
            self.assertEqual(bool(moments(lines)[0]), expected)
            if expected:
                self.assertIn(affect.MOMENTS["recognition"].reserved, turns[0]["direction"])

    def test_no_reciprocity_no_invented_hurt_and_mixed_feelings(self):
        for text, expected in [
                ("Bana bir mektup bile yazmadın.", "grievance"), ("Sana hâlâ kırgınım.", "grievance"),
                ("Seni özledim ama bana hiç yazmadın.", "mixed"), ("Seni çok özledim.", "missed"),
                ("Seni özlemedim.", None), ("Sana kırgın değilim.", None), ("Ona hiç yazmadın.", None),
                ("Ben de seni.", None), ("Bir daha görüşelim.", None), ("Neden aramadın?", None)]:
            lines = opening() + [line("A", text), line("B", "Ben de geldim.")]
            direct(encounter(lines))
            self.assertEqual(moments(lines), ["recognition", "elapsed", expected, None], text)
        lines = opening() + [line("A", "Neden aramadın?", direction=affect.GRIEVANCE_NOTE)]
        direct(encounter(lines))
        self.assertEqual(moments(lines)[-1], "grievance")

    def test_do_not_cross_scenes_interruption_or_higher_priority_cues(self):
        for conflict in (dict(action_frame="reported"), dict(perspective="inner"), dict(space="telephone"),
                         dict(pause_ms=-1), dict(emotion="anger"), dict(direction="Alayla sor."),
                         dict(knowledge={"event": "learn", "topic": "haber"}), dict(text="“Can, sen misin?”")):
            lines = opening() + [line("A", "Bana hiç yazmadın.")]
            lines[0].update(conflict)
            affect.prepare(encounter(lines))
            self.assertFalse(any(moments(lines)), conflict)
        other = [line("A", "Bana hiç yazmadın."), line("B", "Haklısın.")]
        affect.prepare(encounter(opening(), other))
        self.assertFalse(any(moments(other)))
        lines = opening() + [line("C", "Deniz, gel."), line("A", "Can, bana hiç yazmadın.")]
        affect.prepare(encounter(lines))
        self.assertEqual(moments(lines), ["recognition", "elapsed", None, None])
        lines = opening() + [line("A", "Seni özledim."), line("B", "Ben de seni.")]
        s = encounter(lines)
        del s["reunion_style"]
        direct(s)
        self.assertFalse(any(moments(lines)))
        self.assertTrue(lines[-1]["affection"]["answer"])

    def test_pauses_after_names_are_not_speaker_changes(self):
        s, _ = scene_rehearsal.prepare("yillar-sonra")
        lines = s["scenes"][0]["lines"]
        parts = [tone(ms, .15) for ms in (450, 620, 310, 1120, 1530, 1310, 1280, 2180)]
        def sound(samples):
            return np.frombuffer(bytes(2*24*600).join(samples), dtype="<i2").astype(float)/32768
        voice = sound(parts)
        original = voice.copy()
        take_info = dict(start=0, end=len(voice), count=6, scene=1, bounds=[])
        meta = dict(sample_rate=24000, takes=[take_info])
        rows = radio_studio.timeline(s, meta, voice)
        for row, n in zip(rows[:-1], (2, 4, 5, 6, 7), strict=True):
            self.assertEqual(row["boundary"], "tahmini")
            self.assertAlmostEqual(row["end_frame"], len(sound(parts[:n]))+300*24, delta=24*20)
        np.testing.assert_array_equal(voice, original)
        self.assertIsNone(radio_joint.name_pauses(sound(parts[:-1]), lines))
        self.assertIsNone(radio_joint.name_pauses(sound(parts[::-1]), lines))
        take_info["word_frames"] = [[0, 500]]
        legacy = dict(s, reunion_style=None)
        self.assertEqual(radio_studio.timeline(s, meta, voice), radio_studio.timeline(legacy, meta, voice))

    def test_listen_through_grievance_and_protect_unaligned_audio(self):
        s, _ = scene_rehearsal.prepare("yillar-sonra")
        lines = s["scenes"][0]["lines"]
        rows = [dict(name=t["character"], scene=1, mode="scene", radio_start_ms=100+i*2000,
                     radio_end_ms=1800+i*2000) for i, t in enumerate(lines)]
        affect.mark(s, rows, lines)
        html = "".join(radio_quality.affection_clips(rows))
        self.assertIn('data-end="9800">Karşılaşmayı dinle', html)
        self.assertIn("Eski kırgınlık", html)
        self.assertIn("Yıllar sonra tanıma", html)
        self.assertNotIn("affection", rows[3])
        for moment in affect.MOMENTS:
            for marks in (False, True):
                row, source, audio = take(marks=marks)
                row["affection"]["moment"] = moment
                result = process(row, source, audio)
                if marks:
                    self.assertEqual(row["affection"]["status"], "shaped")
                    self.assertLessEqual(np.max(abs(result)), .13*10**(.25/20))
                else:
                    np.testing.assert_array_equal(audio, result)
