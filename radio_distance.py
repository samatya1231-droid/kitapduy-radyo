"""Direct the actor toward a listener while the studio hears the scene from one position."""

import re
from itertools import pairwise

import radio_address
import radio_context
import radio_emotion
import radio_physical
import radio_soundscape
from radio_reaction import plain

STYLE = "distance-v1"
FACING_STYLE = "facing-v1"
MOVEMENT_STYLE = "movement-v1"
SPATIAL_STYLE = "perspective-v1"
BLOCKING_STYLE = "blocking-v1"
WALKING_STYLE = "walking-v1"
ROOM_STYLE = "shared-room-v1"
TRACKING_STYLE = "room-tracking-v1"
LABELS = {
    "near": "Yakın konuşma", "far": "Uzaktan sesleniş", "room": "Diğer odadan sesleniş",
    "call": "Uzaktaki kişiye cevap", "approach": "Yaklaşırken", "away": "Uzaklaşırken",
}
CUES = {
    "near": "Yanındaki kişiye doğal sesle, fısıldamadan söyle.",
    "far": "Sesini uzağa taşı, bağırmadan net konuş.",
    "room": "Öteki odaya sesini duyur, bağırmadan net söyle.",
    "call": "Uzaktaki kişiye sesini ulaştır, bağırma.",
    "approach": "Yaklaştıkça seslenişten doğal konuşmaya dön.",
    "away": "Uzaklaşırken de son sözü karşındakine ulaştır.",
}
_STATIC = (
    ("near", re.compile(r"\b(?:hemen yanindan|yaninda durarak|cok yakindan|yakindan) "
                        r"(?:konus|soyle|seslen|cevap ver|yanit ver)\b")),
    ("far", re.compile(r"\b(?:uzaktan|biraz oteden|odanin obur ucundan|karsi kaldirimdan|"
                       r"sokagin karsisindan) (?:seslen|konus|cevap ver|yanit ver)\b")),
)
_VETO = re.compile(r"\b(?:degil\w*|sanki|gibi|taklit\w*|hayal\w*|anlat|hatirla|aktarma|aktar|"
                   r"mecaz\w*|mesafeli|konusma|seslenme)\b")
_NAME_VERB = r" (?:seslen|don|yanit ver|cevap ver|yaklas|hitap et)(?:erek|arak|ip|up|irken|arken)?\b"
_ADDRESS = r"(?:ona|karsindakine|muhatabina|arkadasina|dinleyene) (?:dogru )?"
_TURN_REPLY = r"don(?:up|erek|erken) (?:cevap ver|yanit ver|seslen|konus|soyle)"
_HEAD = re.compile(r"\b(?:(?:basini|yuzunu) (?:\w+ ){0,5}cevir(?:ip|erek|irken)?|"
                   r"omzunun (?:uzerinden|ustunden) (?:\w+ ){0,4}(?:bak|seslen|cevap ver|yanit ver)|"
                   rf"(?:\w+ y?[ae] (?:dogru )?|{_ADDRESS})don|{_TURN_REPLY})\b")
_HEAD_VERB = (r" (?:dogru )?(?:(?:basini|yuzunu) )?"
              r"(?:cevir(?:ip|erek|irken)?|don(?:up|erek|erken)?|bak|seslen|cevap ver|yanit ver)\b")
_NO_TURN = re.compile(r"\b(?:donme\w*|cevirme\w*|kipirdama|fisilda\w*|kisik sesle|kiligin[ad]\w*)\b")
_WINDOW = re.compile(r"\bpencere(?:ye|nin yanina) (?:dogru )?(?:yuru(?:rken|yerek|yup)?|"
                     r"ilerle(?:yerek|rken)?|git|giderken|yaklas(?:arak|irken)?)\b")
