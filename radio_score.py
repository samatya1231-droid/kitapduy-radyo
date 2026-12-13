"""Original, deterministic instrumental cues and foley for local rendering."""

import hashlib
import math
from pathlib import Path
import subprocess
import wave
import numpy as np

SR = 24000
MUSIC_DIR = Path(__file__).resolve().parent / "audio" / "music"
STEM_NAMES = ("pad", "pulse", "theme", "sting_bridge", "sting_reveal", "sting_end")
TARGET_RMS = 0.085

# opening voicing, answering voicing, unresolved cadence, pulse in seconds
PALETTES = {
    "polisiye": ((38, 45, 53, 64), (34, 41, 50, 57), (33, 40, 55, 58), 0.68),
    "dram": ((41, 48, 57, 64), (38, 45, 53, 60), (34, 41, 53, 62), 1.16),
    "macera": ((40, 47, 59, 64), (43, 50, 59, 67), (38, 45, 55, 62), 0.46),
    "gerilim": ((36, 43, 51, 61), (32, 39, 48, 58), (31, 43, 49, 56), 1.42),
    "tarih": ((38, 45, 50, 62), (36, 43, 55, 60), (33, 45, 52, 58), 0.83),
}

_STEM_CACHE = {}
_MOTIF_CACHE = {}
_MAX_MOTIF_CACHE = 96


def clear_music_cache():
    """Clear decoded stem and procedural motif loop caches."""
    _STEM_CACHE.clear()
    _MOTIF_CACHE.clear()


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


def _decode_stem_file(path):
    key = (str(path), path.stat().st_mtime_ns)
    cached = _STEM_CACHE.get(key)
    if cached is not None:
        return cached
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                ch, sw, fr, nf = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
                if fr == SR and sw == 2 and ch in (1, 2):
                    raw = np.frombuffer(wf.readframes(nf), "<i2").astype(np.float32) / 32768.0
                    stereo = np.repeat(raw[:, None], 2, axis=1) if ch == 1 else raw.reshape(-1, 2).copy()
                    _STEM_CACHE[key] = stereo
                    return stereo
        except wave.Error:
            pass
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            str(path),
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-f",
            "f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    stereo = np.frombuffer(proc.stdout, "<f4").reshape(-1, 2).copy()
    _STEM_CACHE[key] = stereo
    return stereo


def load_music_stem(theme, name, music_dir=None):
    """Load an optional real CC0 stem from audio/music/<theme>/<name>.{flac,wav}."""
    if name not in STEM_NAMES:
        return None
    root = Path(music_dir) if music_dir is not None else MUSIC_DIR
    folder = root / theme
    if not folder.is_dir():
        return None
    for ext in ("flac", "wav"):
        candidate = folder / f"{name}.{ext}"
        if candidate.is_file():
            data = _decode_stem_file(candidate)
            if len(data):
                return data
    return None


