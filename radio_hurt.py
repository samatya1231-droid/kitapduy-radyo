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
CHECK_STYLE = "checked-anger-v1"
REMORSE_STYLE = "partner-remorse-v1"
CHECK_NOTE = "kirildigini fark et"
# Acting cue and desired total quiet in ms, including the actor's own pause.
CHECKS = {
    "kontrollü": ("Kırıldığını duyunca bir an dur. İlk sözde öfken sezilsin, sesini yükseltmeden bitir.", 525),
    "keskin": ("Kırıldığını duyunca bir an dur. İlk vurgun sert kalsın, sonrakileri törpüle.", 485),
    "tutuk": ("Kırıldığını duyunca bir an dur. İlk söze güçlükle gir, öfkeni tutarak devam et.", 610),
    "telaşlı": ("Kırıldığını duyunca bir an dur. Öfkeyle hızlanacakken kendini tut, net bitir.", 565),
}
REMORSE = {
    "kontrollü": ("Kırıldığını duyunca dur. Öfken çözülsün, pişmanlığını sade ve net söyle.", 555),
    "keskin": ("Kırıldığını duy. Bir an dur, keskin vurgunu bırak. Pişmanlıkla yumuşa, net bitir.", 520),
    "tutuk": ("Kırıldığını duyunca bir an tutul. İlk sözde pişmanlığın duyulsun, toparlanıp net bitir.", 630),
    "telaşlı": ("Kırıldığını duyunca hızını kes. Pişmanlığın sesine yerleşsin, sonuna kadar net konuş.", 580),
}


def check_reading(note):
    return (REMORSE if note.get("remorse") else CHECKS)[note["kind"]]


def check_label(note):
    return "Kırdığını duyunca pişman oluyor" if note.get("remorse") else "Kırdığını fark edip öfkesini dizginliyor"


_REJECT_CHECK = re.compile(r"\b(?:ozur|affet\w*|bagisla\w*|kusura bakma\w*|umurumda degil|"
                           r"hak ettin\w*|sana ne|iyi ki kirdim|yine olsa yine|kizgin degilim)\b")
_SPOKEN_HURT = re.compile(r"(?:(?:beni (?:cok )?(?:kirdin|incittin)(?:iz)?|(?:cok )?(?:kirildim|incindim))"
                          r"(?: bunu (?:senden|sizden) (?:hic )?beklemezdim)?|"
                          r"boyle konusunca (?:cok )?(?:kiriliyorum|inciniyorum))")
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


def direct_pair(script, scene, line, members, frame, *, allow_joke_opening=False):
    """Resolve a live, unambiguous exchange for the relationship passes."""
    speaker = line.get("speaker")
    if (frame != "present" or speaker not in members or line.get("perspective", "scene") != "scene"
            or scene.get("space") == "telephone" or line.get("space") == "telephone"
            or address._QUOTED.search(line["text"]) or address._REPORT.search(plain(line["text"]))
            or radio_habits.in_disguise(script, line) or radio_subtext.deceptive(line, script)):
        return
    cue = plain(radio_emotion._parts(line, script)[1])
    if _PRETEND.search(cue) and not (allow_joke_opening and cue == "sakayla basla"):
        return
    cast = script["cast"]
    target = address.listener(line, cast, members)
    if (not target or not (cast.get(target) or {}).get("name") or not (cast.get(speaker) or {}).get("name")
            or cast[speaker]["name"] == cast[target]["name"]):
        return
    return speaker, target


