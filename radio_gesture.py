"""Quiet, actor-local clothing and seat contacts on the edited dialogue clock."""
import re
import wave

import numpy as np

import radio_alignment
import radio_address
import radio_continuity
import radio_emotion
import radio_foley
import radio_joint
import radio_motion
import radio_physical
from radio_actions import visible, words
from radio_director import entries
from radio_profiles import BODY_ACTIONS
from radio_score import SR, seed

_SOFT = r"(?:(?:usulca|yavasca|agir agir|sessizce|biraz|hafifce|aceleyle|hizla) )?"
_SIT = r"(?:koltuga|koltug(?:um|un)a|sandalyeye|sandalye(?:m|sin)e|kanepeye|tabureye|karsima|yanima)"
_RISE = r"(?:koltuktan|koltug(?:um|un)dan|sandalyeden|sandalye(?:m|sin)den|kanepeden|tabureden)"
_SLEEVE = r"(?:ceket(?:imin|inin)|palto(?:mun|sunun)|gomleg(?:imin|inin)) (?:yakasini|kolunu|kollarini)"
_CLOTHES = rf"(?:ceket(?:imi|ini)|palto(?:mu|sunu)|gomleg(?:imi|ini)|yaka(?:mi|ni|sini)|{_SLEEVE})"
_ACTIONS = (
    # Require both a specific object and a physical verb. A bare 'otur' is a request.
    ("sit", _SIT, r"otur(?:dum|du|uyorum|uyor|up|urken)", r"(?:geri )?otur(?:up|urken)?"),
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

# Local stage directions only. A character telling someone to get dressed is not moving.
_COAT = r"(?:palto(?:nu|sunu|mu)|ceket(?:ini|imi)|mont(?:unu|umu))"
_LACES = r"(?:ayakkabi(?:ni|larini|sini|larimi|mi)|(?:ayakkabi\w* )?bagcik(?:larini|larimi)|bagcigini|bagcigimi)"
_DRESS = {
    "coat_on": re.compile(rf"\b{_COAT} {_SOFT}giy(?:erken|ip|erek)?\b"),
    "coat_off": re.compile(rf"\b{_COAT} {_SOFT}cikar(?:irken|ip|arak)?\b"),
    "laces": re.compile(rf"\b{_LACES} {_SOFT}bagla(?:rken|yip|yarak)?\b"),
}
_BLOCK = re.compile(r"\b(?:durdugun yerde kal|hareket etme|hareketsiz|kipirdama|donme|egilme|dogrulma|"
                    r"giyme\w*|cikarma\w*|baglama\w*|niyet\w*|yapacakmis|sanki|gibi|hayal\w*|hatirla\w*|"
                    r"taklit\w*|dun|eskiden|anlat\w*|degil\w*|baskasina|baskasinin|"
                    r"diye|dedi\w*|demisti|emret\w*|isterken|eger|farz|keske|yapmadan|yapma)\b")


def _body_action(script, row, line, *, resuming=None):
    if (row["mode"] != "scene" or not radio_continuity.present(row) or row.get("space") == "none"
            or line.get("speaker") == "N" or line.get("action_frame") == "reported"
            or line.get("perspective", "scene") != "scene" or row.get("reply_alignment") == "uncertain"
            or any(row.get(k) for k in ("_directed_motion", "_directed_cues", "_attention", "_intentional",
                                        "_hearing", "_window", "_walk", "_actions", "_details", "projection"))
            or any(line.get(k) for k in ("physical_beat", "sound_beat", "projection"))
            or any(row.get(k, "none") != "none" for k in ("before", "during", "after"))):
        return
    raw = radio_emotion._parts(line, script)[1]
    direction = words(raw)
    hits = [kind for kind, pattern in _DRESS.items() for _ in pattern.finditer(direction)]
    if resuming and (line.get("body_action") or hits or line.get("gesture_continues")):
        return  # A fresh action is never a continuation.
    kind = resuming or line.get("body_action") or (hits[0] if len(hits) == 1 else None)
    if not isinstance(kind, str) or kind not in BODY_ACTIONS or (hits and hits != [kind]):
        return
    spoken = words(line["text"])
    if (_BLOCK.search(direction) or radio_address._QUOTED.search(raw)
            or any(pattern.search(spoken) for pattern in _DRESS.values())
            or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(spoken)):
        return
    expected = "bend" if kind == "laces" else "turn_away"
    if line.get("movement") not in (None, expected):
        return
    existing = row.get("motion")
    if existing and (existing["kind"] != expected or existing.get("from_room") or existing.get("body_action")
                     or existing.get("origin") != existing.get("target")):
        return
    return kind


def _contact(row, line, voice, pauses, *, separated=False, returning=False):
    """Use the approved word clock. A separated take can also supply a single audible phrase break."""
    clock = row.get("_clock")
    a, b = row["start_frame"], row["end_frame"]
    hint = line.get("gesture_word")
    if b-a < (.85 if returning else 1.15)*SR:
        return
    tokens = words(line["text"]).split()
    if not tokens:
        return
    if row.get("boundary") == "tahmini" and not clock:
        if not separated:
            return
        # Only a unique match of all dialogue pauses can establish the two
        # edges of this voice. Keep the estimate private to this gesture.
        speech = radio_alignment._speech(voice[a:b])
        spans = radio_alignment._estimate(line["text"], tokens, speech) if speech is not None else None
        if not spans:
            return
        clock = [(None, None, a+left, a+right, "speech") for left, right in spans]
    if clock:
        if (len(tokens) != len(clock) or not a <= clock[0][2] < clock[-1][3] <= b
                or any(p[3] > q[2] for p, q in zip(clock, clock[1:]))):
            return
        if row.get("boundary") == "tahmini" and not separated and any(c[4] != "word" for c in clock):
            return
        if hint is not None:
            if not isinstance(hint, str) or not re.fullmatch(r"[^\W\d_]{2,30}", hint):
                return
            token = words(hint)
            if tokens.count(token) != 1:
                return
            index = tokens.index(token)
        else:
            middle = (clock[0][2]+clock[-1][3])//2
            if returning:
                middle = min(middle, clock[0][2]+round(.72*SR))
            index = min(range(len(clock)), key=lambda i: abs((clock[i][2]+clock[i][3])//2-middle))
        _, _, left, right, source = clock[index]
        return (left+right)//2, (index+1, left, right, source), clock[0][2], clock[-1][3]
    if hint is None and row.get("boundary") in ("tek", "ayrı"):
        gaps = [(u, v) for u, v in pauses(voice[a:b], min_ms=140, thresh_db=-42)
                if u >= .45*SR and b-a-v >= .55*SR and v-u <= .60*SR]
        if len(gaps) == 1:
            u, v = gaps[0]
            return a+(u+v)//2, None, a, b


def _stationary(row, action, start, end, center):
    bend = action == "laces"
    turn = dict(start=start, end=center, toward="bağcık" if bend else "omuz", object=True,
                axis=.66 if bend else .53, listener_pan=None, listener_depth=0.)
    mic = row.get("location_mic")
    seat = row.get("_seat", 0.)
    if not mic and not row.get("shared_room") and row.get("boundary") == "tahmini":
        seat *= .65  # Same neutral position as an unmarked shared take in radio_tone.
    origin = (row.get("motion") or {}).get("origin") or (
        seat, mic["depth"] if mic and not row.get("shared_room") else 0., .34 if mic else 0.)
    return dict(kind="bend" if bend else "turn_away", source="direction",
                body_action=action, start=start, end=end, facing=turn, spatial=True,
                origin=origin, target=origin)


_FINISHED = re.compile(r"\b(?:dogrul\w*|dikles\w*|bitir\w*|tamamla\w*|geri don\w*|ayaga kalk\w*)\b")
_HOLD = re.compile(r"\b(?:egik kal|egilmis halde kal|basin onde kalsin|omzun donuk kalsin)\b")


def _reply(script, rows, lines, i, action, at, voice, pauses):
    """Look ahead only to the actor's first reply. Commit both poses together or neither."""
    row, line = rows[i], lines[i]
    cue = words(radio_emotion._parts(line, script)[1])
    intent = line.get("gesture_continues")
    if intent is False or _FINISHED.search(cue) or not line.get("speaker") or not row.get("name"):
        return
    for j in range(i+1, min(i+4, len(rows))):
        reply, part = rows[j], lines[j]
        gap = reply["start_frame"]-rows[j-1]["end_frame"]
        if (not 0 <= gap <= 1.8*SR or row["scene"] != reply["scene"] or row.get("space") != reply.get("space")
                or reply["mode"] != "scene" or not radio_continuity.present(reply)
                or part.get("action_frame") == "reported" or part.get("speaker") in (None, "", "N")
                or not reply.get("name") or part.get("perspective", "scene") != "scene"
                or reply.get("reply_alignment") == "uncertain"):
            return
        if reply["name"] != row["name"] and part.get("speaker") != line["speaker"]:
            continue
        if (j == i+1 or reply["name"] != row["name"] or part.get("speaker") != line["speaker"]
                or not _body_action(script, reply, part, resuming=action)):
            return
        response = words(radio_emotion._parts(part, script)[1])
        if (intent is not True and not _HOLD.search(cue)
                and not (action == "laces" and re.search(r"\b(?:dogrul|dikles)(?:urken|irken|erek|arak)?\b", response))):
            return
        if _HOLD.search(response) or re.search(r"\b(?:dogrulup|dogrulduktan|ayaga kalkip|diklesip)\b", response):
            return
        timing = _contact(reply, part, voice, pauses, separated=radio_joint.separated(rows, j), returning=True)
        if not timing:
            return
        rise, hit, first, last = timing
        if (not .20*SR <= rise-first <= 2.4*SR or last-rise < .32*SR
                or rise-at > (8. if action == "laces" else 5.5)*SR):
            return
        return reply, rise, hit, last


def synchronize(script, rows, lines, voice, pauses):
    """Reserve one movement on the edited dry track, before voice positioning and foley."""
    if (script.get("gesture_sync_style") not in radio_physical.SYNC_STYLES
            or script.get("gesture_style") != radio_physical.GESTURE_STYLE):
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        action = _body_action(script, row, line)
        if not action:
            continue
        timing = _contact(row, line, voice, pauses, separated=radio_joint.separated(rows, i))
        if not timing:
            continue
        at, hit, first, last = timing
        if at-first < .28*SR or last-at < .20*SR:
            continue
        link = None
        if script["gesture_sync_style"] == radio_physical.SYNC_STYLE:
            link = _reply(script, rows, lines, i, action, at, voice, pauses)
        if not link and last-at < .54*SR:
            continue
        a = row["start_frame"]
        center = at-a
        bend = action == "laces"
        approach, hold, release = (.60, .43, .58) if bend else (.38, .25, .43)
        start = max(first-a, center-round(approach*SR))
        end = min(last-a, center+round((hold+release)*SR))
        motion = row["motion"] = _stationary(row, action, start, end, center)
        if link:
            reply, rise, anchor, finish = link
            motion.update(end=row["end_frame"]-a, continues_to=reply["line"])
            lift = rise-reply["start_frame"]
            stop = lift + min(finish-rise, round(release*SR))
            resumed = reply["motion"] = _stationary(reply, action, 0, stop, 0)
            resumed["resumes_from"] = row["line"]
            resumed["facing"].update(return_start=lift, return_end=stop)
            if anchor is not None:
                reply.setdefault("_hits", {})[rise] = anchor
        else:
            motion["facing"].update(return_start=min(center+round(hold*SR), end-round(.28*SR)),
                                    return_end=end)
        if hit is not None:
            row.setdefault("_hits", {})[at] = hit


def _read(script, row, line):
    """A staged direction belongs to the speaker. A narrator may describe someone else."""
    if (not radio_continuity.present(row) or line.get("action_frame") == "reported"
            or (row.get("boundary") == "tahmini" and not row.get("_posture_rest"))
            or row.get("motion", {}).get("kind") in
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
    rest = row.get("_posture_rest")
    if row.get("boundary") == "tahmini" and not (
            (kind == "sit" and rest["shape"] == "sit") or
            (kind == "rise" and rest["shape"] in ("rise", "rise_brisk"))):
        return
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
    if kind in ("coat_on", "coat_off"):
        # The cloth samples include a hard landing. Use only friction from
        # the leather recordings, with a softer second pass over the sleeve.
        wearing = kind == "coat_on"
        add("leather", variant, 0., .27, speed=rate*(.91 if wearing else .75), smooth=7)
        add("leather", variant+1, .19 if wearing else .16, .20,
            speed=rate*(.73 if wearing else .90), smooth=9)
    elif kind == "laces":
        # A pair of short, lighter pulls between the dip and the rise.
        add("leather", variant, 0., .26, duration=.195, speed=rate*1.20, smooth=5)
        add("leather", variant+1, .24, .22, duration=.18, speed=rate*1.27, smooth=5)
    elif kind == "adjust":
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
    if kind in BODY_ACTIONS:
        # Trim handling rumble and leave the word onset clear.
        low = np.hanning(121)
        clip -= np.convolve(clip, low/low.sum(), mode="same")
        clip *= np.sin(np.minimum(1., np.arange(len(clip))/(.090*SR))*np.pi/2)**2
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
    if (rest := row.get("_posture_rest")) and rest["shape"] in ("rise", "rise_brisk", "sit"):
        # The seat and the change of support share one breath.
        return a+min(rest["left"]+round(.025*SR), b-a-length)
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
        synced = (row.get("motion") or {}).get("body_action")
        if synced:
            if "resumes_from" in row["motion"]:
                continue  # Only the first turn owns the contact sound.
            kind, actor = synced, row["name"]
        else:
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
            clip = _sound(kind, variant, not synced and match[1].startswith(("koltu", "kanepe")))
        except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
            continue
        if synced:
            turn = row["motion"]["facing"]
            at = row["start_frame"]+turn["end"]
            limit = row["motion"]["end"]-turn["end"]
            clip = clip[:limit]
        else:
            at = _anchor(row, match, text, len(clip), voice, pauses)
        if at is None or at-last < (.85 if synced else 2.2)*SR:
            continue
        last = at
        pan = seats.get(actor, 0.)
        distance = "near"
        if actor == row["name"] and row.get("motion"):
            x, depth, _ = radio_motion.curve(row, np.array([at-row["start_frame"]]))
            pan = round(float(x[0]), 3)
            if depth[0] > .4:
                distance = "far"
        track = [pan, pan]
        if synced:
            positions = at-row["start_frame"]+np.array([0, len(clip)])
            track = radio_motion.voice_curve(row, positions)[0].round(3).tolist()
        row["_gesture"] = dict(gesture=kind, actor=actor, pan=track)
        row["_details"] = [("fabric_" + kind, at, clip, variant, distance, "gesture")]
