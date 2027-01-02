"""Speaker-local staging on dry voices. Positions are independent of casting and take hashes."""
import re

import numpy as np

import radio_alignment
import radio_continuity as continuity
import radio_distance
import radio_floor
import radio_rooms
import radio_soundscape
from radio_actions import words
from radio_profiles import valid_cue
from radio_score import SR, apply_space_to_sfx

SEATS = (-.17, .17, -.075, .075, -.30, .30)
WALK = {"footsteps", "steps", "steps_wood", "steps_gravel", "steps_corridor", "outside_walk", "stairs", "running"}
ROOM_MOVES = {"next_room", "behind_door", "enter_room", "leave_room"}
TRAVEL = {"to_door", "to_window", "approach", "away", "left", "right", "enter_room", "leave_room", "pass_by"}
GESTURES = {"turn_away", "bend"}
INDOORS = frozenset(radio_soundscape.INTERIORS)
# Only interpret staging imperatives in actor directions. A spoken instruction
# to somebody else should not move the current speaker.
DIRECTIONS = (
    ("lean_in", r"(?:hafifce |biraz )?(?:one|ona dogru|karsindakine dogru|muhatabina dogru) egil(?:erek|ip|irken)?"),
    ("pass_by", r"(?:onunden|yanindan|soldan saga|sagdan sola) (?:yuruyerek |adimlarla )?gec(?:erken|erek|ip)?"),
    ("enter_room", r"(?:koridordan|esikten|kapidan|disaridan|yan odadan) (?:odaya |iceri )?(?:gir|girerken|girerek|girdikce|adim at|gelerek|gelirken)|(?:iceri|odaya) (?:girerken|girerek)"),
    ("leave_room", r"(?:(?:odadan|kapidan) (?:disari |koridora )?|koridora )(?:cik|cikarken|cikarak|cikip uzaklas)"),
    ("to_door", r"kapiya (?:dogru )?(?:yuru|yururken|yuruyerek|yuruyup|yonel|yonelerek|ilerle|giderken|git|yaklas)|kapi(?:nin)? kolunu yokla"),
    ("face_door", r"kapiya (?:dogru )?(?:don|donerek|seslen)|kapinin (?:ardina|otesine) (?:seslen|gonder)"),
    ("turn", r"(?:karsindakine|muhatabina|arkadasina|dinleyene|ona) (?:dogru )?(?:don|donerek|donup)"),
    ("approach", r"(?:(?:bir adim|ona|yanina|biraz|konusurken|koridordan|ileriden|uzaktan|yuruyerek|adim adim|karsindakine|muhatabina) )yaklas(?:arak|irken)?|yaklasirken konus"),
    ("away", r"uzaklas(?:arak|irken)?|geri cekil(?:erek|irken)?|son anda harekete gec"),
    ("left", r"sola (?:dogru )?(?:yuru|yururken|ilerle)"),
    ("right", r"saga (?:dogru )?(?:yuru|yururken|ilerle)"),
)

_LATE = re.compile(r"\b(?:son anda|son (?:sozde|cumlede|soze dogru)|(?:sozunun|cumlenin) sonunda)\b")
_EARLY = re.compile(r"\b(?:ilk (?:cumlede|sozde)|cumlenin basinda)\b")
_WALK = re.compile(r"\b(?:yuruyerek|yururken|yuru|adim adim|adimlarla|adim atarak)\b")
_LAST_TURN = re.compile(r"\b(?:son (?:soruda|kelimede|vurguda)|bitirirken|sonunda)\b")


def _named(direction, name, verb):
    return bool(name and re.search(r"\b" + re.escape(name) + r" ?(?:y?[ae]|n?[iu]n yanina) (?:dogru )?"
                                    r"(?:yuruyerek |adim adim )?" + verb + r"\b", direction))


def infer(line, others):
    if valid_cue("movement", line.get("movement")):
        return line["movement"], "script", None
    direction = words(line.get("direction", ""))
    if re.search(r"\b(?:kipirdama|hareket etme|yerinde kal|yaklasma|uzaklasma|yurume|one egilme)\b", direction):
        return "still", "direction", None
    if not re.search(r"\b(?:sanki|gibi|hayal|degil|sanma|taklit|farz et)\b", direction):
        if (not re.search(r"\b(?:seslenme|konusma|bagirma)\b", direction)
                and re.search(r"\b(?:(?:kapali )?kapinin (?:arkasindan|ardindan|otesinden)|"
                              r"(?:yan|obur|diger) odadan) (?:konus|seslen|cevap ver|yanit ver|bagir)"
                              r"(?:erek|arak|irken|arken)?\b", direction)):
            kind = "next_room" if re.search(r"\b(?:yan|obur|diger) odadan\b", direction) else "behind_door"
            return kind, "direction", None
        for motion, rx in DIRECTIONS:
            if re.search(r"\b(?:" + rx + r")\b", direction):
                return motion, "direction", .78 if "son anda" in direction else None
        for name in others:
            if _named(direction, name, r"yaklas(?:arak|irken|ip)?"):
                return "approach", "direction", None
            if _named(direction, name, r"don(?:erek|up)?"):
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
    if kind == "to_window":
        # A single window across the room from the door. Keep space for a
        # second actor at the same window without moving either on each reply.
        return (.345 + .07*side, .68, .58)
    if kind == "face_door":
        return (max(-.45, home-.19), depth, .85)
    if kind == "near":
        return (.64*home, -.35, 0.)
    if kind == "far":
        return (.32*side, .88, .12)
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
    if kind == "pass_by":
        return (-.42 if start[0] >= 0 else .42, .64, .36)
    if kind in ("left", "right"):
        return (-.43 if kind == "left" else .43, .15, .15)
    return start


