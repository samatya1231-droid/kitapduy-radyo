"""Mix signed 16-bit mono dialogue with locally bundled, edited field recordings."""

import hashlib
import json
import math
import wave
import shutil
import subprocess
import sys
from array import array
from itertools import pairwise
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import radio_wordmarks


SAMPLE_RATE = 24_000
SILENCE = bytes(64 * 1024)

AUDIO = Path(__file__).resolve().parent / "audio"
AMBIENCE = {"room", "rain", "station", "harbor"}

# Leave the audible attack before the line and let only its decay cross the entrance.
CUE_TAIL = {"bell": .86, "knock": .18, "footsteps": .21, "paper": .18}


def _shared_speaker_groups(scenes):
    """Map speakers sharing multi-speaker turns takes to connected gain buckets."""
    adjacency = {}
    for scene in scenes:
        for line in scene["lines"]:
            turns = line.get("turns") or ()
            speakers = {turn["speaker"] for turn in turns if turn.get("speaker")}
            if len(speakers) > 1:
                for speaker in speakers:
                    adjacency.setdefault(speaker, set()).update(speakers)
    visited = set()
    components = []
    for speaker in sorted(adjacency):
        if speaker in visited:
            continue
        component = set()
        stack = [speaker]
        while stack:
            node = stack.pop()
            if node not in visited:
                visited.add(node)
                component.add(node)
                stack.extend(adjacency[node] - visited)
        components.append(sorted(component))
    groups = {}
    for idx, component in enumerate(components):
        key = "AB" if idx == 0 else "".join(component)
        for speaker in component:
            groups[speaker] = key
    return groups


def _shared_speakers(scenes):
    """Return speaker slots that actually participate in a multi-speaker turns take."""
    return set(_shared_speaker_groups(scenes))


def _is_shared_take(line):
    turns = line.get("turns") or ()
    return len({turn["speaker"] for turn in turns if turn.get("speaker")}) > 1


def _take_gain_role(line, shared_groups):
    turns = line.get("turns") or ()
    speakers = [turn["speaker"] for turn in turns if turn.get("speaker")]
    if len(set(speakers)) > 1:
        return shared_groups.get(speakers[0], "AB")
    role = line.get("speaker", "N")
    return shared_groups.get(role, role)


def _cast_gains(scenes, audio_dir):
    """Balance recurring voices, applying one conservative gain to each entire role."""
    windows, peaks = {}, {}
    shared_groups = _shared_speaker_groups(scenes)
    for sn, scene in enumerate(scenes, 1):
        for ln, line in enumerate(scene["lines"], 1):
            role = _take_gain_role(line, shared_groups)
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
    for speaker, group_key in shared_groups.items():
        gains[speaker] = gains.get(group_key, 1.0)
    return gains


def _dialogue_bounds(source, size, *, lead_tight=False, tail_tight=False):
    """Remove extended near-digital silence at the ends, preserving breaths.

    When an adjacent pause is tight (<= 60 ms), retain only 20 ms (2 blocks)
    instead of 80/120 ms so rapid back-and-forth exchanges stay crisp.
    """
    block_bytes = SAMPLE_RATE // 100 * 2
    pads = []
    for backwards, tight in ((False, lead_tight), (True, tail_tight)):
        quiet = 0
        while quiet + block_bytes <= size:
            source.seek(size - quiet - block_bytes if backwards else quiet)
            window = array("h", source.read(block_bytes))
            if sys.byteorder != "little":
                window.byteswap()
            if max(window) > 12 or min(window) < -12:
                break
            quiet += block_bytes
        if tight:
            keep = 2
            pads.append(quiet - keep * block_bytes if quiet > keep * block_bytes else 0)
        else:
            keep = 12 if backwards else 8
            pads.append(quiet - keep * block_bytes if quiet >= 22 * block_bytes else 0)
    return (pads[0], size - pads[1]) if sum(pads) < size else (0, size)


