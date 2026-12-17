"""Speaker-local staging on dry voices. Positions are independent of casting and take hashes."""
import re

import numpy as np

from radio_actions import words
from radio_profiles import valid_cue
from radio_score import SR

SEATS = (-.17, .17, -.075, .075)
WALK = {"footsteps", "steps", "steps_wood", "steps_gravel", "steps_corridor", "outside_walk", "stairs", "running"}
# Only interpret staging imperatives in actor directions. A spoken instruction
# to somebody else should not move the current speaker.
DIRECTIONS = (
    ("to_door", r"kapiya (?:dogru )?(?:yuru|yururken|yuruyerek|yuruyup|yonel|yonelerek|ilerle|giderken|git|yaklas)|kapi(?:nin)? kolunu yokla"),
    ("face_door", r"kapiya (?:dogru )?(?:don|donerek|seslen)|kapinin (?:ardina|otesine) (?:seslen|gonder)"),
    ("turn", r"(?:karsindakine|muhatabina|arkadasina|dinleyene|ona) (?:dogru )?(?:don|donerek|donup)"),
    ("approach", r"(?:bir adim |ona |yanina |biraz |konusurken )yaklas(?:arak|irken)?|yaklasirken konus"),
    ("away", r"uzaklas(?:arak|irken)?|geri cekil(?:erek|irken)?|son anda harekete gec"),
    ("left", r"sola (?:dogru )?(?:yuru|yururken|ilerle)"),
    ("right", r"saga (?:dogru )?(?:yuru|yururken|ilerle)"),
)


def infer(line, others):
    if valid_cue("movement", line.get("movement")):
        return line["movement"], "script", None
    direction = words(line.get("direction", ""))
    if re.search(r"\b(?:kipirdama|hareket etme|yerinde kal)\b", direction):
        return "still", "direction", None
    if not re.search(r"\b(?:sanki|gibi|hayal)\b", direction):
        if (not re.search(r"\b(?:degil|seslenme|konusma|bagirma|sanma)\b", direction)
                and re.search(r"\b(?:(?:kapali )?kapinin (?:arkasindan|ardindan|otesinden)|"
                              r"(?:yan|obur|diger) odadan) (?:konus|seslen|cevap ver|yanit ver|bagir)\b", direction)):
            return "behind_door", "direction", None
        for motion, rx in DIRECTIONS:
            if re.search(r"\b(?:" + rx + r")\b", direction):
                return motion, "direction", .78 if "son anda" in direction else None
        for name in others:
            if name and re.search(r"\b" + re.escape(name) + r" ?(?:y?[ae]) (?:dogru )?don(?:erek|up)?\b", direction):
                return "turn", "direction", None
    text = words(line.get("text", ""))
    if line.get("before") == "knock":
        return "face_door", "knock", None
    # Knock, then a request to the other actor: turn at the change of addressee.
    handoff = re.search(r"\b(?:su |bu )?kapi(?:yi|ya) sen\b", text)
    if handoff and others and "?" not in line.get("text", ""):
        return "turn", "address", handoff.start()/len(text)
    if re.search(r"\bkolu yokla\b", direction) and re.search(r"\b(?:donmuyor|kilitli\w*)\b", text):
        return "to_door", "handle", None
    if others and line.get("after") == "running" and re.search(r"\b(?:ne duruyorsun|cabuk git|hemen kos)\b", text):
        return "turn", "address", .18
    if line.get("during") in WALK and not re.search(r"\b(?:belki|eger|sanki)\b", text):
        if re.search(r"\bkapiya (?:dogru )?(?:gidiyorum|yuruyorum)\b", text):
            return "to_door", "steps", None
        if re.search(r"\b(?:yanina geliyorum|yaklasiyorum)\b", text):
            return "approach", "steps", None
        if "uzaklasiyorum" in text:
            return "away", "steps", None
    return None, None, None


def destination(kind, start, home, partner):
    # (apparent horizontal position, depth, off-axis amount). A head turn
    # changes the apparent direction, not the actor's standing position.
    depth = start[1]
    side = 1 if home >= 0 else -1
    if kind == "to_door":
        return (-.28 + .075*side, .66, .65)
    if kind == "face_door":
        return (max(-.45, home-.19), depth, .85)
    if kind == "behind_door":
        return (-.24, .76, .55)
    if kind == "turn":
        sign = (1 if partner > home else -1) if partner is not None else -side
        return (home + .16*sign, depth, 0.)
    if kind == "away":
        return (.41*side, .95, .48)
    if kind == "approach":
        return (.055*side, -.27, 0.)
    if kind in ("left", "right"):
        return (-.43 if kind == "left" else .43, .15, .15)
    return start


