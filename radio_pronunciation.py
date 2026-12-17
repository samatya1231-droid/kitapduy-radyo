"""Conservative, offline listening cues for a Turkish ş that sounds like s."""

import re

import numpy as np

from radio_score import SR


def frication(signal):
    """Map unvoiced bursts to active speech time (exclude long pauses)."""
    hop, win = SR // 100, SR // 50
    frames = np.lib.stride_tricks.sliding_window_view(signal, win)[::hop]
    power = np.abs(np.fft.rfft(frames * np.hanning(win), axis=1)) ** 2
    # 50 Hz bins at 24 kHz. Exclude bass, voiced vowels and very faint noise.
    low = power[:, :35].sum(axis=1)
    middle = power[:, 35:109].sum(axis=1)
    high = power[:, 109:218].sum(axis=1)
    energy = low + middle + high
    gate = max(0.04, 0.001 * float(energy.max()))
    speech = energy > gate
    clock = np.cumsum(speech)
    hiss = np.flatnonzero(speech & (middle + high > 3 * low))
    for run in np.split(hiss, np.flatnonzero(np.diff(hiss) > 2) + 1):
        if len(run) < 3:
            continue
        strength = 10 * np.log10((high[run].sum() + 1e-9) / (middle[run].sum() + 1e-9))
        instant = run[len(run) // 2]
        yield (
            int(run[0]) * 10,
            int(run[-1]) * 10 + 20,
            float(strength),
            clock[instant] / clock[-1],
        )


def suspects(signal, text):
    """Approximate alignment only. Skip ambiguous neighbours, never reject a take."""
    text = text.lower()
    if (
        "ş" not in text
        or not 0.4 * SR <= len(signal) <= 35 * SR
        or re.search(r"\d", text)
    ):
        return []
    tokens = list(re.finditer(r"[a-zçğıöşüâîû]+", text))
    letters = "".join(token.group() for token in tokens)
    if not 6 <= len(letters) <= 400:
        return []
    bursts = [
        (a, b, score, pos * len(letters)) for a, b, score, pos in frication(signal)
    ]
    hits = []
    offset = 0
    for token in tokens:
        word = token.group()
        for index, letter in enumerate(word):
            if letter != "ş":
                continue
            expected = offset + index + 0.5
            candidates = [
                (a, b, db, x) for a, b, db, x in bursts if abs(x - expected) <= 2.0
            ]
            if len(candidates) != 1:
                continue
            a, b, db, x = candidates[0]
            if b - a < 60 or db < 11:
                continue
            if (
                index == 0
                and offset
                and re.search(r"[.!?…][\s“”«»\"'-]*$", text[: token.start()])
            ):
                # A word-initial ş after a sentence break needs an acoustic
                # boundary. Otherwise the hit can be an s in the previous clause.
                before = signal[max(0, a - 100) * 24 : max(0, a - 10) * 24]
                if len(before) < 60 * 24 or np.std(before) > 0.12 * np.std(
                    signal[a * 24 : b * 24]
                ):
                    continue
            if any(
                abs(i + 0.5 - x) < abs(expected - x) + 1.6
                for i, c in enumerate(letters)
                if c in "szçc"
            ):
                continue
            if any(abs(p - expected) < 4 and ratio < 3 for _, _, ratio, p in bursts):
                continue
            hits.append({"start_ms": a, "end_ms": b, "word": word})
        offset += len(word)
    return hits


def check(signal, rows, lines):
    """Only measure reliable cuts of dry speech. Never analyze ambience or a composite."""
    found = []
    for row, line in zip(rows, lines, strict=True):
        if row.get("_overlap") or row["boundary"] not in ("tek", "ayrı"):
            continue
        a, b = row["start_frame"], row["end_frame"]
        for hit in suspects(signal[a:b], line["text"]):
            found.append({"line": row["line"], **hit})
    return found


def summarize(before, after, edits):
    """A review splice must actually cover the suspect sound to count as resolved."""
    reviewed = []
    for hit in before:
        i, a, b = hit["line"], hit["start_ms"], hit["end_ms"]
        covered = any(
            e["target"]["line"] == i
            and e["target"]["start_ms"] <= a
            and b <= e["target"]["end_ms"]
            for e in edits
        )
        if covered and not any(
            h["line"] == i and h["start_ms"] < b + 80 and h["end_ms"] > a - 80
            for h in after
        ):
            reviewed.append({**hit, "state": "rechecked"})
    return reviewed + [{**hit, "state": "listen"} for hit in after]
