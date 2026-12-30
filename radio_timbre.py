"""Check gentle role-specific corrections on the dry track, before room effects."""

import hashlib
import json
from pathlib import Path

import numpy as np

from radio_listen import analyze, distance
from radio_score import SR
from radio_voice import difference


def equalize(source, original, gains):
    padded = np.pad(source, (1200, 1200))
    freq = np.fft.rfftfreq(len(padded), 1 / SR)
    curve = np.interp(
        np.log(np.maximum(1, freq)),
        np.log([65, 190, 420, 770, 1300, 2140, 3400, 7500]),
        np.r_[0, gains, 0],
    )
    result = np.fft.irfft(np.fft.rfft(padded) * 10 ** (curve / 20), n=len(padded))[1200:-1200]
    result *= np.sqrt(np.mean(original * original) / max(1e-10, np.mean(result * result)))
    return result


def expressive(row):
    acting = row.get("acting") or {}
    return (row.get("_intentional") or row.get("_projected") or bool(row.get("voice_intent"))
            or bool(row.get("subtext") or row.get("perception") or row.get("smile_reading"))
            or acting.get("unresolved") or acting.get("source") in ("comfort", "exchange")
            or acting.get("stage") in ("rise", "release", "peak", "held")
            or acting.get("emotion") in ("anger", "fear", "surprise", "sorrow", "urgency", "joy"))


def register_shift(measured, ref):
    pitch, color = difference(ref, measured)
    thirds = measured.get("thirds")
    if not thirds or not 1.65 < abs(pitch) <= 5.5 or not .85 < color < 5:
        return 0.
    # Only move a register that stayed on one side across the whole line.
    offsets = 12 * np.log2(np.asarray(thirds) / ref["pitch"])
    if min(offsets*np.sign(pitch)) < 1. or np.ptp(offsets) > 3.:
        return 0.
    return float(-np.sign(pitch) * min(.9, .35 * (abs(pitch) - 1.)))


def color_gains(measured, ref, limit):
    delta = np.subtract(ref["color"], measured["color"])
    delta -= np.median(delta)
    # Fundamental crossing the first analysis band can resemble a large
    # change of bass. Prefer a broad tilt to chasing individual harmonics.
    delta[0] *= .32
    broad = np.convolve(np.pad(delta, 1, mode="edge"), [.21, .58, .21], mode="valid")
    return np.clip(.68*broad, -limit, limit)


def admissible(measured, ref, refs, key, joint):
    if (not measured or "pitch" not in measured or measured["level"] <= -39
            or measured["silence_s"] > 1.9):
        return False
    p, c = difference(ref, measured)
    if abs(p) > 6 or c > 6:
        return False
    if not joint:
        return True
    # A shared take is never a source of references. At an uncertain cut
    # require an independently established, unambiguous match to this role.
    rivals = [distance(m, measured) for k, m in refs.items() if k[0] != key[0] and k[1] == key[1]]
    return abs(p) <= 3.5 and c <= 3.5 and bool(rivals) and distance(ref, measured)+1.2 < min(rivals)