_CROSS = re.compile(
    r"\b(?:(?P<window>pencereye|cama|(?:pencerenin|camin) (?:yanina|onune))|"
    r"(?P<door>kapiya|kapinin (?:yanina|onune)|(?:dis|sokak|giris|bahce|balkon|oda|salon|mutfak|koridor) kapisina)|"
    r"(?P<side>sola|saga)|"
    r"(?P<partner>ona|yanina|karsindakine|muhatabina)) "
    r"(?:(?:dogru|kadar) )?(?:(?:usulca|hizla|aceleyle|temkinli|agir agir|yavasca|yavas yavas|"
    r"adim adim|(?:agir|kucuk|hizli|yavas) adimlarla) )?"
    r"(?:yuru(?:r|rken|yerek|yup)?|ilerle(?:r|rken|yerek|yip)?|git|gider(?:ken)?|"
    r"yaklas(?:ir|arak|irken|ip)?|birkac adim at(?:ar|arken|arak|ip)?)\b")
_NO_WALK = re.compile(r"\b(?:kafanda|dusun\w*|hayalen|rolu|olsa\w*|yurudugunu|"
                      r"ilerleme\w*|uzaklasma\w*|kalmis|yerinden|adim atmadan|"
                      r"geriye donuk|yurumus\w*|anims\w*|yapma\w*)\b")
_BEHIND = re.compile(r"\b(?:(?:arkani|sirtini|arkasini) don(?:erek|up|erken)?|"
                     r"(?:arkaya|geriye) don(?:erek|up|erken)?)\b")
_TOWARD = r" (?:dogru )?(?:yuruyup|yuruyerek|adim adim|bir adim|biraz) yaklas(?:ip|irken|arak)?\b"
_BEND = re.compile(r"\b(?:(?:yere|asagi|kitaplara|masaya) (?:dogru )?egil(?:erek|ip|irken)?|"
                   r"egilerek (?:aceleyle )?(?:ozur dile|konus|soyle|sor|seslen))\b")
_LOOK = re.compile(r"\b(?:(?:basini|yuzunu|bakisi(?:ni)?) )?"
                   r"(pencereye|rafa|kitapliga|masaya|aynaya) (?:dogru )?"
                   r"(?:cevir|yonelt|don|bak)(?:erek|ip|up|erken|arken|arak)?\b")
_PLACES = {"pencereye": "pencere", "rafa": "raf", "kitapliga": "kitaplık",
           "masaya": "masa", "aynaya": "ayna"}
_STILL = re.compile(r"\b(?:yerinde kal|hareket etme|yurume\w*|adim atma\w*|egilme\w*|"
                    r"bakma\w*|yoneltme\w*|gitme\w*|kalkmadan|yaklasma\w*|donmeden|"
                    r"yurudugunu|anlat\w*|hatirla\w*|aktar\w*|diye|emret\w*|taklit\w*)\b")
_UNNAMED_HEAD = re.compile(rf"\b(?:(?:basini|yuzunu) (?:{_ADDRESS})?cevir(?:ip|erek|irken)?|"
                           rf"omzunun (?:uzerinden|ustunden) (?:{_ADDRESS})?(?:bak|seslen|cevap ver|yanit ver)|"
                           rf"{_ADDRESS}(?:don|{_TURN_REPLY})|^{_TURN_REPLY})\b")


def linked_stage(left, right, *, tracked=False):
    """A narrated cutaway can continue the same room without carrying dialogue emotion."""
    if left.get("space") != right.get("space") or left.get("ambience") != right.get("ambience"):
        return False
    if radio_emotion.linked(left, right):
        return True
    if right.get("continues") is not True or not left["lines"] or not right["lines"]:
        return False
    previous, first = left["lines"][-1], right["lines"][0]
    return (any(item.get("speaker") == "N" or (tracked and item.get("perspective") == "narration")
                for item in (previous, first))
            and all(item.get("action_frame") != "reported" and item.get("perspective") != "inner"
                    for item in (previous, first))
            and not radio_emotion.TIME_JUMP.search(plain(first["text"])))


