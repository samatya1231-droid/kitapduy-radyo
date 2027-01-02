"""Small, reversible-in-source level moves on dry performances. No generated breaths."""

import re

import numpy as np

import radio_joint
import radio_physical
from radio_alignment import speech_weight
from radio_reaction import PLAYS
from radio_score import SR
from radio_wordmarks import words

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


def breaths(frames, level, ref, *, subtle=False):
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
            if (max(level[a-1], level[b]) > peak-6 or np.max(np.abs(np.diff(level[a:b]))) > 13):
                continue
            if subtle:
                if ref-30 <= peak <= ref-25:
                    yield a, b, min(.9, ref-24-peak)
            elif peak > ref-23:
                yield a, b, max(-3., ref-23-peak)


def ride(data, db, attack, release):
    """Smooth dB envelope, at unity on the first and final samples."""
    t = np.arange(len(data))
    weight = np.clip(np.minimum(t/attack, (len(data)-1-t)/release), 0., 1.)
    data *= 10**(db*(.5-.5*np.cos(np.pi*weight[:, None]))/20.)


_ATTACK = {"certain": .65, "quick_answer": .85, "cut_in": .65, "pickup": .65,
           "echo": .45, "urgent": .6, "hesitant": -.65, "reluctant": -.7}

# One broad movement across the first thought, never a pulse for every step.
# dB at the first stress, before the pause and as speech resumes.
_EFFORT = {
    "lifting": (.85, -.40, -.25),
    "carrying": (.40, -.65, .25),
    "setting_down": (.60, -.85, -.40),
    "climbing": (.55, -.60, .40),
    "walking": (.22, -.25, .10),
}


