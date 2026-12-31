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
RESUME_STYLE = "interrupted-thought-v1"
SHARED = "shared_start"
SHARED_CUES = (
    "Onunla aynı anda atıl. Sesini duyunca son heceni tam söyleyip sus, onu dinle.",
    "İkiniz de konuşmak üzeresiniz. Sana yer açtığı an söze gir. Bağırmadan itirazını tamamla.",
    "Son sözünü duyana kadar bekle. İlk çıkışın yumuşasın, duyduğuna kendi ritminle cevap ver.",
)
RESUMPTIONS = {
    SHARED: ("Birlikte söze yeltenme ve karşılık verme", SHARED_CUES[-1]),
    "continue": ("Kesilen cümleyi sürdürme",
                 "Araya gireni duy. Aynı tonda, tek cümlenin ikinci yarısı gibi bağla."),
    "repeat": ("Son sözleri tekrarlayarak dönme",
               "Tekrarı hafif geç. Önceki tınına dön, yeni bilgiye ağırlık ver."),
}
_BREAK = re.compile(r"\b(?:konuyu degistir|vazgec|sozu birak|gecistir|durup dusun|"
                    r"basindan basla|kaldigin yerden (?:devam etme|surdurme)|"
                    r"(?:cumleyi|sozunu) tamamlama|yarim kalan (?:sozu|cumleyi) birak)\b")
_OTHER = ("listening", "face_reaction", "averted_gaze", "emotion_arc", "focus_word",
          "trust_change", "physical_beat", "undertone", "perception", "private_exchange",
          "sound_reply", "sound_beat", "listener_beat", "hesitation_after", "turn_return",
          "pace_turn", "subtext", "insight", "projection", "phrase_intent", "restart_tone")


def abandoned(line):
    return bool(_BREAK.search(plain(line.get("direction"))))


def shared_cues(lines):
    """The actor gives up the turn, not necessarily the argument."""
    a, b, c = lines
    start, enter, reply = SHARED_CUES
    if a.get("emotion") == "anger":
        start = "Öfkeyle aynı anda söze atıl. Onu duyunca heceyi bitirip kendini tut."
    if b.get("emotion") == "anger":
        enter = "Birlikte söze atılın. Sana yer açınca öfkeni ilk vurguda duyur, bağırmadan bitir."
        reply = "İtirazın sonunu dinle. Onun öfkesine kapılmadan alçak ve net cevap ver."
    if c.get("emotion") == "anger" or (not c.get("emotion") and a.get("emotion") == "anger"):
        reply = "Sözünü bitirene kadar dinle. Öfkeni tut, yanıtındaki ilk vurguda biraz duyur."
    return start, enter, reply


def resumptions(script, scene, turns, members):
    """Resolve an interrupted sentence or a voluntary handoff followed by a reply."""
    together = script.get("shared_start_style") == radio_interplay.SHARED_START_STYLE
    if script.get("resume_style") != RESUME_STYLE or not any(
            t.get("_interrupted") or (together and t.get("_yield_floor")) for t in turns):
        return
    cast = script.get("cast") or {}
    lines = scene["lines"]
    frames = list(radio_context.frames({"scenes": [scene]}))
    for i in range(2, len(lines)):
        lead, interject, resume = group = turns[i-2:i+1]
        shared = together and lead.get("_yield_floor") and interject.get("_entrance") == "take_floor"
        if (resume.get("_interrupted") or resume.get("_handoff") or resume.get("_entrance")
                or any(t.get(k) for t in group for k in ("_wait", "_identity_protected", "_effort"))):
            continue
        a, b, c = src = lines[i-2:i+1]
        if shared:
            angry = any(t.get("emotion") == "anger" for t in src)
            if (not 1 <= len(plain(a["text"]).split()) <= 3 or not 2 <= len(plain(b["text"]).split()) <= 16
                    or not 0 <= b["pause_ms"] <= 400 or c["text"].lstrip().startswith(("…", "..."))
                    or radio_dialogue._ends(c, "…", "...") or (resume.get("_expressive") and not angry)
                    or any(t.get("emotion") not in (None, "neutral", "anger") for t in src)
                    or any(t.get("_response") or t.get("_interrupted") for t in group)
                    or any(t.get(k) for t in src for k in ("smile_hint", "affection", "hurt", "physical_state",
                                                           "emotion_hold", "checked_anger", "trust", "outburst"))
                    or tuple(plain(radio_emotion._parts(t, script)[1]) for t in src) != radio_interplay.SHARED_START_CUES):
                continue
        elif (not lead.get("_interrupted") or interject.get("_handoff") != "cut_in"
              or resume.get("_response") not in (None, "resume")
              or not radio_dialogue._ends(a, "—", "–") or not radio_turns.clear_ending(a["text"])
              or not 1 <= len(plain(b["text"]).split()) <= 7 or not 0 <= b["pause_ms"] <= 320
              or any(t.get("_expressive") or t.get("_yield_floor") for t in group)):
            continue
        rooms = {t.get("space") or scene.get("space") for t in src}
        if (not radio_dialogue._pair(a, b) or not radio_dialogue._pair(b, c)
                or a["speaker"] != c["speaker"] or a.get("character") != c.get("character")
                or c.get("pause_ms", 0) < 0 or radio_dialogue._ends(b, "—", "–", "…", "...")
                or radio_dialogue._ends(c, "—", "–") or len(rooms) != 1 or rooms & {"none", "telephone"}
                or "reported" in frames[i-2:i+1] or radio_habits.in_disguise(script, *src)
                or any(radio_interplay._protected(t) or radio_address._QUOTED.search(t["text"])
                       or radio_address._REPORT.search(plain(t["text"])) or radio_emotion._time_cut(t)
                       or t.get("ambient_state") not in (None, "normal") or any(t.get(k) for k in _OTHER)
                       for t in src)
                or any(radio_address.listener(t, cast, members) != target["speaker"]
                       for t, target in ((a, b), (b, c), (c, b)))):
            continue
        if shared:
            together = False
            yield i, SHARED
            continue
        cues = [plain(radio_emotion._parts(t, script)[1]) for t in src]
        if (not radio_turns.CUT.search(cues[1]) or not radio_dialogue._REJOIN.search(cues[2])
                or any(_FIXED.search(cue) or _BREAK.search(cue) or radio_turns.WAIT.search(cue)
                       or radio_interplay.let_finish(cue) for cue in cues)):
            continue
        left, right = (plain(t["text"]).split() for t in (a, c))
        # A repeated lead-in must be written in the book and followed by new words.
        repeated = any(left[-n:] == right[:n] for n in range(2, min(len(left)+1, len(right))))
        # A repeated phrase like "hemen altında" can look like an urgent
        # command in isolation. Only the exact, directed repetition overrides it.
        if repeated or resume.get("_response") == "resume":
            yield i, "repeat" if repeated else "continue"


