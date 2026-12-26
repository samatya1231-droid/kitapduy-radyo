"""Advisory checks on the existing mix. Never accept or reject a take on pitch alone."""

import numpy as np
from radio_score import SR


def split_turns(signal, take, lines):
    """Real boundaries for solo/repaired turns. Approximate joint turns at local pauses."""
    a, b = take["start"], take["end"]
    if len(lines) == 1:
        return [(a, b, "tek")]
    bounds = take["bounds"]
    if (
        len(bounds) == len(lines)
        and all(a <= s < t <= b for s, t in bounds)
        and all(t <= s for (_, t), (s, _) in zip(bounds, bounds[1:]))
    ):
        return [(s, t, "ayrı") for s, t in bounds]
    weights = [max(3, len(l["text"].replace(" ", ""))) for l in lines]
    starts = [a]
    floor = min(int(0.27 * SR), (b - a) // (3 * len(lines)))
    if not floor:
        raise ValueError("Ortak kayıt repliklere ayrılamayacak kadar kısa.")
    for i in range(1, len(lines)):
        guess = a + int((b - a) * sum(weights[:i]) / sum(weights))
        left = starts[-1] + floor
        right = b - (len(lines) - i) * floor
        radius = min(int(1.3 * SR), int(0.22 * (b - a)))
        lo, hi = max(left, guess - radius), min(right, guess + radius)
        best = min(right, max(left, guess))
        if hi - lo > 1200:
            # A brief valley, not necessarily a speaker change. Keep this labelled as an estimate.
            energy = np.cumsum(np.square(signal[lo:hi], dtype=np.float64))
            candidates = np.arange(0, len(energy) - 1200, 240)
            cost = 10 * np.log10((energy[candidates + 1200] - energy[candidates]) / 1200 + 1e-9)
            centers = lo + candidates + 600
            best = int(centers[np.argmin(cost + 17 * np.abs(centers - guess) / max(radius, 1))])
        starts.append(best)
    return [(s, t, "tahmini") for s, t in zip(starts, starts[1:] + [b])]


def analyze(signal, words, *, contour=False):
    n = len(signal)
    if n < 1200:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(signal, 1200)[::480].astype(float)
    frames -= frames.mean(axis=1, keepdims=True)
    energy = 10 * np.log10(np.mean(frames**2, axis=1) + 1e-10)
    gate = max(-47.0, np.percentile(energy, 86) - 25.0)
    audible = energy > gate
    runs = np.flatnonzero(np.r_[True, audible, True])
    longest = round((np.diff(runs).max() - 1) * 0.02, 2)
    result = {
        "silence_s": longest,
        "wpm": round(words * 60 * SR / n),
        "level": round(float(np.percentile(energy[audible], 65)), 2) if audible.any() else -100.0,
    }
    if n < 1.35 * SR or audible.sum() < 40:
        return result
    frames = frames[audible][::2]
    # Estimate pitch and a coarse spectral envelope on voiced windows only.
    acf = np.fft.irfft(abs(np.fft.rfft(frames, 4096, axis=1)) ** 2, axis=1)[:, :400]
    lags = np.arange(70, 344)
    corr = acf[:, lags] / (acf[:, 0:1] + 1e-8)
    voiced = corr.max(axis=1) > 0.46
    if voiced.sum() < 12:
        return result
    f0 = SR / lags[corr[voiced].argmax(axis=1)]
    spectrum = abs(np.fft.rfft(frames[voiced] * np.hanning(1200), axis=1)) ** 2
    bands = [6, 15, 29, 51, 83, 138, 210]
    colors = 10 * np.log10(
        np.stack([spectrum[:, a:b].mean(axis=1) for a, b in zip(bands, bands[1:])], axis=1) + 1e-6
    )
    result["pitch"] = round(float(np.median(f0)), 1)
    if contour and len(f0) >= 24:
        # A single stressed syllable is not a shift of register. Only used
        # during dry-channel verification, never stored in a cast card.
        result["thirds"] = [float(np.median(t)) for t in np.array_split(f0, 3)]
    result["color"] = np.median(colors - colors.mean(axis=1, keepdims=True), axis=0).round(2).tolist()
    return result


def distance(a, b):
    pitch = abs(12 * np.log2(a["pitch"] / b["pitch"]))
    color = np.mean(np.abs(np.array(a["color"]) - b["color"]))
    return 0.5 * pitch + color


def review(rows, profiles=None):
    """Only a non-overlapping solo take can establish a character's (name, mode) reference."""
    reference, warnings = {}, []
    for r in rows:
        m = r["measure"]
        key = (r["name"], r.get("mode", "scene"))
        if m and "pitch" in m and r["boundary"] != "tahmini" and not r.get("_overlap"):
            first = reference.setdefault(key, r)
            if first.get("voice_intent") and not r.get("voice_intent"):
                reference[key] = r
    for r in rows:
        m = r["measure"]
        mode = r.get("mode", "scene")
        key = (r["name"], mode)
        notes = []
        if not m:
            notes.append("Ölçüm için çok kısa.")
        else:
            if m["silence_s"] > 1.9:
                notes.append("Replik içinde uzun duraklama.")
            if (m["wpm"] > 210 and r["words"] >= 8 and r["boundary"] != "tahmini"
                    and not r.get("_overlap") and not r.get("_intentional")):
                notes.append("Hızlı konuşma. Sözcük sonlarını dinle.")
            if m["level"] < -39:
                notes.append("Konuşma düzeyi düşük.")
            ref = reference.get(key)
            anchor = (profiles or {}).get(key)
            if (anchor or ref) and "pitch" in m and (anchor or r is not ref):
                target = anchor or ref["measure"]
                d = distance(target, m)
                r["pitch_delta"] = round(float(12 * np.log2(m["pitch"] / target["pitch"])), 2)
                other = [(distance(s["measure"], m), k[0]) for k, s in reference.items()
                         if k[0] != r["name"] and k[1] == mode]
                if other and d > 6 and min(other)[0] + 2.4 < d:
                    notes.append("Tını başka bir role yaklaştı. Konuşan kişiyi dinleyerek kontrol et.")
                elif d > 5.7 or abs(r["pitch_delta"]) > 3.4:
                    notes.append("Tını veya perde belirgin değişti. Oyunculuğu dinle.")
            if "pitch" not in m or not (ref or anchor):
                r["comparison"] = "yetersiz örnek"
            elif r is ref and not anchor:
                r["comparison"] = "referans"
            else:
                r["comparison"] = "karşılaştırıldı"
        if notes:
            warnings.append({"line": r["line"], "start_ms": r["start_ms"], "notes": notes})

    # A representative line is a listening shortcut. The comparison itself uses the full profile.
    def closeness(r):
        key = (r["name"], r.get("mode", "scene"))
        if key not in (profiles or {}):
            return float("inf")
        return distance(profiles[key], r["measure"])

    for r in rows:
        key = (r["name"], r.get("mode", "scene"))
        if r["boundary"] != "tahmini" and not r.get("_overlap") and r["measure"] and "pitch" in r["measure"]:
            if closeness(r) < closeness(reference[key]):
                reference[key] = r
    labels = {
        (name if mode == "scene" else f"{name}:{mode}"): r["line"]
        for (name, mode), r in reference.items()
    }
    return {"references": labels, "listen": warnings}
