"""Play an immediate reaction without turning every short reply into a cut."""
import re

import radio_address
import radio_context
import radio_dialogue
import radio_turns
from radio_reaction import plain, play

STYLE = "interplay-v1"
CONVERSATION_STYLE = "conversation-v1"
INTERRUPTION_STYLE = "interruptions-v1"
LABELS = {"warning": "Ani uyarı", "objection": "Anlık itiraz", "surprise": "Ani şaşkınlık",
          "cut": "Araya giriş", "stop": "Harekete geçmeden durdurma"}
CUES = {
    "stop": "Sorunun son hecesini duyunca hemen durdur.",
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
_BLOCK = re.compile(r"\b(?:sozunu|lafini|cumlesini) (?:yarida )?(?:bol|bolerek|kesip|keserek|kes)\b")
_LET_FINISH = re.compile(r"\b(?:(?:sozunu|lafini|cumlesini) (?:yarida )?(?:bolme|kesme|bolmeden|kesmeden)"
                         r"|araya (?:girme|girmeden)|bitirmesini bekle)\b")
_ASK = re.compile(r"\b[a-z]+(?:ayim|eyim|alim|elim) mi$")
_HALT = re.compile(r"\b(?:durdur|durdurarak|engel ol|onunu kes|hareketini kes)\b")
_THINK = re.compile(r"\b(?:bir an dusun(?:up|erek)?|(?:cevabi|cevabini|yaniti|yanitini) tart"
                    r"|kararini (?:simdi|orada|o anda) ver|kelimelerini sec|tereddutle|kararsizca)\b")
_DECISION = re.compile(r"\b(?:yoksa|sen olsan|siz olsaniz|ne yapalim|hangisini|hangi yolu)\b")
_UNCERTAIN = re.compile(r"^(?:bilmiyorum|bilmem|emin degilim|sanirim|belki|galiba|karar veremedim)\b")
_OPEN = {"ben", "biz", "yani", "sey", "aslinda", "sanirim", "belki"}
_ALARM = re.compile(r"\b(?:telas\w*|tehlike\w*|uyar\w*|koru\w*|panik\w*|acilen|engelle\w*)\b")


def _urgent_warning(before, reply, cue):
    """A short prohibitive imperative plus evidence of immediate danger, never punctuation alone."""
    if before["text"].rstrip().endswith("?") or not _ALARM.search(cue):
        return False
    first, mark, _ = reply["text"].partition("!")
    if not mark or len(first.split()) > 5 or re.search(r"[.?…]", first):
        return False
    return bool(re.search(r"(?:\b(?:durun|cekilin|kacin|egilin|dikkat|sakin)|\w+m[ae]y[iu]n(?:[iu]z)?)$",
                          plain(first)))


def let_finish(cue):
    return bool(_LET_FINISH.search(cue))


def cut_choice(before, answer, cue):
    """Use the same protected word endings and cut budget as explicit interruptions."""
    if _BLOCK.search(cue):
        answer = dict(answer, direction=cue + " sozunu kes")
    return radio_dialogue.entry(before, answer)


def deliberation(before, answer, cue):
    if not before["text"].rstrip().endswith("?") or answer["text"].rstrip().endswith("?"):
        return
    if (_FAST.search(cue) or radio_dialogue._IMMEDIATE.search(cue) or answer.get("sound_reply")
            or answer.get("perception") or answer.get("undertone") or answer.get("insight")
            or answer.get("emotion") not in (None, "doubt", "worry")):
        return
    text = answer["text"].strip()
    parts = re.split(r"…|\.{3}", text)
    deciding = _DECISION.search(plain(before["text"]))
    if len(parts) > 1:
        if (len(parts) == 2 and plain(parts[0]) in _OPEN and len(plain(parts[1]).split()) >= 2
                and (deciding or _THINK.search(cue) or answer.get("emotion") == "doubt")):
            return "hesitate"
        return
    if _THINK.search(cue) or (deciding and _UNCERTAIN.search(plain(text))):
        return "weigh"


def stop(before, answer, cast):
    """A direct stop after an offer, even if there is no exclamation mark."""
    if not (before["text"].rstrip().endswith("?") and _ASK.search(plain(before["text"]))
            and _HALT.search(plain(answer.get("direction")))):
        return False
    first = re.split(r"[.!?…]", answer["text"], 1)[0]
    head, comma, name = first.partition(",")
    if plain(head) not in ("dur", "bekle", "bir dakika", "bir saniye"):
        return False
    if not comma:
        return True
    actor = cast.get(before["speaker"], {}).get("name") or before.get("character")
    return bool(plain(actor) and plain(name) in (plain(actor), plain(actor).split()[0]))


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


def plan(local, script, entries, replies, hold, rows, space, beats=None):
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
        conversational = script.get("conversation_style") == CONVERSATION_STYLE
        search = conversational and replies[i] and replies[i].kind == "search"
        if not cut and (entries[i] not in (None, "pickup", "press") or (replies[i] and not search) or i-last < 3):
            continue
        cue = plain(b.get("direction"))
        warning = (not cut and script.get("interruption_style") == INTERRUPTION_STYLE
                   and not let_finish(cue) and _urgent_warning(a, b, cue))
        timing_cue = re.sub(r"\btereddutle\b", "", cue) if conversational and not cut else cue
        if (space == "telephone" or _STOP.search(timing_cue) or _protected(a) or _protected(b)
                or (frames and "reported" in frames[i-1:i+1])
                or (rows and any(r.get("action_frame") == "reported" or r.get("mode") != "scene"
                                 or (r.get("_intentional") and not (warning and r.get("_disguise")))
                                 or r.get("space") == "telephone"
                                 for r in rows[i-1:i+1]))):
            if cut or entries[i] == "pickup" or (conversational and (
                    stop(a, b, script.get("cast") or {}) or deliberation(a, b, cue))):
                entries[i], hold[i] = None, True
            continue
        if cut:
            if script.get("interruption_style") == INTERRUPTION_STYLE:
                actors = members[rows[i]["scene"] if rows else 0]
                if radio_address.listener(a, script.get("cast") or {}, actors) != b["speaker"] or let_finish(cue):
                    entries[i], hold[i] = None, True
                    continue
                # Only an intentional cut on a fading open vowel can share voiced time.
                ending = plain(a["text"])
                if (ending.endswith(("a", "e", "i", "o", "u")) and not ending.endswith(("ma", "me"))
                        and (_BLOCK.search(cue) or radio_turns.CUT.search(cue) or _ALARM.search(cue))):
                    b["_takeover"] = True
            b["_entrance"] = "cut"
            last = i
            continue
        actors = members[rows[i]["scene"] if rows else 0]
        cast = script.get("cast") or {}
        if (conversational and not entries[i] and 0 <= a["pause_ms"] <= 400
                and not let_finish(cue)
                and (not beats or play(a, b, beats[i-1], beats[i]) in (None, "decide"))
                and radio_address.listener(a, cast, actors) == b["speaker"]):
            thought = deliberation(a, b, cue)
            if thought:
                replies[i] = radio_dialogue.Reply(thought, i-1)
                last = i
                continue
            if not search and not _STOP.search(cue) and a["pause_ms"] <= 300 and stop(a, b, cast):
                b["_entrance"], entries[i], last = "stop", "pickup", i
                continue
        if search or _STOP.search(cue):
            continue
        if (not 0 <= a["pause_ms"] <= 300 or a["text"].rstrip().endswith(("…", "...", "—", "–"))
                or radio_dialogue.waiting(plain(b["direction"])) or radio_turns.WAIT.search(plain(b["direction"]))):
            continue
        kind = _attack(a, b)
        if not kind and warning:
            kind = "warning"
        if not kind:
            continue
        if radio_address.listener(a, script.get("cast") or {}, actors) != b["speaker"]:
            continue
        b["_entrance"], entries[i], last = kind, "pickup", i
