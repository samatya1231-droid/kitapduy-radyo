"""Give a dramatic turn room only inside a confirmed pause in one actor's recording."""
import re

import numpy as np

import radio_subtext
from radio_drama import turning_point
from radio_exchange import correction
from radio_reaction import plain
from radio_score import SR
from radio_wordmarks import checked_frames

MS = SR//1000
TARGET = {"stillness": 840, "loss": 720, "discovery": 585, "doubt": 640, "clue": 535, "rethink": 365}
LABELS = {"stillness": "Sessizliği dinleme", "loss": "Kaybı hissetme",
          "discovery": "Fark ediş", "doubt": "Soruyu tartma", "clue": "İpucunu değerlendirme",
          "rethink": "Sözünü düzeltmeden önce düşünme"}
_STOP = re.compile(r"\b(?:beklemeden|bir cirpida|soluksuz|hizlan\w*|tereddutsuz|duraksamadan)\b")


def cues(text):
    """The weight predicts a search region only, never a cut location."""
    clauses = re.findall(r"[^.!?…]+[.!?…]*", text)
    if len(clauses) < 2:
        return
    weights = [len(re.findall("[aeiou]", plain(c))) + 2 + c.count(",") for c in clauses]
    total = sum(weights)
    for i, clause in enumerate(clauses):
        turn = turning_point(clause)
        if not turn or turn[0] not in TARGET:
            continue
        kind = turn[0]
        # Let the question form before it is asked. Give a discovery time to land afterwards.
        boundary = i if kind == "doubt" else i+1
        if 0 < boundary < len(clauses):
            yield kind, sum(weights[:boundary]) / total


def _pauses(voice, *, margin=100):
    step = 5*MS
    frames = voice[:len(voice)//step*step].reshape(-1, step)
    # A dry take can have a faint noise floor even between words. Require
    # a continuous quiet interval, then check its centre more strictly.
    quiet = (np.mean(frames**2, axis=1) < 1e-5) & (np.max(abs(frames), axis=1) < .010)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(np.int8))).reshape(-1, 2)
    for a,b in edges:
        if a >= margin and b <= len(frames)-margin and b-a >= 30:
            yield int(a*step), int(b*step)


