"""Original, deterministic instrumental cues and foley for local rendering."""

import hashlib
import math
import numpy as np

SR = 24000
# opening voicing, answering voicing, unresolved cadence, pulse in seconds
PALETTES = {
    "polisiye": ((38, 45, 53, 64), (34, 41, 50, 57), (33, 40, 55, 58), 0.68),
    "dram": ((41, 48, 57, 64), (38, 45, 53, 60), (34, 41, 53, 62), 1.16),
    "macera": ((40, 47, 59, 64), (43, 50, 59, 67), (38, 45, 55, 62), 0.46),
    "gerilim": ((36, 43, 51, 61), (32, 39, 48, 58), (31, 43, 49, 56), 1.42),
    "tarih": ((38, 45, 50, 62), (36, 43, 55, 60), (33, 45, 52, 58), 0.83),
}


def seed(*parts):
    return int.from_bytes(hashlib.sha256(str(parts).encode()).digest()[:8], "big")


def seconds(length):
    return np.arange(round(length * SR)) / SR


def lay(dst, start, x, gain, pan=0.0):
    offset = round(start * SR)
    if offset < 0:
        x = x[-offset:]
        offset = 0
    length = min(len(dst) - offset, len(x))
    if length > 0:
        dst[offset : offset + length] += gain * x[:length, None] * np.sqrt([1 - pan, 1 + pan])


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def motif(theme, series, kind, length, variation=0):
    """Use one motif throughout a series, with distinct entrance and closing arrangements."""
    root, answer, tension, pulse = PALETTES[theme]
    rng = np.random.default_rng(seed(series, theme))
    transpose = int(rng.integers(-2, 3))
    if kind == "underscore":
        rng = np.random.default_rng(seed(series, theme, variation, "underscoring"))
    score = np.zeros((round(length * SR), 2), dtype=np.float32)

    def key(at, note, volume, pan):
        t = seconds(5)
        fundamental = hz(note + transpose)
        waves = np.zeros_like(t)
        for h, strength in enumerate((1, 0.45, 0.13, 0.16, 0.05, 0.037, 0.024, 0.01), 1):
            phase = math.tau * (
                fundamental * h * (1 + 0.000105 * h * h) * t + 0.007 * h * (1 - np.exp(-16 * t))
            )
            waves += (
                strength * (np.sin(phase) + 0.61 * np.sin(phase * 1.0019)) * np.exp(-(1.04 + h * 0.36) * t)
            )
        waves += rng.standard_normal(len(t)) * 0.012 * np.exp(-35 * t)
        lay(score, at, waves * (1 - np.exp(-130 * t)), volume, pan)

    def strings(at, d, notes, strength):
        t = seconds(d)
        env = (
            np.sin(np.pi / 2 * np.clip(t / min(d * 0.48, 2.3), 0, 1))
            * np.sin(np.pi / 2 * np.clip((d - t) / min(d * 0.4, 2.5), 0, 1))
        ) ** 1.7
        for j, n in enumerate(notes):
            for _ in range(3):
                pan = rng.uniform(-0.72, 0.72)
                phase = (
                    hz(n + transpose) * rng.uniform(0.997, 1.003) * t
                    + 0.026 * np.sin(math.tau * rng.uniform(0.22, 0.48) * t + rng.uniform(0, 6))
                    + 0.006 * np.sin(math.tau * rng.uniform(4.2, 5.6) * t)
                    + rng.random()
                )
                x = np.zeros_like(t)
                for h, value in enumerate((1, 0.52, 0.17, 0.14, 0.064, 0.045), 1):
                    x += value * np.sin(math.tau * h * phase + rng.uniform(0, 4))
                lay(score, at, env * x, 0.29 * strength / (1 + 0.28 * j), pan)

    if kind == "underscore":
        # Keep the key and instruments of the main theme under the dialogue.
        cycle = [root, answer, root, tension, answer, root, answer, tension]
        first, second = cycle[variation % 8], cycle[(variation + 1) % 8]
        strings(0, length * .61, first, .79)
        strings(length * .39, length * .61, second, .74)
        note = (first[1]+12, first[2], first[3])[variation % 3]
        key(length * .24, note, .47, -.23)
        key(length * .24 + pulse * 2, first[2], .31, .23)
        if variation % 3 != 1:
            key(length * .68, second[1]+12, .38, .18)
    elif kind == "intro":
        strings(0, length * 0.62, root, 0.85)
        strings(length * 0.48, length * 0.52, answer, 0.61)
        key(0.14, root[0] + 12, 0.74, -0.26)
        key(0.14 + pulse, root[1] + 12, 0.3, 0.35)
        key(0.18 + 2 * pulse, root[3], 0.27, 0.2)
        key(length * 0.54, answer[0] + 12, 0.35, -0.14)
    elif kind == "bridge":
        strings(0, length, answer, 0.65)
        key(length * 0.4, answer[1] + 12, 0.26, -0.22)
    else:
        strings(0, length * 0.64, tension, 0.59)
        strings(length * 0.43, length * 0.57, root, 0.82)
        key(length * 0.6, root[0] + 12, 0.38, -0.24)
        key(length - 3.5, root[1] + 12, 0.62, 0.25)
        key(length - 2.85, root[3], 0.35, 0.17)

    # Decorrelated reflections on the instruments. Never add room echo to the dialogue.
    n = 2 ** (len(score) + 2 * SR).bit_length()
    u = seconds(2)
    for ch in (0, 1):
        ir = rng.normal(size=len(u)) * np.exp(-2.3 * u) * (1 - np.exp(-125 * u))
        ir[:720] = 0
        ir /= np.linalg.norm(ir)
        score[:, ch] += (
            0.38 * np.fft.irfft(np.fft.rfft(score[:, ch], n) * np.fft.rfft(ir, n), n)[: len(score)]
        )
    t = seconds(length)
    score *= (np.clip(t / 0.08, 0, 1) * np.clip((length - t) / 1.6, 0, 1))[:, None]
    score *= 0.0175 / max(1e-8, np.sqrt(np.mean(score**2)))
    return score


