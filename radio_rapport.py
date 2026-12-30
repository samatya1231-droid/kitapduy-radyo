"""How comfortably a particular speaker now addresses one particular listener."""

import re

import radio_address as address
import radio_completion
import radio_context
import radio_emotion
import radio_habits
import radio_hurt
import radio_personal
import radio_trust
from radio_reaction import plain


# Different kinds of evidence, not a count of agreeable lines. Match the entire
# statement so a conditional, denial or qualification cannot turn into assent.
_SIGNS = {
    "trust": re.compile(
        r"(?:(?:sana|size) guvenebilecegimi (?:artik )?biliyorum|"
        r"(?:sana|size) sirtimi dayayabilirim|(?:senin yaninda|sizin yaninizda) kendimi guvende hissediyorum)"),
    "support": re.compile(
        r"(?:(?:beni )?(?:hic |asla )?yalniz birakmadin(?:iz)?|"
        r"(?:en zor (?:animda|gunumde) |hep |her zaman )yanimdaydin(?:iz)?|"
        r"(?:iyi ki |hep )yanimda (?:oldun|durdun)(?:uz)?|iyi ki yanimdaydin(?:iz)?|"
        r"(?:hayatimi|canimi) kurtardin(?:iz)?|sensiz basaramazdim|sen olmasaydin basaramazdim|"
        r"iyi ki (?:varsin|varsiniz|yanimdasin|yanimdasiniz))"),
    "openness": re.compile(
        r"(?:(?:artik )?(?:sana|size) (?:artik )?(?:icimi acabilirim|her seyi anlatabilirim)|"
        r"bunu ilk (?:kez|defa) (?:sana|size) anlatiyorum|"
        r"(?:seni|sizi) (?:artik )?dostum (?:olarak )?goruyorum)"),
}
_DISTANCE = re.compile(r"(?:aramiza (?:biraz )?mesafe koymak istiyorum|"
                       r"(?:sana|size) (?:artik )?icimi acamam|benden uzak dur(?:un)?)")
_CONFLICT = re.compile(r"\b(?:ofke\w*|kizgin\w*|nefret\w*|sus|git buradan|ihanet\w*|yalanci\w*)\b")
_STATES = (*_SIGNS, "close", "reserved")
_STAGES = {"close": "easy", "reserved": "reserved"}
_TONE = {"easy": "rahat", "opening": "hafifçe yumuşayan", "reserved": "yeniden mesafeli"}


def writer_notes(records):
    return [{"konuşan": r["speaker"], "kime": r["listener"], "ton": _TONE[_STAGES.get(r["state"], "opening")]}
            for r in records]


def opening(roster, episode):
    """Only inherit unambiguous named pairs from the preceding episode of this series."""
    note = (roster or {}).get("previous") or {}
    if episode <= 1 or not isinstance(note, dict) or note.get("episode") != episode - 1:
        return []
    actors = {actor["name"] for actor in roster.get("actors", [])}
    records = note.get("rapport")
    if not isinstance(records, list):
        return []
    pairs = {}
    for item in records:
        if (not isinstance(item, dict) or set(item) != {"speaker", "listener", "state"}
                or item["state"] not in _STATES
                or not all(isinstance(item[k], str) and item[k] in actors for k in ("speaker", "listener"))
                or item["speaker"] == item["listener"]):
            continue
        key = item["speaker"], item["listener"]
        pairs[key] = item if key not in pairs else None
    return [item for item in pairs.values() if item]


def _evidence(line, role):
    words = radio_trust.statement(line, role) or ""
    if _DISTANCE.fullmatch(words) or radio_personal._REMARK["hurt"].fullmatch(words):
        return "reserved"
    if radio_trust._RESTORED.fullmatch(words) or (line.get("trust") or {}).get("event") == "restored":
        return "trust"
    # An already corroborated reaction to the other actor's support can
    # establish a bond without inventing an explicit declaration of trust.
    if words and line.get("listening") in ("moved", "moved_reserved"):
        return "support"
    return next((kind for kind, pattern in _SIGNS.items() if pattern.fullmatch(words)), None)


