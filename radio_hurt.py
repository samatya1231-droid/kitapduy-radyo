"""Remember a hurtful remark only between the people involved in this episode."""
import re

import radio_address as address
import radio_context
import radio_emotion
import radio_habits
import radio_listener
import radio_memory
import radio_perception
import radio_personal
import radio_subtext
import radio_tension
import radio_turns
from radio_reaction import classify, plain

STYLE = radio_memory.HURT_STYLE
LABELS = {"onset": "Kırıldığı an", "distance": "Kırgınlık sürüyor", "trace": "Hafif mesafe",
          "declined": "Özrü kabul etmedi", "accepted": "Barışma", "ease": "Doğal hitaba dönüş"}

# An explicit statement about the other person's words can stand alone.
# A brief “Peki” needs a validated personal reaction to the preceding speaker.
_WOUND = re.compile(r"(?:(?:bu |o )?(?:sozun|sozlerin|soylediklerin)(?:iz)? (?:beni )?(?:cok )?kirdi|"
                    r"(?:bu |o )?(?:sozune|sozlerine|soylediklerine|sana|size) (?:cok )?kirildim|"
                    r"(?:bu |o )?(?:sozun|sozlerin)(?:iz)? (?:bana )?(?:cok )?agir geldi|"
                    r"(?:(?:sen|siz) )?beni (?:cok )?kirdin(?:iz)?)")
_CLEAR = re.compile(r"(?:seni affettim|sizi affettim|ozrunu kabul ettim|"
                    r"(?:artik )?(?:sana |size )?(?:artik )?kirgin degilim|sana kirginligim kalmadi)")
_CHECK_IN = re.compile(r"(?:(?:simdi |gercekten )?iyi mi(?:sin|siniz)|bir seyin(?:iz)? mi var|"
                       r"(?:seni |sizi )?(?:(?:kirdim|incittim) mi|uzdum mu)|"
                       r"(?:bana )?(?:(?:kirildin|gucendin|alindin)(?:iz)? mi|uzuldun(?:uz)? mu))")
_PRETEND = re.compile(r"\b(?:alay\w*|saka\w*|ironi\w*|rol yap\w*|taklit\w*|numara\w*|"
                      r"mis gibi|gibi davran\w*|yapmacik\w*|inanmis gibi|yalan soyle\w*|kandir\w*|"
                      r"icinden|hayal et\w*)\b")
_PRIORITY = ("listening", "knowledge", "insight", "trust", "trust_change", "physical_beat",
             "perception", "undertone", "subtext", "projection", "emotion_arc", "emotion_hold",
             "hesitation_after", "sound_beat", "sound_reply", "pace_turn", "turn_return")


def _direct(script, scene, line, members, frame):
    speaker = line.get("speaker")
    if (frame != "present" or speaker not in members or line.get("perspective", "scene") != "scene"
            or scene.get("space") == "telephone" or line.get("space") == "telephone"
            or address._QUOTED.search(line["text"]) or address._REPORT.search(plain(line["text"]))
            or radio_habits.in_disguise(script, line) or radio_subtext.deceptive(line, script)
            or _PRETEND.search(plain(radio_emotion._parts(line, script)[1]))):
        return
    cast = script["cast"]
    target = address.listener(line, cast, members)
    if (not target or not (cast.get(target) or {}).get("name") or not (cast.get(speaker) or {}).get("name")
            or cast[speaker]["name"] == cast[target]["name"]):
        return
    return speaker, target


def prepare(script):
    """Resolve direction before grouping takes. No mutable state outside this script."""
    if script.get("hurt_style") != STYLE:
        return
    states = {}
    number = 0
    frames = radio_context.frames(script)
    cast = script.get("cast") or {}
    for scene in script["scenes"]:
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        previous = apology = None
        shaded = set()
        for line in scene["lines"]:
            number += 1
            line.pop("hurt", None)
            key = _direct(script, scene, line, members, next(frames))
            before, previous = previous, key
            heard, apology = apology, None
            if not key:
                continue
            speaker, target = key
            person = cast[target]
            reverse = target, speaker
            text = radio_personal._words(line["text"], person) if radio_tension._statement(line) else ""
            if radio_tension._APOLOGY.fullmatch(text):
                apology = reverse
                # Asking to be forgiven doesn't resolve either person's injury.
                continue
            state = states.get(key)
            if ((before == reverse and line.get("listening") in ("hurt_close", "hurt_quiet", "hurt_firm"))
                    or _WOUND.fullmatch(text)):
                phase = "onset"
                origin = number
                states[key] = (origin, "distance")
                shaded.add(key)
            elif state:
                origin, phase = state
                if (text in radio_tension._ACCEPT or _CLEAR.fullmatch(text)
                        or (heard == key and text in radio_tension._FORGIVE)):
                    phase = "accepted"
                    states[key] = (origin, "ease")
                elif text in radio_tension._REJECT:
                    phase = "declined"
                    states[key] = (origin, "distance")
                    shaded.add(key)
                elif key in shaded and phase != "ease":
                    # Don't repeat an acting instruction on every line, or
                    # restore a friendly habit during the same conversation.
                    phase = "held"
                elif _ordinary(line, plain(radio_emotion._parts(line, script)[1])):
                    if phase == "ease":
                        del states[key]
                    else:
                        states[key] = (origin, "trace")
                        shaded.add(key)
            else:
                continue
            line["hurt"] = {"phase": phase, "origin": origin, "name": person["name"]}
    return [{"kırılan": cast[a]["name"], "kime": cast[b]["name"]}
            for (a, b), (_, stage) in sorted(states.items()) if stage != "ease"]


