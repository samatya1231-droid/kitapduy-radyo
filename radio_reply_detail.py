"""Give an already directed reaction an exit inside the actor's reply."""
import re

import radio_address
import radio_listener
import radio_smile
from radio_reaction import plain

STYLE = "reply-release-v1"
_HEAD = re.compile(r"^([^\W\d_]+(?: [^\W\d_]+){0,2})([,?.!])\s+(.+)$")
_BLOCK = ("listener_beat", "sound_beat", "sound_reply", "physical_beat", "projection",
          "hesitation_after", "focus_word", "emotion_arc", "turn_return", "pace_turn",
          "body_action", "reply_intent", "phrase_intent", "subtext", "undertone", "rethink")
LABELS = {"quick": "Kısa şaşkınlık", "careful": "Temkinli şaşkınlık", "light": "Hafif şaşkınlık",
          "held": "Gülüşünü tutma", "reserved": "Belli belirsiz gülümseme", "take_in": "Cevabı tartma"}
_CUES = {
    "quick": "Soluğun bir an takılsın. «{}» net duyulsun. Sonra kendi tonuna dön.",
    "careful": "«{}» öncesi soluğunu hafifçe tut. Sonrasını ölçülü ve net söyle.",
    "light": "«{}» öncesi yarım bir soluk al. İlk hece net olsun. Sonra rahatla.",
    "held": "«{}» derken sesine gülüş kaçsın. Gülmeden toparlan, doğal bitir.",
    "reserved": "«{}» vurgusunda gülüşünü sakla. Gülmeden kendi ölçülü tonuna dön.",
    "take_in": "«{}» derken hâlâ cevabı tart. Kısacık tereddütten sonra netleş.",
}


def _opening(line):
    text = line["text"].strip()
    match = _HEAD.fullmatch(text)
    if not match:
        return
    head, mark, tail = match.groups()
    if (len(head) > 22 or len(plain(tail).split()) < 2 or tail.startswith(("…", ".", "—"))
            or (mark == "." and len(head) < 4) or plain(head) in ("dr", "prof", "sn", "vs")
            or (" "+plain(head)+" ") in (" "+plain(tail)+" ")):
        return
    return head


def _reading(script, line, turn):
    # Replace one cue. Never infer a new emotion from punctuation or a short answer.
    form = turn.get("_intake")
    if (form in radio_listener.INTAKES and form == (line.get("intake") or {}).get("form")
            and script.get("intake_style") == radio_listener.INTAKE_STYLE):
        return form, radio_listener.INTAKES[form]
    if radio_listener.reading(script, line) == "take_in":
        return "take_in", radio_listener.CUES["take_in"]
    if (line.get("smile_hint") == turn.get("_smile") == "held" and not turn.get("_shared_smile")
            and script.get("smile_style") == radio_smile.STYLE):
        if radio_smile.CUES["held"] in turn["direction"]:
            return "held", radio_smile.CUES["held"]
        return "reserved", radio_smile._RESERVED["held"]


def direct(takes, scene, script, lines):
    if script.get("reply_detail_style") != STYLE:
        return
    members = {t["speaker"] for t in lines if t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
    turns = (t for take in takes for t in take.get("turns", [take]))
    cast = script.get("cast") or {}
    seen = set()
    for i, (line, turn) in enumerate(zip(lines, turns, strict=True)):
        reading = _reading(script, line, turn)
        if not i or not reading or not turn.get("_expressive"):
            continue
        kind, old = reading
        previous = lines[i-1]
        head = _opening(line)
        if (not head or (line["speaker"], kind) in seen or turn["direction"].count(old) != 1
                or any(line.get(k) for k in _BLOCK)
                or any(turn.get(k) for k in ("_interrupted", "_wait", "_entrance", "_handoff"))
                or any(t.get("pause_ms", 0) < 0 or t.get("action_frame") == "reported"
                       or t.get("perspective", "scene") != "scene" or t["speaker"] not in members
                       or (t.get("space") or scene.get("space")) in ("telephone", "none")
                       or radio_address._QUOTED.search(t["text"]) or radio_address._REPORT.search(plain(t["text"]))
                       for t in (previous, line))
                or (line.get("space") or scene.get("space")) != (previous.get("space") or scene.get("space"))
                or radio_address.listener(previous, cast, members) != line["speaker"]
                or radio_address.listener(line, cast, members) != previous["speaker"]):
            continue
        direction = turn["direction"].replace(old, _CUES[kind].format(head), 1)
        if len(direction) <= 250:
            turn["direction"] = direction
            turn["_reply_detail"] = {"kind": kind, "head": head}
            seen.add((line["speaker"], kind))


def freeze(script, scenes):
    if script.get("reply_detail_style") != STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recorded["lines"] for t in take.get("turns", [take]))
        notes = {}
        for i, (line, turn) in enumerate(zip(scene["lines"], turns, strict=True), 1):
            detail = turn.get("_reply_detail")
            if not detail:
                continue
            kind, head = detail["kind"], detail["head"]
            if head != _opening(line) or _CUES[kind].format(head) not in turn["direction"]:
                continue
            # The general smile cue was replaced. Keep its existing voice and
            # timing protections only if the new direction survived intact.
            if kind in ("held", "reserved"):
                if line.get("smile_hint") != "held" or turn.get("_smile") != "held":
                    continue
                line["smile_reading"] = "held"
            notes[str(i)] = detail
        if notes:
            scene["reply_details"] = recorded["reply_details"] = notes
        else:
            scene.pop("reply_details", None)
            recorded.pop("reply_details", None)


def mark(script, rows):
    """Describe the intended delivery, not a claim that an emotion was detected."""
    if script.get("reply_detail_style") != STYLE:
        return
    cursor = iter(rows)
    for scene in script["scenes"]:
        notes = scene.get("reply_details") or {}
        for i, line in enumerate(scene["lines"], 1):
            row = next(cursor)
            note = notes.get(str(i)) if isinstance(notes, dict) else None
            if (i == 1 or not isinstance(note, dict) or row["mode"] != "scene" or row.get("_overlap")
                    or row.get("space") == "telephone" or row.get("action_frame") == "reported"
                    or row.get("reply_alignment") == "uncertain" or row["name"] != line.get("character")):
                continue
            kind, head = note.get("kind"), note.get("head")
            if not isinstance(kind, str) or kind not in LABELS or not head or head != _opening(line):
                continue
            if kind in radio_listener.INTAKES:
                intake = line.get("intake") or {}
                if not intake.get("directed") or intake.get("form") != kind:
                    continue
            elif kind == "take_in":
                if radio_listener.reading(script, line) != kind:
                    continue
            elif row.get("smile_reading") != "held":
                continue
            row["reply_detail"] = {"kind": kind, "head": head, "cue": _CUES[kind].format(head)}
            row["_keep_air"] = True


def stamp(rows, offset):
    """Use a verified start for the return to ordinary delivery, never a syllable estimate."""
    from radio_score import SR

    for row in rows:
        detail = row.get("reply_detail")
        clock = row.get("_clock")
        if not detail or not clock:
            continue
        index = len(detail["head"].split())
        if index < len(clock) and clock[index][4] == "word":
            detail["resume_word_ms"] = offset + round(clock[index][2]*1000/SR)