def settle_opening(w, ref, shift_pitch):
    """A long narration may start in a new register, then settle on its own."""
    if len(w) < 9*SR or ref.get("samples", 0) < 3:
        return None
    hop = SR//100
    frames = w[:7*SR].reshape(-1, hop)
    quiet = (np.mean(frames**2, axis=1) < 1e-5) & (np.max(abs(frames), axis=1) < .009)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(np.int8))).reshape(-1, 2)
    cuts = [int((a+b)*hop//2) for a, b in edges if 260 <= a <= 620 and b-a >= 15]
    if not cuts:
        return None
    cut = min(cuts, key=lambda n: abs(n-4.5*SR))
    first = analyze(w[:cut], 1, contour=True)
    later = analyze(w[cut:], 1)
    if not first or not first.get("thirds") or not later or "pitch" not in later:
        return None
    p, c = difference(ref, first)
    tail, _ = difference(ref, later)
    thirds = 12*np.log2(np.asarray(first["thirds"])/ref["pitch"])
    if not (3.0 < abs(p) < 7.5 and .7 < c < 4.8 and abs(tail) < 2.1
            and abs(p)-abs(tail) > 2.5 and min(thirds*np.sign(p)) > 1.5):
        return None
    step = float(-np.sign(p)*min(.9, (abs(p)-2)*.3))
    src = w[:cut]
    trial = shift_pitch(src, step)
    if trial is None or trial.shape != src.shape or not np.isfinite(trial).all():
        return None
    trial = trial * (np.linalg.norm(src)/max(1e-9, np.linalg.norm(trial)))
    # Return to the untouched signal inside the pause.
    ramp = np.sin(np.linspace(0, np.pi/2, SR//20))**2
    trial[-len(ramp):] += ramp*(src[-len(ramp):]-trial[-len(ramp):])
    check = analyze(trial, 1)
    if (not check or "pitch" not in check or np.max(abs(trial)) > max(.98, np.max(abs(src)))
            or abs(check["level"]-first["level"]) > 1.):
        return None
    p2, c2 = difference(ref, check)
    if abs(p2-p-step) > .4 or abs(p2) >= abs(p)-.25 or c2 > c+.15 or distance(ref, check) >= distance(ref, first):
        return None
    return trial, step


def scene_guides(rows, refs):
    """One unambiguous neighbour can guide a small EQ move, never train a voice."""
    def usable(row):
        m = row.get("measure") or {}
        return (row.get("boundary") in ("tek", "ayrı") and not row.get("_overlap")
                and row["mode"] in ("scene", "narration") and row.get("space") != "telephone"
                and not (row.get("_projected") or row.get("_intentional") or row.get("physical_beat"))
                and row.get("words", 0) >= 3 and "pitch" in m and m["level"] > -39 and m["silence_s"] < 1.9)

    guides = {}
    for i, row in enumerate(rows):
        if not row.get("voice_intent") or (row["name"], row["mode"]) in refs or not usable(row):
            continue
        nearby = [r for r in rows[max(0, i-6):i+7]
                  if r["scene"] == row["scene"] and r["mode"] == row["mode"] and usable(r)]
        neutral = [r for r in nearby if r["name"] == row["name"] and not expressive(r)
                   and not (r.get("response") or r.get("handoff"))]
        # Contradictory samples cannot be resolved by choosing a convenient one.
        if len(neutral) != 1:
            continue
        anchor = neutral[0]
        measured = row["measure"]
        pitch, color = difference(anchor["measure"], measured)
        if abs(pitch) > 5 or not 1.2 <= color <= 4.5:
            continue
        # Require the correct role to win on colour alone AND on the combined
        # listening metric. A different actor can have the same register.
        own = distance(anchor["measure"], measured)
        if any(difference(r["measure"], measured)[1] <= color
               or distance(r["measure"], measured) <= own + 1.
               for r in nearby if r["name"] != row["name"]):
            continue
        guides[row["line"]] = anchor
    return guides


def _same_inflection(before, after):
    for field in ("pitch", "thirds"):
        if field not in before:
            continue
        if field not in after:
            return False
        delta = 12 * np.log2(np.asarray(after[field]) / np.asarray(before[field]))
        if not np.all(np.abs(delta) <= .25):
            return False
    return True


def reviewed_register(rows, signal, script_sha):
    """Limit listening-room notes to the exact dry utterance that was auditioned."""
    path = Path(__file__).parent / "mixes" / "register.json"
    for note in json.loads(path.read_text(encoding="utf8")).get(script_sha, ()):
        if not 1 <= note["line"] <= len(rows) or not 0 < abs(note["step"]) <= 1.35:
            continue
        row = rows[note["line"] - 1]
        clip = signal[row["start_frame"]:row["end_frame"]]
        if hashlib.sha256(np.rint(clip*32768).astype("<i2").tobytes()).hexdigest() == note["pcm"]:
            row["_review_shift"] = note["step"]


def align(w, row, refs, shift_pitch, *, guide=None):
    key = row["name"], row["mode"]
    ref = refs.get(key)
    joint = row.get("boundary") == "tahmini"
    if row.get("voice_intent") and (row.get("_intentional") or row.get("_projected")
                                    or row.get("physical_beat") or row.get("space") == "telephone"):
        return w, None
    if guide is not None and not ref and not joint and row.get("voice_intent"):
        ref = guide["measure"]
    words = row.get("words", 0)
    if not ref or row.get("_overlap") or words < 3 or len(w) < 1.35*SR:
        return w, None
    if row.get("_review_shift") and row.get("measure"):
        step = row["_review_shift"]
        trial = shift_pitch(w, step)
        if trial is not None and trial.shape == w.shape and np.isfinite(trial).all():
            gains = color_gains(row["measure"], ref, 1.8)
            result = equalize(trial, w, gains)
            if np.isfinite(result).all() and np.max(abs(result)) <= max(.98, np.max(abs(w))):
                return result, dict(semitones=step, eq_db=gains.round(2).tolist(), verified=True,
                                    protected=False, interior=False, reviewed=True)
        return w, None
    margin = int(.24*SR) if joint else 0
    part = w[margin:len(w)-margin]
    if len(part) < 1.35*SR:
        return w, None
    before = analyze(part, words, contour=True)
    if not admissible(before, ref, refs, key, joint):
        return w, None
    protect = expressive(row) or bool(row.get("response") or row.get("handoff"))
    limit = .65 if joint else (.85 if guide is not None else (.95 if protect else 2.1))
    shift = 0. if joint or protect else register_shift(before, ref)
    p, color = difference(ref, before)
    # Prefer the unshifted EQ pass if pitch resynthesis is unavailable,
    # misses the target or distorts the original spectral envelope.
    for step in ([shift, 0.] if shift else [0.]):
        source = shift_pitch(part, step) if step else part
        if source is None or source.shape != part.shape or not np.isfinite(source).all():
            continue
        gains = color_gains(before, ref, limit)
        if not step and max(abs(gains)) < .35:
            continue
        result = equalize(source, part, gains)
        if joint:
            ramp = np.sin(np.linspace(0, np.pi/2, SR//8))**2
            result[:len(ramp)] = part[:len(ramp)] + ramp*(result[:len(ramp)]-part[:len(ramp)])
            result[-len(ramp):] = part[-len(ramp):] + ramp[::-1]*(result[-len(ramp):]-part[-len(ramp):])
        if not np.isfinite(result).all() or np.max(abs(result)) > max(.98, float(np.max(abs(part)))):
            continue
        after = analyze(result, words, contour=True)
        if not after or "pitch" not in after or abs(after["level"]-before["level"]) > 1.:
            continue
        if row.get("voice_intent") and not _same_inflection(before, after):
            continue
        p2, color2 = difference(ref, after)
        if color2 > color-.05 or abs(p2-p-step) > .42 or (step and abs(p2) >= abs(p)):
            continue
        if guide is not None and (color2 > color-.15 or abs(after["level"]-before["level"]) > .5):
            continue
        out = w.copy()
        out[margin:len(w)-margin] = result
        opening_ms = None
        if not (step or protect or joint) and row["mode"] == "narration":
            opening = settle_opening(out, ref, shift_pitch)
            if opening:
                trial, step = opening
                out[:len(trial)] = trial
                opening_ms = round(len(trial)*1000/SR)
        return out, {"semitones": round(step, 2), "eq_db": gains.round(2).tolist(),
                     "opening_ms": opening_ms,
                     "verified": True, "protected": protect, "interior": joint}
    return w, None


def sections(w):
    """Partition only at real low-energy breaks. Never split an uninterrupted phrase."""
    hop = SR//100
    frames = w[:len(w)//hop*hop].reshape(-1, hop)
    quiet = (np.mean(frames**2, axis=1) < 1e-5) & (np.max(abs(frames), axis=1) < .009)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(np.int8))).reshape(-1, 2)
    points = [int((a+b)*hop//2) for a,b in edges if b-a >= 14]
    start = 0
    while len(w)-start >= 5*SR:
        cuts = [p for p in points if start+2.4*SR <= p <= len(w)-2.4*SR]
        if not cuts:
            break
        stop = min(cuts, key=lambda p: abs(p-start-3.8*SR))
        if stop-start <= 6*SR:
            yield start, stop
        start = stop
    if start and len(w)-start <= 6*SR:
        yield start, len(w)


def _steady(part, ref, shift_pitch):
    """A consistent shift in pitch AND colour, not a stressed word or a pitch glide."""
    m = analyze(part, 1, contour=True)
    if not m or not m.get("thirds") or m["level"] < -37 or m["silence_s"] > 1.3:
        return None
    p, c = difference(ref, m)
    offsets = 12*np.log2(np.asarray(m["thirds"])/ref["pitch"])
    if (not 2.25 < abs(p) <= 6.25 or not .8 < c < 4.6
            or min(offsets*np.sign(p)) < 1.25 or np.ptp(offsets) > 3.6):
        return None
    step = float(-np.sign(p)*min(.9, .32*(abs(p)-1.)))
    candidate = shift_pitch(part, step)
    if candidate is None or candidate.shape != part.shape or not np.isfinite(candidate).all():
        return None
    candidate = candidate*(np.linalg.norm(part)/max(1e-9, np.linalg.norm(candidate)))
    ramp = np.sin(np.linspace(0, np.pi/2, SR//20))**2
    candidate[:len(ramp)] += ramp[::-1]*(part[:len(ramp)]-candidate[:len(ramp)])
    candidate[-len(ramp):] += ramp*(part[-len(ramp):]-candidate[-len(ramp):])
    after = analyze(candidate, 1, contour=True)
    if (not after or not after.get("thirds") or abs(after["level"]-m["level"]) > .85
            or np.max(abs(candidate)) > max(.98, np.max(abs(part)))):
        return None
    p2, c2 = difference(ref, after)
    moved = 12*np.log2(np.asarray(after["thirds"])/m["thirds"])
    if (abs(p2-p-step) > .4 or max(abs(moved-step)) > .8 or c2 > c+.18
            or distance(ref, after) >= distance(ref, m)-.08):
        return None
    return candidate, step


def level(w):
    """Compare speech energy, excluding silent gaps and isolated peak samples."""
    n = SR//25
    frames = w[:len(w)//n*n].reshape(-1, n)
    powers = np.mean(frames**2, axis=1)
    if len(powers) < 30:
        return None
    # Retain quieter voiced syllables even in a take with strong accents.
    active = powers[powers > max(1e-5, np.percentile(powers, 90)*.009)]
    return float(10*np.log10(np.percentile(active, 60))) if len(active) >= 24 else None


def eligible(row):
    return (row.get("boundary") in ("tek", "ayrı") and not row.get("_overlap")
            and row["mode"] in ("scene", "narration") and row.get("words", 0) >= 4
            and not (expressive(row) or row.get("response") or row.get("handoff")))


def levels(stereo, rows):
    groups = {}
    for row in rows:
        if eligible(row):
            db = level(stereo[row["start_frame"]:row["end_frame"]].mean(axis=1))
            if db is not None:
                groups.setdefault((row["name"], row["mode"]), []).append(db)
    return {k: float(np.median(v)) for k,v in groups.items() if len(v) >= 3}


def follow(w, row, ref, target_db, change, shift_pitch):
    """Check within-take register and across-take level before spatial effects."""
    if (not eligible(row) or not ref or ref.get("samples", 0) < 3
            or not admissible(row.get("measure"), ref, {}, None, False)):
        return w, change
    out = w
    moves = []
    # Never shift a syllable twice, including an already corrected opening.
    if not (change or {}).get("semitones"):
        for a, b in sections(w):
            trial = _steady(w[a:b], ref, shift_pitch)
            if trial:
                if out is w:
                    out = w.copy()
                out[a:b] = trial[0]
                moves.append((round(a*1000/SR), round(b*1000/SR), round(trial[1], 2)))
    db = level(out) if target_db is not None else None
    gain = 0.
    if db is not None and .85 < abs(target_db-db) < 6.:
        room = max(0., 20*np.log10(.94 / max(.001, float(np.max(abs(out))))))
        gain = float(np.clip((target_db-db)*.80, -1.65, min(room, 1.65)))
        if abs(gain) >= .15:
            out = out*10**(gain/20)
        else:
            gain = 0.
    if not moves and not gain:
        return w, change
    result = dict(change or dict(semitones=0., eq_db=[0.]*6, interior=False, protected=False, verified=True))
    if moves:
        result["sections"] = moves
    if gain:
        result["balance_db"] = round(gain, 2)
    return out, result


def events(rows, offset):
    # No acoustic fingerprints or dry speech in the public preview.
    for row in rows:
        change = row.get("correction") or {}
        if change.get("verified"):
            margin = 240 if change["interior"] else 0
            yield dict(line=row["line"], when="voice_match", start_ms=row["start_ms"]+offset+margin,
                       end_ms=row["end_ms"]+offset-margin,
                       pitch_adjusted=bool(change["semitones"] or change.get("sections")),
                       sections=len(change.get("sections", ())), balanced="balance_db" in change,
                       protected=change["protected"], interior=change["interior"],
                       opening_ms=change.get("opening_ms"))
