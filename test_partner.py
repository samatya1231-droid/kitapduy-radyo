"""Partner-aware acting and pause checks, without a network request."""
from copy import deepcopy
import unittest

import pilot
import radio_delivery
import radio_exchange
import radio_reaction as reaction
from radio_rhythm import arrange, MS
from test_rhythm import dialogue
from test_voice import episode


class PartnerTests(unittest.TestCase):
    def test_specific_answers_across_books(self):
        for a,b,cue,kind in [
            ("Gerçekten gördün mü?", "Eminim.", "", "certain"),
            ("Beni duydun mu?", "Duydum.", "Duraksamadan doğruyu söyle.", "certain"),
            ("O da gelecek mi?", "Sonra anlatırım.", "", "defer"),
            ("Bunu kim yaptı?", "Peki ya sen?", "", "counter"),
            ("Biri sana çiçek gönderdi.", "Kim gönderdi?", "", "detail"),
            ("Neden ayrıldın?", "Artık geç olmuştu. Eve bir an önce dönmek istedim.", "", "explain"),
            ("Kimi bekliyorsun?", "Kardeşimi.", "Özlemini duyur.", "personal"),
            ("Kim kaldı?", "Sadece ben. Ötekiler gün ağarmadan karşı kıyıya geri döndüler.", "", "reveal"),
            ("Ama hangisini alalım?", "İlki küçük, öteki büyük.", "Farkı vurgula.", "contrast"),
            ("Orada mısın?", "Efendim?", "", "call"),
        ]:
            with self.subTest(kind=kind):
                self.assertEqual(reaction.reply_shape(dict(text=a, speaker="A"),
                                                      dict(text=b, speaker="B"), cue),kind)

    def test_protected_and_indirect_lines(self):
        a = dict(text="Gördün mü?", speaker="A")
        b = dict(text="Eminim.", speaker="B")
        for changes in (dict(speaker="A"),dict(speaker="N"),dict(perspective="inner"),
                        dict(before="bell"),dict(action_frame="reported"),dict(space="telephone"),
                        dict(text="«Eminim.»")):
            self.assertIsNone(reaction.reply_shape(a, dict(b, **changes), ""))
        for changes in (dict(after="door"),dict(pause_ms=-80),dict(pause_ms=800)):
            self.assertIsNone(reaction.reply_shape(dict(a, **changes), b, ""))
        self.assertIsNone(reaction.reply_shape(a, b, "Bir an bekle."))

    def test_new_script_replaces_contradiction_and_preserves_cache_on_resume(self):
        script = episode(2)
        script["voice_style"] = radio_delivery.STYLE
        script["identity_style"] = radio_delivery.IDENTITY_STYLE
        a,b = script["scenes"][0]["lines"]
        a.update(text="Sesimi duydun mu?")
        b.update(text="Duydum.", direction="Duraksamadan doğruyu söyle.")
        def render():
            return pilot.recording_scenes(script, "gemini-3.8-flash-tts")
        old = deepcopy(script)
        legacy = render()
        self.assertEqual(script, old)
        script["reply_style"] = reaction.REPLY_STYLE
        fresh = render()
        pair = fresh[0]["lines"][0]["turns"]
        self.assertNotEqual(fresh, legacy)
        self.assertEqual([t["text"] for t in pair], [a["text"],b["text"]])
        d = pair[1]["direction"]
        self.assertNotIn("Soruyu içinde tart",d)
        self.assertIn("Duraksamadan",d)
        self.assertIn("Ses rengini koru",d)
        self.assertLessEqual(len(d),250)
        reaction.freeze_replies(script,fresh)
        self.assertEqual(b["reply_shape"],"certain")
        self.assertEqual(render()[0]["lines"][0]["turns"][1]["direction"],d)
        self.assertNotIn("reply_shape",a)

    def timing(self, shape, *, boundary="tek", veto=False, ms=600):
        # Use a neutral answer with the saved direction. "Sonra anlatırım"
        # already has an independent, higher priority evasive performance.
        base, rows, lines, meta = dialogue("Seni de çağırdılar mı?", "Birazdan söylerim.")
        lines[0]["pause_ms"] = 180
        lines[1]["reply_shape"] = shape
        for row in rows:
            row["boundary"] = boundary
        base[:(1000-ms//2)*MS] = base[(1000+ms//2)*MS:] = .13
        if veto:
            base[1000*MS:1008*MS,1] = .04
        script = dict(turn_style=radio_exchange.STYLE, reply_style=reaction.REPLY_STYLE)
        return arrange(base, rows, lines, meta, script=script)[2]

    def test_performance_leaves_space_for_an_evasive_answer(self):
        fast = self.timing("certain")[0]
        slow = self.timing("defer")[0]
        self.assertGreater(fast.trim, slow.trim)
        self.assertTrue(-125*MS <= self.timing("defer", ms=150)[0].trim < 0)
        self.assertFalse(self.timing("certain", ms=150))

    def test_breath_or_estimated_boundary_blocks_edit(self):
        self.assertFalse(self.timing("certain", veto=True))
        self.assertFalse(self.timing("defer", boundary="tahmini"))
