"""Place effects on spoken words. All private frame indices refer to the edited dialogue stem."""
import re

import numpy as np

from radio_score import SR
from radio_wordmarks import checked_frames, words

HOP = SR // 100


def turn_frames(take, lines):
    """Split take-relative timestamps using the approved script, never a guessed speaker order."""
    counts = [len(words(line["text"]).split()) for line in lines]
    frames = checked_frames(take.get("word_frames"), sum(counts), take["end"]-take["start"])
    if not frames:
        return [None]*len(lines)
    result, i = [], 0
    for n in counts:
        result.append(frames[i:i+n])
        i += n
    return result


def _runs(mask):
    edges = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))


def _speech(signal):
    """10 ms speech clock. Bridge stop consonants but exclude breaths and long pauses."""
    n = len(signal)//HOP
    if not 28 <= n <= 6000:
        return None
    frames = signal[:n*HOP].reshape(n,HOP).astype(np.float64)
    rms = np.std(frames, axis=1)
    peak = np.percentile(rms, 95)
    if not np.isfinite(peak) or peak < .004:
        return None
    voiced = rms >= max(.002, peak*.042)
    for a,b in _runs(voiced):
        if b-a < 3:
            voiced[a:b] = False
    for a,b in _runs(~voiced):
        if a and b<n and b-a < 9:
            voiced[a:b] = True
    return np.flatnonzero(voiced)


def speech_weight(token):
    return max(1., .42*len(token) + .65*sum(c in "aeiou" for c in token))


def _estimate(text, tokens, speech):
    """Count pronounced duration, not punctuation or silence. Map clauses monotonically."""
    if len(speech) < max(22, len(tokens)*4) or any(ch.isdigit() for ch in text):
        return None
    weights = [speech_weight(t) for t in tokens]
    expected = np.cumsum([0.] + weights)
    expected *= len(speech)/expected[-1]
    cuts, hard, count = [], [], 0
    for part in re.finditer(r"[^.!?…;,:]+([.!?…;,:]+|$)", text):
        n = len(words(part[0]).split())
        count += n
        if n and count < len(tokens):
            cuts.append(count)
            if any(c in part[1] for c in ".!?…;"):
                hard.append(count)
    # A punctuation mark is only a hint. Do not force every comma to take a pause.
    gaps = np.flatnonzero(np.diff(speech) >= 13)+1
    # Two clauses at different speeds can be closer to the same long pause.
    # Reserve unambiguous full stops before assigning weaker comma breaks.
    major = [int(p) for p in gaps if speech[p]-speech[p-1] >= 23]
    locked = [(0,0), (len(tokens),len(speech))]
    if hard and len(hard) == len(major):
        proposed = [locked[0], *zip(hard, major), locked[-1]]
        if all(.32 <= (v-u)/(expected[j]-expected[i]) <= 2.6
               for (i,u),(j,v) in zip(proposed,proposed[1:])):
            locked = proposed
    anchors = [locked[0]]
    reserved = dict(locked)
    for cut in cuts:
        if cut in reserved:
            anchors.append((cut,reserved[cut]))
            continue
        i, last = anchors[-1]
        j, limit = next((k,p) for k,p in locked if k > cut)
        candidates = [int(p) for p in gaps if p-last >= (cut-i)*4 and
                      limit-p >= (j-cut)*4]
        if not candidates:
            continue
        guess = last+(limit-last)*(expected[cut]-expected[i])/(expected[j]-expected[i])
        pos = min(candidates, key=lambda p: abs(p-guess))
        if abs(pos-guess) <= min(.20*(limit-last), 48+.065*len(speech)):
            anchors.append((cut,pos))
    anchors.append((len(tokens),len(speech)))
    bounds = np.rint(np.interp(expected, [expected[i] for i,_ in anchors],
                               [pos for _,pos in anchors])).astype(int)
    if np.any(np.diff(bounds) < 1):
        return None
    spans = []
    for a,b in zip(bounds,bounds[1:]):
        section = speech[a:b]
        if section[-1]-section[0]+1 > len(section):
            sections = np.split(section, np.flatnonzero(np.diff(section)>1)+1)
            section = max(sections,key=len)
        spans.append((int(section[0])*HOP, (int(section[-1])+1)*HOP))
    return spans


def prepare(rows, lines, voice):
    """Discard untrusted times without losing the audio, including on legacy remixes."""
    for row,line in zip(rows,lines,strict=True):
        frames = row.pop("_word_frames", None)
        if (row.get("_overlap") or row.get("action_frame") == "reported" or row["mode"] == "inner"
                or row.get("space") == "telephone"):
            continue
        a,b = row["start_frame"], row["end_frame"]
        text = line["text"]
        matches = list(re.finditer(r"\S+", words(text)))
        if not matches:
            continue
        speech = _speech(voice[a:b])
        if speech is None or not len(speech):
            continue
        source = "word"
        if (not checked_frames(frames, len(matches), b-a) or
                any(not np.any((speech*HOP >= start-2*HOP) & (speech*HOP < end+2*HOP))
                    for start,end in frames)):
            if row.get("boundary") == "tahmini":
                continue
            source = "speech"
            frames = _estimate(text, [m[0] for m in matches], speech)
        if frames:
            row["_clock"] = [(m.start(), m.end(), a+start, a+end, source)
                             for m,(start,end) in zip(matches,frames,strict=True)]


def register(row, index, at):
    """Remember the supporting word only for a placement we actually use."""
    _, _, start, end, source = row["_clock"][index]
    row.setdefault("_hits", {})[at] = (index+1,start,end,source)
    return at


def action_break(row, char, valleys):
    """Find an internal breath at the verb. Only verified words can support a hit under speech."""
    clock = row["_clock"]
    for index, (left, right, start, end, source) in enumerate(clock[:-1]):
        if not left <= char < right:
            continue
        # Trailing silence on its own is not a reason to move an effect.
        if clock[-1][3] - end < .65 * SR:
            return None
        for u, v in valleys:
            pause = row["start_frame"] + u
            if abs(pause - end) <= .09 * SR and row["start_frame"] + v < clock[-1][3]:
                return index, pause + round(.015 * SR)
        if source == "word":
            return index, start + round(.72 * (end-start))
        return None
    return None


def locate(row, char, *, progress=None, lead_ms=0, tail_ms=110):
    """Translate a normalized character position to an onset on this line's own clock."""
    clock = row.get("_clock")
    if not clock:
        return None
    index = next((i for i,t in enumerate(clock) if t[1] > char), len(clock)-1)
    left,right,start,end,_ = clock[index]
    if progress is None:
        progress = max(0., min(1., (char-left)/(right-left)))
    at = start + round((end-start)*progress) - round(lead_ms*SR/1000)
    at = max(row["start_frame"], min(at, row["end_frame"]-round(tail_ms*SR/1000)))
    # Never pull an effect across a long pause just to fit its entire tail.
    if at < start - round(.22*SR):
        at = start
    return register(row, index, at)


def mark(event, row, frame, lead):
    if frame in row.get("_cue_shifts", {}):
        event["shift_ms"] = row["_cue_shifts"][frame]
    hit = row.get("_hits",{}).get(frame)
    if hit:
        index,start,end,source = hit
        if source == "clause":
            event.update(timing=source, word_index=index)
            return
        event.update(timing=source, word_index=index, word_start_ms=round((start+lead)*1000/SR),
                     word_end_ms=round((end+lead)*1000/SR))
