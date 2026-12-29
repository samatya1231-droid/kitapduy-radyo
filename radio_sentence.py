"""One change of pace within a spoken Turkish line. Never split the take."""

import re

from radio_reaction import plain
from radio_wordmarks import SR, checked_frames, words

STYLE = "sentence-rhythm-v1"
LABELS = {"reveal": "Önemli haber", "excited": "Artan heyecan", "persuade": "İkna"}
GUIDE = (
    "\nSeyrek olarak, tek cümlede iki düşünce varsa phrase_intent seç. "
    "Önemli bilgiyi sona saklıyorsa reveal, konuşurken heyecanı artıyorsa excited, "
    "karşısındakini bir gerekçeyle ikna ediyorsa persuade kullan. "
    "Persuade seçersen ikinci kısımdaki gerekçeyi taşıyan tek sözcüğü focus_word ile ver. "
    "Anlatıda, sıradan sözde, başka bir duyguyu oynarken veya niyet belirsizse null bırak. "
    "Sırf bunun için cümleyi değiştirme, ritim notlarını metne yazma."
)

_BOUNDARY = re.compile(r"[,;:]\s+|\s+(?=(?:ama|fakat|çünkü|oysa|ancak)\s)", re.I)
_FIXED = re.compile(
    r"\b(?:tek nefeste|soluksuz|nefes\w*|yavas\w*|agir agir|hiz\w*|acele\w*|durak\w*|bekle\w*|"
    r"es ver|ara ver\w*|tekduze\w*|duz oku|ayni (?:hiz|ton|ritim)\w*|tane tane|vurgula\w*|"
    r"bastir\w*|sakla\w*|gizle\w*|belli etme\w*|alay\w*|sogukkanli\w*|heyecanlanma\w*)\b")
_NOTES = {"onemli haberi ver": "reveal", "heyecanla soyle": "excited",
          "heyecanin artsin": "excited", "ikna et": "persuade", "onu ikna et": "persuade"}


def normalize(line, local):
    """Use only an authored intention, never a feeling mentioned in the spoken text."""
    kind = line.get("phrase_intent")
    if kind is None:
        kind = _NOTES.get(plain(local))
    if (isinstance(kind, str) and kind in LABELS and line.get("perspective") == "scene"
            and line.get("speaker") != "N" and line.get("action_frame") != "reported"):
        line["phrase_intent"] = kind
    else:
        line.pop("phrase_intent", None)


def boundary(text):
    """A single substantial break, not a list, a vocative or a quoted line."""
    if re.search(r'[\d“”"«»…—–\n]|\.{2}|[.?!].+\S', text.strip()):
        return
    parts = _BOUNDARY.split(text.strip())
    if len(parts) != 2:
        return
    left, right = (words(p).split() for p in parts)
    if (min(len(left), len(right)) < 3 or len(left)+len(right) > 24
            or left[-1] in ("ve", "ama", "fakat", "bir", "en", "cok", "ile", "cunku")
            or right[0] in ("de", "da", "ki", "mi", "mu", "ve", "ile", "icin", "gibi")):
        return
    return len(left)


