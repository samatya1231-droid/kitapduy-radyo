"""A speaker noticing a visible change in the listener during one continuous take."""
import re
from typing import NamedTuple

import radio_line_arc
from radio_reaction import plain
from radio_wordmarks import words

STYLE = "face-reaction-v1"


class Reading(NamedTuple):
    label: str
    cue: str
    db: float


READINGS = {
    "downcast": Reading("Yüzü düştü", "karşındakinin yüzü düşünce biraz yavaşla, sesini yumuşat.", -.45),
    "smile": Reading("Gülümsedi", "karşındaki gülümseyince sesine hafif bir sıcaklık kat.", .22),
    "puzzled": Reading("Kafası karıştı", "anlamadığını yüzünden oku. Kalanını tane tane söyle.", -.15),
    "afraid": Reading("Gözlerinde korku belirdi", "gözlerindeki korkuyu gör. Ürkütmeden, sakin ve net konuş.", -.5),
}
SCHEMA = {
    "type": "object", "required": ["listener", "expression", "after_word"],
    "properties": {
        "listener": {"type": "string"},
        "expression": {"type": "string", "enum": list(READINGS)},
        "after_word": {"type": "string", "maxLength": 30},
    },
}
GUIDE = (
    "\nYalnız kaynakta konuşan, kendi repliği sürerken karşısındakinin yüzündeki değişimi görüp "
    "söyleyişini değiştiriyorsa konuşana face_reaction ver. listener dinleyenin kadrodaki tam adı. "
    "expression yüzü düştüyse downcast, gülümsediyse smile, anlamadığı belliyse puzzled, korktuysa afraid. "
    "after_word değişimden hemen önceki doğal durağın son kelimesi olsun, metinde bir kez geçsin. "
    "Her biri en az iki kelimelik 2–4 düşünce gerekir. direction ilk niyeti versin. emotion, emotion_arc, "
    "phrase_intent ve focus_word boş kalsın. Mimik veya söz uydurma, tepkiyi sesli metne ekleme. "
    "Telefon, anı, görünmeyen yüz veya belirsizlikte face_reaction null."
)
_HIDDEN = re.compile(r"\b(?:telefon\w*|telsiz\w*|karanlikta|sirt\w* donuk|arkasi donuk|"
                     r"goz\w* kapali|yuzunu (?:gorme\w*|gorem\w*|sakla\w*|cevir\w*)|"
                     r"baska oda\w*|yan oda\w*|kapi\w* ardi\w*|bakis\w* kacir\w*)\b")
_CONFLICTS = ("emotion", "emotion_arc", "emotion_hold", "phrase_intent", "focus_word", "smile_hint",
              "smile_exchange", "physical_state", "physical_beat", "sound_beat", "sound_reply", "sound_reaction",
              "listening", "notices", "knowledge", "insight", "perception", "subtext", "undertone", "trust_change",
              "private_exchange", "checked_anger", "pace_turn", "turn_return", "hesitation_after", "rethink",
              "listener_beat", "word_reaction", "affection", "hurt", "trust", "reply_intent")


def _lower(text):
    return text.replace("İ", "i").replace("I", "ı").lower()


def boundary(text, anchor):
    """Locate the end of one thought. Never accept a fragment, a repeated word or a guessed offset."""
    counts = radio_line_arc.sections(text, minimum=2)
    if not counts or not isinstance(anchor, str) or not re.fullmatch(r"[^\W\d_]{1,30}", anchor):
        return
    tokens = re.findall(r"\w+", text)
    if (len(tokens) != sum(counts) or words(text).split().count(words(anchor)) != 1):
        return
    index = 0
    for cut, count in enumerate(counts[:-1], 1):
        index += count
        word = tokens[index-1]
        if _lower(word) == _lower(anchor):
            return cut, word


def _visible(script, line):
    from radio_emotion import _parts

    local = _parts(line, script)[1]
    return (line.get("perspective", "scene") == "scene" and line.get("space") != "telephone"
            and line.get("movement") in (None, "near", "still", "turn")
            and (line.get("projection") or {}).get("kind") in (None, "near")
            and not _HIDDEN.search(plain(local+" "+line["text"])))


def prepare(script):
    """Resolve the named listener against the staged scene before sending any direction to TTS."""
    if script.get("face_style") != STYLE:
        return
    import radio_context
    import radio_emotion
    import radio_hurt
    import radio_turns

    for scene in script["scenes"]:
        lines = scene["lines"]
        if not any("face_reaction" in line for line in lines):
            continue
        frames = list(radio_context.frames({"scenes": [scene]}))
        members = {t["speaker"] for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        for i, line in enumerate(lines):
            note = line.pop("face_reaction", None)
            if not isinstance(note, dict):
                continue
            kind = note.get("expression")
            pause = line.get("pause_ms", 0)
            local = plain(radio_emotion._parts(line, script)[1])
            if (not isinstance(kind, str) or kind not in READINGS or any(line.get(k) for k in _CONFLICTS)
                    or not isinstance(pause, (int, float)) or pause < 0 or not _visible(script, line)
                    or any(p.search(local) for p in (radio_line_arc._SKIP, radio_turns.WAIT,
                                                     radio_turns.CUT, radio_turns.FAST))):
                continue
            pair = radio_hurt.direct_pair(script, scene, line, members, frames[i])
            if not pair or script["cast"][pair[1]]["name"] != note.get("listener"):
                continue
            # A later return cannot make a listener who just turned away visible retroactively.
            j = i-1 if i and lines[i-1].get("speaker") == pair[1] else i+1
            if (j >= len(lines) or lines[j].get("speaker") != pair[1] or frames[j] != "present"
                    or not _visible(script, lines[j]) or (lines[j].get("pause_ms") or 0) < 0
                    or (line.get("projection") or {}).get("listener", note["listener"]) != note["listener"]):
                continue
            point = boundary(line["text"], note.get("after_word"))
            if point:
                cut, word = point
                line["face_reaction"] = dict(listener=note["listener"], expression=kind, after_word=word, cut=cut)


def cue(note):
    return f'«{note["after_word"]}» sözünden sonra {READINGS[note["expression"]].cue}'


def freeze(script, scenes):
    """Only report a change the actor actually received."""
    if script.get("face_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if not turn.get("_face"):
                line.pop("face_reaction", None)


def mark(script, rows, lines):
    if script.get("face_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        note = line.get("face_reaction")
        if (note and row["mode"] == "scene" and row.get("space") != "telephone"
                and row.get("action_frame") != "reported" and note.get("expression") in READINGS
                and boundary(line["text"], note.get("after_word")) == (note.get("cut"), note.get("after_word"))):
            row["face_reaction"] = dict(note, status="directed")
            row["_keep_air"] = True


def levels(note, spans, samples):
    """Make only a small move on the first phrase after the glance, preserving the opening."""
    if not radio_line_arc.balanced(spans, samples):
        return
    levels = [(0., 0.)] * len(spans)
    levels[note["cut"]] = (0., READINGS[note["expression"]].db)
    return levels
