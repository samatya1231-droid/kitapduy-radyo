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
FAMILIAR = "shared-sentence-v2"
STYLES = (STYLE, FAMILIAR)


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
    "familiar": Reading("Karşılıklı yakınlık",
                        "Devamını onun da bildiğini sez. Son kelimeyi net söyle, vurguyu ona bırak.",
                        "Son hecesini bekle. Onun ritmini yakala, kendi sesinle rahatça tamamla.", 145),
    "ritual": Reading("Ortak alışkanlık",
                      "Son kelimeyi hafif bir gülümsemeyle ona bırak. Son heceyi net duyur.",
                      "Son heceyi duyunca kendi sesinle tamamla. İlk sözü net ve sıcak söyle.", 135),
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
_BONDS = {"dost": "dost", "kardeş": "kardeş", "eş": "eş", "ebeveyn": "evlat", "evlat": "ebeveyn"}
_COLD = re.compile(r"\b(?:mesafe\w*|soguk\w*|resmi\w*|alay\w*|sert\w*|kiril\w*|kuskun\w*|"
                   r"icinden|unutmus\w*|sorgula\w*|suphe\w*|yabanci\w*|gulme\w*)\b")
_CUSTOM = re.compile(r"\b(?:bizim her zamanki|her zamanki gibi|her zamanki yer\w*|her seferinde yaptigimiz)\b")


def remember(before, line, cast, states, blocked):
    """Snapshot this pair only, before the reply. A later reconciliation cannot rewrite it."""
    line.pop("completion_bond", None)
    if not before or not _OPEN.search(before["text"]):
        return
    names = [(cast.get(t.get("speaker")) or {}).get("name") for t in (before, line)]
    if not all(names) or names[0] == names[1]:
        return
    keys = (tuple(names), tuple(reversed(names)))
    if any(k in blocked or states.get(k) == "reserved" for k in keys):
        line["completion_bond"] = "reserved"
    elif all(states.get(k) == "close" for k in keys):
        line["completion_bond"] = "close"


def _familiar(script, a, b, members, beats):
    """Look for reciprocal evidence. A friendly voice, shared scene or surname is insufficient."""
    cast = script.get("cast") or {}
    bond = b.get("completion_bond") if script.get("rapport_style") == radio_address.RAPPORT_STYLE else None
    if (bond == "reserved" or not a["text"].rstrip().endswith(("…", "..."))
            or radio_address.listener(b, cast, members) != a["speaker"]
            or any(beat and beat.get("emotion") not in (None, "neutral") for beat in beats)):
        return False
    relations = []
    for turn, other in ((a, b), (b, a)):
        cue = plain(turn["direction"])
        if (turn.get("emotion") not in (None, "neutral") or _COLD.search(cue)
                or radio_address._SPECIFIC.search(cue) or radio_address._CAUTION.search(cue)
                or radio_address._REPORT.search(plain(turn["text"])) or radio_address._QUOTED.search(turn["text"])
                or (turn.get("rapport") or {}).get("stage") in ("reserved", "opening")
                or any(turn.get(k) for k in ("hurt", "trust_change", "knowledge", "affection", "reply_intent",
                                             "notices", "rethink", "emotion_hold", "phrase_intent"))):
            return False
        actor = cast.get(turn["speaker"]) or {}
        partner = cast.get(other["speaker"]) or {}
        if not actor.get("name") or not partner.get("name"):
            return False
        names = {radio_address.name_key(n) for n in (partner["name"], *partner.get("aliases", []))}
        contacts = [c for c in radio_habits.clean(actor.get("speech")).get("address", [])
                    if radio_address.name_key(c["name"]) in names]
        if any(c["form"] not in ("samimi", "şefkatli") for c in contacts):
            return False
        labels = {c["relation"] for c in contacts if "relation" in c}
        if len(labels) > 1 or not labels <= _BONDS.keys():
            return False
        relations.append(next(iter(labels), None))
    if all(relations):
        return (script.get("relationship_style") == radio_habits.RELATION_STYLE
                and _BONDS[relations[0]] == relations[1])
    return bond == "close"


def _shared_clause(opening, ending):
    """A deliberately narrow Turkish link, e.g. çıkarsak… …yetişiriz."""
    if re.search(r"[!?…—–]|\.\.\.", opening) or "?" in ending:
        return False
    start = plain(opening)
    end = plain(ending)
    return bool(len(end.split()) >= 2 and
                (start.endswith("bizim her zamanki")
                 or (re.search(r"\w+[aeiu]rs[ae]k$", start) and re.search(r"\w+r[iu]z$", end))))


def _reading(a, b, cast, members, directed, *, familiar=False, shared_floor=False):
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
    link = plain(opening).split()[-1] in ("icin", "ancak", "eger", "tek", "bir", "son", "ve", "da", "de")
    if (shared_floor and not link and plain(opening).endswith((" tek yolu", " yapmamiz gereken"))
            and re.fullmatch(r"(?:[a-z]+ ){1,6}[a-z]+m[ae]k", plain(ending))
            and "?" not in ending and radio_address.listener(b, cast, members) == a["speaker"]):
        link = True
    if not directed and (not continuation or not continuation[1].islower()
                         or not (link or familiar and _shared_clause(opening, ending))):
        return
    moods = {a.get("emotion"), b.get("emotion")}
    if "urgency" in moods or re.search(r"\b(?:acele\w*|acilen|vakit dar|hizla|telasla)\b", cue):
        return "urgent"
    if "anger" in moods or re.search(r"\b(?:ofke\w*|tartis\w*|itiraz\w*|kizgin\w*|sertce)\b", cue):
        return "argument"
    if "joy" in moods or re.search(r"\b(?:heyecan\w*|sevinc\w*|coskuyla)\b", cue):
        return "excited"
    if familiar:
        return "ritual" if _CUSTOM.search(plain(opening)) else "familiar"
    return "together"


def plan(script, lines, replies, entries, hold, rows, space, *, beats=None):
    """Use identical local decisions in the booth and after recording."""
    if script.get("completion_style") not in STYLES:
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
        present = members.get(scene, set())
        modern = script.get("completion_style") == FAMILIAR
        if modern and (a["pause_ms"] < 0 or b.get("pause_ms", 0) < 0
                       or (rows and rows[i-1].get("reply_alignment") == "uncertain")):
            blocked = True
        familiar = (modern and not blocked and _familiar(script, a, b, present, (beats or [])[i-1:i+1]))
        tone = None if blocked else _reading(a, b, cast, present, DIRECTED.search(plain(b["direction"])),
                                             familiar=familiar,
                                             shared_floor=script.get("floor_style") == radio_interplay.FLOOR_STYLE)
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
