"""One quiet breath at a thought boundary in a long Turkish sentence."""

import re
from dataclasses import dataclass

from radio_reaction import plain
from radio_wordmarks import checked_frames, words

STYLE = "tr-phrases-v1"
_SENTENCE = re.compile(r"[^.!?…\n]+")
_BREAK = re.compile(r"[,;]\s+|\s+(?=(?:ama|fakat|çünkü|oysa|ancak|halbuki)\b)", re.IGNORECASE)
_RUSH = re.compile(r"\b(?:soluksuz|nefessiz|hizlan\w*|aceleyle|duraksamadan|ara vermeden|"
                   r"tek (?:bir )?nefeste|bir cirpida|panikle|nefes\w*|soluk\w*|durakla\w*)\b")
_PARTICLES = {"da", "de", "ki", "mi", "mu", "misin", "musun", "ve", "veya", "ile",
              "icin", "kadar", "gibi", "bile", "midir", "mudur"}
_LINKS = {"ama", "fakat", "cunku", "oysa", "ancak", "halbuki"}
_VOWELS = re.compile("[aeiou]")


@dataclass(frozen=True)
class Break:
    cut: int  # Number of words before the boundary in the whole recording.
    cue: str
    length: int
    rank: int


def _allowed(line, mode):
    return (mode in ("scene", "narration") and line.get("action_frame") != "reported"
            and line.get("space") != "telephone" and line.get("pause_ms", 0) >= 0
            and not any(line.get(k) for k in ("hesitation_after", "physical_beat", "sound_reply",
                                             "sound_beat", "pace_turn", "subtext", "projection"))
            and line.get("emotion") not in ("urgency", "fear", "anger")
            and not _RUSH.search(plain(line.get("direction")))
            and not any(c.isdigit() for c in line["text"]))


def choose(line, mode):
    """Prefer a balanced clause over a list, an address, or a short aside."""
    if not _allowed(line, mode):
        return None
    text = line["text"]
    candidates = []
    for sentence in _SENTENCE.finditer(text):
        value = sentence.group()
        tokens = words(value).split()
        total = len(_VOWELS.findall(" ".join(tokens)))
        if total < 30 or len(tokens) < 9:
            continue
        for sep in _BREAK.finditer(value):
            prefix = value[:sep.start()]
            cut = len(words(prefix).split())
            if not 3 <= cut <= len(tokens)-3:
                continue
            before, after = tokens[cut-1], tokens[cut]
            if (after in _PARTICLES or before in {"ve", "veya", "bir", "en", "cok", "ile"}
                    or before in _LINKS or len(before) < 3):
                continue
            left = len(_VOWELS.findall(" ".join(tokens[:cut])))
            right = total-left
            if left < 12 or right < 9:
                continue
            # Avoid a breath in the middle of a rapid enumeration.
            if "," in prefix and len(words(prefix.rsplit(",", 1)[-1]).split()) < 3:
                continue
            if after in _LINKS:
                anchor = value[sep.end():].split()[0].strip("“”«»,'")
                cue = f"«{anchor}» öncesi kısa bir nefes payı bırak."
            else:
                anchor = prefix.split()[-1].strip("“”«»,'")
                cue = f"«{anchor}» sonrası kısa bir nefes payı bırak."
            if not anchor.isalpha() or len(anchor) > 19 or words(text).split().count(words(anchor)) != 1:
                continue
            rank = min(left, right) + (5 if after in _LINKS or ";" in sep.group() else 0)
            candidates.append(Break(len(words(text[:sentence.start()]).split())+cut, cue, total, rank))
    return max(candidates, key=lambda p: (p.rank, p.length), default=None)


def direction(line, mode):
    point = choose(line, mode)
    if point:
        return point.cue
    # Without a reliable boundary, leave the choice to the actor.
    if _allowed(line, mode) and any(len(_VOWELS.findall(words(s))) >= 38
                                    for s in _SENTENCE.findall(line["text"])):
        return "Düşünce geçişinde kısa bir nefes payı bırak."
    return ""


def _match(row, text, point, voice):
    # The text planner runs without NumPy or studio packages installed.
    import numpy as np

    from radio_alignment import HOP, _speech
    from radio_pause import MS, _pauses

    pauses = list(_pauses(voice, margin=140))
    if not pauses:
        return
    tokens = words(text).split()
    if row.get("_word_frames") is not None:
        marks = checked_frames(row["_word_frames"], len(tokens), len(voice))
        if not marks:
            return
        start, stop = marks[point.cut-1][1], marks[point.cut][0]
        if stop-start >= 350*MS:
            return
        matches = [(a, b) for a, b in pauses if start <= a and b <= stop]
    else:
        # A predicted word location may only select a real, unique quiet span.
        # Without word times, require an isolated take and a unique nearby clause.
        if row.get("boundary") not in ("tek", "ayrı"):
            return
        active = _speech(voice)
        if active is None or len(active) < 200:
            return
        weights = [max(1, len(_VOWELS.findall(t))) for t in tokens]
        boundaries = {len(words(text[:m.start()]).split()) for m in re.finditer(r"[,;.!?…]\s+", text)}
        expected = {cut: len(active)*sum(weights[:cut])/sum(weights)
                    for cut in boundaries | {point.cut}}
        # Positions are 10 ms speech frames. Ignore long silent gaps in the estimate.
        tolerance = min(48, len(active)*.08)
        matches = []
        for left, right in pauses:
            at = np.searchsorted(active, left//HOP)
            near = [cut for cut, guess in expected.items() if abs(at-guess) <= tolerance]
            if near == [point.cut]:
                matches.append((left, right))
    if len(matches) == 1:
        return matches[0]


def plan(rows, lines, base, gaps):
    """Never cut speech, add a breath sample, or stack a second dramatic pause."""
    from radio_pause import MS, clean_break
    from radio_score import SR

    last = -10*SR
    for row, line in zip(rows, lines, strict=True):
        a, b = row["start_frame"], row["end_frame"]
        if (b-a < 3*SR or row.get("space") == "telephone" or row.get("action_frame") == "reported"
                or any(row.get(k) for k in ("_overlap", "_intentional", "_keep_air", "physical_beat", "sentence_rhythm",
                                             "response", "impulse", "handoff", "listening", "hesitation_after",
                                             "_sound_beat", "reaction", "projection", "subtext"))
                or any(row.get(k, "none") != "none" for k in ("during", "music_cue"))
                or (row.get("acting") or {}).get("emotion") in ("fear", "urgency", "anger")
                or any(a < g.right and b > g.left for g in gaps)):
            continue
        point = choose(line, row["mode"])
        if not point:
            continue
        span = _match(row, line["text"], point, base[a:b, 0])
        if not span:
            continue
        left, right = a+span[0], a+span[1]
        if left-last < 10*SR or right-left >= 300*MS or not clean_break(base, left, right):
            continue
        target = 320 if row["mode"] == "narration" else 280
        extra = min(105*MS, (target + min(35, point.length-30))*MS - (right-left))
        if extra >= 45*MS:
            yield row["line"], left, right, extra
            last = right
