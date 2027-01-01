"""Place changes on the retimed dialogue clock and checks on the delivered MP3."""
from dataclasses import dataclass
from itertools import pairwise

import numpy as np

import radio_dynamics
from radio_score import SR

MS = SR // 1000


@dataclass(frozen=True)
class Change:
    scene: int
    line: int
    old: str
    new: str
    cut: int
    start: int
    end: int
    music: bool

    @property
    def focus(self):
        return (self.start + self.end) // 2


def _free(row):
    return (row.get("mode") != "inner" and row.get("space") != "telephone"
            and row.get("action_frame") != "reported" and not row.get("_overlap")
            and not row.get("_holds") and not row.get("_admission_window")
            and not row.get("_door_id") and not row.get("_window")
            and row.get("music_cue", "none") == "none")


def _quiet(voice, last, first):
    """Borrow only verified quiet take edges. Never cross a breath in the gap."""
    hop = 10 * MS
    lo, hi = max(0, last - 200*MS), min(len(voice), first + 200*MS)
    if first - last < 200*MS or hi - lo < hop:
        return None
    raw = voice[lo:hi]
    power = np.add.reduceat(raw*raw, np.arange(0, len(raw), hop))
    busy = np.flatnonzero(power > hop * 1e-5)  # -50 dBFS
    edges = lo + busy * hop
    if np.any((edges < first) & (edges + hop > last)):
        return None
    a = max(lo, int(edges[edges < last].max(initial=lo-hop)) + hop) + 60*MS
    b = min(hi, int(edges[edges >= first].min(initial=hi))) - 80*MS
    return a, b


def plan(locations, scenes, rows, voice, moments=()):
    """Use only the two authorised beds. A continued conversation keeps its space."""
    cuts = np.cumsum([size for _, size in locations])
    changes = []
    for left, right in pairwise(rows):
        i = left["scene"]
        if right["scene"] != i+1 or scenes[i].get("continues"):
            continue
        old, before = locations[i-1]
        new, after = locations[i]
        if (old == new or "none" in (old, new) or not _free(left) or not _free(right)
                or left.get("after", "none") != "none" or right.get("before", "none") != "none"):
            continue
        last, first = left["end_frame"], right["start_frame"]
        cut = int(cuts[i-1])
        if not last <= cut <= first:
            continue
        quiet = _quiet(voice, last, first)
        if not quiet:
            continue
        # Even two consecutive changes on a short scene must use disjoint halves.
        # Settle the new background before the next voice. Leave a long rest alone
        # until the last 1.8 s of the gap.
        a, b = quiet
        end = min(cut + after//2, b, first - 60*MS)
        start = max(cut - before//2, a, end - 1800*MS)
        if end - start < 380*MS or any(m.start < end and m.end > start for m in moments):
            continue
        music = all(r.get("music_mode") != "none" for r in (left, right))
        changes.append(Change(i+1, right["line"], old, new, cut, start, end, music))
    return changes


def release(bed, changes, lead, events, moments=()):
    """Lower the continuous score gently. Never boost a quiet gap or alter a sting."""
    dips = {}
    for change in changes:
        if not change.music:
            continue
        a = change.start - 180*MS
        b = change.end + 360*MS
        if (a < 0 or lead+b > len(bed)
                or any(m.music and m.start < b and m.end > a for m in moments)
                or radio_dynamics.reserved(events, lead+a, lead+b, allow_story=True)):
            continue
        segment = bed[lead+a:lead+b]
        if not np.any(segment):
            continue
        depth = 4.5 if change.old == "room" else 3.
        # Reach the low point at equal power, then hold through the arrival.
        down = change.focus-a
        up = b-change.end
        bottom = 10**(-depth/20)
        gain = np.full(len(segment), bottom, dtype=np.float32)
        for ramp in (gain[:down], gain[-up:][::-1]):
            ramp += (1.-bottom) * np.cos(np.linspace(0., np.pi/2, len(ramp)))**2
        segment *= gain[:, None]
        dips[change.scene] = depth
    return dips


def markers(changes, lead, dips):
    return [dict(when="scene_change", cue="ambience", scene=c.scene, line=c.line,
                 previous=c.old, arrival=c.new, start_ms=round((lead+c.start)/MS),
                 focus_ms=round((lead+c.focus)/MS), end_ms=round((lead+c.end)/MS),
                 music_dip_db=dips.get(c.scene, 0.)) for c in changes]


def inspect(mp3, changes):
    """Check the actual encoded gap, in 100 ms blocks, without a second decode."""
    result = []
    hop = 100*MS
    for change in changes:
        a, b = change["start_ms"]*MS, change["end_ms"]*MS
        piece = mp3[a:b]
        n = len(piece)//hop
        if b > len(mp3) or n < 3:
            result.append(dict(change, warnings=["short"]))
            continue
        frames = piece[:n*hop].reshape(n, hop, 2)
        stereo = np.mean(frames**2, axis=(1, 2))
        mono = np.mean(frames.mean(axis=2)**2, axis=1)
        db = 10*np.log10(stereo + 1e-12)
        loss = 10*np.log10((stereo+1e-12)/(mono+1e-12))
        audible = db > -50
        worst = float(loss[audible].max(initial=0.))
        warnings = []
        if worst > 6.:
            warnings.append("mono")
        if db.max() > max(-30., max(db[0], db[-1])+8.):
            warnings.append("swell")
        result.append(dict(change, mono_loss_db=round(worst, 1) if audible.any() else None,
                           warnings=warnings))
    return result
