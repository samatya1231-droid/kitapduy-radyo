"""Support follows a heard flinch, never the sound effect alone."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot_gemini
import radio_context
import radio_quality
import radio_reassure as support
import radio_startle
import radio_studio as studio
import radio_tone
import scene_rehearsal as sr
from radio_rhythm import SR, MS
from test_joint import dialogue


def rehearsal(immediate=False, manner="soğukkanlı"):
    def story():
        base = sr._night_guest()
        cast, lines = base["cast"], base["scenes"][0]["lines"]
        if immediate:
            cast["A"]["speech"]["surprise"] = manner
            cast["B"]["speech"]["surprise"] = "kolay irkilir"
            lines[4].update(text="Ben buradayım. İstersen birlikte bakalım.", direction="Kardeşine güven ver.")
            lines[4].pop("emotion")
            lines[2].pop("emotion")
            lines[2].pop("emotion_hold")
        else:
            cast["B"]["speech"]["surprise"] = manner
        return base

    with patch.dict(sr.SCENES, {"test": story}):
        return sr.prepare("test")


def staged(script, *, pause_ms=340, prepare_dry=None, include_gaps=False):
    lines = script["scenes"][0]["lines"]
    marks, rests, ms = [], [], 100
    for i, line in enumerate(lines):
        for word in line["text"].split():
            duration = 100+len(word)*35
            marks.append([ms*MS, (ms+duration)*MS])
            ms += duration
            if word == "otur.":
                rests.append((ms, ms+360))
                ms += 360
        if i < len(lines)-1:
            rests.append((ms, ms+pause_ms))
            ms += pause_ms
    dry, _, _ = dialogue((), rests, ms+120)
    if prepare_dry:
        prepare_dry(dry, rests)
    meta = {"sample_rate": SR, "takes": [dict(count=len(lines), scene=1, start=0, end=len(dry),
                                              bounds=[], word_frames=marks)]}
    rows = studio.timeline(script, meta, dry)
    radio_context.apply(script, rows, None)
    radio_startle.mark(script, rows, lines)
    base, rows, _, gaps, voice, _, _ = studio._stage_dialogue(
        np.column_stack((dry, dry)), rows, lines, meta, script, {}, "kapali")
    support.confirm(script, rows, lines)
    return (base, rows, voice, gaps) if include_gaps else (base, rows, voice)


class HeardFlinch(TestCase):
    def test_only_supporting_actor_gets_direction_on_one_take(self):
        for immediate, index, back in ((False, 5, 2), (True, 4, 1)):
            with self.subTest(immediate=immediate):
                script, groups = rehearsal(immediate)
                lines = script["scenes"][0]["lines"]
                take, = groups[0]["lines"]
                turns = take["turns"]
                with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
                    pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
                model.assert_called_once()
                parts = model.call_args.args[1]["contents"][0]["parts"]
                self.assertEqual([t["text"] for t in lines], [p["text"] for p in parts])
                styles = [p["speechMetadata"]["style"] for p in parts]
                self.assertEqual([i for i, style in enumerate(styles) if support.CUES["steady"] in style], [index])
                self.assertIn("Ses rengini koru", styles[index])
                self.assertLessEqual(max(map(len, styles)), 250)
                self.assertEqual([t["sound_support"] for t in lines if "sound_support" in t],
                                 [dict(back=back, tone="steady", cue="knock")])
                turns[index]["direction"] = "Doğal söyle."
                support.freeze(script, groups)
                self.assertFalse(any("sound_support" in line for line in lines))

    def test_role_and_address_change_the_delivery(self):
        script, groups = rehearsal(manner="temkinli")
        self.assertEqual(script["scenes"][0]["lines"][-1]["sound_support"]["tone"], "careful")
        script, groups = rehearsal()
        lines = script["scenes"][0]["lines"]
        turns = groups[0]["lines"][0]["turns"][:-1]
        lines[-1].update(direction="Ablana dön.", text="Tamam, ben bakarım.")
        for form, expected in (("resmi", None), ("samimi", "warm"), ("şefkatli", "warm"), ("mesafeli", None)):
            script["cast"]["B"]["speech"]["address"] = [{"name": "Elif", "form": form}]
            note = support.choose(script, lines, turns, {"A", "B"}, "wood_room")
            self.assertEqual((note or {}).get("tone"), expected, form)
            with patch.dict(lines[-1], {"text": "Tamam, bir daha konuşma."}):
                self.assertIsNone(support.choose(script, lines, turns, {"A", "B"}, "wood_room"))
        lines[-1]["direction"] = "Ablana güven ver."
        self.assertIsNone(support.choose(script, lines, turns, {"A", "B"}, "wood_room"))

    def test_no_invented_comfort_or_conflicting_intentions(self):
        script, groups = rehearsal()
        original = script["scenes"][0]["lines"]
        turns = groups[0]["lines"][0]["turns"][:-1]

        def choose(lines, members="AB", room="wood_room"):
            return support.choose(script, lines, turns, set(members), room)

        self.assertIsNotNone(choose(original))
        for i, change in ((3, dict(action_frame="reported")), (3, dict(during="thunder")),
                          (4, dict(emotion="anger")), (4, dict(direction="Kaygını gizle.")),
                          (4, dict(pause_ms=1200)), (4, dict(space="street")), (4, dict(trust="broken")),
                          (5, dict(hurt=True)), (5, dict(rapport={"stage": "reserved"})),
                          (5, dict(text="Çabuk, saklan.")), (5, dict(emotion="urgency")),
                          (5, dict(notices="miss")), (5, dict(direction="Sertçe konuş. Güven ver.")),
                          (5, dict(before="knock")), (5, dict(perspective="inner")),
                          (5, dict(direction="Ablana dön.")), (5, dict(sound_reaction="none"))):
            lines = deepcopy(original)
            lines[i].update(change)
            self.assertIsNone(choose(lines), change)
        self.assertIsNone(choose(original, members="ABC"))
        self.assertIsNone(choose(original, room="telephone"))
        for i, field in ((3, "sound_beat"), (4, "sound_reply")):
            lines = deepcopy(original)
            lines[i][field]["repeat"] = {"back": 3}
            self.assertIsNone(choose(lines))
        with patch.dict(turns[4], {"direction": "Doğal söyle."}):
            self.assertIsNone(choose(original))
        turns[3].pop("_sound_return")
        self.assertIsNone(choose(original))

    def test_legacy_script_stays_untouched(self):
        script, groups = rehearsal()
        script.pop("reassure_style")
        lines = script["scenes"][0]["lines"]
        lines[-1].pop("sound_support")
        self.assertIsNone(support.choose(script, lines, groups[0]["lines"][0]["turns"][:-1],
                                         {"A", "B"}, "wood_room"))
        support.freeze(script, groups)
        self.assertNotIn("sound_support", lines[-1])

    def test_studio_confirms_source_and_review_covers_the_answer(self):
        for immediate, index in ((False, 5), (True, 4)):
            script, _ = rehearsal(immediate)
            base, rows, voice = staged(script)
            self.assertEqual([r.get("sound_support") for r in rows if r.get("sound_support")],
                             [dict(source_line=4, cue="knock", back=index-3, tone="steady")])
            radio_tone.direct(base, rows, {}, dry=True)
            _, offset, events = studio.score(base, rows, "kapali", "Gece", -6, voice_mono=voice)
            radio_startle.stamp(rows, offset)
            self.assertEqual(sum(e.get("cue") == "knock" for e in events), 1)
            self.assertEqual([e.get("actor") for e in events if e.get("when") == "sound_listener"],
                             [] if immediate else ["Elif"])
            for row in rows:
                row.update(radio_start_ms=row["start_ms"], radio_end_ms=row["end_ms"])
            detail, = radio_quality.startle_clips(rows, {})
            self.assertIn("Sakinleştiriyor", detail)
            self.assertEqual(detail.count("Elif"), 1)

    def test_edit_invalidates_stale_support(self):
        script, _ = rehearsal()
        _, original, _ = staged(script)
        for i, change in ((3, dict(during="none")), (4, dict(sound_reply={})), (4, dict(_overlap=True)),
                          (5, dict(scene=2)), (5, dict(space="street")), (5, dict(name="Elif")),
                          (5, dict(start_frame=original[4]["end_frame"]+SR)), (5, dict(_clock=[], _word_frames=[]))):
            rows = deepcopy(original)
            rows[i].update(change)
            support.confirm(script, rows, script["scenes"][0]["lines"])
            self.assertNotIn("sound_support", rows[-1], change)

    def test_only_opening_accent_is_softened(self):
        voice = np.ones(SR, dtype=float)*.1
        frames = np.arange(len(voice))
        for tone, depth in (("warm", .95), ("steady", .72), ("careful", .55)):
            row = dict(sound_support=dict(tone=tone), _word_frames=[[100*MS, 350*MS]])
            gain = support.gain(row, frames, voice)
            self.assertAlmostEqual(20*np.log10(gain[100*MS]), -depth)
            self.assertEqual(gain[0], 1.)
            self.assertTrue(np.all(np.diff(gain[100*MS:]) >= 0))
            self.assertTrue(np.all(gain[650*MS:] == 1))
            self.assertEqual(support.gain(row, frames[:200*MS], voice[:200*MS]), 1.)
        self.assertEqual(support.gain(dict(), frames, voice*0), 1.)
