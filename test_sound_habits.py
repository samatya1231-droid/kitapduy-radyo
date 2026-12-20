import unittest
from copy import deepcopy

import numpy as np

import pilot
import pilot_gemini
import radio_habits
import radio_quality
import radio_startle as sound
from radio_cast import bind_cast
from radio_rhythm import MS, SR
from radio_studio import score
from test_address import record
from test_knowledge import line, play
from test_radio_actions import setup
from test_startle import arrange


def dialogue(first="soğukkanlı", second="kolay irkilir", *, cue="knock", **overrides):
    lead = line("A", "Gelecek. Eminim bundan.", during=cue, sound_reaction="natural")
    answer = line("B", "Kim olabilir?", **overrides)
    script = play([lead, answer])
    script["reaction_style"] = sound.STYLE
    for key, trait in zip("AB", (first, second)):
        script["cast"][key]["speech"] = {"surprise": trait}
    sound.prepare(script)
    return script, lead, answer


def tracks(first="soğukkanlı", second="kolay irkilir", *, silence=300):
    script, lead, answer = dialogue(first, second)
    rows, _, voice = setup([lead["text"], answer["text"]], seconds=3, boundary="tek", space="wood_room")
    rows[0].update(name="Deniz", group=1, during="knock")
    rows[1].update(name="Can", group=2)
    voice[:] = .11
    voice[SR:SR+silence*MS] = 0.
    return script, rows, [lead, answer], np.column_stack((voice, voice))


