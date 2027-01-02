"""Temporary voice references for split conversations with sparse recordings.

Only use the untouched dry track. Never persist or train on these examples.
"""
import numpy as np

import radio_identity
import radio_scene_flow
import radio_timbre
from radio_listen import analyze
from radio_score import SR
from radio_voice import difference, profile


def _clear(rows, i, signal):
    row = rows[i]
    a, b = row["start_frame"], row["end_frame"]
    if (row["mode"] != "scene" or row.get("space") == "telephone"
            or row.get("action_frame") == "reported" or row.get("words", 0) < 4
            or not 0 <= a < b <= len(signal) or not 2*SR <= b-a <= 15*SR
            or any(row.get(k) for k in ("_overlap", "_disguise", "_intentional", "_projected",
                                        "physical_beat", "_review_shift"))
            or row.get("during", "none") != "none"):
        return False
    m = row.get("measure") or {}
    if not (80 < m.get("pitch", 0) < 340 and m.get("level", -99) > -36
            and m.get("silence_s", 99) < 1.9 and len(m.get("color", [])) == 6):
        return False
    # At a guessed *internal* boundary require silence on both sides of
    # the split. A take edge already delimits separate source files.
    if row["boundary"] == "tahmini":
        margin = SR // 14
        for neighbor, at in ((i-1, a), (i+1, b)):
            if 0 <= neighbor < len(rows) and rows[neighbor]["group"] == row["group"]:
                if at < margin or at + margin > len(signal) or np.max(
                        np.abs(signal[at-margin:at+margin])) > .006:
                    return False
    return True


def _step(before, ref):
    """Require a broad register change as well as a shift in spectral colour."""
    pitch, color = difference(ref, before)
    if not (3.2 <= abs(pitch) <= 7.0 and 1.25 <= color <= 4.5 and before.get("thirds")):
        return 0.
    offsets = 12*np.log2(np.array(before["thirds"])/ref["pitch"])*np.sign(pitch)
    if np.min(offsets) < .7 or np.median(offsets) < 2.0 or np.max(offsets) > 11:
        return 0.
    return round(float(-np.sign(pitch)*min(1.35, .37*(abs(pitch)-1.8))), 2)


def _margin(v, center, rivals):
    return float(v @ center - max(v @ other for other in rivals))


def _correct(w, words, ref, before, step, vectors, shift_pitch):
    first, other, second, partner, own = vectors
    center = radio_identity.unit(first + second)
    rivals = (other, partner)
    if (center is None or first @ second < .38 or min(first @ own, second @ own) < .30
            or any(_margin(v, center, rivals) < .13 for v in (first, second, own))):
        return None
    return verified_trial(w, words, ref, before, step, own, center, rivals, shift_pitch)


def verified_trial(w, words, ref, before, step, own, center, rivals, shift_pitch, *,
                   limit=1.5, reference="diyalog"):
    """Return a trial only if the same role, contour, duration and level survive."""
    pitch, color = difference(ref, before)
    gains = radio_timbre.color_gains(before, ref, limit)
    # One uniform shift preserves the rise, stress and release of the line.
    # Reject phase or contour problems and try only the gentle EQ instead.
    for delta in ((step, 0.) if step else (0.,)):
        trial = shift_pitch(w, delta) if delta else w
        if trial is None or trial.shape != w.shape or not np.isfinite(trial).all():
            continue
        trial = radio_timbre.equalize(trial, w, gains)
        edge = SR // 50
        ramp = np.sin(np.linspace(0, np.pi/2, edge))**2
        trial[:edge] = w[:edge] + ramp*(trial[:edge]-w[:edge])
        trial[-edge:] = w[-edge:] + ramp[::-1]*(trial[-edge:]-w[-edge:])
        if not np.isfinite(trial).all() or np.max(abs(trial)) > .98:
            continue
        after = analyze(trial, words, contour=True)
        if (not after or not after.get("thirds") or abs(after["level"]-before["level"]) > .5):
            continue
        p, c = difference(ref, after)
        moves = 12*np.log2(np.asarray(after["thirds"])/before["thirds"])
        if (c > color-.15 or abs(p-pitch-delta) > .48 or np.max(abs(moves-delta)) > .55
                or (delta and abs(p) > abs(pitch)-.35)):
            continue
        v = radio_identity.vector(trial)
        if (v is None or v @ own < .90 or v @ center < own @ center-.025
                or (rivals and _margin(v, center, rivals) < max(.13, _margin(own, center, rivals)-.01))):
            continue
        return trial, dict(verified=True, protected=True, interior=False, reference=reference,
                           semitones=delta, eq_db=gains.round(2).tolist(),
                           color_before=round(color, 2), color_after=round(c, 2))


def apply(stereo, dry, rows, script, refs, audit, shift_pitch, *, alerts=()):
    """Check A-B-A-B-A exchanges in one room. A new actor or scene resets history."""
    if not audit.get("enabled") or script.get("scene_flow_style") != radio_scene_flow.STYLE:
        return []
    flagged = {hit[k] for hit in (*audit["findings"], *alerts) for k in ("anchor", "line")}
    cache, events = {}, []
    start = 0
    for scene in script["scenes"]:
        stop = start+len(scene["lines"])
        notes = scene.get("scene_flow") or {}
        for i in range(start+4, stop):
            row = rows[i]
            note = notes.get(str(i-start+1)) if isinstance(notes, dict) else None
            if not (note or row.get("voice_intent") or radio_timbre.expressive(row)):
                continue
            sample = rows[i-4:i+1]
            if (sample[2]["group"] == row["group"] or any(r.get("correction") for r in sample[::2])
                    or row["name"] == sample[1]["name"]
                    or any(r["name"] != sample[j % 2]["name"] or r.get("space") != row.get("space")
                           or r["line"] in flagged or not _clear(rows, i-4+j, dry)
                           for j, r in enumerate(sample))
                    or row["end_frame"]-sample[0]["start_frame"] > 48*SR):
                continue
            anchors = [sample[k]["measure"] for k in (0, 2)]
            ref = profile(anchors)
            if not ref or abs(difference(*anchors)[0]) > 2.0:
                continue
            # Never replace a series voice with a local approximation. A
            # conflicting scene is for listening, not automatic correction.
            established = refs.get((row["name"], "scene"))
            if established:
                pitch, color = difference(established, ref)
                if row["boundary"] != "tahmini" or abs(pitch) > 1.6 or color > 3.0:
                    continue
                ref = established
            a, b = row["start_frame"], row["end_frame"]
            before = analyze(dry[a:b], row["words"], contour=True)
            if not before or "pitch" not in before or not (step := _step(before, ref)):
                continue
            for k in range(i-4, i+1):
                if k not in cache:
                    cache[k] = radio_identity.vector(dry[rows[k]["start_frame"]:rows[k]["end_frame"]])
            vectors = [cache[k] for k in range(i-4, i+1)]
            if any(v is None for v in vectors):
                continue
            result = _correct(dry[a:b], row["words"], ref, before, step, vectors, shift_pitch)
            if result:
                audio, change = result
                stereo[a:b] = audio[:, None]
                change["anchors"] = [sample[0]["line"], sample[2]["line"]]
                row["correction"] = change
                events.append(dict(line=row["line"], **change))
        start = stop
    return events
