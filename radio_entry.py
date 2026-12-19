"""A listener's change of viewpoint from narration into a live exchange."""

import re
import wave
from functools import lru_cache

import numpy as np

from radio_reaction import plain
from radio_score import SR

MS = SR // 1000
WAIT = {"hearing": 1080, "memory": 880, "speaker": 680}
_RECALL = re.compile(r"\b(?:hatirliyorum|hatirladim|aklima geldi|animsa\w*|kulagimda\w*|"
                     r"o gunu|o geceyi|yillar once|o sirada|sormustu|soylemisti|demisti)\b")
_TESTIMONY = re.compile(r"\b(?:tutanag\w*|tutanak\w*|ifadesi\w*|tanig\w*|tanik\w*|sorgu\w*)\b")
_COURT = re.compile(r"\b(?:mahkeme\w*|durusma\w*)\b")
_JUDGE = re.compile(r"\b(?:yargic\w*|hakim\w*|savci\w*)\b")
_PRIVATE = re.compile(r"\b(?:bas basa|kapali oturum\w*|gizli oturum\w*|kimse yoktu|"
                      r"tenha|salon bostu|bos salon\w*|telefonda|ozel oda\w*|karakol\w*)\b")
_ENTRY = re.compile(r"\b(?:sordu|sormustu|seslendi|soze girdi|soze basladi|soyle dedi|"
                    r"konusmaya basladi|cevap verdi|yanitladi|dile geldi)$")


def kind(row, narration, first):
    """A legal word in passing cannot turn an ordinary conversation into a hearing."""
    context = plain(narration)[-260:]
    role = plain(row["name"])
    question = "?" in first
    explicit = bool(_COURT.search(context))
    # Respect the scene's physical setting, including a telephone or the street.
    if (row.get("space") in (None, "wood_room") and row.get("ambience") == "room"
            and not _PRIVATE.search(context) and question
            and ((explicit and (_JUDGE.search(context) or _JUDGE.search(role)))
                 or (_JUDGE.search(role) and _TESTIMONY.search(context) and _RECALL.search(context)))):
        return "hearing"
    if _RECALL.search(context) or (_TESTIMONY.search(context) and question):
        return "memory"
    if _ENTRY.search(context):
        return "speaker"
    return None


def plan(rows, lines, voice):
    """Use only the gap between separate recordings. Leave any active cue alone."""
    for i in range(1, len(rows)):
        prev, curr = rows[i-1], rows[i]
        left, right = prev["end_frame"], curr["start_frame"]
        if (prev["mode"] != "narration" or curr["mode"] != "scene"
                or prev["name"] == curr["name"] or prev["group"] == curr["group"]
                or prev.get("_overlap") or curr.get("_overlap") or right-left < 60*MS
                or prev.get("after", "none") != "none" or curr.get("before", "none") != "none"
                or prev.get("during", "none") != "none" or lines[i-1].get("pause_ms", 0) < 0
                or any(r.get("music_cue", "none") != "none" for r in (prev, curr))):
            continue
        label = kind(curr, lines[i-1]["text"], lines[i]["text"])
        if not label or np.max(np.abs(voice[left:right]), initial=0.) >= .0001:
            continue
        curr["scene_entry"] = label
        if label == "hearing":
            for j in range(i, len(rows)):
                row = rows[j]
                if row["scene"] != curr["scene"] or row["mode"] != "scene":
                    break
                row["_hearing"] = True
        extra = WAIT[label]*MS - (right-left)
        if extra >= 80*MS:
            yield curr["line"], label, left, right, extra


@lru_cache(maxsize=1)
def _murmur():
    """Diffuse the bundled indoor walla. Keep the room colour without distinct words."""
    from radio_foley import read_sample
    raw = read_sample("crowd_room", 0)
    # Use a quiet stretch without the sharp impacts at the start of the sample.
    raw = raw[4*SR:10*SR]
    if len(raw) < 2*SR:
        raise ValueError("Salon kaydı çok kısa.")
    freq = np.fft.rfftfreq(len(raw), 1/SR)
    spectrum = np.fft.rfft(raw)
    spectrum *= (freq / np.maximum(freq, 180))**2 / np.sqrt(1+(freq/1400)**6)
    rng = np.random.default_rng(615)
    # A lightly diffused opening gives way to a decorrelated, seamless room tone.
    field = np.fft.irfft(abs(spectrum)*np.exp(2j*np.pi*rng.random((3, len(freq)))), n=len(raw))
    bed = .75*field[0] + .66*field[1:]
    lead = np.fft.irfft(spectrum, n=len(raw))[int(1.7*SR):int(2.9*SR)]
    bed = bed.T / max(1e-6, np.mean(bed**2)**.5)
    lead = lead / max(1e-6, np.mean(lead**2)**.5)
    return bed.astype(np.float32), lead.astype(np.float32)


def mix_rooms(mix, rows, lead, voice, events):
    """Open the hall in the pause, then settle under the exchange until the narrator returns."""
    for i, first in enumerate(rows):
        if not i or first.get("scene_entry") != "hearing":
            continue
        j = i
        while j+1 < len(rows) and rows[j+1].get("_hearing") and rows[j+1]["scene"] == first["scene"]:
            j += 1
        if any(detail[0] in ("crowd", "crowd_room") for r in rows[i:j+1] for detail in r.get("_details", ())):
            continue
        a = first["start_frame"]
        left = max(rows[i-1]["end_frame"], a-1100*MS)
        stop = min(len(voice), rows[j]["end_frame"]+430*MS)
        if j+1 < len(rows):
            stop = min(stop, rows[j+1]["start_frame"])
        if stop <= a or a-left < 200*MS:
            continue
        try:
            bed, opening = _murmur()
        except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
            continue
        sample = voice[a:min(a+3*SR, first["end_frame"])]
        active = sample[abs(sample) > .008]
        if not len(active):
            continue
        level = float(np.clip(np.sqrt(np.mean(active**2)), .035, .16))
        n = stop-left
        fade = min(480*MS, n//3)
        fade_out = np.cos(np.linspace(0, np.pi/2, fade))**2
        # Work a loop at a time so longer scenes do not require another full-length bus.
        for off in range(0, n, len(bed)):
            size = min(n-off, len(bed))
            layer = bed[:size] * (.037*level)
            if off == 0:
                length = min(len(opening), a-left, size)
                swell = np.sin(np.linspace(0, np.pi, length))**2
                layer[:length] += (.16*level*opening[:length]*swell)[:, None]
                layer[:fade] *= (1-fade_out)[:, None]
            lo = max(off, n-fade)
            if lo < off+size:
                layer[lo-off:] *= fade_out[lo-n+fade:off+size-n+fade, None]
            mix[lead+left+off:lead+left+off+size] += layer
        events.append(dict(when="ambience", cue="hearing_room", line=first["line"],
                           start_ms=round((left+lead)/MS), end_ms=round((stop+lead)/MS)))
