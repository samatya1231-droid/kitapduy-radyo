"""A window reveals the same exterior continuously, independently of voices and score."""
import re
import wave

import numpy as np

import radio_actions
import radio_alignment
import radio_continuity
import radio_distance
import radio_emotion
import radio_motion
import radio_soundscape as sound
from radio_reaction import plain
from radio_score import SR

# Explicit staging takes precedence. Only a small set of affirmative physical verbs
# can trigger a change from prose. Turkish dialogue in the past is often testimony.
_OBJECT = r"\b(?:pencereyi|cami|pencere kanadini) (?:yavasca |hafifce |biraz |usulca )?"
_VERB = re.compile(_OBJECT + r"(acti[mkn]?|aciyor(?:um|uz)?|araladi[mkn]?|araliyor(?:um|uz)?|"
                   r"kapatti[mkn]?|kapatiyor(?:um|uz)?|orttu[mkn]?|ortuyor(?:um|uz)?)\b")
_STAGE = re.compile(_OBJECT + r"(ac|arala|kapat|ort)(?:arken|erken|rken|ip|up|yip|arak|erek|yarak)?\b")
_VETO = re.compile(r"\b(?:hayal\w*|gozumde|sanki|hatir\w*|dun|gibi|eskiden|tutanak\w*|"
                   r"ifadesine|anlatti\w*|olabilir|olsaydi|keske|farz|yapma|taklit\w*|"
                   r"demisti|diye|derken|bahset\w*|dusun\w*|acma\w*|kapatma\w*|aralama\w*|"
                   r"emret\w*|isti\w*|soyle\w*|anlat\w*|eger|belki|gozunde)\b")
_LEVEL = {"close": 0., "ajar": .37, "open": 1.}


def _kind(match):
    verb = match[1]
    if verb.startswith("ac") and "biraz" in match[0]:
        return "ajar"
    return "open" if verb.startswith("ac") else "ajar" if verb.startswith("aral") else "close"


def _action(script, line, row, pause):
    if (row.get("action_frame") == "reported" or line.get("action_frame") == "reported"
            or row["mode"] == "inner" or row.get("_overlap") or row.get("space") == "telephone"
            or row.get("boundary") == "tahmini"):
        return None
    text = plain(line["text"])
    cue = radio_emotion._parts(line, script)[1]
    direction = plain(cue)
    mentions = re.search(r"\b(?:pencere\w*|cam(?:i|a|in|dan|da)?)\b", text)
    if mentions and ("?" in line["text"] or _VETO.search(text)):
        return None
    staged = list(_STAGE.finditer(direction))
    verbs = list(_VERB.finditer(text))
    if ("pencere" in direction or "cami" in direction) and (
            "?" in cue or _VETO.search(direction)
            or not (staged or verbs) and re.search(r"\b(?:bak\w*|izle\w*|yuru\w*|yaklas\w*)\b", direction)):
        return None
    if len(verbs) > 1 or len(staged) > 1:
        return None
    if verbs and not radio_actions.visible(line["text"], *verbs[0].span()):
        return None
    if verbs and row["mode"] != "narration" and "iyor" not in verbs[0][1] and "uyor" not in verbs[0][1]:
        return None
    if not verbs and mentions:
        # A spoken request, an intention or a hypothetical is not a physical action.
        return None
    choices = {_kind(m) for m in staged + verbs}
    if line.get("window") in sound.WINDOW:
        choices.add(line["window"])
    if len(choices) != 1:
        return None
    state = choices.pop()
    a, b = row["start_frame"], row["end_frame"]
    move = row.get("motion", {})
    at = a + move["end"] if move.get("kind") == "to_window" else a
    if verbs:
        pos = verbs[0].start(1)
        hit = radio_alignment.locate(row, pos)
        at = max(at, hit if hit is not None else a + round((b-a)*pos/max(1, len(text))))
    elif at == a and not re.search(r"\b(?:once|basinda|hemen)\b", direction):
        at = pause(a, b)
    return at, state, row


