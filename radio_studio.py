"""Remix an approved episode, without model calls or API keys."""

import argparse
import hashlib
import json
import math
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from radio_profiles import (
    DURING_CONTINUOUS_EVENTS,
    EVENTS,
    THEMES,
    apply_production_cues,
    validate_production_settings,
)
from radio_score import (
    SR,
    TARGET_RMS,
    apply_space_to_sfx,
    effect,
    lay,
    load_sfx_sample,
    motif,
    seed,
    vary_sfx,
)
from radio_listen import analyze, review, split_turns
from radio_tone import AMBIENCE_TO_SPACE, direct, local_references
from radio_voice import read_profiles
from radio_player import player

AUDIO_DIR = Path(__file__).resolve().parent / "audio"
AMBIENCE = {"room", "rain", "station", "harbor"}
CUE_TAIL = {"bell": 0.86, "knock": 0.18, "footsteps": 0.21, "paper": 0.18}
CONTINUOUS_EVENTS = {"clock", "fire", "wind", "waves", "train", "elevator_ride"}
DURING_CONTINUOUS = frozenset(DURING_CONTINUOUS_EVENTS)


def write(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _demux_args(path):
    fmt = {".mp3": "mp3", ".flac": "flac", ".wav": "wav"}.get(Path(path).suffix.lower())
    return ["-f", fmt] if fmt else []


def audio(path):
    process = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            *_demux_args(path),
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
    return np.frombuffer(process.stdout, "<f4").reshape(-1, 2).copy()


def mono_audio(path):
    process = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            *_demux_args(path),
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
    return np.frombuffer(process.stdout, "<f4").copy()


def export(path, stereo):
    """Keep dynamics intact with a two-pass loudness target and measure the encoded copy."""
    with TemporaryDirectory(dir=path.parent) as work:
        temp = Path(work) / "stereo.pcm"
        stereo.astype("<f4", copy=False).tofile(temp)
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-y",
            "-f",
            "f32le",
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-i",
            str(temp),
        ]
        target = "loudnorm=I=-16:TP=-2:LRA=11"

        def measure(args):
            log = subprocess.run(
                [*args, "-af", target + ":print_format=json", "-f", "null", "-"],
                check=True,
                capture_output=True,
            ).stderr.decode("utf8", "replace")
            return json.loads(log[log.rindex("{") : log.rindex("}") + 1])

        stats = measure(cmd)
        values = {
            "measured_I": "input_i",
            "measured_TP": "input_tp",
            "measured_LRA": "input_lra",
            "measured_thresh": "input_thresh",
            "offset": "target_offset",
        }
        if not all(math.isfinite(float(stats[v])) for v in values.values()):
            raise ValueError("Miks düzeyini ölçmek için temiz bir kayıt gerekli.")
        chain = target + ":linear=true" + "".join(f":{k}={float(stats[v])}" for k, v in values.items())
        subprocess.run(
            [
                *cmd,
                "-v",
                "error",
                "-af",
                chain,
                "-ar",
                "48000",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "224k",
                "-metadata",
                "artist=KitapDuy Radyo Tiyatrosu",
                str(path),
            ],
            check=True,
        )
        result = measure(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path)])
        return {"LUFS": float(result["input_i"]), "dBTP": float(result["input_tp"])}


def timeline(script, meta, signal):
    """Map every spoken line to the base recording, preserving exact spans when available."""
    lines = [x for scene in script["scenes"] for x in scene["lines"]]
    rows, prev_start, prev_end = [], 0, 0
    max_overlap = round(0.25 * SR)
    if meta["sample_rate"] != SR:
        raise ValueError("Zaman çizelgesi 24 kHz olmalı.")
    for k, take in enumerate(meta["takes"], 1):
        count = take["count"]
        group = lines[len(rows) : len(rows) + count]
        min_start = 0 if k == 1 else max(prev_start, prev_end - max_overlap)
        if (
            not 1 <= count <= 6
            or count != len(group)
            or not min_start <= take["start"] < take["end"] <= len(signal)
        ):
            raise ValueError("Kayıt aralığı sesle eşleşmiyor.")
        prev_start, prev_end = take["start"], take["end"]
        scene_cfg = script["scenes"][take["scene"] - 1]
        for line, (a, b, quality) in zip(group, split_turns(signal, take, group)):
            n = len(line["text"].split())
            row = {
                "line": len(rows) + 1,
                "group": k,
                "scene": take["scene"],
                "name": line.get("character") or line.get("speaker", "N"),
                "mode": "narration" if line.get("speaker") == "N" else line.get("perspective", "scene"),
                "ambience": scene_cfg.get("ambience", "none"),
                "start_frame": a,
                "end_frame": b,
                "boundary": quality,
                "start_ms": round(1000 * a / SR),
                "end_ms": round(1000 * b / SR),
                "words": n,
                "measure": analyze(signal[a:b], n),
                "after": line.get("after", "none"),
                "before": line.get("before", "none"),
                "during": line.get("during", "none"),
            }
            if scene_cfg.get("space"):
                row["space"] = scene_cfg["space"]
            rows.append(row)
    if not rows or len(rows) != len(lines):
        raise ValueError("Kayıt ve replik sayısı uyuşmuyor.")
    return rows


