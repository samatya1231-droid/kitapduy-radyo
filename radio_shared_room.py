"""A common listening position for a conversation assembled from separate takes."""
from functools import lru_cache
from itertools import pairwise

import numpy as np

import radio_space
from radio_score import SR

MS = SR//1000
_FRAME = 80*MS
_WINDOW = np.hanning(_FRAME)
# Neutral distance from the room microphone, on the same scale as radio_motion.
_DISTANCE = {"small_cabin": .09, "wood_room": .15, "hearing_room": .17, "stone_corridor": .12}
_SEPARATED = {"behind_door", "next_room", "enter_room", "leave_room"}


def position(rows, resolve_space):
    """Give static scene voices a common listening distance, including shared takes."""
    for i, row in enumerate(rows):
        row.pop("location_mic", None)
        space = resolve_space(row)
        if row.get("boundary") == "tahmini" and not row.get("_word_frames"):
            # Avoid bouncing the voice between seats on a text-length guess.
            if ((i and rows[i-1]["group"] == row["group"] and not row.get("_dialogue_pause"))
                    or (i+1 < len(rows) and rows[i+1]["group"] == row["group"]
                        and not rows[i+1].get("_dialogue_pause"))):
                continue
        if (space not in (*_DISTANCE, "exterior_open", "harbor_open")
                or row.get("mode") != "scene" or row.get("_overlap") or row.get("motion")
                or row.get("_directed_motion") or row.get("_attention") or row.get("_projected")
                or row.get("projection") or row.get("action_frame") == "reported"
                or row.get("reply_alignment") == "uncertain" or "_seat" not in row):
            continue
        # No invented walk or change of distance mid-line. The seat belongs
        # to the actor and follows the existing room and continuity plan.
        row["location_mic"] = {"space": space, "depth": _DISTANCE.get(space, .22)}


