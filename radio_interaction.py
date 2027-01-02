"""Link a chair, a moving coat and a door to the same actor on the dry timeline."""
import re
import wave

import numpy as np

import radio_address
import radio_continuity
import radio_door
import radio_emotion
import radio_environment
import radio_floor
import radio_foley
import radio_joint
import radio_motion
import radio_physical
import radio_soundscape
from radio_director import entries
from radio_score import SR, apply_space_to_sfx, seed
from radio_wordmarks import words

MS = SR // 1000
_SOFT = r"(?:(?:usulca|yavasca|agir agir|sessizce|hafifce|aceleyle|hizla|birden) )?"
_RISE = re.compile(rf"\b(?:(sandalyeden|sandalyemden|sandalyesinden|masadan|sofradan|ayaga) )?"
                   rf"{_SOFT}(?:kalk(?:ip|arken|arak|ar)?|dogrul(?:up|urken|arak|ur)?)\b")
_SIT = re.compile(rf"\b(sandalyeye|sandalyesine|koltuga|kanepeye|tabureye) {_SOFT}(?:geri )?otur(?:up|urken|ur)?\b")
_DOOR = re.compile(rf"\b(?:kapiyi|(?:dis|sokak|giris|bahce|balkon|oda|salon|mutfak|koridor) kapisini) "
                   rf"{_SOFT}(ac(?:ip|arken|ar)?|kapat(?:ip|irken|ir)?)\b")
_TO_DOOR = re.compile(r"\b(?:kapiya|kapinin (?:yanina|onune)|kapisina)\b")
_UNREAL = re.compile(r"\b(?:sanki|gibi|hayal\w*|taklit\w*|anlat\w*|hatirla\w*|farz|dun|belki|eger|"
                     r"eskiden|degil\w*|diye|dedi\w*|emret\w*|istem\w*|niyet\w*|dusun\w*|"
                     r"hareket etme|yerinde kal|kipirdama|yurume(?:den)?|kalkma\w*|acma\w*|kapatma\w*)\b")
_HEAVY = re.compile(r"\b(?:hizla|aceleyle|birden|sertce|aniden|ofkeyle)\b")
_GENTLE = re.compile(r"\b(?:usulca|sessizce|yavasca|hafifce|agir agir)\b")
_COAT = re.compile(r"\b(?:palto|ceket|mont|etek|pardesu|kaban|yagmurluk|elbise)\w*\b")
_FABRIC = {"cloth", "cloth_drop", "leather", "sleeve", "fabric_adjust", "fabric_coat_on", "fabric_coat_off"}


