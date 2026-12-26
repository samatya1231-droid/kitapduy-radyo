"""Short listening queue from unresolved checks, always on the delivered MP3 clock."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from radio_score import SR

MS = SR // 1000
GAP = 350
FILENAME = "son-dinleme.mp3"


def plan(check, rows, pauses):
    """Keep each example next to its suspect take, including in the portable copy."""
    clips = []
    total = check["duration_ms"]
    by_line = {row["line"]: row for row in rows}
    breaths = [r["radio_start_ms"]+t for r in rows for t in pauses.get(r["line"], ())]

    def add(i, at, a, b, role):
        a, b = max(0, a), min(total, b)
        if b <= a:
            return
        if clips and role == "issue" and clips[-1]["role"] == role:
            prev = clips[-1]
            # Do not replay the same moment for several coincident warnings.
            if ((abs(at-prev["at_ms"]) <= 1400 or (a == prev["start_ms"] and b == prev["end_ms"]))
                    and a <= prev["end_ms"]
                    and max(b, prev["end_ms"])-min(a, prev["start_ms"]) <= 9000):
                prev["start_ms"] = min(a, prev["start_ms"])
                prev["end_ms"] = max(b, prev["end_ms"])
                prev["indices"].append(i)
                return
        clips.append(dict(start_ms=a, end_ms=b, at_ms=at, role=role, indices=[i]))

    def voice(i, number, role):
        row = by_line[number]
        at = row["radio_start_ms"]
        end = next((p for p in pauses.get(number, ()) if 2300 <= p <= 4500), 3750)
        add(i, at, at-200, min(at+end, row["radio_end_ms"]+180), role)

    for i, hit in enumerate(check["findings"]):
        at = hit["at_ms"]
        if "reference" in hit:
            voice(i, hit["reference"], "reference")
            voice(i, hit["line"], "comparison")
        elif hit["kind"] == "silence":
            a, b = hit["start_ms"], hit["end_ms"]
            left = by_line[hit["line"]]["radio_start_ms"]
            start = left-100 if a-left <= 2100 else a-1500
            stop = min((t for t in breaths if b+500 <= t <= b+1850),
                       key=lambda t: abs(t-b-1150), default=b+1150)
            if b-a > 5000:
                add(i, a, start, a+750, "gap_start")
                add(i, b, b-750, stop, "gap_end")
            else:
                add(i, at, start, stop, "issue")
        elif hit["kind"] in ("music", "mask", "speech_rate", "syllable_clarity",
                             "weak_word", "rapid_cluster") and hit["line"] in by_line:
            row = by_line[hit["line"]]
            # Play the whole short utterance once instead of fragments of its neighbours.
            start, stop = row["radio_start_ms"], row["radio_end_ms"]
            if stop-start <= 6500:
                add(i, at, start-220, stop+220, "issue")
            else:
                add(i, at, at-2250, at+3000, "issue")
        else:
            a, b = at-2250, at+3000
            for row in rows:
                start, stop = row["radio_start_ms"], row["radio_end_ms"]
                if start < a < stop or start < b < stop:
                    points = [start, stop] + [start+t for t in pauses.get(row["line"], ())]
                    if start < a < stop:
                        a = max((p for p in points if a-1600 <= p <= a), default=a)
                    if start < b < stop:
                        b = min((p for p in points if b <= p <= b+1600), default=b)
            add(i, at, a, b, "issue")
    duration = 0
    for clip in clips:
        if duration:
            duration += GAP
        clip["review_ms"] = duration
        duration += clip["end_ms"]-clip["start_ms"]
    return dict(clips=clips, duration_ms=duration)


def _encode(folder, clips):
    # Decode the master once. A reference can be later than the suspect line.
    # Keep temporary PCM on disk, with only one short clip in memory.
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe"]
    raw = ["-ar", str(SR), "-ac", "2", "-f", "s16le"]
    with TemporaryDirectory(dir=folder) as tmp:
        tmp = Path(tmp)
        pcm, reel = tmp/"master.pcm", tmp/"review.pcm"
        subprocess.run(cmd + ["-f", "mp3", "-i", str(folder/"radyo.mp3"), *raw, str(pcm)], check=True)
        with pcm.open("rb") as source, reel.open("wb") as dest:
            for n, clip in enumerate(clips):
                frames = (clip["end_ms"]-clip["start_ms"])*MS
                source.seek(clip["start_ms"]*MS*4)
                samples = np.fromfile(source, "<i2", count=2*frames)
                if len(samples) != frames*2:
                    raise ValueError("Dinleme kesiti MP3 sınırını aşıyor.")
                samples = samples.reshape(-1, 2)
                fade = np.linspace(0, 1, min(20*MS, frames//2))[:, None]
                if len(fade):
                    samples[:len(fade)] = samples[:len(fade)]*fade
                    samples[-len(fade):] = samples[-len(fade):]*fade[::-1]
                if n:
                    dest.write(bytes(GAP*MS*4))
                samples.tofile(dest)
        target = tmp/FILENAME
        subprocess.run(cmd + [*raw, "-i", str(reel), "-c:a", "libmp3lame", "-b:a", "160k",
                              str(target)], check=True)
        target.replace(folder/FILENAME)


def prepare(folder, check, rows, pauses):
    review = plan(check, rows, pauses)
    check["review"] = review
    (folder/FILENAME).unlink(missing_ok=True)
    if review["clips"]:
        try:
            _encode(folder, review["clips"])
        except (OSError, subprocess.SubprocessError, ValueError):
            print("Kısa MP3 hazırlanamadı. İşaretler ses-kontrol.html içinde dinlenebilir.")
        else:
            review["file"] = FILENAME
            print(f"Son dinleme · {len(review['clips'])} kesit, {review['duration_ms']/1000:.1f} saniye.")
