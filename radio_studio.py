"""Remix an approved episode, without model calls or API keys."""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from radio_profiles import EVENTS, THEMES
from radio_score import SR, effect, lay, motif, seed
from radio_listen import analyze, review, split_turns
from radio_tone import direct, local_references
from radio_voice import read_profiles
from radio_player import player


def write(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audio(path):
    process = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            "mp3",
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
    rows, previous = [], 0
    if meta["sample_rate"] != SR:
        raise ValueError("Zaman çizelgesi 24 kHz olmalı.")
    for k, take in enumerate(meta["takes"], 1):
        count = take["count"]
        group = lines[len(rows) : len(rows) + count]
        if (
            not 1 <= count <= 4
            or count != len(group)
            or not previous <= take["start"] < take["end"] <= len(signal)
        ):
            raise ValueError("Kayıt aralığı sesle eşleşmiyor.")
        previous = take["end"]
        for line, (a, b, quality) in zip(group, split_turns(signal, take, group)):
            n = len(line["text"].split())
            rows.append(
                {
                    "line": len(rows) + 1,
                    "group": k,
                    "scene": take["scene"],
                    "name": line.get("character") or line.get("speaker", "N"),
                    "mode": "narration" if line.get("speaker") == "N" else line.get("perspective", "scene"),
                    "ambience": script["scenes"][take["scene"]-1].get("ambience", "none"),
                    "start_frame": a,
                    "end_frame": b,
                    "boundary": quality,
                    "start_ms": round(1000 * a / SR),
                    "end_ms": round(1000 * b / SR),
                    "words": n,
                    "measure": analyze(signal[a:b], n),
                    "after": line.get("after", "none"),
                }
            )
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


def underscoring(windows, series):
    """Overlap music edges without accumulating a long full-resolution music stem."""
    variation = seed(series, "bed") % 8
    for (a, d, _), (b, length, _) in zip(windows, windows[1:]):
        if b - (a + d) < .8:
            continue
        left = a + d - min(3.6, d * .42)
        right = b + min(3.3, length * .4)
        overlap = 3.3
        count = max(1, math.ceil((right - left - overlap) / 12))
        step = (right - left - overlap) / count
        for i in range(count):
            yield left + step * i, step + overlap, "underscore", variation
            variation += 1


def score(stereo, rows, theme, series, level):
    lead, tail = (1.35, 3.25) if theme != "kapali" else (0.0, 0.0)
    mix = np.pad(stereo, ((round(lead * SR), round(tail * SR)), (0, 0)))
    n = len(mix) / SR
    events = []
    for r in rows:
        name = r["after"]
        if name == "none":
            continue
        if name not in EVENTS:
            raise ValueError("Bilinmeyen efekt.")
        at = r["end_ms"] / 1000 + lead + 0.08
        available = n - at - 0.05
        if available < 0.12:
            continue
        variant = seed(series, r["scene"], r["line"], name) % 3
        sound = effect(name, variant, available)
        lay(mix, at, sound, 1.0, -0.19 if variant == 0 else 0.16)
        events.append(
            {"line": r["line"], "after": name, "variant": variant + 1, "start_ms": round(at * 1000)}
        )
    if theme != "kapali":
        # Main motifs lead; a quieter, varied accompaniment bridges long silences.
        windows = [(0, min(n * 0.44, 21), "intro"), (max(n * 0.52, n - 17), min(n * 0.48, 17), "outro")]
        last = windows[0][1]
        for r in rows:
            t = lead + r["start_ms"] / 1000
            if t < last + 12 or t + 12 >= windows[1][0] or r["mode"] != "narration":
                continue
            if rows[r["line"] - 2]["scene"] != r["scene"] or t > last + 38:
                windows.append((t - 2.0, 9.5, "bridge"))
                last = t + 7.5
        windows.sort()
        arrangement = [(a, d, k, 0) for a, d, k in windows] + list(underscoring(windows, series))
        for t, d, kind, variation in sorted(arrangement):
            if d < 4:
                continue
            clip = motif(theme, series, kind, d, variation)
            start = round(t * SR)
            size = min(len(clip), len(mix) - start)
            # Smooth attenuation under actual speech.
            env = np.ones(size, dtype=np.float32)
            for r in rows:
                left = round((lead + r["start_ms"] / 1000 - t) * SR)
                right = round((lead + r["end_ms"] / 1000 - t) * SR)
                a, b = max(0, left - SR // 4), min(size, right + SR)
                if b <= a:
                    continue
                v = np.arange(a, b)
                depth = 0.84 if r["mode"] == "narration" else 0.63
                if r.get("ambience") in ("rain", "harbor", "station"):
                    depth *= .86
                if r["after"] != "none":
                    depth *= .82
                env[a:b] = np.minimum(
                    env[a:b], np.interp(v, [left - SR // 4, left, right, right + SR], [1, depth, depth, 1])
                )
            gain = (2.0 if kind == "underscore" else 1.3) + level
            mix[start : start + size] += clip[:size] * env[:, None] * 10 ** (gain / 20.0)
            events.append({"music": kind, "start_ms": round(t * 1000), "end_ms": round((t + d) * 1000)})
    return mix, round(1000 * lead), events


def render_studio(folder, theme="otomatik", level=0, archive=None):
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
    script = json.loads(path.read_text(encoding="utf8"))
    if legacy:
        config = json.loads((Path(__file__).parent / "stories" / meta["settings"]).read_text(encoding="utf8"))
        if script["adaptation"] != config["adaptation"]:
            raise ValueError("Yapım notları bu kayda ait değil.")
        script["theme"] = config["theme"]
        for cue in config["episodes"][str(script["episode"]["number"])]["events"]:
            line = script["scenes"][cue["scene"] - 1]["lines"][cue["line"] - 1]
            if line["text"] != cue["text"]:
                raise ValueError("Hareket işareti eşleşmiyor.")
            line["after"] = cue["after"]
    theme = script.get("theme", "dram") if theme == "otomatik" else theme
    if theme not in THEMES:
        raise ValueError("Geçersiz tema.")
    base = audio(source)
    rows = timeline(script, meta, base.mean(axis=1))
    locked = read_profiles(script, script.get("voice_profiles") or meta.get("voice_profiles"))
    report = review(rows, {**local_references(rows), **locked})
    report["solo_levels"] = balance(base, meta["takes"], rows)
    report["voice_profiles"] = direct(base, rows, locked)
    mix, offset, events = score(base, rows, theme, script.get("series_cast", script["title"]), level)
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
    args = cli.parse_args()
    render_studio(args.folder, args.theme, args.gain, args.archive)
