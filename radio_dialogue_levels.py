"""Match speakers inside a shared dry take without changing delivery or cue times."""
from collections import defaultdict
from itertools import groupby, pairwise
from statistics import median

import numpy as np

import radio_identity
import radio_rhythm
from radio_reply_mix import forced
from radio_score import SR

MS = SR // 1000


def _level(stereo):
    """Active speech energy in dBFS. Exclude pauses and very short/noisy replies."""
    n = 10 * MS
    mono = stereo[:len(stereo)//n*n].mean(axis=1).reshape(-1, n)
    if len(mono) < 35 or not np.isfinite(mono).all():
        return None
    power = (mono**2).mean(axis=1)
    active = power[power >= max(1e-5, float(power.max()) * .01)]
    if len(active) < 35:
        return None
    db = float(10 * np.log10(active.mean()))
    return db if db >= -35 else None


def _safe(row, line):
    if (row["mode"] != "scene" or row.get("_overlap") or row.get("_projected")
            or row.get("_intentional") or row.get("ambient_voice") or row.get("voice_intent")
            or row.get("physical_beat") or row.get("space") in ("telephone", "none")
            or row.get("reply_alignment") == "uncertain" or line.get("pause_ms", 0) < 0
            or row.get("response") in ("retort", "defend", "urgent", "rally", "insist")
            or (row.get("acting") or {}).get("stage") in ("rise", "peak", "held", "release")
            or radio_identity.protected(line) or forced(line)):
        return False
    return not any((item.get("projection") or {}).get("kind") in
                   ("room", "far", "away", "call", "approach") for item in (row, line))


def _safe_edges(stereo, group):
    # Estimated turns need an independent dialogue alignment AND bilateral
    # silence. Even a word timestamp cannot authorize a cut through speech.
    allowed = [True] * len(group)
    for i, (left, right) in enumerate(pairwise(group)):
        a, b = left["end_frame"], right["start_frame"]
        mid = (a + b) // 2
        pause = radio_rhythm.shared_quiet(stereo, left, right, mid, match_edges=True,
                                         aligned=bool(right.get("_dialogue_pause"))) if a <= b else None
        if not pause or pause[0] > a - 20*MS or pause[1] < b + 20*MS:
            allowed[i] = allowed[i+1] = False
    return allowed


def apply(stereo, rows, lines):
    """The earlier take-wide pass handles solo recordings. Only match residual dialogue here."""
    changes = []
    measured = 0
    for _, turns in groupby(rows, key=lambda r: r["group"]):
        group = list(turns)
        if len(group) < 2 or len({(r["scene"], r.get("space")) for r in group}) != 1:
            continue
        levels = []
        for row, ok in zip(group, _safe_edges(stereo, group), strict=True):
            if ok and _safe(row, lines[row["line"] - 1]):
                chunk = stereo[row["start_frame"]:row["end_frame"]]
                db = _level(chunk)
                if db is not None:
                    levels.append((row, db))
        by_role = defaultdict(list)
        for row, db in levels:
            by_role[row["name"]].append(db)
        if len(by_role) < 2:
            continue
        measured += len(levels)
        center = median(median(values) for values in by_role.values())
        for row, db in levels:
            delta = center - db
            if abs(delta) < .85 or abs(delta) > 10:
                continue
            x = stereo[row["start_frame"]:row["end_frame"]]
            room = max(0., float(20 * np.log10(.94 / max(.001, float(np.abs(x).max())))))
            limit = .8 if row["words"] < 2 else 1.8
            gain = round(min(room, float(np.clip(.72*delta, -limit, limit))), 2)
            if abs(gain) < .15:
                continue
            # Use the same envelope in both channels, leaving the original
            # silence at the edit point, with no syllable-level compression.
            factor = 10 ** (gain / 20)
            fade = np.linspace(1., factor, 20*MS, dtype=np.float32)[:, None]
            x[:len(fade)] *= fade
            x[len(fade):-len(fade)] *= factor
            x[-len(fade):] *= fade[::-1]
            changes.append(dict(line=row["line"], before_db=round(db, 2), gain_db=gain))
    return dict(measured=measured, adjusted=len(changes), changes=changes)
