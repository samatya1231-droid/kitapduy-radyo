import json
from pathlib import Path
import unittest

import numpy as np

import radio_address
import radio_delivery
import radio_exchange
import radio_habits as habits
import radio_rhythm as rhythm
from test_rhythm import dialogue


def sample(speech, gap=600):
    audio, rows, lines, meta = dialogue("Sana bir şey söyleyeceğim.", "Sana kim söyledi bunu?")
    script = dict(cast=dict(A=dict(name="A", delivery="Tok konuş."),
                            B=dict(name="B", speech=speech, delivery="Net konuş.")),
                  turn_style=radio_exchange.STYLE, speech_style=habits.STYLE,
                  rhythm_style=habits.RHYTHM_STYLE)
    audio[:] = .13
    audio[(1000-gap//2)*rhythm.MS:(1000+gap//2)*rhythm.MS] = 0
    return script, audio, rows, lines, meta


def mix(script, audio, rows, lines, meta):
    out, updated, gaps = rhythm.arrange(audio, rows, lines, meta, script=script)
    np.testing.assert_array_equal(audio[audio.any(axis=1)], out[out.any(axis=1)])
    assert updated["takes"][-1]["end"] == len(out) == rows[-1]["end_frame"]
    return list(rhythm.events(gaps, 0))


class CharacterRhythmTests(unittest.TestCase):
    def test_same_actor_slot_in_different_books(self):
        for style, choice, delay in [
                ({"syntax": "soru ağırlıklı", "pace": "akıcı"}, "curious", 190),
                ({"pace": "ölçülü"}, "measured", 440),
                ({"pace": "atik"}, "brisk", 230), ({"pace": "akıcı"}, "flowing", 260)]:
            with self.subTest(choice=choice):
                data = sample(style)
                script, _, _, (first, second), _ = data
                read = radio_delivery.stable(second, second, script, None, first)
                self.assertEqual(read["text"], second["text"])
                self.assertIn(habits.RHYTHMS[choice][0], read["direction"])
                self.assertLessEqual(len(read["direction"]), 250)
                event, = mix(*data)
                self.assertEqual(event["character_rhythm"], choice)
                self.assertEqual(event["end_ms"]-event["start_ms"], delay)

    def test_measured_does_not_slow_words_or_add_more_than_preference(self):
        data = sample({"pace": "ölçülü"}, gap=200)
        data[3][1]["text"] = "Bütün gece seni aradım."
        event, = mix(*data)
        self.assertEqual(event["added_ms"], 135)
        self.assertEqual(event["when"], "bridge")

    def test_old_takes_unknown_actor_and_word_boundaries(self):
        for guard in ("legacy", "empty", "mismatch", "word", "entry", "breath", "wait", "music"):
            with self.subTest(guard=guard):
                data = sample({"pace": "ölçülü"})
                script, audio, rows, lines, _ = data
                if guard == "legacy":
                    del script["rhythm_style"]
                    note = radio_delivery.stable(lines[1], lines[1], script, None, lines[0])
                    self.assertNotIn(habits.RHYTHMS["measured"][0], note["direction"])
                elif guard == "empty":
                    script["cast"]["B"].pop("speech")
                elif guard == "mismatch":
                    rows[1]["name"] = "Başka biri"
                elif guard == "word":
                    rows[0]["_word_frames"] = [(0, 800*rhythm.MS)]
                elif guard == "entry":
                    rows[1]["_word_frames"] = [(150*rhythm.MS, 600*rhythm.MS)]
                elif guard == "breath":
                    audio[1000*rhythm.MS:1010*rhythm.MS, 1] = .021
                elif guard == "wait":
                    lines[0]["pause_ms"] = 850
                else:
                    rows[0]["music_cue"] = "sting"
                events = mix(*data)
                self.assertFalse(any("character_rhythm" in e for e in events))
                if guard in ("wait", "music", "breath"):
                    self.assertFalse(events)

    def test_humor_needs_both_actor_and_scene(self):
        actor = dict(speech=dict(humor="kuru ve ince"))
        line = dict(text="Bu da senin mükâfatın.", speaker="C", direction="Şakacı bir tavırla takıl.")
        self.assertEqual(habits.rhythm(actor, line), "wry")
        for other in ({}, dict(speech=dict(humor="Kuru mizahı sevmez"))):
            self.assertIsNone(habits.rhythm(other, line))
        for cue in ("Belli etme.", "Şakacı olma.", "Ciddi konuş.", "Şakayı bırakıp ciddi sor."):
            self.assertIsNone(habits.rhythm(actor, dict(line, direction=cue)))

    def test_specific_direction_beats_speech_habit(self):
        actor = dict(speech=dict(pace="ölçülü", syntax="soru ağırlıklı"))
        line = dict(speaker="B", text="Sen orada mıydın?")
        for field in [dict(speaker="N"), dict(perspective="inner"), dict(perspective="narration"),
                      dict(emotion="fear"), dict(direction="Aceleyle sor."), dict(space="telephone"),
                      dict(text="Sen orada mıydın diye sordu."), dict(physical_beat={"stage": "onset"}),
                      dict(direction="Yaşlı bir tüccar kılığında konuş."), dict(text="Sen mi?")]:
            self.assertIsNone(habits.rhythm(actor, dict(line, **field)), field)
        self.assertIsNone(habits.rhythm(actor, line, {"source": "exchange"}))

    def test_series_card_is_applied_by_alias_not_role_letter(self):
        path = Path(__file__).parent / "kadrolar" / "sherlock holmes boş ev.json"
        roster = json.loads(path.read_text(encoding="utf8"))
        cast = dict(A=dict(name="Dr. Watson"), C=dict(name="Sherlock Holmes"), D=dict(name="Deniz"))
        habits.prepare(cast, roster, [])
        line = dict(text="Peki ya uçurum?", speaker="A")
        self.assertEqual(habits.rhythm(cast["A"], line), "curious")
        self.assertEqual(habits.rhythm(cast["C"], dict(line, speaker="C")), "measured")
        self.assertIsNone(habits.rhythm(cast["D"], dict(line, speaker="D")))

    def test_disguise_hides_familiarity_in_both_directions_and_only_for_that_exchange(self):
        for speaker in (0, 1):
            data = sample(dict(pace="ölçülü", address=[dict(name="A", form="samimi")]))
            script, _, rows, lines, _ = data
            script["address_style"] = radio_address.STYLE
            first, second = lines
            self.assertEqual(radio_address.choose(*lines, None, script, {"A", "B"})["form"], "samimi")
            lines[speaker]["direction"] = ("Kitapçının yaşlı, çatallı sesiyle yokla." if speaker == 0
                                           else "Bir tüccar kılığında konuş.")
            self.assertTrue(habits.in_disguise(script, first, second))
            read = radio_delivery.stable(second, second, script, None, first)
            self.assertNotIn(habits.RHYTHMS["measured"][0], read["direction"])
            event, = mix(*data)
            self.assertNotIn("character_rhythm", event)
            self.assertNotIn("address", rows[1])
            lines[speaker]["direction"] = "Açık konuş."
            self.assertEqual(radio_address.choose(*lines, None, script, {"A", "B"})["form"], "samimi")
