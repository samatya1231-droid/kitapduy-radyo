"""Speech-keyed equalization of the isolated stereo effects bus."""
import numpy as np

from radio_score import SR

HOP = SR // 100  # 10 ms
_BLOCK = 200     # two seconds per pass, independent of episode length
_MARGIN = 14     # analysis, release and filter support, in hops
_T = np.arange(-64, 65, dtype=np.float64)


def _lowpass(hz):
    taps = np.sinc(2 * hz / SR * _T) * np.blackman(len(_T))
    return taps / taps.sum()


# Broad, complementary transitions. Keep the weight of an impact below
# 360 Hz and the very top of a rustle outside the dialogue bands.
_EDGES = [_lowpass(hz) for hz in (360, 1250, 3500, 7600)]
_BANDS = tuple(b-a for a, b in zip(_EDGES, _EDGES[1:]))
_LIMITS = (2.8, 5.5, 5.0)
_NAMES = ("body", "presence", "consonants")


def _level(x):
    power = np.mean(x.reshape(-1, HOP) ** 2, axis=1)
    return 10 * np.log10(power + 1e-12)


def _reduction(speech, effects, limit):
    """Leave a clear word alone. A quiet consonant can still need room."""
    v = _level(speech)
    f = np.maximum(_level(effects[:, 0]), _level(effects[:, 1]))
    voiced = np.clip((v + 59) / 12, 0, 1)
    audible = np.clip((f + 65) / 12, 0, 1)
    risk = np.clip((f - v + 19) / 17, 0, 1)
    target = limit * voiced * audible * risk
    # Look ahead 20 ms and release over 80 ms. Do not chase every
    # glottal pulse or reopen the high band between adjacent syllables.
    span = np.lib.stride_tricks.sliding_window_view(np.pad(target, (8, 2)), 11)
    peak = np.max(span * [.05, .12, .23, .38, .55, .74, .9, .98, 1, .83, .42], axis=1)
    return np.convolve(peak, [.25, .5, .25], mode="same")


def protect(bus, voice, lead, events):
    """Change effects only. Use identical time-varying gains at both ears.

    The guide starts after the title lead. Its end also bounds the processing
    range so an effect in the outro cannot be keyed by a padded voice.
    """
    n = min(len(bus)-lead, len(voice))
    if n <= 0:
        return
    fx = bus[lead:lead+n]
    hops = (n+HOP-1) // HOP
    reductions = np.zeros((hops, len(_BANDS)), np.float32)
    margin = _MARGIN * HOP
    previous = np.zeros((margin, 2), fx.dtype)
    for first in range(0, hops, _BLOCK):
        stop = min(hops, first+_BLOCK)
        a, b = first*HOP, min(n, stop*HOP)
        # Save the unprocessed left margin before overwriting this block.
        left = previous
        previous = fx[max(0, b-margin):b].copy()
        if not np.any(fx[a:b]) or not np.any(voice[max(0, a-margin):b+margin]):
            continue
        size = (stop-first)*HOP + 2*margin
        source = np.zeros((size, 3), np.float64)
        source[:margin, 1:] = left
        lo, hi = max(0, a-margin), min(n, b+margin)
        source[margin:margin+hi-a, 1:] = fx[a:hi]
        source[margin+lo-a:margin+hi-a, 0] = voice[lo:hi]
        centre = slice(margin, margin+b-a)
        samples = np.arange(margin, margin+b-a)
        mids = np.arange(size//HOP)*HOP + HOP/2
        for i, (taps, limit) in enumerate(zip(_BANDS, _LIMITS)):
            filtered = np.column_stack([np.convolve(ch, taps, "same") for ch in source.T])
            db = _reduction(filtered[:, 0], filtered[:, 1:], limit)
            reductions[first:stop, i] = db[_MARGIN:-_MARGIN]
            if np.any(db):
                cut = 1 - 10 ** (-np.interp(samples, mids, db)/20)
                fx[a:b] -= filtered[centre, 1:] * cut[:, None]
        # Do not create a pre-echo in an otherwise silent lead or gap.
        fx[a:b][source[centre, 1:] == 0] = 0
    _annotate(events, reductions, lead)


def _annotate(events, reductions, lead):
    """Attach the strongest local cut to its existing cue, never add a new sound."""
    for event in events:
        if not (event.get("cue") or event.get("after")) or "end_ms" not in event:
            continue
        if event.get("when") not in ("before", "during", "after") and "after" not in event:
            continue
        a = max(0, (round(event["start_ms"]*SR/1000)-lead)//HOP)
        b = min(len(reductions), (round(event["end_ms"]*SR/1000)-lead+HOP-1)//HOP)
        if b <= a:
            continue
        view = reductions[a:b]
        frame, band = np.unravel_index(view.argmax(), view.shape)
        peak = float(view[frame, band])
        if peak < .75:
            continue
        at = round((lead + (a+int(frame))*HOP + HOP/2)*1000/SR)
        event["clarity"] = dict(band=_NAMES[band], cut_db=round(peak, 1),
                                at_ms=min(event["end_ms"], max(event["start_ms"], at)))
