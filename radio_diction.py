"""Reviewed s/ş splices for the studio mix. Never rewrite the approved takes."""

import hashlib
import json
from pathlib import Path

import numpy as np

MS = 24
EDITS = Path(__file__).parent / "mixes" / "diction.json"


def hiss(clip):
    """High to mid band energy at 24 kHz. Used only to veto an unsafe edit."""
    signal = clip.mean(axis=1)
    power = abs(np.fft.rfft(signal*np.hanning(len(signal))))**2
    freq = np.fft.rfftfreq(len(signal), 1/24000)
    return power[freq > 5450].sum() / max(1e-9, power[(freq > 1800) & (freq <= 5450)].sum())


def splice(base, rows, lines, edit):
    clips, actors = [], set()
    for key in ("target", "prefix", "consonant"):
        ref = edit[key]
        i = ref["line"]-1
        if not 0 <= i < len(rows):
            return False
        row = rows[i]
        if (row["boundary"] != "tek" or row["mode"] != "narration"
                or row["end_frame"]-row["start_frame"] != ref["duration_ms"]*MS
                or hashlib.sha256(lines[i]["text"].encode()).hexdigest() != ref["sha256"]
                or not 0 <= ref["start_ms"] < ref["end_ms"] <= ref["duration_ms"]):
            return False
        actors.add(row["name"])
        start = row["start_frame"]
        clips.append(base[start+ref["start_ms"]*MS:start+ref["end_ms"]*MS])
    if len(actors) != 1:
        return False
    target, prefix, consonant = clips
    a, b = edit["check_ms"]
    check = target[a*MS:b*MS]
    if (min(np.std(c) for c in (prefix, consonant, check)) < .0005
            or hiss(check) < 2 or hiss(consonant) > .8):
        return False
    lead = edit["preroll_ms"]*MS
    i = edit["target"]["line"]-1
    at = rows[i]["start_frame"]+edit["target"]["start_ms"]*MS
    if at < lead or np.any(abs(base[at-lead:at]) > .0001):
        return False
    replacement = np.zeros_like(base[at-lead:at+len(target)])
    k = len(replacement)-len(consonant)-60
    if k < 0 or len(prefix) > len(replacement) or min(len(prefix), len(consonant)) < 540:
        return False
    replacement[:len(prefix)] = prefix
    replacement[:90] *= np.linspace(0, 1, 90)[:, None]
    replacement[len(prefix)-450:len(prefix)] *= np.linspace(1, 0, 450)[:, None]
    sound = consonant * np.clip(.72*np.std(check)/np.std(consonant), .5, 2.)
    sound[:245] *= np.linspace(0, 1, 245)[:, None]
    sound[-245:] *= np.linspace(1, 0, 245)[:, None]
    replacement[k:k+len(sound)] += sound
    # Short crossfade back to the original immediately before the stop consonant.
    replacement[-60:] += target[-60:] * np.linspace(0, 1, 60)[:, None]
    base[at-lead:at+len(target)] = replacement
    return True


def apply(base, rows, lines):
    return [edit for edit in json.loads(EDITS.read_text(encoding="utf8")) if splice(base, rows, lines, edit)]


def events(edits, rows, offset):
    for edit in edits:
        ref = edit["target"]
        at = rows[ref["line"]-1]["start_ms"] + offset
        yield dict(line=ref["line"], when="diction", word=edit["word"],
                   start_ms=at+ref["start_ms"]-edit["preroll_ms"], end_ms=at+ref["end_ms"])
