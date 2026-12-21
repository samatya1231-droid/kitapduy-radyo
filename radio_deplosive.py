"""Reduce isolated low-frequency air blasts in a dry voice, without cutting syllables."""

from radio_wordmarks import SR, words

STYLE = "deplosive-v1"
MS = SR // 1000
HOP = 5*MS


def _matches(text, row, frame):
    """A timestamp can veto an edit. A letter alone can never trigger one."""
    clock = row.get("_clock", ())
    if not clock:
        return True
    at = row["start_frame"] + frame
    for i, j, left, right, source in clock:
        margin = (45 if source == "word" else 130)*MS
        if left-margin <= at <= right+margin and ("p" in text[i:j] or "b" in text[i:j]):
            return True
    return False


def _power(x):
    """20 ms moving power with a 5 ms hop."""
    import numpy as np
    blocks = x[:len(x)//HOP*HOP].reshape(-1, HOP)
    return np.convolve(np.mean(blocks**2, axis=1), [.25]*4, mode="valid")


def _bands(x, pitch):
    """Symmetric filters. Keep DC and the measured voice fundamental out of the cut."""
    import numpy as np
    pad = 100*MS
    n = 1 << (len(x)+2*pad-1).bit_length()
    freq = np.fft.rfftfreq(n, 1/SR)
    spectrum = np.fft.rfft(np.pad(x, (pad, pad)), n)

    def slope(start, end):
        return .5+.5*np.cos(np.pi*np.clip((freq-start)/(end-start), 0., 1.))

    def band(start, end):
        return np.fft.irfft(spectrum*slope(start, end), n)[pad:pad+len(x)]

    spectrum *= 1-slope(5, 18)
    # Reach a little higher when the speaker's pitch leaves space for it.
    # Without a usable pitch estimate, keep the narrower, conservative cut.
    stop = min(125., pitch or 96.)
    return band(43., 63.), band(.72*stop, stop)


def _bursts(x, row, text):
    import numpy as np
    pitch = (row.get("measure") or {}).get("pitch")
    if pitch and pitch < 70:
        return
    rumble, bass = _bands(x, pitch)
    sub, low, speech = _power(rumble), _power(bass), _power(x-bass)
    spoken = speech[speech > max(1e-5, speech.max()*.005)]
    if len(spoken) < 15:
        return
    ref = np.percentile(spoken, 65)
    if ref < 10**(-36/10):
        return
    ceiling = min(1., np.max(abs(x)))
    # Require energy well below a typical voice pitch. Bound both duration
    # and contrast so a sustained bass note or background hum stays intact.
    hot = np.flatnonzero(sub > max(1e-5, ref*.035))
    for group in np.split(hot, np.flatnonzero(np.diff(hot) > 14)+1):
        if len(group) < 3 or group[-1]-group[0] > 22:
            continue
        i, j = int(group[0]), int(group[-1])+1
        k = int(group[sub[group].argmax()])
        peak = sub[k]
        center = (k+2)*HOP
        if (peak < ref*.13 or peak < low[k]*.22 or low[k] < speech[k]*.45
                or not _matches(text, row, center)):
            continue
        # Listen for a closure followed by a syllable, not an isolated thump.
        before = speech[max(0, k-17):k+1]
        after = speech[k+1:k+33]
        sides = np.r_[sub[max(0, i-30):max(0, i-5)], sub[j+5:j+30]]
        if (before.min() > ref*.21 or np.count_nonzero(after > ref*.15) < 5
                or len(sides) < 8 or np.percentile(sides, 90) > peak*.05):
            continue
        # A raised cosine on each side leaves the consonant attack and all
        # upper frequencies in place. Bound the gain even on extreme pops.
        a, b = max(0, (i-5)*HOP), min(len(x), (j+8)*HOP)
        t = np.arange(b-a)
        weight = np.clip(np.minimum(t, b-a-1-t)/(5*HOP), 0., 1.)
        cut = float(np.clip(10*np.log10(peak/ref)+12., 3., 10.))
        amount = (1-10**(-cut/20))*(.5-.5*np.cos(np.pi*weight))
        change = amount*bass[a:b]
        # A tiny phase-dependent rise at a neighbouring vowel is harmless.
        # Reject clipping or a change that would create a new line peak.
        if np.max(abs(x[a:b]-change)) <= min(ceiling, 1.01*np.max(abs(x[a:b]))):
            yield a, b, center, cut, change


def apply(stereo, rows, lines):
    """The dry studio buffer is dual mono. Never process a mixed stereo scene."""
    import numpy as np
    edits = []
    for row, line in zip(rows, lines, strict=True):
        if (row.get("boundary") not in ("tek", "ayrı") or row.get("_overlap")
                or row.get("_intentional") or row.get("space") == "telephone"
                or row.get("physical_beat") or row.get("sound_reply") or row.get("ambient_voice")):
            continue
        text = words(line["text"])
        if "p" not in text and "b" not in text:
            continue
        start = row["start_frame"]
        part = stereo[start:row["end_frame"]]
        if not 220*MS <= len(part) <= 35*SR or not np.array_equal(part[:, 0], part[:, 1]):
            continue
        for a, b, at, cut, change in _bursts(part[:, 0], row, text):
            part[a:b] -= change[:, None]
            edits.append(dict(when="deplosive", line=row["line"], cut_db=round(cut, 1),
                              start_ms=round((start+a)/MS), end_ms=round((start+b)/MS),
                              at_ms=round((start+at)/MS)))
    return edits
