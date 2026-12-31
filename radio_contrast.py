"""Preserve the tonal and spatial distinction of a close pair in a dialogue."""

from itertools import groupby

import numpy as np

from radio_score import SR
from radio_timbre import equalize
from radio_voice import difference, valid


def _tilt(profile):
    # Ratio of the presence bands to the lower mids, independent of level.
    _, low, body, mid, high, _ = profile["color"]
    return (mid + high - low - body) / 2


def _eligible(row):
    mark = row.get("motion") or {}
    if mark.get("fixed_mark") or mark.get("head_from"):
        return False
    return (row.get("mode") == "scene" and row.get("_seat")
            and row.get("space") not in ("none", "telephone")
            and row.get("boundary") in ("tek", "ayrı", "tahmini")
            and not any(row.get(k) for k in ("_overlap", "_intentional", "_projected",
                                             "physical_beat", "_directed_motion", "_attention"))
            and (row.get("motion") or {}).get("kind") in (None, "still", "turn_away", "bend"))


def _quiet_cut(stereo, row):
    # A guessed split is only usable between turns, never inside a word.
    if row["boundary"] != "tahmini":
        return True
    for at in row["start_frame"], row["end_frame"]:
        edge = stereo[max(0, at-SR//50):at+SR//50]
        if not len(edge) or np.mean(edge**2) > 10**(-42/10):
            return False
    return True


def plan(stereo, rows, refs):
    """Use independent references only. Never derive a role's colour from its partner."""
    for _, group in groupby(rows, key=lambda r: r.get("scene")):
        group = list(group)
        names = {r["name"] for r in group if r["mode"] == "scene"}
        if len(names) != 2:
            continue
        a, b = sorted(names)
        ref = {name: refs.get((name, "scene")) for name in names}
        if not all(valid(p) for p in ref.values()):
            continue
        pitch, colour = difference(ref[a], ref[b])
        if abs(pitch) > 4.5 or colour > 3.5:
            continue
        contrast = _tilt(ref[a]) - _tilt(ref[b])
        for index, row in enumerate(group):
            if not _eligible(row) or not _quiet_cut(stereo, row):
                continue
            near = group[max(0, index-1):index] + group[index+1:index+2]
            if not any(_eligible(r) and _quiet_cut(stereo, r) and r["name"] != row["name"]
                       and r.get("space") == row.get("space") and r["_seat"] * row["_seat"] < 0
                       and 0 <= max(r["start_frame"], row["start_frame"])
                       - min(r["end_frame"], row["end_frame"]) <= 1.5*SR for r in near):
                continue
            # Keep each person's side, including when alternating joint and solo takes.
            target = .32 if row["_seat"] > 0 else -.32
            db = 0.
            if abs(contrast) >= 1.25:
                sign = np.sign(contrast) if row["name"] == a else -np.sign(contrast)
                db = float(sign * min(1.65, .45 * abs(contrast)))
            row["dialogue_contrast"] = {"pan": target, "tilt_db": round(db, 2)}


def shape(w, row):
    """Subtle broad tilt at matched energy. Keep pitch, timing and sibilants intact."""
    amount = row["dialogue_contrast"]["tilt_db"]
    if not amount or len(w) < SR//4 or not np.any(w):
        return w
    trial = equalize(w, w, amount*np.array([-.34, -1., -.65, .62, 1., .18]))
    if not np.isfinite(trial).all() or np.max(abs(trial)) > max(.98, np.max(abs(w))):
        row["dialogue_contrast"]["tilt_db"] = 0.
        return w
    return trial
