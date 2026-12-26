"""Two actors sharing one thought. No new words, split syllables or vocal overlap."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_habits
import radio_interplay
import radio_turns
from radio_reaction import plain

STYLE = "shared-sentence-v1"


class Reading(NamedTuple):
    label: str
    opening: str
    ending: str
    gap_ms: int


READINGS = {
    "together": Reading("Ortak düşünce",
                        "Son kelimeyi tam söyle. Düşünceyi açık bırak, sesi düşürmeden sözü ona ver.",
                        "Son heceyi duyunca aynı düşünceyi kendi sesinle sürdür. İlk kelimeyi net söyle.", 165),
    "argument": Reading("Tartışma",
                        "Gerilimi koru. Son sözcüğü kesmeden cümleyi açık bırak.",
                        "Son heceyi bekle. Aynı gerilimi yakala, bağırmadan kararlı bir vurguyla bitir.", 135),
    "excited": Reading("Heyecan",
                       "Heyecanla hız kazan. Son kelimeyi tam duyur, cümleyi açık bırak.",
                       "Son heceyi duyunca onun heyecanını yakala. İlk sözü net verip düşünceyi tamamla.", 125),
    "urgent": Reading("Acele",
                      "Vakit dar. Son sözcüğü yutmadan çevik söyle ve sözü ona bırak.",
                      "Son heceyi duyar duymaz gir. İlk kelimeyi açık söyle, aceleyi sesinde taşı.", 110),
}

DIRECTED = re.compile(r"\b(?:cumlesini tamamla|onun yerine tamamla|sonunu sen getir)\b")
_VETO = re.compile(r"\b(?:tereddut\w*|durakla\w*|sessiz\w*|bekle|kendi cumle\w*|tamamlama\w*|"
                   r"sozunu (?:kes|bol)\w*|soz ar\w*|yavas\w*|dusunerek|"
                   r"taklit\w*|rol yap\w*|hatirla\w*|yarida kes\w*|aglay\w*|nefes\w*|"
                   r"fisilda\w*|kendi kendine|sanki|gibi|saka yap\w*|degil)\b")
_RETORT = re.compile(r"^(?:hayir|dur|yok|olmaz|sus|bir dakika|bekle|itiraz|ama|ne diyorsun|"
                     r"yaniliyorsun|evet|anliyorum|ben de|hmm|hi hi)\b")
_OPEN = re.compile(r"(?:…+|\.{3,}|[—–])\s*$")
_CONTINUE = re.compile(r"^\s*(?:…+|\.{3,})\s*([^\W\d_])")
_OTHER = ("physical_beat", "pace_turn", "turn_return", "subtext", "undertone", "hesitation_after",
          "sound_beat", "sound_reply", "perception", "emotion_arc", "listening", "insight", "trust")


def _reading(a, b, cast, members, directed):
    cue = plain(a["direction"])+" "+plain(b["direction"])
    ending = b["text"].strip()
    opening = _OPEN.sub("", a["text"]).strip()
    continuation = _CONTINUE.match(ending)
    if (not opening or len(plain(opening).split()) < 2 or not plain(ending)
            or opening.endswith(("?", "!", ".", "…", "-", "—", "–"))
            or _OPEN.search(ending) or _RETORT.search(plain(ending))
            or _VETO.search(cue) or radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue)
            or radio_address.listener(a, cast, members) != b["speaker"]
            or any(radio_interplay._protected(t) or t.get("space") == "none"
                   or t.get("emotion") in ("sorrow", "shame", "doubt", "fear")
                   or any(t.get(k) for k in _OTHER) for t in (a, b))):
        return
    # Two unrelated ellipses can be separate hesitations. Without direction
    # require a lower-case continuation and a clear grammatical link.
    if not directed and (not continuation or not continuation[1].islower()
                         or plain(opening).split()[-1] not in ("icin", "ancak", "eger", "tek", "bir", "son", "ve", "da", "de")):
        return
    moods = {a.get("emotion"), b.get("emotion")}
    if "urgency" in moods or re.search(r"\b(?:acele\w*|acilen|vakit dar|hizla|telasla)\b", cue):
        return "urgent"
    if "anger" in moods or re.search(r"\b(?:ofke\w*|tartis\w*|itiraz\w*|kizgin\w*|sertce)\b", cue):
        return "argument"
    if "joy" in moods or re.search(r"\b(?:heyecan\w*|sevinc\w*|coskuyla)\b", cue):
        return "excited"
    return "together"


def plan(script, lines, replies, entries, hold, rows, space):
    """Use identical local decisions in the booth and after recording."""
    if script.get("completion_style") != STYLE:
        return
    for line in lines:
        line.pop("_completion", None)
    if not any(reply and reply.kind == "finish" for reply in replies):
        return
    cast = script.get("cast") or {}
    frames = list(radio_context.frames({"scenes": [{"lines": lines}]})) if rows is None else None
    members = {}
    for i, line in enumerate(lines):
        if line.get("speaker") not in (None, "N") and line.get("perspective", "scene") == "scene":
            members.setdefault(rows[i]["scene"] if rows else 0, set()).add(line["speaker"])
    last = {}
    for i, reply in enumerate(replies):
        if not reply or reply.kind != "finish":
            continue
        a, b = lines[i-1:i+1]
        scene = rows[i]["scene"] if rows else 0
        blocked = (space in ("telephone", "none") or hold[i] or hold[i-1] or a["pause_ms"] > 300
                   or i-last.get(scene, -4) < 4 or entries[i-1] in ("pickup", "cut_in")
                   or (i+1 < len(lines) and entries[i+1] == "cut_in")
                   or radio_habits.in_disguise(script, a, b)
                   or (frames and "reported" in frames[i-1:i+1])
                   or (rows and any(r.get("space") in ("telephone", "none") or r.get("_overlap")
                                    or r.get("_intentional") for r in rows[i-1:i+1])))
        tone = None if blocked else _reading(a, b, cast, members.get(scene, set()), DIRECTED.search(plain(b["direction"])))
        if not tone:
            # An ambiguous response keeps the written pause. Do not reinterpret
            # it as an interruption just because the first line trails off.
            replies[i], entries[i], hold[i] = None, None, True
            continue
        b["_completion"] = tone
        last[scene] = i


def target(tone, actor, pulse):
    """Use the exchange's accent interval and a smaller adjustment for character tempo."""
    pace = ((actor or {}).get("speech") or {}).get("pace")
    shift = {"atik": -15, "ölçülü": 20}.get(pace, 0)
    if pulse is not None:
        shift += round((pulse-200)*.35)
    return max(100, min(205, READINGS[tone].gap_ms+shift))
