"""Direct the actor's breath and leave space only at a safe Turkish clause boundary."""

import re
from dataclasses import dataclass

from radio_reaction import plain
from radio_wordmarks import checked_frames, words

STYLE = "tr-phrases-v1"
DYNAMIC = "tr-phrases-v2"
STYLES = (STYLE, DYNAMIC)
LABELS = {"excited": "Heyecanla sıklaşan soluk", "urgent": "Telaşla kısalan soluk",
          "release": "Rahatlarken gevşeyen soluk"}
_FIXED = re.compile(r"\b(?:solug\w*|kesik kesik|kisa es|ic cek\w*|tek solukta|ara verme\w*)\b")
# Folded Turkish -dığımda, -diğinde, -tığımızda, -duğunuzda. Avoid a bare -da/-de.
_WHEN = re.compile(r"[a-z]{2,}[dt][iu]g[iu](?:m|n|m[iu]z|n[iu]z)d[ae]$")
_RELEASE = re.compile(r"\b(?:rahatla|rahatlayarak|rahatlayip|gerilimi birak|icine su serpilsin)\b")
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
    inferred: bool = False


def _protected(line):
    import radio_sentence
    import radio_turns

    cue = plain(line.get("direction"))
    return (any(p.search(cue) for p in (_RUSH, _FIXED, radio_sentence._FIXED,
                                         radio_turns.WAIT, radio_turns.CUT, radio_turns.FAST))
            or any(line.get(k) for k in ("emotion_arc", "emotion_hold", "undertone", "rethink",
                                         "notices", "perception", "listening", "reply_intent", "hurt",
                                         "affection", "insight", "trust", "turn_return")))


def reading(original, turn, beat, local, *, excited=False):
    """Read the current actor's explicit intention, never words describing somebody else."""
    import radio_address

    beat = beat or {}
    text = original["text"]
    normalized = words(text)
    if (original.get("speaker") == "N" or original.get("perspective", "scene") != "scene"
            or original.get("action_frame", "present") != "present" or original.get("space") == "telephone"
            or original.get("pause_ms", 0) < 0 or original.get("emotion") == "neutral"
            or _protected(original) or any(original.get(k) for k in (
                "subtext", "physical_beat", "projection", "pace_turn", "hesitation_after", "sound_beat", "sound_reply"))
            or any(turn.get(k) for k in ("_interrupted", "_wait", "_entrance", "_response", "_handoff",
                                         "_yield_floor", "_finish_sentence", "_offer_sentence", "_ambient"))
            or (beat and beat.get("source") not in ("script", "direction"))
            or any(beat.get(k) for k in ("unresolved", "emotional_memory", "scene_feeling", "lingering"))
            or radio_address._REPORT.search(plain(text)) or radio_address._QUOTED.search(text)
            or len(normalized.split()) < 4 or len(_VOWELS.findall(normalized)) < 10):
        return
    stage = beat.get("stage")
    if stage == "release":
        if original.get("emotion") == "relief" or _RELEASE.search(plain(local)):
            return "release", "İlk sözde gerilim kalsın. İç çekmeden soluğunu gevşet, kendi hızına dön."
        return
    if beat and (stage not in ("begin", "rise") or beat.get("from_emotion")):
        return
    if excited:
        return "excited", "Soluğun hafifçe sıklaşsın."
    if original.get("phrase_intent") not in (None, "excited"):
        return
    if beat.get("emotion") == "urgency":
        return "urgent", "Telaşla solukların biraz kısalsın. Kelimeleri sıkıştırma, son heceyi tamamla."
    if (original.get("phrase_intent") == "excited" and beat.get("emotion") in (None, "joy")
            and original.get("emotion") in (None, "joy") and not re.search(r'[,;:…—–\d]|[.?!].+\S', text)
            and not (original.get("focus_word") or original.get("word_focus"))):
        return "excited", "Heyecanın arttıkça soluğun hafifçe sıklaşsın. Sözleri net bitir."


def freeze(script, scenes):
    if script.get("breath_style") != DYNAMIC:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("breath_reading", None)
            if turn.get("_breathing") in LABELS:
                line["breath_reading"] = turn["_breathing"]


def mark(script, rows, lines):
    if script.get("breath_style") != DYNAMIC:
        return
    for row, line in zip(rows, lines, strict=True):
        kind = line.get("breath_reading")
        if (isinstance(kind, str) and kind in LABELS and row["mode"] == "scene"
                and not row.get("_overlap") and row.get("space") != "telephone"
                and row.get("reply_alignment") != "uncertain" and row.get("action_frame") != "reported"):
            row["breath_reading"] = kind


def _allowed(line, mode):
    return (mode in ("scene", "narration") and line.get("action_frame") != "reported"
            and line.get("space") != "telephone" and line.get("pause_ms", 0) >= 0
            and not any(line.get(k) for k in ("hesitation_after", "physical_beat", "sound_reply",
                                             "sound_beat", "pace_turn", "subtext", "projection"))
            and line.get("emotion") not in ("urgency", "fear", "anger")
            and not _RUSH.search(plain(line.get("direction")))
            and not any(c.isdigit() for c in line["text"]))