def links(script):
    scenes = script["scenes"]
    tracked = script.get("room_tracking_style") == TRACKING_STYLE
    return {i for i, (left, right) in enumerate(pairwise(scenes), 2) if linked_stage(left, right, tracked=tracked)}


def _listener(line, cast, members, cue, *, head=False):
    """An explicit addressee also works when a third person is in the room."""
    verb = _HEAD_VERB if head else _NAME_VERB
    named = {slot for slot in members if slot != line["speaker"] and cast.get(slot)
             for name in (cast[slot].get("name"), *(cast[slot].get("aliases") or []))
             if name and re.search(r"\b" + re.escape(plain(name)) + r" ?y?[ae]" + verb, cue)}
    if head and not named:
        # An unknown person or object (e.g. the window) must not silently become
        # the only other member of the cast.
        if not _UNNAMED_HEAD.search(cue) or re.search(r"\b\w+ y?[ae]" + verb, cue):
            return None
    spoken = radio_address._vocatives(line["text"], cast)
    if named and spoken and spoken != named:
        return None
    partner = next(iter(named)) if len(named) == 1 else None
    if not named:
        partner = radio_address.listener(line, cast, members)
    return (cast.get(partner) or {}).get("name")


def _facing(line, cast, members, cue):
    """Read only the local stage direction, never a request in the spoken words."""
    if (_VETO.search(cue) or _NO_TURN.search(cue) or radio_address._GROUP.search(plain(line["text"]))
            or line.get("movement") == "still"):
        return None
    clauses = [plain(part) for part in re.split(r"[.!?;,]", line["direction"])]
    turns = [part for part in clauses if _HEAD.search(part)]
    if len(turns) != 1 or len(_HEAD.findall(turns[0])) != 1:
        return None
    partner = _listener(line, cast, members, turns[0], head=True)
    if partner:
        return partner, turns[0]


def _crossing(line, cue, cast, members):
    """One unambiguous walk by the speaker. Never mine spoken dialogue for a route."""
    hits = list(_CROSS.finditer(cue))
    if len(hits) > 1:
        return
    kind = line.get("movement")
    if hits:
        hit = hits[0]
        route = {"window": "to_window", "door": "to_door", "partner": "approach",
                 "side": "left" if hit["side"] == "sola" else "right"}[hit.lastgroup]
        if kind and kind != route:
            return
        if hit["partner"]:
            if len(members) != 2 or line["speaker"] not in members:
                return
            partner = next(iter(members - {line["speaker"]}))
            name = (cast.get(partner) or {}).get("name")
            if not name:
                return
            line["_approach_to"] = name
        line["movement"] = route
        line["_on_foot"] = True
    elif kind in ("to_window", "to_door") and not (_HEAD.search(cue) or _LOOK.search(cue)
            or re.search(r"\b(?:bak\w*|don\w*|seslen\w*|goz\w*|izle\w*)\b", cue)):
        # These two explicit script marks denote a walk even if the direction
        # contains only an acting note. A look or a named object is not a walk.
        line["_on_foot"] = True
    line["_paced"] = True


