"""Give a dramatic turn room only inside a confirmed pause in one actor's recording."""
import re

import numpy as np

from radio_drama import turning_point
from radio_exchange import correction
from radio_reaction import plain
from radio_score import SR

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