def _check_anger(script, scene, i, pairs, number):
    """A → B → A. Require the writer's intent as well as the listener's actual hurt."""
    first, reply, answer = scene["lines"][i-2:i+1]
    pair = pairs[i]
    wound = reply.get("hurt") or {}
    if (pairs[i-2] != pair or pairs[i-1] != pair[::-1]
            or wound.get("phase") != "onset" or wound.get("origin") != number-1
            or wound.get("name") != script["cast"][pair[0]]["name"]
            or plain(radio_emotion._parts(answer, script)[1]) != CHECK_NOTE
            or answer.get("emotion") not in (None, "anger")
            or (first.get("emotion") or radio_emotion._hint(plain(radio_emotion._parts(first, script)[1]))) != "anger"
            or any(answer.get(k) for k in _PRIORITY + ("private_exchange", "rethink"))
            or _REJECT_CHECK.search(plain(answer["text"])) or answer["text"].rstrip().endswith(("!", "…", "...", "—"))
            or radio_turns.protected(first, reply) or radio_turns.protected(reply, answer)
            or any(t.get("pause_ms", 0) < 0 or radio_emotion._time_cut(t) for t in (first, reply, answer))
            or len({t.get("space") or scene.get("space") for t in (first, reply, answer)}) != 1):
        return
    habit = (script["cast"][pair[0]].get("speech") or {}).get("anger")
    answer["checked_anger"] = {"kind": habit if habit in CHECKS else "kontrollü",
                               "name": script["cast"][pair[1]]["name"], "origin": number-2}
    if script.get("remorse_style") == REMORSE_STYLE and not answer.get("emotion"):
        from radio_rethink import regrets_words
        if regrets_words(answer["text"]):
            answer["checked_anger"]["remorse"] = True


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
        pairs = []
        for i, line in enumerate(scene["lines"]):
            number += 1
            line.pop("hurt", None)
            line.pop("checked_anger", None)
            key = direct_pair(script, scene, line, members, next(frames))
            pairs.append(key)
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
            checking = script.get("checked_anger_style") == CHECK_STYLE
            spoken = (checking and before == reverse and line.get("word_reaction") == "hurt"
                      and _SPOKEN_HURT.fullmatch(text))
            if ((before == reverse and line.get("listening") in ("hurt_close", "hurt_quiet", "hurt_firm"))
                    or _WOUND.fullmatch(text) or spoken):
                phase = "onset"
                origin = number
                states[key] = (origin, "distance")
                shaded.add(key)
                line["hurt"] = {"phase": phase, "origin": origin, "name": person["name"]}
                continue
            # Both people can be hurt. Checking one's own anger does not clear an older wound.
            if checking and i >= 2:
                _check_anger(script, scene, i, pairs, number)
            if state:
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
                line["hurt"] = {"phase": phase, "origin": origin, "name": person["name"]}
    return [{"kırılan": cast[a]["name"], "kime": cast[b]["name"]}
            for (a, b), (_, stage) in sorted(states.items()) if stage != "ease"]


def writer_context(history):
    """Mark the writer's private history copy for this and subsequent relationship passes."""
    history.update(hurt_style=STYLE, checked_anger_style=CHECK_STYLE, relationship_style=radio_habits.RELATION_STYLE,
                   listening_style=radio_listener.STYLE, personal_style=radio_listener.PERSONAL_STYLE)
    if not history["scenes"]:
        return []
    radio_listener.prepare(history)
    return prepare(history)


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
                    or direct_pair(script, scene, question, members, live[i-1]) != pair[::-1]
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
            if mark := line.get("checked_anger"):
                mark["played"] = turn.get("_checked_anger") == mark["kind"]


def mark(script, rows, lines):
    """Reuse the existing address contours and verified gaps, never stack two."""
    if script.get("hurt_style") != STYLE:
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        check = line.get("checked_anger") or {}
        if (script.get("checked_anger_style") == CHECK_STYLE and i >= 2 and check.get("played")
                and check.get("kind") in CHECKS and check.get("origin") == row["line"]-2
                and rows[i-2]["name"] == row["name"] and rows[i-1]["name"] == check.get("name") != row["name"]
                and all(r["scene"] == row["scene"] and r["mode"] == "scene"
                        and r.get("space") == row.get("space") != "telephone"
                        and r.get("action_frame") != "reported" and r.get("reply_alignment") != "uncertain"
                        and not any(r.get(k) for k in ("_overlap", "_intentional", "_projected"))
                        for r in rows[i-2:i+1])):
            row["checked_anger"] = dict(check)
            row["_keep_air"] = True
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
