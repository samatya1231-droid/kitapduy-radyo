"""Short, deterministic indoor reflections shared by actors and physical props."""

from functools import lru_cache

import numpy as np

from radio_score import SR

DOOR_SIDE = -.24
VOICE_RETURN_DB = -18.

# First diffuse arrival (ms), decay to -60 dB (s), wet gain, late cutoff (Hz).
ROOMS = {
    "stone_corridor": (42, 0.78, 0.124, 4100),
    "wood_room": (24, 0.39, 0.068, 3050),
    "hearing_room": (34, 0.64, 0.108, 3550),
    "small_cabin": (13, 0.21, 0.043, 2400),
}


@lru_cache(maxsize=len(ROOMS))
def response(space):
    """A shared centre with decorrelated sides. High frequencies die out first."""
    first, decay, _, cutoff = ROOMS[space]
    rng = np.random.default_rng(7400 + first)
    n = round(SR * decay)
    time = np.arange(n) / SR
    freq = np.fft.rfftfreq(n, 1 / SR)
    noise = np.fft.rfft(rng.standard_normal((3, n)), axis=1)
    noise *= (freq / np.maximum(freq, 220)) / np.sqrt(1 + (freq / cutoff) ** 4)
    early = np.fft.irfft(noise, n=n, axis=1)
    late = np.fft.irfft(noise / np.sqrt(1 + (freq / 1400) ** 4), n=n, axis=1)
    bright = np.exp(-time * 12 / decay)
    tail = (
        (late + bright * (early - late))
        * np.minimum(1, time / 0.012)
        * np.exp(-6.91 * time / decay)
    )
    stereo = 0.72 * tail[:1] + 0.69 * tail[1:]
    stereo /= np.linalg.norm(stereo, axis=1, keepdims=True)
    return np.pad(stereo, ((0, 0), (round(first * SR / 1000), 0)))