def window(voice, kind, anchor, pauses):
    n = len(voice)
    if kind in ("turn", "face_door"):
        center = (anchor if anchor is not None else .31) * n
        gaps = [(a+b)/2 for a, b in pauses(voice, min_ms=90, thresh_db=-40)]
        closest = min(gaps, key=lambda t: abs(t-center), default=center)
        if abs(closest-center) < min(.72*SR, .18*n):
            center = closest
        width = min(.61*SR, n*.46)
        left = min(max(0, center-width*.5), n-width)
        return round(left), round(left+width)
    start = .06 if anchor is None else min(.71, anchor)
    return round(n*start), round(n*.96)


def plan(rows, lines, voice, pauses, *, continuous=()):
    """Carry poses across turns of the same scene. Never pan voice-over or a phone call."""
    actors = {}
    for row in rows:
        if row["mode"] == "scene":
            actors.setdefault(row["scene"], {})[row["name"]] = words(row["name"])
    previous = None
    scene = None
    homes, poses, entrances = {}, {}, {}
    for row, line in zip(rows, lines, strict=True):
        if scene != row["scene"]:
            scene = row["scene"]
            if scene not in continuous:
                homes, poses, entrances, previous = {}, {}, {}, None
        if row["mode"] != "scene" or row.get("space") in ("telephone", "none"):
            continue
        actor = row["name"]
        home = homes.setdefault(actor, SEATS[len(homes) % len(SEATS)])
        entrance = entrances.setdefault(actor, home)
        row["_seat"] = home
        a, b = row["start_frame"], row["end_frame"]
        if b-a < .24*SR:
            continue
        others = [name for part, name in actors[scene].items() if part != actor]
        kind, source, anchor = infer(line, others)
        if row.get("action_frame") == "reported" and source != "script":
            kind, source, anchor = None, None, None
        if kind == "behind_door" and source != "script" and row.get("space") in ("exterior_open", "harbor_open"):
            kind, source = None, None
        start = poses.get(actor, (home, 0., 0.))
        if kind == "approach" and actor not in poses:
            start = (.33 if home >= 0 else -.33, .72, .1)
        partner = homes.get(previous) if previous != actor else None
        # A visit to the door must not swap the actor's side of the room.
        end = destination(kind, start, entrance if kind == "away" else home, partner)
        if kind == "behind_door" or source == "handle" or (kind == "face_door" and line.get("before") == "knock" and actor not in poses):
            start = end
        if kind in ("to_door", "approach", "away", "left", "right"):
            homes[actor] = end[0]
        # Filtering is local to an explicit direction. A cut back to the room
        # or the next actor must not inherit a closed door.
        if kind != "behind_door":
            poses[actor] = end
        # The previous speaker can be leaving while a second actor calls after them.
        if row.get("after") == "running" and previous != actor and previous in poses:
            x, distance, _ = poses[previous]
            if distance > .8:
                row["_run_pan"] = x
        previous = actor
        if kind in (None, "still") and end == (home, 0., 0.):
            continue
        first, last = window(voice[a:b], kind, anchor, pauses) if start != end else (0, b-a)
        row["motion"] = dict(kind=kind or "still", source=source or "continuity",
                             start=first, end=last, origin=start, target=end)


def curve(row, frames):
    motion = row["motion"]
    t = np.clip((frames-motion["start"])/max(1, motion["end"]-motion["start"]), 0, 1)
    phase = t*t*(3-2*t)
    x, depth, off = (a + (b-a)*phase for a, b in zip(motion["origin"], motion["target"]))
    # Joint recordings can have estimated turn boundaries. Narrow the movement.
    scale = .68 if row.get("boundary") == "tahmini" else 1.
    return np.clip(x*scale, -.48, .48), depth*scale, off*scale


def event(row, lead):
    m = row["motion"]
    pan, depth, _ = curve(row, np.array([m["start"], m["end"]]))
    return dict(line=row["line"], when="movement", movement=m["kind"], source=m["source"],
                start_ms=round(1000*(row["start_frame"]+lead+m["start"])/SR),
                end_ms=round(1000*(row["start_frame"]+lead+m["end"])/SR),
                pan=pan.round(3).tolist(), depth=depth.round(3).tolist())
