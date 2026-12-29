import unittest
from unittest.mock import patch

import numpy as np

import radio_reply_mix as reply
import radio_rhythm
from radio_studio import SR, find_speech_valleys


def audition(kind, *, update=None, interrupt=False, busy=False, pause=False):
    rows, lines = [], []
    dry = np.zeros(9*SR, np.float32)
    for i in range(4):
        a = round(i*2.25*SR)
        rows.append(dict(scene=1, line=i+1, name=("Can", "Ela")[i%2], mode="scene", group=i,
                         start_frame=a, end_frame=a+2*SR, boundary="tek", before="none", after="none",
                         space="wood_room", _seat=(-.2,.2)[i%2]))
        lines.append(dict(listener_beat=kind if i%2 else None))
        dry[a+SR//5:a+9*SR//5] = .085*np.sin(np.arange(8*SR//5)*.20)
    if pause:
        dry[SR//2:SR] = 0
    if update:
        rows[1].update(update)
    if interrupt:
        dry[round(1.8*SR):round(2.5*SR)] = .035
    base = np.column_stack([dry, dry])
    original = base.copy()
    reply.listeners(rows, lines, base, dry, radio_rhythm.shared_quiet, find_speech_valleys)
    np.testing.assert_array_equal(original, base)
    events = [dict(start_ms=0,end_ms=3000,when="during")] if busy else []
    mix = np.zeros_like(base)
    reply.mix_listeners(mix, rows, 0, events)
    assert not np.any(mix[dry != 0])
    return [e for e in events if e.get("listener_beat")], mix


class ListenerBeat(unittest.TestCase):
    def test_only_the_listener_in_a_clean_gap_and_only_once(self):
        for kind in ("shift", "breath", "catch", "withhold"):
            events, mix = audition(kind)
            e, = events
            self.assertEqual((e["actor"], e["line"], e["listener_beat"]), ("Ela", 2, kind))
            self.assertLess(1800, e["start_ms"])
            self.assertLess(e["end_ms"], 2450)
            self.assertTrue(0 < mix[:,0].std() < mix[:,1].std())
            self.assertLess(abs(mix).max(), .035)

    def test_interrupted_thought_can_be_heard_before_partner_finishes(self):
        event, = audition("withhold", pause=True)[0]
        self.assertLess(event["end_ms"], 1000)

    def test_silence_on_top_of_speech_effects_previous_breaths_and_unsafe_turns(self):
        for change in (dict(space="telephone"),dict(_overlap=True),dict(action_frame="reported"),
                       dict(listening=dict(intake="light")),dict(motion={"kind":"left"}),
                       dict(reply_alignment="uncertain"),dict(physical_beat=True)):
            self.assertFalse(any(e["line"] == 2 for e in audition("catch",update=change)[0]))
        self.assertFalse(any(e["line"] == 2 for e in audition("breath", interrupt=True)[0]))
        self.assertFalse(audition("shift", busy=True)[0])
        self.assertFalse(audition("unknown")[0])
        with patch.object(reply, "_listener_sound", side_effect=OSError):
            self.assertFalse(audition("shift")[0])
