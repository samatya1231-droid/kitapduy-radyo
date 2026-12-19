"""Optional, text-free timing metadata for the exact approved 24 kHz take."""
import hashlib
import json
import math
import re
import unicodedata

SR = 24000


def words(text):
    text = text.casefold().replace("ı", "i")
    simple = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return " ".join(re.findall("[a-z0-9]+", simple))


class Transcript(str):
    """Keep the ordinary QA comparison independent of optional ASR annotations."""
    def __new__(cls, result):
        value = super().__new__(cls, result["text"].strip())
        value.marks = result.get("words")
        return value


def checked_frames(frames, count, length):
    if not isinstance(frames, list) or not count or len(frames) != count:
        return None
    last = 0
    for pair in frames:
        if not isinstance(pair, list) or len(pair) != 2 or not all(type(v) is int for v in pair):
            return None
        start, end = pair
        if not last <= start < end <= length or end-start > 3*SR:
            return None
        last = end
    return frames


def approved(text, transcript, pcm):
    """Never guess indices for contractions, alternate spellings or number expansions."""
    if not isinstance(transcript, Transcript) or not isinstance(transcript.marks, list):
        return None
    expected = words(text).split()
    if not expected or not 0 < len(transcript.marks) <= len(expected):
        return None
    frames = []
    length = len(pcm)//2
    for item in transcript.marks:
        if not isinstance(item, dict) or not isinstance(item.get("word"), str):
            return None
        parts = words(item["word"]).split()
        if not parts or parts != expected[len(frames):len(frames)+len(parts)]:
            return None
        seconds = item.get("start"), item.get("end")
        if any(type(s) not in (float,int) or not 0 <= s <= length/SR+.04 or not math.isfinite(s) for s in seconds):
            return None
        start, end = [min(length, round(s*SR)) for s in seconds]
        # The normalizer splits apostrophes in names like "Ada'nın". These
        # parts still belong to a single ASR word. Divide only its own span.
        width = sum(map(len,parts))
        consumed = 0
        for part in parts:
            left = start + round((end-start)*consumed/width)
            consumed += len(part)
            frames.append([left, start+round((end-start)*consumed/width)])
    return checked_frames(frames, len(expected), length)


def _key(text, pcm):
    digest = hashlib.sha256(pcm)
    digest.update(words(text).encode("ascii"))
    return digest.hexdigest()


def store(path, pcm, text, frames, save):
    if checked_frames(frames, len(words(text).split()), len(pcm)//2):
        save(path.with_suffix(".words"), json.dumps(dict(key=_key(text, pcm), frames=frames)).encode())


def read(path, pcm, text, trim, size):
    """Trim front silence in the same units as the mix. Treat stale data as absent."""
    file = path.with_suffix(".words")
    try:
        if file.stat().st_size > 65536:
            return None
        data = json.loads(file.read_text(encoding="utf8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("key") != _key(text, pcm):
        return None
    count = len(words(text).split())
    frames = checked_frames(data.get("frames"), count, len(pcm)//2)
    if frames:
        shifted = [[max(0, a-trim), min(size, b-trim)] for a,b in frames]
        return checked_frames(shifted, count, size)
