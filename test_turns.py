import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import pilot
import pilot_mix
import radio_rhythm
import radio_turns as turns
from radio_tone import SR, share_overlap
from test_emotion import turn
from test_rhythm import dialogue

MS = SR // 1000


def scene(lines, *, fresh=True):
    script = dict(take_policy=pilot.TAKE_POLICY, recording_format="dialogue-v2",
                  response_style="responsive-v1", scenes=[dict(ambience="none", lines=lines)])
    if fresh:
        script["turn_style"] = "dialogue-v1"
    return pilot.recording_scenes(script, "gemini-3.8-flash-tts")[0]


def tone(ms, amplitude=.35, hz=200):
    t = np.arange(ms*MS)/SR
    return (32767*amplitude*np.sin(t*2*np.pi*hz)).astype("<i2").tobytes()


class Handoffs(unittest.TestCase):
    def test_echo_keeps_person_and_negation_distinct(self):
        self.assertTrue(turns.echo("Ben o uçuruma hiç düşmedim.", "Düşmedin mi?"))
        self.assertTrue(turns.echo("Kapıyı duydum.", "Duydun mu? Peki sonra?"))
        self.assertTrue(turns.echo("Bir anahtar.", "Anahtar mı?"))
        self.assertTrue(turns.echo("Kapı açık mı?", "Açık mı?"))
        self.assertFalse(turns.echo("Düşmedim.", "Düştün mü?"))
        self.assertFalse(turns.echo("Saat altı.", "Saat kaç?"))
        self.assertFalse(turns.echo("Kedi vardı.", "Kedi oradaydı."))

    def test_question_gets_specific_direction_without_copying_last_line(self):
        lines = [turn("A", text="Uçurumdan hiç düşmedim.", pause_ms=370),
                 turn("B", text="Düşmedin mi?", music_cue="sting_bridge")]
        new = scene(lines)["lines"][0]["turns"]
        self.assertEqual(new[0]["pause_ms"], 370)
        self.assertIn("son sözü", new[1]["direction"])
        self.assertNotIn("Uçurumdan", new[1]["direction"])
        self.assertEqual(new[1]["text"], "Düşmedin mi?")
        self.assertEqual(new[1]["music_cue"], "sting_bridge")

    def test_cut_is_rare_and_does_not_regroup_a_saved_production(self):
        lines = [turn("AB"[i % 2], "Sözünü kes.", "Bunu hemen yaparım.") for i in range(6)]
        original = deepcopy(lines)
        old = scene(lines, fresh=False)
        new = scene(lines)
        self.assertEqual(len(old["lines"]), 1)
        self.assertEqual(len(new["lines"]), 2)
        self.assertEqual(new["lines"][0]["pause_ms"], -110)
        self.assertEqual(new["lines"][1]["turns"][0]["_handoff"], "cut_in")
        self.assertEqual(original, lines)
        self.assertEqual(scene(lines, fresh=False), old)

    def test_never_cover_crucial_endings(self):
        reply = turn("B", "Sözünü kes.", "Hayır!")
        for text in ("Onu gördünüz mü?", "Bunu yapmadım.", "O gelmiyor.", "Saat on.", "Saat 21.30.",
                     "İçerideki Ahmet.", "Bu doğru değil.", "Ben sadece…", "Yaşlı adam sustu..."):
            self.assertEqual(turns.choose(turn("A", text=text), reply), "pickup", text)
        self.assertEqual(turns.choose(turn("A", text="Ben yalnızca—"), turn("B")), "cut_in")
        self.assertIsNone(turns.choose(turn("A", text="Ben yalnızca…"), turn("B")))

    def test_dont_interrupt_other_perspectives_or_marked_actions(self):
        base = [turn("A", text="Söylemek istediğim şey—", pause_ms=-160),
                turn("B", "Sözünü kes.", "Dur!")]
        for side, change in [(0,dict(speaker="N")), (1,dict(speaker="A")), (1,dict(perspective="inner")),
                             (0,dict(perspective="narration")), (1,dict(direction="Sözünü kesme.")),
                             (1,dict(direction="Tereddüt ederek karşıla.")), (1,dict(before="knock")),
                             (0,dict(after="door_open")), (0,dict(during="steps")),
                             (1,dict(music_cue="cut_to_silence")), (0,dict(pause_ms=850))]:
            lines = deepcopy(base)
            lines[side].update(change)
            self.assertIsNone(turns.choose(*lines), change)
            self.assertGreaterEqual(turns.prepare(lines, lines)[0]["pause_ms"], 0)

    def test_only_quiet_audio_moves_in_a_shared_take(self):
        base, rows, lines, meta = dialogue("Birini çağırayım mı?", "Çabuk!")
        lines[1]["direction"] = "İlk sözü keskin söyle."
        out, _, gaps = radio_rhythm.arrange(base, rows, lines, meta)
        event, = radio_rhythm.events(gaps, 1350)
        self.assertEqual(event["end_ms"]-event["start_ms"], 85)
        self.assertEqual(rows[1]["handoff"], "pickup")
        self.assertFalse(list(radio_rhythm.interruptions(rows, 1350)))
        np.testing.assert_array_equal(out[out[:,0] != 0], base[base[:,0] != 0])

    def test_deliberate_wait_and_immediate_reply_have_different_timing(self):
        base, rows, lines, meta = dialogue("Bundan emin misiniz?", "Evet.")
        lines[1]["direction"] = "Önce bekle, sonra kesin cevap ver."
        self.assertFalse(radio_rhythm.arrange(base, rows, lines, meta)[2])
        lines[1]["direction"] = "Tereddütsüz yanıtla."
        self.assertEqual(turns.choose(*lines), "quick_answer")
        lines[1]["direction"] = "Tereddüt ederek yanıtla."
        self.assertIsNone(turns.choose(*lines))
        lines = [turn("A", text="Ben o sırada aşağıdaydım."), turn("B", text="Saatten emin misiniz?")]
        self.assertEqual(turns.choose(*lines), "press")

    def test_headroom_for_consonants_and_short_replies(self):
        loud = tone(800)
        self.assertEqual(pilot_mix._clear_overlap(loud, loud, 110*MS), 0)
        self.assertEqual(pilot_mix._clear_overlap(loud, tone(100), 110*MS), 0)
        self.assertEqual(pilot_mix._clear_overlap(loud + tone(60, .03), loud, 110*MS), 60*MS)
        weights = [np.ones(100), np.ones(90)]
        spans = [dict(start=0, end=100), dict(start=70, end=160)]
        for i, env in enumerate(weights):
            share_overlap(env, spans, i)
        np.testing.assert_allclose(weights[0][-30:] + weights[1][:30], 1.)

    def test_real_mix_with_and_without_a_soft_landing(self):
        lines = [turn("A", text="Bütün bunları ben—"), turn("B", "Sözünü kes.", "Biliyorum!")]
        for soft, expected in ((True, 110), (False, 0)):
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                (folder/"01-01.pcm").write_bytes(tone(850) + tone(150, .03 if soft else .35))
                (folder/"01-02.pcm").write_bytes(tone(1000, hz=390))
                pilot_mix.render([scene(lines)], folder, folder)
                takes = json.loads((folder/"kayitlar.json").read_bytes())["takes"]
                self.assertEqual(takes[0]["end"]-takes[1]["start"], expected*MS)
                rows = [dict(t, name=s, scene=1, line=i, mode="scene")
                        for i,(t,s) in enumerate(zip(takes, "AB"),1)]
                ev = list(radio_rhythm.interruptions(rows, 1350))
                self.assertEqual([e["overlap_ms"] for e in ev], [expected] if expected else [])
                for t in takes:
                    self.assertEqual(t["end"]-t["start"], SR)