class SoundHabits(unittest.TestCase):
    def test_schema_and_approved_traits_follow_the_role_not_the_slot(self):
        fields = pilot_gemini._SCRIPT_SCHEMA["properties"]["cast"]["properties"]["A"]["properties"]
        self.assertIn("surprise", fields["speech"]["properties"])
        self.assertIn("natural", pilot_gemini._LINE_FIELDS["sound_reaction"]["enum"])
        script, _, _ = dialogue()
        script["cast"]["A"]["aliases"] = ["Kaptan"]
        new, _, _ = dialogue()
        new["cast"]["A"]["name"] = "Can"
        new["cast"]["B"]["name"] = "Kaptan"
        for book in (script, new):
            for t in book["scenes"][0]["lines"]:
                role = book["cast"][t["speaker"]]
                t["direction"] = pilot_gemini.compose_direction(role["delivery"], t["direction"])
                t["character"] = role["name"]
        _, roster = bind_cast(script, None, "model")
        again, _ = bind_cast(new, roster, "model")
        sound.prepare(again)
        lead, reply = again["scenes"][0]["lines"]
        self.assertEqual(lead["character"], "Can")
        self.assertEqual(lead["sound_beat"]["manner"], "kolay irkilir")
        self.assertEqual(reply["character"], "Deniz")
        self.assertEqual(reply["sound_reply"]["manner"], "soğukkanlı")
        other, _ = bind_cast(new, None, "model")
        sound.prepare(other)
        self.assertEqual(other["scenes"][0]["lines"][0]["sound_beat"]["manner"], "soğukkanlı")

    def test_sparse_profiles_do_not_infer_personality_from_identity(self):
        role = {"name": "Holmes", "voice": "Charon", "archetype": "male_authority_baritone",
                "speech": {"pace": "ölçülü", "surprise": "uydurma"}}
        self.assertIsNone(radio_habits.surprise(role))
        self.assertIsNone(radio_habits.surprise({"profile": "Arkadaşı kadar soğukkanlı değil."}))
        self.assertIsNone(radio_habits.surprise({"profile": "soğukkanlı, kolay irkilir"}))
        self.assertEqual(radio_habits.surprise({"profile": "doktor, temkinli"}), "temkinli")
        self.assertEqual(radio_habits.surprise({"speech": {"fear": "kontrollü"}}), "soğukkanlı")
        self.assertEqual(radio_habits.surprise({"speech": {"fear": "telaşlı", "surprise": "temkinli"}}),
                         "temkinli")
        script, lead, reply = dialogue(None, None)
        self.assertNotIn("manner", lead["sound_beat"])
        self.assertNotIn("sound_reply", reply)
        self.assertIn("bir an dinle", sound.instruction(lead, script))

    def test_same_event_different_roles_same_lines_and_take_count(self):
        for cue in ("knock", "thunder", "glass_break"):
            script, lead, answer = dialogue(cue=cue)
            saved = deepcopy(script)
            sound.prepare(script)
            self.assertEqual(script, saved)
            self.assertEqual(lead["sound_beat"]["kind"], "listen")
            self.assertNotIn("sound_beat", answer)
            self.assertEqual(answer["sound_reply"]["cue"], cue)
            first, reply = record(script)
            self.assertIn("sakin ve net", first["direction"])
            self.assertIn("ürküntünün izi", reply["direction"])
            for original, take in ((lead, first), (answer, reply)):
                self.assertTrue(take["_expressive"])
                self.assertIn("Ses rengini koru", take["direction"])
                self.assertEqual(take["text"], original["text"])
                self.assertEqual(take["speaker"], original["speaker"])
            prior = deepcopy(script)
            prior["reaction_style"] = sound.LEGACY_STYLE
            for model in ("single", "gemini-3.8-flash-tts"):
                self.assertEqual(len(pilot.recording_scenes(prior, model)[0]["lines"]),
                                 len(pilot.recording_scenes(script, model)[0]["lines"]))

    def test_long_local_note_cannot_push_out_the_reaction(self):
        script, lead, _ = dialogue()
        lead["direction"] = "Sözü tart " * 13 + "bitir."
        take = record(script)[0]
        self.assertIn("sakin ve net", take["direction"])
        self.assertLessEqual(len(take["direction"]), 250)

    def test_specific_direction_and_silence_overrule_trait(self):
        script, lead, answer = dialogue("kolay irkilir", "soğukkanlı")
        lead["direction"] = "Sakin kal."
        sound.prepare(script)
        self.assertEqual(lead["sound_beat"]["kind"], "listen")
        lead["direction"] = "Düşün."
        lead["sound_reaction"] = "listen"
        sound.prepare(script)
        self.assertNotIn("manner", lead["sound_beat"])
        lead["sound_reaction"] = "none"
        sound.prepare(script)
        self.assertNotIn("sound_beat", lead)
        self.assertNotIn("sound_reply", answer)
        _, lead, _ = dialogue()
        lead["sound_reaction"] = "startle"
        script = play([lead])
        script["reaction_style"] = sound.STYLE
        script["cast"]["A"]["speech"] = {"surprise": "soğukkanlı"}
        sound.prepare(script)
        self.assertIn("irkil", sound.instruction(lead, script))

    def test_absent_or_unrelated_partner_does_not_respond(self):
        for changes in ({"action_frame": "reported"}, {"perspective": "inner"}, {"sound_reaction": "none"},
                        {"direction": "İçeri girip sor."}, {"direction": "Sesi duymadan yanıtla."},
                        {"movement": "behind_door"}, {"projection": {"kind": "far"}},
                        {"emotion": "anger"}, {"subtext": "fear"}, {"before": "paper"}):
            _, _, answer = dialogue(**changes)
            self.assertNotIn("sound_reply", answer)
        script, lead, answer = dialogue()
        script["scenes"][0]["lines"].append(line("A", "Bilmiyorum."))
        sound.prepare(script)
        self.assertNotIn("sound_reply", script["scenes"][0]["lines"][2])
        lead["pause_ms"] = 1200
        sound.prepare(script)
        self.assertNotIn("sound_reply", answer)
        lead["pause_ms"] = 200
        script["scenes"] = [{"lines": [lead]}, {"lines": [answer]}]
        sound.prepare(script)
        self.assertNotIn("sound_reply", answer)

    def test_ambiguous_crowd_and_alarm_maker(self):
        script, lead, answer = dialogue()
        script["cast"]["C"] = {"name": "Ada"}
        script["scenes"][0]["lines"].append(line("C", "Bilmiyorum."))
        sound.prepare(script)
        self.assertNotIn("sound_reply", answer)
        script["scenes"][0]["lines"] = [line("B", "Kapıya vurdum.", after="knock"), lead, answer]
        lead.pop("during")
        sound.prepare(script)
        self.assertNotIn("sound_reply", answer)

    def test_original_staging_is_unchanged_on_resume(self):
        script, lead, reply = dialogue()
        script["reaction_style"] = sound.LEGACY_STYLE
        lead["sound_reaction"] = "listen"
        sound.prepare(script)
        self.assertEqual(lead["sound_beat"], {"cue": "knock", "kind": "listen", "slot": "during"})
        self.assertNotIn("sound_reply", reply)
        self.assertIn("bir an dinle", sound.instruction(lead, script))


