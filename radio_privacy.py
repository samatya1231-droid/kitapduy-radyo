"""A speaker may return to a deferred subject once the same listener is alone with them."""

import re

import radio_address
import radio_context
import radio_distance
import radio_emotion
import radio_habits
import radio_knowledge
import radio_subtext
import radio_turns
from radio_profiles import PRIVACY_STYLE as STYLE, plain as name_key
from radio_reaction import plain

LABELS = {"hold": "Başkalarının yanında sözünü sakındı", "open": "Baş başa, içini açtı",
          "formal": "Baş başa, saygılı ve içten", "careful": "Baş başa, hâlâ temkinli"}
CUES = {
    "hold": "Yalnız ona hitap et. Son sözü biraz tut, fısıldama.",
    "open": "İlk sözü tart. Sonra gevşe, yalnız ona içtenlikle anlat.",
    "formal": "Saygını koru. Gerginliği bırak, ona daha içten anlat.",
    "careful": "Biraz rahatla. Açık konuş, aranızdaki mesafeyi koru.",
}
_PUBLIC = {"baskalari duyabilir", "baskalari da duyabilir", "burada bizi duyabilirler",
           "yanimizda baskalari var", "yaninizda baskalari var", "burada baskalari var"}
_ALONE = {"bas basasiniz", "ikiniz yalnizsiniz", "bas basayiz", "yalniziz", "ikimiz kaldik",
          "burada ikimizden baska kimse yok"}
_PROMPT = {"ne soyleyecektin", "ne diyecektin", "bana ne soyleyecektin", "demin ne soyleyecektin"}
_DEFER = re.compile(r"(?:(?:bunu )?(?:herkesin icinde|onlarin yaninda|baskalarinin yaninda) "
                    r"(?:soyleyemem|konusamam|anlatamam|konusmayalim)|"
                    r"(?:burada olmaz |simdi olmaz )?(?:burada )?(?:bizi |seni )?duyabilirler)")
# Without a topic tag, an invitation alone cannot distinguish a confession from a change of subject.
_PERSONAL = re.compile(r"\b(?:seni (?:cok )?(?:ozledim|ozluyorum|seviyorum)|sana (?:soyleyemedim|yalan soyledim)|"
                       r"korkuyorum|korktum|pismanim|utaniyorum|itiraf ediyorum|"
                       r"\w+(?:seydin|saydin)\b.*\b\w+(?:rdim|rdum|zdim|zdum))\b")
_DENY = re.compile(r"\b(?:yalniz degil\w*|bas basa degil\w*|biri var|biri geliyor|bizi dinliyor\w*|"
                   r"duyabilirler|vazgectim|soylemeyecegim|konusmayalim|anlatamam|bos ver|onemli degil|"
                   r"konusamam|gerek yok|sonra konusuruz|burada olmaz|sana ne|"
                   r"soyleyemem|soylemek istemiyorum|anlatmak istemiyorum|konusmak istemiyorum)\b")
_FIXED = re.compile(r"\b(?:fisilda\w*|bagir\w*|kisik\w*|haykir\w*|sesini (?:kis\w*|degistir\w*)|"
                    r"ayni tonla|tonunu (?:koru|degistirme)|duygusuz|tersle\w*|alay\w*|saka\w*|"
                    r"taklit\w*|rol yap\w*|gibi davran\w*|sanki|hayal et\w*|soguk\w*|sert\w*)\b")


def _statements(text):
    # A question about being alone, a conditional or a quoted line cannot clear the room.
    return {re.sub(r"^(?:simdi|artik) ", "", plain(p)) for p in re.split(r"[.!]\s*", text)
            if p.strip() and not re.search(r"[?…]", p)}


def _opens_up(text, cue):
    """Declining again or merely announcing privacy is not a disclosure."""
    if re.search(r"[?…]|\.{2,}", text) or _DENY.search(plain(text + " " + cue)):
        return False
    content = _statements(text) - _ALONE
    return sum(len(part.split()) for part in content) >= 3 or any(_PERSONAL.fullmatch(part) for part in content)


def _live(script, scene, line, frame):
    return (line.get("speaker") in script["cast"] and line.get("perspective", "scene") == "scene"
            and frame == "present" and scene.get("space") not in ("none", "telephone")
            and line.get("space") != "telephone" and line.get("pause_ms", 0) >= 0
            and not radio_address._QUOTED.search(line["text"])
            and not radio_address._REPORT.search(plain(line["text"]))
            and not radio_habits.in_disguise(script, line) and not radio_subtext.deceptive(line, script))


def _kind(line, listener, script):
    actor = script["cast"][line["speaker"]]
    names = {name_key(n) for n in (listener["name"], *(listener.get("aliases") or []))}
    forms = {c["form"] for c in radio_habits.clean(actor.get("speech")).get("address", [])
             if name_key(c["name"]) in names}
    if (line.get("trust") or line.get("held_address") or line.get("hurt")
            or (line.get("rapport") or {}).get("stage") == "reserved"):
        return "careful"
    if "resmi" in forms:
        return "formal"
    if "mesafeli" in forms and (line.get("rapport") or {}).get("stage") != "easy":
        return "careful"
    return "open"


