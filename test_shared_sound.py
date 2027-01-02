"""One onstage sound, two different listeners, no duplicate impact."""
from copy import deepcopy
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import patch

import numpy as np

import pilot_gemini
import radio_alignment
import radio_identity
import radio_quality
import radio_shared_sound as shared
import radio_startle as sound
import scene_rehearsal as sr
from radio_rhythm import SR, MS
from radio_studio import score, timeline
from test_joint import dialogue
from test_knowledge import line
from test_sound_habits import tracks
from test_startle import arrange


def scene(first="soğukkanlı", second="kolay irkilir", cue="knock"):
    script, rows, lines, audio = tracks(first, second)
    script.update(attention_style=sound.ATTENTION_STYLE, refocus_style=sound.REFOCUS_STYLE,
                  sound_return_style=sound.RETURN_STYLE, shared_sound_style=sound.SHARED_STYLE,
                  sound_memory_style=sound.memory.STYLE)
    script["scenes"][0]["space"] = "wood_room"
    lines[0].update(during=cue, attention_after="Gelecek")
    rows[0].update(during=cue, _seat=-.17)
    rows[1]["_seat"] = .17
    audio[3*SR:] = .07*np.sin(np.arange(3*SR)[:, None]*.06)
    sound.prepare(script)
    return script, rows, lines, audio


def render(first="soğukkanlı", second="kolay irkilir"):
    args = scene(first, second)
    base, _, gaps = arrange(*args)
    rows = args[1]
    mixed, offset, events = score(base, rows, "kapali", "Gece", -6, voice_mono=base[:, 0])
    sound.stamp(rows, offset)
    return rows, events, gaps, mixed, base


