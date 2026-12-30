"""Let the listener form a reply without taking the floor from the current speaker."""
import re

from radio_reaction import plain

STYLE = "waiting-turn-v1"
CUES = {
    "prepare": "Dinlerken yanıtın hazır olsun. Son heceyi bekle, ilk söze doğal ve net gir.",
    "withhold": "Söze girecek gibi olup kendini tut. O bitirince ilk söze ölçülü gir, sonra rahatla.",
    "impatient": "Son heceye kadar dinle. Sabırsızlığın ilk vurguda duyulsun, hızlanmadan devam et.",
}
_OTHER = ("listening", "intake", "reply_intent", "focus_word", "undertone", "subtext", "affection",
          "knowledge", "trust_change", "news", "insight", "physical_beat", "physical_state", "emotion_arc",
          "projection", "sound_beat", "sound_reply", "turn_return", "pace_turn", "private_exchange",
          "hesitation_after", "emotion_hold", "smile_hint", "body_action", "checked_anger", "perception")
_BLOCK = re.compile(r"\b(?:bagir\w*|ciglik\w*|acele\w*|tehlike\w*|panik\w*|hemen|"
                    r"sozunu bol|sozu devral|itiraf\w*|yutkun\w*|soluk\w*|nefes\w*|ic cek\w*)\b")


def prepare(script):
    """Only one live, addressed reply per scene. No inference from a short answer alone."""
    if script.get("preparation_style") != STYLE:
        return
    import radio_context
    import radio_delivery
    import radio_emotion
    import radio_hurt
    import radio_turns

    frames = radio_context.frames(script)
    for scene in script["scenes"]:
        lines = scene["lines"]
        live = [next(frames) for _ in lines]
        members = {t["speaker"] for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        used = False
        for i, line in enumerate(lines):
            line.pop("reply_preparation", None)
            kind = line.get("listener_beat")
            if not i or used or not isinstance(kind, str) or kind not in CUES:
                continue
            before = lines[i-1]
            pair = radio_hurt.direct_pair(script, scene, line, members, live[i])
            if (not pair or radio_hurt.direct_pair(script, scene, before, members, live[i-1]) != pair[::-1]
                    or (line.get("space") or scene.get("space")) != (before.get("space") or scene.get("space"))
                    or (line.get("space") or scene.get("space")) == "none"
                    or radio_turns.protected(before, line) or before.get("listener_beat")
                    or before["text"].rstrip().endswith(("—", "–", "-", "…", "..."))
                    or line["text"].lstrip().startswith(("…", "...", "—"))
                    or len(plain(before["text"]).split()) < 4
                    or any(t.get("pause_ms", 0) < 0 or radio_emotion._time_cut(t)
                           or any(t.get(k) for k in _OTHER) for t in (before, line))):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if (line.get("emotion") or radio_delivery.intentional(line["direction"])
                    or any(p.search(cue) for p in (_BLOCK, radio_turns.WAIT, radio_turns.CUT, radio_turns.FAST))):
                continue
            line["reply_preparation"] = {"kind": kind, "after": before["character"], "actor": line["character"]}
            used = True


def choice(script, before, line, beat, *, timing=False):
    """Keep a reserved handoff on resume even if the acting cue did not fit."""
    if script.get("preparation_style") != STYLE or not before or beat:
        return
    note = line.get("reply_preparation") or {}
    kind = note.get("kind")
    if (kind in CUES and kind == line.get("listener_beat") and (timing or note.get("played") is not False)
            and note.get("actor") == line.get("character") != before.get("character") == note.get("after")
            and all(t.get("action_frame") != "reported" for t in (before, line))):
        return kind


def freeze(script, scenes):
    if script.get("preparation_style") != STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recorded["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if note := line.get("reply_preparation"):
                note["played"] = turn.get("_preparing") == note["kind"]


def mark(script, rows, lines):
    if script.get("preparation_style") != STYLE:
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        note = line.get("reply_preparation") or {}
        if not i or not note.get("played"):
            continue
        prev = rows[i-1]
        kind = choice(script, lines[i-1], line, row.get("acting"))
        if (kind and prev["scene"] == row["scene"] and prev["name"] == note["after"]
                and row["name"] == note["actor"] and prev.get("space") == row.get("space")
                and all(r["mode"] == "scene" and r.get("action_frame") != "reported"
                        and r.get("space") not in ("telephone", "none") and r.get("reply_alignment") != "uncertain"
                        and not any(r.get(k) for k in ("_overlap", "_projected", "entrance", "handoff",
                                                         "_intentional", "physical_beat")) for r in (prev, row))):
            row["reply_preparation"] = dict(kind=kind, from_line=prev["line"], status="acting")
            row["_keep_air"] = True
