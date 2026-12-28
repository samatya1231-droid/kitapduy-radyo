"""Follow directed changes of trust without editing the permanent cast or the dialogue."""

import re

import radio_address as address
import radio_context
import radio_emotion
import radio_exchange
import radio_subtext
import radio_tension
from radio_profiles import plain as name_key
from radio_reaction import plain, play

EVENTS = {"lost": "Güven sarsıldı", "restored": "Güven geri döndü"}
_PHASES = ("temkinli", "mesafeli", "yumuşayan")
_LOST = re.compile(
    r"(?:(?:artik )?(?:sana|size) (?:artik |bir daha )?(?:guvenmiyorum|guvenemem|guvenemiyorum)"
    r"|(?:sana|size) olan guvenimi kaybettim|guvenimi (?:kaybettin|sarstin|bosa cikardin)(?:iz)?"
    r"|(?:bana )?(?:yalan soyledin|ihanet ettin)(?:iz)?|beni (?:aldattin|kandirdin)(?:iz)?)")
_RESTORED = re.compile(
    r"(?:(?:(?:artik|yeniden|yine|tekrar) )?(?:sana|size) "
    r"(?:(?:artik|yeniden|yine|tekrar) )?(?:guveniyorum|guvenebilirim|guvenebiliyorum)"
    r"|guvenimi (?:geri |yeniden |tekrar )?kazandin(?:iz)?)")
# A writer's hint may corroborate a concrete discovery. A tag alone never changes a relationship.
_DISCOVERY = re.compile(
    r"(?:bunu benden (?:gizledin|sakladin)(?:iz)?|bana (?:gercegi soylemedin|oyun oynadin)(?:iz)?"
    r"|(?:bana )?yalan soyledigini(?:zi)? (?:ogrendim|anladim|biliyorum)|(?:sana|size) artik inanmiyorum)")
_REPAIR = re.compile(r"(?:bana dogruyu soyledigini(?:zi)? (?:anladim|ogrendim)|sana haksizlik etmisim)")
_PRETEND = re.compile(r"\b(?:alay\w*|saka\w*|ironi\w*|taklit\w*|rol yap\w*|yalan soyle\w*|"
                      r"kandir\w*|mis gibi|olmus gibi|inanmis gibi)\b")


def opening(roster, episode):
    """A new book, skipped episode or replay never inherits a later ending."""
    note = (roster or {}).get("previous") or {}
    if episode <= 1 or note.get("episode") != episode - 1:
        return []
    actors = {actor["name"] for actor in roster.get("actors", [])}
    entries = note.get("trust", [])
    if not isinstance(entries, list):
        return []
    return [item for item in entries if isinstance(item, dict) and set(item) == {"speaker", "listener", "form"}
            and all(isinstance(item[k], str) and item[k] in actors for k in ("speaker", "listener"))
            and item["speaker"] != item["listener"] and item["form"] in _PHASES]


def statement(line, listener):
    """A complete, direct statement with only a known vocative removed."""
    text = line["text"].strip()
    if ("?" in text or "…" in text or "..." in text or address._QUOTED.search(text)
            or address._REPORT.search(plain(text))):
        return None
    # Only strip the listener's own vocative. Don't remove a qualification or a negation.
    names = {name_key(n) for n in (listener["name"], *listener.get("aliases", []))}
    parts = text.strip(".!–— ").split(",")
    if len(parts) == 2:
        for i in (0, 1):
            if address._TITLE.sub("", name_key(parts[i])) in names:
                text = parts[1-i]
                break
    return plain(text)


def _event(line, listener):
    words = statement(line, listener) or ""
    if _LOST.fullmatch(words):
        return "lost"
    if _RESTORED.fullmatch(words):
        return "restored"
    hint = line.get("trust_change")
    if hint == "lost" and _DISCOVERY.fullmatch(words):
        return "lost"
    if hint == "restored" and _REPAIR.fullmatch(words):
        return "restored"
    return None


def track(script, initial):
    """Return one decision per line and the next episode's compact, name-based state."""
    states = {(p["speaker"], p["listener"]): p["form"] for p in initial}
    cast = script["cast"]
    frames = radio_context.frames(script)
    marks = []
    for scene, beats in zip(script["scenes"], radio_tension.plan(script), strict=True):
        lines = [dict(t, action_frame=next(frames)) for t in scene["lines"]]
        members = {t["speaker"] for t in lines if t.get("speaker") in cast
                   and t.get("perspective", "scene") == "scene"}
        local, replies, entries, waits = radio_exchange.score(lines, beats, script)
        for i, line in enumerate(lines):
            marks.append(None)
            speaker = line.get("speaker")
            if (speaker not in members or line.get("perspective", "scene") != "scene"
                    or radio_subtext.deceptive(line, script)
                    or line["action_frame"] == "reported" or line.get("space") == "telephone"
                    or scene.get("space") == "telephone"):
                continue
            target = address.listener(line, cast, members)
            if not target:
                continue
            key = cast[speaker]["name"], cast[target]["name"]
            phase = states.get(key)
            event = _event(line, cast[target])
            if event and _PRETEND.search(plain(radio_emotion._parts(line, script)[1])):
                continue
            if event:
                if event == "lost" and phase in (None, "yumuşayan"):
                    states[key] = "temkinli"
                elif event == "restored" and phase in ("temkinli", "mesafeli"):
                    states[key] = "yumuşayan"
                else:
                    # A repeated statement must not restart the progression.
                    if phase:
                        marks[-1] = {"name": key[1], "form": phase}
                    continue
                marks[-1] = {"name": key[1], "event": event}
                continue
            if (not phase or not i or replies[i] or entries[i] or waits[i]
                    or play(local[i-1], local[i], beats[i-1], beats[i])):
                continue
            shift = {"name": key[1], "form": phase}
            if not address.choose(lines[i-1], dict(line, trust=shift), beats[i], script, members,
                                  heard=beats[i-1]):
                continue
            marks[-1] = shift
            if phase == "temkinli":
                states[key] = "mesafeli"
            elif phase == "yumuşayan":
                del states[key]
    closing = [{"speaker": a, "listener": b, "form": form} for (a, b), form in sorted(states.items())]
    return marks, closing


def prepare(script):
    """Freeze the decisions once so previews, partial takes and studio edits agree."""
    initial = script.pop("trust_start", [])
    marks, closing = track(script, initial)
    lines = (line for scene in script["scenes"] for line in scene["lines"])
    for line, mark in zip(lines, marks, strict=True):
        line.pop("trust", None)
        if mark:
            line["trust"] = mark
    if initial or any(marks):
        script["trust_end"] = closing