class SharedHearing(TestCase):
    def test_one_take_one_cue_two_directions_and_unchanged_words(self):
        script, groups = sr.prepare("gece-misafiri")
        take, = groups[0]["lines"]
        turns = take["turns"]
        self.assertEqual(len(turns), 6)
        self.assertEqual([t.get("during") for t in turns].count("knock"), 1)
        with patch.object(pilot_gemini, "generate_content") as model, patch.object(pilot_gemini, "_pcm"):
            pilot_gemini.speak_dialogue(turns, pilot_gemini.VOICES)
        model.assert_called_once()
        parts = model.call_args.args[1]["contents"][0]["parts"]
        original = sr.SCENES["gece-misafiri"]()["scenes"][0]["lines"]
        self.assertEqual([t["text"] for t in original], [p["text"] for p in parts])
        styles = [p["speechMetadata"]["style"] for p in parts]
        self.assertIn("sakince dinle", styles[3])
        self.assertIn("Kaygın sürsün", styles[4])
        self.assertEqual([i for i, style in enumerate(styles) if "Az önce irkildin" in style], [4])
        self.assertTrue(all(radio_identity.protected(t) for t in turns[3:5]))
        self.assertLessEqual(max(map(len, styles)), 250)
        prior = deepcopy(script)
        sound.prepare(script)
        self.assertEqual(prior, script)

    def test_traits_travel_with_roles_and_only_one_catch_lands_inside_the_rest(self):
        for first, second, duration, breaths in (("soğukkanlı", "kolay irkilir", 1010, 1),
                                                 ("kolay irkilir", "soğukkanlı", 1410, 0),
                                                 ("temkinli", "kolay irkilir", 1150, 1),
                                                 ("soğukkanlı", "temkinli", 1010, 0),
                                                 ("kolay irkilir", "kolay irkilir", 1410, 0)):
            with self.subTest(first=first, second=second):
                rows, events, gaps, mixed, base = render(first, second)
                beat, reply = rows[0]["reaction"], rows[1]["sound_reply"]
                self.assertEqual((beat["manner"], reply["manner"]), (first, second))
                self.assertEqual([g.response for g in gaps], ["sound_pause"])
                self.assertEqual(beat["pause_ms"], duration)
                self.assertEqual(len(base), len(mixed))
                self.assertEqual([e.get("cue") for e in events].count("knock"), 1)
                self.assertNotIn("_attention", rows[1])
                air = [e for e in events if e.get("when") == "sound_listener"]
                self.assertEqual(len(air), breaths)
                if air:
                    e, = air
                    self.assertEqual(e["start_ms"], reply["catch_ms"])
                    self.assertEqual((e["actor"], e["source_line"], e["pan"]), ("Can", 1, .17))
                    self.assertLess(beat["sound_ms"]+100, e["start_ms"])
                    self.assertLess(e["end_ms"]+100, beat["resume_ms"])
                    for r in rows:
                        r.update(radio_start_ms=r["start_ms"], radio_end_ms=r["end_ms"])
                    detail, = radio_quality.startle_clips(rows, {})
                    self.assertIn("Kısa soluk", detail)
                    self.assertIn(sound.TRAITS[first], detail)

    def test_answer_does_not_trigger_another_effect_and_background_needs_confirmation(self):
        for cue in sound.BACKGROUND:
            script, rows, lines, _ = scene(cue=cue)
            script["scenes"][0]["ambience"] = "station"
            sound.prepare(script)
            self.assertNotIn("sound_reply", lines[1])
            lines[1]["sound_reaction"] = "natural"
            sound.prepare(script)
            self.assertEqual(lines[1]["sound_reply"]["cue"], cue)
            self.assertNotIn("sound_beat", lines[1])
            sound.mark(script, rows, lines)
            self.assertEqual(rows[1]["_sound_reply"]["alongside"], "soğukkanlı")

    def test_background_keeps_both_traits_but_obeys_deliberate_listening_and_legacy(self):
        for cue in sound.BACKGROUND:
            with self.subTest(cue=cue):
                script, _, lines, _ = scene("kolay irkilir", "soğukkanlı", cue)
                script["scenes"][0]["ambience"] = "station"
                lines[1]["sound_reaction"] = "natural"
                sound.prepare(script)
                self.assertEqual(lines[0]["sound_beat"]["kind"], "startle")
                self.assertEqual(lines[0]["sound_beat"]["manner"], "kolay irkilir")
                self.assertEqual(lines[1]["sound_reply"]["manner"], "soğukkanlı")
                self.assertIn("sakin cevap", sound.instruction(lines[1], script))
                lines[0]["sound_reaction"] = "listen"
                sound.prepare(script)
                self.assertEqual(lines[0]["sound_beat"]["kind"], "listen")
                lines[0]["sound_reaction"] = "natural"
                script.pop("shared_sound_style")
                sound.prepare(script)
                self.assertEqual(lines[0]["sound_beat"]["kind"], "listen")
                self.assertNotIn("sound_reply", lines[1])

    def test_no_reaction_for_absent_actors_or_conflicting_direction(self):
        for change in (dict(space="stone_corridor"), dict(sound_reaction="none"), dict(action_frame="reported"),
                       dict(movement="far"), dict(projection={"kind": "call"}), dict(listener_beat="catch"),
                       dict(perspective="inner"), dict(before="paper"), dict(direction="Sesi duymadan cevapla.")):
            with self.subTest(change=change):
                script, _, lines, _ = scene()
                lines[1].update(change)
                sound.prepare(script)
                self.assertNotIn("sound_reply", lines[1])
        script, _, lines, _ = scene()
        script["cast"]["C"] = {"name": "Ada"}
        script["scenes"][0]["lines"].append(line("C", "Ne oldu?"))
        sound.prepare(script)
        self.assertNotIn("sound_reply", lines[1])
        script, _, lines, _ = scene(second=None)
        self.assertNotIn("sound_reply", lines[1])

    def test_natural_air_prior_effect_and_repeated_sound_are_protected(self):
        for problem in ("real air", "other effect", "already heard", "uncertain", "missing", "no seat",
                        "moved", "overlap", "no impact", "stale source"):
            with self.subTest(problem=problem):
                args = scene()
                rows = args[1]
                base = arrange(*args)[0]
                start, stop = rows[0]["_attention"]
                events = [dict(when="during", cue="knock", start_ms=round(start/MS), line=1)]
                if problem == "real air":
                    base[start+150*MS:start+260*MS] = .006
                if problem == "other effect":
                    events.append(dict(when="during", cue="paper", start_ms=start//MS, end_ms=stop//MS))
                if problem == "already heard":
                    rows[1]["sound_reply"]["repeat"] = {"count": 2, "reading": "recognize"}
                if problem == "uncertain":
                    rows[1]["boundary"] = "tahmini"
                if problem == "no seat":
                    rows[1].pop("_seat")
                if problem == "moved":
                    rows[1]["motion"] = {"kind": "walk"}
                if problem == "overlap":
                    rows[0]["_overlap"] = True
                if problem == "no impact":
                    events.clear()
                if problem == "stale source":
                    rows[0]["during"] = "glass_break"
                bus = np.zeros_like(base)
                with (patch("radio_reply_mix._listener_sound", side_effect=OSError)
                      if problem == "missing" else nullcontext()):
                    shared.mix(bus, rows, base[:, 0], 0, events)
                self.assertNotIn("catch_ms", rows[1]["sound_reply"])
                self.assertFalse(np.any(bus))

    def test_shared_turn_must_be_verified_before_emphasis_and_only_affects_first_word(self):
        args = scene()
        rows = args[1]
        arrange(*args)
        r = rows[1]
        r.update(group=1, boundary="tahmini", words=2, _word_frames=[[200*MS, SR], [SR, 2*SR]])
        self.assertFalse(shared.clear_turn(rows, 1))
        r["_dialogue_pause"] = True
        self.assertTrue(shared.clear_turn(rows, 1))
        gain = sound.reply_gain(r, np.arange(3*SR))
        self.assertEqual(gain[0], 1.)
        self.assertGreater(gain[200*MS], 1.)
        self.assertTrue(np.all(gain[SR:] == 1.))
        r["_word_frames"].pop()
        self.assertFalse(shared.clear_turn(rows, 1))

    def test_old_scripts_keep_existing_answers_and_no_new_mix(self):
        args = scene()
        script, rows, lines, _ = args
        script.pop("shared_sound_style")
        sound.prepare(script)
        self.assertNotIn("alongside", lines[1]["sound_reply"])
        self.assertIn("ürküntünün izi", sound.instruction(lines[1], script))
        base = arrange(*args)[0]
        _, _, events = score(base, rows, "kapali", "Gece", -6, voice_mono=base[:, 0])
        self.assertFalse(any(e.get("when") == "sound_listener" for e in events))

    def test_joint_recording_still_works_after_the_studio_consumes_the_word_marks(self):
        script, _, lines, _ = scene()
        dry, _, _ = dialogue((3000,), ((1000, 1300), (2800, 3200)), 5000)
        marks = [(110, 1000), (1300, 1990), (1990, 2790), (3200, 3780), (3780, 4880)]
        meta = dict(sample_rate=SR, takes=[dict(count=2, start=0, end=len(dry), bounds=[], scene=1,
                    word_frames=[[a*MS, b*MS] for a,b in marks])])
        rows = timeline(script, meta, dry)
        sound.mark(script, rows, lines)
        from radio_rhythm import arrange as arrange_track
        base, _, gaps = arrange_track(np.column_stack((dry, dry)), rows, lines, meta, script=script)
        self.assertEqual([g.response for g in gaps], ["sound_pause"])
        mono = base.mean(axis=1)
        radio_alignment.prepare(rows, lines, mono)
        for row, seat in zip(rows, (-.17, .17)):
            row["_seat"] = seat
            self.assertNotIn("_word_frames", row)
        self.assertTrue(all(shared.clear_turn(rows, i) for i in range(2)))
        self.assertGreater(shared.first_word(rows[1]), 0)
        _, _, events = score(base, rows, "kapali", "Gece", -6, voice_mono=mono)
        self.assertEqual(sum(e.get("when") == "sound_listener" for e in events), 1)
