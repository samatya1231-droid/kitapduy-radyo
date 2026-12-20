"""Split-band de-essing for one dry performance at a time, before room reflections."""

from radio_wordmarks import SR, words

STYLE = "deesser-v1"
MS = SR // 1000
WIN, HOP = 20*MS, 5*MS


def _sibilant(text):
    # wordmarks normalizes both Turkish ş and s to s.
    return "s" in text or "z" in text


def _allowed(row, text, center):
    """Use verified word times as a veto. Never attribute a sound to a guessed word."""
    clock = row.get("_clock", ())
    if not clock or clock[0][-1] != "word":
        return True
    at = row["start_frame"] + center
    return any(left-35*MS <= at <= right+35*MS and _sibilant(text[i:j])
               for i, j, left, right, source in clock if source == "word")


def _bursts(power, row, text):
    import numpy as np

    # 50 Hz bins. Compare frication to this actor's voiced syllables, excluding
    # gaps and high-frequency bursts themselves from the reference.
    body = power[:, 2:36].sum(axis=1)
    middle = power[:, 36:60].sum(axis=1)
    band = power[:, 60:224]
    hiss = band.sum(axis=1)
    voiced = np.flatnonzero((body > max(1e-5, body.max()*.005)) & (body > hiss))
    if len(voiced) < 20:
        return
    ref = np.percentile(body[voiced], 65)
    if ref < 10**(-36/10):
        return
    active = np.flatnonzero((hiss > ref*.075) & (hiss > .8*body) & (hiss > 1.6*middle))
    for group in np.split(active, np.flatnonzero(np.diff(active) > 2)+1):
        # Reject short stop releases, long hiss, narrow tones and isolated air.
        if len(group) < 10 or group[-1]-group[0] > 45:
            continue
        if np.median(band[group].max(axis=1)/hiss[group]) > .3:
            continue
        i, j = int(group[0]), int(group[-1])+1
        center = (i+j-1)*HOP//2 + WIN//2
        if not _allowed(row, text, center):
            continue
        nearby = voiced[(voiced >= i-36) & (voiced < j+36)]
        if len(nearby) < 5:
            continue
        # A loud neighbouring vowel raises the threshold. Never chase a fade.
        speech = max(ref, np.percentile(body[nearby], 55))
        lower = band[group, :46].sum() > .5*hiss[group].sum()
        # Preserve the lower, darker part of ş. A bright s/z gets a higher shelf.
        knee, limit = (5., 3.) if lower else (6., 4.)
        excess = 10*np.log10(hiss[group]/speech) + knee
        if np.count_nonzero(excess > 0) < 4:
            continue
        cut = np.zeros(j-i)
        cut[group-i] = np.clip(.62*excess, 0., limit)
        cut = np.convolve(cut, np.array([1., 2., 3., 2., 1.])/9, mode="same")
        if cut.max() >= 1.:
            yield i, j, cut, (2800, 4200) if lower else (4400, 6000)


class DeEsser:
    def __init__(self, lines):
        self.lines = lines
        self.edits = []

    def process(self, signal, row):
        import numpy as np

        if (row.get("boundary") not in ("tek", "ayrı") or row.get("_overlap")
                or row.get("_intentional") or row.get("physical_beat") or row.get("sound_reply")
                or row.get("space") == "telephone" or row.get("ambient_voice")
                or not 320*MS <= len(signal) <= 35*SR):
            return signal
        text = words(self.lines[row["line"]-1]["text"])
        if not _sibilant(text):
            return signal
        window = np.hanning(WIN+1)[:-1]
        frames = np.lib.stride_tricks.sliding_window_view(signal, WIN)[::HOP]
        spectrum = np.fft.rfft(frames*window, axis=1)
        power = np.abs(spectrum)**2 * (2/(WIN*window.dot(window)))
        result = signal
        for i, j, cut, (lo, hi) in _bursts(power, row, text):
            if result is signal:
                result = signal.copy()
            freq = np.fft.rfftfreq(WIN, 1/SR)
            shelf = .5-.5*np.cos(np.pi*np.clip((freq-lo)/(hi-lo), 0., 1.))
            delta = 10**(-cut[:, None]*shelf/20)-1
            # Modify only the rejected band. Periodic Hann squared sums to 1.5
            # at 75% overlap. All untouched samples remain bit-identical.
            residual = np.fft.irfft(spectrum[i:j]*delta, axis=1)*window/1.5
            for k, part in enumerate(residual, i):
                result[k*HOP:k*HOP+WIN] += part
            first, last = np.flatnonzero(cut)[[0, -1]]
            start = row["start_frame"] + i*HOP
            self.edits.append(dict(when="deesser", line=row["line"], shelf_hz=lo,
                                   start_ms=round((start+int(first)*HOP)/MS),
                                   end_ms=round((start+int(last)*HOP+WIN)/MS),
                                   at_ms=round((start+int(cut.argmax())*HOP+WIN//2)/MS),
                                   cut_db=round(float(cut.max()), 1)))
        return result

    def events(self, offset):
        for edit in self.edits:
            yield dict(edit, **{k: edit[k]+offset for k in ("start_ms", "at_ms", "end_ms")})
