"""Listen to the two performances around a verified turn boundary."""
import re

import numpy as np

from radio_reaction import plain
from radio_score import SR

_HOP = SR // 100
# Preferred number of local accents, then bounds in ms. These are targets
# for the quiet part only. A long intentional pause is never shortened here.
_TIMING = {
    "cut_in": (.48, 80, 115), "pickup": (.70, 115, 165),
    "urgent": (.85, 135, 200), "echo": (.95, 150, 240),
    "quick_answer": (.90, 145, 220), "rally": (.80, 125, 190),
    "certain": (1.20, 205, 305), "confirm": (.98, 165, 235),
    "press": (1.12, 180, 275), "probe": (1.10, 175, 255),
    "check": (1.25, 210, 320), "pivot": (2.85, 505, 685),
    "hesitant": (2.70, 460, 635), "decide": (2.85, 485, 665),
    "search": (3.10, 520, 710), "shock": (2.25, 370, 555),
    "reluctant": (2.70, 450, 605), "absorb": (3.45, 580, 765),
    "admit": (3.60, 605, 760),
    "retort": (.93, 155, 235), "restrain": (2.30, 390, 540),
    "flinch": (3.12, 530, 680), "defend": (1., 165, 240), "soothe": (1.84, 300, 405),
    "finish": (.85, 130, 205), "listen": (.95, 150, 225),
    "keep_floor": (1., 155, 245), "repair": (1.25, 215, 300),
}
THINK = {"hesitant", "reluctant", "search", "shock", "absorb", "decide", "admit", "pivot", "restrain"}
_SURPRISE = re.compile(r"\b(?:saskinlikla|saskin|sasirarak|hayretle|duyduguna inanama\w*)\b")


def _accents(samples):
    """Intervals between strong energy peaks, ignoring sustained tones and pauses."""
    n = len(samples) // _HOP
    if n < 20:
        return [], False
    frames = samples[:n*_HOP].reshape(n, _HOP)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    ref = np.percentile(rms, 85)
    if ref < .009 or not np.isfinite(ref):
        return [], False
    env = np.convolve(rms / ref, np.hanning(9)/4, "same")
    peaks = np.flatnonzero((env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & (env[1:-1] > .45)) + 1
    keep = []
    for i in peaks:
        if keep and (i-keep[-1] < 10 or np.min(env[keep[-1]:i]) > .74*min(env[i], env[keep[-1]])):
            if env[i] > env[keep[-1]]:
                keep[-1] = i
        else:
            keep.append(i)
    intervals = [int((b-a)*10) for a, b in zip(keep, keep[1:]) if 10 <= b-a <= 36]
    return intervals, bool(np.max(env[:8]) > .82)


def pulse_at(voice, left, right, prev, curr):
    """Measure local accent spacing only when both sides of the gap contain speech."""
    outgoing = voice[max(prev["start_frame"], left-2*SR):left]
    incoming = voice[right:min(curr["end_frame"], right+SR)]
    last, firm_end = _accents(outgoing[::-1])
    first, firm_start = _accents(incoming)
    # A single short interjection may have no second accent. In that case
    # take the pulse from the question, but still require a real answer.
    if (len(last)+len(first) < 2 or not last or not (first or firm_start)):
        return None
    pulse = float(np.clip(np.median(last[:4]+first[:2]), 140, 260))
    return pulse, firm_end, firm_start


def target(kind, voice, left, right, prev, curr, before, answer):
    """Adapt the handoff only if there is acoustic evidence on both sides."""
    # A witness can be recounting an action and still answering in person.
    # Reporting it must not initiate a physical interruption.
    if (kind not in _TIMING or answer.get("emotion") == "neutral"
            or any((kind == "cut_in" and r.get("action_frame") == "reported") or r.get("space") == "telephone"
                   or r.get("_intentional") for r in (prev, curr))):
        return None
    measured = pulse_at(voice, left, right, prev, curr)
    if not measured:
        return None
    pulse, firm_end, firm_start = measured
    if kind == "echo" and ((curr.get("acting") or {}).get("emotion") == "surprise"
                           or answer.get("emotion") == "surprise"
                           or _SURPRISE.search(plain(answer.get("direction")))):
        kind = "shock"
    units, low, high = _TIMING[kind]
    wait = min(high, max(low, units*pulse))
    if kind == "certain" and before["text"].count("?") >= 2:
        # Let the second question land before the first answer.
        wait += .52*pulse
    elif kind in ("probe", "press") and len(before["text"].split()) >= 12:
        wait += .45*pulse
    if firm_end and firm_start and kind not in ("cut_in", "rally"):
        wait += 25
    return kind, 5*round(wait/5)