def effect(name, variant, duration=0):
    """Three deterministic performances per cue. Synthesis only, no network calls."""
    rng = np.random.default_rng(seed(name, variant))
    pitch = (0.95, 1.0, 1.07)[variant]
    pace = (1.0, 1.08, 0.93)[variant]
    size = {
        "clock": 8.0,
        "wind": 5.0,
        "waves": 5.0,
        "train": 4.0,
        "fire": 6.0,
        "thunder": 4.0,
        "telephone": 2.0,
        "stairs": 2.0,
        "steps": 1.65,
        "running": 1.8,
        "pages": 1.4,
        "chime": 2.5,
    }.get(name, 1.2)
    size = min(size, duration) if duration > 0 else size
    x = np.zeros(round(size * SR))

    def add(at, values, amplitude):
        i = round(at * SR)
        n = min(len(x) - i, len(values))
        if n > 0:
            x[i : i + n] += amplitude * values[:n]

    def hit(at, freq, amp, d=0.12, noise=0.25):
        t = seconds(d)
        y = np.sin(math.tau * freq * pitch * (t + 0.00023 * (1 - np.exp(-180 * t))))
        y += 0.34 * np.sin(math.tau * freq * 1.49 * pitch * t)
        y += noise * rng.normal(size=len(t)) * np.exp(-22 * t)
        add(at, y * np.exp(-6 * t / d) * (1 - np.exp(-2600 * t)), amp)

    def burst(at, length, amp, width=20, rough=0.3):
        t = seconds(length)
        y = rng.normal(size=len(t))
        y = np.convolve(y, np.ones(width) / np.sqrt(width), mode="same")
        y = y - np.convolve(y, np.ones(width * 6) / (width * 6), mode="same")
        breath = np.interp(
            t,
            np.linspace(0, length, max(4, int(60 * length))),
            rng.uniform(1 - rough, 1 + rough, max(4, int(60 * length))),
        )
        add(at, y * breath * np.sin(np.pi * t / length) ** 1.8, amp)

    if name == "clock":
        for i, at in enumerate(np.arange(0.05, size, 0.5)):
            hit(at, 1920 if i % 2 else 1570, 0.65, 0.058, 0.38)
            hit(at + 0.005, 540, 0.44, 0.051)
            hit(at + 0.016, 870, 0.12, 0.072)
    elif name in ("keys", "glass", "chime", "telephone"):
        if name == "keys":
            for at in sorted(rng.uniform(0.04, 0.69, 13)):
                hit(at, rng.uniform(2200, 5180), rng.uniform(0.2, 0.65), rng.uniform(0.04, 0.28), 0.16)
                hit(at + 0.006, 820, 0.25, 0.053)
        elif name == "telephone":
            for start in (0, 1.04):
                for n in range(9):
                    hit(start + n * 0.056, 875 if n % 2 else 1120, 0.55, 0.27, 0.09)
        else:
            base = 635 if name == "chime" else 1245
            for multiple, gain in ((1, 0.65), (2.61, 0.32), (3.83, 0.18)):
                hit(0.03, base * multiple, gain, size * 0.91, 0.04)
            hit(0.01, 320, 0.32, 0.1)
    elif name in ("letter", "pages"):
        for at in [0] if name == "letter" else [0, 0.43, 0.79]:
            burst(at, 0.36 * pace, 0.42, 4, 0.85)
            burst(at + 0.22, 0.15, 0.36, 9, 0.76)
            hit(at + 0.285, 195, 0.45, 0.13, 0.38)
    elif name in ("running", "stairs", "steps"):
        for i, at in enumerate(np.arange(0.01, size - 0.17, (0.22 if name == "running" else 0.445) * pace)):
            a = rng.uniform(0.7, 1.1)
            hit(at, 110 + i * 7 if name == "stairs" else 92, a, 0.19)
            hit(at + 0.022, 275, 0.45, 0.1)
            burst(at + 0.04, 0.115, 0.16, 13)
    elif name in ("fire", "wind", "thunder", "waves", "train"):
        for at in np.arange(-1.8, size, 1.1):
            burst(max(0, at), 2.3, rng.uniform(0.12, 0.42), 200 if name == "thunder" else 96)
        if name == "fire":
            for at in rng.uniform(0, size, 70):
                hit(at, rng.uniform(460, 2600), rng.uniform(0.16, 0.68), rng.uniform(0.016, 0.058), 0.85)
        elif name == "waves":
            for at in (0, 2.2):
                burst(at, 2.1, 0.32, 9, 0.5)
        elif name == "thunder":
            hit(0.085, 45, 1.3, 0.95, 0.65)
            for at in rng.uniform(0.04, 2.2, 14):
                hit(at, rng.uniform(36, 63), 0.49, 1.43, 0.14)
        elif name == "train":
            for at in np.arange(0.09, size, 0.66):
                hit(at, 146, 0.85, 0.22)
                hit(at + 0.13, 96, 0.67, 0.22)
    elif name in ("door_open", "door_close", "chair", "drawer", "tap"):
        if name != "tap":
            t = seconds(0.64)
            f = (250 if name == "chair" else 380) + 45 * np.sin(t * 6) + 4 * np.sin(t * 121)
            add(0.11, np.sin(math.tau * np.cumsum(f * pitch) / SR) * np.sin(t * np.pi / 0.64) ** 3, 0.13)
            burst(0.03, 0.72, 0.15, 34, 0.92)
        if name in ("drawer", "chair"):
            burst(0.18, 0.53, 0.3, 41, 0.5)
        if name == "door_open":
            hit(0, 575, 0.6, 0.09)
            hit(0.079, 250, 0.61, 0.16)
        at = 0.015 if name == "tap" else 0.71
        hit(at, 91 if name == "door_close" else 156, 0.92, 0.26)
        hit(at + 0.028, 340, 0.57, 0.1)
        if name == "tap":
            hit(0.255 * pace, 163, 0.7, 0.2)
    else:
        raise ValueError("Geçersiz hareket sesi.")
    t = seconds(size)
    x *= np.minimum(1, np.minimum(t / 0.006, (size - t) / min(0.23, size * 0.4)))
    x *= (0.045 if name in ("clock", "fire", "wind", "waves", "train") else 0.098) / max(
        1e-6, np.max(np.abs(x))
    )
    return x
