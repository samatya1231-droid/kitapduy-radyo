"""Check the synthetic cast across independent takes, after joint turns have been aligned."""

from collections import defaultdict

import numpy as np

import radio_identity as identity
import radio_joint
import radio_mic_balance
import radio_timbre
from radio_score import SR


def _isolated(rows, i):
    row = rows[i]
    clock = row.get("_clock")
    return (row.get("boundary") in ("tek", "ayrı") or (clock and clock[0][-1] == "word")
            or radio_joint.separated(rows, i))


def _clip(signal, row):
    a, b = row["start_frame"], row["end_frame"]
    marks = row.get("_clock")
    if marks and marks[0][-1] == "word":
        a, b = max(a, marks[0][2]), min(b, marks[-1][3])
    elif row.get("boundary") == "tahmini":
        a, b = a + SR // 12, b - SR // 12
    return signal[a:b]


def _consensus(bank, omit):
    # At most one vote per recording. Never let a reply verify itself.
    samples = [item for group, item in bank.items() if group != omit]
    if len(samples) < 2:
        return None
    vectors = np.stack([v for _, v, _ in samples])
    agree = vectors @ vectors.T >= identity.PAIR_AGREEMENT
    best = int(agree.sum(axis=1).argmax())
    if agree[best].sum() <= len(samples) // 2:
        return None
    center = identity.unit(vectors[agree[best]].mean(axis=0))
    if center is None:
        return None
    bands = [b for ok, (_, _, b) in zip(agree[best], samples) if ok and b is not None]
    return samples[best][0], center, np.median(bands, axis=0) if len(bands) >= 2 else None


def plan(signal, rows, lines, check, alerts):
    """Keep embeddings in this call only. Public output contains counts and line indices."""
    if not check.get("enabled"):
        return {}
    unsafe = {a[k] for a in alerts for k in ("anchor", "line")}
    flagged = {a["line"] for a in check["findings"] if a["kind"] in ("role", "drift", "pair")}
    banks, candidates, fragments = defaultdict(dict), [], defaultdict(list)
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        if (row["line"] in unsafe or row.get("_review_voice")
                or (row.get("correction") or {}).get("reference") == "sahneler arası"
                or row.get("reply_alignment") == "uncertain"
                or row.get("space") == "telephone" or row.get("_projected")
                or row.get("_disguise") or row.get("_overlap") or row.get("_intentional")
                or row.get("physical_beat") or row.get("ambient_voice")
                or not _isolated(rows, i)):
            continue
        key = row["name"], row["mode"]
        x = _clip(signal, row)
        neutral = not identity.protected(line) and not row.get("voice_intent")
        if len(x) < 2*SR or row["words"] < 3:
            if len(x) >= SR//2 and neutral:
                fragments[key, row["scene"], row["group"]].append((i, x))
            continue
        v = identity.vector(x)
        if v is None:
            continue
        candidates.append((i, key, v, neutral))
        if neutral and row["words"] >= 4 and row["line"] not in flagged:
            bank = banks[key]
            old = bank.get(row["group"])
            if old is None or rows[old[0]]["words"] < row["words"]:
                bank[row["group"]] = i, v, identity.speech_bands(x, 2*SR)

    # A string of short replies can raise a listening flag, never train a reference or change a voice.
    pooled = set()
    for (key, _, _), parts in fragments.items():
        if len(parts) >= 2 and sum(rows[i]["words"] for i, _ in parts) >= 5:
            v = identity.vector(np.concatenate([x for _, x in parts]))
            if v is not None:
                pooled.add(parts[0][0])
                candidates.append((parts[0][0], key, v, False))

    targets, compared, groups = {}, 0, set()
    for i, key, v, neutral in candidates:
        row = rows[i]
        own = _consensus(banks[key], row["group"])
        if not own:
            continue
        anchor, center, target = own
        compared += 1
        groups.add(key)
        others = [_consensus(bank, row["group"]) for k, bank in banks.items()
                  if k[0] != key[0] and k[1] == key[1]]
        rival = max((float(v @ ref[1]) for ref in others if ref), default=-1.)
        score = float(v @ center)
        if row["line"] in flagged:
            targets[i] = None
            continue
        if score < identity.MAX_DRIFT:
            kind = "role" if rival >= identity.MIN_RIVAL and rival-score >= .22 else "continuity"
            check["findings"].append(dict(kind=kind, anchor=rows[anchor]["line"], line=row["line"],
                                           estimated=i in pooled or row["boundary"] == "tahmini"))
            targets[i] = None
        elif (neutral and score >= identity.PAIR_AGREEMENT and score-rival >= .16
              and target is not None and not radio_timbre.expressive(row)
              and not row.get("motion") and not row.get("dialogue_contrast")
              and not row.get("_review_shift") and row["words"] >= 4):
            targets[i] = target
    check["continuity"] = dict(compared=compared, roles=len(groups), pooled=len(pooled), adjusted=[])
    return targets


def refine(x, target, eq):
    """Small residual mic-colour correction, never pitch, prosody or duration."""
    if target is None or len(x) < 2*SR or np.min(target) < 1e-5:
        return x, None
    bands = identity.speech_bands(x, 2*SR)
    if bands is None or np.min(bands) < 1e-5:
        return x, None
    delta = 10*np.log10(target/bands)
    direction = np.sign(delta.mean())
    if min(direction*delta) < 2.5 or max(abs(delta)) > 9:
        return x, None
    # One sibilant, a breath or a single bright vowel cannot qualify the entire line.
    for half in np.array_split(x, 2):
        energy = identity.speech_bands(half, SR)
        if energy is None or min(direction*10*np.log10(target/np.maximum(1e-9, energy))) < .7:
            return x, None
    gain = float(np.clip(.26*delta.mean(), -1.1, 1.1))
    trial = radio_mic_balance._shape(x, gain, eq)
    after = identity.speech_bands(trial, 2*SR) if trial is not None else None
    if after is None or min(abs(delta)-abs(10*np.log10(target/np.maximum(1e-9, after)))) < .2:
        return x, None
    return trial, round(gain, 2)
