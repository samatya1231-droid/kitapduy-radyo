"""Read-only listening checks. All public markers use the delivered MP3 clock."""
from collections import defaultdict

import numpy as np

from radio_listen import distance
from radio_score import SR
from radio_timbre import expressive
from radio_voice import drift, profile

MS = SR // 1000
HOP = 20 * MS
WINDOW = np.hanning(HOP).astype(np.float32)


def _db(power):
    return 10 * np.log10(power + 1e-12)


def _power(audio):
    """20 ms, mean power across both ears. Limit temporary copies to 5 s."""
    out = np.empty(len(audio)//HOP, np.float32)
    for i in range(0, len(out), 250):
        block = audio[i*HOP:min(i+250, len(out))*HOP]
        out[i:i+250] = np.mean((block**2).reshape(len(block)//HOP, -1), axis=1)
    return out


def _bands(stereo):
    """Compare speech body and articulation separately, without mono cancellation."""
    out = np.full((len(stereo)//HOP, 2), -120., np.float32)
    scale = 2 / (HOP * np.sum(WINDOW**2))
    for i in range(0, len(out), 250):
        block = stereo[i*HOP:min(i+250, len(out))*HOP]
        if not np.any(block):
            continue
        samples = block.reshape(-1, HOP, 2) * WINDOW[None, :, None]
        power = np.mean(abs(np.fft.rfft(samples, axis=1))**2, axis=2) * scale
        for j, band in enumerate((slice(7, 25), slice(25, 100))):  # 350–1250 and 1250–5000 Hz
            out[i:i+250, j] = _db(power[:, band].sum(axis=1))
    return out


def _runs(mask, minimum):
    edges = np.diff(np.r_[False, mask, False].astype(np.int8))
    for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if b-a >= minimum:
            yield int(a), int(b)


def _conflicts(voice, fx):
    # At least 100 ms of real competing energy in the same band.
    conflict = (voice > -41) & (fx > -39) & (fx >= voice-3)
    return _runs(conflict.any(axis=1), 5)


def _edge_is_hot(x):
    # Test the unshaped take: the studio fades its outer 35 ms. A quiet
    # pad, an isolated click or a decaying breath is not a clipped word.
    near = x[:60*MS].reshape(6, -1)
    db = _db(np.mean(near**2, axis=1))
    return min(db[:2]) > -32 and min(db[:2]) > np.max(db)-10 and sum(db > -35) >= 5


def _changes(rows):
    groups = defaultdict(list)
    for r in rows:
        check = r.pop("_final_voice", None)
        if (check and not expressive(r) and not r.get("_overlap")
                and r["boundary"] != "tahmini" and r.get("space") != "telephone"):
            groups[r["name"], r["mode"]].append((r, check))
    for group in groups.values():
        # One independent vote per recording. Never elect a reference from
        # two contradictory takes or compare two parts of the same take.
        unique = {r["group"]: m for r, m in group}
        ref = profile(list(unique.values()))
        if not ref:
            continue
        for r, m in group:
            others = [(s, v) for s, v in group if s["group"] != r["group"] and not drift(ref, v)]
            if others:
                anchor, example = min(others, key=lambda item: distance(ref, item[1]))
                yield r, anchor, drift(ref, m) and drift(example, m)


class FinalCheck:
    """Consume the isolated tracks where they exist, then check the encoded copy."""
    def __init__(self):
        self.voice = None
        self.fx = None
        self.excerpts = {}

    def dialogue(self, directed):
        self.voice = _bands(directed)

    def effects(self, protected, rows=()):
        self.fx = _bands(protected)
        self.excerpts.clear()
        if self.voice is None:
            return
        # The effects buffer becomes the mix next. Save only short,
        # confirmed collisions with room for a smooth attack and release.
        for r in rows:
            if r.get("_overlap") or r["boundary"] not in ("tek", "ayrı"):
                continue
            lo, hi = (r["start_frame"]+HOP-1)//HOP, r["end_frame"]//HOP
            for p, q in _conflicts(self.voice[lo:hi], self.fx[lo:hi]):
                if q-p > 75 or p < 2 or lo+q+5 > hi:
                    continue
                a, b = lo+p-2, lo+q+5
                key = r["line"], (2*lo+p+q)*10
                self.excerpts[key] = (a, b, protected[a*HOP:b*HOP].copy())

    def finish(self, mp3, rows, offset, dry):
        duration = len(mp3)//MS
        hits = []
        result = dict(duration_ms=duration, edges_checked=0, compared_lines=0,
                      isolated=dry is not None, findings=hits)

        def note(kind, at, row=None, **extra):
            at = min(duration, max(0, int(at)))
            hits.append(dict(kind=kind, at_ms=at, line=row["line"] if row else None, **extra))

        # The 100 ms window avoids treating a single transient as a sustained jump.
        power = _power(mp3)
        if len(power) >= 5:
            levels = _db(power)
            sustained = _db(np.convolve(power, np.full(5, .2), "valid"))
            peak = int(sustained.argmax())
            result["loudest_ms"] = peak*20+50
            active = levels[levels > -38]
            floor = max(-11.5, np.percentile(active, 60)+8.0) if len(active) else 0
            last = -100
            for a, b in _runs(sustained > floor, 1):
                i = a + int(sustained[a:b].argmax())
                # Compare with other strong syllables, not a pause or quiet
                # underscoring immediately before a new sentence.
                prior = levels[max(0, a-175):a]
                prior = prior[prior > -38]
                if i-last < 75 or len(prior) < 12:
                    continue
                rise = float(sustained[i]-np.percentile(prior, 75))
                longer = _db(power[max(0, i-2):i+8].mean())
                if (rise >= 10 and max(levels[a-3:a]) < sustained[i]-3
                        and (longer > -12 or sustained[i] > -8.5)):
                    note("jump", i*20+50, rise_db=round(rise, 1),
                         start_ms=a*20, end_ms=(b+4)*20)
                    last = i
        if dry is None:
            return result

        start = offset*MS
        delivered = _db(_power(mp3[start:start+len(dry)]))
        source = _db(_power(dry))
        for r in rows:
            a, b = r["start_frame"], r["end_frame"]
            lo, hi = (a+HOP-1)//HOP, b//HOP
            if hi-lo < 5:
                continue
            if not r.get("_overlap") and r["boundary"] in ("tek", "ayrı"):
                result["edges_checked"] += 1
                if _edge_is_hot(dry[a:b]):
                    note("head", offset+round(a/MS), r)
                if _edge_is_hot(dry[a:b][::-1]):
                    note("tail", offset+round(b/MS), r)
            # Compare the final file with the same retimed, unpadded voice.
            # Ignore the fade zone on either side of the line.
            left, right = lo+2, min(hi-2, len(delivered))
            if right > left:
                missing = (source[left:right] > -34) & (delivered[left:right] < -56)
                for p, q in _runs(missing, 3):
                    note("dropout", offset+(left+p)*20, r, length_ms=(q-p)*20)
            if hi-len(delivered) >= 3 and np.any(source[max(lo,len(delivered)):hi] > -34):
                note("truncated", duration, r)
                break
            if self.voice is None or self.fx is None or r.get("_overlap"):
                continue
            voice, fx = self.voice[lo:hi], self.fx[lo:hi]
            for p, q in _conflicts(voice, fx):
                note("mask", offset+lo*20+(p+q)*10, r, length_ms=(q-p)*20)

        for row, anchor, changed in _changes(rows):
            result["compared_lines"] += 1
            if changed:
                note("voice", offset+round(row["start_frame"]/MS), row, reference=anchor["line"])
        hits.sort(key=lambda item: item["at_ms"])
        return result