def _soft_clip(value: int) -> int:
    """Keep normal int16 samples bit-exact and gently saturate peaks above 30000."""
    if -30000 <= value <= 30000:
        return value
    sign = 1 if value > 0 else -1
    excess = abs(value) - 30000
    return sign * min(32767, round(30000 + 2767 * math.tanh(excess / 2767.0)))


def _apply_edge_fades(samples, *, fade_in=False, fade_out=False, fade_ms=8):
    """Apply smooth half-cosine edge fades at tightened cut boundaries."""
    n = len(samples)
    fade = min(n // 2, round(fade_ms * SAMPLE_RATE / 1000))
    if fade <= 0:
        return
    if fade_in:
        for i in range(fade):
            w = 0.5 * (1.0 - math.cos(math.pi * i / fade))
            samples[i] = round(samples[i] * w)
    if fade_out:
        for i in range(fade):
            w = 0.5 * (1.0 - math.cos(math.pi * i / fade))
            samples[n - 1 - i] = round(samples[n - 1 - i] * w)


def _line_speakers(line):
    """Return (opening_speaker, closing_speaker) for a solo line or multi-turn take."""
    turns = line.get("turns")
    if turns:
        return turns[0].get("speaker", "N"), turns[-1].get("speaker", "N")
    speaker = line.get("speaker", "N")
    return speaker, speaker


def _edge_power(pcm, step):
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    return [sum(v*v for v in samples[i:i+step]) / step
            for i in range(0, len(samples)-step+1, step)]


def _clear_overlap(tail, head, requested, *, protect_edge=False, word_edges=None, takeover=False):
    """Slide an intentional interruption back out if two strong syllables collide.

    Work on the original takes before summing them. Preserve every speech sample
    and limit the overlap to a fifth of either line. Never chase a quiet vowel
    farther into the previous word.
    """
    step = SAMPLE_RATE // 100
    maximum = min(requested, len(tail)//10, len(head)//10, 13*step)
    if maximum < 4*step:
        return 0

    n = min(50, len(tail)//(2*step), len(head)//(2*step))
    a, b = _edge_power(tail[-2*n*step:], step), _edge_power(head[:2*n*step], step)
    # Require an unambiguous low-energy landing. A loud ending takes priority.
    if min(max(a), max(b)) < 100**2:
        return 0
    left, right = max(a)*.06, max(b)*.06
    if protect_edge:
        # A soft final consonant can be far below the actor's peak. Permit only
        # a near-silent tail or lead under the other voice, with a 10 ms margin.
        left, right = min(left, 45**2), min(right, 45**2)
        quiet_tail = next((i for i, x in enumerate(reversed(a)) if x >= left), 0)
        quiet_head = next((i for i, y in enumerate(b) if y >= right), 0)
        quiet = max(0, quiet_tail + quiet_head - 1)*step
        if word_edges is None:
            return min(maximum, quiet)
        # Both edges refer to verified words on these exact trimmed takes.
        trailing, leading = word_edges
        # Only a verified, gently decaying vowel can meet the incoming attack.
        # Never trim either actor or push through a second peak.
        if takeover and min(trailing, leading) >= 0:
            count = min(maximum // step, (trailing + leading + 3*step) // step)
            release = a[-count:] if count else []
            if (count and count*step > trailing + leading
                    and max(release) < min(500**2, max(a)*.01)
                    and max(a[-count-9:-count], default=0) > max(a)*.05
                    and release[-1] <= release[0] and all(v < right for v in b[:leading//step])):
                return count * step
        # Otherwise leave 40 ms between words, including soft consonants.
        limit = min(maximum, max(0, trailing + leading - 4*step))
        if limit <= quiet:
            return limit

        def soft_edge(levels, quiet_blocks, available):
            # At most five additional 10 ms windows per voice, entirely
            # outside the word. Stop on the first strong block, no skipping.
            threshold = min(180**2, max(levels)*.004)
            extra = min(quiet_blocks + 5, max(0, available//step - 2))
            return next((i for i, v in enumerate(levels[:extra]) if v >= threshold), extra)

        release = soft_edge(a[::-1], quiet_tail, trailing)
        attack = soft_edge(b, quiet_head, leading)
        return min(limit, max(quiet, (release + attack - 1)*step))
    for count in range(maximum//step, 3, -1):
        if all(x < left or y < right for x, y in zip(a[-count:], b[:count])):
            return count*step
    return 0


def _quick_overlap(tail, head, previous, marks):
    """Meet only a verified fading vowel. Otherwise keep the actors apart."""
    earlier = previous.get("word_frames")
    if not marks or not earlier:
        return 0, 0
    step = SAMPLE_RATE//100
    trailing = previous["end"]-previous["start"]-earlier[-1][1]
    leading = marks[0][0]
    if (min(trailing, leading) < 0 or trailing+leading > 5*step
            or min(v-u for u, v in (earlier[-1], marks[0])) < 12*step):
        return 0, 0
    overlap = _clear_overlap(tail, head, 8*step, protect_edge=True,
                             word_edges=(trailing, leading), takeover=True)
    shared = overlap-trailing-leading
    if not 0 < shared <= 3*step:
        return 0, 0
    # Don't mistake digital padding, an intake or a renewed syllable for
    # a trailing vowel. Compare only the last few 10 ms windows.
    power = _edge_power(tail[-2*overlap:], step)
    if (power[0] < 45**2 or power[-1] > .6*power[0]
            or any(y > max(45**2, 1.2*x) for x, y in pairwise(power))):
        return 0, 0
    return overlap, shared


def _measured_overlap(tail, head, previous, marks, window_ms, limit_ms):
    """Return (take overlap, word overlap) in frames. Never trim either voice."""
    earlier = previous.get("word_frames")
    if not earlier or not marks or type(window_ms) is not int or not 0 < window_ms <= 30:
        return 0, 0
    ms = SAMPLE_RATE//1000
    step = 5*ms
    trailing = previous["end"]-previous["start"]-earlier[-1][1]
    leading = marks[0][0]
    share = window_ms*ms
    overlap = trailing+leading+share
    if (min(trailing, leading) < 0 or min(b-a for a, b in (earlier[-1], marks[0])) < 120*ms
            or overlap > min(limit_ms*ms, len(tail)//10, len(head)//10)):
        return 0, 0
    # Align the last 90 ms of the word and its release independently of padding.
    start = len(tail)//2-trailing-share
    if start < 90*ms:
        return 0, 0
    prior = _edge_power(tail[2*(start-90*ms):2*start], step)
    release = _edge_power(tail[2*start:], step)
    attack = _edge_power(head[2*leading:2*(leading+share)], step)
    # Reject silence posing as speech, a second attack, or a word mark
    # that hides an audible breath. Never duck a syllable to make it fit.
    if (len(release) < 3 or len(attack) < 3 or min(attack[:2]) < 100**2
            or release[0] < 45**2 or max(release) > min(500**2, .01*max(prior))
            or release[-1] > .7*release[0]
            or any(y > max(45**2, 1.35*x) for x, y in pairwise(release))
            or any(p > 45**2 for p in _edge_power(head[:2*leading], step))):
        return 0, 0
    return overlap, share


def _effective_pauses(lines):
    """Validate pause_ms (-250..5000) and clamp negative pauses unless speakers differ."""
    pauses = []
    for idx, line in enumerate(lines):
        pause_ms = line["pause_ms"]
        if type(pause_ms) is not int or not -250 <= pause_ms <= 5000:
            raise ValueError(f"Geçersiz duraklama: {pause_ms!r}")
        if pause_ms < 0:
            if idx + 1 >= len(lines):
                pause_ms = 0
            else:
                _, prev_speaker = _line_speakers(line)
                next_speaker, _ = _line_speakers(lines[idx + 1])
                if prev_speaker == next_speaker:
                    pause_ms = 0
        pauses.append(pause_ms)
    return pauses


class _Stem:
    """Seekable 16-bit mono PCM stem supporting sample-accurate overlaps."""

    def __init__(self, path):
        self.path = path
        self.file = path.open("w+b")
        self.frames = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.file.close()

    def pad_to(self, target_frames):
        if target_frames > self.frames:
            self.file.seek(self.frames * 2)
            _silence(self.file, target_frames - self.frames)
            self.frames = target_frames

    def fade_region(self, start_frame, end_frame, *, target_db=-2.0, ramp_ms=15):
        """Gently attenuate an overlapped tail to target_db with a smooth onset ramp."""
        start_frame = max(0, start_frame)
        end_frame = min(self.frames, end_frame)
        count = end_frame - start_frame
        if count <= 0:
            return
        self.file.seek(start_frame * 2)
        samples = array("h", self.file.read(count * 2))
        if sys.byteorder != "little":
            samples.byteswap()
        target_gain = 10 ** (target_db / 20.0)
        ramp = max(1, min(count, round(ramp_ms * SAMPLE_RATE / 1000)))
        for i in range(count):
            if i < ramp:
                t = 0.5 * (1.0 - math.cos(math.pi * i / ramp))
                factor = 1.0 + (target_gain - 1.0) * t
            else:
                factor = target_gain
            samples[i] = round(samples[i] * factor)
        if sys.byteorder != "little":
            samples.byteswap()
        self.file.seek(start_frame * 2)
        self.file.write(samples.tobytes())

    def mix_pcm(self, start_frame, pcm_bytes, *, gain=1.0, fade_in=False, fade_out=False):
        if not pcm_bytes:
            return
        if start_frame > self.frames:
            self.pad_to(start_frame)
        n = len(pcm_bytes) // 2
        overlap = min(n, max(0, self.frames - start_frame))
        if overlap == 0 and gain == 1 and not fade_in and not fade_out:
            self.file.seek(start_frame * 2)
            self.file.write(pcm_bytes)
            self.frames = max(self.frames, start_frame + n)
            return
        samples = array("h", pcm_bytes)
        if sys.byteorder != "little":
            samples.byteswap()
        if gain != 1:
            for i in range(n):
                samples[i] = _soft_clip(round(samples[i] * gain))
        if fade_in or fade_out:
            _apply_edge_fades(samples, fade_in=fade_in, fade_out=fade_out)
        if overlap > 0:
            self.file.seek(start_frame * 2)
            existing = array("h", self.file.read(overlap * 2))
            if sys.byteorder != "little":
                existing.byteswap()
            for i in range(overlap):
                samples[i] = _soft_clip(existing[i] + samples[i])
        if sys.byteorder != "little":
            samples.byteswap()
        self.file.seek(start_frame * 2)
        self.file.write(samples.tobytes())
        self.frames = max(self.frames, start_frame + n)


def _write_dry_voices(ffmpeg, dialogue_path, narrator_path, work):
    """Combine dialogue + narrator stems sample-for-sample and encode 24 kHz mono 16-bit FLAC."""
    dry_pcm = work / "dry_voices.pcm"
    with dialogue_path.open("rb") as d_src, narrator_path.open("rb") as n_src, dry_pcm.open("wb") as dst:
        while True:
            d_raw = d_src.read(len(SILENCE))
            n_raw = n_src.read(len(SILENCE))
            if not d_raw and not n_raw:
                break
            if len(d_raw) != len(n_raw):
                raise RuntimeError("Miks kanallarının süreleri uyuşmuyor.")
            zero = SILENCE[:len(d_raw)]
            if d_raw == zero:
                dst.write(n_raw)
            elif n_raw == zero:
                dst.write(d_raw)
            else:
                d_samples = array("h", d_raw)
                n_samples = array("h", n_raw)
                if sys.byteorder != "little":
                    d_samples.byteswap()
                    n_samples.byteswap()
                mixed = array("h", (_soft_clip(a + b) for a, b in zip(d_samples, n_samples)))
                if sys.byteorder != "little":
                    mixed.byteswap()
                dst.write(mixed.tobytes())
    staged = work / "dry_voices.flac"
    subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-y",
         "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", str(dry_pcm),
         "-c:a", "flac", "-sample_fmt", "s16", str(staged)],
        check=True,
    )
    return staged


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


def _mix_pass(cmd, seconds, **options):
    """Bound both loudness passes. Outputs are null or a private temporary MP3."""
    timeout = max(30, math.ceil(seconds * .5))
    try:
        return subprocess.run(cmd, timeout=timeout, **options)
    except subprocess.TimeoutExpired:
        print("Miks zaman aşımına uğradı. Aynı seslerle tek iş parçacığında yeniden deneniyor.", flush=True)
    # run() has stopped and reaped the first encoder. Only replace its partial output.
    retry = [cmd[0], "-y", "-filter_complex_threads", "1", *cmd[1:]]
    return subprocess.run(retry, timeout=timeout * 2, **options)


def render(scenes: list, audio_dir: Path, output_dir: Path, *, announcements=None) -> Path:
    """Anchor each cue to its line of dialogue, mix all scenes, and return the MP3."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Miks için ffmpeg gerekli.")
    if not scenes:
        raise ValueError("Mikslenecek sahne yok.")

    audio_dir, output_dir = Path(audio_dir), Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    shared_groups = _shared_speaker_groups(scenes)
    gains = _cast_gains(scenes, audio_dir)
    needed = {line["before"] for scene in scenes for line in scene["lines"] if line["before"] != "none"}
    cues = {name: _read_cue(name) for name in needed}
    locations = []
    timeline = []
    with TemporaryDirectory(dir=output_dir) as temp:
        work = Path(temp)
        stems = [work / (name + ".pcm") for name in ("dialogue", "narrator", "effects", "ambience")]
        with (_Stem(stems[0]) as dialogue, _Stem(stems[1]) as narrator,
              _Stem(stems[2]) as effects, stems[3].open("wb", buffering=0) as bed):
            if announcements:
                from radio_announcer import lay
                channels = dialogue, narrator, effects
                intro = lay(announcements, "intro", channels, locations)
            for scene_num, scene in enumerate(scenes, 1):
                lines = scene["lines"]
                if not lines:
                    raise ValueError(f"{scene_num}. sahnede replik yok.")
                pauses = _effective_pauses(lines)
                scene_start = dialogue.frames
                cursor = scene_start + SAMPLE_RATE // 4
                prev_start = prev_end = cursor
                prev_stem = None
                prev_tail = b""
                for idx, line in enumerate(lines):
                    line_num = idx + 1
                    cue = line["before"]
                    role = line.get("speaker", "N")
                    gain_role = _take_gain_role(line, shared_groups)
                    close = role == "N" or line.get("perspective") in ("narration", "inner")
                    active = narrator if close else dialogue
                    path = audio_dir / f"{scene_num:02d}-{line_num:02d}.pcm"
                    raw_size = path.stat().st_size
                    if raw_size < 2 or raw_size % 2:
                        raise ValueError(f"Geçersiz PCM repliği: {path.name}")
                    prev_pause = pauses[idx - 1] if idx > 0 else None
                    cur_pause = pauses[idx]
                    lead_tight = idx > 0 and cue == "none" and prev_pause <= 60
                    tail_tight = idx + 1 < len(lines) and lines[idx + 1]["before"] == "none" and cur_pause <= 60
                    with path.open("rb") as source:
                        start, end = _dialogue_bounds(source, raw_size,
                                                      lead_tight=lead_tight, tail_tight=tail_tight)
                        size = end - start
                        source.seek(start)
                        pcm_bytes = source.read(size)
                        if len(pcm_bytes) != size:
                            raise ValueError("Ses dosyası miks sırasında kısaldı.")
                    line_frames = size // 2
                    turns = line.get("turns", [line])
                    marks = None
                    if path.with_suffix(".words").is_file():
                        text = " ".join(t["text"] for t in turns)
                        marks = radio_wordmarks.read(path, path.read_bytes(), text, start//2, line_frames)
                    shared = 0
                    opening = turns[0]
                    window = opening.get("_entry_window_ms")
                    cut = idx > 0 and prev_pause < 0 and window is not None
                    if cut:
                        # Default to a separate attack even for an explicit negative pause.
                        cursor = prev_end + round(.055*SAMPLE_RATE)
                    if window is not None and idx and cue == "none":
                        overlap = 0
                        if (active is prev_stem is dialogue
                                and _line_speakers(lines[idx-1])[1] != _line_speakers(line)[0]
                                and ((cut and opening.get("_handoff") == "cut_in")
                                     or (0 <= prev_pause <= 300 and opening.get("_handoff") == "pickup"))):
                            overlap, shared = _measured_overlap(
                                prev_tail, pcm_bytes, timeline[-1], marks, window, -prev_pause if cut else 180)
                        first_frame = prev_end-overlap if overlap else cursor
                    elif (idx and 0 <= prev_pause <= 300 and cue == "none" and opening.get("_quick_edge")
                            and turns[0].get("_handoff") == "pickup" and active is prev_stem is dialogue
                            and _line_speakers(lines[idx-1])[1] != _line_speakers(line)[0]):
                        # Only at a natural take boundary. Never split a shared
                        # performance or schedule another request for an overlap.
                        overlap, shared = _quick_overlap(prev_tail, pcm_bytes, timeline[-1], marks)
                        first_frame = prev_end-overlap if overlap else cursor
                    elif idx > 0 and prev_pause < 0 and window is None:
                        requested = abs(prev_pause) * SAMPLE_RATE // 1000
                        overlap = min(requested, max(0, prev_end - prev_start - 1))
                        if opening.get("_handoff") == "cut_in":
                            word_edges = None
                            takeover = False
                            previous_marks = timeline[-1].get("word_frames")
                            if opening.get("_entrance") == "cut" and marks and previous_marks:
                                word_edges = (prev_end - prev_start - previous_marks[-1][1], marks[0][0])
                                takeover = (opening.get("_takeover", False)
                                            and min(v-u for u, v in (previous_marks[-1], marks[0]))
                                            >= round(.12*SAMPLE_RATE))
                            overlap = _clear_overlap(prev_tail, pcm_bytes, overlap,
                                                     protect_edge=opening.get("_protect_edge", False),
                                                     word_edges=word_edges, takeover=takeover)
                            print(f"Araya giriş · {scene_num:02d}-{line_num:02d} · "
                                  f"{round(overlap * 1000 / SAMPLE_RATE)} ms", flush=True)
                        first_frame = prev_end - overlap
                        if cue != "none":
                            recording = cues[cue]
                            tail = min(line_frames, round(CUE_TAIL[cue] * SAMPLE_RATE))
                            lead = len(recording) // 2 - tail
                            effects.mix_pcm(max(scene_start, first_frame - lead), recording)
                        if overlap > 0 and prev_stem is not None and not opening.get("_protect_edge"):
                            prev_stem.fade_region(first_frame, prev_end, target_db=-2.0)
                    else:
                        if cue != "none":
                            recording = cues[cue]
                            tail = min(line_frames, round(CUE_TAIL[cue] * SAMPLE_RATE))
                            lead = len(recording) // 2 - tail
                            effects.mix_pcm(cursor, recording)
                            first_frame = cursor + lead
                        else:
                            first_frame = cursor
                    end_frame = first_frame + line_frames
                    spans = path.with_suffix(".spans")
                    bounds = []
                    if len(turns) > 1 and spans.is_file():
                        saved = json.loads(spans.read_text(encoding="utf-8"))
                        if hashlib.sha256(path.read_bytes()).hexdigest() == saved["sha256"]:
                            bounds = [[first_frame + max(0, a - start // 2),
                                       first_frame + min(line_frames, b - start // 2)]
                                      for a, b in saved["frames"]]
                    timeline.append({
                        "scene": scene_num, "take": line_num,
                        "start": first_frame, "end": end_frame,
                        "start_ms": round(1000 * first_frame / SAMPLE_RATE),
                        "end_ms": round(1000 * end_frame / SAMPLE_RATE),
                        "count": len(turns), "bounds": bounds,
                    })
                    if marks:
                        timeline[-1]["word_frames"] = marks
                    if shared:
                        timeline[-1]["quick_entry"] = {"kind": turns[0]["_entrance"], "status": "overlap",
                                                      "word_overlap_ms": round(1000*shared/SAMPLE_RATE)}
                        if window is not None:
                            timeline[-1]["quick_entry"]["take_overlap_ms"] = round(1000*overlap/SAMPLE_RATE)
                    elif cut:
                        timeline[-1]["quick_entry"] = {"kind": "cut", "status": "protected"}
                    if any(t.get("_ambient") for t in turns):
                        timeline[-1]["ambient_voices"] = [t.get("_ambient") for t in turns]
                    print(f"Miks {scene_num:02d}-{line_num:02d} · {role} · "
                          f"{first_frame/SAMPLE_RATE:.3f}–{end_frame/SAMPLE_RATE:.3f} sn",
                          flush=True)
                    active.mix_pcm(first_frame, pcm_bytes, gain=gains.get(gain_role, 1),
                                   fade_in=lead_tight, fade_out=tail_tight)
                    tail_end = max(prev_end, end_frame) if (idx > 0 and prev_pause < 0) else end_frame
                    cursor = tail_end + (cur_pause * SAMPLE_RATE // 1000 if cur_pause > 0 else 0)
                    prev_start, prev_end, prev_stem = first_frame, end_frame, active
                    prev_tail = pcm_bytes[-2*SAMPLE_RATE:]
                scene_end = max(cursor, dialogue.frames, narrator.frames, effects.frames) + SAMPLE_RATE // 4
                dialogue.pad_to(scene_end)
                narrator.pad_to(scene_end)
                effects.pad_to(scene_end)
                locations.append((scene["ambience"], scene_end - scene_start))
            if announcements:
                outro = lay(announcements, "outro", channels, locations)
            _room_track(ffmpeg, bed, locations)
        if len({stem.stat().st_size for stem in stems}) != 1:
            raise RuntimeError("Miks kanallarının süreleri uyuşmuyor.")
        dry_staged = _write_dry_voices(ffmpeg, stems[0], stems[1], work)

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
        seconds = stems[0].stat().st_size / (2 * SAMPLE_RATE)
        measure = _mix_pass(
            [ffmpeg, "-nostdin", "-nostats", "-hide_banner", *inputs, "-filter_complex",
             filters + target + ":print_format=json[a]", "-map", "[a]", "-f", "null", "-"],
            seconds, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        stats = json.loads(measure.stderr[measure.stderr.rindex("{"):measure.stderr.rindex("}") + 1])
        measured = {"measured_I": float(stats["input_i"]), "measured_LRA": float(stats["input_lra"]),
                    "measured_TP": float(stats["input_tp"]), "measured_thresh": float(stats["input_thresh"]),
                    "offset": float(stats["target_offset"])}
        if all(math.isfinite(v) for v in measured.values()):
            target += ":linear=true" + "".join(f":{key}={value}" for key, value in measured.items())
        staged = work / "pilot.mp3"
        _mix_pass(
            [ffmpeg, "-nostdin", "-v", "error", *inputs, "-filter_complex", filters + target + "[a]",
             "-map", "[a]", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "160k", str(staged)],
            seconds, check=True,
        )
        metadata = {
            "sample_rate": SAMPLE_RATE,
            "takes": timeline,
            "sha256": hashlib.sha256(staged.read_bytes()).hexdigest(),
            "dry_voices_sha256": hashlib.sha256(dry_staged.read_bytes()).hexdigest(),
        }
        if announcements:
            metadata["announcements"] = dict(announcements[0], intro_frames=intro, outro_frames=outro)
        script = output_dir / "senaryo.json"
        if script.is_file():
            metadata["script_sha256"] = hashlib.sha256(script.read_bytes()).hexdigest()
        dry_staged.replace(output_dir / "dry_voices.flac")
        (output_dir / "kayitlar.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return staged.replace(output_dir / "pilot.mp3")
