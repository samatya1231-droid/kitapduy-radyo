"""Play an immediate reaction without turning every short reply into a cut."""
import re

import radio_address
import radio_context
import radio_dialogue
import radio_turns
from radio_reaction import plain

STYLE = "interplay-v1"
LABELS = {"warning": "Ani uyarı", "objection": "Anlık itiraz", "surprise": "Ani şaşkınlık",
          "cut": "Araya giriş"}
CUES = {
    "warning": "Tehlikeyi fark eder etmez uyar, ilk heceyi yutma.",
    "objection": "İtirazın hazır, ilk sözü net verip açıklarken yumuşa.",
    "surprise": "Son söze şaşırıp hemen sor, ardından cevabı dinle.",
    "cut": "Son heceyi yakala, araya net girip sonra hızını azalt.",
}
# These are *quiet* intervals in a shared take. Never crossfade a joint voice track.
REST_MS = {"warning": 55, "objection": 75, "surprise": 100}
_STOP = re.compile(r"\b(?:itiraz etme|araya girmeden|sozunu bolmeden|lafini kesmeden|"
                   r"bitmesini bekle|dinledikten sonra|acele etmeden|agirdan al|"
                   r"duraksayarak|tereddutle|fisild\w*|aglayarak|nefes\w*|soluklan\w*)\b")
_QUOTE = re.compile(r'[“”"«»]|\b(?:dedi|demişti|diye bağırdı|diye seslendi)\b', re.IGNORECASE)
_FAST = re.compile(r"\b(?:hemen|aninda|birden|hizla|aceleyle|refleksle|panikle|"
                   r"atilarak|tersle|tez canli|itiraz et|itirazla|soze atil)\b")


def _attack(before, reply):
    text = reply["text"].strip()
    first = re.split(r"[?!.…]", text, 1)[0]
    if len(first.split()) > 5 or not text[len(first):].startswith(("?", "!")):
        return None
    cue = plain(reply.get("direction"))
    if not _FAST.search(cue) or reply.get("emotion") in ("neutral", "sorrow", "shame", "doubt"):
        return None
    head = plain(first)
    if text[len(first)] == "!" and plain(first.split(",")[0]) in {
            "dur", "cekil", "dikkat", "yapma", "sakin dokunma", "egil", "kos", "kac"}:
        return "warning"
    if head in {"ne", "nasil", "ne diyorsun", "ne diyorsunuz", "gercekten mi", "olamaz"}:
        return "surprise"
    if (head in {"hayir", "yok artik", "olur mu hic", "olur mu oyle sey", "bir dakika",
                 "bir saniye", "hic de bile", "asla", "imkansiz", "yaniliyorsun", "yaniliyorsunuz"}
            and not before["text"].rstrip().endswith("?")):
        return "objection"


def _protected(line):
    return (_QUOTE.search(line["text"]) or line.get("action_frame") == "reported"
            or line.get("space") == "telephone" or line.get("physical_beat")
            or (line.get("projection") or {}).get("kind") in ("call", "far", "room", "approach", "away")
            or line.get("movement") not in (None, "none", "still", "near"))


def plan(local, script, entries, replies, hold, rows, space):
    """Only local copies are annotated. Preserve group sizes for inferred attacks."""
    frames = list(radio_context.frames({"scenes": [{"lines": local}]})) if rows is None else None
    members = {}
    for i, line in enumerate(local):
        line.pop("_entrance", None)
        if line["speaker"] != "N" and line.get("perspective", "scene") == "scene":
            members.setdefault(rows[i]["scene"] if rows else 0, set()).add(line["speaker"])
    last = -5
    for i in range(1, len(local)):
        a, b = local[i-1:i+1]
        if rows and rows[i]["scene"] != rows[i-1]["scene"]:
            last = i-5
            continue
        if (hold[i] or not radio_dialogue._pair(a, b)
                or (rows and (rows[i]["name"] == rows[i-1]["name"]
                              or radio_turns.protected(rows[i-1], rows[i])))):
            continue
        cut = entries[i] == "cut_in"
        if not cut and (entries[i] not in (None, "pickup", "press") or replies[i] or i-last < 3):
            continue
        if (space == "telephone" or _STOP.search(plain(b.get("direction"))) or _protected(a) or _protected(b)
                or (frames and "reported" in frames[i-1:i+1])
                or (rows and any(r.get("action_frame") == "reported" or r.get("mode") != "scene"
                                 or r.get("_intentional") or r.get("space") == "telephone"
                                 for r in rows[i-1:i+1]))):
            if cut or entries[i] == "pickup":
                entries[i], hold[i] = None, True
            continue
        if cut:
            b["_entrance"] = "cut"
            last = i
            continue
        if (not 0 <= a["pause_ms"] <= 300 or a["text"].rstrip().endswith(("…", "...", "—", "–"))
                or radio_dialogue.waiting(plain(b["direction"])) or radio_turns.WAIT.search(plain(b["direction"]))):
            continue
        kind = _attack(a, b)
        if not kind:
            continue
        actors = members[rows[i]["scene"] if rows else 0]
        if radio_address.listener(a, script.get("cast") or {}, actors) != b["speaker"]:
            continue
        b["_entrance"], entries[i], last = kind, "pickup", i
