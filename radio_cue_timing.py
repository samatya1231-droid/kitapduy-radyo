"""Place the audible part of short, inferred contacts in nearby speech gaps."""
import numpy as np

import radio_actions
import radio_foley
import radio_joint
from radio_score import SR

MS = SR // 1000
HOP = 10 * MS


def _fit(stereo, sample, at, lo, hi, radius):
    # Compare the distribution of impact energy, not just the start of a file.
    # The first sound can be fingers on metal, with the landing 200 ms later.
    n = len(sample)//HOP
    lo, hi = max(lo, at-radius), min(hi-len(sample), at+radius)
    if not 6 <= n <= 110 or not 0 <= lo <= at <= hi:
        return at
    energy = np.sum(np.square(sample[:n*HOP].reshape(n, HOP), dtype=np.float64), axis=1)
    if not energy.sum() > 1e-8:
        return at
    energy /= energy.sum()
    before, after = (at-lo)//HOP, (hi-at)//HOP
    start = at-before*HOP
    frames = stereo[start:at+(after+n)*HOP].reshape(-1, HOP, 2)
    busy = np.max(np.mean(frames**2, axis=1), axis=1) > 10**(-45/10)
    if not busy.any() or not busy[before:before+n].any():
        return at
    # Reserve 20 ms either side for unvoiced consonants. Need a continuous
    # quiet pocket, not isolated samples between syllables.
    busy = np.convolve(busy.astype(float), np.ones(5), mode="same") > 0
    cost = np.correlate(busy.astype(float), energy, "valid")
    peak = int(np.argmax(energy))
    best = None
    for i, overlap in enumerate(cost):
        if (i-before)*HOP > 360*MS:
            continue
        if overlap > .45 or overlap > cost[before]-.10:
            continue
        if busy[max(0,i+peak-3):i+peak+4].any():
            continue
        # Do not jump a spoken phrase for a marginal improvement.
        distance = abs(i-before)
        rank = overlap + .13*distance*HOP/radius
        if best is None or rank < best[0]:
            best = rank, start+i*HOP
    return best[1] if best else at


def _locked(row):
    return (row.get("_directed_cues") or row.get("_overlap") or row.get("motion")
            or row.get("_attention") or row.get("_hearing") or row.get("_walk")
            or row.get("reaction") or row.get("_during_frame") is not None
            or row.get("action_frame") == "reported" or row.get("mode") == "inner"
            or row.get("space") == "telephone" or row.get("reply_alignment") == "uncertain"
            or any(row.get(slot, "none") != "none" for slot in ("during","before","after")))


def _pickup_start(rows, i, stereo, start):
    """A hand can reach for an offered object in the shared silence before replying."""
    if not i:
        return start
    prev, row = rows[i-1:i+1]
    if (prev["scene"] != row["scene"] or prev["name"] == row["name"]
            or prev.get("space") != row.get("space") or prev["end_frame"] != start
            or not row.get("_dialogue_pause") or _locked(prev) or prev.get("_actions")
            or row.get("entrance") or prev.get("_intentional")):
        return start
    earliest = max(prev["start_frame"], start-350*MS)
    for _, frame, clip, *_ in prev.get("_details", ()):
        earliest = max(earliest, frame+100*MS+len(clip))
    # Do not borrow time from the previous actor's last word or breath.
    for _, _, _, end, _ in prev.get("_clock", ()):
        earliest = max(earliest, end+40*MS)
    left = start
    while left-HOP >= earliest:
        frame = stereo[left-HOP:left]
        if np.max(abs(frame)) > .010 or np.max(np.mean(frame**2, axis=0)) > 10**(-53/10):
            break
        left -= HOP
    return min(start, left+30*MS)


def place(rows, stereo):
    """Adjust on the retimed dry mix. Preserve word cues, intentional sync and order."""
    count = 0
    for i, row in enumerate(rows):
        if not (row.get("_details") or row.get("_actions")) or _locked(row):
            continue
        if (row.get("boundary") == "tahmini" and not row.get("_clock")
                and not radio_joint.separated(rows, i)):
            continue
        clips = []
        for k, (cue, at, clip, _, _, source) in enumerate(row.get("_details", ())):
            fixed = (cue in radio_foley.BEDS or cue in radio_foley.STEPS or cue == "bump"
                     or source not in ("prop", "local", "groq", "qwen"))
            clips.append((at, "_details", k, clip, fixed))
        for k, (cue, at, _) in enumerate(row.get("_actions", ())):
            fixed = cue in ("volumes", "hurry", "pair", "third")
            clips.append((at, "_actions", k, radio_actions._sample(cue), fixed))
        clips.sort(key=lambda c: c[0])
        floor = row["start_frame"]
        for j, (at, key, k, sample, fixed) in enumerate(clips):
            hit = row.get("_hits", {}).get(at)
            prop = row.get("_props", {}).get(at, {})
            if not fixed and at not in row.get("_cue_shifts", {}) and not (hit and hit[-1] == "word"):
                staged = prop.get("staged")
                radius = (360 if staged else 160)*MS
                if staged and j == 0 and prop["action"] in ("take", "unpack", "show"):
                    floor = _pickup_start(rows, i, stereo, floor)
                    # A longer move is reserved for the shared silence, never
                    # for another clause far into this speaker's answer.
                    if floor < row["start_frame"]:
                        radius = 1100*MS
                stop = row["end_frame"]
                if j+1 < len(clips):
                    stop = min(stop, clips[j+1][0]-100*MS)
                moved = _fit(stereo, sample, at, floor, stop, radius)
                if moved != at:
                    cue, _, *rest = row[key][k]
                    row[key][k] = (cue, moved, *rest)
                    for field in ("_props", "_hits"):
                        if at in row.get(field, {}):
                            row[field][moved] = row[field].pop(at)
                    row.setdefault("_cue_shifts", {})[moved] = round((moved-at)/MS)
                    count += 1
                    at = moved
            floor = max(floor, at+len(sample)+100*MS)
    return count
