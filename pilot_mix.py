"""Mix signed 16-bit mono dialogue with original, procedural sound effects."""

import json
import math
import random
import shutil
import subprocess
import sys
from array import array
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory


SAMPLE_RATE = 24_000
SILENCE = bytes(64 * 1024)

# Feed a quiet, filtered noise bed under each location; seeds vary by scene.
AMBIENCE = {
    "room": ("pink", 0.040, "highpass=f=65,lowpass=f=850"),
    "rain": ("pink", 0.125, "highpass=f=360,lowpass=f=5900"),
    "station": ("brown", 0.170, "highpass=f=45,lowpass=f=950,tremolo=f=0.55:d=0.3"),
    "harbor": ("pink", 0.12,
               "asplit=2[low][air];"
               "[low]highpass=f=48,lowpass=f=760,tremolo=f=0.16:d=0.92[wash];"
               "[air]highpass=f=740,lowpass=f=2600,volume=0.5,tremolo=f=0.21:d=0.85[foam];"
               "[wash][foam]amix=inputs=2:normalize=0"),
}

# Leave the audible attack before the line and let only its decay cross the entrance.
CUE_TAIL = {"bell": .35, "knock": .05, "footsteps": .12, "paper": .10}


def _cast_gains(scenes, audio_dir):
    """Balance recurring voices, applying one conservative gain to each entire role."""
    windows, peaks = {}, {}
    shared_dialogue = any(line.get("turns") for scene in scenes for line in scene["lines"])
    for sn, scene in enumerate(scenes, 1):
        for ln, line in enumerate(scene["lines"], 1):
            role = line.get("speaker", "N")
            if shared_dialogue and role in ("A", "B", "C"):
                role = "AB"
            levels = windows.setdefault(role, [])
            with (audio_dir / f"{sn:02d}-{ln:02d}.pcm").open("rb") as src:
                while block := src.read(SAMPLE_RATE // 20 * 2):
                    if len(block) % 2:
                        raise ValueError(f"Geçersiz PCM repliği: {sn:02d}-{ln:02d}")
                    samples = array("h", block)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    peaks[role] = max(peaks.get(role, 0), max(samples), -min(samples))
                    rms = math.sqrt(sum(x*x for x in samples) / len(samples))
                    if rms > 104:  # Exclude silence and noise below -50 dBFS.
                        levels.append(rms)
    # A louder active window is more representative of voiced speech than a breath.
    levels_db = {role: 20 * math.log10(sorted(values)[int(.75 * (len(values)-1))])
                 for role, values in windows.items() if values}
    center = median(levels_db.values()) if levels_db else 0
    gains = {}
    for role, level in levels_db.items():
        db = max(-4, min(4, (center - level) * .65))
        gain = 10 ** (db / 20)
        gains[role] = min(gain, max(1, 32767 / peaks[role]))
    if shared_dialogue:
        gains["A"] = gains["B"] = gains["C"] = gains.get("AB", 1.0)
    return gains


def _dialogue_bounds(source, size):
    """Remove only extended near-digital silence at the ends, preserving breaths."""
    block_bytes = SAMPLE_RATE // 100 * 2
    pads = []
    for backwards in (False, True):
        quiet = 0
        while quiet + block_bytes <= size:
            source.seek(size - quiet - block_bytes if backwards else quiet)
            window = array("h", source.read(block_bytes))
            if sys.byteorder != "little":
                window.byteswap()
            if max(window) > 12 or min(window) < -12:
                break
            quiet += block_bytes
        keep = 12 if backwards else 8
        pads.append(quiet - keep * block_bytes if quiet >= 22 * block_bytes else 0)
    return (pads[0], size - pads[1]) if sum(pads) < size else (0, size)


def _write_dialogue(source, stream, gain, remaining):
    while remaining:
        block = source.read(min(remaining, 64 * 1024))
        if not block:
            raise ValueError("Ses dosyası miks sırasında kısaldı.")
        remaining -= len(block)
        if gain == 1:
            stream.write(block)
            continue
        samples = array("h", block)
        if sys.byteorder != "little":
            samples.byteswap()
        result = array("h", (round(x * gain) for x in samples))
        if sys.byteorder != "little":
            result.byteswap()
        stream.write(result.tobytes())


def _silence(stream, frames):
    remaining = frames * 2
    while remaining:
        size = min(len(SILENCE), remaining)
        stream.write(SILENCE[:size])
        remaining -= size


def _make_cue(name):
    """Create short mono cue recordings with deterministic local synthesis."""
    durations = {"bell": 1.55, "knock": 0.85, "footsteps": 1.40, "paper": 0.75}
    rng = random.Random(6049)
    samples = array("h")
    previous_noise = 0.0
    for frame in range(round(durations[name] * SAMPLE_RATE)):
        t = frame / SAMPLE_RATE
        noise = rng.uniform(-1.0, 1.0)
        bright_noise = (noise - previous_noise) * 0.5
        previous_noise = noise
        if name == "bell":
            value = sum(
                level * math.exp(-decay * t) * math.sin(math.tau * freq * t)
                for freq, level, decay in ((820, .14, 3), (1807, .07, 5), (2460, .045, 8))
            )
        elif name == "knock":
            value = 0.0
            for hit in (0.02, 0.23, 0.47):
                u = t - hit
                if 0 <= u < .23:
                    value += .35 * math.exp(-37 * u) * math.sin(math.tau * 175 * u)
                    value += .13 * math.exp(-100 * u) * noise
        elif name == "footsteps":
            value = 0.0
            for hit in (0.02, 0.48, 1.00):
                u = t - hit
                if 0 <= u < .34:
                    value += .32 * math.exp(-28 * u) * math.sin(math.tau * 88 * u)
                    value += .11 * math.exp(-((u - .10) / .055) ** 2) * bright_noise
        else:  # paper
            rustle = sum(math.exp(-((t - center) / width) ** 2)
                         for center, width in ((.12, .06), (.29, .08), (.48, .05)))
            value = .22 * bright_noise * rustle * (.64 + .36 * math.sin(math.tau * 37 * t))
        edge = min(1.0, t / .005, (durations[name] - t) / .020)
        samples.append(round(32767 * value * edge))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


def _ambience(ffmpeg, stream, name, frames, scene_index):
    if name == "none":
        _silence(stream, frames)
        return
    color, amplitude, filters = AMBIENCE[name]
    fade = min(SAMPLE_RATE // 4, frames // 2)
    source = f"anoisesrc=sample_rate={SAMPLE_RATE}:color={color}:amplitude={amplitude}:seed={scene_index}"
    filters += f",atrim=end_sample={frames},afade=t=in:ns={fade},afade=t=out:ss={frames-fade}:ns={fade}"
    subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", source,
         "-af", filters, "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"],
        stdout=stream, check=True,
    )


