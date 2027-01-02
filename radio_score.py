"""Original, deterministic instrumental cues and foley for local rendering."""

import hashlib
import math
from pathlib import Path
import subprocess
import wave
import numpy as np

SR = 24000
AUDIO_DIR = Path(__file__).resolve().parent / "audio"
SFX_DIR = AUDIO_DIR / "sfx"
MUSIC_DIR = AUDIO_DIR / "music"
STEM_NAMES = ("pad", "pulse", "theme", "sting_bridge", "sting_reveal", "sting_end")
TARGET_RMS = 0.085

SFX_ALIASES = {
    "steps_wood": ("footsteps",),
    "page_single": ("paper",),
}
_AMBIENCE_STEMS = {"room", "rain", "station", "harbor"}
_CONTINUOUS_TEXTURE_SFX = {"clock", "fire", "wind", "waves", "train", "elevator_ride"}

SFX_SPACE_TAPS = {
    "wood_room": (
        (0.009, 0.082, 0.044),
        (0.016, 0.038, 0.078),
        (0.024, -0.046, 0.030),
        (0.033, 0.025, -0.038),
    ),
    "stone_corridor": (
        (0.016, 0.125, 0.074),
        (0.029, 0.070, 0.116),
        (0.047, -0.076, 0.062),
        (0.068, 0.050, -0.064),
        (0.092, -0.034, 0.038),
    ),
    "exterior_open": (
        (0.034, 0.048, 0.040),
        (0.058, -0.018, 0.022),
    ),
    "harbor_open": (
        (0.054, 0.042, 0.048),
        (0.086, 0.024, -0.020),
    ),
    "small_cabin": (
        (0.004, 0.074, 0.052),
        (0.008, 0.046, 0.070),
        (0.013, -0.036, -0.030),
    ),
    "telephone": (
        (0.005, 0.024, 0.024),
    ),
}
SFX_SPACE_LPF_HZ = {
    "wood_room": 4200.0,
    "stone_corridor": 6200.0,
    "exterior_open": 3600.0,
    "harbor_open": 3200.0,
    "small_cabin": 3000.0,
    "telephone": 3100.0,
}

# opening voicing, answering voicing, unresolved cadence, pulse in seconds
PALETTES = {
    "polisiye": ((38, 45, 53, 64), (34, 41, 50, 57), (33, 40, 55, 58), 0.68),
    "dram": ((41, 48, 57, 64), (38, 45, 53, 60), (34, 41, 53, 62), 1.16),
    "macera": ((40, 47, 59, 64), (43, 50, 59, 67), (38, 45, 55, 62), 0.46),
    "gerilim": ((36, 43, 51, 61), (32, 39, 48, 58), (31, 43, 49, 56), 1.42),
    "tarih": ((38, 45, 50, 62), (36, 43, 55, 60), (33, 45, 52, 58), 0.83),
    "romantik": ((41, 48, 57, 64), (45, 52, 60, 67), (38, 45, 53, 60), 1.07),
    "korku": ((35, 42, 48, 55), (35, 41, 50, 60), (34, 41, 47, 59), 1.83),
    "fantastik": ((38, 45, 52, 61), (42, 49, 57, 64), (35, 42, 50, 57), .91),
    "komedi": ((41, 48, 57, 62), (43, 50, 59, 64), (36, 43, 52, 58), .41),
    "bilimkurgu": ((36, 43, 50, 63), (32, 39, 51, 58), (34, 41, 48, 62), .64),
}

_STEM_CACHE = {}
_MOTIF_CACHE = {}
_SFX_CACHE = {}
_MAX_MOTIF_CACHE = 96


def clear_music_cache():
    """Clear decoded stem, SFX sample, and procedural motif loop caches."""
    _STEM_CACHE.clear()
    _MOTIF_CACHE.clear()
    _SFX_CACHE.clear()


def seconds(length):
    return np.arange(round(length * SR)) / SR


def seed(*parts):
    return int.from_bytes(hashlib.sha256(str(parts).encode()).digest()[:8], "big")


def lay(dst, start, x, gain, pan=0.0):
    offset = round(start * SR)
    if offset < 0:
        x = x[-offset:]
        offset = 0
    length = min(len(dst) - offset, len(x))
    if length > 0:
        if x.ndim == 2:
            dst[offset : offset + length] += gain * x[:length]
        else:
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


