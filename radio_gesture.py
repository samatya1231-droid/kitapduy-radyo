"""Quiet, actor-local clothing and seat contacts on the edited dialogue clock."""
import re
import wave

import numpy as np

import radio_alignment
import radio_continuity
import radio_emotion
import radio_foley
import radio_motion
import radio_physical
from radio_actions import visible, words
from radio_director import entries
from radio_score import SR, seed

_SOFT = r"(?:(?:usulca|yavasca|agir agir|sessizce|biraz|hafifce|aceleyle|hizla) )?"
_SIT = r"(?:koltuga|koltug(?:um|un)a|sandalyeye|sandalye(?:m|sin)e|kanepeye|tabureye|karsima|yanima)"
_RISE = r"(?:koltuktan|koltug(?:um|un)dan|sandalyeden|sandalye(?:m|sin)den|kanepeden|tabureden)"
_SLEEVE = r"(?:ceket(?:imin|inin)|palto(?:mun|sunun)|gomleg(?:imin|inin)) (?:yakasini|kolunu|kollarini)"
_CLOTHES = rf"(?:ceket(?:imi|ini)|palto(?:mu|sunu)|gomleg(?:imi|ini)|yaka(?:mi|ni|sini)|{_SLEEVE})"
_ACTIONS = (
    # Require both a specific object and a physical verb. A bare 'otur' is a request.
    ("sit", _SIT, r"otur(?:dum|du|uyorum|uyor|up|urken)", r"otur(?:up|urken)?"),
    ("rise", _RISE, r"(?:kalk(?:tim|ti|iyorum|iyor|ip|arken)|dogrul(?:dum|du|uyorum|uyor|up|urken))",
     r"(?:kalk(?:ip|arken)?|dogrul(?:up|urken)?)"),
    ("adjust", _CLOTHES, r"duzelt(?:tim|ti|iyorum|iyor|ip|irken)", r"duzelt(?:ip|irken)?"),
    ("adjust", r"yaka(?:mi|ni|sini)", r"kaldir(?:dim|di|iyorum|iyor|ip|irken)", r"kaldir(?:ip|irken)?"),
)
_PATTERNS = [(kind, re.compile(rf"\b({obj}) {_SOFT}({verb})\b"), stage)
             for kind, obj, spoken, directed in _ACTIONS
             for verb, stage in ((spoken, False), (directed, True))]
_UNREAL = re.compile(r"\b(?:dun|eskiden|o gun|o zaman|gecen \w+|hatir\w*|anlat\w*|"
                     r"ifadesine|tutanaga|keske|hayal\w*|ruya\w*|gibi|sanki|neredeyse|az kalsin|"
                     r"farz|iste\w*|dedi\w*|diye|taklit\w*|emret\w*|demisti|mi|mu|"
                     r"desin|deyin|dersin|soyle\w*|olabil\w*|olsa\w*|eger|dusun\w*)\b")
_CONFLICTS = {"chair", "chair_sit", "cloth", "cloth_drop", "leather", "creak", "creaky_floor", "spring"}


def _read(script, row, line):
    """A staged direction belongs to the speaker. A narrator may describe someone else."""
    if (not radio_continuity.present(row) or line.get("action_frame") == "reported"
            or row.get("boundary") == "tahmini" or row.get("motion", {}).get("kind") in
            ("behind_door", "next_room", "leave_room")):
        return
    narrated = row["mode"] == "narration"
    raw = line["text"] if narrated else radio_emotion._parts(line, script)[1]
    text = words(raw)
    hits = [(kind, match) for kind, pattern, stage in _PATTERNS if stage != narrated
            for match in pattern.finditer(text)]
    if len(hits) != 1:
        return
    kind, match = hits[0]
    if kind != "adjust" and row.get("space") not in radio_motion.INDOORS:
        return
    # Test the actual clause, not a question later in a long monologue.
    clause = next((s for s in re.split(r"[.!?;…]", raw) if match[0] in words(s)), None)
    if (not clause or _UNREAL.search(words(clause)) or not visible(raw, *match.span())
            or any(c in raw for c in '«»“”"')):
        return
    if not narrated and re.search(r"\b(?:otur\w*|kalk\w*|duzelt\w*)\b", words(line["text"])):
        return
    return kind, match, text


def _actor(row, match, text, homes):
    if row["mode"] == "scene" or match[2].endswith("m"):
        return row["name"]
    named = [name for name in homes if re.search(
        r"\b" + re.escape(words(name)) + r" (?:sonra |agir agir |yavasca |usulca )?$", text[:match.start()])]
    if len(named) == 1:
        return named[0]
    if match[2].endswith(("ip", "up", "ken")) and match[1] in (
            "yakami", "ceketimi", "paltomu", "gomlegimi", "koltuguma", "koltugumdan"):
        return row["name"]
    if match[1] in ("karsima", "yanima") and row["name"] in homes and len(homes) == 2:
        return next(name for name in homes if name != row["name"])
    # Avoid assigning an unidentified third person to the narrator.
    return None


