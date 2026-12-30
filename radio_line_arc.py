"""One continuous performance across three or four thoughts in a single turn."""

import re
from typing import NamedTuple

from radio_reaction import plain
from radio_wordmarks import words

STYLE = "line-arc-v1"


class Arc(NamedTuple):
    label: str
    end: str
    cue: str
    levels: tuple[tuple[float, float], ...]


# Mild adjustments to verified phrases only, in dB. The actor supplies the
# intention, timing and vocal colour in a single take.
ARCS = {
    "anger_hurt": Arc("Sakinlik → öfke → kırgınlık", "sorrow",
                      "Sakin gir. Öfken vurguda büyüsün. Kendini tut. Son sözde kırgınlığın duyulsun.",
                      ((-.15, .05), (.1, .65), (.25, -.15), (-.15, -.45))),
    "worry_relief": Arc("Kaygı → gerilim → rahatlama", "relief",
                        "Kaygıyla gir. Ortada gerilimi artır. Son sözde soluğunu bırakıp rahatla.",
                        ((-.1, .15), (.25, .5), (.3, .1), (.05, -.35))),
    "doubt_resolve": Arc("Tereddüt → toparlanma → karar", "resolve",
                         "Çekinerek başla. Düşüncen adım adım netleşsin. Kararını sağlam bitir.",
                         ((-.45, -.3), (-.15, .05), (.05, .2), (.2, .45))),
    "fear_resolve": Arc("Korku → kendini toplama → cesaret", "resolve",
                        "Korkuyu ilk nefeste duyur. Toparlan, son sözü cesaretle ve net söyle.",
                        ((-.3, -.1), (-.15, .1), (.05, .25), (.15, .5))),
    "joy_hurt": Arc("Sevinç → duraksama → kırgınlık", "sorrow",
                    "Sevinçle gir. Ortada sevincin sönsün. Son söze ince bir kırgınlık bırak.",
                    ((.3, .4), (.15, -.1), (-.1, -.25), (-.2, -.4))),
}

GUIDE = (
    "\nYalnız kaynakta aynı konuşmacının tek repliğinde duygu gerçekten değişiyorsa emotion_arc seç. "
    "Her biri en az iki sözcüklük, doğal duraklarla ayrılan üç veya dört düşünce varsa kullan. "
    "Metni uzatma, sıradan sözlerde null bırak. "
    "Sakin başlayıp öfkesini tutarken kırgınlığı duyuluyorsa anger_hurt, kaygı çözülüyorsa worry_relief, "
    "tereddüt karara dönüşüyorsa doubt_resolve, korkuyu yeniyorsa fear_resolve, "
    "sevinci kırgınlığa dönüyorsa joy_hurt. emotion alanına sonda kalan duyguyu yaz "
    "(kırgınlık sorrow, rahatlama relief, karar veya cesaret resolve). "
    "direction alanına yalnız kısa sahne amacı yaz. Duygu adını, nefes veya oyunculuk notunu text içine koyma."
)

# A comma before a conjunction is one boundary. Never infer a turn of
# feeling from punctuation, or from a character mentioning an emotion.
_BREAK = re.compile(r"(?:[.,!?;:]+\s+|\s+(?=(?:ama|fakat|oysa|ancak|yine de)\s))", re.IGNORECASE)
_SKIP = re.compile(r"\b(?:duz oku|tekduze\w*|duygusuz\w*|tonunu degistirme|ayni ton\w*|"
                   r"sakin kal\w*|ofkelenme\w*|kizma\w*|sakinligini koru\w*|"
                   r"tek nefeste|nefes\w*|solu[kg]\w*|fisild\w*|bagir\w*|haykir\w*|"
                   r"ciglik\w*|hickir\w*|aglay\w*|taklit\w*|kiligin\w*|gizle\w*|"
                   r"belli etme\w*|sozunu kes\w*|araya gir\w*|vurgula\w*|sesini kis\w*)\b")
_QUOTE = re.compile(r'[“”"«»‘]|(?<!\w)\x27|(?:\x27|’)(?!\w)')
_REPORT = re.compile(r"\b(?:dedi|demisti|diyordu|diye (?:sordu|anlatti|bagirdi))\b")
_ANGER = {
    "kontrollü": "Öfkeni dizginle.",
    "keskin": "Sertliği kısa tut.",
    "tutuk": "Öfkeni güçlükle tut.",
    "telaşlı": "Telaşını dizginle.",
}


