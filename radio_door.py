"""Briefly expose a known exterior bed at the actual sound of an opening door."""
from itertools import groupby
import wave

import numpy as np
import radio_soundscape

from radio_continuity import OPEN, CLOSE
from radio_motion import INDOORS
from radio_score import SR
from radio_space import DOOR_SIDE as SIDE

FIXED = OPEN | CLOSE | {"knock", "rattle", "handle_rattle", "lock_click", "latch"}
OUTSIDE = {"rain", "harbor", "station"}
EXTERIOR_DOORS = {"dis", "sokak", "giris", "bahce", "balkon", "apartman"}
INSIDE_DOORS = {"ic", "mutfak", "salon", "oda", "yatak odasi", "calisma odasi", "banyo", "koridor"}


def exterior(scenes, i, row):
    """Use an explicit ambience in an interior, or a single adjoining exterior at a cut."""
    if row.get("space") not in INDOORS:
        return None
    ambient = row.get("ambience")
    if "_interaction" in row:
        key = row.get("_door_id")
        if key in INSIDE_DOORS:
            return None
        outside = row["_interaction"]["outside"]
        if key in EXTERIOR_DOORS and outside and ambient == "room":
            return outside
    if ambient in OUTSIDE:
        return ambient
    if ambient != "room":
        return None
    options = set()
    for n, edge in ((i-1, 0), (i+1, -1)):
        if 0 <= n < len(scenes) and row is scenes[i][edge]:
            other = scenes[n][-1 if n < i else 0]
            if other.get("space") in ("exterior_open", "harbor_open") and other.get("ambience") in OUTSIDE:
                options.add(other["ambience"])
    return options.pop() if len(options) == 1 else None


def expose(mix, bed, rows, events, lead, render):
    """Envelope the original ducked bed, never feed the final mix through a filter."""
    if bed is None:
        return
    doors = {}
    for event in events:
        cue = event.get("cue") or event.get("after")
        if cue in OPEN or cue in CLOSE:
            contact = event.get("hinge_ms", event["start_ms"])
            doors.setdefault(event["line"], []).append((round(contact*SR/1000)-lead, cue))
    if not doors:
        return
    scenes = [list(group) for _, group in groupby(rows, key=lambda r: r["scene"])]
    for i, scene in enumerate(scenes):
        transitions = [(at, cue, row) for row in scene if row.get("action_frame") != "reported"
                       and row.get("mode") != "inner" and not row.get("_overlap")
                       for at, cue in doors.get(row["line"], ())]
        transitions.sort(key=lambda item: item[0])
        limit = len(bed) if i+1 == len(scenes) else min(len(bed), scenes[i+1][0]["start_frame"])
        for j, (at, cue, row) in enumerate(transitions):
            if cue not in OPEN:
                continue
            name = exterior(scenes, i, row)
            if not name:
                continue
            # An unmatched opening makes a brief swell. Never assume a permanently open door.
            nxt = transitions[j+1] if j+1 < len(transitions) else None
            close = (nxt[0] if nxt and nxt[1] in CLOSE and nxt[0]-at <= 12*SR
                     and nxt[2].get("_door_id") == row.get("_door_id") else None)
            start = max(0, at + round(.065*SR))
            stop = min(limit, close + round(.08*SR) if close is not None else start + 4*SR)
            if nxt and close is None:
                stop = min(stop, nxt[0])
            n = stop-start
            if n < SR//4:
                continue
            t = np.arange(n, dtype=np.float32)/SR
            up = np.clip(t / .42, 0, 1)
            down = np.clip((t[-1]-t) / (.18 if close is not None else 1.85), 0, 1)
            env = np.sin(np.minimum(up, down)*np.pi/2)**2
            if row["ambience"] == name or (row.get("_window_bed") and "_interaction" in row):
                layer = bed[start:stop] * .78
            elif name == "street":
                try:
                    crowd = radio_soundscape._crowd(True)
                    layer = np.concatenate(list(radio_soundscape.street_blocks(crowd, start, stop))) * .58
                except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
                    continue
            else:
                # One short excerpt from the same exterior sound used across the cut.
                layer = render([(name, n)]) * (.49 if row.get("_interaction", {}).get("outside") == name else .85)
            rms = np.sqrt(np.mean(layer**2))
            if rms < 1e-7:
                continue
            # Leave dialogue intelligible even for a particularly loud excerpt.
            if "_interaction" in row:
                # Let brightness through gradually as the leaf swings out.
                # Process only the extra exterior sound, never the dialogue.
                soft = np.convolve(layer, np.hanning(17)/8., mode="same")
                layer = soft + (layer-soft)*env
            layer *= env * min(1., .011/rms)
            mix[lead+start:lead+stop] += layer[:, None] * np.sqrt([1-SIDE, 1+SIDE])
            events.append(dict(line=row["line"], when="doorway", ambience=name,
                               start_ms=round((lead+start)*1000/SR), end_ms=round((lead+stop)*1000/SR),
                               closed=close is not None))
