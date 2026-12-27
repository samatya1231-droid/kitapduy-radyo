"""The listener has time to react. No synthetic breaths or changes to spoken text."""
from copy import deepcopy
import unittest

import numpy as np

import pilot
import radio_listener as listener
import radio_quality
import radio_reply_mix
import radio_rhythm
import scene_rehearsal
from radio_rhythm import MS, SR
from test_disclosure import booth, mix, sample, turn
from test_news_reactions import intake


SMILE = ("Şakacı bir tonda takıl.", "Yine benden önce geldin.",
         "Sözüne gülümseyerek karşılık ver.", "Sen de hiç değişmemişsin.")
BREATH = ("Ona söyle.", "Bu defteri ben yazdım.", "Duyduğuna şaşır.", "Bunu beklemiyordum.")
THINK = ("Ona sor.", "Sen olsan ne yapardın?", "Son sözü bir an tart.", "Geri dönmeyi seçerdim.")
PLAIN = ("Ona sor.", "Kitabı nereye koydun?", "Ona cevap ver.", "Pencerenin önünde duruyor.")


def reading(pair, gap=130, enabled=True, **changes):
    source, first, cue, reply = pair
    a = turn("A", source, first, pause_ms=280)
    b = turn("B", cue, reply, pause_ms=300)
    b.update(changes)
    data = sample([a, b], gap=gap, news_reaction_style=listener.NEWS_STYLE)
    if enabled:
        data[0]["listener_style"] = listener.LISTENER_STYLE
    listener.prepare_news(data[0])
    listener.prepare_reactions(data[0])
    return data


class ListeningDirection(unittest.TestCase):
    def test_each_reaction_changes_only_direction_and_preserves_grouping(self):
        for pair, key in [(SMILE, "smile_reply"), (BREATH, "small_breath"), (THINK, "take_in")]:
            script, lines, *_ = reading(pair)
            self.assertEqual(lines[1]["listening"], key)
            saved = deepcopy(script)
            listener.prepare_reactions(script)
            a, b = booth(script)
            self.assertEqual(saved, script)
            self.assertEqual([a["text"], b["text"]], [pair[1], pair[3]])
            self.assertIn(listener.CUES[key], b["direction"])
            self.assertLessEqual(len(b["direction"]), 250)
            self.assertTrue(b["direction"].startswith(script["cast"]["B"]["delivery"]))
            old = reading(pair, enabled=False)[0]
            self.assertIsNone(listener.reading(old, lines[1]))
            counts = [len(pilot.recording_scenes(s, "gemini-3.8-flash-tts")[0]["lines"]) for s in (script, old)]
            self.assertEqual(counts[0], counts[1])

    def test_an_indication_of_smiling_alone_is_not_a_shared_joke(self):
        for change in (dict(direction="Kameraya gülümse."), dict(direction="Gülümsemeden karşılık ver."),
                       dict(direction="Alayla sözüne gülümseyerek karşılık ver."), dict(action_frame="reported"),
                       dict(emotion="anger"), dict(before="knock"), dict(space="telephone"),
                       dict(perspective="inner"), dict(direction="Sözünü kes. Gülümseyerek karşılık ver."),
                       dict(direction="Hemen gülümseyerek karşılık ver.")):
            data = reading(SMILE, **change)
            self.assertNotIn(data[1][1].get("listening"), listener.REACTIONS, change)
        self.assertIsNone(reading(PLAIN)[1][1].get("listening"))

    def test_dont_repeat_reactions_or_displace_an_existing_note(self):
        script = reading(SMILE)[0]
        lines = script["scenes"][0]["lines"]
        lines.extend(deepcopy(lines)+deepcopy(lines))
        listener.prepare_reactions(script)
        self.assertEqual(sum(t.get("listening") == "smile_reply" for t in lines), 1)
        lines[1]["listening"] = "moved"
        listener.prepare_reactions(script)
        self.assertEqual(lines[1]["listening"], "moved")

    def test_reserved_character_and_known_information_do_not_get_surprise_breath(self):
        for change in ("soğukkanlı", "known"):
            script, lines, *_ = reading(BREATH)
            if change == "known":
                lines[1]["text"] = "Zaten biliyordum."
            else:
                script["cast"]["B"]["speech"]["surprise"] = change
            listener.prepare_reactions(script)
            self.assertNotEqual(lines[1].get("listening"), "small_breath")

    def test_rehearsal_uses_the_same_version(self):
        for name in scene_rehearsal.SCENES:
            script, _ = scene_rehearsal.prepare(name)
            self.assertEqual(script["listener_style"], listener.LISTENER_STYLE)


