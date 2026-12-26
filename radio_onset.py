"""Check either edge against the dialogue stem, without guessing a missing phoneme."""
from dataclasses import dataclass

import numpy as np

from radio_score import SR

MS = SR // 1000
HOP = 20 * MS
HEAD = 6  # 120 ms at the first sustained sound, not at a fixed offset in the take


@dataclass
class Opening:
    start: int
    voice: np.ndarray
    dry_db: np.ndarray
    preroll: int
    protect: bool
    ending: bool = False

    def read(self, signal, length):
        """Always analyse from the outside inward, but keep the actual edit clock."""
        if self.ending:
            if self.start > len(signal):
                return signal[:0]
            return signal[self.start-length:self.start][::-1]
        return signal[self.start:self.start+length]


def _db(power):
    return 10 * np.log10(power + 1e-12)


def _levels(samples):
    return _db(np.mean(samples.reshape(len(samples)//HOP, -1)**2, axis=1))


def collect(rows, dry, directed, edits=(), *, ending=False):
    """Keep only short, time-matched dialogue excerpts before adding any background."""
    leads = {e["target"]["line"]: e["preroll_ms"] for e in edits if e["target"]["start_ms"] == 0}
    openings = {}
    for row in rows:
        if row.get("_overlap") or row["boundary"] not in ("tek", "ayrı", "ölçülen"):
            continue
        line = row["line"]
        lead = 0 if ending else leads.get(line, 0)
        start = row["start_frame"] - lead * MS
        end = min(row["end_frame"], len(dry), len(directed))
        if start < 0 or end-start < 300*MS:
            continue
        # A reviewed splice may start just before the original take. A click
        # must not steal the opening from the actual word after it.
        n = min(48, (end-start)//(10*MS))
        samples = dry[start:end]
        if ending:
            samples = samples[::-1]
        probe = samples[:n*10*MS].reshape(n, -1)
        levels = _db(np.var(probe, axis=1))
        active = levels > -45
        onset = next((i for i in range(n-2) if active[i:i+3].all()
                      and np.count_nonzero(levels[i:i+16] > -38) >= 5), None)
        if onset is None:
            continue
        pad = onset * 10*MS
        count = min(32, (end-start-pad)//HOP)
        if count < 14:
            continue
        edge = end-pad if ending else start+pad
        if not ending and row["boundary"] == "ölçülen" and row.get("_clock"):
            _, _, first, last, _ = row["_clock"][0]
            if not first-140*MS <= edge <= last:
                continue
        if ending and row.get("_clock") and row["_clock"][-1][4] == "word":
            # Do not treat a breath long after the last verified word as its ending.
            _, _, first, last, _ = row["_clock"][-1]
            if not first <= edge <= last+140*MS:
                continue
        safe = (row["boundary"] != "ölçülen" and not row.get("_intentional") and row.get("mode") != "inner"
                and row.get("space") != "telephone" and not row.get("_keep_air"))
        clip = directed[edge-count*HOP:edge][::-1] if ending else directed[edge:edge+count*HOP]
        openings[line] = Opening(edge, clip.copy(), _levels(samples[pad:pad+count*HOP]), lead, safe, ending)
    return openings


def _bands(stereo):
    # Use the strongest voice band in each 20 ms window. Preserve low
    # ambience and never combine opposite-polarity channels before analysis.
    frames = stereo[:HEAD*HOP].reshape(HEAD, HOP, 2)
    window = np.hanning(HOP)
    spectrum = np.fft.rfft(frames * window[None, :, None], axis=1)
    power = np.mean(abs(spectrum)**2, axis=2) * (2 / (HOP * (window @ window)))
    return _db(np.stack([power[:, a:b].sum(axis=1) for a, b in ((5, 25), (25, 80), (80, 160))], axis=1))


def protect(openings, bus, layer):
    """Give a masked speech edge room on the isolated effects or music bus only."""
    changes = []
    for line, ref in openings.items():
        start = ref.start - HEAD*HOP if ref.ending else ref.start
        stop = start + HEAD*HOP
        if not ref.protect or stop > len(bus) or not np.any(bus[start:stop]):
            continue
        speech = _bands(ref.voice)
        strongest = speech.argmax(axis=1)
        voice = speech[np.arange(HEAD), strongest]
        bed = _bands(ref.read(bus, HEAD*HOP))[np.arange(HEAD), strongest]
        # Ignore the dying tail of a clear vowel, but keep a quiet initial
        # fricative ahead of the first loud vowel eligible for protection.
        # A suffix may already be much softer than the preceding vowel. Only
        # consider its quieter bands when the dry track still has speech and
        # the competing layer itself is clearly audible.
        audible = voice > -42
        if ref.ending:
            audible |= (voice > -48) & (ref.dry_db[:HEAD] > -45) & (bed > -44)
        risk = audible & (voice >= np.maximum.accumulate(voice)-24) & (bed >= voice-3)
        # Require consecutive frames. A single attack is often the cue itself.
        if not _pair(risk):
            continue
        limit = 4.5 if ref.ending and _pair(risk & (bed > voice+3)) else 3.
        cut = round(float(np.clip(np.max(bed[risk]-voice[risk])+4, 1.5, limit)), 1)
        attack, release = (75, 75) if ref.ending else (25, 75)
        a, b = max(0, start-attack*MS), min(len(bus), stop+release*MS)
        env = np.ones(b-a)
        for side, length in ((env, start-a), (env[::-1], b-stop)):
            if length:
                side[:length] = .5-.5*np.cos(np.linspace(0, np.pi, length))
        bus[a:b] *= (1 + env * (10**(-cut/20)-1))[:, None]
        changes.append({"line": line, "layer": layer, "cut_db": cut})
    return changes


def _pair(mask):
    return bool(np.any(mask[:-1] & mask[1:]))


def compare(ref, programme):
    """A loud unrelated sound does not prove the original speech survived encoding."""
    delivered = ref.read(programme, len(ref.voice))
    if len(delivered) < len(ref.voice):
        return "uncertain"
    # Estimate the local mastering gain on later, well-matched speech.
    # The two stereo vectors stay separate in the dot product.
    x = ref.voice.reshape(len(ref.dry_db), -1).astype(np.float64)
    y = delivered.reshape(x.shape).astype(np.float64)
    xx = np.mean(x*x, axis=1)
    yy = np.mean(y*y, axis=1)
    xy = np.mean(x*y, axis=1)
    corr = xy / np.sqrt((xx+1e-12)*(yy+1e-12))
    voice = _db(xx)
    later = (np.arange(len(xx)) >= HEAD+2) & (voice > -38) & (ref.dry_db > -38)
    if np.count_nonzero(later) < 4:
        return "uncertain"
    # Pitch changes can legitimately change the waveform before the mix.
    # At that stage compare level only, relative to the same line.
    active = ref.dry_db[:HEAD] > -43
    shift = voice - ref.dry_db
    if _pair(active & (shift[:HEAD] < np.median(shift[later])-12)):
        return "studio_loss"
    matched = later & (corr > .8)
    if np.count_nonzero(matched) < 4:
        return "uncertain"
    gain = np.median((_db(yy)-voice)[matched])
    active &= voice[:HEAD] > -43
    if _pair(active & (_db(yy[:HEAD])-voice[:HEAD] < gain-12)):
        return "mix_loss"
    if _pair(active & (corr[:HEAD] < .45)):
        return "competition"
    return "present" if _pair(active & (corr[:HEAD] > .7)) else "uncertain"