def sections(text, *, minimum=3):
    """Return word counts for consecutive natural clauses, never TTS splits."""
    if (not isinstance(text, str) or _QUOTE.search(text) or re.search(r"\d|…|\.\.\.|[—–]", text)
            or _REPORT.search(plain(text))):
        return ()
    counts = tuple(len(words(s).split()) for s in _BREAK.split(text.strip()))
    return counts if minimum <= len(counts) <= 4 and min(counts) >= 2 and sum(counts) <= 42 else ()


def candidate(line, direction):
    key = line.get("emotion_arc")
    pause = line.get("pause_ms", 0)
    if (not isinstance(key, str) or key not in ARCS or line.get("speaker") == "N"
            or line.get("perspective", "scene") != "scene" or line.get("space") == "telephone"
            or line.get("action_frame") == "reported" or not isinstance(pause, (int, float)) or pause < 0
            or line.get("emotion") not in (None, ARCS[key].end)
            or any(line.get(k) for k in ("subtext", "trust_change", "notices", "knowledge", "emotion_hold",
                                         "physical_state", "sound_reaction"))
            or _SKIP.search(plain(direction)) or not sections(line.get("text", ""))):
        return None
    return key


def normalize(line, local):
    """Use the ending for the existing character memory, never the brief middle peak."""
    key = candidate(line, local)
    if key:
        line["emotion"] = ARCS[key].end
    else:
        line.pop("emotion_arc", None)


def reading(script, original, turn, beat, local):
    if (script.get("arc_style") != STYLE or not original.get("emotion_arc")
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_response", "_entrance", "_handoff"))
            or any(original.get(k) for k in ("pace_turn", "trust", "insight", "turn_return", "listening",
                                              "perception", "undertone", "sound_reply", "sound_beat", "physical_beat"))
            or (beat and (beat["stage"] in ("held", "peak") or beat.get("emotional_memory")
                          or beat.get("unresolved") or beat.get("source") in ("news", "exchange", "mask")))):
        return None
    return candidate(original, local)


def cue(key, actor):
    base = ARCS[key].cue
    if key == "anger_hurt":
        anger = (actor.get("speech") or {}).get("anger")
        if isinstance(anger, str) and anger in _ANGER:
            return base.replace("Kendini tut.", _ANGER[anger])
    return base


def freeze(script, scenes):
    """Don't report an arc or shape audio when a higher-priority direction won."""
    if script.get("arc_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if not turn.get("_played_arc"):
                line.pop("emotion_arc", None)


def mark(script, rows, lines):
    if script.get("arc_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        key = line.get("emotion_arc")
        if (isinstance(key, str) and key in ARCS and row["mode"] == "scene"
                and line.get("emotion") == ARCS[key].end):
            row["emotion_arc"] = {"kind": key, "status": "directed"}


def aligned(row, line, spans, sr, *, minimum=3):
    """Refuse to assign a performance phase to a breath or an estimated word."""
    counts = sections(line["text"], minimum=minimum)
    clock = row.get("_clock") or ()
    if (len(spans) != len(counts) or not counts or len(clock) != sum(counts)
            or row.get("_overlap") or row.get("_intentional") or row.get("space") == "telephone"
            or any(row.get(k) for k in ("_projected", "response", "handoff", "impulse", "physical_beat", "listening"))
            or row.get("boundary") == "tahmini" or row.get("action_frame") == "reported"):
        return False
    index = 0
    # Allow a quiet consonant at either edge, never a word covering the pause.
    margin = round(.06*sr)
    for count, (left, right) in zip(counts, spans, strict=True):
        a, b = row["start_frame"]+left, row["start_frame"]+right
        for _, _, start, end, source in clock[index:index+count]:
            if (source != "word" or not a <= (start+end)//2 < b
                    or not a-margin <= start < end <= b+margin):
                return False
        index += count
    return True


def balanced(spans, samples):
    """Leave strong natural dynamics and near-silent takes alone."""
    import numpy as np

    rms = [float(np.std(samples[a:b])) for a, b in spans]
    return all(np.isfinite(rms)) and min(rms) >= .005 and max(rms) <= 1.25*min(rms)


def levels(key, spans, samples):
    """Keep all gain changes inside voiced spans."""
    values = ARCS[key].levels
    if len(spans) == 3:
        values = (values[0], values[1], values[-1])
    return list(values) if balanced(spans, samples) else None