def _track_distance(room, line, row):
    """A single exterior follows the first arrival and the last departure."""
    if (not radio_continuity.present(row)
            or (row.get("boundary") == "tahmini" and not (row.get("motion") or {}).get("verified_edges"))
            or line.get("action_frame") == "reported"):
        return
    near = room["near"]
    was_near = bool(near)
    start, end = row["start_frame"], row["end_frame"]
    if row["mode"] == "narration":
        if radio_continuity.time_cut(row, line):
            near.clear()
        for note in row.get("stage_notes", ()):
            if note["kind"] in ("narrated_exit", "narrated_entry"):
                near.discard(note["actor"])
        end = min(end, start + round(.6*SR))
    else:
        move = row.get("motion") or {}
        actor = row.get("name")
        kind = move.get("kind")
        if not actor or kind not in radio_motion.TRAVEL | {"next_room", "behind_door"}:
            return
        end = min(end, start + move["end"])
        start += move["start"]
        if end-start < .18*SR:
            return
        if kind == "to_window" or (kind == "approach" and move.get("toward") in near):
            near.add(actor)
        else:
            near.discard(actor)
    if was_near != bool(near) and end > start:
        room["moves"].append((row, start, end, bool(near)))


def _rooms(script, rows, locations, pause):
    """Group explicitly continuous interiors on the same cuts as the ambience renderer."""
    linked = radio_distance.links(script)
    index = cursor = 0
    room = None
    for i, (scene, (bed, length)) in enumerate(zip(script["scenes"], locations, strict=True), 1):
        start, cursor = cursor, cursor + length
        group = rows[index:index+len(scene["lines"])]
        index += len(group)
        outside = scene.get("outside")
        if (not room or i not in linked or scene.get("continues") is not True
                or (outside and room["outside"] and outside != room["outside"])):
            if room:
                yield room
            room = dict(start=start, bed=bed, outside=None, actions=[], rows=[], moves=[], near=set())
        room["end"] = cursor
        space = scene.get("space") or ("wood_room" if bed == "room" else None)
        if space not in radio_motion.INDOORS or bed not in ("room", "rain"):
            continue
        if outside in sound.OUTSIDE:
            room["outside"] = outside
        room["rows"].extend(group)
        for line, row in zip(scene["lines"], group, strict=True):
            if script.get("environment_style") == sound.ENVIRONMENT_STYLE:
                _track_distance(room, line, row)
            if change := _action(script, line, row, pause):
                room["actions"].append(change)
    if room:
        yield room


def _ramp(points, at, stop, target):
    # Short raised cosines without a switch click at either end of the walk.
    initial = points[-1][1]
    for i in range(17):
        t = (1-np.cos(np.pi*i/16))/2
        points.append((at+round(i*(stop-at)/16), (1-t)*initial+t*target))


def _transitions(room):
    """An initial closing implies that we first heard an open window."""
    start, end = room["start"], room["end"]
    actions = sorted(room["actions"], key=lambda item: item[0])
    if not actions:
        return [(start, 0.)], []
    state = "open" if actions[0][1] == "close" else "close"
    points = [(start, _LEVEL[state])]
    changes = []
    for at, target, row in actions:
        if state == target or at < points[-1][0] or end-at < .18*SR:
            continue
        stop = min(end, at + round((.48 if target == "close" else .72)*SR))
        changes.append((row, at, stop, target, state == "close" or target == "close"))
        _ramp(points, at, stop, _LEVEL[target])
        state = target
    return points, changes


def _surface(bed, room, render):
    """Keep indoor room tone intact. A pre-existing rain track is never doubled."""
    start, end = room["start"], room["end"]
    rain = room["bed"] == "rain"
    name = room["outside"]
    if rain:
        exterior = bed[start:end].copy()
    elif name == "rain":
        exterior = render([("rain", end-start)])
    elif name == "street":
        exterior = np.zeros(end-start, np.float32)
    else:
        return None, None
    if name == "street":
        try:
            loop = sound._crowd(True)
        except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
            if not rain:
                return None, None
        else:
            for i, block in enumerate(sound.street_blocks(loop, start, end)):
                exterior[i*SR:i*SR+len(block)] += block * (.63 if rain else 1.)
            return exterior, "rain_street" if rain else "street"
    return exterior, "rain"