def has_music_stems(themes):
    return any((MUSIC_DIR/theme/(stem+ext)).is_file()
               for theme in themes for stem in STEM_NAMES for ext in (".flac", ".wav"))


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

    def mallet(at, note, gain, pan, *, colour="felt"):
        """Soft attacks and individually damped partials for the new instrument colours."""
        if at >= bucket_length:
            return
        length, attack, harmonics = {
            "felt": (3.8, .018, ((1., 1.), (2.001, .34), (3.004, .13), (4.012, .04))),
            "glass": (4.5, .035, ((1., 1.), (2., .19), (2.76, .09), (4.07, .05))),
            "wood": (.58, .008, ((1., 1.), (1.998, .27), (3.92, .08))),
            "synth": (1.65, .09, ((1., 1.), (1.005, .53), (2., .17))),
        }[colour]
        t = seconds(min(length, bucket_length-at))
        f = math.tau * hz(note + transpose)
        wave = sum(amp * np.sin(f * ratio * t) * np.exp(-(4 + ratio) * t / length)
                   for ratio, amp in harmonics)
        wave *= (1-np.exp(-4*t/attack)) * np.clip((length-t)/.05, 0., 1.)
        lay(score, at, wave, gain, pan)

    def cushion(at, duration, chord, gain):
        """A sustained harmony leaves the short, distinct instrument attacks exposed."""
        t = seconds(duration)
        env = np.clip(np.sin(np.pi*t/duration), 0., 1.)**1.3
        for j, note in enumerate(chord):
            phase = math.tau * hz(note+transpose) * t
            for side in (-1, 1):
                shifted = phase * (1+side*.0018) + rng.uniform(-.3, .3)
                wave = np.sin(shifted)+.22*np.sin(2*shifted)+.075*np.sin(3*shifted)
                lay(score, at, env*wave, gain/(2+.48*j), side*.68)

    # The first and last cue return to the same harmony. Mid-scene phrases vary by book.
    first, second = (tension, root) if kind == "outro" else (root, answer)
    if kind == "bridge" or (kind == "underscore" and var_key % 2):
        first, second = answer, root
    accent = .72 if kind == "underscore" else 1.
    if theme == "romantik":
        strings(0, bucket_length*.71, first, .105)
        strings(bucket_length*.40, bucket_length*.60, second, .10)
        for bar, at in enumerate(np.arange(.13, bucket_length, pulse*4)):
            chord = first if bar % 2 == 0 else second
            for beat, step, volume in ((0, 0, .25), (.53, 1, .145), (1., 3, .18), (2.47, 2, .14)):
                mallet(at+beat*pulse, chord[step]+(12 if step < 2 else 0), volume*accent, (step-1.5)*.15)
    elif theme == "korku":
        # Slow beating between two low strings. No abrupt stinger during dialogue.
        strings(0, bucket_length, first[:2], .23)
        strings(bucket_length*.29, bucket_length*.71, tension[1:3], .10)
        t = seconds(bucket_length)
        phase = math.tau*hz(first[0]+transpose)*t
        swell = np.sin(np.pi*t/bucket_length)**2
        for side in (-1, 1):
            lay(score, 0, np.sin(phase+side*.98*t)*swell, .12, side*.38)
        mallet(bucket_length*.64, first[2]+12, .094*accent, .32, colour="glass")
    elif theme == "fantastik":
        cushion(0, bucket_length*.68, first, .145)
        cushion(bucket_length*.41, bucket_length*.59, second, .13)
        for bar, start in enumerate(np.arange(.14, bucket_length, 6*pulse)):
            chord = first if bar % 2 == 0 else second
            for j, step in enumerate((1, 2, 3, 2, 1)):
                at = start + (0, .72, 1.5, 3.6, 5.1)[j]*pulse
                note = chord[step]+12
                mallet(at, note, .14*accent, .33*(-1)**j, colour="glass")
                mallet(at+.29, note, .035*accent, -.33*(-1)**j, colour="glass")
    elif theme == "komedi":
        # Leave holes between the pizzicato answers for the actors' own timing.
        cushion(0, bucket_length, first[:2], .05)
        for bar, start in enumerate(np.arange(.1, bucket_length, 10*pulse)):
            chord = first if bar % 2 == 0 else second
            for beat, step, gain in ((0, 0, .28), (1.5, 2, .16), (2, 1, .2), (5.5, 3, .17)):
                mallet(start+beat*pulse, chord[step]+12, gain*accent, -.22 if step < 2 else .24, colour="wood")
                mallet(start+beat*pulse+.018, chord[step], gain*.55*accent, .05, colour="wood")
    elif theme == "bilimkurgu":
        cushion(0, bucket_length, first[:2], .115)
        for j, at in enumerate(np.arange(.08, bucket_length, pulse)):
            step = (0, 2, 1, 3, 2, 1, 3, 1)[j % 8]
            note = (first if at < bucket_length*.55 else second)[step]
            mallet(at, note+12, .112*accent, .28*math.sin(j*.9), colour="synth")
            mallet(at+.47, note+12, .034*accent, -.22, colour="synth")
    elif kind == "underscore":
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


