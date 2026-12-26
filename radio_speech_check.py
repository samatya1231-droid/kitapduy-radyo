"""Advisory Turkish speech-rate and articulation checks on the dry voice track."""

from collections import defaultdict
from itertools import groupby, pairwise
from statistics import median

import numpy as np

from radio_alignment import HOP, _speech
from radio_reaction import plain
from radio_turns import FAST
from radio_wordmarks import words

MS = HOP // 10  # 24 kHz, 10 ms analysis frames
VOWELS = frozenset("aeiou")  # radio_wordmarks.words folds Turkish vowels to these.


def _beats(samples, active):
    """Prominent vowel-band peaks, NOT a phoneme recognizer or count of spoken syllables."""
    frames = samples[:len(active)*HOP].reshape(-1, HOP)
    spectrum = np.fft.rfft(frames * np.hanning(HOP), axis=1)
    power = (abs(spectrum[:, 3:32]) ** 2).sum(axis=1)
    env = np.sqrt(np.convolve(power, [1, 2, 3, 2, 1], mode="same"))
    ref = np.percentile(env[active], 85)
    if ref <= 0:
        return []
    peaks = np.flatnonzero((env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:])) + 1
    kept = []
    for p in peaks:
        if not active[p] or env[p] < .16 * ref:
            continue
        if kept and (p-kept[-1] < 6 or
                     env[kept[-1]:p].min() > .67 * min(env[p], env[kept[-1]])):
            if env[p] > env[kept[-1]]:
                kept[-1] = int(p)
        else:
            kept.append(int(p))
    return kept