def _movement(line, row, cue, cast, members):
    """Use the actor's local stage direction only, never words spoken to another person."""
    if (line.get("movement") not in (None, "approach") or row.get("_directed_motion") or row.get("_attention")
            or (row.get("boundary") == "tahmini" and not line.get("_blocking"))
            or _VETO.search(cue) or _NO_TURN.search(cue)
            or _STILL.search(cue) or radio_address._QUOTED.search(line["direction"])
            or (line.get("physical_beat") and not radio_physical.posture(line["physical_beat"])) or line.get("sound_beat")):
        return
    if "yaklas" in cue:
        targets = {cast[s]["name"] for s in members if s != line["speaker"] and (cast.get(s) or {}).get("name")
                   for name in (cast[s]["name"], *(cast[s].get("aliases") or ()))
                   if name and re.search(r"\b" + re.escape(plain(name)) + r" ?y?[ae]" + _TOWARD, cue)}
        if not targets and re.search(r"\b(?:ona|yanina|karsindakine|muhatabina)" + _TOWARD, cue):
            if len(members) != 2:
                return
            other = next(iter(members - {line["speaker"]}))
            if (cast.get(other) or {}).get("name"):
                targets.add(cast[other]["name"])
        if len(targets) == 1:
            line["movement"] = "approach"
            line["_approach_to"] = targets.pop()
            return
    if line.get("movement"):
        return
    if _WINDOW.search(cue):
        line["movement"] = "to_window"
        return
    targets = _LOOK.findall(cue)
    back, bend = _BEHIND.search(cue), _BEND.search(cue)
    if len(targets) + bool(back) + bool(bend) != 1:
        return
    line["movement"] = "bend" if bend else "turn_away"
    if targets:
        line["_look_at"] = _PLACES[targets[0]]


def stage(script, rows, voice, pauses, continuous):
    # Keep audio dependencies out of the plan-only CLI.
    import radio_joint
    import radio_motion

    enabled = script.get("distance_style") == STYLE
    facing = enabled and script.get("facing_style") == FACING_STYLE
    movement = enabled and script.get("movement_style") == MOVEMENT_STYLE
    blocking = (movement and script.get("spatial_style") == SPATIAL_STYLE
                and script.get("blocking_style") == BLOCKING_STYLE)
    walking = blocking and script.get("walking_style") == WALKING_STYLE
    environment = voice is not None and script.get("environment_style") == radio_soundscape.ENVIRONMENT_STYLE
    cast = script.get("cast") or {}
    lines, listeners = [], {}
    adjoining = None
    for number, scene in enumerate(script["scenes"], 1):
        if number not in continuous or scene.get("continues") is not True:
            adjoining = None
        if scene.get("adjoining_space") in radio_soundscape.INTERIORS:
            adjoining = scene["adjoining_space"]
        members = {t.get("speaker") for t in scene["lines"] if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        for original in scene["lines"]:
            line = dict(original, direction=radio_emotion._parts(original, script)[1])
            line.pop("_facing", None)
            line.pop("_look_at", None)
            line.pop("_approach_to", None)
            line.pop("_adjoining", None)
            line.pop("_blocking", None)
            line.pop("_on_foot", None)
            line.pop("_paced", None)
            row = rows[len(lines)]
            lines.append(line)
            if script.get("room_tracking_style") == TRACKING_STYLE and row["mode"] == "scene":
                row["_limit_room"] = True
            if environment and radio_motion.continuity.time_cut(row, line):
                adjoining = None
            if (not enabled or row["mode"] != "scene" or row.get("space") in ("telephone", "none")
                    or row.get("_overlap") or row.get("action_frame") == "reported"):
                continue
            if (radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))):
                if not row.get("_directed_motion"):
                    line["movement"] = "still"
                continue
            cue = plain(line["direction"])
            if (blocking and row.get("reply_alignment") != "uncertain"
                    and (row.get("boundary") != "tahmini" or radio_joint.separated(rows, len(lines)-1))
                    and not row.get("_directed_motion") and not row.get("_attention")
                    and not row.get("_hearing") and not _VETO.search(cue)
                    and not radio_address._QUOTED.search(line["direction"])
                    and not line.get("body_action") and original.get("movement") != "still"
                    and line.get("action_frame") != "reported"):
                line["_blocking"] = True
                # "Yürümeye devam et" is affirmative, unlike "yürüme".
                cue = re.sub(r"\byurumeye devam et\b", "tekrar yuru", cue)
                if (walking and (not line.get("physical_beat") or radio_physical.posture(line["physical_beat"]))
                        and not line.get("sound_beat")
                        and not _STILL.search(cue) and not _NO_TURN.search(cue) and not _NO_WALK.search(cue)):
                    _crossing(line, cue, cast, members)
            if environment:
                if adjoining:
                    line["_adjoining"] = adjoining
                if (line.get("movement") == "to_window" and not row.get("_directed_motion")
                        and (_STILL.search(cue) or _VETO.search(cue)
                             or _LOOK.search(cue) and not (_WINDOW.search(cue) or line.get("_on_foot")))):
                    line["movement"] = "still"
            if movement:
                _movement(line, row, cue, cast, members)
                if not original.get("movement") and line.get("movement"):
                    line["_stage_direction"] = True
            if not line.get("movement") and not _VETO.search(cue):
                matches = [kind for kind, pattern in _STATIC if pattern.search(cue)]
                if len(matches) == 1:
                    line["movement"] = matches[0]
            if facing and not row.get("_directed_motion") and _HEAD.search(cue):
                turn = _facing(line, cast, members, cue)
                line["_facing"] = turn
                listeners[row["line"]] = turn[0] if turn else None
            else:
                listeners[row["line"]] = _listener(line, cast, members, cue)
    radio_motion.plan(rows, lines, voice, pauses, continuous=continuous, listeners=listeners, facing=facing,
                      spatial=enabled and script.get("spatial_style") == SPATIAL_STYLE,
                      room_cast=cast if script.get("room_tracking_style") == TRACKING_STYLE else None)
    if movement and voice is not None:
        for row in rows:
            if row.get("_walk"):
                row["_stride"] = True


