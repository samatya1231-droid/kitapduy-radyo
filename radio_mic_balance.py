"""Match adjacent dry takes of one character, without pitch shifts or spatial processing."""

import numpy as np

import radio_timbre
from radio_identity import brightness, speech_bands
from radio_score import SR


def _neutral(row):
    m = row.get("measure") or {}
    return (
        radio_timbre.eligible(row)
        and "pitch" in m
        and m["level"] > -39
        and m["silence_s"] < 1.9
        and row.get("space") != "telephone"
        and not any(
            row.get(field)
            for field in (
                "projection",
                "physical_beat",
                "ambient_voice",
                "dialogue_contrast",
                "_attention",
                "_disguise",
                "_directed_motion",
                "sound_reply",
            )
        )
        and (row.get("motion") or {}).get("kind") in (None, "still")
    )


def _consistent(first, second, direction):
    # Consonants can briefly dominate the high band. Require a broad change
    # that persists through at least two independent thirds of each reading.
    x, y = speech_bands(first), speech_bands(second)
    if (
        x is None
        or y is None
        or min(*x, *y) < 1e-5
        or np.min(direction * 10 * np.log10(y / x)) < 3
    ):
        return False
    votes = 0
    for left, right in zip(np.array_split(first, 3), np.array_split(second, 3)):
        a, b = speech_bands(left, SR), speech_bands(right, SR)
        if a is not None and b is not None:
            db = 10 * np.log10((b.sum() + 1e-12) / (a.sum() + 1e-12))
            votes += int(direction * db >= 3.0)
    return votes >= 2


def _shape(x, gain, eq):
    # A single smooth curve for the whole take. Ease out above the
    # intelligibility band and leave the de-esser downstream.
    shape = np.array([0.0, 0.0, -0.10, -0.05, 0.70, 1.0, 1.0, 0.85, 0.38, 0.0])
    y = eq(x, [20, 190, 510, 1050, 1950, 2800, 4700, 6200, 8300, 11000], shape * gain)
    if y.shape != x.shape or not np.isfinite(y).all():
        return None
    original = radio_timbre.level(x)
    trial = radio_timbre.level(y)
    if trial is None or original is None:
        return None
    y = y * min(
        10 ** ((original - trial) / 20),
        max(0.96, np.max(abs(x))) / max(1e-9, np.max(abs(y))),
    )
    # Exact original samples at each join, including cut consonants.
    ramp = np.sin(np.linspace(0, np.pi / 2, SR // 40)) ** 2
    for a, b in ((x, y), (x[::-1], y[::-1])):
        b[: len(ramp)] = a[: len(ramp)] + ramp * (b[: len(ramp)] - a[: len(ramp)])
    level = radio_timbre.level(y)
    if (
        level is None
        or abs(level - original) > 0.45
        or not np.isfinite(y).all()
        or np.max(abs(y)) > max(0.961, np.max(abs(x)) + 0.001)
    ):
        return None
    return y


def match(rows, checks, prepare, eq):
    """Apply a pair atomically. Check the residual after the usual cast EQ."""
    prepared, changed = {}, set()
    for check in checks:
        if check["kind"] != "color" or check.get("estimated"):
            continue
        i, j = check["anchor"] - 1, check["line"] - 1
        left, right = rows[i], rows[j]
        if (
            i in changed
            or j in changed
            or not _neutral(left)
            or not _neutral(right)
            or left["group"] == right["group"]
            or left["end_frame"] > right["start_frame"]
            or any(
                left.get(k) != right.get(k)
                for k in ("name", "mode", "scene", "space", "ambience")
            )
        ):
            continue
        for index in (i, j):
            if index not in prepared:
                prepared[index] = prepare(index)
        x, y = prepared[i], prepared[j]
        a, b = brightness(x), brightness(y)
        if a is None or b is None or not 4.5 <= abs(b - a) <= 12:
            continue
        direction = np.sign(b - a)
        if not _consistent(x, y, direction):
            continue
        # Prefer easing an overly bright take to boosting hiss on a dull one.
        for amount in (1.0, 0.65):
            delta = direction * (abs(b - a) - 1.5) / 2
            gains = [float(np.clip(g, -3.0, 2.45) * amount) for g in (delta, -delta)]
            u, v = _shape(x, gains[0], eq), _shape(y, gains[1], eq)
            if u is None or v is None:
                continue
            p, q = brightness(u), brightness(v)
            if (
                p is None
                or q is None
                or not 0 <= direction * (q - p) <= abs(b - a) - 1.5
            ):
                continue
            check["mic_balance"] = {
                "before_db": round(abs(b - a), 2),
                "after_db": round(abs(q - p), 2),
                "eq_db": [round(g, 2) for g in gains],
            }
            prepared[i], prepared[j] = u, v
            changed.update((i, j))
            break
    return prepared
