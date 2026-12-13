"""Conservative studio corrections on isolated, timed dialogue only."""

import numpy as np

from radio_score import SR
from radio_voice import profile, difference


def local_references(rows):
    """A median avoids picking the most expressive or unusually quiet opening line."""
    groups = {}
    for r in rows:
        m = r["measure"]
        if (r["boundary"] != "tahmini" and m and "pitch" in m and m["level"] > -39
                and m["silence_s"] <= 1.9 and r["words"] >= 3):
            groups.setdefault((r["name"], r["mode"]), []).append(m)
    return {key: profile(v) for key, v in groups.items() if len(v) >= 2}


def shift_pitch(w, step):
    # Pitch-synchronous overlap-add keeps the original duration and formants.
    import parselmouth as pm
    from parselmouth.praat import call

    pad = SR // 10
    snd = pm.Sound(np.pad(w, pad), SR)
    try:
        obj = call(snd, "To Manipulation", .01, 70., 350.)
        tier = call(obj, "Extract pitch tier")
        call(tier, "Multiply frequencies", 0, snd.duration, 2 ** (step / 12))
        call([tier, obj], "Replace pitch tier")
        result = call(obj, "Get resynthesis (overlap-add)").values[0][pad:pad+len(w)]
    except pm.PraatError:
        return None
    if result.shape != w.shape or not np.isfinite(result).all() or np.max(abs(result)) < 1e-5:
        return None
    return result


def match(w, measured, target):
    # Preserve inflection. Do not try to move an octave error or recast a different speaker.
    p, c = difference(target, measured)
    step = 0.
    corrected = w
    if 1.1 < abs(p) <= 5.5 and c < 5:
        shift = -np.sign(p) * min(1.35, .43 * (abs(p) - .9))
        candidate = shift_pitch(w, shift)
        if candidate is not None:
            corrected, step = candidate, float(shift)
    gains = np.clip(.48 * np.subtract(target["color"], measured["color"]), -1.85, 1.85)
    padded = np.pad(corrected, (1200, 1200))
    freq = np.fft.rfftfreq(len(padded), 1/SR)
    curve = np.interp(np.log(np.maximum(1, freq)), np.log([65, 190, 420, 770, 1300, 2140, 3400, 7500]),
                      np.r_[0, gains, 0])
    result = np.fft.irfft(np.fft.rfft(padded) * 10 ** (curve / 20), n=len(padded))[1200:-1200]
    result *= np.sqrt(np.mean(w*w) / max(1e-10, np.mean(result*result)))
    return result, {"semitones": round(step, 2), "eq_db": gains.round(2).tolist()}


def direct(stereo, rows, locked):
    refs = {**local_references(rows), **locked}
    positions = {}
    for row in rows:
        m = row["measure"]
        key = row["name"], row["mode"]
        if row["mode"] == "scene":
            positions.setdefault(key[0], (-.09, .09, -.045, .045)[len(positions) % 4])
        if row["boundary"] == "tahmini":
            # Never apply speaker-specific DSP across a guessed change of actor.
            continue
        a, b = row["start_frame"], row["end_frame"]
        mono = stereo[a:b].mean(axis=1, dtype=np.float64)
        spoken = mono
        if key in refs and m and "pitch" in m and m["level"] > -39:
            spoken, changes = match(mono, m, refs[key])
            row["correction"] = {**changes, "reference": "seri" if key in locked else "bölüm"}
        t = np.arange(len(mono))
        env = np.sin(np.clip(np.minimum(t, t[-1]-t) / (.035 * SR), 0, 1) * np.pi/2)**2
        pan = positions.get(key[0], 0) if row["mode"] == "scene" else 0
        stereo[a:b] += env[:, None] * (spoken[:, None] * np.sqrt([1-pan, 1+pan]) - mono[:, None])
        if row.get("ambience") != "room" or row["mode"] != "scene":
            continue
        # Quiet, short early reflections in interiors. No competing delayed syllables.
        for delay, left, right in [(.012, .052, .025), (.019, .017, .048), (.031, -.026, -.019)]:
            start = a + round(delay * SR)
            n = min(len(stereo)-start, len(spoken))
            if n > 0:
                stereo[start:start+n] += (spoken[:n]*env[:n])[:, None] * np.array([left, right])
    return [{"name": key[0], "mode": key[1], "source": "seri" if key in locked else "bölüm", **ref}
            for key, ref in refs.items()]