def reading(script, original, turn, beat, local, actor):
    """Keep one playable intention. Defer to authored tempo and existing performance arcs."""
    import radio_address
    import radio_focus
    import radio_turns

    kind = original.get("phrase_intent")
    if (not isinstance(kind, str) or kind not in LABELS or original.get("speaker") == "N"
            or original.get("perspective", "scene") != "scene" or original.get("pause_ms", 0) < 0
            or original.get("action_frame", "present") != "present" or original.get("space") == "telephone"
            or any(original.get(k) for k in ("emotion_arc", "emotion_hold", "subtext", "undertone", "trust",
                                             "insight", "notices", "perception", "pace_turn", "turn_return",
                                             "reply_intent", "affection", "hurt", "projection", "physical_beat",
                                             "sound_reply", "sound_beat", "hesitation_after", "rethink"))
            or any(turn.get(k) for k in ("_response", "_wait", "_entrance", "_handoff", "_interrupted",
                                         "_yield_floor", "_expressive", "_identity_protected", "_finish_sentence",
                                         "_offer_sentence"))):
        return
    if original.get("emotion") or beat:
        if not (kind == "excited" and original.get("emotion") in (None, "joy") and beat and beat.get("emotion") == "joy"
                and beat.get("stage") in ("begin", "rise") and beat.get("source") in ("script", "direction")
                and not beat.get("from_emotion")):
            return
    text = original["text"]
    cue = plain(local)
    if (radio_address._REPORT.search(plain(text)) or radio_address._QUOTED.search(text) or _FIXED.search(cue)
            or any(p.search(cue) for p in (radio_turns.WAIT, radio_turns.FAST, radio_turns.CUT))):
        return
    cut = boundary(text)
    if not cut:
        return
    info = {"kind": kind, "cut": cut}
    focus = None
    if kind == "persuade":
        # Reuse the question/contrast planner's exact Turkish token matching.
        focus = (radio_focus.saved(original) if script.get("focus_locked") else
                 radio_focus._choose(text.strip(), None, original.get("focus_word")))
        if (not focus or focus["kind"] != "script" or focus["index"] < cut
                or plain(focus["word"]) in ("ama", "cunku", "fakat", "ancak", "oysa")):
            return
        cue = f'İsteği doğal söyle. Gerekçede “{focus["word"]}” sözcüğüne bağırmadan ağırlık ver.'
    elif original.get("focus_word") or original.get("word_focus"):
        return
    elif kind == "reveal":
        cue = "Kendi hızınla gir. Haberi verirken biraz yavaşla, son heceyi tamamla."
    else:
        pace = (actor.get("speech") or {}).get("pace")
        if pace == "atik":
            cue = "Heyecanın ikinci kısımda artsın. Kelimeleri sıkıştırmadan vurgularını canlandır."
        else:
            cue = "Heyecanın büyüsün. İkinci kısımda hafifçe hızlan, son sözü net bitir."
    return info, cue, focus


def freeze(script, scenes):
    if script.get("sentence_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("sentence_rhythm", None)
            if turn.get("_sentence"):
                line["sentence_rhythm"] = dict(turn["_sentence"])


def mark(script, rows, lines):
    if script.get("sentence_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        note = line.get("sentence_rhythm")
        if (isinstance(note, dict) and isinstance(note.get("kind"), str) and note["kind"] in LABELS
                and note["kind"] == line.get("phrase_intent") and type(note.get("cut")) is int
                and note["cut"] == boundary(line["text"]) and row["mode"] == "scene"
                and not row.get("_overlap") and row.get("space") != "telephone"
                and row.get("action_frame") != "reported" and row.get("reply_alignment") != "uncertain"):
            row["sentence_rhythm"] = {"kind": note["kind"], "cut": note["cut"]}


def rests(rows, lines, base, gaps):
    """Touch only a single verified inter-clause silence, preserving all word samples."""
    import numpy as np
    import radio_breath_plan
    import radio_pause

    ms = SR//1000
    for row, line in zip(rows, lines, strict=True):
        note = row.get("sentence_rhythm")
        if (not note or note["kind"] == "persuade" or row.get("during", "none") != "none"
                or row.get("music_cue", "none") != "none"
                or any(row.get(k) for k in ("_keep_air", "_projected", "_intentional", "_overlap", "listening",
                                             "response", "impulse", "handoff", "physical_beat", "reaction"))):
            continue
        a, b = row["start_frame"], row["end_frame"]
        tokens = words(line["text"]).split()
        marks = checked_frames(row.get("_word_frames"), len(tokens), b-a)
        if not marks:
            continue
        cut = note["cut"]
        end, start = marks[cut-1][1], marks[cut][0]
        if not 150*ms <= start-end <= 570*ms:
            continue
        if row.get("breath_reading") and not radio_breath_plan.quiet_interval(base[a+end:a+start]):
            continue
        matches = [(a+x, a+y) for x, y in radio_pause._pauses(base[a:b, 0])
                   if end <= x and y <= start]
        if len(matches) != 1:
            continue
        left, right = matches[0]
        if (any(left < g.right and g.left < right for g in gaps)
                or not radio_pause.clean_break(base, left, right)):
            continue
        if note["kind"] == "reveal":
            trim = max(-85*ms, start-end-290*ms)
            if trim > -45*ms:
                continue
        else:
            # Don't rush a take with dense articulation or a very short real pause.
            syllables = sum(c in "aeiou" for c in "".join(tokens))
            if syllables*SR > 7.4*(marks[-1][1]-marks[0][0]-(start-end)):
                continue
            trim = min(90*ms, right-left-200*ms, start-end-250*ms)
            if trim < 45*ms:
                continue
        center = (left+right)//2
        half = max(0, trim)//2+12*ms
        region = base[center-half:center+half]
        if np.max(abs(region)) < .003 and np.max(np.mean(region**2, axis=0)) < 10**(-63/10):
            yield row["line"], left, right, trim