def _local_word(row, tokens, samples, active):
    """Use verified word times only. Never infer a word defect from projected timings."""
    clock = row.get("_clock") or []
    if len(clock) != len(tokens) or len(tokens) < 4:
        return None
    previous = 0
    parts = []
    text = " ".join(tokens)
    for token, (left, right, a, b, source) in zip(tokens, clock, strict=True):
        a, b = a-row["start_frame"], b-row["start_frame"]
        if (source != "word" or text[left:right] != token or not previous <= a < b <= len(samples)
                or not active[a//HOP:(b+HOP-1)//HOP].any()):
            return None
        previous = b
        count = sum(c in VOWELS for c in token)
        if count < 2 or b-a < 80*MS:
            continue
        frames = samples[a:a+(b-a)//HOP*HOP].reshape(-1, HOP)
        level = 20*np.log10(np.percentile(frames.std(axis=1), 80) + 1e-8)
        parts.append((count, (b-a)/MS/count, level, (a+b)//2))
    if len(parts) < 4:
        return None
    pace = median(p[1] for p in parts)
    level = median(p[2] for p in parts)
    for count, duration, db, center in parts:
        if count >= 3 and duration < min(80, pace*.62) and db < level-9:
            return center
    return None


def _units(rows, lines):
    """Use a single unit for a shared recording unless every boundary is supported."""
    for _, items in groupby(zip(rows, lines, strict=True), key=lambda pair: pair[0].get("group")):
        group = list(items)
        if any(r["boundary"] == "tahmini" for r, _ in group):
            if (len(group) > 1 and group[0][0].get("group") is not None
                    and all(r["boundary"] == "tahmini" for r, _ in group)
                    and all(a[0]["end_frame"] == b[0]["start_frame"] for a, b in pairwise(group))):
                yield group
        else:
            for item in group:
                yield [item]


def _measure(unit, dry, offset):
    row = unit[0][0]
    start, end = row["start_frame"], unit[-1][0]["end_frame"]
    if (not 0 <= start < end <= len(dry) or any(r.get("_overlap") for r, _ in unit)
            or any(not line.get("text") for _, line in unit)):
        return
    text = " ".join(line["text"] for _, line in unit)
    if any(c.isdigit() for c in text):
        return
    tokens = words(text).split()
    count = sum(c in VOWELS for c in "".join(tokens))
    if count < 8:
        return
    samples = dry[start:end]
    speech = _speech(samples)
    if speech is None or len(speech) < 65:
        return
    active = np.zeros(len(samples)//HOP, dtype=bool)
    active[speech] = True
    # Keep closures and tiny breaks. A dramatic pause must not hide a rush.
    for i in np.flatnonzero((np.diff(speech) > 1) & (np.diff(speech) <= 18)):
        active[speech[i]:speech[i+1]] = True
    rate = count * 100 / int(active.sum())
    beats = _beats(samples, active)
    first, last = row["line"], unit[-1][0]["line"]
    protected = any(r.get("_intentional") or r.get("mode") == "inner" or r.get("space") == "telephone"
                    or r.get("impulse") or r.get("response") in ("shock", "quick_answer")
                    or (r.get("acting") or {}).get("emotion") in ("anger", "urgency", "fear")
                    or FAST.search(plain(line.get("direction", ""))) for r, line in unit)
    key = (row.get("name"), row.get("mode")) if first == last and row.get("name") else None
    method = "group" if first != last else row.get("method", "solo")
    record = {"first_line": first, "last_line": last, "method": method, "syllables": count,
              "spoken_ms": int(active.sum())*10, "syllables_per_second": round(rate, 2),
              "peaks": len(beats), "expressive": bool(protected)}
    # A full phrase can be clear at speed. Look separately for a *sustained*
    # cluster of closely spaced attacks and a weak, short multisyllabic word.
    cluster = min(((b-a, (a+b)//2) for a, b in zip(beats, beats[8:])), default=None)
    weak = _local_word(row, tokens, samples, active) if first == last else None
    center = int(speech[len(speech)//2]) * HOP
    origin_ms = offset + round(start/MS)
    record["start_ms"] = origin_ms + int(speech[0]) * 10
    record["end_ms"] = origin_ms + (int(speech[-1])+1) * 10
    return record, key, origin_ms, center, weak, cluster


def audit(rows, lines, dry, offset):
    """Return measurements and public MP3-clock listening marks, never alter or reject audio."""
    records, findings = [], []
    if dry is None or not lines or len(lines) != len(rows):
        return {"measurements": records, "flagged": 0}, findings
    units = [item for unit in _units(rows, lines) if (item := _measure(unit, dry, offset))]
    references = defaultdict(list)
    for rec, key, *_ in units:
        if key and not rec["expressive"] and rec["syllables"] >= 12 and rec["method"] != "speech":
            references[key].append(rec)
    for rec, key, origin, center, weak, cluster in units:
        records.append(rec)
        rate, n = rec["syllables_per_second"], rec["syllables"]
        refs = [x["syllables_per_second"] for x in references[key] if x is not rec]
        # These are listening thresholds, not universal limits on Turkish diction.
        limit = 8.8
        if len(refs) >= 3:
            rec["reference_rate"] = median(refs)
            limit = min(limit, max(7.6, rec["reference_rate"] * 1.30))
        if rec["method"] in ("group", "speech"):
            limit += .6
        if rec["expressive"]:
            limit += 1.1
        compact = rate >= limit and n >= 12
        burst = cluster and cluster[0] <= (72 if rec["expressive"] else 80)
        if weak is not None:
            kind, center = "weak_word", weak
        elif compact and 2 <= rec["peaks"] < .55*n:
            kind = "syllable_clarity"
        elif burst:
            kind, center = "rapid_cluster", cluster[1]*HOP
        elif compact:
            kind = "speech_rate"
        else:
            continue
        rec["flag"] = kind
        line = rec["first_line"] if rec["first_line"] == rec["last_line"] else None
        findings.append({"kind": kind, "at_ms": origin + round(center/MS), "line": line,
                         "first_line": rec["first_line"], "last_line": rec["last_line"],
                         "syllables_per_second": rate})
    return {"measurements": records, "flagged": len(findings)}, findings


def rehearsal_rate(pcm, text):
    """One provisional average for a failed audition. No actor or word attribution."""
    dry = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
    row = {"start_frame": 0, "end_frame": len(dry), "line": 1, "method": "group"}
    measured = _measure([(row, {"text": text})], dry, 0)
    return measured[0]["syllables_per_second"] if measured else None