def _temporal(value, tokens, total):
    # Only one plausible hinge in a punctuation-free sentence. Don't split
    # nested clauses, names, lists or a verb and its attached particle.
    raw = value.split()
    if not all(w.isalpha() for w in raw) or len(raw) != len(tokens):
        return
    cuts = [i+1 for i, token in enumerate(tokens) if _WHEN.fullmatch(token)]
    if len(cuts) != 1:
        return
    cut, = cuts
    if not 3 <= cut <= len(tokens)-3 or tokens[cut] in _PARTICLES | _LINKS:
        return
    left = len(_VOWELS.findall(" ".join(tokens[:cut])))
    anchor = raw[cut-1]
    if left >= 12 and total-left >= 9 and len(anchor) <= 19:
        return Break(cut, f"«{anchor}» sonrası kısa bir nefes payı bırak.", total, min(left, total-left), True)


def choose(line, mode, *, natural=False):
    """Prefer a balanced clause over a list, an address, or a short aside."""
    if not _allowed(line, mode) or (natural and _protected(line)):
        return None
    text = line["text"]
    candidates = []
    for sentence in _SENTENCE.finditer(text):
        value = sentence.group()
        tokens = words(value).split()
        total = len(_VOWELS.findall(" ".join(tokens)))
        if total < 30 or len(tokens) < 9:
            continue
        if natural and value.strip() == text.strip().rstrip(".!?") and not _BREAK.search(value):
            if point := _temporal(value, tokens, total):
                candidates.append(point)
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


def direction(line, mode, *, natural=False):
    point = choose(line, mode, natural=natural)
    if point:
        return point.cue
    # Without a reliable boundary, leave the choice to the actor.
    if (_allowed(line, mode) and not (natural and _protected(line))
            and any(len(_VOWELS.findall(words(s))) >= 38 for s in _SENTENCE.findall(line["text"]))):
        return "Düşünce geçişinde kısa bir nefes payı bırak."
    return ""


def quiet_interval(stereo):
    """Veto even short breath noise next to an otherwise silent splice."""
    import numpy as np
    from radio_pause import MS

    step = 10*MS
    frames = stereo[:len(stereo)//step*step].reshape(-1, step, 2)
    return (len(frames) > 0 and np.max(abs(stereo)) < .003
            and np.max(np.mean(frames**2, axis=1)) < 10**(-63/10))


def _match(row, text, point, voice, *, stereo=None):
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
        if stop-start >= 350*MS or (stereo is not None and not quiet_interval(stereo[start:stop])):
            return
        matches = [(a, b) for a, b in pauses if start <= a and b <= stop]
    else:
        # A predicted word location may only select a real, unique quiet span.
        # Without word times, require an isolated take and a unique nearby clause.
        if point.inferred or row.get("boundary") not in ("tek", "ayrı"):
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


def plan(rows, lines, base, gaps, *, natural=False):
    """Never cut speech, add a breath sample, or stack a second dramatic pause."""
    from radio_pause import MS, clean_break
    from radio_score import SR

    last = -10*SR
    for row, line in zip(rows, lines, strict=True):
        a, b = row["start_frame"], row["end_frame"]
        if (b-a < 3*SR or row.get("space") == "telephone" or row.get("action_frame") == "reported"
                or (natural and (line.get("breath_reading") or row.get("reply_alignment") == "uncertain"))
                or any(row.get(k) for k in ("_overlap", "_intentional", "_keep_air", "physical_beat", "sentence_rhythm",
                                             "response", "impulse", "handoff", "listening", "hesitation_after",
                                             "_sound_beat", "reaction", "projection", "subtext"))
                or any(row.get(k, "none") != "none" for k in ("during", "music_cue"))
                or (row.get("acting") or {}).get("emotion") in ("fear", "urgency", "anger")
                or any(a < g.right and b > g.left for g in gaps)):
            continue
        point = choose(line, row["mode"], natural=natural)
        if not point:
            continue
        span = _match(row, line["text"], point, base[a:b, 0], stereo=base[a:b] if natural else None)
        if not span:
            continue
        left, right = a+span[0], a+span[1]
        if (left-last < 10*SR or right-left >= 300*MS or not clean_break(base, left, right)
                or (natural and not quiet_interval(base[left:right]))):
            continue
        target = 320 if row["mode"] == "narration" else 280
        if natural and row["mode"] == "scene" and row.get("breath_habit"):
            from radio_prosody import BREATH_MS
            target = BREATH_MS.get(row["breath_habit"], target)
        extra = min(105*MS, (target + min(35, point.length-30))*MS - (right-left))
        if extra >= 45*MS:
            yield row["line"], left, right, extra
            last = right