class SharedMix(unittest.TestCase):
    def test_one_knock_one_gap_two_listeners_and_one_audition(self):
        args = tracks()
        rows = args[1]
        base, _, gaps = arrange(*args)
        self.assertEqual(len(gaps), 1)
        _, offset, events = score(base, rows, "kapali", "prova", -9, voice_mono=base[:, 0])
        sound.stamp(rows, offset)
        self.assertEqual(sum(e.get("cue") == "knock" for e in events), 1)
        self.assertNotIn("_attention", rows[1])
        self.assertEqual(rows[1]["sound_reply"]["source_line"], rows[0]["line"])
        for r in rows:
            r.update(radio_start_ms=offset+r["start_ms"], radio_end_ms=offset+r["end_ms"])
        rows[1]["name"] = "Can<A"
        clips = list(radio_quality.startle_clips(rows, {}))
        self.assertEqual(len(clips), 1)
        self.assertIn("Can&lt;A", clips[0])
        self.assertIn("Sakin kalıyor", clips[0])
        self.assertIn("Ürkek başlangıç", clips[0])
        self.assertIn(f'data-end="{rows[1]["radio_end_ms"]}"', clips[0])

    def test_safe_pause_lengths_and_head_turn_recovery(self):
        durations, shifts = [], []
        for manner in radio_habits.SURPRISE:
            args = tracks(manner)
            base = arrange(*args)[0]
            self.assertTrue(np.array_equal(base[base != 0], args[3][args[3] != 0]))
            row = args[1][0]
            durations.append(row["reaction"]["pause_ms"])
            _, resume = row["_attention"]
            pan, _ = sound.turn(row, np.array([resume, resume+SR]), 0.)
            self.assertEqual(pan[1], 0.)
            shifts.append(abs(pan[0]))
        self.assertEqual(durations, [1010, 1150, 1410])
        self.assertLess(shifts[0], shifts[1])
        self.assertLess(shifts[1], shifts[2])

    def test_no_dangling_reaction_if_cue_edited_or_no_gap(self):
        for change in ("edited", "unsafe", "overlap", "late"):
            args = tracks(silence=110 if change == "unsafe" else 300)
            rows = args[1]
            if change == "edited":
                rows[0]["during"] = "glass_set"
            if change == "overlap":
                rows[1]["_overlap"] = True
            if change == "late":
                rows[1]["start_frame"] += SR
            arrange(*args)
            self.assertNotIn("sound_reply", rows[1])
            self.assertNotIn("_sound_reply", rows[1])

    def test_joint_take_needs_verified_words_inside_measured_pause(self):
        for marks, safe in ((None, False), ([[0, SR], [1300*MS, 2*SR], [2*SR, 3*SR]], True),
                            ([[-MS, SR], [1300*MS, 2*SR], [2*SR, 3*SR]], False),
                            ([[0, SR], [1300*MS, 2*SR]], False)):
            args = tracks()
            args[1][0].update(boundary="tahmini", _word_frames=marks)
            self.assertEqual(bool(arrange(*args)[2]), safe)

    def test_reply_changes_only_initial_emphasis(self):
        for manner in radio_habits.SURPRISE:
            row = {"sound_reply": {"manner": manner}}
            gain = sound.reply_gain(row, np.arange(SR))
            self.assertTrue(np.all(gain[SR//2+1000:] == 1))
            self.assertLess(np.max(abs(gain-1)), .11)
            if manner == "soğukkanlı":
                self.assertTrue(np.all(gain == 1))