def clean_break(base, left, right):
    """Both channels must be quiet at the splice, with speech on either side."""
    quiet = base[left:right]
    mid = len(quiet)//2
    return (len(quiet) >= 150*MS and left >= SR//4 and right+SR//4 <= len(base)
            and np.max(abs(quiet)) < .009 and np.max(np.mean(quiet**2, axis=0)) < .0025**2
            and np.max(np.mean(quiet[mid-SR//50:mid+SR//50]**2, axis=0)) < .0025**2
            and np.max(abs(base[left-SR//4:left, 0])) >= .015
            and np.max(abs(base[right:right+SR//4, 0])) >= .015)


def _hidden_break(row, text, base):
    """Choose a recorded break, never a splice computed from the text alone."""
    a, b = row["start_frame"], row["end_frame"]
    cut = row["hesitation_after"]
    words = plain(text).split()
    points = radio_subtext.boundaries(text)
    if not 0 < cut < len(words) or cut not in points or b-a < SR:
        return
    spans = list(_pauses(base[a:b, 0], margin=55))
    if row.get("_word_frames") is not None:
        marks = checked_frames(row["_word_frames"], len(words), b-a)
        if not marks:
            return
        start, stop = marks[cut-1][1], marks[cut][0]
        matches = [(lo, hi) for lo, hi in spans if start <= (lo+hi)//2 <= stop]
        if len(matches) != 1:
            return
        lo, hi = matches[0]
        # Never extend an already played hesitation because the transcript
        # assigned part of it to the words either side.
        if hi-lo >= 300*MS or lo < start-20*MS or hi > stop+20*MS:
            return
        lo, hi = max(start, lo), min(stop, hi)
    else:
        if row.get("boundary") not in ("tek", "ayrı") or len(spans) != len(points):
            return
        # Compare speech time only. The first pause may itself be several
        # hundred milliseconds long and mustn't skew a later boundary.
        weights = [max(1, len(re.findall("[aeiou]", word))) for word in words]
        spoken = b-a-sum(r-l for l, r in spans)
        elapsed = 0
        for j, (point, (l, r)) in enumerate(zip(points, spans, strict=True), 1):
            guess = spoken*(sum(weights[:point])+j)/(sum(weights)+len(points)+1)
            if abs(l-elapsed-guess) > min(460*MS, .16*spoken):
                return
            elapsed += r-l
        lo, hi = spans[points.index(cut)]
    if clean_break(base, a+lo, a+hi):
        return a+lo, a+hi


def hesitations(rows, lines, base, gaps):
    last = -6*SR
    for row, line in zip(rows, lines, strict=True):
        if (not row.get("hesitation_after") or row["mode"] != "scene"
                or row.get("action_frame") == "reported" or row.get("space") == "telephone"
                or any(row.get(key) for key in ("_overlap", "_intentional", "impulse", "physical_beat",
                                               "handoff", "response", "perception", "projection", "_sound_beat"))
                or any(row.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
                or any(g.line == row["line"] for g in gaps)):
            continue
        span = _hidden_break(row, line["text"], base)
        if not span:
            continue
        left, right = span
        if left-last < 6*SR or any(left < g.right and right > g.left for g in gaps):
            continue
        if right-left >= 300*MS:
            continue
        manner = row.get("subtext_manner")
        budget = radio_subtext.performance(row["subtext"], manner).wait_ms
        ceiling = {"tutuk": 395, "kontrollü": 325, "keskin": 305, "telaşlı": 320}.get(manner, 345)
        extra = min(budget*MS, ceiling*MS-(right-left))
        if extra >= 50*MS:
            yield row["line"], left, right, extra
            last = right


def planned(rows, lines, voice, *, corrections=False):
    last = -12*SR
    for row, line in zip(rows, lines, strict=True):
        a, b = row["start_frame"], row["end_frame"]
        repair = (corrections and row["mode"] == "scene" and line.get("action_frame") != "reported"
                  and row.get("response") in (None, "repair") and correction(line["text"]))
        if (row["mode"] not in ("scene", "narration") or row.get("boundary") not in ("tek", "ayrı")
                or row.get("_overlap") or row.get("action_frame") == "reported"
                or row.get("during", "none") != "none" or b-a < (1.4 if repair else 3)*SR
                or row.get("music_cue", "none") not in ("none", "cut_to_silence")
                or row.get("handoff") or (row.get("response") and not repair) or row.get("_intentional")
                or _STOP.search(plain(line.get("direction")))):
            continue
        if repair:
            # Estimate the position, then require a unique physical break in the actor's own take.
            weights = [1+len(re.findall("[aeiou]", part)) for part in repair]
            candidates = [("rethink", weights[0]/sum(weights))]
        else:
            candidates = list(cues(line["text"]))
        if not candidates:
            continue
        slots = list(_pauses(voice[a:b], margin=35 if repair else 100))
        if repair and len(slots) != 1:
            continue
        for kind, fraction in candidates:
            guess = fraction*(b-a)
            near = sorted((abs((l+r)/2-guess), l, r) for l,r in slots)
            if (not near or near[0][0] > min(.78*SR, .11*(b-a))
                    or (len(near)>1 and near[1][0]-near[0][0] < .16*SR)):
                continue
            _, l, r = near[0]
            left, right = a+l, a+r
            extra = min(TARGET[kind]*MS - (right-left), 380*MS)
            mid = (left+right)//2
            center = voice[mid-25*MS:mid+25*MS]
            if repair and np.max(abs(voice[left:right])) >= .001:
                continue
            if (extra < 90*MS or left-last < 10*SR
                    or np.max(abs(center)) >= .006 or np.mean(center**2) >= 5e-6):
                continue
            yield row["line"], kind, left, right, extra
            last = right
            break