def window(voice, kind, anchor, pauses, direction=""):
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
    late, early = _LATE.search(direction), _EARLY.search(direction)
    start, end = (.06 if anchor is None else min(.71, anchor)), .96
    if late or early:
        # Set off or arrive on the actor's breath when the line has a clear break.
        breaks = [(a+b)/(2*n) for a,b in pauses(voice, min_ms=105, thresh_db=-40)
                  if .19 <= (a+b)/(2*n) <= .81]
        if late:
            start = max((v for v in breaks if v >= .44), default=.68)
        else:
            end = min((v for v in breaks if v <= .56), default=.43)
    return round(n*start), round(n*end)


def _listener(direction, actor, cast, previous):
    candidates = [who for who, key in cast.items() if who != actor
                  and _named(direction, key, r"(?:yaklas(?:arak|irken|ip)?|don(?:erek|up)?)")]
    if len(candidates) == 1:
        return candidates[0]
    if (previous and previous["name"] != actor and len(cast) == 2
            and re.search(r"\b(?:yanina|karsindakine|ona|muhatabina|arkadasina)\b", direction)):
        return previous["name"]
    return None


def _beside(start, target):
    # Leave enough width to hear which of the two people answers.
    sign = 1 if start[0] > target[0] else -1
    x = target[0] + sign*.14
    if abs(x) > .46:
        x = target[0] - sign*.14
    return (x, max(-.30, target[1]-.18), 0.)