def freeze(script, scenes):
    """Store only the decision that survived all three acting directions."""
    if script.get("resume_style") != RESUME_STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = [t for take in recorded["lines"] for t in take.get("turns", [take])]
        for i, (line, turn) in enumerate(zip(scene["lines"], turns, strict=True)):
            line.pop("resumption", None)
            kind = turn.get("_resumption")
            if (i >= 2 and kind == SHARED and script.get("shared_start_style") == radio_interplay.SHARED_START_STYLE
                    and turns[i-2].get("_yield_floor") and turns[i-1].get("_entrance") == "take_floor"
                    and all(cue in t["direction"] for cue, t in zip(
                        shared_cues(scene["lines"][i-2:i+1]), turns[i-2:i+1], strict=True))):
                line["resumption"] = SHARED
            elif (i >= 2 and kind in ("repeat", "continue") and turns[i-2].get("_interrupted")
                    and turns[i-1].get("_handoff") == "cut_in" and RESUMPTIONS[kind][1] in turn["direction"]):
                line["resumption"] = kind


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


def mark(script, rows, lines):
    """Reserve both sides of the interruption for the stereo timing pass."""
    if script.get("resume_style") != RESUME_STYLE:
        return
    for i in range(2, len(rows)):
        kind = lines[i].get("resumption")
        if not isinstance(kind, str) or kind not in RESUMPTIONS:
            continue
        first, other, back = group = rows[i-2:i+1]
        if (first["name"] != back["name"] or first["name"] == other["name"]
                or len({r["scene"] for r in group}) != 1 or len({r.get("space") for r in group}) != 1
                or any(r["mode"] != "scene" or r.get("space") in ("none", "telephone")
                       or r.get("action_frame") == "reported" or r.get("resumption") for r in group)
                or any(radio_turns.protected(a, b) for a, b in ((first, other), (other, back)))):
            continue
        if kind == SHARED and script.get("shared_start_style") != radio_interplay.SHARED_START_STYLE:
            continue
        for row, role in ((other, "enter" if kind == SHARED else "cut"), (back, "return")):
            row["resumption"] = dict(kind=kind, role=role, from_line=first["line"], status="protected")


def resume_target(info, actor, pulse, written):
    pace = ((actor or {}).get("speech") or {}).get("pace")
    shift = {"atik": -15, "ölçülü": 20}.get(pace, 0)
    if pulse is not None:
        shift += round((pulse-200)*.25)
    if info["kind"] == SHARED:
        if info["role"] == "enter":
            return min(110, max(65, 85+shift))
        return max(written, min(380, max(235, 290+shift)))
    if info["role"] == "cut":
        return max(80, min(135, 100+shift))
    base = 220 if info["kind"] == "repeat" else 165
    return max(written, min(260, max(135, base+shift)))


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