@lru_cache(maxsize=len(radio_space.ROOMS))
def _power_response(space):
    """Average the stereo room response into the analysis bands once per room."""
    ir = radio_space.response(space)
    n = _FRAME*((ir.shape[1]+_FRAME-1)//_FRAME)
    power = np.mean(abs(np.fft.rfft(ir, n=n, axis=1))**2, axis=0)
    # Integrate, rather than sample, the narrow resonances between FFT bins.
    bins = np.rint(np.arange(len(power))*_FRAME/n).astype(int)
    return np.bincount(bins, weights=power)/np.bincount(bins)


def _scale(stereo, group, space):
    """Use each actor's share of the room energy, without matching voices to one another."""
    transfer = _power_response(space)
    actors = {}
    for row in group:
        a, b = row["start_frame"], row["end_frame"]
        if b-a < 3*_FRAME:
            continue
        # At most 16 short windows per take, independent of the length of the book.
        starts = np.linspace(a, b-_FRAME, min(16, (b-a)//_FRAME), dtype=int)
        samples = np.asarray([stereo[i:i+_FRAME].mean(axis=1) for i in starts])
        speech = samples[np.mean(samples**2, axis=1) > .012**2]
        if len(speech) < 2:
            continue
        power = np.sum(abs(np.fft.rfft(speech*_WINDOW))**2, axis=0)
        power[:8] = 0  # No rumble in the dialogue send.
        if np.sum(power) > 1.e-8:
            actors.setdefault(row["name"], []).append(float(np.average(transfer, weights=power)))
    if len(actors) < 2:
        return None
    shared = np.mean([np.median(v) for v in actors.values()])
    return round(float(1/np.sqrt(max(1., shared))), 5)


def _eligible(row, room):
    motion = row.get("motion") or {}
    return (row["mode"] == "scene" and room in _DISTANCE
            and row.get("boundary") in ("tek", "ayrı")
            and not row.get("_overlap") and not row.get("_intentional")
            and motion.get("kind") not in _SEPARATED and not motion.get("from_room")
            and (row.get("projection") or {}).get("kind") != "room")


def _connected(left, right, continuous):
    return ((left["scene"] == right["scene"]
             or (left["scene"]+1 == right["scene"] and right["scene"] in continuous))
            and left.get("ambience") == right.get("ambience")
            and left.get("ambient_state") == right.get("ambient_state")
            and 0 <= right["start_frame"]-left["end_frame"] <= 950*MS)


def plan(stereo, rows, resolve_space, continuous=()):
    """Never let another location, an uncertain boundary or a voice-over set the room."""
    def finish():
        if not any(l["name"] != r["name"] and l["group"] != r["group"] for l, r in pairwise(group)):
            return 0
        scale = _scale(stereo, group, room)
        if scale is None:
            return 0
        for row in group:
            row["shared_room"] = {"first_line": group[0]["line"], "space": room, "return_scale": scale}
        return 1

    group, room, count = [], None, 0
    for row in rows:
        row.pop("shared_room", None)
        current = resolve_space(row)
        eligible = _eligible(row, current)
        if group and (not eligible or current != room or not _connected(group[-1], row, continuous)):
            count += finish()
            group = []
        if eligible:
            room = current
            group.append(row)
    return count+finish()


def microphone(row, depth):
    """Seat everyone around one mic. Ease out at either explicit distance extreme."""
    info = row["shared_room"]
    if (row.get("motion") or {}).get("kind") in ("near", "far") or row.get("_directed_motion"):
        return depth
    weight = np.clip(1. + np.minimum(depth, 0.)/.27 - np.maximum(depth, 0.)/.8, 0., 1.)
    return depth + _DISTANCE[info["space"]]*weight


def bridge(active, target, rows, hop):
    """Hold the room under short handoffs. Never fill an intentional dramatic rest."""
    for left, right in pairwise(rows):
        info = right.get("shared_room")
        onsite = (right.get("location_mic") and left.get("location_mic")
                  and left["scene"] == right["scene"]
                  and left["location_mic"]["space"] == right["location_mic"]["space"])
        if onsite and not info:
            info = right["location_mic"]
        if ((not onsite and (not info or (left.get("shared_room") or {}).get("first_line") != info["first_line"]
                             or left["group"] == right["group"])) or left["name"] == right["name"]
                or left.get("after", "none") != "none" or right.get("before", "none") != "none"
                or any(r.get("_holds") or r.get("reaction") or r.get("rest")
                       or r.get("music_cue", "none") != "none" for r in (left, right))):
            continue
        a = max(left["start_frame"], left["end_frame"]-600*MS)//hop
        b = min(right["end_frame"], right["start_frame"]+600*MS)//hop
        prior = np.flatnonzero(active[a:left["end_frame"]//hop])
        start = (right["start_frame"]+hop-1)//hop
        reply = np.flatnonzero(active[start:b])
        if not len(prior) or not len(reply):
            continue
        u, v = a+int(prior[-1]), start+int(reply[0])
        if not 80*MS <= (v-u-1)*hop <= (950 if onsite else 720)*MS or np.any(active[u+1:v]):
            continue
        # The room can breathe a little. A full release followed by a second
        # fast duck sounds like a change of recording at the first syllable.
        t = np.linspace(0., 1., v-u+1)[1:-1]
        target[u+1:v] = np.minimum(0., target[u]*(1.-t) + target[v]*t + .55*np.sin(np.pi*t)**2)
        active[u+1:v] = True
        info["bridge_ms"] = round((v-u-1)*hop/MS)


def events(rows, offset):
    for left, right in pairwise(rows):
        info = right.get("shared_room")
        if (info and info["first_line"] == (left.get("shared_room") or {}).get("first_line")
                and left["group"] != right["group"] and left["name"] != right["name"]):
            yield dict(when="shared_room", line=right["line"], from_line=left["line"],
                       start_ms=left["end_ms"]+offset, end_ms=right["start_ms"]+offset, **info)
