"""Follow the same two actors across a short conversation, before splitting takes."""

import re
from typing import NamedTuple

import radio_turns
from radio_reaction import classify, plain, play

STYLE = "dialogue-v2"

_DEFER = re.compile(r"^(?:(?:bunu|onu|o konuyu|bu konuyu) )?(?:simdi (?:degil|olmaz)|"
                    r"sonra (?:konusalim|konusuruz|anlatirim|anlatacagim|soylerim|bakariz)|"
                    r"(?:sonraya|yarina) birak(?:sak|alim|san))\b")
_DODGE = re.compile(r"\b(?:konuyu degistir|gecistir|cevaptan kacin)\b")
_RETURN = re.compile(r"\b(?:ama once|once (?:sen |siz )?(?:anlat|soyle|cevap)\w*|"
                     r"soruma (?:cevap|don)|konuyu degistirme|hala (?:cevap|yanit)|"
                     r"ilk soruna don|soruyu tekrarla|israr et)\b")
_REJOIN = re.compile(r"\b(?:dedigim gibi|ne diyordum|birak da bitireyim|sozumu bitir\w*|"
                     r"kaldigin yerden|yarim kalan (?:sozu|cumleyi)|sozunu tamamla)\b")
_SEARCH = re.compile(r"\b(?:tereddutle|tereddut (?:ederek|et)|cekine\w*|karar verem\w*|"
                     r"sozu ara|kelimeyi ara|cevabi (?:ara|tart)|dusunerek|kararsiz\w*)\b")
_NO_CUT = re.compile(r"\b(?:araya girme|sozunu bolme|sozunu kesme|cevabini bekle|"
                     r"sozunu kesmeden|sozu bitince|bitirince|bitirmesini bekle)\b")
_IMMEDIATE = re.compile(r"\b(?:dusunmeden|hic bekleme|beklemeden|tereddutsuz|tereddut etme|"
                        r"duraksama|hemen|hizla)\b")


class Reply(NamedTuple):
    kind: str
    start: int  # First line in this exchange, zero based within the supplied lines.


def _ends(line, *suffixes):
    return line["text"].rstrip(' ”»"\t\n').endswith(suffixes)


def _pair(left, right):
    return (all(t.get("speaker") not in (None, "N") and t.get("perspective", "scene") == "scene"
                for t in (left, right)) and left["speaker"] != right["speaker"]
            and (not left.get("character") or left["character"] != right.get("character"))
            and type(left.get("pause_ms")) is int and not radio_turns.protected(left, right))


def entry(left, right):
    """Do not take a reported interruption or a negative direction as a cue to overlap."""
    if not _pair(left, right) or _NO_CUT.search(plain(right.get("direction"))):
        return None
    kind = radio_turns.choose(left, right)
    if kind == "cut_in" and any(t.get("action_frame") == "reported" for t in (left, right)):
        return None
    return kind


def waiting(cue):
    """Honor explicit silence. Thinking aloud may still take a measured beat."""
    return bool(radio_turns.WAIT.search(re.sub(r"\bdusunerek\b", "", cue)) or _NO_CUT.search(cue))


def plan(lines, beats, rows=None):
    """One intent per response. New participants, staging and pauses break the chain."""
    result = [None] * len(lines)
    chain = 0
    for i in range(1, len(lines)):
        last, line = lines[i-1], lines[i]
        if not _pair(last, line):
            chain = i
            continue
        if rows is not None:
            a, b = rows[i-1], rows[i]
            if (a["scene"] != b["scene"] or a["name"] == b["name"] or a["mode"] != "scene"
                    or b["mode"] != "scene" or radio_turns.protected(a, b)):
                chain = i
                continue
        own = lines[i-2] if i-chain >= 2 else None
        if own and (own["speaker"], own.get("character")) != (line["speaker"], line.get("character")):
            chain, own = i-1, None
        cue, text = plain(line.get("direction")), plain(line["text"])
        quick = entry(last, line)
        if (quick in ("cut_in", "pickup", "echo") or last["pause_ms"] < 0
                or line.get("emotion") == "neutral" or waiting(cue)):
            continue
        basic = play(last, line, beats[i-1], beats[i])
        if basic in ("absorb", "admit", "steady", "offer", "shock", "decide"):
            continue
        if _SEARCH.search(cue) and not _IMMEDIATE.search(cue) and not basic:
            result[i] = Reply("search", i-1)
            continue
        kind = classify(last, line)
        if radio_turns.WAIT.search(cue) or kind in ("urgent", "reluctant"):
            continue
        if (own and entry(own, last) == "cut_in"
                and (line["text"].lstrip().startswith(("…", "...")) or _REJOIN.search(text+" "+cue))):
            result[i] = Reply("resume", i-2)
        elif (own and result[i-1] and result[i-1].kind == "evade"
              and (_RETURN.search(text+" "+cue) or
                   (_ends(line, "?") and plain(own["text"]) == text))):
            result[i] = Reply("return_question", i-2)
        elif ("?" in last["text"] and (_DEFER.search(text) or _DODGE.search(cue))
              and line.get("action_frame") != "reported"):
            result[i] = Reply("evade", i-1)
        elif own and _ends(own, "?") and not _ends(last, "?") and _ends(line, "?"):
            if basic == "check" and len(text.split()) <= 6:
                result[i] = Reply("probe", i-2)
            elif (not basic and text.startswith(("peki ", "o halde ", "simdi gelelim "))
                  and not _IMMEDIATE.search(cue)):
                result[i] = Reply("pivot", i-2)
        elif own and basic == "insist" and result[i-1] and result[i-1].kind == "probe":
            result[i] = Reply("confirm", i-2)
        elif (own and not basic and not quick and kind in ("certain", "answer", "reply")
              and all(0 <= t["pause_ms"] <= 220 for t in (own, last))
              and all(len(t["text"].split()) <= 5 and not _ends(t, "…", "...", "—", "–")
                      for t in (own, last, line))
              and all(not b or b["emotion"] not in ("fear", "sorrow", "doubt", "shame")
                      for b in beats[i-2:i+1])
              and re.search(r"\b(?:atis|atisarak|laf yetistir|hazircevap|hizlica|hemen|hizli|hizlan|"
                            r"ritmi koru|saka yollu|takil)\b", cue)):
            result[i] = Reply("rally", i-2)
    return result


def direct(lines, source, beats):
    """Preserve word order and gaps for deliberate waits, even across different TTS takes."""
    replies = plan(source, beats)
    choices = [None] + [entry(a, b) for a, b in zip(source, source[1:])]
    for i, reply in enumerate(replies):
        if reply:
            choices[i] = None
    out = radio_turns.prepare(lines, source, choices=choices)
    for i, reply in enumerate(replies):
        if reply:
            out[i]["_response"] = reply.kind
        if out[i].get("_handoff") == "cut_in":
            # Cue the interrupted actor too. Keep every syllable for verification.
            out[i-1]["_interrupted"] = True
    return out
