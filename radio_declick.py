"""Ease isolated transients in pauses of dry 24 kHz performances, before room and foley."""

import re

from radio_reaction import plain

STYLE = "declick-v1"
MS = 24
GUARD = 110
_ACTED = re.compile(
    r"\b(?:yutkun|dudak|sapird|dilini saklat|opucuk|ic cek|hickir|aglay|oksur|"
    r"bogazini temizle|nefes al|nefes ver|soluk al|soluk ver|gulerek|kahkaha|fisild)\w*")


def _protected(row, line):
    return (row.get("boundary") not in ("tek", "ayrı") or row.get("_overlap")
            or row.get("mode") == "inner" or row.get("space") == "telephone"
            or row.get("physical_beat") or row.get("sound_reply") or row.get("_intentional")
            or (row.get("listening") or {}).get("kind") == "swallow"
            or line.get("listening") == "swallow" or _ACTED.search(plain(line.get("direction"))))


def _levels(signal):
    """One ms RMS, taking the louder channel so a quiet side cannot hide speech."""
    import numpy as np
    power = np.mean(signal.reshape(-1, MS, 2)**2, axis=1)
    return 10*np.log10(power.max(axis=1) + 1e-15)


def _pauses(part, row):
    import numpy as np
    n = len(part)//MS
    if n < 500:
        return
    data = part[:n*MS]
    level = _levels(data)
    ref = np.percentile(level, 85)
    if not np.isfinite(ref) or ref < -36:
        return
    voiced = np.flatnonzero(level > ref-11)
    if len(voiced) < 100:
        return
    edge = _levels(np.diff(data, axis=0, prepend=data[:1]))
    hot = np.flatnonzero(edge > max(-52., ref-26))
    for group in np.split(hot, np.flatnonzero(np.diff(hot) > 30)+1):
        if not 1 <= len(group) <= 10:
            continue
        a, b = int(group[0]), int(group[-1])+1
        if b-a > 42 or a-GUARD <= voiced[49] or b+GUARD > voiced[-50]:
            continue
        # Alignment has already verified the word clock and mapped it to this mix.
        start = row["start_frame"]
        if any(source == "word" and left < start+(b+50)*MS and right > start+(a-50)*MS
               for _, _, left, right, source in row.get("_clock", ())):
            continue
        # Require a quiet bed on both sides. Veto fricatives, air and musical tails.
        sides = np.r_[a-GUARD:a-7, b+7:b+GUARD]
        peak = edge[a:b].max()
        floor, background = np.percentile(level[sides], (50, 90))
        if (background > ref-27 or level[sides].max() > ref-20
                or np.percentile(edge[sides], 90) > min(ref-38, peak-17)
                or edge[sides].max() > peak-9):
            continue
        bursts = np.split(group, np.flatnonzero(np.diff(group) > 7)+1)
        if len(bursts) > 2:
            continue
        moves = []
        for burst in bursts:
            i, j = int(burst[0]), int(burst[-1])+1
            top = level[i:j].max()
            sharp = edge[i:j].max()
            if (j-i > 7 or top < floor+11 or sharp < top-6
                    or sharp < np.median(edge[sides])+20):
                break
            # Reserve large reductions for near-single-sample glitches only.
            block = np.abs(data[(i-3)*MS:(j+3)*MS]).max(axis=1)
            high = np.flatnonzero(block >= block.max()*.05)
            needle = high[-1]-high[0] <= 3
            if not needle and top > ref-10:
                break
            cut = min(42. if needle else 16., top-floor-3)
            moves.append((i, j, float(cut)))
        else:
            yield moves


def apply(stereo, rows, lines):
    """Duck only the brief bursts. Keep the room between them and all original samples."""
    import numpy as np
    changes = []
    for row, line in zip(rows, lines, strict=True):
        if _protected(row, line):
            continue
        start = row["start_frame"]
        part = stereo[start:row["end_frame"]]
        for moves in _pauses(part, row):
            a, b = moves[0][0]-7, moves[-1][1]+7
            t = np.arange((b-a)*MS)
            reduction = np.zeros_like(t, dtype=float)
            for i, j, cut in moves:
                distance = np.maximum((i-a)*MS-t, t-(j-a)*MS+1)
                fade = np.clip((distance-2*MS)/(5*MS-1), 0., 1.)
                reduction = np.maximum(reduction, cut*(.5+.5*np.cos(np.pi*fade)))
            part[a*MS:b*MS] *= 10**(-reduction[:, None]/20)
            changes.append(dict(when="declick", line=row["line"], count=len(moves),
                                start_ms=round(start/MS)+a, end_ms=round(start/MS)+b,
                                at_ms=round(start/MS)+moves[0][0],
                                cut_db=round(float(reduction.max()), 1)))
    return changes


def events(changes, offset):
    for event in changes:
        yield dict(event, **{key: event[key]+offset for key in ("start_ms", "end_ms", "at_ms")})