def balance(base, takes, rows):
    # Gain changes occur across take boundaries, never mid-syllable.
    by_role = {}
    for r in rows:
        if r["measure"] and r["boundary"] != "tahmini" and r["words"] >= 4:
            by_role.setdefault(r["name"], []).append(r["measure"]["level"])
    centers = {k: float(np.median(v)) for k, v in by_role.items()}
    levels = []
    for a in takes:
        data = base[a["start"] : a["end"]].mean(axis=1)
        frames = max(1, min(len(data), SR // 10))
        power = (data[: len(data) // frames * frames].reshape(-1, frames) ** 2).mean(axis=1)
        active = power[power > max(1e-5, power.max() * 0.002)]
        levels.append(10 * math.log10(max(1e-9, active.mean())) if active.size else -90.0)
    center = float(np.median(levels))
    neutral = float(np.median(list(centers.values()))) if centers else 0.0
    cursor = 0
    for t, level in zip(takes, levels):
        name = rows[cursor]["name"]
        offset = (neutral - centers.get(name, neutral)) if t["count"] == 1 else 0.0
        change = np.clip(0.7 * (center - level) + 0.15 * offset, -3.0, 3.0)
        start, end = t["start"], t["end"]
        env = np.ones(end - start, dtype=np.float32)
        f = min(SR // 25, len(env) // 2)
        if f:
            env[:f] = np.linspace(0, 1, f)
            env[-f:] = env[:f][::-1]
        base[start:end] *= (10 ** (env * change / 20))[:, None]
        cursor += t["count"]
    return {k: round(v, 2) for k, v in centers.items()}


def _load_before_cue(name):
    for cand in (
        AUDIO_DIR / "sfx" / f"{name}.flac",
        AUDIO_DIR / "sfx" / f"{name}.wav",
        AUDIO_DIR / f"{name}.wav",
    ):
        if cand.is_file():
            if cand.suffix.lower() == ".wav":
                with wave.open(str(cand), "rb") as wf:
                    if (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) == (SR, 1, 2):
                        return np.frombuffer(wf.readframes(wf.getnframes()), "<i2").astype(np.float32) / 32768.0
            return mono_audio(cand)
    if name in EVENTS and name != "none":
        return load_sfx_sample(name)
    raise ValueError(f"Bilinmeyen ses efekti: {name}")


def _render_ambience_mono(locations):
    regions = []
    for name, frames in locations:
        if name not in AMBIENCE and name != "none":
            raise ValueError("Bilinmeyen ortam sesi.")
        if frames <= 0:
            continue
        if regions and regions[-1][0] == name:
            regions[-1][1] += frames
        else:
            regions.append([name, frames])
    total = sum(n for _, n in regions)
    if total <= 0 or (len(regions) == 1 and regions[0][0] == "none"):
        return np.zeros(max(0, total), dtype=np.float32)

    halves = (
        [0]
        + [min(int(0.8 * SR), a[1] // 2, b[1] // 2) for a, b in zip(regions, regions[1:])]
        + [0]
    )
    inputs, filters = [], []
    for i, (name, frames) in enumerate(regions):
        if name == "none":
            inputs.extend(["-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=mono"])
        else:
            inputs.extend(["-stream_loop", "-1", "-i", str(AUDIO_DIR / (name + ".flac"))])
        size = frames + halves[i] + halves[i + 1]
        filters.append(f"[{i}:a]atrim=end_sample={size},asetpts=N/SR/TB[b{i}]")
        if i == 0:
            bed = "[b0]"
        else:
            filters.append(f"{bed}[b{i}]acrossfade=ns={2 * halves[i]}:c1=qsin:c2=qsin[blend{i}]")
            bed = f"[blend{i}]"
    fade = min(SR // 4, total // 2)
    filters.append(f"{bed}afade=t=in:ns={fade},afade=t=out:ss={total - fade}:ns={fade}[out]")
    proc = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-ac",
            "1",
            "-ar",
            str(SR),
            "-f",
            "f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    mono = np.frombuffer(proc.stdout, "<f4").copy()
    if len(mono) < total:
        mono = np.pad(mono, (0, total - len(mono)))
    return mono[:total]


def _mix_dry_scene_world(base, script, meta, rows, voice_mono):
    """Add real CC0 ambience beds (with deeper inner-monologue ducking) and before cues onto dry voices."""
    total_frames = len(base)
    takes_by_group = {idx: t for idx, t in enumerate(meta["takes"], 1)}
    before_leads = {}

    # 1. Layer sample-aligned `before` cues (`audio/<before>.wav`).
    cues_cache = {}
    for r in rows:
        cue = r.get("before", "none")
        if not cue or cue == "none":
            continue
        if cue not in cues_cache:
            cues_cache[cue] = _load_before_cue(cue)
        sig = cues_cache[cue]
        take = takes_by_group.get(r["group"])
        span = (take["end"] - take["start"]) if take else (r["end_frame"] - r["start_frame"])
        tail = min(max(0, span), round(CUE_TAIL.get(cue, 0.2) * SR))
        lead_frames = max(0, len(sig) - tail)
        before_leads.setdefault((r["scene"], r["group"]), lead_frames)
        start = r["start_frame"] - lead_frames
        src = sig
        if start < 0:
            src = sig[-start:]
            start = 0
        n = min(total_frames - start, len(src))
        if n > 0:
            base[start : start + n, 0] += 0.90 * src[:n]
            base[start : start + n, 1] += 0.80 * src[:n]

    # 2. Compute exact per-scene frame spans across total_frames and render continuous CC0 ambience.
    scene_count = len(script["scenes"])
    if scene_count == 1:
        locations = [(script["scenes"][0].get("ambience", "none"), total_frames)]
    else:
        scene_bounds = {}
        for idx, t in enumerate(meta["takes"], 1):
            sc = t["scene"]
            lead_f = before_leads.get((sc, idx), 0)
            first_f = max(0, t["start"] - lead_f)
            if sc not in scene_bounds:
                scene_bounds[sc] = [first_f, t["end"]]
            else:
                scene_bounds[sc][1] = max(scene_bounds[sc][1], t["end"])
        locations = []
        cursor = 0
        for sc in range(1, scene_count + 1):
            amb = script["scenes"][sc - 1].get("ambience", "none")
            if sc == scene_count:
                frames = total_frames - cursor
            else:
                end_cur = scene_bounds.get(sc, [cursor, cursor])[1]
                next_start = scene_bounds.get(sc + 1, [end_cur, end_cur])[0]
                cut = max(end_cur, next_start - SR // 4)
                cut = min(total_frames, max(cursor, cut))
                frames = cut - cursor
                cursor = cut
            locations.append((amb, frames))

    amb_mono = _render_ambience_mono(locations)
    if not np.any(amb_mono):
        return

    # 3. Smooth speech-driven ambience ducking, with deeper suppression during `inner` monologues.
    hop = SR // 50  # 20 ms
    n_hops = max(1, math.ceil(total_frames / hop))
    vp = np.pad(voice_mono, (0, n_hops * hop - len(voice_mono)))
    rms = np.sqrt(np.mean(vp.reshape(n_hops, hop) ** 2, axis=1) + 1e-12)
    active = rms > 0.012
    duck_target_db = np.zeros(n_hops, dtype=np.float32)
    for r in rows:
        h0 = max(0, r["start_frame"] // hop - 2)
        h1 = min(n_hops, math.ceil(r["end_frame"] // hop) + 8)
        mode = r.get("mode", "scene")
        depth = -8.5 if mode == "inner" else (-4.8 if mode == "narration" else -3.8)
        duck_target_db[h0:h1] = np.minimum(duck_target_db[h0:h1], depth)

    env_db = np.zeros(n_hops, dtype=np.float32)
    cur = 0.0
    for i in range(n_hops):
        tgt = float(duck_target_db[i]) if (active[i] or duck_target_db[i] <= -8.0) else 0.0
        alpha = 0.35 if tgt < cur else 0.08
        cur += alpha * (tgt - cur)
        env_db[i] = cur
    amb_gain = (10.0 ** (np.interp(np.arange(total_frames), np.arange(n_hops) * hop, env_db) / 20.0)).astype(
        np.float32
    )
    ducked = amb_mono * amb_gain
    delay = round(0.008 * SR)  # 8 ms Haas stereo decorrelation matching pilot_mix
    right = np.pad(ducked, (delay, 0))[:total_frames]
    base[:, 0] += 0.85 * ducked
    base[:, 1] += right


def _attenuate_after_cue(sound, name, at_s, next_onset_s):
    """Fade down long `after` cues gracefully when approaching the next line's speech onset."""
    if next_onset_s is None:
        return sound
    dur_s = len(sound) / SR
    speech_rel_s = next_onset_s - at_s
    if speech_rel_s >= dur_s - 0.02:
        return sound

    out = sound.copy()
    t = np.arange(len(out), dtype=np.float32) / SR
    floor = 0.20 if name in CONTINUOUS_EVENTS else 0.12
    ramp_start = max(0.0, speech_rel_s - 0.08)
    ramp_end = max(ramp_start + 0.06, speech_rel_s + 0.14)
    tail_end = ramp_end + (0.85 if name in CONTINUOUS_EVENTS else 0.45)

    env = np.ones(len(out), dtype=np.float32)
    duck_mask = (t >= ramp_start) & (t < ramp_end)
    if np.any(duck_mask):
        phase = (t[duck_mask] - ramp_start) / (ramp_end - ramp_start)
        env[duck_mask] = 1.0 - (1.0 - floor) * (0.5 - 0.5 * np.cos(np.pi * phase))
    tail_mask = (t >= ramp_end) & (t < tail_end)
    if np.any(tail_mask):
        phase = (t[tail_mask] - ramp_end) / max(1e-4, tail_end - ramp_end)
        env[tail_mask] = floor * 0.5 * (1.0 + np.cos(np.pi * phase))
    env[t >= tail_end] = 0.0
    out *= env
    nonzero = np.flatnonzero(env > 1e-4)
    return out[: nonzero[-1] + 1] if nonzero.size else out[:0]


def speech_duck_envelope(voice_mono, rows=(), lead_s=0.0, sr=SR):
    """20 ms RMS lookahead (~120 ms) + pause-swell (+6..+8 dB on >=580 ms gaps) music gain envelope."""
    total = len(voice_mono)
    if total == 0:
        return np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float32)

    hop = sr // 50  # 20 ms
    n_hops = max(1, math.ceil(total / hop))
    padded_v = np.pad(voice_mono, (0, n_hops * hop - total))
    rms = np.sqrt(np.mean(padded_v.reshape(n_hops, hop) ** 2, axis=1) + 1e-12)
    rms_db = 20.0 * np.log10(rms)

    voiced = rms_db[rms_db > -55.0]
    thresh_db = max(-44.0, min(-30.0, float(np.percentile(voiced, 85)) - 22.0)) if voiced.size else -43.0
    active = (rms_db > thresh_db).astype(np.float32)

    # CRITICAL MATH CHECK:
    # np.pad(active, (22, 6)) with kernel_hold = np.ones(29) (mode="valid") looks 6 hops (120 ms) AHEAD
    # and holds 22 hops (440 ms) AFTER speech ends -> bridges all micro-gaps <= 28 hops (560 ms)
    # and opens False cores exclusively inside dramatic pauses >= 29 hops (580 ms).
    kernel_hold = np.ones(29, dtype=np.float32)
    held = np.convolve(np.pad(active, (22, 6)), kernel_hold, mode="valid") > 0

    pause_core = (~held).astype(np.float32)
    # Recover the body of confirmed >=580 ms pauses (+60 ms post-syllable hold) while strictly
    # enforcing the 6-hop (120 ms) pre-onset lookahead before the next spoken syllable.
    lookahead_guard = np.convolve(np.pad(active, (3, 6)), np.ones(10, dtype=np.float32), mode="valid") > 0
    swell_zone = (
        np.convolve(np.pad(pause_core, (0, 19)), np.ones(20, dtype=np.float32), mode="valid") > 0
    ) & (~lookahead_guard)
    speaking = ~swell_zone

    # Mode-dependent duck targets: -15.5 dB under narration, -16.5 dB under inner, -18.0 dB under scene.
    default_duck = -15.5 if (rows and all(r.get("mode") == "narration" for r in rows)) else -18.0
    duck_map = np.full(n_hops, default_duck, dtype=np.float32)
    for r in rows:
        mode = r.get("mode", "scene")
        d_db = -15.5 if mode == "narration" else (-16.5 if mode == "inner" else -18.0)
        h0 = max(0, int(math.floor((lead_s + r["start_ms"] / 1000.0 - 0.16) * sr / hop)))
        h1 = min(n_hops, int(math.ceil((lead_s + r["end_ms"] / 1000.0 + 0.60) * sr / hop)))
        if h1 > h0:
            duck_map[h0:h1] = d_db
    # Smooth local duck reference across pause neighborhoods so pause swell stays cleanly +7.4..+7.6 dB.
    smooth_duck = np.convolve(np.pad(duck_map, (15, 15), mode="edge"), np.ones(31) / 31.0, mode="valid")[
        :n_hops
    ]

    # Asymmetric 1-pole dB ballistics: ~90 ms 10-90% attack (tau=41 ms), ~420 ms 10-90% release (tau=191 ms).
    alpha_attack = 1.0 - math.exp(-0.020 / 0.041)
    alpha_release = 1.0 - math.exp(-0.020 / 0.191)
    swell_lift_db = 7.8
    env_db = np.empty(n_hops, dtype=np.float32)
    pocket_hop = np.empty(n_hops, dtype=np.float32)

    cur = float(smooth_duck[0] + swell_lift_db) if not speaking[0] else float(duck_map[0])
    cur_pocket = 1.0 if speaking[0] else 0.0
    for i in range(n_hops):
        if speaking[i]:
            tgt = float(duck_map[i])
            p_tgt = 1.0
        else:
            tgt = min(-7.5, float(smooth_duck[i]) + swell_lift_db)
            p_tgt = 0.0
        alpha = alpha_attack if tgt < cur else alpha_release
        cur += alpha * (tgt - cur)
        cur_pocket += (alpha_attack if p_tgt > cur_pocket else alpha_release) * (p_tgt - cur_pocket)
        env_db[i] = cur
        pocket_hop[i] = cur_pocket

    centers = np.minimum(total - 1, np.arange(n_hops, dtype=np.float64) * hop + hop * 0.5)
    sample_idx = np.arange(total, dtype=np.float64)
    gain_lin = (10.0 ** (np.interp(sample_idx, centers, env_db) / 20.0)).astype(np.float32)
    pocket = np.interp(sample_idx, centers, pocket_hop).astype(np.float32)
    return gain_lin, pocket


def _apply_voice_pocket(music_bus, pocket_weight, dip_db=-3.5):
    """Dynamic 300-3200 Hz (-3.5 dB) mid-band attenuation on music while speech is active."""
    total = len(music_bus)
    if total == 0 or not np.any(pocket_weight > 1e-3):
        return music_bus

    block = 16384
    step = block // 2
    window = np.hanning(block).astype(np.float32)[:, None]
    freqs = np.fft.rfftfreq(block, 1.0 / SR)
    # Smooth zero-phase bandpass mask isolating 300-3200 Hz voice consonant/formant pocket.
    mask = np.zeros_like(freqs, dtype=np.float32)
    low_tr = (freqs > 200.0) & (freqs < 300.0)
    mask[low_tr] = 0.5 - 0.5 * np.cos(np.pi * (freqs[low_tr] - 200.0) / 100.0)
    mask[(freqs >= 300.0) & (freqs <= 3200.0)] = 1.0
    high_tr = (freqs > 3200.0) & (freqs < 4400.0)
    mask[high_tr] = 0.5 * (1.0 + np.cos(np.pi * (freqs[high_tr] - 3200.0) / 1200.0))

    padded = np.pad(music_bus, ((step, step + block), (0, 0)))
    mid_band = np.zeros_like(padded)
    norm = np.zeros((len(padded), 1), dtype=np.float32)
    for pos in range(0, len(padded) - block + 1, step):
        seg = padded[pos : pos + block] * window
        spec = np.fft.rfft(seg, axis=0) * mask[:, None]
        filt = np.fft.irfft(spec, n=block, axis=0).astype(np.float32)
        mid_band[pos : pos + block] += filt * window
        norm[pos : pos + block] += window * window

    mid_band /= np.maximum(1e-6, norm)
    mid = mid_band[step : step + total]
    attenuation = 1.0 - 10.0 ** (dip_db / 20.0)  # ~0.3317 for -3.5 dB
    return music_bus - (attenuation * pocket_weight[:, None]) * mid


def _extract_voice_guide(stereo, rows):
    """Isolate spoken regions from a wet fallback mix so ambient noise in pauses never blocks swells."""
    mono = stereo.mean(axis=1, dtype=np.float32)
    if not rows:
        return mono
    guide = np.zeros_like(mono)
    for r in rows:
        a = max(0, int(r["start_frame"]) if "start_frame" in r else round(r["start_ms"] * SR / 1000.0))
        b = min(
            len(mono),
            int(r["end_frame"]) if "end_frame" in r else round(r["end_ms"] * SR / 1000.0),
        )
        if b > a:
            guide[a:b] = mono[a:b]
    return guide


def underscoring(windows, series):
    """Overlap music edges without accumulating a long full-resolution music stem."""
    variation = seed(series, "bed") % 8
    for (a, d, _), (b, length, _) in zip(windows, windows[1:]):
        if b - (a + d) < 0.8:
            continue
        left = a + d - min(3.6, d * 0.42)
        right = b + min(3.3, length * 0.4)
        overlap = 3.3
        count = max(1, math.ceil((right - left - overlap) / 12))
        step = (right - left - overlap) / count
        for i in range(count):
            yield left + step * i, step + overlap, "underscore", variation
            variation += 1


def _resolve_foley_space(row):
    explicit = row.get("space")
    if explicit:
        return explicit
    amb = row.get("ambience")
    if amb in AMBIENCE_TO_SPACE:
        return AMBIENCE_TO_SPACE[amb]
    return "wood_room"


def _loop_foley_mono(mono, target_frames):
    """Loop or trim a continuous foley clip smoothly with an 80 ms raised-cosine fade-in/out."""
    if target_frames <= 0 or len(mono) == 0:
        return np.zeros(max(0, target_frames), dtype=np.float32)
    n = len(mono)
    if n >= target_frames:
        out = mono[:target_frames].astype(np.float32, copy=True)
    else:
        xf = min(round(0.10 * SR), n // 4)
        if xf < 16:
            reps = math.ceil(target_frames / n)
            out = np.tile(mono, reps)[:target_frames].astype(np.float32, copy=True)
        else:
            step = n - xf
            buf = np.zeros(target_frames + n, dtype=np.float32)
            fade_in = np.sin(np.linspace(0.0, math.pi / 2.0, xf, dtype=np.float32))
            fade_out = np.cos(np.linspace(0.0, math.pi / 2.0, xf, dtype=np.float32))
            pos = 0
            first = True
            while pos < target_frames:
                chunk = mono.astype(np.float32, copy=True)
                if not first:
                    chunk[:xf] *= fade_in
                    buf[pos : pos + xf] *= fade_out
                buf[pos : pos + n] += chunk
                pos += step
                first = False
            out = buf[:target_frames].copy()

    fade = min(round(0.080 * SR), len(out) // 2)
    if fade > 1:
        ramp = np.linspace(0.0, math.pi, fade, dtype=np.float32)
        out[:fade] *= 0.5 - 0.5 * np.cos(ramp)
        out[-fade:] *= 0.5 * (1.0 + np.cos(ramp))
    return out


def find_speech_valleys(voice_seg, sr=SR, min_ms=160, thresh_db=-44.0):
    """Find intra-line low-energy clause pauses (20 ms sliding RMS < -44 dBFS for >= 160 ms)."""
    win = max(1, round(0.020 * sr))
    min_frames = max(1, round(min_ms * sr / 1000.0))
    seg = np.asarray(voice_seg, dtype=np.float64)
    if len(seg) < win + min_frames:
        return []
    csum = np.empty(len(seg) + 1, dtype=np.float64)
    csum[0] = 0.0
    np.cumsum(seg * seg, out=csum[1:])
    mean_sq = (csum[win:] - csum[:-win]) / win
    quiet = mean_sq < (10.0 ** (thresh_db / 10.0))
    voiced = np.flatnonzero(~quiet)
    if voiced.size == 0:
        return []
    first_voiced = int(voiced[0])
    last_voiced = int(voiced[-1])

    padded = np.concatenate(([False], quiet, [False]))
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    valleys = []
    for r_start, r_end in edges.reshape(-1, 2):
        r_start, r_end = int(r_start), int(r_end)
        if r_start <= first_voiced or r_end > last_voiced:
            continue
        v_start = r_start
        v_end = (r_end - 1) + win
        if v_end - v_start >= min_frames:
            valleys.append((v_start, v_end))
    return valleys


def _trim_leading_dead_air(mono, thresh=0.0035):
    active = np.flatnonzero(np.abs(mono) > thresh)
    if active.size == 0:
        return mono
    keep_pre = min(int(active[0]), round(0.006 * SR))
    start = max(0, int(active[0]) - keep_pre)
    trimmed = mono[start:].copy()
    fade = min(round(0.005 * SR), len(trimmed) // 3)
    if fade > 1:
        trimmed[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
    return trimmed


def score(stereo, rows, theme, series, level, voice_mono=None):
    lead, tail = (1.35, 3.25) if theme != "kapali" else (0.0, 0.0)
    lead_frames, tail_frames = round(lead * SR), round(tail * SR)
    mix = np.pad(stereo, ((lead_frames, tail_frames), (0, 0)))
    n = len(mix) / SR
    raw_voice = voice_mono if voice_mono is not None else _extract_voice_guide(stereo, rows)
    events = []

    for idx, r in enumerate(rows):
        during_name = r.get("during", "none")
        if during_name and during_name != "none":
            if during_name not in EVENTS:
                raise ValueError("Bilinmeyen efekt.")
            scene_no = r.get("scene", 1)
            line_no = r["line"]
            a = max(0, int(r["start_frame"]) if "start_frame" in r else round(r["start_ms"] * SR / 1000.0))
            b = min(
                len(raw_voice),
                int(r["end_frame"]) if "end_frame" in r else round(r["end_ms"] * SR / 1000.0),
            )
            span_frames = b - a
            if span_frames >= round(0.12 * SR):
                pan = -0.22 if (seed(series, scene_no, line_no, during_name) % 2 == 0) else 0.22
                foley_space = _resolve_foley_space(r)
                if during_name in DURING_CONTINUOUS:
                    offset_frames = round(0.080 * SR) if span_frames >= round(0.24 * SR) else 0
                    start_frame = a + offset_frames
                    target_frames = max(1, b - start_frame)
                    varied = vary_sfx(
                        load_sfx_sample(during_name),
                        series,
                        scene_no,
                        line_no,
                        during_name,
                        max_jitter_ms=10.0,
                    )
                    bed_mono = _loop_foley_mono(varied, target_frames)
                    stereo_sfx = apply_space_to_sfx(bed_mono, space=foley_space, pan=pan)
                    at_s = lead + start_frame / SR
                    gain = 10.0 ** (-8.5 / 20.0)
                    lay(mix, at_s, stereo_sfx, gain)
                    events.append(
                        {
                            "line": line_no,
                            "when": "during",
                            "cue": during_name,
                            "aligned": "continuous",
                            "start_ms": round(at_s * 1000),
                            "end_ms": round((at_s + target_frames / SR) * 1000),
                        }
                    )
                else:
                    valleys = find_speech_valleys(raw_voice[a:b], sr=SR, min_ms=160, thresh_db=-44.0)
                    base_sfx = _trim_leading_dead_air(load_sfx_sample(during_name))
                    if valleys:
                        v_start, v_end = max(valleys, key=lambda v: v[1] - v[0])
                        nudge = min(round(0.015 * SR), max(0, (v_end - v_start) // 6))
                        hit_frame = a + v_start + nudge
                        max_dur = max(0.14, (b + round(0.10 * SR) - hit_frame) / SR)
                        cue_mono = vary_sfx(
                            base_sfx,
                            series,
                            scene_no,
                            line_no,
                            during_name,
                            duration=max_dur,
                            max_jitter_ms=5.0,
                        )
                        # Full clarity inside the silent speech valley; smoothly tuck tail under resumed speech.
                        valley_rel_end = max(0, (a + v_end) - hit_frame)
                        env = np.full(len(cue_mono), 10.0 ** (-2.5 / 20.0), dtype=np.float32)
                        if valley_rel_end < len(cue_mono):
                            under_gain = 10.0 ** (-9.5 / 20.0)
                            ramp_n = min(round(0.045 * SR), len(cue_mono) - valley_rel_end)
                            if ramp_n > 1:
                                ph = np.linspace(0.0, math.pi, ramp_n, dtype=np.float32)
                                env[valley_rel_end : valley_rel_end + ramp_n] = env[0] - (
                                    env[0] - under_gain
                                ) * (0.5 - 0.5 * np.cos(ph))
                            env[valley_rel_end + ramp_n :] = under_gain
                        shaped_mono = cue_mono * env
                        stereo_sfx = apply_space_to_sfx(shaped_mono, space=foley_space, pan=pan)
                        at_s = lead + hit_frame / SR
                        lay(mix, at_s, stereo_sfx, 1.0)
                        events.append(
                            {
                                "line": line_no,
                                "when": "during",
                                "cue": during_name,
                                "aligned": "valley",
                                "start_ms": round(at_s * 1000),
                                "end_ms": round((at_s + len(cue_mono) / SR) * 1000),
                            }
                        )
                    else:
                        rng_fb = np.random.default_rng(seed(series, scene_no, line_no, during_name, "fallback"))
                        cue_mono = vary_sfx(
                            base_sfx,
                            series,
                            scene_no,
                            line_no,
                            during_name,
                            duration=max(0.14, span_frames * 0.72 / SR),
                            max_jitter_ms=8.0,
                        )
                        rel = float(rng_fb.uniform(0.28, 0.42))
                        hit_frame = a + round(rel * span_frames)
                        if hit_frame + len(cue_mono) > b:
                            hit_frame = max(a + min(round(0.06 * SR), span_frames // 5), b - len(cue_mono))
                        if hit_frame + len(cue_mono) > b and b > hit_frame:
                            cue_mono = cue_mono[: b - hit_frame].copy()
                        fade_fb = min(round(0.050 * SR), len(cue_mono) // 3)
                        if fade_fb > 1:
                            ramp = np.linspace(0.0, math.pi, fade_fb, dtype=np.float32)
                            cue_mono[:fade_fb] *= 0.5 - 0.5 * np.cos(ramp)
                            cue_mono[-fade_fb:] *= 0.5 * (1.0 + np.cos(ramp))
                        if len(cue_mono) >= round(0.06 * SR):
                            stereo_sfx = apply_space_to_sfx(cue_mono, space=foley_space, pan=pan)
                            at_s = lead + hit_frame / SR
                            lay(mix, at_s, stereo_sfx, 10.0 ** (-9.5 / 20.0))
                            events.append(
                                {
                                    "line": line_no,
                                    "when": "during",
                                    "cue": during_name,
                                    "aligned": "fallback",
                                    "start_ms": round(at_s * 1000),
                                    "end_ms": round((at_s + len(cue_mono) / SR) * 1000),
                                }
                            )

        name = r.get("after", "none")
        if name == "none":
            continue
        if name not in EVENTS:
            raise ValueError("Bilinmeyen efekt.")
        next_onset = (rows[idx + 1]["start_ms"] / 1000.0 + lead) if idx + 1 < len(rows) else None
        gap = (next_onset - (r["end_ms"] / 1000.0 + lead)) if next_onset is not None else 9.0
        pad_s = 0.08 if gap >= 0.24 else max(0.02, 0.33 * max(0.0, gap))
        at = r["end_ms"] / 1000.0 + lead + pad_s
        available = n - at - 0.05
        if available < 0.12:
            continue
        scene_no = r.get("scene", 1)
        variant = seed(series, scene_no, r["line"], name) % 3
        sound = vary_sfx(load_sfx_sample(name), series, scene_no, r["line"], name, duration=available)
        sound = _attenuate_after_cue(sound, name, at, next_onset)
        if len(sound) < round(0.06 * SR):
            continue
        pan = -0.19 if variant == 0 else 0.16
        stereo_sfx = apply_space_to_sfx(sound, _resolve_foley_space(r), pan=pan)
        if next_onset is not None and (next_onset - at) < len(stereo_sfx) / SR:
            att_l = _attenuate_after_cue(stereo_sfx[:, 0], name, at, next_onset)
            att_r = _attenuate_after_cue(stereo_sfx[:, 1], name, at, next_onset)
            m_len = min(len(att_l), len(att_r))
            stereo_sfx = np.stack([att_l[:m_len], att_r[:m_len]], axis=1) if m_len else stereo_sfx[:0]
        if len(stereo_sfx) < round(0.06 * SR):
            continue
        lay(mix, at, stereo_sfx, 1.0)
        events.append(
            {"line": r["line"], "after": name, "variant": variant + 1, "start_ms": round(at * 1000)}
        )

    if theme != "kapali":
        # Main motifs lead; transitions trigger on scene boundaries for both narration and dialogue scenes.
        windows = [(0, min(n * 0.44, 21), "intro"), (max(n * 0.52, n - 17), min(n * 0.48, 17), "outro")]
        last = windows[0][1]
        for r in rows:
            t = lead + r["start_ms"] / 1000.0
            scene_changed = r["line"] >= 2 and rows[r["line"] - 2]["scene"] != r["scene"]
            if scene_changed:
                bridge_start = max(0.0, t - 2.0)
                if t < last + 2.5 or bridge_start + 4.0 > windows[1][0]:
                    continue
                bridge_dur = min(9.5, max(4.2, windows[1][0] - bridge_start + 1.5))
                windows.append((bridge_start, bridge_dur, "bridge"))
                last = bridge_start + bridge_dur
            elif r.get("mode") in ("narration", "inner") and t > last + 38.0 and t + 12.0 < windows[1][0]:
                windows.append((max(0.0, t - 2.0), 9.5, "bridge"))
                last = t + 7.5
        windows.sort()
        arrangement = [(a, d, k, 0) for a, d, k in windows] + list(underscoring(windows, series))

        music_bus = np.zeros_like(mix)
        for t, d, kind, variation in sorted(arrangement):
            if d < 4:
                continue
            clip = motif(theme, series, kind, d, variation)
            start = max(0, round(t * SR))
            size = min(len(clip), len(music_bus) - start)
            if size <= 0:
                continue
            cue_trim = 0.0 if kind == "underscore" else 0.6
            music_bus[start : start + size] += clip[:size] * (10.0 ** (cue_trim / 20.0))
            events.append({"music": kind, "start_ms": round(t * 1000), "end_ms": round((t + d) * 1000)})

        raw_voice = voice_mono if voice_mono is not None else _extract_voice_guide(stereo, rows)
        padded_voice = np.pad(raw_voice, (lead_frames, tail_frames))
        if len(padded_voice) < len(mix):
            padded_voice = np.pad(padded_voice, (0, len(mix) - len(padded_voice)))
        else:
            padded_voice = padded_voice[: len(mix)]

        # Calibrate 0 dB music reference against active speech RMS so -15.5/-18.0 dB ducking is exact.
        voiced_samples = np.abs(padded_voice)
        active_mask = voiced_samples > 0.008
        voice_ref_rms = (
            float(np.clip(np.sqrt(np.mean(padded_voice[active_mask] ** 2)), 0.035, 0.16))
            if np.any(active_mask)
            else TARGET_RMS
        )
        ref_scale = (voice_ref_rms / TARGET_RMS) * (10.0 ** (level / 20.0))

        duck_env, pocket_weight = speech_duck_envelope(padded_voice, rows, lead_s=lead, sr=SR)
        shaped_music = _apply_voice_pocket(music_bus, pocket_weight, dip_db=-3.5)
        mix += shaped_music * (duck_env[:, None] * ref_scale)

    return mix, round(1000 * lead), events


def render_studio(folder, theme="otomatik", level=0, archive=None, dry_stem=None):
    folder = Path(folder)
    if not -12 <= level <= 3:
        raise ValueError("Müzik düzeyi -12 ile +3 dB arasındadır.")
    timing = folder / "kayitlar.json"
    legacy = not timing.exists()
    if legacy:
        if not archive or not str(archive).isdecimal():
            raise ValueError("Eski kaydın doğrulanmış zaman çizelgesi yok.")
        timing = Path(__file__).parent / "mixes" / f"{archive}.json"
        if not timing.is_file():
            raise ValueError("Bu eski çalışma için zaman çizelgesi bulunamadı.")
    meta = json.loads(timing.read_text(encoding="utf8"))
    source = folder / "pilot.mp3"
    path = folder / "senaryo.json"
    if meta["sha256"] != digest(source) or meta.get("script_sha256") != digest(path):
        raise ValueError("Miksin sesi, senaryosu veya zaman çizelgesi değişmiş.")

    dry_path = Path(dry_stem) if dry_stem is not None else (folder / "dry_voices.flac")
    use_dry = dry_path.is_file()
    if use_dry and dry_stem is None and meta.get("dry_voices_sha256"):
        if meta["dry_voices_sha256"] != digest(dry_path):
            raise ValueError("Kuru ses kanalı (dry_voices.flac) değişmiş.")

    script = json.loads(path.read_text(encoding="utf8"))
    if legacy:
        config = json.loads((Path(__file__).parent / "stories" / meta["settings"]).read_text(encoding="utf-8-sig"))
        apply_production_cues(script, config)
    else:
        local_yapim = folder / "yapim.json"
        if not local_yapim.is_file():
            matches = sorted(folder.glob("*.yapim.json"))
            local_yapim = matches[0] if matches else None
        if local_yapim is not None and local_yapim.is_file():
            config = validate_production_settings(json.loads(local_yapim.read_text(encoding="utf-8-sig")))
            apply_production_cues(script, config)
        elif meta.get("settings"):
            cfg_path = Path(__file__).parent / "stories" / meta["settings"]
            if cfg_path.is_file():
                config = validate_production_settings(json.loads(cfg_path.read_text(encoding="utf-8-sig")))
                apply_production_cues(script, config)
    theme = script.get("theme", "dram") if theme == "otomatik" else theme
    if theme not in THEMES:
        raise ValueError("Geçersiz tema.")

    if use_dry:
        dry_mono = mono_audio(dry_path)
        rows = timeline(script, meta, dry_mono)
        base = np.stack([dry_mono, dry_mono], axis=1)
    else:
        base = audio(source)
        rows = timeline(script, meta, base.mean(axis=1))

    locked = read_profiles(script, script.get("voice_profiles") or meta.get("voice_profiles"))
    report = review(rows, {**local_references(rows), **locked})
    report["source_stem"] = dry_path.name if use_dry else "pilot.mp3"
    report["solo_levels"] = balance(base, meta["takes"], rows)
    clean_voice_mono = base.mean(axis=1).copy() if use_dry else None
    report["voice_profiles"] = direct(base, rows, locked)
    if use_dry:
        _mix_dry_scene_world(base, script, meta, rows, clean_voice_mono)

    mix, offset, events = score(
        base,
        rows,
        theme,
        script.get("series_cast", script["title"]),
        level,
        voice_mono=clean_voice_mono,
    )
    report["master"] = export(folder / "radyo.mp3", mix)
    report["duration_s"] = round(len(mix) / SR, 3)
    report["music"] = theme
    report["music_gain_db"] = level
    for r in rows:
        r["radio_start_ms"] = r["start_ms"] + offset
        r["radio_end_ms"] = r["end_ms"] + offset
    write(folder / "zamanlama.json", {"lines": rows, "events": events, "offset_ms": offset})
    write(folder / "kontrol.json", report)
    player(folder, script, rows, report, offset)
    print(f"Radyo kurgusu · {theme} · {len(rows)} replik · {len(report['listen'])} dinleme notu.")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--folder", type=Path, default=Path("output"))
    cli.add_argument("--theme", choices=("otomatik", *THEMES), default="otomatik")
    cli.add_argument("--gain", type=float, default=0)
    cli.add_argument("--archive")
    cli.add_argument("--dry-stem", type=Path)
    args = cli.parse_args()
    render_studio(args.folder, args.theme, args.gain, args.archive, dry_stem=args.dry_stem)
