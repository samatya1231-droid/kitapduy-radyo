"""Studio continuity and measured indoor returns. No synthesis or network."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import radio_context
import radio_distance as distance
import radio_quality
import radio_soundscape
import radio_space
import radio_tone
from radio_studio import find_speech_valleys, SR
from test_knowledge import line, play
from test_radio_actions import setup
from test_shared_room import conversation


def narration(text, slot="A", **fields):
    return line(slot, text, perspective="narration", **fields)


def production(*scenes):
    s = play(*scenes)
    s.update(distance_style=distance.STYLE, room_tracking_style=distance.TRACKING_STYLE,
             spatial_style=distance.SPATIAL_STYLE, environment_style=radio_soundscape.ENVIRONMENT_STYLE)
    for sc in s["scenes"]:
        sc.update(space="stone_corridor")
    return s


def stage(s, manual=None):
    distance.prepare(s)
    before = deepcopy(s)
    lines = [t for sc in s["scenes"] for t in sc["lines"]]
    rows, _, mono = setup([t["text"] for t in lines], seconds=1, boundary="tek", measure=None, words=4)
    i = 0
    for scene, sc in enumerate(s["scenes"], 1):
        for t in sc["lines"]:
            rows[i].update(scene=scene, space=sc["space"], group=i, name=t["character"],
                           mode=t["perspective"], radio_start_ms=i*1000, radio_end_ms=i*1000+900)
            i += 1
    radio_context.apply(s, rows, manual)
    distance.stage(s, rows, mono, find_speech_valleys, distance.links(s))
    assert s == before
    return rows


class RoomTracking(unittest.TestCase):
    def test_completed_plural_arrival_once_in_long_first_person_paragraph(self):
        s = production([narration("Kapıyı kapattı. Koridorun sonunda döndük. Geniş bir odaya girdik. Masayı gördüm."),
                        line("B", "Dur."), line("A", "Ev bomboş.", movement="enter_room"),
                        line("B", "Peki."), line("A", "Bak.")])
        n, *speech = stage(s)
        self.assertEqual({e["actor"] for e in n["stage_notes"]}, {"Deniz", "Can"})
        for row in speech:
            self.assertEqual(row["room_position"], dict(position="inside", place="oda", space="wood_room"))
            self.assertNotIn("motion", row)
        self.assertEqual(speech[1]["stage_notes"][0]["kind"], "already_inside")
        self.assertNotIn("projection", s["scenes"][0]["lines"][2])

    def test_different_rooms_and_return_only_move_the_named_actor(self):
        s = production([narration("Can ve Deniz salona girdiler.", "N"),
                        narration("Can koridora çıktı.", "N"), line("A", "Neredesin?"),
                        line("B", "Buradayım."), line("A", "Gel."), line("B", "Peki."),
                        narration("Can salona döndü.", "N"), line("B", "Geldim.")])
        rows = stage(s)
        for i in (3, 5):
            self.assertEqual(rows[i]["room_position"]["place"], "koridor")
            self.assertEqual(rows[i]["room_position"]["space"], "stone_corridor")
            self.assertEqual(rows[i]["motion"]["kind"], "next_room")
            self.assertEqual(rows[i]["motion"]["adjoining_space"], "stone_corridor")
        for i in (2, 4, 7):
            self.assertEqual(rows[i]["room_position"]["place"], "salon")
            self.assertNotIn("motion", rows[i])
        self.assertEqual(rows[2]["projection"]["kind"], "call")

    def test_named_companion_alias_and_individual_exit_among_three_people(self):
        s = production([narration("Usta ile odaya girdik. Koridora çıktım."),
                        line("B", "Bak."), line("C", "Bekle."), line("A", "Geliyorum.")])
        s["cast"]["B"]["aliases"] = ["Usta"]
        n, can, ada, deniz = stage(s)
        self.assertEqual([item["actor"] for item in n["stage_notes"]], ["Deniz", "Can", "Deniz"])
        self.assertNotIn("motion", can)
        self.assertNotIn("motion", ada)
        self.assertEqual(deniz["room_position"]["place"], "koridor")

    def test_do_not_guess_from_report_dialogue_or_an_unknown_group(self):
        for t in [narration("Odaya girdik."), narration("Dün Can koridora çıktı."),
                  narration("Can koridora çıktı mı?"), narration("Can koridora çıkmadı."),
                  narration("Can koridora çıktı.", action_frame="reported"),
                  narration("“Can koridora çıktı.”"), narration("Belki Can koridora çıktı."),
                  narration("Yabancı koridora çıktı."), line("A", "Can koridora çıktı.")]:
            with self.subTest(t=t):
                rows = stage(production([t, line("A", "Dur."), line("B", "Bak."), line("C", "Ne?")]))
                self.assertFalse(any(r.get("stage_notes") or r.get("motion") for r in rows))

    def test_linked_scene_preserves_positions_but_time_and_space_cuts_do_not(self):
        first = [line("A", "Bir dakika."), narration("Can odadan çıktı.", "N"), line("B", "Efendim?")]
        for link, cut in [(True, False), (False, False), (True, True)]:
            s = production(first, [line("A", "Can?"), *([narration("Ertesi gün uyandım.")] if cut else []),
                                   line("B", "Dinliyorum.")])
            s["scenes"][1]["continues"] = link
            r = stage(s)[-1]
            self.assertEqual(r["room_position"]["position"], "next_room" if link and not cut else "inside")

    def test_manual_move_wins_and_old_takes_are_unchanged(self):
        s = production([narration("Odaya girdik."), line("A", "Gel."), line("B", "Peki.", movement="enter_room")])
        rows = stage(s, {"episodes": {"1": {"events": [{"scene": 1, "line": 3, "movement": "enter_room"}]}}})
        self.assertEqual(rows[-1]["motion"]["kind"], "enter_room")
        del s["room_tracking_style"]
        rows = stage(s)
        self.assertEqual(rows[-1]["motion"]["kind"], "enter_room")
        self.assertFalse(any(r.get("room_position") or r.get("_limit_room") for r in rows))

    def test_narration_only_bridge_before_two_voices(self):
        s = production([narration("İkimiz de salona girdik.")],
                       [line("B", "Gel."), line("A", "İşte burası.", movement="enter_room")])
        s["scenes"][1]["continues"] = True
        rows = stage(s)
        self.assertEqual(rows[-1]["room_position"]["place"], "salon")
        self.assertNotIn("motion", rows[-1])


class RoomReturnTests(unittest.TestCase):
    def test_studio_files_include_rooms_and_measured_returns_without_network(self):
        import pilot_mix
        import radio_studio
        from test_radio_mix import tone

        s = production([narration("Geniş bir odaya girdik."), line("B", "Dur."),
                        line("A", "Ev bomboş.", movement="enter_room")])
        s.update(title="Oda denemesi", theme="dram")
        distance.prepare(s)
        with TemporaryDirectory() as tmp, patch("socket.create_connection", side_effect=AssertionError("network")):
            folder = Path(tmp)
            for i in range(1, 4):
                tone(folder / f"01-{i:02}.pcm", .12, 2, 175+i*15)
            radio_studio.write(folder / "senaryo.json", s)
            pilot_mix.render(s["scenes"], folder, folder)
            report = radio_studio.render_studio(folder)
            rows = json.loads((folder / "zamanlama.json").read_text(encoding="utf8"))["lines"]
            self.assertEqual(report["room_returns"]["checked"], 2)
            self.assertNotIn("room_return", rows[0])
            self.assertEqual(rows[-1]["room_position"]["place"], "oda")
            self.assertTrue(all(row["room_return"]["relative_db"] <= -18 for row in rows[1:]))
            self.assertIn("Oda ve yankı", (folder / "ses-kontrol.html").read_text(encoding="utf8"))

    def test_short_soft_phrase_does_not_borrow_the_next_phrase_or_gate_the_decay(self):
        n = round(.24*SR)
        direct = np.repeat([.03, .0, .80], n*2).reshape(-1, 2)
        wet = np.full((4*n, 2), .04)
        info = radio_space.limit_voice_return(wet, direct)
        self.assertTrue(info["limited"])
        self.assertLessEqual(info["relative_db"], -18.)
        self.assertLessEqual(np.max(wet[:n]), .03*10**(-18/20))
        self.assertGreater(wet[n+1, 0], 0.)
        self.assertLess(np.max(abs(np.diff(wet[:, 0]))), 1.e-4)

    def test_silence_and_already_subtle_reflections(self):
        for level in (0., .1):
            dry = np.full((SR, 2), level)
            wet = np.full_like(dry, .001)
            info = radio_space.limit_voice_return(wet, dry)
            self.assertEqual(info["limited"], level == 0.)
            self.assertTrue(np.all(wet == (.001 if level else 0.)))
            json.dumps(info, allow_nan=False)

    def test_real_mixer_caps_all_taps_and_both_rooms_combined(self):
        stereo, rows = conversation(space="wood_room")
        rows[0].update(_limit_room=True, motion=dict(kind="enter_room", spatial=True, start=0, end=SR,
                       origin=(-.32, .9, .46), target=(-.075, .02, 0.), adjoining_space="stone_corridor"))
        mixed, dry = stereo.copy(), stereo.copy()
        with patch.object(radio_space, "reflect", wraps=radio_space.reflect) as reflect:
            radio_tone.direct(mixed, rows, {}, dry=True)
        self.assertEqual([c.args[3] for c in reflect.call_args_list[:2]], ["wood_room", "stone_corridor"])
        with patch.object(radio_space, "reflect"), patch.object(radio_tone, "SPACE_TAPS",
                                                              {"wood_room": (), "stone_corridor": ()}):
            radio_tone.direct(dry, deepcopy(rows), {}, dry=True)
        info = rows[0]["room_return"]
        self.assertTrue(info["limited"])
        self.assertNotIn("room_return", rows[1])
        ratio = np.linalg.norm(mixed[:SR]-dry[:SR])/np.linalg.norm(dry[:SR])
        self.assertGreater(ratio, .005)
        self.assertLessEqual(ratio, 10**(-18/20)+1e-5)
        self.assertEqual(np.argmax(abs(np.fft.rfft(mixed[:SR].mean(axis=1)))), 165)

    def test_review_uses_final_clock_and_escapes_names(self):
        row = dict(line=2, scene=1, name="A<B", room_return={"limited": True},
                   room_position={"place": "salon"}, radio_start_ms=2900, radio_end_ms=5600)
        clip, = radio_quality.room_clips([row, row])
        self.assertIn("A&lt;B · salon", clip)
        self.assertIn('data-start="2680" data-end="6050"', clip)
