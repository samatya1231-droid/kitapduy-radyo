"""Short, bounded after-movements made from the studio's mono field recordings."""
import numpy as np

from radio_foley import read_sample
from radio_score import SR


def _cut(cue, variant, start, duration):
    """Isolate one contact without a later gesture from the same recording."""
    offset = round(start*SR)
    clip = read_sample(cue, variant)[offset:offset+round(duration*SR)].copy()
    fade = min(len(clip)//3, round(.012*SR))
    clip[-fade:] *= np.linspace(1., 0., fade)
    clip[:24] *= np.linspace(0., 1., 24)
    return clip


def _add(out, at, clip, gain):
    start = round(at*SR)
    n = min(len(clip), len(out)-start)
    if n > 0:
        out[start:start+n] += gain*clip[:n]


def coin_contact(variant):
    # One edge click and a very short metal resonance, not a handful of coins.
    out = np.zeros(round(.135*SR), np.float32)
    _add(out, 0., _cut("change", 0, .095, .075), .42)
    _add(out, .009, _cut("metal_click", variant % 5, 0., .084), .16)
    return out


def _spin(sound, variant, available):
    """Successive rim contacts crowd together before the coin lies flat."""
    seconds = min(available/SR, 1.23+.07*(variant % 4))
    if seconds < .40:
        return sound, []
    out = np.zeros(round(seconds*SR), np.float32)
    _add(out, 0., sound, .57)
    edges = [_cut("change", 0, .103, .029), _cut("change", 1, .061, .024),
             _cut("change", 1, .157, .034)]
    times = []
    # Decreasing interval describes the last wobble of a disc. Keep its
    # metallic colour constant instead of speeding up the entire recording.
    span = seconds-.105
    t = min(.103, .18*span)
    index = 0
    while t < span:
        p = t/span
        edge = edges[(variant+index) % len(edges)]
        _add(out, t, edge, (.16-.095*p)*(1.+.17*(-1)**index))
        _add(out, t, sound[:round(.065*SR)], .11*(1.-p))
        times.append(t)
        t += .009+.082*(1.-p)**.81
        index += 1
    # The final flat contact is short and muffled, unlike a second edge strike.
    _add(out, span+.009, np.convolve(sound, np.hanning(9)/4, mode="same"), .43)
    _add(out, span+.009, _cut("change", 0, .175, .060), .43)
    times.append(span+.009)
    return out, times


def settle(sound, info, variant, available):
    """Choose rebounds after the actual slot size and surface are known."""
    material = info.get("material")
    if material in ("carpet", "leather", "fabric") or (
            info["action"] == "drop" and info["force"] == "gentle"):
        return sound
    if info["action"] == "spin":
        result, times = _spin(sound, variant, available)
        if times:
            info["settling"] = "wobble"
    else:
        # A secondary bounce has a shorter flight and less energy. Loose
        # teeth click independently, without replaying the whole key ring.
        hard = material in ("metal", "stone", "glass")
        delay = (.175 if hard else .123) + .009*(variant % 3)
        delay *= 1.15 if info["force"] == "firm" else 1.
        delay *= {"light": 1.08, "medium": 1., "heavy": .84}[info["weight"]]
        peak = int(np.argmax(abs(sound)))/SR
        times = []
        t = peak+delay
        for _ in range(3 if hard else 2):
            if t+.076 > available/SR:
                break
            times.append(t)
            delay *= .57
            t += delay
        if not times:
            return sound
        result = np.zeros(max(len(sound), round((times[-1]+.095)*SR)), np.float32)
        result[:len(sound)] = sound
        for i, at in enumerate(times):
            if info["item"] == "keys":
                click = (_cut("key_hand", 0, .206, .054) if (variant+i) % 2
                         else _cut("key_hand", 1, .106, .064))
            else:
                click = _cut("change", 0, .103, .062)
            _add(result, at, click, (.32 if hard else .23)*(.56**i))
        info["settling"] = "bounce"
    if times:
        info["contact_offsets_ms"] = [round(t*1000) for t in times]
    result *= min(1., .32/max(1e-6, float(np.max(abs(result)))))
    return result


def key_drop(variant):
    # Trim the built-in second strike from the hard take. Its place is
    # taken by the appropriate number of local bounces.
    return _cut("key_set", variant % 2, (.092, .186)[variant % 2], .174)*.86