def _find_sfx_path(name, sfx_dir=None, audio_dir=None):
    root_audio = Path(audio_dir) if audio_dir is not None else AUDIO_DIR
    if sfx_dir is not None:
        root_sfx = Path(sfx_dir)
    elif audio_dir is not None:
        root_sfx = root_audio / "sfx"
    else:
        root_sfx = SFX_DIR
    for cand in (name, *SFX_ALIASES.get(name, ())):
        for ext in ("flac", "wav"):
            p = root_sfx / f"{cand}.{ext}"
            if p.is_file():
                return p
        if cand not in _AMBIENCE_STEMS:
            for ext in ("flac", "wav"):
                p = root_audio / f"{cand}.{ext}"
                if p.is_file():
                    return p
    return None


def _decode_sfx_mono(path):
    key = (str(path), path.stat().st_mtime_ns)
    cached = _SFX_CACHE.get(key)
    if cached is not None:
        return cached.copy()
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                ch, sw, fr, nf = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
                if fr == SR and sw == 2 and ch in (1, 2):
                    raw = np.frombuffer(wf.readframes(nf), "<i2").astype(np.float32) / 32768.0
                    mono = raw if ch == 1 else raw.reshape(-1, 2).mean(axis=1)
                    _SFX_CACHE[key] = mono.astype(np.float32, copy=True)
                    return _SFX_CACHE[key].copy()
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
            "1",
            "-f",
            "f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    mono = np.frombuffer(proc.stdout, "<f4").astype(np.float32, copy=True)
    _SFX_CACHE[key] = mono
    return mono.copy()