class ListeningAudio(unittest.TestCase):
    def test_intentions_have_different_timing_without_an_extra_pause(self):
        for pair, expected in [(SMILE, 125), (BREATH, 175), (THINK, 215)]:
            data = reading(pair)
            gap, = mix(data)
            note = data[2][1]["listening"]
            self.assertEqual(gap.response, "listening")
            self.assertEqual((note["recorded_gap_ms"], note["added_ms"]), (130, expected))
            self.assertEqual(gap.trim, -expected*MS)
            clip = "".join(radio_quality.listening_clips(data[2], {}))
            self.assertIn(listener.LABELS[note["kind"]], clip)
            event, = radio_reply_mix.events(data[2], 1350)
            self.assertEqual(event["added_ms"], expected)
            self.assertEqual(mix(reading(pair, gap=480)), [])

    def test_respect_real_breath_and_early_hesitation(self):
        data = reading(THINK, gap=320)
        intake(data[3])
        self.assertFalse(mix(data))
        self.assertEqual(data[2][1]["listening"]["recorded_air_ms"], 80)
        for pair in (THINK, PLAIN):
            data = reading(pair)
            data[3][SR+270*MS:SR+590*MS] = 0
            self.assertFalse(mix(data))

    def test_ordinary_answer_leaves_room_only_when_needed(self):
        data = reading(PLAIN)
        gap, = mix(data)
        self.assertEqual((gap.response, -gap.trim//MS), ("word_space", 110))
        self.assertEqual(data[2][1]["reply_space_ms"], 110)
        self.assertFalse(mix(reading(PLAIN, enabled=False)))
        self.assertFalse(mix(reading(PLAIN, gap=250)))
        quick = reading(PLAIN)
        quick[0]["cast"]["B"]["speech"]["pace"] = "atik"
        fast, = mix(quick)
        self.assertLess(-fast.trim, -gap.trim)

    def test_never_move_an_unverified_shared_boundary_a_word_or_one_channel(self):
        for pair in (PLAIN, THINK):
            for fault in ("split", "word", "noise"):
                data = reading(pair)
                _, _, rows, signal, _ = data
                if fault == "split":
                    for r in rows:
                        r.update(group=1, boundary="tahmini")
                elif fault == "word":
                    rows[0]["_word_frames"] = [[10*MS, 995*MS]]
                else:
                    signal[SR-10*MS:SR+10*MS, 1] = .015
                self.assertFalse(mix(data), (pair, fault))

    def test_fading_final_vowel_does_not_move_when_spacing_independent_takes(self):
        script, lines, rows, audio, meta = reading(PLAIN, gap=100)
        rows[0]["end_frame"] = SR-5*MS
        rows[1]["start_frame"] = SR+50*MS
        meta["takes"][0]["end"] = SR-5*MS
        meta["takes"][1]["start"] = SR+50*MS
        audio[SR-50*MS:SR-5*MS] = .001
        out, clock, (gap,) = radio_rhythm.arrange(audio, rows, lines, meta, script=script)
        self.assertEqual((gap.left, gap.right), (SR-5*MS, SR+50*MS))
        self.assertEqual(clock["takes"][0]["end"], SR-5*MS)
        np.testing.assert_array_equal(out[:gap.left], audio[:gap.left])
        np.testing.assert_array_equal(out[gap.right-gap.trim:], audio[gap.right:])

    def test_no_extra_time_for_an_alarm_or_an_interruption(self):
        for cue in ("Aceleyle uyar.", "Sözünü kes.", "Hemen karşılık ver."):
            data = reading(PLAIN, direction=cue)
            self.assertFalse([g for g in mix(data) if g.response in ("word_space", "listening")])