def render(scenes: list, audio_dir: Path, output_dir: Path) -> Path:
    """Anchor each cue to its line of dialogue, mix all scenes, and return the MP3."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Miks için ffmpeg gerekli.")
    if not scenes:
        raise ValueError("Mikslenecek sahne yok.")

    audio_dir, output_dir = Path(audio_dir), Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    gains = _cast_gains(scenes, audio_dir)
    cues = {name: _make_cue(name) for name in ("bell", "knock", "footsteps", "paper")}
    with TemporaryDirectory(dir=output_dir) as temp:
        work = Path(temp)
        stems = [work / (name + ".pcm") for name in ("dialogue", "narrator", "effects", "ambience")]
        with (stems[0].open("wb") as dialogue, stems[1].open("wb") as narrator,
              stems[2].open("wb") as effects, stems[3].open("wb", buffering=0) as bed):
            for scene_num, scene in enumerate(scenes, 1):
                if not scene["lines"]:
                    raise ValueError(f"{scene_num}. sahnede replik yok.")
                scene_start = dialogue.tell()
                _silence(dialogue, SAMPLE_RATE // 4)
                _silence(narrator, SAMPLE_RATE // 4)
                _silence(effects, SAMPLE_RATE // 4)
                for line_num, line in enumerate(scene["lines"], 1):
                    cue = line["before"]
                    role = line.get("speaker", "N")
                    close = role == "N" or line.get("perspective") in ("narration", "inner")
                    active, silent = (narrator, dialogue) if close else (dialogue, narrator)
                    path = audio_dir / f"{scene_num:02d}-{line_num:02d}.pcm"
                    size = path.stat().st_size
                    if size < 2 or size % 2:
                        raise ValueError(f"Geçersiz PCM repliği: {path.name}")
                    with path.open("rb") as source:
                        start, end = _dialogue_bounds(source, size)
                        size = end - start
                        tail = 0
                        if cue != "none":
                            recording = cues[cue]
                            tail = min(size // 2, round(CUE_TAIL[cue] * SAMPLE_RATE))
                            effects.write(recording)
                            lead = len(recording) // 2 - tail
                            _silence(dialogue, lead)
                            _silence(narrator, lead)
                        source.seek(start)
                        _write_dialogue(source, active, gains.get(role, 1), size)
                        _silence(silent, size // 2)
                    _silence(effects, size // 2 - tail)
                    pause_ms = line["pause_ms"]
                    if type(pause_ms) is not int or not 0 <= pause_ms <= 5000:
                        raise ValueError(f"Geçersiz duraklama: {pause_ms!r}")
                    pause = pause_ms * SAMPLE_RATE // 1000
                    _silence(dialogue, pause)
                    _silence(narrator, pause)
                    _silence(effects, pause)
                _silence(dialogue, SAMPLE_RATE // 4)
                _silence(narrator, SAMPLE_RATE // 4)
                _silence(effects, SAMPLE_RATE // 4)
                frames = (dialogue.tell() - scene_start) // 2
                _ambience(ffmpeg, bed, scene["ambience"], frames, scene_num)
        if len({stem.stat().st_size for stem in stems}) != 1:
            raise RuntimeError("Miks kanallarının süreleri uyuşmuyor.")

        inputs = []
        for stem in stems:
            inputs.extend(["-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", str(stem)])
        filters = (
            "[0:a]highpass=f=100,equalizer=f=2800:t=q:w=1.4:g=1.4,"
            "acompressor=threshold=0.16:ratio=2:attack=12:release=150,"
            "aecho=0.90:0.95:22|39:0.10|0.05[characters];"
            "[1:a]highpass=f=60,equalizer=f=190:t=q:w=1.1:g=2.5,"
            "equalizer=f=3200:t=q:w=1.2:g=-1.5,"
            "acompressor=threshold=0.16:ratio=2:attack=12:release=150[narrator];"
            "[characters][narrator]amix=inputs=2:duration=first:normalize=0,asplit=2[dry][trigger];"
            "[dry]pan=stereo|c0=c0|c1=c0[voice];"
            "[2:a]pan=stereo|c0=0.9*c0|c1=0.8*c0[fx];"
            "[3:a][trigger]sidechaincompress=threshold=0.025:ratio=3:attack=18:"
            "release=350:mix=0.72,pan=stereo|c0=0.85*c0|c1=c0,adelay=0|8[room];"
            "[voice][fx][room]amix=inputs=3:duration=first:normalize=0,"
        )
        target = "loudnorm=I=-16:TP=-2:LRA=11"
        measure = subprocess.run(
            [ffmpeg, "-nostdin", "-nostats", "-hide_banner", *inputs, "-filter_complex",
             filters + target + ":print_format=json[a]", "-map", "[a]", "-f", "null", "-"],
            check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        stats = json.loads(measure.stderr[measure.stderr.rindex("{"):measure.stderr.rindex("}") + 1])
        measured = {"measured_I": float(stats["input_i"]), "measured_LRA": float(stats["input_lra"]),
                    "measured_TP": float(stats["input_tp"]), "measured_thresh": float(stats["input_thresh"]),
                    "offset": float(stats["target_offset"])}
        if all(math.isfinite(v) for v in measured.values()):
            target += "".join(f":{key}={value}" for key, value in measured.items())
        staged = work / "pilot.mp3"
        subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", *inputs, "-filter_complex", filters + target + "[a]",
             "-map", "[a]", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "160k", str(staged)],
            check=True,
        )
        return staged.replace(output_dir / "pilot.mp3")