def prepare(script):
    """Work in script order. Never take a quiet room or a two-person cast as proof."""
    if script.get("privacy_style") != STYLE:
        return []
    cast = script["cast"]
    frames = radio_context.frames(script)
    pending = {}
    number = 0
    for scene in script["scenes"]:
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") in cast
                   and t.get("perspective", "scene") == "scene" and t.get("action_frame") != "reported"}
        invitation = None
        for line in scene["lines"]:
            number += 1
            frame = next(frames)
            line.pop("private_exchange", None)
            previous, invitation = invitation, None
            if not _live(script, scene, line, frame):
                pending = {k: n for k, n in pending.items() if k[1]}
                continue
            hint = line.get("privacy") or {}
            text = line["text"].strip()
            words = plain(text)
            held = bool(_DEFER.fullmatch(words) and not re.search(r"[?…]", text))
            if not (hint or held or previous or (pending and "?" in text) or any(not key[1] for key in pending)):
                continue
            cue = radio_emotion._parts(line, script)[1]
            if _FIXED.search(plain(cue)) or radio_knowledge._PRETEND.search(plain(cue)):
                continue
            # “Herkesin içinde” names the audience, not the addressee.
            target_line = dict(line, text="") if held else line
            name = radio_distance._listener(target_line, cast, members, plain(cue))
            speaker = cast[line["speaker"]]["name"]
            for key in list(pending):
                if not key[1] and (set(key[0]) != {speaker, name} or radio_emotion._time_cut(line)
                                   or number-pending[key] > 6):
                    del pending[key]
            if not name or line["speaker"] not in members:
                continue
            if speaker == name:
                continue
            pair = speaker, name
            facts = _statements(text) | _statements(cue)
            public = held or line.get("ambient_state") == "crowd" or bool(facts & _PUBLIC)
            alone = bool(facts & _ALONE) and not public and not _DENY.search(plain(text + " " + cue))
            if alone and text.endswith("?") and plain(text.split(".")[-1]) in _PROMPT:
                invitation = (name, speaker)
            topic = radio_knowledge._topic(hint.get("topic"))
            event = hint.get("event")
            if hint and (not topic or event not in ("hold", "resume")):
                continue
            if public and (event == "hold" or held and not hint):
                if facts & _ALONE or "?" in text or line.get("insight"):
                    continue
                pending[pair, topic] = number
                line["private_exchange"] = {"kind": "hold", "name": name, "line": number}
            elif (not public and (alone or previous == pair) and _opens_up(text, cue)
                    and (event == "resume" or not hint and previous == pair and _PERSONAL.search(words))):
                source = pending.pop((pair, topic), None)
                if not source:
                    continue
                listener = next(a for a in cast.values() if a and a["name"] == name)
                line["private_exchange"] = {"kind": _kind(line, listener, script), "name": name,
                                            "line": number, "from_line": source}
        # Only explicitly named subjects can be resumed in a later scene.
        pending = {key: n for key, n in pending.items() if key[1]}
    return [{"konuşan": a, "muhatap": b, "konu": topic} for (a, b), topic in pending]


def cue(script, line, local):
    note = line.get("private_exchange")
    if not note or script.get("privacy_style") != STYLE:
        return
    if (any(line.get(k) for k in ("trust", "hurt", "affection", "projection", "perception", "emotion_arc",
                                  "physical_beat", "word_reaction", "smile_hint", "reply_intent", "pace_turn",
                                  "turn_return", "sound_reply", "phrase_intent", "focus_word"))
            or line.get("emotion") not in (None, "neutral")
            or any(p.search(plain(local)) for p in (radio_turns.WAIT, radio_turns.CUT, radio_turns.FAST))):
        return
    return CUES.get(note["kind"])


def freeze(script, scenes):
    if script.get("privacy_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if note := line.get("private_exchange"):
                note["played"] = turn.get("_privacy") == note["kind"]


def mark(script, lines, rows):
    """A comparison needs two verified actor cues and two reliable line boundaries."""
    if (script or {}).get("privacy_style") != STYLE:
        return
    held = {}
    for line, row in zip(lines, rows, strict=True):
        row.pop("private_exchange", None)
        note = line.get("private_exchange") or {}
        if (not note.get("played") or note.get("line") != row["line"] or row["mode"] != "scene"
                or row.get("name") != line.get("character") or row.get("space") == "telephone"
                or row.get("action_frame") == "reported" or row.get("reply_alignment") == "uncertain"
                or row.get("_overlap") or row.get("_intentional")):
            continue
        pair = row["name"], note["name"]
        if note["kind"] == "hold":
            held[row["line"]] = pair
        elif held.get(note.get("from_line")) != pair:
            continue
        row["private_exchange"] = dict(note)