def movement(part, row, level, ref):
    """Shape only a verified first phrase on a clean dry stem, keeping the actual breath intact."""
    beat = row.get("physical_beat") or {}
    kind = beat.get("kind")
    cuts = row.get("_effort_cuts")
    clock = row.get("_clock")
    if (kind not in _EFFORT or beat.get("stage") != "onset" or not cuts or not clock
            or row.get("mode") != "scene" or row.get("space") == "telephone"
            or row.get("action_frame") == "reported" or row.get("reply_alignment") == "uncertain"
            or row.get("boundary") not in ("tek", "ayrı", "tahmini")
            or (row["boundary"] == "tahmini" and clock[0][-1] != "word")
            or any(row.get(k) for k in ("_overlap", "_disguise", "_projected", "_phrasing", "acting",
                                         "emotion_arc", "face_reaction", "averted_gaze", "rethink",
                                         "affection", "response", "ambient_voice"))):
        return
    cut = cuts[0]
    if not 2 <= cut < len(clock) or len(clock) < 4:
        return
    start = row["start_frame"]
    left, right = clock[cut-1][3]-start, clock[cut][2]-start
    first = clock[0][2]-start
    if (not 0 <= first < left < right < len(part) or not 150*MS <= right-left <= 1050*MS
            or not 540*MS <= left-first <= 4200*MS):
        return
    # Keep noise, breaths and sibilants at their recorded level. A loud
    # continuation across the supposed break invalidates this placement.
    i, j = (left+FRAME-1)//FRAME, right//FRAME
    if i >= j:
        return
    gap_frames = part[i*FRAME:j*FRAME].reshape(-1, FRAME, 2)
    gap = 10*np.log10(np.mean(gap_frames**2, axis=1)+1e-12)
    if np.any(np.percentile(gap, 80, axis=0) > ref-14):
        return
    stop = min(len(part), clock[-1][3]-start, right+520*MS)
    if stop-right < 300*MS:
        return
    attack, lean, resume = _EFFORT[kind]
    span = left-first
    # Avoid reinforcing a stress already delivered by the actor.
    head = level[first//FRAME:(first+span//2)//FRAME]
    tail = level[(first+span//2)//FRAME:left//FRAME]
    if np.percentile(head, 80) > np.percentile(tail, 80)+3.5:
        return
    gains = [0., attack, lean, 0., 0., resume, 0.]
    points = [first, first+round(.24*span), first+round(.72*span), left-45*MS,
              right+45*MS, right+round(.33*(stop-right)), stop-30*MS]
    # A raised cosine avoids clicks. Leave both ends of every join at unity.
    curve = np.zeros(stop-first)
    for a, b, u, v in zip(points, points[1:], gains, gains[1:]):
        if u or v:
            curve[a-first:b-first] = u+(v-u)*(.5-.5*np.cos(np.linspace(0, np.pi, b-a)))
    source = part[first:stop]
    trial = source*10**(curve[:, None]/20.)
    if not np.isfinite(trial).all() or np.max(abs(trial)) > max(.96, np.max(abs(source))):
        return
    source[:] = trial
    row["movement_voice"] = dict(kind=kind, cut=cut, rest_ms=round((right-left)/MS))
    return first, stop, attack, lean, resume


def _phrase_rest(row, text, signal):
    """Confirm a written break against dry audio. Never cut or stretch a word."""
    mark = re.search(r"[.,!?…;]+(?=\s+\S)", text)
    tokens = words(text).split()
    if not mark or len(tokens) < 3:
        return
    cut = len(words(text[:mark.start()]).split())
    if not 0 < cut < len(tokens) or (mark[0] == "." and len(tokens[cut-1]) <= 2):
        return
    n = len(signal)//FRAME
    if n < 40:
        return
    level = 10*np.log10(np.mean(signal[:n*FRAME].reshape(n, FRAME)**2, axis=1)+1e-12)
    ref = np.percentile(level, 85)
    active = np.flatnonzero(level > ref-11)
    if ref < -36 or len(active) < 15:
        return
    clock = row.get("_clock")
    if clock and len(clock) != len(tokens):
        return
    # If the two speaker edges were confirmed but word marks are missing,
    # accept just one clear gap near the expected spoken syllable count.
    weights = [speech_weight(t) for t in tokens]
    share = sum(weights[:cut])/sum(weights)
    candidates = []
    for i, j in runs(level < ref-14):
        if not (7 <= j-i <= 60 and 15 <= i-active[0] <= 210 and active[-1]-j >= 14):
            continue
        left, right = i*FRAME, j*FRAME
        if clock:
            center = row["start_frame"] + (left+right)//2
            if not clock[cut-1][3]-60*MS <= center <= clock[cut][2]+60*MS:
                continue
        if not clock or clock[0][-1] != "word":
            if abs(np.searchsorted(active, i)/len(active)-share) > .16:
                continue
        candidates.append(dict(left=left, right=right, cut=cut))
    if len(candidates) == 1:
        return candidates[0]


def plan_posture(rows, lines, voice):
    """Give the chair, steps and dry voice a common clock on each staging pass."""
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        row.pop("_posture_rest", None)
        item = row.get("_interaction", {})
        item.pop("rise_at", None)
        beat = row.get("physical_beat")
        if (not radio_physical.posture(beat) or row.get("mode") != "scene"
                or row.get("space") == "telephone" or row.get("action_frame") == "reported"
                or row.get("boundary") not in ("tek", "ayrı", "tahmini")
                or row["boundary"] == "tahmini" and not radio_joint.separated(rows, i)
                or row.get("reply_alignment") == "uncertain"
                or any(row.get(k) for k in ("_overlap", "_disguise", "_phrasing", "_directed_cues", "_attention",
                                            "emotion_arc", "face_reaction", "rethink", "ambient_voice"))):
            continue
        rest = _phrase_rest(row, line["text"], voice[row["start_frame"]:row["end_frame"]])
        if rest:
            row["_posture_rest"] = dict(rest, shape=beat["shape"])
            if item.get("chair") and beat["shape"] in ("rise", "rise_brisk"):
                item["rise_at"] = rest["left"]


def _posture_voice(part, row, record):
    rest = row["_posture_rest"]
    shape, left, right = rest["shape"], rest["left"], rest["right"]
    a, b = max(0, left-360*MS), min(len(part), right+600*MS)
    frames = part[:len(part)//FRAME*FRAME].reshape(-1, FRAME, 2)
    levels = 10*np.log10(np.mean(frames**2, axis=1)+1e-12)
    refs = np.percentile(levels, 85, axis=0)
    if min(refs) < -36 or np.any(levels[left//FRAME:right//FRAME] > refs-12):
        return
    # Only reveal an already recorded, quiet intake confirmed on both channels.
    air = []
    if shape in ("brisk", "rise_brisk"):
        for side in range(2):
            air.append({(i, j) for i, j, _ in breaths(frames[:, :, side], levels[:, side], refs[side], subtle=True)
                        if left <= i*FRAME and j*FRAME <= right})
    lean, resume = {"rise": (-.65, .5), "rise_brisk": (-.65, .3),
                    "brisk": (-.4, .25), "sit": (-.4, -.9)}[shape]
    trial = part[a:b].copy()
    ride(trial[:left-a], lean, 170*MS, 65*MS)
    ride(trial[right-a:], resume, 85*MS, 310*MS)
    air_ms = 0
    if air and len(air[0]) == 1 and air[0] == air[1]:
        i, j = next(iter(air[0]))
        ride(trial[i*FRAME-a:j*FRAME-a], .9, 40*MS, 45*MS)
        air_ms = (j-i)*FRAME//MS
    if not np.isfinite(trial).all() or np.max(abs(trial)) > .96:
        return
    part[a:b] = trial
    info = dict(rest_ms=(right-left)//MS, breath_ms=air_ms)
    row["movement_voice"] = dict(kind="posture", shape=shape, cut=rest["cut"], **info)
    record(a, b, "movement_voice", lean, resume_db=resume, movement=shape, **info)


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

        if row.get("_posture_rest"):
            _posture_voice(part, row, record)
        elif row.get("_effort_cuts"):
            result = movement(part, row, level, ref)
            if result:
                a, b, attack, lean, resume = result
                record(a, b, "movement_voice", attack, lean_db=lean, resume_db=resume, movement=row["movement_voice"]["kind"],
                       rest_ms=row["movement_voice"]["rest_ms"])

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
