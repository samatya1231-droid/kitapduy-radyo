"""Speaker-local staging on dry voices. Positions are independent of casting and take hashes."""
import re

import numpy as np

import radio_floor
from radio_actions import words
from radio_profiles import valid_cue
from radio_score import SR, apply_space_to_sfx

SEATS = (-.17, .17, -.075, .075)
WALK = {"footsteps", "steps", "steps_wood", "steps_gravel", "steps_corridor", "outside_walk", "stairs", "running"}
ROOM_MOVES = {"next_room", "behind_door", "enter_room", "leave_room"}
TRAVEL = {"to_door", "approach", "away", "left", "right", "enter_room", "leave_room"}
INDOORS = {"stone_corridor", "wood_room", "small_cabin"}
# Only interpret staging imperatives in actor directions. A spoken instruction
# to somebody else should not move the current speaker.
DIRECTIONS = (
    ("enter_room", r"(?:koridordan|esikten|kapidan|disaridan|yan odadan) (?:odaya |iceri )?(?:gir|girerken|girerek|girdikce|adim at|gelerek|gelirken)|(?:iceri|odaya) (?:girerken|girerek)"),
    ("leave_room", r"(?:(?:odadan|kapidan) (?:disari |koridora )?|koridora )(?:cik|cikarken|cikarak|cikip uzaklas)"),
    ("to_door", r"kapiya (?:dogru )?(?:yuru|yururken|yuruyerek|yuruyup|yonel|yonelerek|ilerle|giderken|git|yaklas)|kapi(?:nin)? kolunu yokla"),
    ("face_door", r"kapiya (?:dogru )?(?:don|donerek|seslen)|kapinin (?:ardina|otesine) (?:seslen|gonder)"),
    ("turn", r"(?:karsindakine|muhatabina|arkadasina|dinleyene|ona) (?:dogru )?(?:don|donerek|donup)"),
    ("approach", r"(?:(?:bir adim|ona|yanina|biraz|konusurken|koridordan|ileriden|uzaktan|yuruyerek|adim adim) )yaklas(?:arak|irken)?|yaklasirken konus"),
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
    if not re.search(r"\b(?:sanki|gibi|hayal|degil|sanma|taklit|farz et)\b", direction):
        if (not re.search(r"\b(?:seslenme|konusma|bagirma)\b", direction)
                and re.search(r"\b(?:(?:kapali )?kapinin (?:arkasindan|ardindan|otesinden)|"
                              r"(?:yan|obur|diger) odadan) (?:konus|seslen|cevap ver|yanit ver|bagir)\b", direction)):
            kind = "next_room" if re.search(r"\b(?:yan|obur|diger) odadan\b", direction) else "behind_door"
            return kind, "direction", None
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
    if kind in ("next_room", "leave_room"):
        return (-.32, .90, .46)
    if kind == "enter_room":
        return (-.075, .02, 0.)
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
    homes, poses, entrances, outside = {}, {}, {}, set()
    for row, line in zip(rows, lines, strict=True):
        if scene != row["scene"]:
            scene = row["scene"]
            if scene not in continuous:
                homes, poses, entrances, outside, previous = {}, {}, {}, set(), None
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
        if row.get("action_frame") == "reported" and not row.get("_directed_motion"):
            kind, source, anchor = None, None, None
        if kind in ROOM_MOVES and row.get("space", "wood_room") not in INDOORS:
            kind, source = None, None
        start = poses.get(actor, (home, 0., 0.))
        if kind == "approach" and (actor not in poses or re.search(r"\b(?:koridordan|uzaktan|ileriden)\b", words(line.get("direction", "")))):
            start = (.33 if home >= 0 else -.33, .72, .1)
        if kind == "enter_room":
            start = (-.32, .90, .46)
        if kind in (None, "still") and actor in outside:
            kind, source = "next_room", "continuity"
        partner = homes.get(previous["name"]) if previous and previous["name"] != actor else None
        # A visit to the door must not swap the actor's side of the room.
        end = destination(kind, start, entrance if kind == "away" else home, partner)
        if kind in ("behind_door", "next_room") or source == "handle" or (kind == "face_door" and line.get("before") == "knock" and actor not in poses):
            start = end
        if kind in TRAVEL:
            homes[actor] = end[0]
            outside.discard(actor)
        if kind == "leave_room":
            outside.add(actor)
        # Only a physical exit persists. A one-off direction stays local.
        if kind not in ("behind_door", "next_room"):
            poses[actor] = end
        # The previous speaker can be leaving while a second actor calls after them.
        if (row.get("after") == "running" and previous and previous["name"] != actor
                and previous.get("motion", {}).get("kind") in ("away", "leave_room", "still")):
            move = previous["motion"]
            if move["target"][1] > .8:
                # Start at the *audible* endpoint, including the narrower
                # movement in a recording with estimated speaker boundaries.
                row["_run_pan"] = float(curve(previous, np.array([move["end"]]))[0][0])
        previous = row
        if kind in (None, "still") and end == (home, 0., 0.):
            continue
        first, last = window(voice[a:b], kind, anchor, pauses) if start != end else (0, b-a)
        row["motion"] = dict(kind=kind or "still", source=source or "continuity",
                             start=first, end=last, origin=start, target=end)
        # Require a concrete walk, not a head turn, a single step or a metaphor.
        if (kind in TRAVEL
                and b-a > .85*SR and not row.get("_overlap") and row.get("action_frame") != "reported"
                and row.get("during", "none") == "none"
                and not {line.get("before"), line.get("after")} & WALK
                and not re.search(r"\b(?:gibi|sanki|degil|adim atma|yurume)\b", words(line.get("direction", "")))
                and re.search(r"\b(?:yuruyerek|yururken|yuru|adim adim|adimlarla)\b", words(line.get("direction", "")))):
            row["during"] = {"stone_corridor": "steps_corridor", "wood_room": "steps_wood",
                             "exterior_open": "outside_walk"}.get(row.get("space"), "steps")
            row["_walk"] = radio_floor.recent(words(line.get("direction", ""))) or "auto"


def curve(row, frames):
    motion = row["motion"]
    t = np.clip((frames-motion["start"])/max(1, motion["end"]-motion["start"]), 0, 1)
    phase = t*t*(3-2*t)
    x, depth, off = (a + (b-a)*phase for a, b in zip(motion["origin"], motion["target"]))
    # Joint recordings can have estimated turn boundaries. Narrow the movement.
    scale = .68 if row.get("boundary") == "tahmini" else 1.
    return np.clip(x*scale, -.48, .48), depth*scale, off*scale


def obstruction(row, frames):
    """A doorway clears sooner than the walk ends. Keep the actor's pitch unchanged."""
    m = row["motion"]
    kind = m["kind"]
    strength = .6 if row.get("boundary") == "tahmini" else 1.
    if kind in ("behind_door", "next_room"):
        return strength * (1. if kind == "behind_door" else .77)
    if kind not in ("enter_room", "leave_room"):
        return 0.
    t = np.clip((frames - m["start"]) / max(1, m["end"] - m["start"]), 0., 1.)
    distance = 1-t if kind == "enter_room" else t
    u = np.clip((distance - .39)/.52, 0., 1.)
    return strength * .77 * u*u*(3-2*u)


def walking_sound(mono, row, space, offset=0):
    """Follow the actor's route, including the approach to and departure from a line."""
    n = len(mono)
    frames = np.arange(n) + offset
    pos, depth, _ = curve(row, frames)
    if offset < 0 or offset >= row["end_frame"] - row["start_frame"]:
        # Connect the footsteps to the nearest end of the spoken movement.
        t = np.linspace(0., 1., n)
        edge = (1-t if offset < 0 else t) ** 2
        kind = row["motion"]["kind"]
        if ((offset < 0 and kind in ("approach", "enter_room"))
                or (offset >= 0 and kind in ("away", "leave_room"))):
            pos += np.sign(pos) * .14 * edge
            depth += .28 * edge
    shade = np.clip(.70*depth + .38*obstruction(row, frames), 0., .95)
    if n >= 5:
        soft = np.convolve(mono, np.array([1, 4, 6, 4, 1]) / 16, mode="same")
        mono = mono + shade*(soft-mono)
    return apply_space_to_sfx(mono * 10**(-5.1*depth/20), space=space, pan=pos)


def event(row, lead):
    m = row["motion"]
    pan, depth, _ = curve(row, np.array([m["start"], m["end"]]))
    return dict(line=row["line"], when="movement", movement=m["kind"], source=m["source"],
                start_ms=round(1000*(row["start_frame"]+lead+m["start"])/SR),
                end_ms=round(1000*(row["start_frame"]+lead+m["end"])/SR),
                pan=pan.round(3).tolist(), depth=depth.round(3).tolist())