def _loop_stem(stem, target_frames, offset_ratio=0.0):
    if target_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    n = len(stem)
    if n == 0:
        return np.zeros((target_frames, 2), dtype=np.float32)
    shift = int(round(offset_ratio * n)) % n
    rolled = np.roll(stem, -shift, axis=0) if shift else stem
    if n >= target_frames:
        return rolled[:target_frames].copy()
    xf = min(SR // 2, n // 4)
    if xf < 8:
        reps = math.ceil(target_frames / n)
        return np.tile(rolled, (reps, 1))[:target_frames].copy()
    step = n - xf
    out = np.zeros((target_frames + n, 2), dtype=np.float32)
    fade_in = np.sin(np.linspace(0, math.pi / 2, xf, dtype=np.float32))[:, None]
    fade_out = np.cos(np.linspace(0, math.pi / 2, xf, dtype=np.float32))[:, None]
    pos = 0
    first = True
    while pos < target_frames:
        chunk = rolled.copy()
        if not first:
            chunk[:xf] *= fade_in
            out[pos : pos + xf] *= fade_out
        out[pos : pos + n] += chunk
        pos += step
        first = False
    return out[:target_frames].copy()


def _one_shot_stem(stem, target_frames, at_frame=0):
    out = np.zeros((target_frames, 2), dtype=np.float32)
    if at_frame >= target_frames or len(stem) == 0:
        return out
    start = max(0, at_frame)
    n = min(target_frames - start, len(stem))
    if n > 0:
        clip = stem[:n].copy()
        if n < len(stem):
            tail = min(SR // 3, n // 3)
            if tail > 1:
                clip[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)[:, None]
        out[start : start + n] += clip
    return out


def _finalize_cue(buf, target_frames):
    out = buf[:target_frames].astype(np.float32, copy=True)
    if not len(out):
        return out
    t = np.arange(target_frames, dtype=np.float32) / SR
    length = target_frames / SR
    fade_out = min(1.6, max(0.08, length * 0.35))
    edge = np.clip(t / 0.08, 0.0, 1.0) * np.clip((length - t) / fade_out, 0.0, 1.0)
    out *= edge[:, None]
    rms = float(np.sqrt(np.mean(out * out)))
    if rms > 1e-8:
        out *= TARGET_RMS / rms
    return out


def _render_from_stems(theme, series, kind, target_frames, variation, music_dir=None):
    stems = {name: load_music_stem(theme, name, music_dir) for name in STEM_NAMES}
    if not any(v is not None for v in stems.values()):
        return None
    if kind in stems and stems[kind] is not None:
        raw = (
            _one_shot_stem(stems[kind], target_frames)
            if kind.startswith("sting_")
            else _loop_stem(stems[kind], target_frames)
        )
        return _finalize_cue(raw, target_frames)

    rng = np.random.default_rng(seed(series, theme, kind, variation % 8))
    offset = float(rng.uniform(0.0, 0.75)) if kind == "underscore" else 0.0
    out = np.zeros((target_frames, 2), dtype=np.float32)
    pad, pulse, lead_theme = stems["pad"], stems["pulse"], stems["theme"]

    if kind == "intro":
        if pad is not None:
            out += 0.75 * _loop_stem(pad, target_frames)
        if lead_theme is not None:
            out += 0.90 * _loop_stem(lead_theme, target_frames)
        if pulse is not None:
            out += 0.38 * _loop_stem(pulse, target_frames)
    elif kind == "outro":
        if pad is not None:
            out += 0.78 * _loop_stem(pad, target_frames)
        if lead_theme is not None:
            out += 0.85 * _loop_stem(lead_theme, target_frames)
        if stems["sting_end"] is not None:
            at = max(0, target_frames - len(stems["sting_end"]))
            out += 0.85 * _one_shot_stem(stems["sting_end"], target_frames, at)
    elif kind in ("bridge", "reveal"):
        sting = stems["sting_reveal"] if kind == "reveal" else stems["sting_bridge"]
        if sting is not None:
            out += 0.92 * _one_shot_stem(sting, target_frames)
        if pad is not None:
            out += 0.65 * _loop_stem(pad, target_frames, offset)
        elif lead_theme is not None and sting is None:
            out += 0.70 * _loop_stem(lead_theme, target_frames, offset)
    else:
        # Underscore: breathe across variations using pad + pulse + sparse theme hints.
        v = variation % 8
        if pad is not None:
            out += 0.82 * _loop_stem(pad, target_frames, offset)
        if pulse is not None and v % 4 != 3:
            out += (0.52 if v % 2 == 0 else 0.34) * _loop_stem(pulse, target_frames, (offset + 0.25) % 1.0)
        if lead_theme is not None and (pad is None or v in (2, 6)):
            out += (0.75 if pad is None else 0.28) * _loop_stem(lead_theme, target_frames, offset)

    if float(np.max(np.abs(out))) < 1e-7:
        return None
    return _finalize_cue(out, target_frames)


def _karplus_pluck(fundamental, duration_s, rng, brightness=0.68):
    """Vectorized period-by-period Karplus-Strong felt-piano / plucked string with 1-5 kHz body."""
    n = round(duration_s * SR)
    period = max(8, round(SR / max(35.0, fundamental)))
    periods = math.ceil(n / period) + 1
    # Excitation: warm felt-hammer noise + initial fundamental pluck contour.
    burst = rng.standard_normal(period).astype(np.float64)
    kernel = np.array([0.16, 0.25, 0.18, 0.25, 0.16], dtype=np.float64)
    burst = np.convolve(burst, kernel, mode="same")
    burst += 0.55 * np.sin(np.linspace(0.0, math.tau, period, endpoint=False))
    burst -= burst.mean()
    burst /= max(1e-8, np.max(np.abs(burst)))

    # Per-period zero-phase lowpass damping so upper partials decay naturally like a real string.
    decay = 0.9965 ** (period / 100.0)
    damp = float(np.clip(0.36 * (1.0 - brightness) + 0.045, 0.04, 0.34))
    out = np.empty(periods * period, dtype=np.float64)
    cur = burst
    for idx in range(periods):
        out[idx * period : (idx + 1) * period] = cur
        smooth = 0.5 * (np.roll(cur, 1) + np.roll(cur, -1))
        cur = decay * ((1.0 - damp) * cur + damp * smooth)

    wave_out = out[:n]
    t = np.arange(n, dtype=np.float64) / SR
    # Soft felt hammer thump + crisp upper duplex harmonic in 1.2-4.5 kHz region.
    hammer = 0.16 * np.sin(math.tau * min(1900.0, fundamental * 3.0) * t) * np.exp(-55.0 * t)
    duplex = 0.14 * np.sin(math.tau * fundamental * 2.0015 * t) * np.exp(-2.4 * t)
    overtone = 0.075 * np.sin(math.tau * fundamental * 4.004 * t) * np.exp(-3.6 * t)
    attack = 1.0 - np.exp(-165.0 * t)
    return ((wave_out + hammer + duplex + overtone) * attack * np.exp(-0.55 * t)).astype(np.float32)


def _apply_string_body_formants(signal, sr=SR):
    """Wooden violoncello/viola body resonances + 1.5-3.6 kHz bridge-hill presence."""
    if len(signal) < 16:
        return signal
    n_fft = 1 << (len(signal)).bit_length()
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    knots = [20.0, 55.0, 125.0, 260.0, 520.0, 820.0, 1450.0, 2350.0, 3400.0, 4800.0, 6800.0, 10500.0]
    gains_db = [-16.0, -3.0, 2.2, 3.2, 0.6, -2.2, 2.4, 4.6, 3.1, 0.4, -7.5, -20.0]
    eq_db = np.interp(np.log(np.maximum(15.0, freqs)), np.log(knots), gains_db)
    response = (10.0 ** (eq_db / 20.0)).astype(np.float64)
    response[0] = 0.0
    shaped = np.fft.irfft(np.fft.rfft(signal.astype(np.float64), n_fft) * response, n_fft)[: len(signal)]
    return shaped.astype(np.float32)


def _synthesize_procedural_motif(theme, kind, bucket_length, transpose, var_key):
    root, answer, tension, pulse = PALETTES[theme]
    rng = np.random.default_rng(
        seed("motif-v2", theme, transpose, kind, var_key if kind == "underscore" else 0)
    )
    total_frames = round(bucket_length * SR)
    score = np.zeros((total_frames, 2), dtype=np.float32)

    def key(at, note, volume, pan):
        dur = min(5.0, max(1.2, bucket_length - at + 0.5))
        f0 = hz(note + transpose)
        bright = 0.74 if f0 < 380 else 0.62
        waves = _karplus_pluck(f0, dur, rng, brightness=bright)
        lay(score, at, waves, volume * 0.78, pan)

    def strings(at, d, notes, strength):
        if d <= 0.15:
            return
        t = seconds(d)
        env = (
            np.sin(np.pi / 2 * np.clip(t / min(d * 0.44, 2.1), 0, 1))
            * np.sin(np.pi / 2 * np.clip((d - t) / min(d * 0.4, 2.4), 0, 1))
        ) ** 1.55
        # Include an upper chamber voice (+12 semitones on top chord tone) for authentic 1-5 kHz sheen.
        voicing = (*notes, notes[-1] + 12)
        bus_l = np.zeros(len(t), dtype=np.float64)
        bus_r = np.zeros(len(t), dtype=np.float64)
        for j, n in enumerate(voicing):
            f_base = hz(n + transpose)
            max_h = min(26, max(8, int(5400.0 / f_base)))
            voice_gain = (0.26 * strength / (1 + 0.24 * j)) * (0.58 if j == len(notes) else 1.0)
            for _ in range(2):
                pan = float(rng.uniform(-0.72, 0.72))
                phase = (
                    f_base * rng.uniform(0.9968, 1.0032) * t
                    + 0.024 * np.sin(math.tau * rng.uniform(0.22, 0.48) * t + rng.uniform(0, 6))
                    + 0.0055 * np.sin(math.tau * rng.uniform(4.4, 5.8) * t + rng.uniform(0, 6))
                    + rng.random()
                )
                # Bowed slip-stick harmonic series (1/h^1.06) via 2048-point bandlimited wavetable.
                grid = np.linspace(0.0, 1.0, 2048, endpoint=False, dtype=np.float64)
                table = np.zeros(2048, dtype=np.float64)
                for h in range(1, max_h + 1):
                    amp = ((-1.0) ** (h + 1)) / (h ** 1.06)
                    table += amp * np.sin(math.tau * h * grid + rng.uniform(0, 4))
                pos_idx = np.mod(phase, 1.0) * 2048.0
                i0 = pos_idx.astype(np.int32)
                frac = pos_idx - i0
                x = table[i0] + frac * (table[(i0 + 1) & 2047] - table[i0])
                # Subtle rosin bow friction texture around 1.5-4 kHz.
                rosin = rng.standard_normal(len(t))
                rosin = np.convolve(rosin, [0.25, 0.5, 0.25], mode="same") - np.convolve(
                    rosin, np.ones(14) / 14.0, mode="same"
                )
                sig = env * (x + 0.032 * rosin) * voice_gain
                bus_l += sig * math.sqrt(1.0 - pan)
                bus_r += sig * math.sqrt(1.0 + pan)
        shaped_l = _apply_string_body_formants(bus_l)
        shaped_r = _apply_string_body_formants(bus_r)
        offset = max(0, round(at * SR))
        length_n = min(total_frames - offset, len(shaped_l))
        if length_n > 0:
            score[offset : offset + length_n, 0] += shaped_l[:length_n]
            score[offset : offset + length_n, 1] += shaped_r[:length_n]

    def sub_pulse(at, d, bass_midi, strength):
        if d <= 0.3:
            return
        low_note = bass_midi + transpose
        while low_note > 41:
            low_note -= 12
        while low_note < 29:
            low_note += 12
        f0 = hz(low_note)
        step_s = max(0.42, pulse)
        beat_dur = min(1.1, step_s * 0.92)
        tb = seconds(beat_dur)
        beat_env = (1.0 - np.exp(-95.0 * tb)) * np.exp(-3.4 * tb / max(0.35, beat_dur))
        thump = (
            np.sin(math.tau * f0 * tb)
            + 0.42 * np.sin(math.tau * 2.0 * f0 * tb)
            + 0.16 * np.sin(math.tau * 3.0 * f0 * tb)
            + 0.045 * np.sin(math.tau * 1150.0 * tb) * np.exp(-48.0 * tb)
        ) * beat_env
        pos = at + 0.08
        idx = 0
        while pos + 0.2 < at + d:
            accent = 1.0 if idx % 2 == 0 else 0.64
            lay(score, pos, thump.astype(np.float32), 0.22 * strength * accent, 0.0)
            pos += step_s * (2 if kind == "underscore" and pulse < 0.6 else 1)
            idx += 1

    if kind == "underscore":
        cycle = [root, answer, root, tension, answer, root, answer, tension]
        first, second = cycle[var_key], cycle[(var_key + 1) % 8]
        strings(0, bucket_length * 0.61, first, 0.78)
        strings(bucket_length * 0.39, bucket_length * 0.61, second, 0.74)
        sub_pulse(0, bucket_length * 0.94, first[0], 0.72 if var_key % 2 == 0 else 0.54)
        note = (first[1] + 12, first[2] + 12, first[3])[var_key % 3]
        key(bucket_length * 0.22, note, 0.52, -0.24)
        key(bucket_length * 0.22 + pulse * 2, first[2] + 12, 0.36, 0.23)
        if var_key % 3 != 1:
            key(bucket_length * 0.66, second[1] + 12, 0.42, 0.18)
    elif kind == "intro":
        strings(0, bucket_length * 0.62, root, 0.86)
        strings(bucket_length * 0.48, bucket_length * 0.52, answer, 0.64)
        sub_pulse(0.12, bucket_length * 0.88, root[0], 0.78)
        key(0.14, root[0] + 12, 0.76, -0.26)
        key(0.14 + pulse, root[1] + 12, 0.42, 0.35)
        key(0.18 + 2 * pulse, root[3] + 12, 0.36, 0.20)
        key(bucket_length * 0.54, answer[0] + 12, 0.44, -0.14)
    elif kind == "bridge":
        strings(0, bucket_length, answer, 0.72)
        sub_pulse(0.05, bucket_length * 0.82, answer[0], 0.68)
        key(0.12, answer[0] + 12, 0.52, 0.18)
        key(bucket_length * 0.42, answer[1] + 12, 0.38, -0.22)
    else:
        strings(0, bucket_length * 0.64, tension, 0.62)
        strings(bucket_length * 0.43, bucket_length * 0.57, root, 0.84)
        sub_pulse(0.1, bucket_length * 0.84, tension[0], 0.72)
        key(bucket_length * 0.58, root[0] + 12, 0.46, -0.24)
        if bucket_length > 4.2:
            key(bucket_length - 3.5, root[1] + 12, 0.64, 0.25)
            key(bucket_length - 2.85, root[3] + 12, 0.42, 0.17)

    # Decorrelated warm chamber reflections on the instruments only.
    u = seconds(1.6)
    n_fft = 1 << (len(score) + len(u)).bit_length()
    for ch in (0, 1):
        ir = rng.normal(size=len(u)) * np.exp(-2.6 * u) * (1 - np.exp(-140 * u))
        # Soft HF air absorption on reverb tail so 1-5 kHz stays clear, not splashy.
        ir = np.convolve(ir, [0.22, 0.56, 0.22], mode="same")
        ir[:560] = 0
        norm = np.linalg.norm(ir)
        if norm > 1e-9:
            ir /= norm
        score[:, ch] += (
            0.34 * np.fft.irfft(np.fft.rfft(score[:, ch], n_fft) * np.fft.rfft(ir, n_fft), n_fft)[: len(score)]
        ).astype(np.float32)
    return score


def motif(theme, series, kind, length, variation=0, music_dir=None):
    """Use one motif throughout a series, preferring drop-in CC0 stems with cached procedural fallback."""
    target_frames = round(length * SR)
    if target_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    from_stems = _render_from_stems(theme, series, kind, target_frames, variation, music_dir=music_dir)
    if from_stems is not None:
        return from_stems

    transpose = int(np.random.default_rng(seed(series, theme)).integers(-2, 3))
    var_key = (variation % 8) if kind == "underscore" else 0
    duration_bucket = max(0.5, math.ceil(length * 2.0) / 2.0)
    cache_key = (theme, duration_bucket, kind, transpose, var_key)
    raw = _MOTIF_CACHE.get(cache_key)
    if raw is None:
        raw = _synthesize_procedural_motif(theme, kind, duration_bucket, transpose, var_key)
        if len(_MOTIF_CACHE) >= _MAX_MOTIF_CACHE:
            _MOTIF_CACHE.pop(next(iter(_MOTIF_CACHE)))
        _MOTIF_CACHE[cache_key] = raw
    return _finalize_cue(raw, target_frames)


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
