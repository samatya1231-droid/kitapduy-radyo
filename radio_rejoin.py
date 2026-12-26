"""Give the floor back to the first speaker after a short, identifiable response."""
import re
from statistics import median
from typing import NamedTuple

import radio_address
import radio_context
import radio_dialogue
import radio_emotion
import radio_habits
import radio_interplay
import radio_listener
import radio_turns
from radio_reaction import plain

STYLE = "rejoin-v1"


class Return(NamedTuple):
    label: str
    cue: str
    beats: float
    minimum: int
    maximum: int


RETURNS = {
    "counter": Return("İtirazdan sonra sözü alma",
                      "İtirazın son hecesini duy, cevaba çevik gir ve açıklarken yavaşla.", .85, 140, 225),
    "explain": Return("Şaşkınlıktan sonra açıklama",
                      "Şaşkınlığını fark et, kısa bir an tanı ve ilk sözü net söyle.", 1.65, 285, 430),
    "warm": Return("Samimi sohbete dönüş",
                   "Son sözünü yakala, aranızdaki yakınlığı ilk vurguda duyur.", 1.05, 175, 295),
}
_WARM = re.compile(r"\b(?:dostun\w*|dostca|samimi\w*|sicak\w*|icten\w*|sakalas\w*|sakayla|takil|"
                   r"muzip\w*|gulumse\w*|neseyle|tatli bir inatla)\b")
_OBJECT = re.compile(r"^(?:hayir|itiraz ediyorum|olur mu hic|haksizsin|yaniliyorsun|imkansiz|asla)\b")
_COUNTER = re.compile(r"^(?:ama|oysa|iyi de|hayir|birak da|dinle|beni dinle|bak|sen de)\b")
_FACT = re.compile(r"^(?:evet|hayir|aynen|elbette|dogru|yani|cunku|yok|tam olarak|iste)\b")
_FIXED = re.compile(r"\b(?:agir agir|yavas\w*|durak\w*|tek nefeste|soluk\w*|nefes\w*|"
                    r"bekle\w*|es ver|ara ver|tereddut\w*|fisild\w*|bagir\w*|haykir\w*|"
                    r"mesafeli|resmi|soguk\w*|alay\w*|sozunu kesme|kesmeden|acele etme|"
                    r"gulumseme(?:den|sin)?|(?:samimi|sicak) (?:olma|davranma))\b")


def _familiar(cast, first, other):
    """Require the book's own relationship. A first name alone is insufficient."""
    actor = cast.get(first["speaker"]) or {}
    partner = cast.get(other["speaker"]) or {}
    if not partner.get("name"):
        return False
    names = {radio_address.name_key(n) for n in (partner["name"], *partner.get("aliases", []))}
    contacts = radio_habits.clean(actor.get("speech")).get("address", [])
    forms = {c["form"] for c in contacts if radio_address.name_key(c["name"]) in names}
    return forms == {"samimi"}


def _choose(first, other, back, script):
    if (not radio_dialogue._pair(first, other) or not radio_dialogue._pair(other, back)
            or first["speaker"] != back["speaker"] or first.get("character") != back.get("character")
            or first["pause_ms"] < 0 or not 0 <= other["pause_ms"] <= 320
            or back.get("pause_ms", 0) < 0 or len(other["text"].split()) > 12
            or other["text"].rstrip().endswith(("…", "...", "—", "–"))
            or back.get("emotion") not in (None, "resolve", "joy")
            or back.get("listening") or radio_habits.in_disguise(script, first, other, back)):
        return
    mid, cue = (plain(radio_emotion._parts(t, script)[1]) for t in (other, back))
    if (_FIXED.search(cue) or radio_turns.WAIT.search(cue) or radio_turns.CUT.search(cue)
            or radio_interplay.let_finish(cue) or radio_emotion.MASK.search(cue)
            or radio_turns.choose(other, dict(back, direction=cue)) in ("cut_in", "pickup", "echo", "quick_answer")):
        return
    words, answer = plain(other["text"]), plain(back["text"])
    mood = other.get("emotion") or radio_emotion._hint(mid)
    if (other.get("listening") in radio_listener.ECHOES or mood == "surprise"
            or other.get("listening") == "hold"):
        if (other["text"].rstrip().endswith("?") and len(words.split()) <= 6
                and not back["text"].rstrip().endswith("?") and not radio_turns.FAST.search(cue)
                and (_FACT.search(answer) or re.search(r"\b(?:acikla\w*|izah et|ayrintiya gir)\b", cue))):
            return "explain"
        return
    if other.get("listening") or mood in ("fear", "sorrow", "doubt", "shame", "urgency", "worry", "neutral"):
        return
    if (_OBJECT.search(words) and not first["text"].rstrip().endswith("?")
            and (mood == "anger" or re.search(r"\b(?:itiraz\w*|tersle|cikis|karsi cik)\b", mid))
            and (_COUNTER.search(answer) or re.search(r"\b(?:israr et|karsilik ver|savun\w*)\b", cue))):
        return "counter"
    # A firm ending is independent of how quickly the reply starts.
    opening = plain(radio_emotion._parts(back, script)[1].split(".")[0])
    if (mood != "anger" and _WARM.search(opening) and not radio_turns.FAST.search(opening)
            and _familiar(script.get("cast") or {}, back, other)):
        return "warm"


def prepare(script):
    """Freeze a single instruction per exchange, independent of recording group boundaries."""
    if script.get("return_style") != STYLE:
        return
    frames = radio_context.frames(script)
    cast = script.get("cast") or {}
    for scene in script["scenes"]:
        lines = scene["lines"]
        members = {t["speaker"] for t in lines if t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
        last = -1
        for i, line in enumerate(lines):
            line.pop("turn_return", None)
            if (next(frames) != "present" or line["speaker"] not in members
                    or line.get("perspective", "scene") != "scene"
                    or (line.get("space") or scene.get("space")) in ("telephone", "none")
                    or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))
                    or radio_interplay._protected(line) or line.get("ambient_state") not in (None, "normal")
                    or any(line.get(field) for field in ("insight", "subtext", "undertone", "trust", "perception",
                                                         "sound_reply", "sound_beat", "hesitation_after"))):
                last = i
                continue
            if i-last < 3:
                continue
            first, other = lines[i-2:i]
            kind = _choose(first, other, line, script)
            if (kind and radio_address.listener(first, cast, members) == other["speaker"]
                    and radio_address.listener(other, cast, members) == line["speaker"]
                    and radio_address.listener(line, cast, members) == other["speaker"]):
                line["turn_return"] = kind
                last = i


def reading(script, line):
    kind = line.get("turn_return")
    if script.get("return_style") == STYLE and isinstance(kind, str) and kind in RETURNS:
        return kind


def target(kind, intervals, previous_ms, pace):
    """Let the last two deliveries set the pace, within the bounds of the intention."""
    gesture = RETURNS[kind]
    pulse = min(260, max(140, median(intervals)))
    shift = {"atik": -20, "ölçülü": 20}.get(pace, 0)
    if previous_ms is not None:
        shift += min(25, max(-25, .15*(previous_ms-240)))
    return min(gesture.maximum, max(gesture.minimum, 5*round((pulse*gesture.beats+shift)/5)))