def reflect(out, at, dry, space, *, gain=1.0, stop=None, shared_scale=None):
    """Overlap-add a mono source into stereo. Never feed a return back into itself."""
    if space not in ROOMS or at < 0 or not len(dry) or not np.any(dry):
        return
    ir = response(space)
    count = (
        min(
            len(out),
            stop if stop is not None else len(out),
            at + len(dry) + ir.shape[1] - 1,
        )
        - at
    )
    if count < 2:
        return
    size = 1 << (SR + ir.shape[1] - 2).bit_length()
    step = size - ir.shape[1] + 1
    kernel = np.fft.rfft(ir, n=size, axis=1)
    wet = np.zeros((count, 2), np.float32)
    for a in range(0, min(count, len(dry)), step):
        part = np.fft.rfft(dry[a : a + step], n=size)
        n = min(size, count - a)
        wet[a : a + n] += np.fft.irfft(part * kernel, n=size, axis=1)[:, :n].T
    wet[:round(ROOMS[space][0] * SR / 1000)] = 0
    # Bound the return even for low voices that coincide with a strong room mode.
    power = float(np.sum(wet**2)) / 2
    scale = min(1.0, np.sqrt(float(np.sum(dry**2)) / max(1e-12, power)))
    if shared_scale is not None:
        # Use a common return for the whole exchange, retaining a safety cap
        # for a take that excites a particularly strong room resonance.
        scale = min(shared_scale, 1.25*scale)
    fade = min(count // 2, round(0.032 * SR))
    wet[-fade:] *= np.linspace(1, 0, fade)[:, None]
    out[at : at + count] += wet * (scale * gain * ROOMS[space][2])


def limit_voice_return(wet, direct):
    """Cap the sum of both rooms, early taps and late decay against the voice at the listener."""
    # A quiet first phrase should not borrow the energy of a later loud reply.
    # Give the natural decay a short memory instead of gating it on every pause.
    size = round(.24*SR)
    starts = np.arange(0, len(wet), size)

    def energy(signal):
        return np.einsum("ij,ij->i", signal, signal, dtype=np.float64)

    voice = np.add.reduceat(np.pad(energy(direct), (0, len(wet)-len(direct))), starts)
    echo = np.add.reduceat(energy(wet), starts)
    ratio = 10.**(VOICE_RETURN_DB/10)
    reference = voice.copy()
    for i in range(1, len(reference)):
        reference[i] = max(reference[i], .16*reference[i-1])
    gains = np.ones(len(starts))
    loud = echo > ratio*reference
    gains[loud] = np.sqrt(ratio*reference[loud]/echo[loud])
    if np.any(loud):
        # Both ends of each ramp are at or below that block's allowed gain.
        edges = np.r_[gains[0], np.minimum(gains[:-1], gains[1:]), gains[-1]]
        envelope = np.interp(np.arange(len(wet)), np.r_[starts, len(wet)], edges)
        wet *= envelope[:, None]
    power = float(energy(wet).sum())
    speech = float(voice.sum())
    if power > ratio*speech:
        wet *= np.sqrt(ratio*speech/power)
        power = ratio*speech
    return {"ceiling_db": VOICE_RETURN_DB,
            "relative_db": round(float(10*np.log10(power/speech)), 2) if power and speech else None,
            "limited": bool(np.any(loud) or echo.sum() > ratio*speech)}


def recede(signal, start, end):
    """Send consecutive footsteps down the same route, keeping heel attacks intact."""
    t = np.linspace(0.0, 1.0, len(signal))
    travel = 1 - (1 - t) ** 1.6
    x = np.clip(start + travel * (end - start), -0.69, 0.69)
    # The recording already loses weight towards its end.
    soft = (
        np.convolve(signal, np.array([1, 4, 6, 4, 1]) / 16, mode="same")
        if len(signal) >= 5
        else signal
    )
    mono = (signal + 0.78 * travel * (soft - signal)) * (1.15 - 0.36 * travel)
    return mono, x


def holds(rows, gaps):
    """Leave air around a discovery. Never attenuate the actor or the prop."""
    waiting = {g.line for g in gaps if g.response == "suspense"}
    last = -10 * SR
    for i, row in enumerate(rows):
        if row.get("_overlap") or row.get("action_frame") == "reported":
            continue
        if row.get("rest"):
            rest = row["rest"]
            at = row["start_frame"] + round(SR*rest["start_ms"]/1000)
            a = max(row["start_frame"], at-round(.24*SR))
            b = min(row["end_frame"], at+round((rest["duration_ms"]/1000+.38)*SR))
            row["_holds"] = (rest["kind"], a, b)
            last = b
            continue
        if i and row["line"] in waiting:
            a = rows[i - 1]["end_frame"]
            b = row["start_frame"] - round(0.99 * SR)
            if b - a >= 0.25 * SR:
                row["_holds"] = ("waiting", a, b)
                last = b
                continue
        for beat in row.get("_turns", ()):
            kind = beat["kind"]
            if kind not in ("stillness", "doubt", "impact") or beat["choice"] not in (
                "pause",
                "question",
            ):
                continue
            start = max(row["start_frame"], beat["at"] - round(0.10 * SR))
            end = min(row["end_frame"], start + round(1.3 * SR))
            if start - last >= 7 * SR and end - start >= 0.30 * SR:
                row["_holds"] = (kind, start, end)
                last = end
                break


def quieten(bus, rows, lead=0):
    """Taper only the background layer, retaining room tone through a pause."""
    for row in rows:
        if "_holds" not in row:
            continue
        kind, start, end = row["_holds"]
        a, b = max(0, start + lead), min(len(bus), end + lead)
        if b <= a:
            continue
        n = b - a
        t = np.linspace(0.0, 1.0, n, dtype=np.float32)
        depth = 0.83 if kind in ("waiting", "stillness") else 0.65
        ramp = np.minimum(1.0, np.minimum(t / 0.26, (1 - t) / 0.39))
        env = 1.0 - depth * (0.5 - 0.5 * np.cos(np.pi * ramp))
        bus[a:b] *= env if bus.ndim == 1 else env[:, None]
