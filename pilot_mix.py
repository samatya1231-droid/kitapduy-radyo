"""Mix signed 16-bit mono dialogue with original, procedural sound effects."""

import math
import random
import shutil
import subprocess
import sys
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory


SAMPLE_RATE = 24_000
SILENCE = bytes(64 * 1024)

# Feed a quiet, filtered noise bed under each location; seeds vary by scene.
AMBIENCE = {
    "room": ("pink", 0.040, "highpass=f=65,lowpass=f=850"),
    "rain": ("pink", 0.125, "highpass=f=360,lowpass=f=5900"),
    "station": ("brown", 0.170, "highpass=f=45,lowpass=f=950,tremolo=f=0.55:d=0.3"),
}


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
    cues = {name: _make_cue(name) for name in ("bell", "knock", "footsteps", "paper")}
    with TemporaryDirectory(dir=output_dir) as temp:
        work = Path(temp)
        stems = [work / (name + ".pcm") for name in ("dialogue", "effects", "ambience")]
        with (stems[0].open("wb") as dialogue, stems[1].open("wb") as effects,
              stems[2].open("wb", buffering=0) as bed):
            for scene_num, scene in enumerate(scenes, 1):
                if not scene["lines"]:
                    raise ValueError(f"{scene_num}. sahnede replik yok.")
                scene_start = dialogue.tell()
                _silence(dialogue, SAMPLE_RATE // 4)
                _silence(effects, SAMPLE_RATE // 4)
                for line_num, line in enumerate(scene["lines"], 1):
                    cue = line["before"]
                    if cue != "none":
                        recording = cues[cue]
                        effects.write(recording)
                        _silence(dialogue, len(recording) // 2)
                    path = audio_dir / f"{scene_num:02d}-{line_num:02d}.pcm"
                    size = path.stat().st_size
                    if size < 2 or size % 2:
                        raise ValueError(f"Geçersiz PCM repliği: {path.name}")
                    with path.open("rb") as source:
                        shutil.copyfileobj(source, dialogue)
                    _silence(effects, size // 2)
                    pause_ms = line["pause_ms"]
                    if type(pause_ms) is not int or not 0 <= pause_ms <= 5000:
                        raise ValueError(f"Geçersiz duraklama: {pause_ms!r}")
                    pause = pause_ms * SAMPLE_RATE // 1000
                    _silence(dialogue, pause)
                    _silence(effects, pause)
                _silence(dialogue, SAMPLE_RATE // 4)
                _silence(effects, SAMPLE_RATE // 4)
                frames = (dialogue.tell() - scene_start) // 2
                _ambience(ffmpeg, bed, scene["ambience"], frames, scene_num)
        if len({stem.stat().st_size for stem in stems}) != 1:
            raise RuntimeError("Miks kanallarının süreleri uyuşmuyor.")

        inputs = []
        for stem in stems:
            inputs.extend(["-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", str(stem)])
        filters = (
            "[0:a]highpass=f=65,acompressor=threshold=0.16:ratio=2:attack=12:release=150,"
            "pan=stereo|c0=c0|c1=c0[voice];"
            "[1:a]pan=stereo|c0=0.9*c0|c1=0.8*c0[fx];"
            "[2:a]pan=stereo|c0=0.85*c0|c1=c0,adelay=0|8[room];"
            "[voice][fx][room]amix=inputs=3:duration=first:normalize=0,"
            "loudnorm=I=-16:TP=-1.5:LRA=9[a]"
        )
        staged = work / "pilot.mp3"
        subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", *inputs, "-filter_complex", filters,
             "-map", "[a]", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "160k", str(staged)],
            check=True,
        )
        return staged.replace(output_dir / "pilot.mp3")
