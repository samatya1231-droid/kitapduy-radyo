"""Choose a hand-off from the two adjacent performances, before take grouping."""

import re

from radio_reaction import classify, plain

# These are minimum quiet intervals for a joint recording, not crossfades.
GAPS = {"cut_in": 80, "pickup": 85, "echo": 155, "quick_answer": 135, "press": 195}
LABELS = {"cut_in": "Araya giriş", "pickup": "Anlık tepki", "echo": "Son söze tepki",
          "quick_answer": "Hazır cevap", "press": "Takip sorusu"}
NOTES = {
    "cut_in": "Karşındakinin sözü bitmek üzere. İlk sözü kararlı söyle, sonra ona alan bırak.",
    "pickup": "Son heceyi duyar duymaz söze gir. İlk vurgudan sonra nefesini toparla.",
    "echo": "Duyduğun son sözü kendi sorunda öne çıkar. Şaşkınlığını son heceye sakla.",
    "quick_answer": "Cevabı biliyorsun. İlk sözü hemen ver, devamındaki ayrıntıyı tane tane söyle.",
    "press": "Son ayrıntıyı yakalayıp sorunu hemen daralt. Sorunun sonunda cevabı bekle.",
}
WAIT = re.compile(r"\b(?:acele etme|sozunu kesme|lafini kesme|bitirmesini bekle|"
                  r"sozunu bitir|uzun (?:bir )?(?:es|durak\w*)|sessizce bekle|soluklan|"
                  r"nefes al|bekledikten sonra|once bekle|dusunerek|durakla\w*)\b")
CUT = re.compile(r"\b(?:sozunu kes|lafini kes|sozunu keserek|araya gir|sozunu bitirmeden)\b")
FAST = re.compile(r"\b(?:keskin|atarcasina|hizlan\w*|hizla|hemen|aceleyle|beklemeden|"
                  r"panikle|bir cirpida|birden|itiraz et|kesin|tereddutsuz)\b")
PARTICLES = {"mi", "mu", "misin", "musun", "misiniz", "musunuz", "da", "de", "ki", "ya", "peki"}
NUMBER = re.compile(r"(?:sifir|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|otuz|kirk|elli|"
                    r"altmis|yetmis|seksen|doksan|yuz|bin|milyon|milyar)(?:de|da|te|ta|di|du|ti|tu)?")
NEGATIVE = re.compile(r"(?:degil\w*|yok\w*|hayir|asla|\w+m[ae](?:d[iu]|z|mis|mus|yacak|yecek)\w*|"
                      r"\w+m[iu]yor\w*)")


def echo(previous, answer):
    """Match the last stressed word in a short echo, retaining Turkish negation."""
    head = re.split(r"[.!?…]", answer.strip(), maxsplit=1)[0]
    if not re.match(r"\s*[?!]", answer.strip()[len(head):]):
        return False
    first = plain(head).split()
    last = [w for w in plain(previous).split() if w not in PARTICLES]
    if not last or len(first) > 5 or len(last[-1]) < 3:
        return False
    word = last[-1]
    for candidate in first:
        if candidate == word:
            return True
        # düştüm / düştün, düşmedim / düşmedin. Change only person.
        if (len(word) >= 5 and len(candidate) == len(word)
                and word[:-1] == candidate[:-1] and {word[-1], candidate[-1]} == {"m", "n"}
                and word[-3:-1] in {"di", "du", "ti", "tu"}):
            return True
    return False


def protected(before, reply):
    return (before.get("pause_ms", 0) > 400 or before.get("after", "none") != "none"
            or reply.get("before", "none") != "none"
            or any(t.get("during", "none") != "none" or t.get("music_cue", "none") != "none"
                   for t in (before, reply)))


def clear_ending(text):
    """Protect names, numbers, negations and unfinished questions at a handoff."""
    word = re.findall(r"[^\W\d_]+", text)
    ending = [w for w in plain(text).split() if w not in PARTICLES][-2:]
    return (len(word) > 1 and not any(w[0].isupper() for w in word[1:][-2:])
            and not re.search(r"\d", text[-12:])
            and not any(NEGATIVE.fullmatch(w) or NUMBER.fullmatch(w) for w in ending)
            and not text.endswith(("?", "...", "…")))


def choose(before, reply):
    """Ordinary responses and protected pauses stay with the existing rhythm pass."""
    if any(t.get("perspective", "scene") != "scene" or t.get("speaker") in (None, "N")
           for t in (before, reply)):
        return None
    pause = before.get("pause_ms")
    if before["speaker"] == reply["speaker"] or type(pause) is not int:
        return None
    cue = plain(reply.get("direction"))
    if WAIT.search(cue) or reply.get("emotion") in ("doubt", "shame", "sorrow"):
        return None
    kind = classify(before, reply)
    if kind in ("hesitant", "reluctant") and "tereddutsuz" not in cue:
        return None
    if "tereddutsuz" in cue:
        kind = classify(before, dict(reply, direction=cue.replace("tereddutsuz", "")))
    text = before["text"].rstrip(' ”»"\t\n')
    answer = reply["text"].strip()
    if echo(text, answer):
        return "echo"
    if protected(before, reply):
        return None
    # Silence or an ellipsis alone is not permission to bury a word.
    broken = text.endswith(("—", "–"))
    explicit = CUT.search(cue)
    urgent = kind == "urgent" and "!" in answer[:20]
    if broken or explicit or (pause < 0 and (urgent or "itiraz" in cue)):
        if clear_ending(text):
            return "cut_in"
        return "pickup"
    if urgent and FAST.search(cue):
        return "pickup"
    if kind == "certain" and FAST.search(cue):
        return "quick_answer"
    if kind == "follow_up" and pause <= 240 and len(answer.split()) <= 5:
        return "press"
    return None


def prepare(lines, source, *, choices=None):
    """Change only copies for new productions. Never change cached take grouping."""
    out = [dict(line) for line in lines]
    last_cut = -5
    for i in range(1, len(out)):
        previous, current = out[i-1:i+1]
        kind = choose(source[i-1], source[i]) if choices is None else choices[i]
        pause = previous["pause_ms"]
        if kind == "cut_in" and i-last_cut < 5:
            kind = "pickup"
        if kind == "cut_in":
            previous["pause_ms"] = max(-130, pause) if pause < 0 else -110
            last_cut = i
        elif pause < 0:
            # A speaker change alone is not enough for an interruption.
            previous["pause_ms"] = 230 if not kind else GAPS[kind]
        if kind:
            current["_handoff"] = kind
            if kind != "cut_in" and not protected(source[i-1], source[i]):
                previous["pause_ms"] = min(previous["pause_ms"], GAPS[kind])
    if out and out[-1]["pause_ms"] < 0:
        out[-1]["pause_ms"] = 0
    return out