def _doorway(motion, row, voice, pauses, open_at_start, hinge):
    """Match the filter to the same hinge onset used for the audible door."""
    motion["open"] = bool(open_at_start)
    if hinge is not None:
        motion["opens"], motion["door_frame"] = hinge
        motion["open"] = not motion["opens"]
        return
    cue = row.get("during")
    if (cue not in ("door_open", "door_creak_open", "door_close")
            or len(voice) < round(.12*SR) or not continuity.present(row)):
        return
    gaps = pauses(voice, min_ms=160, thresh_db=-44.)
    if "_during_frame" in row:
        motion["door_frame"] = row["_during_frame"] - row["start_frame"]
    elif gaps:
        left, right = max(gaps, key=lambda gap: gap[1]-gap[0])
        motion["door_frame"] = int(left + min(round(.015*SR), (right-left)//6))
    else:
        motion["door_frame"] = round(.28*len(voice))
    motion["opens"] = cue != "door_close"
    motion["open"] = not motion["opens"]


def _turn_window(voice, pauses, cue, listener, position, *, follows_walk=False):
    """Make the turn on a phrase break while leaving speech after the turn."""
    n = len(voice)
    late = _LATE.search(cue) or _LAST_TURN.search(cue)
    early = _EARLY.search(cue) or re.search(r"\b(?:ilk soruda|baslarken)\b", cue)
    focus = .74 if late or follows_walk else .17 if early else .40
    gaps = [(a+b)/2 for a, b in pauses(voice, min_ms=100, thresh_db=-40)
            if a >= .10*n and b <= n-.26*SR and abs((a+b)/2/n-focus) <= .27]
    center = min(gaps, key=lambda t: abs(t/n-focus), default=focus*n)
    width = min(.48*SR, .36*n)
    first = round(max(0, min(n-width-.09*SR, center-width/2)))
    end = first + round(width)
    turn = dict(start=first, end=end, toward=listener, listener_pan=position[0], listener_depth=position[1])
    if re.search(r"\b(?:bir an|kisaca)\b", cue) and n-end >= .45*SR:
        turn["return_start"] = end + round(min(.45*SR, (n-end)*.45))
        turn["return_end"] = round(min(n, turn["return_start"]+width))
    return turn


def _gesture(kind, cue, focus, voice, pauses):
    """A glance, turn or dip moves the voice, leaving the actor's feet in place."""
    n = len(voice)
    focus = focus or ("zemin" if kind == "bend" else "arka")
    # These are marks on the set, not people to be found in the cast.
    x = {"pencere": .345, "raf": .30, "kitaplık": .30, "masa": -.16, "ayna": -.34}.get(focus)
    turn = _turn_window(voice, pauses, cue, focus, (x, 0.))
    turn["object"] = True
    turn["axis"] = 1. if focus == "arka" else .80 if kind == "bend" else .70
    if kind == "bend" and not (_LATE.search(cue) or _LAST_TURN.search(cue)):
        turn.update(start=0, end=round(min(.52*SR, .30*n)))
    if kind == "bend" or re.search(r"\b(?:geri don|yeniden don|tekrar don|dogrul\w*)\b", cue):
        remaining = n-turn["end"]
        if remaining >= .32*SR:
            turn["return_start"] = turn["end"] + round(.46*remaining)
            turn["return_end"] = min(round(n*.98), turn["return_start"]+round(.57*SR))
    return turn


_QUICK = re.compile(r"\b(?:hizli|hizla|aceleyle|kosarak|kosar adim|cabucak)\b")
_SLOW = re.compile(r"\b(?:agir agir|yavasca|yavas yavas|temkinli|usulca)\b")
_STOP = re.compile(r"\b(?:yari yolda|yolun ortasinda|yururken|adim atarken|bir an) "
                   r"(?:(?:kisa bir sure|bir an) )?(?:dur|durup|durakla|duraklayip|bekle)\b")
_RESUME = re.compile(r"\b(?:(?:yurumeye|yoluna|adim atmaya) devam et|"
                     r"(?:tekrar|yeniden) (?:yuru|hareket et|yola koyul))\b")
_HOLD = re.compile(r"\b(?:oyle kal|o yone donuk kal|bakisini koru|gozunu ayirma|donuk bekle)\b")
_GLANCE = re.compile(r"\b(?:bir an|kisaca|hemen geri|yeniden don|geri don|tekrar don)\b")


def _route(m, n, cue):
    """Time a single walk in the space available, keeping the final mark during any speech left over."""
    if m["kind"] not in TRAVEL or m["origin"] == m["target"]:
        return
    first, last = m["start"], m["end"]
    # A scripted opening/closing and both room sends use the same sample clock.
    # Do not sweep across the room in a few samples at a cut.
    hinge = m.get("door_frame")
    if hinge is not None and (m["kind"] in ("enter_room", "leave_room") or m.get("from_room")):
        hinge = min(n, max(0, hinge))
        if m["opens"]:
            first = max(first, hinge)
            last = min(n, max(last, first+round(.65*SR)))
        else:
            last = min(last, hinge)
            first = max(0, min(first, last-round(.65*SR)))
        if last-first < .25*SR:
            # The crossing falls in the cut. Keep the audible side of the door.
            m["start"] = m["end"] = n if m["opens"] else 0
            return
    dx, dz = (abs(m["origin"][i]-m["target"][i]) for i in (0, 1))
    seconds = min(3.65, 1.05 + 1.95*dz + 1.4*dx)
    if re.search(r"\bbir adim\b", cue):
        seconds = 1.05
    elif _QUICK.search(cue):
        seconds *= .69
    elif _SLOW.search(cue):
        seconds = min(4.8, seconds*1.32)
    m["start"] = first
    m["end"] = min(last, first+round(seconds*SR))


def _stop_midwalk(row, cue, voice, pauses, limit):
    """One authored stop, timed on the actor's real breath. Never stretch speech."""
    m = row["motion"]
    stop = _STOP.search(cue)
    if (not stop or not _RESUME.search(cue, stop.end()) or m.get("from_room")
            or m["kind"] in ROOM_MOVES or row.get("_omit_steps") or "bir adim" in cue
            or row.get("_route") or row.get("_counted") or "during" in row.get("_directed_cues", ())):
        return
    # A writer may have supplied a matching bed already. Replace it once,
    # never layer a second walk on top of it or over a manual cue.
    surface = {"steps_wood": "wood", "steps_corridor": "stone",
               "steps": "auto", "footsteps": "auto"}.get(row.get("during"))
    if not row.get("_walk") and not surface:
        return
    a, b = m["start"], m["end"]
    room = limit-b
    if room < .42*SR or b-a < 1.6*SR:
        return
    # Leave a whole recorded footfall on each side. Keep the old walking
    # speed and use only time that was previously spent at the destination.
    gaps = [(p, q) for p, q in pauses(voice, min_ms=140, thresh_db=-40)
            if a+.80*SR <= p <= b-.80*SR and .28 <= (p-a)/(b-a) <= .72]
    if not gaps:
        return
    p, q = min(gaps, key=lambda gap: abs(gap[0]-(a+b)/2))
    # Give the last sole contact room to decay inside the breath.
    settle = min(round(.21*SR), (q-p)//2, b-p-round(.8*SR))
    hold = min(room, round(.94*SR), max(round(.51*SR), q-p+round(.13*SR)))
    m["rest"] = (int(p+settle), int(p+settle+hold))
    m["end"] = int(b+hold)
    row.setdefault("_walk", surface)


def _head_at_reply(row, held, voice, pauses):
    """Keep the final mouth direction through the first phrase, not the feet."""
    m = row["motion"]
    n = len(voice)
    if m.get("facing"):
        start, end = m["facing"]["start"], m["facing"]["end"]
    else:
        gaps = [p for p, q in pauses(voice, min_ms=100, thresh_db=-40)
                if .24*SR <= p <= min(1.65*SR, n-.42*SR)]
        start = gaps[0] if gaps else round(min(.50*SR, .29*n))
        end = min(n, start+round(.52*SR))
    m["head_from"] = dict(line=held["line"], toward=held["toward"], pan=held["pan"],
                          axis=held["axis"], start=start, end=end)


def plan(rows, lines, voice, pauses, *, continuous=(), listeners=None, facing=False, spatial=False, room_cast=None):
    """Resolve poses before recording and in the studio. Only time the motion with real audio."""
    actors = {}
    for row in rows:
        if row["mode"] == "scene" and row.get("space") not in ("telephone", "none"):
            actors.setdefault(row["scene"], {})[row["name"]] = words(row["name"])
    previous = None
    scene = None
    # A cut resets physical movement, but a different first speaker must not
    # mirror the cast in the listener's headphones. Remember neutral positions
    # only, never the result of a scripted crossing or a move to another room.
    preferred = {}
    homes, poses, entrances, outside = {}, {}, {}, {}
    heads = {}
    doors, entered = continuity.Doors(), set()
    rooms = None
    for row, line in zip(rows, lines, strict=True):
        cut = continuity.time_cut(row, line)
        if scene != row["scene"] or cut:
            scene = row["scene"]
            if scene not in continuous or cut:
                homes, poses, entrances, outside, previous = {}, {}, {}, {}, None
                heads.clear()
                doors, entered = continuity.Doors(), set()
                rooms = radio_rooms.Rooms(room_cast) if room_cast is not None else None
            # Reserve returning actors before seating newcomers. Keep the
            # existing blocking for continuous scenes and named listeners.
            cast = actors.get(scene, {})
            if rooms and not cast and scene+1 in continuous:
                # A narrator-only bridge can establish the room before either
                # participant gets a speaking turn in the following scene.
                cast = actors.get(scene+1, {})
            used = set(homes.values())
            for name in cast:
                if name not in homes and name in preferred and preferred[name] not in used:
                    homes[name] = preferred[name]
                    used.add(homes[name])
            for name in cast:
                if name not in homes:
                    seat = next((s for s in SEATS if s not in used), SEATS[len(homes) % len(SEATS)])
                    homes[name] = seat
                    preferred.setdefault(name, seat)
                    used.add(seat)
        open_at_start, hinge = doors.apply(row, line)
        if row["mode"] == "narration" and row.get("space", "wood_room") in INDOORS:
            if rooms:
                actions = rooms.narrate(row, line, homes)
            else:
                action = continuity.narrated_move(row, line, homes)
                actions = (action,) if action else ()
            for name, left in actions:
                heads.pop(name, None)
                home = entrances.setdefault(name, homes[name])
                if left:
                    outside[name] = "next_room"
                    entered.discard(name)
                    poses[name] = destination("next_room", (home, 0., 0.), home, None)
                else:
                    outside.pop(name, None)
                    entered.add(name)
                    poses.pop(name, None)
                    homes[name] = home
                continuity.note(row, "narrated_exit" if left else "narrated_entry", actor=name)
        if row["mode"] != "scene" or row.get("space") in ("telephone", "none"):
            heads.clear()
            continue
        actor = row["name"]
        held = heads.pop(actor, None)
        verified = bool(line.get("_blocking"))
        uncertain = row.get("boundary") == "tahmini" and not verified
        tracked = (rooms and row.get("space") in INDOORS and continuity.present(row)
                   and line.get("action_frame") != "reported")
        if tracked:
            line = dict(line)
            rooms.locate(row, line, actor)
        home = homes[actor]
        entrance = entrances.setdefault(actor, home)
        row["_seat"] = home
        if voice is not None:
            a, b = row["start_frame"], row["end_frame"]
            if b <= a or (b-a < .24*SR and actor not in poses and not tracked):
                continue
        others = [name for part, name in actors[scene].items() if part != actor]
        kind, source, anchor = infer(line, others)
        if line.get("_stage_direction"):
            source = "direction"
        direction = words(line.get("direction", ""))
        timing = direction
        destination_cue = direction
        if facing and line.get("_facing") and line["_facing"][1] != direction:
            destination_cue = direction.replace(line["_facing"][1], "")
        target = line.get("_approach_to") or _listener(destination_cue, actor, actors[scene], previous)
        directed = row.get("_directed_motion")
        if "_attention" in row:
            if kind == "still" and source in ("script", "direction"):
                row["_directed_motion"] = True
            elif (kind == "face_door" and source == "direction" and not directed
                  and row["reaction"]["slot"] == "during" and row["reaction"]["cue"] == "knock"):
                # The brief glance follows the actual impact in radio_tone. An
                # inferred full-line turn would anticipate it and persist afterwards.
                kind, source, anchor = None, None, None
        if not continuity.present(row) and not directed:
            kind, source, anchor = None, None, None
        if kind in ROOM_MOVES and row.get("space", "wood_room") not in INDOORS:
            kind, source = None, None
        if kind == "to_window" and row.get("space", "wood_room") not in INDOORS:
            kind, source = None, None
        if (kind in GESTURES and (row.get("_overlap") or row.get("_attention")
                or uncertain or (voice is not None and b-a < .55*SR))):
            kind, source = None, None
        start = poses.get(actor, (home, 0., 0.))
        origin_room = outside.get(actor)
        # Crossing a threshold needs evidence. Moving sideways in a corridor
        # or hearing someone open the door does not put the actor in the room.
        if not directed and kind == "enter_room" and actor in entered:
            continuity.note(row, "already_inside", actor=actor)
            kind, source = "still", "continuity"
        if origin_room and not directed and kind not in ("enter_room", "next_room", "behind_door"):
            can_cross = open_at_start is not False or row.get("during") in continuity.OPEN or (hinge and hinge[0])
            returning = kind == "approach" and (
                (can_cross and target and target not in outside) or
                re.search(r"\b(?:iceri|odaya|esikten|kapidan)\b", direction))
            if not returning:
                if kind in TRAVEL:
                    continuity.note(row, "still_outside", actor=actor, movement=kind)
                kind, source = origin_room, "continuity"
        elif origin_room and kind not in TRAVEL | ROOM_MOVES | {"near", "far"}:
            kind, source = origin_room, "continuity"
        if directed and kind in ("near", "far"):
            # A studio position correction establishes a new mark, not a walk.
            outside.pop(actor, None)
            entered.add(actor)
            origin_room = None
        if kind == "approach" and not origin_room and (actor not in poses or re.search(r"\b(?:koridordan|uzaktan|ileriden)\b", direction)):
            start = (.33 if home >= 0 else -.33, .72, .1)
        if kind == "enter_room" and not origin_room:
            start = (-.32, .90, .46)
        if kind == "pass_by":
            x = .43 if start[0] > 0 else -.43
            if "soldan saga" in direction or "sagdan sola" in direction:
                x = -.43 if "soldan saga" in direction else .43
            if actor not in poses or x*start[0] < 0:
                start = (x, .64, .36)
        partner = homes.get(target or (previous["name"] if previous and previous["name"] != actor else None))
        # Snapshot the listener's actual mark before moving the speaker. A glance
        # must never update a body position, the footstep path or the next line.
        turn = None
        head_only = False
        follows_walk = False
        if (facing and line.get("_facing") and not directed and not origin_room
                and kind in (None, "turn", "near", "far", "to_door", "to_window", "left", "right", "away", "approach")
                and not row.get("_attention") and not uncertain
                and continuity.present(row) and (voice is None or b-a >= .55*SR)):
            listener, cue = line["_facing"]
            if listener in homes and listener not in outside and listener != actor:
                mark = poses.get(listener, (homes[listener], 0., 0.))
                if kind is None:
                    kind, source = "turn", "direction"
                head_only = kind == "turn"
                if kind in TRAVEL:
                    # "Walk to the door. On the last word look back." The late
                    # cue belongs to the head, not the start of the walk.
                    timing = destination_cue if cue != direction else ""
                    anchor = anchor if "son anda" in timing else None
                    follows_walk = bool(re.search(r"\b(?:yuruyup|vardiktan sonra|durup|ardindan)\b", direction))
                if voice is not None:
                    turn = _turn_window(voice[a:b], pauses, cue, listener, mark, follows_walk=follows_walk)
        if not head_only and kind == "turn" and not directed and "_facing" in line:
            # Do not fall back to the previous speaker on an ambiguous or vetoed direction.
            kind, source, anchor = None, None, None
        if kind in GESTURES and voice is not None:
            turn = _gesture(kind, direction, line.get("_look_at"), voice[a:b], pauses)
        # A visit to the door must not swap the actor's side of the room.
        # The door/window mark belongs to the actor's original side. Repeating
        # a cue after crossing the centre must not move the mark a second time.
        fixed = line.get("_paced") and kind in ("to_window", "to_door")
        end = destination(kind, start, entrance if kind == "away" or fixed else home, partner)
        if head_only:
            end = start
        if kind in ("approach", "enter_room") and target in homes and target not in outside:
            end = _beside(start, poses.get(target, (homes[target], 0., 0.)))
        else:
            target = None
        if (kind in ("near", "far", "behind_door", "next_room") or source == "handle"
                or (kind == "face_door" and line.get("before") == "knock" and actor not in poses)):
            start = end
        if listeners and row["line"] in listeners:
            radio_distance.aim(row, kind, start, end, target or listeners[row["line"]], poses, outside,
                               origin_room, facing=facing)
        if kind in TRAVEL:
            homes[actor] = end[0]
            outside.pop(actor, None)
            if kind == "enter_room" or origin_room:
                entered.add(actor)
        # Keep an offstage actor in their room across replies. A one-line
        # "from behind the door" direction alone need not establish a move.
        if kind in ("leave_room", "next_room"):
            outside[actor] = "next_room"
            entered.discard(actor)
        elif kind == "behind_door" and source == "script":
            outside[actor] = kind
            entered.discard(actor)
        if kind != "behind_door" or source == "script":
            poses[actor] = end
        if voice is None:
            previous = row
            continue
        # The previous speaker can be leaving while a second actor calls after them.
        if (row.get("after") == "running" and previous and previous["name"] != actor
                and previous.get("motion", {}).get("kind") in ("away", "leave_room", "still")):
            move = previous["motion"]
            if move["target"][1] > .8:
                # Start at the *audible* endpoint, including the narrower
                # movement in a recording with estimated speaker boundaries.
                row["_run_pan"] = float(curve(previous, np.array([move["end"]]))[0][0])
        previous = row
        blocking = spatial and verified and continuity.present(row) and not origin_room and kind not in ROOM_MOVES
        if (not blocking or not held or kind not in (None, "still", "turn", "turn_away")
                or held["pose"] != start or start != end or held["space"] != row.get("space")
                or held["toward"] in outside or row["line"]-held["line"] > 2
                or not 0 <= a-held["until"] <= 9*SR or b-a < .55*SR):
            held = None
        if not held and kind in (None, "still") and end == (home, 0., 0.):
            if tracked:
                rooms.record(row, actor, outside)
            continue
        moving = start != end or kind in ("pass_by", "lean_in")
        first, last = window(voice[a:b], kind, anchor, pauses, timing) if moving else (0, b-a)
        if turn and (kind == "turn" or kind in GESTURES):
            first, last = turn["start"], turn.get("return_end", turn["end"])
        elif turn and follows_walk and turn["start"]-first >= .45*SR:
            last = min(last, turn["start"])
        if moving and (kind == "to_window" or line.get("_approach_to")):
            # A room-sized walk should finish even if the speech lasts a minute.
            last = min(last, first+round(3.65*SR))
        motion = row["motion"] = dict(kind=kind or "still", source=source or "continuity",
                                       start=first, end=last, origin=start, target=end)
        if turn:
            motion["facing"] = turn
        if target:
            motion["toward"] = target
        if origin_room and kind in TRAVEL and kind != "leave_room":
            motion["from_room"] = origin_room
        if kind in ROOM_MOVES or "from_room" in motion:
            _doorway(motion, row, voice[a:b], pauses, open_at_start, hinge)
            adjacent = line.get("_adjoining")
            space = row.get("space", "wood_room")
            if (adjacent in INDOORS and space in INDOORS and adjacent != space
                    and not row.get("_hearing") and row.get("boundary") != "tahmini"
                    and continuity.present(row) and line.get("action_frame") != "reported"
                    and (kind in ("next_room", "enter_room", "leave_room") or motion.get("from_room") == "next_room")):
                motion["adjoining_space"] = adjacent
        if tracked:
            rooms.record(row, actor, outside)
        limit = last
        if (spatial and continuity.present(row) and not directed and not row.get("_attention")
                and (row.get("boundary") != "tahmini" or blocking) and not row.get("_hearing")):
            motion["spatial"] = True
            # Make time for a chair leaving the floor and a hand reaching
            # the door. Only move the steps, never the recorded words.
            contact = row.get("_interaction", {})
            if blocking and moving and kind in TRAVEL:
                if contact.get("door") and kind == "to_door":
                    limit = min(limit, b-a-round(.64*SR))
                    if limit-first >= .78*SR:
                        motion["end"] = limit
                if contact.get("chair") and motion["end"] > 1.23*SR:
                    motion["start"] = max(first, round(.44*SR))
                # Stand on the actor's own break, then take the first step.
                # Never compress a walk into the remaining syllable.
                if "rise_at" in contact:
                    after_chair = max(motion["start"], contact["rise_at"]+round(.4*SR))
                    if motion["end"]-after_chair >= .78*SR:
                        motion["start"] = after_chair
                    else:
                        # A late pause cannot be the rise if the walk has already happened.
                        contact.pop("rise_at")
                        row.pop("_posture_rest", None)
            _route(motion, b-a, timing)
            first, last = motion["start"], motion["end"]
        if blocking and row.get("boundary") == "tahmini":
            motion["verified_edges"] = True
        if blocking and motion["kind"] == "still" and start == end and start[1] != 0.:
            motion["fixed_mark"] = True
        if held:
            _head_at_reply(row, held, voice[a:b], pauses)
        # Require a concrete walk, not a head turn, a single step or a metaphor.
        if (kind in TRAVEL
                and moving and last-first > .72*SR and not row.get("_overlap") and row.get("action_frame") != "reported"
                and row.get("during", "none") == "none" and not row.get("_details") and not row.get("_actions")
                and not (line.get("_paced") and ("during" in row.get("_directed_cues", ()) or row.get("_omit_steps")))
                and not {line.get("before"), line.get("after")} & WALK
                and not re.search(r"\b(?:gibi|sanki|degil|adim atma|yurume|yurumeden)\b", direction)
                and not (motion.get("spatial") and "bir adim" in direction)
                and (line.get("_on_foot") or _WALK.search(direction) or (facing and "yuruyup" in direction.split()))):
            row["during"] = {"stone_corridor": "steps_corridor", "wood_room": "steps_wood",
                             "exterior_open": "outside_walk"}.get(row.get("space"), "steps")
            row["_walk"] = radio_floor.recent(direction) or "auto"
        if blocking and motion.get("spatial"):
            if kind in TRAVEL:
                _stop_midwalk(row, direction, voice[a:b], pauses, limit)
                if (line.get("_paced") and moving and last-first > .72*SR
                        and not row.get("_omit_steps") and "during" not in row.get("_directed_cues", ())
                        and not row.get("reaction")):
                    motion["pace"] = "quick" if _QUICK.search(timing) else "slow" if _SLOW.search(timing) else "normal"
                    # A matching walking cue from the writer uses the same
                    # feet. Keep counted steps and authored routes intact.
                    floor = {"steps_wood": "wood", "steps_corridor": "stone", "steps": "auto",
                             "footsteps": "auto", "outside_walk": "stone"}.get(row.get("during"))
                    if floor and not (row.get("_counted") or row.get("_route")):
                        row.setdefault("_walk", floor)
                if row.get("_walk"):
                    motion["stride"] = True
            if (turn and kind != "bend" and "return_start" not in turn
                    and (_HOLD.search(direction) or (kind in TRAVEL and not turn.get("object")))
                    and not _GLANCE.search(line["_facing"][1] if line.get("_facing") else direction)):
                x, _, axis = voice_curve(row, np.array([b-a-1]))
                heads[actor] = dict(line=row["line"], toward=turn["toward"], pose=end, until=b,
                                    space=row.get("space"), pan=float(x[0]), axis=float(axis[0]))


def _progress(m, frames):
    if m.get("spatial") and m["start"] == m["end"]:
        return (frames >= m["start"]).astype(float)
    return np.clip((frames-m["start"])/max(1, m["end"]-m["start"]), 0., 1.)


def _smooth(t):
    return t*t*(3-2*t)


def _leg(m, frames, start, end):
    t = np.clip((frames-start)/max(1, end-start), 0., 1.)
    heels = [p for p in m.get("contacts", ()) if start < p < end]
    if not heels:
        return _smooth(t)
    # Carry momentum through each landing. Transfer only part of the weight
    # on the individual steps, so the voice never stalls or bounces in pitch.
    knots = [start, *heels, end]
    spans = np.diff(knots)
    weights = np.sqrt(spans / (end-start))
    cumulative = np.r_[0., np.cumsum(weights)]
    cumulative /= cumulative[-1]
    index = np.interp(frames, knots, np.arange(len(knots)))
    i = np.minimum(index.astype(int), len(spans)-1)
    transfer = cumulative[i] + (cumulative[i+1]-cumulative[i])*_smooth(index-i)
    return .76*_smooth(t) + .24*transfer


def travel_phase(m, frames):
    """Ease to a full stop and back into the walk on the same sample clock."""
    if "rest" not in m:
        if not m.get("contacts"):
            return _smooth(_progress(m, frames))
        return _leg(m, frames, m["start"], m["end"])
    a, b = m["rest"]
    left, right = a-m["start"], m["end"]-b
    portion = left/(left+right)
    return portion*_leg(m, frames, m["start"], a) + (1.-portion)*_leg(m, frames, b, m["end"])


def curve(row, frames):
    motion = row["motion"]
    phase = travel_phase(motion, frames)
    x, depth, off = (a + (b-a)*phase for a, b in zip(motion["origin"], motion["target"]))
    if motion.get("kind") in ("lean_in", "pass_by"):
        # The closest point is inside the line, not at its end.
        t = phase if "rest" in motion or motion.get("contacts") else _progress(motion, frames)
        near = np.sin(np.pi*t)**2
        closest = max(-.46, motion["origin"][1]-.41) if motion["kind"] == "lean_in" else -.29
        depth += (closest-depth)*near
        off *= 1-near
        if motion["kind"] == "lean_in":
            x *= 1-.26*near
    # Joint recordings can have estimated turn boundaries. Narrow the movement.
    scale = (.68 if row.get("boundary") == "tahmini" and not motion.get("body_action")
             and not motion.get("verified_edges") else 1.)
    return np.clip(x*scale, -.48, .48), depth*scale, off*scale


def voice_curve(row, frames):
    x, depth, off = _mouth(row, frames)
    held = row["motion"].get("head_from")
    if held:
        u = _smooth(np.clip((frames-held["start"])/max(1, held["end"]-held["start"]), 0., 1.))
        x = held["pan"] + (x-held["pan"])*u
        off = held["axis"] + (off-held["axis"])*u
    return x, depth, off


def _mouth(row, frames):
    """The mouth can point back toward a listener while the feet keep going."""
    x, depth, off = curve(row, frames)
    turn = row["motion"].get("facing")
    if not turn:
        return x, depth, off

    def smooth(a, b):
        t = np.clip((frames-a)/max(1, b-a), 0., 1.)
        return t*t*(3.-2.*t)

    amount = (np.ones_like(frames, dtype=float) if "resumes_from" in row["motion"]
              else smooth(turn["start"], turn["end"]))
    if "return_start" in turn:
        amount *= 1.-smooth(turn["return_start"], turn["return_end"])
    spatial = row["motion"].get("spatial")
    if turn.get("object"):
        # Keep the colour and wider placement used to distinguish similar
        # voices. Looking at a shelf must not move someone to the other side.
        if row.get("dialogue_contrast"):
            x = np.full_like(x, row["dialogue_contrast"]["pan"])
        if turn["listener_pan"] is not None:
            x += _head_shift(x, turn["listener_pan"], .56, .18, spatial)*amount
        elif turn["toward"] == "omuz":
            x += np.sign(x)*.055*amount
        elif turn["toward"] == "arka":
            x += np.sign(x)*(.025 if spatial else .10)*amount
        if row["motion"]["kind"] == "bend":
            depth = depth+(.15 if row["motion"].get("body_action") else .21)*amount
        return np.clip(x, -.48, .48), depth, off + (turn["axis"]-off)*amount
    # Keep the voice on the speaker's side. A distant actor looking back to
    # the mic regains clarity, but the distance and the room remain audible.
    x += _head_shift(x, turn["listener_pan"], .48, .235, spatial)*amount
    axis = np.clip(.46 + .80*(turn["listener_depth"]-depth), 0., .83)
    return x, depth, off + (axis-off)*amount


def _head_shift(x, target, scale, limit, spatial):
    """A head turn shades the voice. Only walking can move the actor across the listener."""
    dx = target-x
    if not spatial:
        return np.clip(scale*dx, -limit, limit)
    reach = np.minimum(.085, .55*np.abs(x))
    return np.clip(.24*dx, -reach, reach)


def _opening(m, frames):
    opening = float(m.get("open", False))
    if "door_frame" in m:
        progress = np.clip((frames-m["door_frame"])/(.22*SR), 0., 1.)
        opening += (float(m["opens"])-opening)*progress**2*(3-2*progress)
    return opening


def room_fraction(m, frames):
    """Share the threshold timing between wall attenuation and the two room responses."""
    kind = m["kind"]
    if kind in ("behind_door", "next_room"):
        return 1.
    if kind not in ("enter_room", "leave_room") and not m.get("from_room"):
        return 0.
    t = _progress(m, frames)
    distance = t if kind == "leave_room" else 1-t
    u = np.clip((distance - .39)/.52, 0., 1.)
    if m.get("opens") and kind != "leave_room":
        u = np.maximum(u, 1-_opening(m, frames))
    return u*u*(3-2*u)


def obstruction(row, frames):
    """A doorway clears sooner than the walk ends. Keep the actor's pitch unchanged."""
    m = row["motion"]
    strength = .6 if row.get("boundary") == "tahmini" else 1.
    strength *= 1-.76*_opening(m, frames)
    behind = m["kind"] == "behind_door" or (m["kind"] != "next_room" and m.get("from_room") == "behind_door")
    return strength * (1. if behind else .77) * room_fraction(m, frames)


def walking_sound(mono, row, space, offset=0):
    """Follow the actor's route, including the approach to and departure from a line."""
    n = len(mono)
    frames = np.arange(n) + offset
    pos, depth, _ = curve(row, frames)
    if contacts := row["motion"].get("contacts"):
        # Small alternating shoe positions around the torso. Both share the
        # same distance and direction, even when the actor looks back.
        pos += np.interp(frames, contacts, [.026*(-1)**i for i in range(len(contacts))])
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
    detail = {}
    if contacts := m.get("contacts"):
        detail["footfalls_ms"] = [round(1000*(row["start_frame"]+lead+p)/SR) for p in contacts]
    if "rest" in m:
        detail["rest"] = {k: round(1000*(row["start_frame"]+lead+v)/SR)
                          for k, v in zip(("start_ms", "end_ms"), m["rest"])}
    if held := m.get("head_from"):
        detail["head_from"] = dict(line=held["line"], toward=held["toward"],
                                   end_ms=round(1000*(row["start_frame"]+lead+held["end"])/SR))
    if m.get("body_action"):
        detail["body_action"] = m["body_action"]
        if "continues_to" in m:
            detail["continues_to"] = m["continues_to"]
        if "resumes_from" in m:
            detail["resumes_from"] = m["resumes_from"]
            radio_alignment.mark(detail, row, row["start_frame"] + m["facing"]["return_start"], lead)
    if "adjoining_space" in m:
        detail["adjoining_space"] = m["adjoining_space"]
    if "toward" in m:
        detail["toward"] = m["toward"]
    if "facing" in m:
        turn = m["facing"]
        marks = {key+"_ms": round(1000*(row["start_frame"]+lead+turn[key])/SR)
                 for key in ("start", "end", "return_start", "return_end") if key in turn}
        voice_pan, _, _ = voice_curve(row, np.array([turn["start"], turn["end"]]))
        detail["facing"] = dict(toward=turn["toward"], pan=voice_pan.round(3).tolist(), **marks)
        if turn.get("object"):
            detail["facing"]["object"] = True
    if "door_frame" in m:
        detail["door_ms"] = round(1000*(row["start_frame"] + lead + m["door_frame"])/SR)
    if m["kind"] in ("lean_in", "pass_by"):
        middle = (m["start"]+m["end"])//2
        detail["closest_ms"] = round(1000*(row["start_frame"] + lead + middle)/SR)
        detail["closest_depth"] = round(float(curve(row, np.array([middle]))[1][0]), 3)
    return dict(line=row["line"], when="movement", movement=m["kind"], source=m["source"],
                start_ms=round(1000*(row["start_frame"]+lead+m["start"])/SR),
                end_ms=round(1000*(row["start_frame"]+lead+m["end"])/SR),
                pan=pan.round(3).tolist(), depth=depth.round(3).tolist(), **detail)
