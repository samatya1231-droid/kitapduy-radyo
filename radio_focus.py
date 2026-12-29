"""Choose one contrastive word for a spoken reply. Never edit the dialogue itself."""

import re
import unicodedata

import radio_address
import radio_emotion
import radio_habits
import radio_sentence
import radio_turns
from radio_profiles import name_key
from radio_reaction import RESPONSES, plain
from radio_wordmarks import SR, words

STYLE = "word-focus-v1"
LABELS = {"subject": "Kim", "object": "Kimi", "time": "Ne zaman", "place": "Nerede",
          "choice": "Soruda öne çıkan söz", "contrast": "Düzeltme", "script": "Senaryodaki vurgu"}

_TOKEN = re.compile(r"[^\W_]+")
_WORD = re.compile(r"[a-zçğıöşüâîû]{2,30}")
_SKIP = {"ve", "ya", "de", "da", "ki", "mi", "mı", "mu", "mü", "bir", "bu", "şu", "o", "işte",
         "ama", "ise", "veya", "çünkü", "değil", "hayır", "evet"}
_GROUPS = {
    "subject": {"ben", "sen", "biz", "siz"},
    "object": {"beni", "seni", "onu", "bizi", "sizi", "onları"},
    "time": {"dün", "bugün", "yarın", "şimdi", "sabah", "akşam", "gece", "öğlen", "öğleyin"},
    "place": {"burada", "şurada", "orada", "evde", "okulda", "dışarıda", "içeride"},
}
_PARTICLES = {"mı", "mi", "mu", "mü"}
_SWITCH = {"beni": "seni", "seni": "beni", "ben": "sen", "sen": "ben",
           "bizi": "sizi", "sizi": "bizi", "biz": "siz", "siz": "biz"}
_QUESTION = {"kim": "subject", "kimi": "object", "nerede": "place"}
_OTHER = {"neden", "niye", "nasıl", "kimden", "kime", "hangi", "nereden", "nereye", "kaç", "ne"}
_EXPLICIT = re.compile(r"\b(?:vurgu\w*|one cikar\w*|bastir\w*|altini ciz\w*|ustune bas\w*|"
                       r"duz oku|tekduze\w*|fisild\w*|bagir\w*|haykir\w*|alay\w*|taklit\w*)\b")
_ENDING = re.compile(r"([dt][ıiuü])(?:m|n|k|n[ıiuü]z)?$")


def _tokens(text):
    return _TOKEN.findall(unicodedata.normalize("NFC", text))


def _mark(tokens, word, kind):
    if not isinstance(word, str) or kind not in LABELS or len(word) > 30:
        return
    key = name_key(word)
    if not _WORD.fullmatch(key) or key in _SKIP:
        return
    matches = [i for i, token in enumerate(tokens) if name_key(token) == key]
    if len(matches) == 1:
        index = matches[0]
        return {"word": tokens[index], "index": index, "kind": kind}


def _question(question, reply):
    """Only infer a target in a simple matching clause, preserving Turkish negatives."""
    if not question.endswith("?") or re.search(r"[.?!…,:;]", question[:-1]):
        return None
    query = _tokens(name_key(question))
    answer = [name_key(w) for w in reply]
    if not query:
        return None
    # görmedi / görmedin / görmedim share a stem. gördün and görmedim do not.
    if _ENDING.sub(r"\1", query[-1]) != _ENDING.sub(r"\1", answer[-1]):
        return None
    clues = []
    for i, token in enumerate(query):
        if token in _QUESTION:
            clues.append((_QUESTION[token], None))
        elif query[i:i+2] == ["ne", "zaman"]:
            clues.append(("time", None))
        elif token in _PARTICLES and i and i < len(query)-1:
            item = query[i-1]
            clues.append(("choice", _SWITCH.get(item, item)))
        elif token in _OTHER:
            return None
    if len(clues) != 1:
        return None
    kind, item = clues[0]
    if item:
        return _mark(reply, item, kind)
    hits = [w for w in answer[:-1] if w in _GROUPS[kind]]
    if len(hits) == 1:
        return _mark(reply, hits[0], kind)


def _choose(text, question, hint):
    tokens = _tokens(text)
    if (not 2 <= len(tokens) <= 24 or len(tokens) != len(words(text).split())
            or re.search(r"[0-9_’'—…]|[.!?]\s+\S", text) or text.endswith(("?", "..."))):
        return
    # An explicit correction within the answer overrides the previous question.
    keys = [name_key(t) for t in tokens]
    if keys.count("değil") == 1:
        i = keys.index("değil")
        if 0 < i < len(keys)-1 and any({keys[i-1], keys[i+1]} <= g for g in _GROUPS.values()):
            return _mark(tokens, keys[i+1], "contrast")
    if question and (match := _question(question, tokens)):
        return match
    return _mark(tokens, hint, "script")