def _ordinary(line, script):
    cue = plain(radio_emotion._parts(line, script)[1])
    return (not any(line.get(k) for k in ("trust", "trust_change", "hurt", "affection", "subtext",
                "projection", "perception", "listening", "physical_beat", "insight", "pace_turn",
                "turn_return", "sound_reply", "undertone", "emotion_arc", "emotion_hold"))
            and line.get("emotion") in (None, "", "neutral")
            and not (address._SPECIFIC.search(cue) or address._CAUTION.search(cue)
                     or _CONFLICT.search(plain(line["text"])) or line["text"].rstrip().endswith(("!", "…", "..."))))


def track(script, initial, initial_trust):
    """Annotate a fresh script or a private draft copy in story order."""
    states = {(r["speaker"], r["listener"]): r["state"] for r in initial}
    rebuild = script.get("rebuild_style") == address.REBUILD_STYLE
    blocked = {(r["speaker"], r["listener"]) for r in initial_trust if rebuild or r["form"] != "yumuşayan"}
    cast = script["cast"]
    frames = radio_context.frames(script)
    for scene in script["scenes"]:
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") in cast
                   and t.get("perspective", "scene") == "scene"}
        changed = set()
        for i, line in enumerate(scene["lines"]):
            line.pop("rapport", None)
            if script.get("completion_style") == radio_completion.FAMILIAR:
                radio_completion.remember(scene["lines"][i-1] if i else None, line, cast, states, blocked)
            pair = radio_hurt.direct_pair(script, scene, line, members, next(frames))
            if not pair:
                continue
            speaker, target = pair
            key = cast[speaker]["name"], cast[target]["name"]
            trust = line.get("trust") or {}
            if rebuild and (trust.get("event") or trust.get("form")):
                blocked.add(key)
            if rebuild and key in blocked:
                # Retain earned closeness in the ledger. Never play or increase it
                # during the rift, even if the listener apologises or offers help.
                if trust.get("form") == "rahatlayan" and not trust.get("repeated"):
                    blocked.discard(key)
                continue
            if trust.get("event") == "lost" or trust.get("form") in ("temkinli", "mesafeli"):
                blocked.add(key)
            elif trust.get("event") == "restored":
                blocked.discard(key)
            sign = _evidence(line, cast[target])
            if key in blocked or (line.get("hurt") or {}).get("phase") == "onset":
                states.pop(key, None)
                continue
            state = states.get(key)
            if sign == "reserved":
                states[key] = state = "reserved"
                changed.add(key)
            elif (sign and not line.get("hurt") and key not in changed and state not in (sign, "close")
                  and line.get("emotion") != "anger" and not (state == "reserved" and sign == "support")):
                # Let the first admission soften as it ends. A second piece of
                # evidence only settles into ease on the following replies.
                if state in (None, "reserved"):
                    state = states[key] = sign
                else:
                    states[key] = "close"
                changed.add(key)
            if not state or not i or not _ordinary(line, script):
                continue
            before = scene["lines"][i-1]
            if (before.get("emotion") == "anger" or before.get("subtext") == "deception"
                    or radio_habits.in_disguise(script, before) or _CONFLICT.search(plain(before["text"]))):
                continue
            line["rapport"] = {"name": key[1], "stage": _STAGES.get(state, "opening")}
    return [{"speaker": a, "listener": b, "state": value} for (a, b), value in sorted(states.items())]


def prepare(script, initial_trust):
    if script.get("rapport_style") != address.RAPPORT_STYLE:
        return
    initial = script.pop("rapport_start", [])
    closing = track(script, initial, initial_trust)
    if closing or initial:
        script["rapport_end"] = closing


def freeze(script, scenes):
    """Studio timing and monitoring must only use cues sent to the actor."""
    if script.get("rapport_style") != address.RAPPORT_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (turn for take in directed["lines"] for turn in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if mark := line.get("rapport"):
                mark["played"] = turn.get("_rapport") == mark["stage"]
