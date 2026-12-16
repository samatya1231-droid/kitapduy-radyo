"""Small action sounds aligned to an approved performance. No network or extra dialogue."""
import re
import unicodedata
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

from radio_score import SR, apply_space_to_sfx, lay

ROOT = Path(__file__).resolve().parent / "audio" / "actions"


def words(text):
    text = text.casefold().replace("ı", "i")
    simple = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return " ".join(re.findall("[a-z0-9]+", simple))


def visible(text, start, end):
    """Reject negated, imagined and questioned actions in the same clause."""
    parts = re.findall(r"[^.?!;…]+[.?!;…]*", text)
    cursor = 0
    for part in parts:
        plain = words(part)
        right = cursor + len(plain)
        if cursor <= start < end <= right:
            if "?" in part:
                return False
            return not re.search(
                r"\b(?:diyelim|sanki|keske|eger|belki|hayal|dusundum|olabilir|hicbir|degil|yoktu|"
                r"\w+(?:madi|medi|miyor|mamis|memis|mamislar|memisler|mayacak|meyecek|masaydi|meseydi)"
                r"(?:m|n|k|lar|ler|siniz|niz)?|\w+(?:saydi|seydi)(?:m|n|k|niz|lar|ler)?|"
                r"(?:ac|kapat|cek|vur|gir|cal|yuru|kos)(?:sa|se)(?:m|n|k)?|"
                r"\w+(?:mayi|meyi) (?:dusun\w*|planla\w*|iste\w*))\b", plain)
        if plain:
            cursor = right + 1
    return False


# Match actions, not objects. In particular "kapı", "gazete" or "çalmadı" are not cues.
ACTIONS = (
    ("newsprint", r"gazete(?:yi|mi|sini)? (?:elime |eline |elimize )?(?:aldim|aldi|aldik|ac(?:tim|ti|tigimda|tiginda)|katladim|actik|alip|acip)", .20),
    ("page_turn", r"sayfa(?:yi|sini|lari|larini)? (?:cevirdim|cevirdi|cevirip|cevirirken|cevirdigimde)", -.20),
    ("door_soft", r"kapi(?:ya|yi)? (?:(?:iki|uc) (?:kez |defa )?)?(?:vurdum|vurdu|caldi|caldim|calindi|tiklatti|tiklattim|tiklatildi|vuruldu|vur|cal)", .76),
    ("latch", r"(?:kapi(?:nin)? kolunu|tokmagi) (?:cevirdi|cevirdim|zorladim|zorladi|indirdi|indirdim)", .68),
    ("underline", r"altini (?:cizdim|cizdi)", .91),
    ("pencil", r"(?:not (?:aldim|aldi)|bir kenara (?:yazdim|yazdi)|kalemle yazdim)", .60),
    ("coins", r"(?:gumus ve altin paralar|bozuk paralari (?:saydi|saydim|doktu|doktum))", .73),
    ("volumes", r"kitaplar(?:i)? (?:yere|kaldirima|zemine) (?:sacildi|dustu|dusurdu|dusurdum)", .61),
)
PAN = {"door_soft": -.24, "door_urgent": -.24, "latch": -.24, "pair": -.19, "third": -.19,
       "newsprint": .18, "page_turn": .19, "coins": -.14, "hurry": .28, "volumes": -.19}
# Rustle and graphite have little low-mid energy. Retain their transients under a voiced clause.
SPEECH_GAIN = {"newsprint": .80, "page_turn": .72, "pencil": .66, "volumes": .31}
PAPER = {"paper", "pages_rapid", "page_single"}