def aim(row, kind, start, end, partner, poses, outside, origin_room, *, facing=False):
    """A reply across a doorway carries further without moving the speaker through it."""
    other = poses.get(partner, (0., 0., 0.))
    separated = partner in outside
    if kind in ("approach", "enter_room") and start != end:
        style = "approach"
    elif kind in ("away", "leave_room") and start != end:
        style = "away"
    elif (origin_room or kind in ("next_room", "behind_door")) and not separated:
        style = "room"
    elif separated and not origin_room and kind not in ("next_room", "behind_door"):
        style = "call"
    elif (facing and kind in ("to_door", "to_window") and partner
          and abs(end[1]-other[1]) > abs(start[1]-other[1]) + .20):
        style = "away"
    elif kind in (None, "still", "near", "far", "turn", "face_door"):
        delta = end[1] - other[1]
        if delta > .58:
            style = "far"
        elif delta < -.58:
            style = "call"
        elif min(end[1], other[1]) < -.12 or (partner and min(end[1], other[1]) > .55):
            style = "near"
        else:
            return
    else:
        return
    row["projection"] = {"kind": style}
    if partner:
        row["projection"]["listener"] = partner


def prepare(script):
    """Freeze recording directions once. Use the same pose and door rules as the dry mix."""
    if script.get("distance_style") != STYLE:
        return
    from radio_tone import AMBIENCE_TO_SPACE

    rows, lines = [], []
    for number, scene in enumerate(script["scenes"], 1):
        space = scene.get("space") or AMBIENCE_TO_SPACE.get(scene.get("ambience"), "wood_room")
        for line in scene["lines"]:
            line.pop("projection", None)
            mode = "narration" if line["speaker"] == "N" else line.get("perspective", "scene")
            row = {"line": len(rows)+1, "scene": number, "mode": mode, "space": line.get("space") or space,
                   "name": line.get("character") or line["speaker"],
                   **{slot: line.get(slot, "none") for slot in ("before", "during", "after")}}
            if rows and rows[-1]["scene"] == number and (lines[-1].get("pause_ms") or 0) < 0:
                rows[-1]["_overlap"] = row["_overlap"] = True
            lines.append(line)
            rows.append(row)
    radio_context.apply(script, rows, {})
    stage(script, rows, None, None, links(script))
    for line, row in zip(lines, rows, strict=True):
        if "projection" in row:
            line["projection"] = row["projection"]