def prepare(script, rows, lines, plan, continuous):
    """Read stage directions only. Reserve hinges before the existing door state machine runs."""
    if script.get("interaction_style") != radio_physical.INTERACTION_STYLE:
        return
    skip = {e["line"] for e in entries(plan, "effects") if e.get("distance") == "skip"}
    seats = {}
    scene = None
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        row.pop("_interaction", None)
        if (scene != row["scene"] and row["scene"] not in continuous) or radio_continuity.time_cut(row, line):
            seats.clear()
        scene = row["scene"]
        if (not radio_continuity.present(row) or line.get("action_frame") == "reported"
                or row.get("space") not in radio_motion.INDOORS or row.get("line") in skip
                or radio_environment._blocked(row) or row.get("reply_alignment") == "uncertain"
                or row.get("boundary") == "tahmini" and not radio_joint.separated(rows, i)):
            continue
        outside = script["scenes"][scene-1].get("outside")
        item = row["_interaction"] = {"outside": outside if outside in radio_soundscape.OUTSIDE else None}
        if (row["mode"] != "scene" or row["end_frame"]-row["start_frame"] < .75*SR
                or any(row.get(k) for k in ("_directed_cues", "_directed_motion", "_attention", "_hearing",
                                            "reaction", "_actions", "_details", "_omit_steps", "_counted", "_route"))
                or line.get("body_action") or line.get("sound_beat")
                or (line.get("physical_beat") and not radio_physical.posture(line["physical_beat"]))
                or line.get("silent_beat") or line.get("window")
                or row.get("during", "none") not in radio_motion.WALK | {"none"}
                or {row.get("before"), row.get("after")} & (_FABRIC | {"chair", "chair_sit", "floor_creak"})
                or line.get("movement") == "still"):
            continue
        raw = radio_emotion._parts(line, script)[1]
        cue = words(raw)
        if ("?" in raw or _UNREAL.search(cue) or radio_address._QUOTED.search(raw)
                or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(words(line["text"]))):
            continue
        actor = row["name"]
        sit, rise = _SIT.search(cue), _RISE.search(cue)
        if sit and not rise:
            seats[actor] = "chair" if sit[1].startswith("sandalye") else "soft"
            continue
        ordered = _TO_DOOR.search(cue)
        doors = list(_DOOR.finditer(cue))
        if (rise and not sit and (not ordered or rise.start() < ordered.start())
                and (not doors or rise.start() < doors[0].start())):
            prior = seats.get(actor)
            specific = rise[1] and rise[1] != "ayaga"
            if prior not in ("standing", "soft") and (specific or prior == "chair"):
                floor = radio_floor.recent(cue) or row.get("_previous_floor") or radio_floor.ROOMS.get(row["space"])
                item["chair"] = floor or "wood"
            seats[actor] = "standing"
        item.update(fabric=bool(_COAT.search(cue)), force="gentle" if _GENTLE.search(cue)
                    else "firm" if _HEAVY.search(cue) else "normal")
        if (len(doors) != 1 or (ordered and ordered.start() > doors[0].start())
                or line.get("movement") not in (None, "to_door")
                or row.get("after", "none") != "none" or row.get("before") in radio_door.FIXED
                or (ordered or line.get("movement") == "to_door") and row["end_frame"]-row["start_frame"] < 1.75*SR
                or (item.get("chair") and not ordered and line.get("movement") != "to_door")):
            continue
        door = "open" if doors[0][1].startswith("ac") else "shut"
        if (i+1 < len(rows) and rows[i+1]["scene"] == scene
                and rows[i+1].get("before") in radio_continuity.HINGES):
            continue
        item["door"] = door


def _sample(name, variant):
    if name in ("open", "shut"):
        try:
            return radio_foley.read_sample(name, variant)
        except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
            return None
    sample = radio_environment._sample(name)
    return sample[:, 0] if sample is not None else None


def _hinge_time(voice, row, at, attack):
    """Aim the latch, rather than the sample start, into a nearby break in speech."""
    a, b = row["start_frame"], row["end_frame"]
    walking = (row.get("motion") or {}).get("kind") == "to_door"
    first = at if walking else a+20*MS
    last = min(at+1050*MS, b-max(340*MS, attack+125*MS))
    if last < first:
        return at
    def cost(start):
        center = start+attack
        rms = np.mean(voice[max(a, center-55*MS):center+90*MS]**2)**.5
        return rms + .009*abs(start-at)/SR
    return min(range(first, last+1, 15*MS), key=cost)


def _place(bus, voice, lead, row, events, kind, name, at, duration, level, variant=0):
    raw = _sample(name, variant)
    if raw is None or not len(raw) or not np.any(raw):
        return False
    a, b = row["start_frame"], row["end_frame"]
    hinge = kind in ("open", "shut")
    if hinge:
        attack = int(np.argmax(abs(raw[:310*MS])))
        at = _hinge_time(voice, row, at, attack)
    n = min(duration, len(raw), b-at, len(voice)-at)
    if at < a or n < 115*MS or hinge and attack + 45*MS > n:
        return False
    motion = row.get("motion")
    positions = np.arange(n) + at-a
    if hinge:
        pan, depth = radio_door.SIDE, .48
    elif motion:
        pan, depth, _ = radio_motion.curve(row, positions)
    else:
        pan, depth = row.get("_seat", 0.), 0.
    piece = raw[:n].copy()
    surface = row["_interaction"].get("chair")
    if kind == "rise":
        # Keep the chair at the starting mark. Only the clothes travel.
        pan, depth = float(np.ravel(pan)[0]), float(np.ravel(depth)[0])
        taps = {"carpet": 19, "stone": 5}.get(surface, 9)
        kernel = np.hanning(taps)
        piece = np.convolve(piece, kernel/kernel.sum(), "same")
        if surface == "carpet":
            level *= .44
    edge = np.minimum(positions-positions[0], positions[-1]-positions)
    envelope = np.sin(np.minimum(1., edge/(25*MS))*np.pi/2)**2
    # Leave the actor's consonants out in front, including in mono.
    power = np.r_[0., np.cumsum(voice[at:at+n].astype(float)**2)]
    edges = np.arange(0, n, 20*MS)
    stops = np.minimum(n, edges+55*MS)
    rms = np.sqrt((power[stops]-power[edges])/(stops-edges))
    envelope *= np.interp(np.arange(n), edges, 1.-.36*np.minimum(1., rms/.082))
    dry = piece * (level/max(.005, float(np.max(abs(piece))))) * envelope * 10**(-4.*depth/20)
    stereo = apply_space_to_sfx(dry, row["space"], pan=pan)
    bus[lead+at:lead+at+n] += stereo[:n]
    event = dict(line=row["line"], when="during", source="interaction", aligned="action",
                 cue=name, gesture=kind, actor=row["name"], start_ms=round((lead+at)/MS),
                 end_ms=round((lead+at+n)/MS), pan=np.ravel(pan)[[0,-1]].round(3).tolist())
    if kind == "rise":
        event["surface"] = surface
    if hinge:
        # The file begins with the fingers on the knob. Air crosses only
        # after the mechanical contact, not at the beginning of the file.
        event["hinge_ms"] = round((lead+at+attack)/MS)
    events.append(event)
    return True