def _anchor(row, text, match, fraction, valleys):
    """Estimate the word from its relative position, favor a nearby breath, never a distant pause."""
    a, b = row["start_frame"], row["end_frame"]
    pos = match.start() + fraction * len(match[0])
    guess = a + round((b - a) * max(0, min(1, pos / len(text))))
    choices = [a + u + min(round(.045 * SR), (v - u) // 4) for u, v in valleys]
    nearest = min(choices, key=lambda t: abs(t - guess), default=guess)
    return nearest if abs(nearest - guess) < .52 * SR else guess


def plan(rows, lines, voice, find_pauses):
    """Derive a non-destructive cue list on dry audio only. Preserve authored effects."""
    previous = ""
    previous_scene = None
    last_knock = None
    last_end = -SR
    for index, (row, line) in enumerate(zip(rows, lines, strict=True)):
        text = words(line["text"])
        a, b = row["start_frame"], row["end_frame"]
        before, after = row["before"], row["after"]
        explicit = {before, row["during"], after} - {"none"}
        hits = []

        def add(name, frame, gain=1.0, replaces=None):
            hits.append((name, int(frame), gain, replaces))

        if before == "knock":
            urgent = last_knock == row["scene"] and "!" in line["text"]
            add("door_urgent" if urgent else "door_soft", max(0, a - round(.99 * SR)), 1, "before")
            last_knock = row["scene"]
        if after == "running":
            add("hurry", b - round(.035 * SR), 1.06, "after")
        if (previous_scene == row["scene"] and "kapi" in previous and "dene" in previous
                and "donmuyor" in text and "kilitlemis" in text and not explicit):
            # A locked handle answers the preceding request, just before the spoken reply.
            add("latch", max(0, a - round(.48 * SR)))
        pauses = None
        if row["during"] == "none":
            for name, pattern, fraction in ACTIONS:
                match = re.search(r"\b(?:" + pattern + r")\b", text)
                if not match or not visible(line["text"], *match.span()):
                    continue
                if text[match.end():].startswith((" mi ", " mu ")) or text[match.end():] in (" mi", " mu"):
                    continue
                if name == "door_soft" and ("?" in line["text"] or explicit & {"knock", "bell"}):
                    continue
                if name == "latch" and explicit & {"handle_rattle", "lock_click"}:
                    continue
                replaces = None
                if name in ("newsprint", "page_turn", "volumes") and explicit & PAPER:
                    if name == "volumes" and after == "pages_rapid":
                        replaces = "after"
                    elif before == "paper" and name != "volumes":
                        replaces = "before"
                    else:
                        continue
                if pauses is None:
                    pauses = find_pauses(voice[a:b], min_ms=115, thresh_db=-41)
                at = _anchor(row, text, match, fraction, pauses)
                if name == "door_soft" and text.endswith(("kapiya vur", "kapiyi cal")):
                    following = rows[index + 1] if index + 1 < len(rows) else None
                    if following and (following["scene"] != row["scene"] or following["before"] == "knock"):
                        continue
                    at = b + round(.04 * SR) if following else max(a, b - round(.85 * SR))
                add(name, at, 1, replaces)
                if name == "underline":
                    again = re.search(r"\bbir daha cizdim\b", text)
                    if again:
                        add(name, _anchor(row, text, again, .94, pauses), 1.14)
            # Two remembered taps, then the more urgent third one, separated by Watson's pause.
            pair = re.search(r"\bilk iki vurusun ardindan\b", text)
            third = re.search(r"\bucuncusunu bekledim\b", text)
            if pair and third and pair.end() < third.start() and "knock" not in explicit:
                pauses = find_pauses(voice[a:b], min_ms=145, thresh_db=-41)
                add("pair", _anchor(row, text, pair, 1, pauses))
                add("third", _anchor(row, text, third, .84, pauses))
        # Keep space between details. Never drop a replacement for a scripted cue.
        selected = []
        for name, at, gain, replacement in sorted(hits, key=lambda hit: hit[1]):
            if not (ROOT / (name + ".wav")).is_file():
                continue
            if not replacement and (at - last_end < .16 * SR or len(selected) >= 2):
                continue
            if replacement:
                row["_" + replacement] = True
            selected.append((name, at, gain))
            last_end = at + len(_sample(name))
        if selected:
            row["_actions"] = selected
        previous, previous_scene = text, row["scene"]


@lru_cache(maxsize=24)
def _sample(name):
    with wave.open(str(ROOT / (name + ".wav")), "rb") as w:
        if (w.getframerate(), w.getsampwidth(), w.getnchannels()) != (SR, 2, 1):
            raise ValueError("Hareket sesi 24 kHz mono PCM olmalı.")
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def mix_actions(mix, voice, row, space, lead_frames, events):
    for name, frame, gain in row.get("_actions", []):
        # Keep the last verb intelligible. When replacing an authored trailing
        # rustle, let the books land in the gap, only if the entire hit fits.
        if name == "volumes" and row.get("_after") and row.get("after") == "pages_rapid":
            landing = row["end_frame"] + round(.035 * SR)
            stop = landing + len(_sample(name))
            if (0 <= landing - frame <= .95 * SR and stop + lead_frames <= len(mix)
                    and np.max(np.abs(voice[landing:stop]), initial=0) < .012):
                frame = landing
                gain *= .86
        at = frame + lead_frames
        length = min(len(_sample(name)), len(mix) - at)
        if length < .06 * SR:
            continue
        sig = _sample(name)[:length].copy()
        # 60 ms RMS at 10 ms intervals. Soften only hits covered by actual words.
        window = np.pad(voice[frame:frame + length], (0, length + 1440))[:length + 1440]
        sums = np.r_[0, np.cumsum(np.square(window, dtype=np.float64))]
        pos = np.arange(0, length, 240)
        rms = np.sqrt((sums[pos + 1440] - sums[pos]) / 1440)
        depth = 1 - SPEECH_GAIN.get(name, .53)
        sig *= np.interp(np.arange(length), pos, 1 - depth * np.clip(rms / .085, 0, 1))
        sound = apply_space_to_sfx(sig, space, pan=PAN.get(name, .12))[:len(mix) - at]
        fade = min(round(.05 * SR), len(sound) // 3)
        sound[-fade:] *= np.linspace(1, 0, fade)[:, None]
        lay(mix, at / SR, sound, gain)
        when = "before" if frame < row["start_frame"] else "after" if frame >= row["end_frame"] else "during"
        events.append({"line": row["line"], "when": when, "cue": name, "aligned": "action",
                       "start_ms": round(1000 * at / SR), "end_ms": round(1000 * (at + len(sound)) / SR)})