def _sound(kind, variant, upholstered):
    """Shape short fragments of the bundled recordings, without changing the cached samples."""
    parts = []

    def add(name, index, delay, level, *, start=0., duration=None, speed=1., smooth=1):
        take = radio_foley.read_sample(name, index % len(radio_foley.INDEX[name]))
        end = round((start+duration)*SR) if duration else len(take)
        take = take[round(start*SR):end]
        if not len(take):
            return
        piece = np.interp(np.arange(0, len(take), speed), np.arange(len(take)), take)
        if smooth > 1:
            kernel = np.hanning(smooth)
            piece = np.convolve(piece, kernel/kernel.sum(), mode="same")
        edge = np.minimum(np.arange(len(piece)), np.arange(len(piece))[::-1])
        piece *= np.sin(np.minimum(1, edge/(.024*SR))*np.pi/2)**2
        parts.append((round(delay*SR), piece*level))

    rate = (.92, 1., .95, .88)[variant % 4]
    if kind == "adjust":
        # Two short swishes, no buckle or impact.
        add("leather", 1, 0, .47, speed=rate*.91, smooth=5)
        add("leather", 0, .16 + .015*(variant % 3), .32, speed=rate*.86, smooth=5)
    else:
        sitting = kind == "sit"
        add("cloth", variant, .0 if sitting else .095, .43, duration=.366, speed=rate, smooth=7)
        add("leather", 1, .06 if sitting else .23, .32, speed=rate, smooth=5)
        if sitting:
            add("cloth_drop", variant, .19, .55, speed=.89)
            add("plank", variant, .204, .22 if upholstered else .32, speed=.83)
        # Isolate a short wooden flex. Avoid the heel strikes later in the floor recordings.
        take, start, length = [(0, .043, .224), (1, .425, .224), (2, .039, .206)][variant % 3]
        add("creaky_floor", take, .229 if sitting else .0, .27 if upholstered else .39,
            start=start, duration=length, speed=rate*(.88 if sitting else .94), smooth=9)
    clip = np.zeros(max(at+len(piece) for at, piece in parts), np.float32)
    for at, piece in parts:
        clip[at:at+len(piece)] += piece
    return clip * min(1., .10/max(1e-5, float(np.max(np.abs(clip)))))


def _anchor(row, match, text, length, voice, pauses):
    a, b = row["start_frame"], row["end_frame"]
    if b-a < length:
        return
    if row["mode"] == "narration":
        # A contact near the end of the verb survives the speech ducking.
        at = radio_alignment.locate(row, match.start(2), progress=1., tail_ms=0)
        if at is None:
            at = a + round((b-a)*match.end(2)/len(text))
        gaps = pauses(voice[a:b], min_ms=125, thresh_db=-41)
        stop = next((a+u for u, v in gaps if -.09*SR <= a+u-at <= .17*SR), at)
        # Place the rustle across the syllable boundary, never in the next phrase.
        start = max(a, min(stop-round(.105*SR), b-length))
        hit = row.get("_hits", {}).get(at)
        if hit and start < hit[1] - round(.15*SR):
            return
        if hit:
            row["_hits"][start] = hit
        return start
    gaps = pauses(voice[a:b], min_ms=165, thresh_db=-42)
    options = [(u, v) for u, v in gaps if .23*SR < u < 3.6*SR and u+length <= b-a]
    if options:
        u, v = max(options, key=lambda span: min(span[1]-span[0], length))
        return a + u + max(0, (v-u-length)//2)


def plan(script, rows, lines, voice, pauses, direction, continuous):
    """One small sound at most per line, preserving authored effects and spatial continuity."""
    if script.get("gesture_style") != radio_physical.GESTURE_STYLE:
        return
    homes = {}
    for row in rows:
        if row["mode"] == "scene" and row.get("space") != "telephone":
            pan = row.get("dialogue_contrast", {}).get("pan", row.get("_seat", 0.))
            homes.setdefault(row["scene"], {}).setdefault(row["name"], pan)
    skipped = {e["line"] for e in entries(direction, "effects")
               if e.get("distance") == "skip" and isinstance(e.get("cue"), str) and e["cue"] in _CONFLICTS}
    series = script.get("series_cast", script.get("title", ""))
    scene = None
    pose, seats = {}, {}
    last = -10*SR
    for row, line in zip(rows, lines, strict=True):
        cut = radio_continuity.time_cut(row, line)
        if cut or (scene != row["scene"] and row["scene"] not in continuous):
            pose, seats = {}, {}
            last = -10*SR
        scene = row["scene"]
        actors = homes.get(scene, {})
        for name, pos in actors.items():
            seats.setdefault(name, pos)
        if row["mode"] == "scene" and row.get("motion"):
            x = radio_motion.curve(row, np.array([row["motion"]["end"]]))[0][0]
            seats[row["name"]] = round(float(x), 3)
            if row["motion"]["kind"] in radio_motion.TRAVEL:
                pose.pop(row["name"], None)
        action = _read(script, row, line)
        if not action:
            continue
        kind, match, text = action
        actor = _actor(row, match, text, actors)
        if actor and kind != "adjust":
            if pose.get(actor) == kind:
                continue
            pose[actor] = kind
        if (row["line"] in skipped or row.get("_directed_cues") or row.get("_window")
                or row.get("_hearing")
                or row.get("_actions") or row.get("_details") or row.get("_walk")
                or row.get("during", "none") != "none"
                or {row.get("before"), row.get("after")} & _CONFLICTS):
            continue
        variant = seed(series, scene, row["line"], kind, actor) % 12
        try:
            clip = _sound(kind, variant, match[1].startswith(("koltu", "kanepe")))
        except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
            continue
        at = _anchor(row, match, text, len(clip), voice, pauses)
        if at is None or at-last < 2.2*SR:
            continue
        last = at
        pan = seats.get(actor, 0.)
        distance = "near"
        if actor == row["name"] and row.get("motion"):
            x, depth, _ = radio_motion.curve(row, np.array([at-row["start_frame"]]))
            pan = round(float(x[0]), 3)
            if depth[0] > .4:
                distance = "far"
        row["_gesture"] = dict(gesture=kind, actor=actor, pan=[pan, pan])
        row["_details"] = [("fabric_" + kind, at, clip, variant, distance, "gesture")]