def mix(bus, voice, rows, lead, events, series):
    """One weight release, at most one cloth movement and one real door contact."""
    occupied = {}
    for event in events:
        occupied.setdefault(event.get("line"), set()).add(event.get("cue") or event.get("after"))
    last_cloth = -5*SR
    for row in rows:
        item = row.get("_interaction")
        if not item or "force" not in item or row.get("_holds") or row.get("_window"):
            continue
        cues = occupied.get(row["line"], set())
        a, b = row["start_frame"], row["end_frame"]
        motion = row.get("motion") or {}
        contacts = motion.get("contacts", ())
        force = item["force"]
        gain = {"gentle": .73, "normal": 1., "firm": 1.12}[force]
        if (item.get("chair") and not row.get("_gesture")
                and not cues & {"chair", "chair_sit", "creaky_floor", "floor_creak", "fabric_rise"}):
            name = {"gentle": "chair_light", "firm": "chair_push", "normal": "chair_wood"}[force]
            end = contacts[0]-45*MS if contacts else min(b-a, 630*MS)
            start = max(20*MS, end-500*MS)
            if "rise_at" in item:
                # Keep the chair off the last consonant and fade it before the next word.
                start = item["rise_at"]+25*MS
                end = min(contacts[0]-45*MS if contacts else b-a, start+500*MS,
                          row["_posture_rest"]["right"]-20*MS)
            if end-start >= 200*MS and end >= 340*MS:
                _place(bus, voice, lead, row, events, "rise", name, a+start, end-start, .18*gain)
        if (len(contacts) >= 2 and not row.get("_gesture") and not cues & _FABRIC
                and (item["fabric"] or item.get("chair") or motion["kind"] == "to_door")
                and a-last_cloth > 3*SR and not row.get("_pocket_keys")):
            # Find a quiet swing between two real contacts, never across a stop.
            slots = [(p+75*MS, q-55*MS) for p, q in zip(contacts, contacts[1:])
                     if 340*MS <= q-p <= 920*MS and not (motion.get("rest") and p < motion["rest"][0] < q)]
            if slots:
                left, right = min(slots, key=lambda s: np.mean(voice[a+s[0]:a+s[1]]**2))
                duration = min(right-left, 330*MS)
                at = a+(left+right-duration)//2
                if _place(bus, voice, lead, row, events, "rustle", "sleeve", at, duration,
                          (.052 if item["fabric"] else .036)*gain):
                    last_cloth = at
        door = item.get("door")
        if door and not cues & radio_continuity.HINGES:
            # The hand cannot reach the handle before the last step.
            if motion.get("kind") == "to_door" and motion["origin"] != motion["target"]:
                at = a+motion["end"]+35*MS
            else:
                at = a+min(450*MS, (b-a)//4)
            variant = seed(series, row["scene"], row["line"], door) % 2
            if door == "shut":
                variant *= 3
            _place(bus, voice, lead, row, events, door, door, at, 720*MS, .205*gain, variant)
