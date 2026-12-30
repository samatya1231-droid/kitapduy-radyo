"""Small, reversible-in-source level moves on dry performances. No generated breaths."""

import numpy as np

from radio_reaction import PLAYS
from radio_score import SR

MS = SR // 1000
FRAME = 20 * MS
WINDOW = np.hanning(FRAME)
FREQ = np.fft.rfftfreq(FRAME, 1 / SR)


def runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(np.int8)))
    return [(int(i), int(j)) for i, j in edges.reshape(-1, 2)]


def _diffuse(frames):
    """Broad air rather than a pitched vowel or a high-frequency consonant."""
    spec = abs(np.fft.rfft(frames*WINDOW))**2
    spec /= np.maximum(spec.sum(axis=1, keepdims=True), 1e-12)
    low = spec[:, FREQ < 450].sum(axis=1)
    high = spec[:, FREQ > 4650].sum(axis=1)
    center = spec[:, (FREQ >= 900) & (FREQ < 3600)].sum(axis=1)
    return (spec.max(axis=1) < .22) & (low < .28) & (high < .37) & (center > .24)


def leading_air(stereo, first_word=None):
    """Measure a soft, isolated intake before a reply. Never synthesize or move it."""
    n = min(len(stereo)//FRAME, 85)
    if n < 16:
        return 0
    frames = stereo[:n*FRAME].reshape(n, FRAME, 2)
    db = 10*np.log10(np.mean(frames**2, axis=1)+1e-12)
    ref = np.percentile(db, 85, axis=0)
    if min(ref) < -36:
        return 0
    voiced = np.flatnonzero(np.any(db > ref-11, axis=1))
    if len(voiced) < 5:
        return 0
    stop = min(int(voiced[0]), 40)
    if first_word is not None:
        stop = min(stop, first_word//FRAME)
    if stop < 8:
        return 0
    # Both channels must agree. A breath needs its own quiet margins,
    # especially before the first consonant of the answer.
    floor = np.maximum(ref-34, -62.)
    active = np.any(db[:stop] > floor, axis=1)
    pieces = runs(active)
    if len(pieces) != 1:
        return 0
    a, b = pieces[0]
    if (not 4 <= b-a <= 17 or a < 2 or stop-b < 2 or stop-b > 11
            or np.any(db[a:b] > ref-12) or np.any(db[a:b] < floor)
            or np.any(np.abs(np.diff(db[a:b], axis=0)) > 12)):
        return 0
    if all(np.mean(_diffuse(frames[a:b, :, side])) >= .8 for side in range(2)):
        return (b-a)*FRAME//MS
    return 0


def breaths(frames, level, ref):
    """Only broad, unvoiced air isolated from speech on both sides.

    A quiet vowel can have the same RMS as an inhale. Exclude narrow tones,
    a sibilant's concentrated high band and short stop releases. Leave faint
    breaths alone. In doubt do nothing, especially at a word boundary.
    """
    for i, j in runs(level < ref - 12):
        if not i or j == len(level) or j-i < 10 or j-i > 50:
            continue
        diffuse = _diffuse(frames[i:j])
        # Use the interior only. A fading vowel at one edge of the valley
        # must not become part of the air or set its target volume.
        for u, v in runs(diffuse & (level[i:j] > max(ref-34, -62.))):
            if not 7 <= v-u <= 23 or u < 2 or v > j-i-2:
                continue
            a, b = i+u, i+v
            peak = float(np.percentile(level[a:b], 85))
            if (peak <= ref-23 or max(level[a-1], level[b]) > peak-6
                    or np.max(np.abs(np.diff(level[a:b]))) > 13):
                continue
            yield a, b, max(-3., ref-23-peak)


def ride(data, db, attack, release):
    """Smooth dB envelope, at unity on the first and final samples."""
    t = np.arange(len(data))
    weight = np.clip(np.minimum(t/attack, (len(data)-1-t)/release), 0., 1.)
    data *= 10**(db*(.5-.5*np.cos(np.pi*weight[:, None]))/20.)


_ATTACK = {"certain": .65, "quick_answer": .85, "cut_in": .65, "pickup": .65,
           "echo": .45, "urgent": .6, "hesitant": -.65, "reluctant": -.7}


def _opening(row, level, ref, first):
    """Do not double an emphasis or hesitation the actor has already played."""
    response = row.get("_cadence") or row.get("response")
    db = PLAYS[response].onset_db if response in PLAYS else _ATTACK.get(response, 0.)
    if row.get("_cadence"):
        attack = np.percentile(level[first:first+11], 85)
        contrast = np.sign(db) * (attack - ref)
        # A 3 dB natural accent is sufficient. Subtle onsets can take a
        # little help, but never force an answer up to the other actor's level.
        db *= float(np.clip(1.-contrast/3., 0., 1.2))
    return response, db


def apply(stereo, rows):
    events = []
    for row in rows:
        if row.get("_overlap") or row.get("mode") == "inner":
            continue
        start, end = row["start_frame"], row["end_frame"]
        part = stereo[start:end]
        n = len(part)//FRAME
        if n < 12:
            continue
        frames = part[:n*FRAME, 0].reshape(n, FRAME)
        level = 10*np.log10(np.mean(frames**2, axis=1)+1e-12)
        ref = float(np.percentile(level, 85))
        voiced = np.flatnonzero(level > ref-11)
        if ref < -36 or len(voiced) < 5:
            continue

        def record(a, b, kind, db, **details):
            events.append(dict(line=row["line"], when=kind, start_ms=round((start+a)/MS),
                               end_ms=round((start+b)/MS), gain_db=round(float(db), 2), **details))

        # Let the first thought carry the reaction. Release into the first
        # distinct pause, or relax smoothly within a second of continuous speech.
        if (row.get("mode") == "scene" and not row.get("_phrasing") and not row.get("physical_beat")
                and not row.get("listening") and not row.get("emotion_arc") and not row.get("face_reaction")
                and not row.get("smile_reading") and not row.get("averted_gaze")
                and (row.get("response") in PLAYS or row.get("_cadence"))):
            first = int(voiced[0])
            response, db = _opening(row, level, ref, first)
            last = next((a for a, b in runs(level < ref-14)
                         if a-first >= 10 and b-a >= 4), first+48)
            a, b = max(0, first-2)*FRAME, min(n, last+1, first+48)*FRAME
            if b-a >= 200*MS:
                if row.get("boundary") == "tahmini":
                    db *= .75
                headroom = max(0., 20*np.log10(.92/max(.001, float(abs(part[a:b]).max()))))
                db = min(db, headroom)
                if abs(db) >= .1:
                    ride(part[a:b], db, 65*MS, min((b-a)//2, 240*MS))
                    row["_onset_db"] = db
                    record(a, b, "reaction", db, response=response)

        # Air is part of the performance during panic, grief or exertion.
        if (row.get("_keep_air") or row.get("_phrasing") or row.get("breath_reading")
                or row.get("_cadence") in ("hesitant", "reluctant", "shock")
                or (row.get("acting") or {}).get("emotion") in ("fear", "urgency", "sorrow")):
            continue
        for i, j, db in breaths(frames, level, ref):
            if db > -.6:
                continue
            a, b = i*FRAME, j*FRAME
            ride(part[a:b], db, 35*MS, 45*MS)
            record(a, b, "breath", db)
    return events