def writer_context(history):
    """Derive the same pairs from completed scenes on a fresh or resumed draft."""
    if not history["scenes"]:
        return []
    draft = dict(history, hurt_style=STYLE, relationship_style=radio_habits.RELATION_STYLE,
                 listening_style=radio_listener.STYLE, personal_style=radio_listener.PERSONAL_STYLE,
                 scenes=[dict(s, lines=[dict(t) for t in s["lines"]]) for s in history["scenes"]])
    radio_listener.prepare(draft)
    return prepare(draft)


def prepare_for_recording(script):
    """A hurt reply may be followed by a private check-in and a brave face."""
    prepare(script)
    if (script.get("hurt_style") != STYLE or script.get("restraint_style") != radio_subtext.RESTRAINT_STYLE
            or script.get("subtext_style") != radio_subtext.STYLE or script.get("mask_style") != radio_subtext.MASK_STYLE):
        return
    # The listening and hurt passes have now established who was affected.
    # Never infer a wound from the other person's question alone.
    if not any((t.get("hurt") or {}).get("phase") == "held" for s in script["scenes"] for t in s["lines"]):
        return
    cast = script["cast"]
    frames = radio_context.frames(script)
    changed = set()
    offset = 0
    for scene, beats in zip(script["scenes"], radio_tension.plan(script), strict=True):
        lines = scene["lines"]
        members = {t["speaker"] for t in lines if t.get("speaker") in cast
                   and t.get("perspective", "scene") == "scene"}
        live = [next(frames) for _ in lines]
        for i, line in enumerate(lines):
            held = line.get("hurt") or {}
            number = offset + i + 1
            if (i < 2 or held.get("phase") != "held" or held.get("origin") != number-2
                    or any(line.get(k) for k in ("listening", "perception", "projection", "physical_beat",
                                                 "emotion_arc", "trust_change", "knowledge", "sound_reply",
                                                 "sound_beat", "pace_turn", "turn_return", "insight"))):
                continue
            start, question = lines[i-2:i]
            pair = line["speaker"], question["speaker"]
            origin = start.get("hurt") or {}
            if (origin.get("phase") != "onset" or origin.get("name") != held["name"]
                    or start["speaker"] != pair[0] or not question["text"].strip().endswith("?")
                    or not _CHECK_IN.fullmatch(plain(question["text"]))
                    or _direct(script, scene, question, members, live[i-1]) != pair[::-1]
                    or any(radio_emotion._time_cut(t) or t.get("pause_ms", 0) < 0 for t in (start, question, line))
                    or radio_turns.protected(start, question) or radio_turns.protected(question, line)
                    or question.get("emotion") in ("anger", "joy") or question.get("undertone")):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if radio_subtext.after_hurt(line, cue, cast[pair[0]], beats[i] or {}):
                changed.add(number)
        offset += len(lines)
    if changed:
        radio_subtext.prepare_hesitations(script)
        radio_perception.prepare(script, planner=radio_tension.plan, sources=changed)


def _ordinary(line, cue):
    return (not line.get("emotion") and line.get("pause_ms", 0) >= 0
            and not any(line.get(k) for k in _PRIORITY)
            and all(line.get(k, "none") == "none" for k in ("before", "during", "after", "music_cue"))
            and not (address._DIRECTED.search(cue) or address._SPECIFIC.search(cue) or address._CAUTION.search(cue)
                     or radio_turns.WAIT.search(cue) or radio_turns.CUT.search(cue) or radio_turns.FAST.search(cue)
                     or radio_emotion.MASK.search(cue) or line["text"].rstrip().endswith(("!", "…", "...", "—", "–"))))


def reading(script, original, turn, previous, beat, heard, local, members):
    """Only an unclaimed ordinary turn may receive an extra performance note."""
    if script.get("hurt_style") != STYLE:
        return
    mark = original.get("hurt") or {}
    phase = mark.get("phase")
    if (phase not in address.HURT or beat or (heard or {}).get("source") == "exchange"
            or original.get("action_frame") == "reported" or not _ordinary(original, plain(local))
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_response", "_handoff", "_entrance",
                                         "_yield_floor", "_offer_sentence", "_finish_sentence"))
            or radio_habits.in_disguise(script, previous, original)):
        return
    cast = script.get("cast") or {}
    target = address.listener(original, cast, members)
    if not target or (cast.get(target) or {}).get("name") != mark.get("name"):
        return
    if previous and (previous.get("pause_ms", 0) < 0 or radio_turns.protected(previous, original)
                     or previous.get("action_frame") == "reported"):
        return
    if classify(previous or {"text": ""}, dict(original, direction=local)) in ("hesitant", "urgent", "interrupt"):
        return
    return phase


def freeze(script, scenes):
    """Save only notes the actor received. A higher-priority beat may have won."""
    if script.get("hurt_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (turn for take in directed["lines"] for turn in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if mark := line.get("hurt"):
                mark["played"] = turn.get("_hurt") == mark["phase"]


def mark(script, rows, lines):
    """Reuse the existing address contours and verified gaps, never stack two."""
    if script.get("hurt_style") != STYLE:
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        note = line.get("hurt") or {}
        phase = note.get("phase")
        if (phase not in LABELS or row["mode"] != "scene" or row.get("action_frame") == "reported"
                or not isinstance(note.get("name"), str) or type(note.get("origin")) is not int
                or not 0 < note["origin"] <= row["line"]):
            continue
        row["hurt"] = dict(note)
        if (not note.get("played") or phase not in address.HURT or row.get("_overlap")
                or row.get("_intentional") or row.get("space") == "telephone"):
            continue
        reply = bool(i and rows[i-1]["scene"] == row["scene"] and rows[i-1]["name"] == note["name"])
        row["address"] = {"name": note["name"], "form": LABELS[phase], "hurt": phase, "reply": reply}