def _partner(script, members, before, answer):
    if (not before or before.get("speaker") not in members or before.get("speaker") == answer.get("speaker")
            or before.get("perspective", "scene") != "scene"
            or before.get("action_frame") == "reported" or before.get("space") == "telephone"
            or before.get("pause_ms", 0) < 0 or radio_turns.protected(before, answer)
            or radio_address._QUOTED.search(before["text"])
            or radio_address._REPORT.search(plain(before["text"]))):
        return None
    cast = script.get("cast") or {}
    if (radio_address.listener(before, cast, members) == answer["speaker"]
            and radio_address.listener(answer, cast, members) == before["speaker"]):
        return before["text"].strip()


def _eligible(script, before, line, turn, beat):
    if (line.get("speaker") in (None, "N") or line.get("perspective", "scene") != "scene"
            or line.get("space") == "telephone" or line.get("action_frame") == "reported"
            or line.get("emotion") or beat or line.get("pause_ms", 0) < 0
            or (before and before.get("pause_ms", 0) < 0)
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_entrance", "_response", "_handoff",
                                          "_expressive", "_identity_protected"))
            or any(line.get(k) for k in ("trust", "listening", "pace_turn", "insight", "turn_return",
                                          "undertone", "perception", "physical_beat", "sound_reply", "subtext"))
            or radio_habits.in_disguise(script, before, line)
            or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))):
        return False
    cue = plain(radio_emotion._parts(line, script)[1])
    return not (_EXPLICIT.search(cue) or radio_turns.CUT.search(cue) or radio_turns.FAST.search(cue)
                or radio_turns.WAIT.search(cue) or radio_emotion.MASK.search(cue))


def direct(script, scene, turns, beats, members):
    """Apply once, after the actor, diction and dramatic needs have reserved their space."""
    if script.get("focus_style") != STYLE or scene.get("space") == "telephone":
        return turns
    originals = scene["lines"]
    result = []
    for i, (line, turn, beat) in enumerate(zip(originals, turns, beats, strict=True)):
        before = originals[i-1] if i else None
        current = dict(turn)
        result.append(current)
        if turn.get("_sentence"):
            continue  # A persuasive reading already carries its single verified focus.
        current.pop("word_focus", None)
        if not _eligible(script, before, line, turn, beat):
            continue
        # Use explicit stage notes here. "Dün" can flag a past action for foley
        # even when the answer is addressed to someone here and now.
        if script.get("focus_locked"):
            mark = saved(line)
        else:
            question = _partner(script, members, before, line)
            # A rejected persuasion cue must not reappear on the wrong
            # clause as an ordinary writer-suggested emphasis.
            persuasive = script.get("sentence_style") == radio_sentence.STYLE and line.get("phrase_intent") == "persuade"
            mark = _choose(line["text"].strip(), question, None if persuasive else line.get("focus_word"))
        if not mark:
            continue
        direction = turn["direction"]
        cue = f'“{mark["word"]}” sözcüğünü hafifçe vurgula.'
        if len(direction+" "+cue) > 250:
            # Only trade a generic reply instruction for a more precise acting note.
            for kind in ("reply", "answer", "certain"):
                direction = direction.removesuffix(" "+RESPONSES[kind][1])
        if len(direction+" "+cue) <= 250:
            current.update(direction=direction+" "+cue, word_focus=mark)
    return result


def saved(line):
    mark = line.get("word_focus")
    if not isinstance(mark, dict) or not isinstance(mark.get("kind"), str):
        return None
    checked = _mark(_tokens(line["text"]), mark.get("word"), mark["kind"])
    return checked if checked == mark else None


def freeze(script, scenes):
    """Keep only decisions that reached a real take, including explicit omissions."""
    if script.get("focus_style") != STYLE or script.get("focus_locked"):
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("focus_word", None)
            line.pop("word_focus", None)
            if turn.get("word_focus"):
                line["word_focus"] = dict(turn["word_focus"])
    script["focus_locked"] = True


def timeline(script, rows, lines, offset_ms):
    """Export the plan and, only on a verified word clock, a position on the final mix."""
    if script.get("focus_style") != STYLE or not script.get("focus_locked"):
        return
    for row, line in zip(rows, lines, strict=True):
        mark = saved(line)
        if not mark:
            continue
        row["word_focus"] = mark
        clock = row.get("_clock")
        tokens = words(line["text"]).split()
        if (row.get("_overlap") or not clock or len(clock) != len(tokens)
                or len(tokens) != len(_tokens(line["text"]))):
            continue
        _, _, a, b, source = clock[mark["index"]]
        if source == "word" and row["start_frame"] <= a < b <= row["end_frame"]:
            mark.update(radio_start_ms=offset_ms+round(a*1000/SR), radio_end_ms=offset_ms+round(b*1000/SR))
