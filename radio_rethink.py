"""A speaker reconsiders a thought in the same take. Never rewrite dialogue."""

import re
from typing import NamedTuple

from radio_reaction import plain
from radio_wordmarks import words

STYLE = "rethink-v1"


class Reading(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    # Subtle changes towards the end of the first thought and into the next one.
    edges_db: tuple[float, float]


READINGS = {
    "correct": Reading("Kendini düzeltme",
                       "Yanıldığını o anda fark et. Kısaca dur, doğru sözü net vurgula.", 300, (-.35, .55)),
    "regret": Reading("Söylediğine pişman olma",
                      "Söylediğine o anda pişman ol. Bir an dur, sesini kısmadan yumuşa.",
                      420, (.20, -.65)),
    "withdraw": Reading("Söylemekten vazgeçme",
                        "Söyleyecek gibi başla. Son anda dur, vazgeçtiğini sezdirerek açıkça bitir.",
                        380, (-.55, -.30)),
}

GUIDE = (
    "\nKaynakta kişi aynı replikte kendini düzeltiyor, söylediğine pişman oluyor veya "
    "söylemekten vazgeçiyorsa iki düşünceyi aynı replikte tut. Dönüşü uygun noktalamayla "
    "göster, niyeti direction alanına yaz. Kaynakta olmayan özür, tekrar veya tereddüt ekleme."
)

_BREAK = re.compile(r"(?:\.{3}|…|[—–]|[.!]+(?=\s)|,(?=\s))\s*")
_REPORT = re.compile(r"\b(?:dedi|dedim ki|demisti\w*|diyordu\w*|diye|soylemisti\w*|anlatti\w*)\b")
_SKIP = re.compile(r"\b(?:alay\w*|saka\w*|rol yap\w*|taklit\w*|tekduze\w*|duz oku|tek nefeste|"
                   r"duraksama(?:dan)?|duraklama yapma|hic durma|soluksuz|beklemeden|bir cirpida|"
                   r"aceleyle|tereddutsuz|nefes\w*|uzun (?:es|durak\w*)|araya gir\w*|sozunu kes\w*|"
                   r"vurgula\w*|pisman degil\w*|pisman olma|pismanlik duyma|duzeltme|vazgecme|duygusuz\w*)\b")
_REGRET = re.compile(r"(?:(?:bunu|boyle|oyle|onu|sunu|bu sozu) )?(?:soylememeliydim|dememeliydim)|"
                     r"keske (?:(?:bunu|boyle|onu) )?(?:soylemeseydim|demeseydim)|"
                     r"(?:sozumu|lafimi|soyledigimi) geri aliyorum|"
                     r"(?:soyledigime|soylediklerime|bu sozume) pismanim")
_WITHDRAW = re.compile(r"(?:neyse |yok )?(?:bos ver|bosver|bos verin|vazgectim|onemli degil|"
                       r"soylemeyecegim|unut gitsin)|neyse")
_CHANGE = re.compile(r"^(?:hayır|hayir|yok|pardon)\s*[,!]\s*\w", re.IGNORECASE)


def identify(text, cue):
    """Require a single unambiguous switch. Never infer regret from an apology alone."""
    if (not text or re.search(r'[“”"«»‘?]|\d|(?<!\w)[’\x27]|[’\x27](?!\w)', text)
            or _REPORT.search(plain(text)) or _SKIP.search(cue)):
        return
    matches = []
    for point in _BREAK.finditer(text):
        before, after = text[:point.start()].strip(), text[point.end():].strip()
        if not before or not after or not words(before):
            continue
        marker = point.group().strip()
        broken = marker in ("—", "–", "…", "...")
        tail = plain(after)
        if marker != "," and (_REGRET.fullmatch(tail)
                or (tail in ("ozur dilerim", "affet beni", "beni affet")
                    and re.search(r"\b(?:pisman\w*|incittigini anla)\b", cue))):
            kind = "regret"
        elif broken and _WITHDRAW.fullmatch(tail):
            kind = "withdraw"
        elif (re.match(r"^daha dogrusu \w", tail)
              or (broken and _CHANGE.match(after) and not _WITHDRAW.fullmatch(tail))
              or (broken and re.match(r"^(?:yani|demek istedigim|yok yok) \w", tail)
                  and re.search(r"\b(?:duzelt\w*|yanildigini)\b", cue))):
            kind = "correct"
        else:
            continue
        matches.append((kind, len(words(before).split())))
    if len(matches) == 1:
        return matches[0]


def direction(script, original, turn, beat, local, space, actor):
    if (space == "telephone" or original.get("space") == "telephone"
            or original.get("action_frame") == "reported" or original.get("emotion") == "neutral"
            or original.get("pause_ms", 0) < 0 or turn.get("_response") not in (None, "repair")
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_entrance", "_handoff",
                                         "_yield_floor", "_offer_sentence", "_finish_sentence"))
            or any(original.get(k) for k in ("emotion_arc", "trust", "knowledge", "listening", "perception",
                                             "physical_beat", "sound_reply", "sound_beat", "subtext", "projection",
                                             "turn_return", "focus_word", "word_focus", "pace_turn", "hesitation_after"))
            or any(original.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or (beat and (beat.get("stage") in ("held", "peak") or beat.get("source") == "exchange"))):
        return
    choice = identify(original["text"], plain(local))
    if not choice:
        return
    kind, cut = choice
    if script.get("rethink_locked"):
        saved = original.get("rethink")
        return saved if valid(saved, choice) else None
    pace = (actor.get("speech") or {}).get("pace")
    target = READINGS[kind].wait_ms + {"atik": -30, "ölçülü": 35}.get(pace, 0)
    return {"kind": kind, "after_word": cut, "target_ms": target}


def valid(saved, choice):
    return (isinstance(saved, dict) and choice and (saved.get("kind"), saved.get("after_word")) == choice
            and type(saved["after_word"]) is int and type(saved.get("target_ms")) is int
            and saved["target_ms"]-READINGS[choice[0]].wait_ms in (-30, 0, 35))


def freeze(script, scenes):
    """Keep only decisions that fit beside the voice identity and local direction."""
    if script.get("rethink_style") != STYLE or script.get("rethink_locked"):
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("rethink", None)
            if turn.get("_rethink"):
                line["rethink"] = dict(turn["_rethink"])
    script["rethink_locked"] = True


def mark(script, rows, lines):
    if script.get("rethink_style") != STYLE or not script.get("rethink_locked"):
        return
    from radio_emotion import _parts

    for row, line in zip(rows, lines, strict=True):
        saved = line.get("rethink")
        if (saved and row["mode"] == "scene"
                and valid(saved, identify(line["text"], plain(_parts(line, script)[1])))):
            row["rethink"] = dict(saved, status="directed")
            row["_keep_air"] = True
