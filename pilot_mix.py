"""Mix signed 16-bit mono dialogue with locally bundled, edited field recordings."""

import hashlib
import json
import math
import wave
import shutil
import subprocess
import sys
from array import array
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory


SAMPLE_RATE = 24_000
SILENCE = bytes(64 * 1024)

AUDIO = Path(__file__).resolve().parent / "audio"
AMBIENCE = {"room", "rain", "station", "harbor"}

# Leave the audible attack before the line and let only its decay cross the entrance.
CUE_TAIL = {"bell": .86, "knock": .18, "footsteps": .21, "paper": .18}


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


def _read_cue(name):
    if name not in CUE_TAIL:
        raise ValueError("Bilinmeyen ses efekti.")
    with wave.open(str(AUDIO / (name + ".wav")), "rb") as recording:
        if (recording.getframerate(), recording.getnchannels(), recording.getsampwidth()) != (SAMPLE_RATE, 1, 2):
            raise ValueError(f"{name} için 24 kHz tek kanallı 16 bit kayıt gerekli.")
        return recording.readframes(recording.getnframes())


def _room_track(ffmpeg, stream, scenes):
    """Join identical locations without a cut. Change places at constant power."""
    regions = []
    for name, frames in scenes:
        if name not in AMBIENCE and name != "none":
            raise ValueError("Bilinmeyen ortam sesi.")
        if regions and regions[-1][0] == name:
            regions[-1][1] += frames
        else:
            regions.append([name, frames])
    if len(regions) == 1 and regions[0][0] == "none":
        _silence(stream, regions[0][1])
        return
    # Each side of the cut contributes half of the overlap. Extend the beds
    # only, so dialogue and every cue retain their exact sample positions.
    halves = [0] + [min(int(.8 * SAMPLE_RATE), a[1] // 2, b[1] // 2)
                    for a, b in zip(regions, regions[1:])] + [0]
    inputs, filters = [], []
    for i, (name, frames) in enumerate(regions):
        if name == "none":
            inputs.extend(["-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono"])
        else:
            inputs.extend(["-stream_loop", "-1", "-i", str(AUDIO / (name + ".flac"))])
        size = frames + halves[i] + halves[i+1]
        filters.append(f"[{i}:a]atrim=end_sample={size},asetpts=N/SR/TB[b{i}]")
        if i == 0:
            bed = "[b0]"
        else:
            filters.append(f"{bed}[b{i}]acrossfade=ns={2*halves[i]}:c1=qsin:c2=qsin[blend{i}]")
            bed = f"[blend{i}]"
    total = sum(n for _, n in regions)
    fade = min(SAMPLE_RATE // 4, total // 2)
    filters.append(f"{bed}afade=t=in:ns={fade},afade=t=out:ss={total-fade}:ns={fade}[out]")
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
                    "-map", "[out]", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"],
                   stdout=stream, check=True)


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
    needed = {line["before"] for scene in scenes for line in scene["lines"] if line["before"] != "none"}
    cues = {name: _read_cue(name) for name in needed}
    locations = []
    timeline = []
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
                        first_frame = dialogue.tell() // 2
                        turns = line.get("turns", [line])
                        spans = path.with_suffix(".spans")
                        bounds = []
                        if len(turns) > 1 and spans.is_file():
                            saved = json.loads(spans.read_text(encoding="utf-8"))
                            if hashlib.sha256(path.read_bytes()).hexdigest() == saved["sha256"]:
                                bounds = [[first_frame + max(0, a - start//2),
                                           first_frame + min(size//2, b - start//2)]
                                          for a, b in saved["frames"]]
                        timeline.append({"scene": scene_num, "take": line_num,
                                         "start": first_frame, "end": first_frame + size//2,
                                         "count": len(turns), "bounds": bounds})
                        print(f"Miks {scene_num:02d}-{line_num:02d} · {role} · "
                              f"{first_frame/SAMPLE_RATE:.3f}–{(first_frame + size//2)/SAMPLE_RATE:.3f} sn",
                              flush=True)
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
                locations.append((scene["ambience"], frames))
            _room_track(ffmpeg, bed, locations)
        if len({stem.stat().st_size for stem in stems}) != 1:
            raise RuntimeError("Miks kanallarının süreleri uyuşmuyor.")

        inputs = []
        for stem in stems:
            inputs.extend(["-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", str(stem)])
        filters = (
            # Same microphone and dynamics throughout. A subtle presence shift
            # separates direct address from dialogue without changing the actor.
            "[0:a]equalizer=f=2800:t=q:w=1.4:g=0.45[characters];"
            "[1:a]equalizer=f=190:t=q:w=1.1:g=0.55[narrator];"
            "[characters][narrator]amix=inputs=2:duration=first:normalize=0,"
            "highpass=f=72,acompressor=threshold=0.16:ratio=2:attack=12:release=150,"
            "asplit=2[dry][trigger];"
            "[dry]pan=stereo|c0=c0|c1=c0[voice];"
            "[2:a]pan=stereo|c0=0.9*c0|c1=0.8*c0[fx];"
            "[3:a][trigger]sidechaincompress=threshold=0.028:ratio=2.4:attack=35:"
            "release=440:mix=0.60,pan=stereo|c0=0.85*c0|c1=c0,adelay=0|8[room];"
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
            target += ":linear=true" + "".join(f":{key}={value}" for key, value in measured.items())
        staged = work / "pilot.mp3"
        subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", *inputs, "-filter_complex", filters + target + "[a]",
             "-map", "[a]", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "160k", str(staged)],
            check=True,
        )
        metadata = {"sample_rate": SAMPLE_RATE, "takes": timeline,
                    "sha256": hashlib.sha256(staged.read_bytes()).hexdigest()}
        script = output_dir / "senaryo.json"
        if script.is_file():
            metadata["script_sha256"] = hashlib.sha256(script.read_bytes()).hexdigest()
        (output_dir / "kayitlar.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return staged.replace(output_dir / "pilot.mp3")