def shape(bed, script, rows, locations, render, voice, find_pauses):
    if script.get("window_style") != sound.WINDOW_STYLE:
        return

    def pause(a, b):
        # Avoid making an unspecified movement sound like a change of microphone
        # on the first word of a new actor. Only use a nearby clause break.
        gaps = find_pauses(voice[a:min(b, a+3*SR)], min_ms=230)
        return next((a+left for left, right in gaps if .42*SR <= left <= 2.4*SR), a)

    kernel = np.hanning(25).astype(np.float32)
    kernel /= kernel.sum()
    for room in _rooms(script, rows, locations, pause):
        points, changes = _transitions(room)
        if not changes and not room["moves"]:
            continue
        exterior, outside = _surface(bed, room, render)
        if outside is None:
            continue
        start, end = room["start"], room["end"]
        for row in room["rows"]:
            row["_window_bed"] = True
        for row, at, stop, target, latch in changes:
            row["_window"] = (at, stop, target, outside, latch)
        distance = [(start, 0.)]
        for row, at, stop, near in room["moves"]:
            motion = row.get("motion") or {}
            if "rest" in motion:
                # The exterior stops coming closer when the actor pauses.
                a, b = motion["rest"]
                mid = radio_motion.travel_phase(motion, np.array([a]))[0]
                value = float(mid if near else 1.-mid)
                _ramp(distance, at, row["start_frame"]+a, value)
                distance.append((row["start_frame"]+b, value))
                _ramp(distance, row["start_frame"]+b, stop, float(near))
            else:
                _ramp(distance, at, stop, float(near))
            state = "near" if near else "away"
            if row["mode"] == "narration":
                state = "reset"
            row["_window_distance"] = (at, stop, state, outside)
        dist_times, dist_levels = zip(*distance)
        if not changes and outside == "rain_street":
            exterior -= bed[start:end]
        # Preserve the phase of the same street/rain take through every change.
        # Overlapping filter margins keep one-second block boundaries inaudible.
        times, levels = zip(*points)
        for a in range(start, end, SR):
            b = min(end, a+SR)
            frames = np.arange(a, b)
            alpha = np.interp(frames, times, levels)
            # Rain already fades in/out at the episode edges. Blending dry rain
            # back there would briefly reopen a closed window in the last pause.
            fade = np.ones(b-a, np.float32)
            if start or room["bed"] != "rain":
                fade = np.minimum(fade, (frames-start)/(.42*SR))
            if end < len(bed) or room["bed"] != "rain":
                fade = np.minimum(fade, (end-1-frames)/(.42*SR))
            near = np.interp(frames, dist_times, dist_levels) if room["moves"] else 0.
            if not changes and room["bed"] == "rain":
                # Leave existing rain intact. Only the added street is behind glass.
                bed[a:b] += fade * (.36*near*bed[a:b])
                if outside == "rain":
                    continue
            source = exterior[a-start:b-start]
            left, right = max(start, a-12), min(end, b+12)
            soft = np.convolve(exterior[left-start:right-start], kernel, "same")[a-left:b-left]
            heard = .38*soft*(1-alpha) + 1.35*source*alpha
            if room["moves"]:
                # A little more detail through the glass, less gain if already open.
                heard += near * ((.11*soft + .07*source)*(1-alpha) + .26*source*alpha)
            if room["bed"] == "rain":
                # Fade a second exterior layer at file edges after the filter tail.
                if outside == "rain_street":
                    heard *= np.minimum(1., np.minimum(frames, len(bed)-1-frames)/(.42*SR))
                if changes:
                    heard -= bed[a:b]
            bed[a:b] += fade * heard


def mix(mix, rows, events, lead):
    """Stamp the final MP3 clock. Use a quiet handle on the window side of the room."""
    for row in rows:
        if row.get("_window_distance"):
            at, stop, state, outside = row["_window_distance"]
            events.append(dict(line=row["line"], when="window_distance", state=state, outside=outside,
                               start_ms=round((lead+at)*1000/SR), end_ms=round((lead+stop)*1000/SR)))
        if not row.get("_window"):
            continue
        at, stop, state, outside, latch = row["_window"]
        event = dict(line=row["line"], when="window", state=state, outside=outside,
                     start_ms=round((lead+at)*1000/SR), end_ms=round((lead+stop)*1000/SR))
        radio_alignment.mark(event, row, at, lead)
        events.append(event)
        if not latch or row.get("_actions") or row.get("_details") or row.get("during", "none") != "none":
            continue
        try:
            handle = radio_actions._sample("latch")
        except (OSError, ValueError, EOFError, wave.Error):
            continue
        length = min(stop-at, round(.36*SR), len(handle))
        if not length:
            continue
        sample = handle[-length:] if state == "close" else handle[:length]
        pos = lead + (stop-length if state == "close" else at)
        edges = np.minimum(np.arange(length), np.arange(length)[::-1])
        contact = sample * np.minimum(edges/(.034*SR), 1)
        mix[pos:pos+length] += contact[:, None] * np.array([.19, .31])
