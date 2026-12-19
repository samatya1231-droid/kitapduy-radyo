"""Scene handovers and their place in the final listening copy."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from pilot_gemini import acting_guide, FINAL_ENDING
import radio_entry
import radio_quality
import radio_rhythm
from radio_score import SR
from radio_tone import resolve_space

MS = SR//1000


def recording(pause=420):
    rows, lines, takes, t = [], [], [], 0
    for name, mode, words, delay in (
        ("Nehir", "narration", "O gün tanığın ifadesini hatırlıyorum.", pause),
        ("Sorgu Yargıcı", "scene", "Kimi gördünüz?", 260),
        ("Tanık", "scene", "Bahçıvanı gördüm.", 520),
        ("Nehir", "narration", "Defteri kapadım.", 0),
    ):
        n = len(rows)+1
        start, end = t, t+3*SR
        rows.append(dict(line=n, group=n, scene=1, mode=mode, boundary="tek",
                         before="none", during="none", after="none", name=name,
                         ambience="room", space="wood_room", start_frame=start, end_frame=end,
                         start_ms=start//MS, end_ms=end//MS))
        lines.append(dict(speaker=chr(64+n), text=words, pause_ms=delay))
        takes.append(dict(start=start, end=end))
        t = end+delay*MS
    dry = np.zeros((t,2), np.float32)
    for take in takes:
        dry[take["start"]:take["end"]] = .12
    return dry, rows, lines, dict(takes=takes)


class SceneEntry(unittest.TestCase):
    def test_identity_guide_and_undisturbed_recordings(self):
        guide = acting_guide(3, "İki sahne kur.", 36, FINAL_ENDING)
        for part in ("göreviyle sezdir", "gizli kimliği açığa çıkarma", "aynı oyuncuyu"):
            self.assertIn(part, guide)
        dry, rows, lines, meta = recording()
        original = json.dumps(lines)
        out, timing, gaps = radio_rhythm.arrange(dry,rows,lines,meta)
        self.assertEqual(original,json.dumps(lines))
        self.assertEqual(rows[1]["scene_entry"],"hearing")
        self.assertEqual([resolve_space(r) for r in rows],["none","hearing_room","hearing_room","none"])
        self.assertEqual(timing["takes"][1]["start"],4080*MS)
        self.assertEqual(rows[1]["start_ms"],4080)
        np.testing.assert_array_equal(out[out[:,0]!=0], dry[dry[:,0]!=0])
        event, = [e for e in radio_rhythm.events(gaps,1350) if e["response"]=="hearing"]
        self.assertEqual((event["start_ms"],event["end_ms"],event["added_ms"]), (4350,5430,660))

    def test_keep_long_pauses_and_skip_nonempty_or_ambiguous_splices(self):
        dry,rows,lines,meta=recording(1250)
        self.assertEqual(list(radio_entry.plan(rows,lines,dry[:,0])),[])
        self.assertEqual(rows[1]["scene_entry"],"hearing")
        for opts in [dict(group=1),dict(name="Nehir"),dict(_overlap=True),dict(mode="inner"),
                     dict(before="knock"),dict(music_cue="sting_bridge"),{}]:
            dry,rows,lines,_=recording()
            rows[1].update(opts)
            if not opts:
                dry[3100*MS] = .05
            self.assertEqual(list(radio_entry.plan(rows,lines,dry[:,0])),[])
            self.assertNotIn("scene_entry",rows[1])

    def test_real_setting_takes_priority(self):
        _,rows,lines,_=recording()
        first = lines[1]["text"]
        for opts in [dict(name="Komiser"), dict(ambience="rain"), dict(space="telephone"),
                     dict(space="exterior_open"), dict(space="none")]:
            self.assertEqual(radio_entry.kind(dict(rows[1],**opts),lines[0]["text"],first),"memory")
        self.assertEqual(radio_entry.kind(rows[1],"Kapalı oturumda tanığın ifadesini hatırlıyorum.",first),"memory")
        self.assertIsNone(radio_entry.kind(rows[1],"Gece oldu.",first))
        self.assertEqual(radio_entry.kind(rows[1],"Doktor yanıma gelip sordu.",first),"speaker")
        self.assertEqual(radio_entry.kind(rows[1],"Mahkemede yargıç söze başladı.",first),"hearing")

    def test_dialogue_has_a_quiet_room_and_narrator_is_dry(self):
        dry,rows,lines,meta=recording()
        voice,_,_=radio_rhythm.arrange(dry,rows,lines,meta)
        lead = 1350*MS
        layer = np.zeros((lead+len(voice),2),np.float32)
        events=[]
        radio_entry.mix_rooms(layer,rows,lead,voice[:,0],events)
        event,=events
        self.assertEqual(event["cue"],"hearing_room")
        self.assertEqual(event["start_ms"],4350)
        self.assertLessEqual(event["end_ms"],rows[3]["start_ms"]+1350)
        np.testing.assert_array_equal(layer[:lead+3*SR],0.)
        np.testing.assert_array_equal(layer[lead+rows[3]["start_frame"]:],0.)
        entry=layer[lead+3*SR:lead+4080*MS]
        speech=layer[lead+4080*MS:lead+6*SR]
        self.assertGreater(np.std(speech),.001)
        self.assertGreater(np.std(entry),2*np.std(speech))
        self.assertLess(np.std(speech),.008)
        self.assertTrue(np.all(np.isfinite(layer)))
        with patch.object(radio_entry,"_murmur",side_effect=FileNotFoundError):
            radio_entry.mix_rooms(layer,rows,lead,voice[:,0],events)
        self.assertEqual(len(events),1)

    def test_control_uses_the_final_clock(self):
        dry,rows,lines,meta=recording()
        radio_rhythm.arrange(dry,rows,lines,meta)
        for row in rows:
            row.update(radio_start_ms=row["start_ms"]+1350,radio_end_ms=row["end_ms"]+1350)
        rows[0]["name"]="<Nehir>"
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"kontrol.html"
            radio_quality.page(path,rows,dict(comparisons=[],pronunciation=[]))
            page=path.read_text(encoding="utf8")
        self.assertIn("&lt;Nehir&gt; → Sorgu Yargıcı",page)
        self.assertIn('data-start="1350" data-end="8430"',page)
        self.assertNotIn(lines[0]["text"],page)