def _condition_sfx(mono, name):
    out = np.asarray(mono, dtype=np.float32).copy()
    if len(out) == 0:
        return out
    out -= float(np.mean(out))
    n = len(out)
    fade_in = min(max(1, round(0.005 * SR)), n // 2)
    fade_out = min(max(1, round(0.035 * SR)), max(1, n // 4))
    if fade_in > 1:
        out[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    if fade_out > 1:
        out[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
    out[-1] = 0.0
    target_peak = 0.045 if name in _CONTINUOUS_TEXTURE_SFX else 0.098
    peak = float(np.max(np.abs(out)))
    if peak > 1e-6:
        out *= target_peak / peak
    return out


def _procedural_effect(name, variant=0, duration=0):
    """Physically-modeled procedural synthesis fallback for all studio foley events."""
    v_idx = int(variant) % 3
    rng = np.random.default_rng(seed(name, variant))
    pitch = (0.95, 1.0, 1.07)[v_idx]
    pace = (1.0, 1.08, 0.93)[v_idx]
    size = {
        "clock": 8.0,
        "wind": 5.0,
        "waves": 5.0,
        "train": 4.0,
        "fire": 6.0,
        "thunder": 4.0,
        "elevator_ride": 3.2,
        "chime": 2.5,
        "telephone": 2.0,
        "stairs": 2.0,
        "desk_rummage": 1.9,
        "outside_walk": 1.85,
        "steps_corridor": 1.8,
        "running": 1.8,
        "steps_gravel": 1.75,
        "steps": 1.65,
        "steps_wood": 1.65,
        "footsteps": 1.6,
        "elevator_ding": 1.6,
        "bell": 1.6,
        "door_creak_open": 1.45,
        "pages": 1.4,
        "pages_rapid": 1.35,
        "keys_jingle": 1.05,
        "drawer_wood": 1.05,
        "chair_sit": 1.05,
        "handle_rattle": 0.95,
        "knock": 0.9,
        "page_single": 0.85,
        "paper": 0.85,
        "lock_click": 0.65,
        "glass_set": 0.55,
        "glass_break": 1.03,
        "light_switch": 0.38,
    }.get(name, 1.2)
    size = min(size, duration) if duration > 0 else size
    x = np.zeros(max(16, round(size * SR)), dtype=np.float64)

    def add(at, values, amplitude):
        i = max(0, round(at * SR))
        n = min(len(x) - i, len(values))
        if n > 0:
            x[i : i + n] += amplitude * values[:n]

    def hit(at, freq, amp, d=0.12, noise=0.25):
        if d <= 0.002:
            return
        t = seconds(d)
        y = np.sin(math.tau * freq * pitch * (t + 0.00023 * (1 - np.exp(-180 * t))))
        y += 0.34 * np.sin(math.tau * freq * 1.49 * pitch * t)
        y += noise * rng.normal(size=len(t)) * np.exp(-22 * t)
        add(at, y * np.exp(-6 * t / d) * (1 - np.exp(-2600 * t)), amp)

    def burst(at, length, amp, width=20, rough=0.3):
        if length <= 0.005:
            return
        t = seconds(length)
        if len(t) < 4:
            return
        y = rng.normal(size=len(t))
        w1 = max(1, int(width))
        w2 = max(2, int(width * 6))
        y = np.convolve(y, np.ones(w1) / math.sqrt(w1), mode="same")
        y = y - np.convolve(y, np.ones(w2) / w2, mode="same")
        knots = max(4, int(60 * length))
        breath = np.interp(
            t,
            np.linspace(0, length, knots),
            rng.uniform(1 - rough, 1 + rough, knots),
        )
        add(at, y * breath * np.sin(np.pi * t / length) ** 1.8, amp)

    if name == "clock":
        for i, at in enumerate(np.arange(0.05, size, 0.5)):
            hit(at, 1920 if i % 2 else 1570, 0.65, 0.058, 0.38)
            hit(at + 0.005, 540, 0.44, 0.051)
            hit(at + 0.016, 870, 0.12, 0.072)
    elif name in ("keys", "keys_jingle", "glass", "chime", "bell", "elevator_ding", "telephone"):
        if name in ("keys", "keys_jingle"):
            count = 17 if name == "keys_jingle" else 13
            span = min(size * 0.82, 0.84 if name == "keys_jingle" else 0.69)
            for at in sorted(rng.uniform(0.02, max(0.06, span), count)):
                f_hi = rng.uniform(2550, 6400) if name == "keys_jingle" else rng.uniform(2200, 5180)
                hit(at, f_hi, rng.uniform(0.24, 0.72), rng.uniform(0.045, 0.24), 0.14)
                hit(at + 0.004, f_hi * 2.14, rng.uniform(0.08, 0.22), 0.06, 0.05)
                hit(at + 0.006, 860, 0.22, 0.05)
        elif name == "telephone":
            for start in (0, 1.04):
                for n in range(9):
                    hit(start + n * 0.056, 875 if n % 2 else 1120, 0.55, 0.27, 0.09)
        elif name == "elevator_ding":
            base = 784.0
            for multiple, gain, decay_s in ((1.0, 0.78, 0.92), (2.01, 0.34, 0.62), (2.99, 0.16, 0.38), (4.18, 0.08, 0.22)):
                hit(0.02, base * multiple, gain, max(0.12, size * decay_s), 0.02)
            hit(0.018, 2420, 0.26, 0.028, 0.12)
        else:
            base = 880 if name == "bell" else (635 if name == "chime" else 1245)
            for multiple, gain in ((1, 0.65), (2.61, 0.32), (3.83, 0.18)):
                hit(0.025, base * multiple, gain, size * 0.91, 0.04)
            hit(0.01, 320, 0.32, 0.1)
    elif name in ("letter", "pages", "pages_rapid", "page_single", "paper"):
        if name == "pages_rapid":
            step = 0.165 * pace
            onsets = np.arange(0.02, max(0.08, size - 0.18), step)
            for idx, at in enumerate(onsets):
                burst(at, 0.145 * pace, 0.48, 3, 0.88)
                burst(at + 0.055, 0.085, 0.34, 6, 0.72)
                hit(at + 0.095, 225 + (idx % 3) * 28, 0.30, 0.075, 0.42)
        else:
            onsets = [0.02] if name in ("letter", "page_single", "paper") else [0.0, 0.43, 0.79]
            for at in onsets:
                burst(at, 0.34 * pace, 0.44, 4, 0.85)
                burst(at + 0.20, 0.15, 0.36, 9, 0.76)
                hit(at + 0.265, 195, 0.45, 0.13, 0.38)
    elif name in ("running", "stairs", "steps", "steps_wood", "footsteps", "steps_gravel", "steps_corridor", "outside_walk"):
        cadence = (0.22 if name == "running" else (0.47 if name == "steps_corridor" else 0.445)) * pace
        onsets = np.arange(0.02, max(0.08, size - 0.15), cadence)
        for i, at in enumerate(onsets):
            a = rng.uniform(0.74, 1.1)
            if name == "steps_gravel":
                hit(at, 118, 0.52 * a, 0.11, 0.35)
                burst(at + 0.008, 0.125, 0.62 * a, 2, 0.95)
                for g_off in rng.uniform(0.004, 0.078, 12):
                    hit(at + float(g_off), rng.uniform(1650, 5200), rng.uniform(0.12, 0.34) * a, 0.024, 0.75)
            elif name == "steps_corridor":
                hit(at, 148 + (i % 2) * 9, 0.78 * a, 0.13, 0.18)
                hit(at + 0.006, 1180 + (i % 2) * 90, 0.64 * a, 0.036, 0.22)
                hit(at + 0.011, 2450, 0.36 * a, 0.024, 0.18)
                # Subtle corridor early slap echo inside procedural heel strike.
                hit(at + 0.024, 1120, 0.16 * a, 0.032, 0.15)
            elif name == "outside_walk":
                hit(at, 126 + (i % 2) * 8, 0.72 * a, 0.14, 0.26)
                hit(at + 0.028, 490, 0.38 * a, 0.065, 0.32)
                burst(at + 0.036, 0.11, 0.34 * a, 5, 0.78)
            elif name in ("steps_wood", "footsteps"):
                hit(at, 86 + (i % 2) * 7, 0.96 * a, 0.18, 0.20)
                hit(at + 0.014, 178, 0.56 * a, 0.11, 0.18)
                hit(at + 0.022, 360, 0.42 * a, 0.07, 0.24)
                burst(at + 0.035, 0.095, 0.15 * a, 11)
            else:
                hit(at, 110 + i * 7 if name == "stairs" else 92, a, 0.19)
                hit(at + 0.022, 275, 0.45, 0.1)
                burst(at + 0.04, 0.115, 0.16, 13)
    elif name == "elevator_ride":
        t = seconds(size)
        hum = (
            0.52 * np.sin(math.tau * 62.0 * pitch * t)
            + 0.31 * np.sin(math.tau * 124.0 * pitch * t + 0.4)
            + 0.16 * np.sin(math.tau * 186.0 * pitch * t)
            + 0.11 * np.sin(math.tau * (312.0 * pitch * t + 0.35 * np.sin(math.tau * 1.4 * t)))
        )
        add(0.0, hum, 0.46)
        for at in np.arange(0.0, size, 0.95):
            burst(at, min(1.5, size - at + 0.2), 0.24, 48, 0.35)
        for at in np.arange(0.22, max(0.3, size - 0.12), 0.84 * pace):
            hit(at, 96, 0.26, 0.14, 0.20)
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
    elif name == "lock_click":
        burst(0.015, 0.055, 0.24, 5, 0.7)
        snap_at = min(0.17 * pace, max(0.03, size * 0.42))
        hit(snap_at, 1480, 0.82, 0.028, 0.32)
        hit(snap_at + 0.004, 2920, 0.54, 0.018, 0.22)
        hit(snap_at + 0.012, 192, 0.76, 0.075, 0.24)
        hit(snap_at + 0.022, 510, 0.48, 0.048, 0.18)
    elif name == "handle_rattle":
        for idx, at in enumerate((0.025, 0.29 * pace, 0.55 * pace)):
            if at >= size - 0.04:
                break
            amp = 0.88 - 0.14 * idx
            hit(at, 335, amp, 0.068, 0.30)
            hit(at + 0.012, 840, 0.58 * amp, 0.045, 0.25)
            hit(at + 0.052 * pace, 1880, 0.46 * amp, 0.032, 0.22)
            hit(at + 0.064 * pace, 285, 0.62 * amp, 0.062, 0.24)
            burst(at + 0.01, 0.09, 0.20 * amp, 8, 0.75)
    elif name == "door_creak_open":
        hit(0.02, 610, 0.55, 0.055, 0.25)
        hit(0.052, 240, 0.48, 0.095, 0.22)
        creak_d = max(0.08, min(0.96, size - 0.14))
        tc = seconds(creak_d)
        f_creak = 305.0 + 95.0 * np.sin(math.pi * tc / max(0.08, creak_d)) + 16.0 * np.sin(88.0 * tc)
        ph = np.cumsum(f_creak * pitch) / SR
        # Slip-stick sawtooth/harmonic creak texture.
        stick = (
            np.sin(math.tau * ph)
            + 0.48 * np.sin(2.0 * math.tau * ph + 0.5)
            + 0.26 * np.sin(3.0 * math.tau * ph + 1.1)
        ) * (np.sin(math.pi * tc / max(0.08, creak_d)) ** 1.4)
        add(0.09, stick, 0.34)
        burst(0.08, creak_d, 0.14, 28, 0.85)
    elif name == "light_switch":
        hit(0.010, 620, 0.20, 0.018, 0.35)
        snap = min(0.032 * pace, max(0.015, size * 0.3))
        hit(snap, 2240, 0.92, 0.016, 0.40)
        hit(snap + 0.002, 4350, 0.56, 0.011, 0.28)
        hit(snap + 0.006, 390, 0.68, 0.038, 0.22)
    elif name == "drawer_wood":
        hit(0.02, 420, 0.46, 0.048, 0.26)
        slide_d = max(0.08, min(0.66 * pace, size - 0.12))
        burst(0.045, slide_d, 0.42, 24, 0.62)
        burst(0.06, slide_d * 0.85, 0.25, 9, 0.72)
        stop_at = min(size - 0.06, 0.05 + slide_d)
        if stop_at > 0.04:
            hit(stop_at, 148, 0.86, 0.14, 0.25)
            hit(stop_at + 0.018, 325, 0.48, 0.07, 0.20)
    elif name == "desk_rummage":
        for idx, at in enumerate(np.arange(0.02, max(0.08, size - 0.20), 0.38 * pace)):
            burst(at, 0.24, 0.38, 5 + (idx % 3) * 4, 0.85)
            if idx % 2 == 1:
                hit(at + 0.14, 480 + idx * 75, 0.34, 0.055, 0.32)
            else:
                hit(at + 0.17, 190, 0.28, 0.085, 0.35)
    elif name == "chair_sit":
        burst(0.02, min(0.34, max(0.06, size * 0.45)), 0.36, 18, 0.55)
        thump_at = min(0.14 * pace, max(0.03, size * 0.3))
        hit(thump_at, 96, 0.82, 0.19, 0.26)
        creak_d = max(0.06, min(0.44, size - thump_at - 0.05))
        if creak_d > 0.06:
            tc = seconds(creak_d)
            fc = 215.0 - 48.0 * (tc / creak_d) + 9.0 * np.sin(95.0 * tc)
            ph = np.cumsum(fc * pitch) / SR
            groan = (np.sin(math.tau * ph) + 0.42 * np.sin(2.0 * math.tau * ph)) * np.sin(math.pi * tc / creak_d) ** 1.6
            add(thump_at + 0.04, groan, 0.26)
    elif name == "glass_break":
        # A short fracture followed by many smaller, irregular shard impacts.
        hit(.011, 216, .77, .105, .48)
        burst(.002, .043, .48, 1)
        burst(.012, .15, .27, 2)
        for _ in range(102):
            at = .012 + rng.exponential(.108)
            freq = rng.uniform(1600, 6100)
            power = rng.uniform(.08, .34)*np.exp(-at*2.9)
            ring = rng.uniform(.038, .145)
            hit(at, freq, power, ring, .32)
            hit(at+.003, freq*1.19, power*.48, ring*.8, .18)
            if rng.random() < .38:
                hit(at+rng.uniform(.085, .41), freq, power*.34, ring*.74, .25)
    elif name == "glass_set":
        at = min(0.028, max(0.01, size * 0.18))
        hit(at, 172, 0.84, 0.065, 0.24)
        hit(at + 0.008, 395, 0.52, 0.048, 0.18)
        hit(at + 0.012, 1520, 0.36, min(0.26, max(0.06, size * 0.55)), 0.04)
        hit(at + 0.014, 3680, 0.18, min(0.18, max(0.05, size * 0.40)), 0.03)
    elif name == "knock":
        for idx, at in enumerate((0.025, 0.25 * pace, 0.49 * pace)):
            if at >= size - 0.04:
                break
            amp = 0.85 if idx < 2 else 0.96
            hit(at, 146, amp, 0.13, 0.28)
            hit(at + 0.012, 385, 0.58 * amp, 0.065, 0.22)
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
        at = 0.015 if name == "tap" else min(0.71, max(0.02, size - 0.05))
        hit(at, 91 if name == "door_close" else 156, 0.92, 0.26)
        hit(at + 0.028, 340, 0.57, 0.1)
        if name == "tap":
            hit(0.255 * pace, 163, 0.7, 0.2)
    else:
        raise ValueError("Geçersiz hareket sesi.")
    t = np.arange(len(x), dtype=np.float64) / SR
    span = len(x) / SR
    x *= np.minimum(1.0, np.minimum(t / 0.006, np.maximum(0.0, (span - t)) / min(0.23, max(0.02, span * 0.4))))
    x[-1] = 0.0
    target_peak = 0.045 if name in _CONTINUOUS_TEXTURE_SFX else 0.098
    x *= target_peak / max(1e-6, float(np.max(np.abs(x))))
    return x.astype(np.float32)


def _broken_glass(crack):
    """Back the fracture with a solid landing, then smaller glass strikes on the floor."""
    from radio_foley import read_sample

    sound = crack.copy()
    for cue, variant, delay, rate, level in (
            ("dish_drop", 2, .004, 1.19, .34), ("glass", 8, .015, .91, .31),
            ("glass", 6, .062, 1.26, .28), ("glass", 9, .112, 1.07, .21),
            ("glass", 5, .179, 1.35, .19), ("glass", 8, .242, 1.12, .13),
            ("glass", 9, .358, 1.4, .095), ("glass", 6, .467, 1.48, .065)):
        raw = read_sample(cue, variant)
        points = np.arange(0, len(raw), rate)
        start = round(delay*SR)
        sound[start:start+len(points)] += np.interp(points, np.arange(len(raw)), raw)*level
    return sound*(.098/np.max(abs(sound)))


def load_sfx_sample(name, sfx_dir=None, audio_dir=None, *, interruption=False):
    """Load real CC0 SFX from audio/sfx/ or audio/ (with aliases), falling back to procedural synthesis."""
    if not isinstance(name, str) or not name or name == "none":
        raise ValueError("Geçersiz hareket sesi.")
    path = _find_sfx_path(name, sfx_dir=sfx_dir, audio_dir=audio_dir)
    if (interruption and name == "knock" and sfx_dir is None and audio_dir is None
            and path in (None, AUDIO_DIR / "knock.wav")):
        # Prefer the matching in-room knock over the stock one, while preserving sfx/ overrides.
        knock = AUDIO_DIR / "actions" / "door_soft.wav"
        if knock.is_file():
            path = knock
    if path is not None:
        decoded = _decode_sfx_mono(path)
        if len(decoded):
            return _condition_sfx(decoded, name)
    if name == "door_creak_open" and sfx_dir is None and audio_dir is None:
        # A short real latch and hinge leave room for the incoming speaker.
        try:
            from radio_foley import read_sample
            latch = read_sample("open", 1)
            return _condition_sfx(latch, name)
        except (OSError, KeyError, IndexError, ValueError, wave.Error, EOFError):
            pass
    synthesized = _procedural_effect(name, variant=0)
    if name == "glass_break" and sfx_dir is None and audio_dir is None:
        try:
            return _broken_glass(synthesized)
        except (OSError, KeyError, IndexError, ValueError):
            pass  # Standalone mixes may not have the optional foley bank.
    return synthesized


def vary_sfx(mono, series="", scene=0, line=0, name="", duration=0, *, max_jitter_ms=14.0):
    """Apply deterministic ±5% speed/pitch resample + subtle micro-timing jitter so cues never repeat identically."""
    src = np.asarray(mono, dtype=np.float64)
    if len(src) < 8:
        return src.astype(np.float32)
    rng = np.random.default_rng(seed(series, scene, line, name))
    rate = float(rng.uniform(0.95, 1.05))
    n_in = len(src)
    n_out = max(16, round(n_in / rate))
    u = np.linspace(0.0, 1.0, n_out, dtype=np.float64)
    base_grid = u * (n_in - 1)
    warp_samples = float(rng.uniform(0.0035, 0.0105)) * SR
    warp_cycles = float(rng.uniform(1.0, 2.4))
    phase = float(rng.uniform(0.0, math.tau))
    warped_grid = np.clip(
        base_grid + warp_samples * np.sin(math.tau * warp_cycles * u + phase) * np.sin(math.pi * u),
        0.0,
        n_in - 1,
    )
    out = np.interp(warped_grid, np.arange(n_in, dtype=np.float64), src)

    if max_jitter_ms > 0:
        pad_frames = int(rng.integers(0, max(1, round(max_jitter_ms * SR / 1000.0)) + 1))
        if pad_frames > 0:
            out = np.pad(out, (pad_frames, 0))

    if duration > 0:
        max_frames = max(16, round(duration * SR))
        if len(out) > max_frames:
            out = out[:max_frames].copy()
            tail = min(round(0.06 * SR), max(2, len(out) // 3))
            out[-tail:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, tail, dtype=np.float64)))

    taper = min(max(2, round(0.004 * SR)), len(out) // 3)
    if taper > 1:
        out[-taper:] *= np.linspace(1.0, 0.0, taper, dtype=np.float64)
    out[-1] = 0.0
    return out.astype(np.float32)


def _damp_sfx_reflections(mono, cutoff_hz):
    n = len(mono)
    if n < 8:
        return mono.astype(np.float32, copy=True)
    pad = min(256, n)
    padded = np.pad(mono.astype(np.float64), (pad, pad))
    n_fft = 1 << len(padded).bit_length()
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    knots = [25.0, 110.0, cutoff_hz * 0.65, cutoff_hz, min(11500.0, cutoff_hz * 1.85), 11800.0]
    gains_db = [-12.0, 0.0, 0.0, -3.0, -14.0, -24.0]
    eq_db = np.interp(np.log(np.maximum(12.0, freqs)), np.log(knots), gains_db)
    response = 10.0 ** (eq_db / 20.0)
    response[0] = 0.0
    filtered = np.fft.irfft(np.fft.rfft(padded, n_fft) * response, n_fft)[pad : pad + n]
    return filtered.astype(np.float32)


# A low-passed derivative for a small time-of-arrival cue, and a separate
# high shelf for the head shadow. Both filters are centred on the input.
_T = np.arange(-16, 17, dtype=np.float64)
_SLOPE = -_T * np.exp(-.5 * (_T / (SR * .00018)) ** 2)
_SLOPE /= -np.dot(_T, _SLOPE)
_SMOOTH = np.exp(-.5 * (_T / (SR * .000064)) ** 2)
_SMOOTH /= _SMOOTH.sum()


def place_source(mono, pan, *, directional=True):
    """Place a point source along a scalar or per-sample path without moving the mono image."""
    signal = np.asarray(mono)
    p = np.clip(pan, -.95, .95)
    if np.ndim(p) and p.shape != signal.shape:
        raise ValueError("Hareket eğrisi ile sesin uzunluğu eşleşmiyor.")
    stereo = np.column_stack((signal * np.sqrt(1-p), signal * np.sqrt(1+p)))
    if not directional or len(signal) < len(_T) or not np.any(p):
        return stereo
    # A positive pan leads at the right ear. Only the low mids carry a
    # phase cue. Treble uses level alone to keep consonants clear.
    slope = np.convolve(signal, _SLOPE, mode="same")
    air = signal - np.convolve(signal, _SMOOTH, mode="same")
    side = np.clip(p, -.60, .60) * (SR * .00020 * slope + .32 * air)
    stereo[:, 0] -= side
    stereo[:, 1] += side
    return stereo


def apply_space_to_sfx(mono, space="wood_room", pan=0.0):
    """Place mono SFX into stereo with panned dry signal + damped early-reflection taps matching scene space."""
    sig = np.asarray(mono, dtype=np.float32)
    if sig.ndim == 2:
        sig = sig.mean(axis=1, dtype=np.float32)
    n = len(sig)
    if n == 0:
        return np.zeros((0, 2), dtype=np.float32)
    p = np.clip(pan, -0.95, 0.95)
    placed = place_source(sig, p, directional=space not in (None, "none", "telephone"))

    if not space or space == "none":
        return placed.astype(np.float32, copy=False)

    resolved = space if space in SFX_SPACE_TAPS else "wood_room"
    taps = SFX_SPACE_TAPS[resolved]
    max_delay = max(round(d_s * SR) for d_s, _, _ in taps)
    out = np.zeros((n + max_delay, 2), dtype=np.float32)
    out[:n] = placed

    wet = _damp_sfx_reflections(sig, SFX_SPACE_LPF_HZ.get(resolved, 4200.0))
    for idx, (delay_s, left_g, right_g) in enumerate(taps):
        at = round(delay_s * SR)
        bias_l = (1.0 - 0.25 * p) if idx == 0 else (1.0 + 0.15 * p)
        bias_r = (1.0 + 0.25 * p) if idx == 0 else (1.0 - 0.15 * p)
        out[at : at + n, 0] += (left_g * bias_l) * wet
        out[at : at + n, 1] += (right_g * bias_r) * wet
    return out


def effect(name, variant, duration=0):
    """Three deterministic performances per cue, preferring local CC0 SFX with procedural fallback."""
    if not isinstance(name, str) or not name or name == "none":
        raise ValueError("Geçersiz hareket sesi.")
    path = _find_sfx_path(name)
    if path is not None:
        base = _condition_sfx(_decode_sfx_mono(path), name)
        if len(base):
            varied = vary_sfx(base, "effect-v2", int(variant), int(variant) + 1, name, duration=duration)
            target_peak = 0.045 if name in _CONTINUOUS_TEXTURE_SFX else 0.098
            peak = float(np.max(np.abs(varied)))
            if peak > 1e-6:
                varied *= target_peak / peak
            varied[-1] = 0.0
            return varied
    return _procedural_effect(name, variant, duration=duration)
