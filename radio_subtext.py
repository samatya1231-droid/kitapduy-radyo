"""Play the gap between a character's words and their intention, one turn at a time."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_turns
from radio_reaction import plain

STYLE = "subtext-v1"
HESITATION_STYLE = "hidden-pause-v1"


class Reading(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    edges_db: tuple[float, float]


READINGS = {
    "fear": Reading("Korkuyu gizleme", "Rahat görün. İlk sözde hafifçe duraksayıp toparlan.", 110, (-.7, .25)),
    "sorrow": Reading("Üzüntüyü gizleme", "Dik dur. Son sözü hafifçe yumuşat, heceleri net tut.", 135, (.15, -.65)),
    "jealousy": Reading("Kıskançlığı gizleme", "Nazik başla. Son sözde gülümsemen bir an donsun.", 65, (.45, -.4)),
    "deception": Reading("İnandırmaya çalışma", "Gündelik konuş. Son sözü biraz fazla özenle bitir.", 80, (-.15, .55)),
}

# Use the actor's established stress response, softened because they are trying to hide it.
_FEAR = {
    "tutuk": ("Rahat görün. İlk söze çekinerek gir, sonra açıl.", 130),
    "kontrollü": ("Sakin başla. Bir an tereddüt et, hemen toparlan.", 85),
    "keskin": ("İlk vurgun biraz sert kaçsın. Hemen yumuşat.", 65),
    "telaşlı": ("Rahat görün. İlk iki sözdeki aceleyi dizginle.", 75),
}

# The actor gets a playable direction, never an instruction to say a filler.
# The editor shares the same boundary. Imitating a tremor would change timbre.
_INSIDE = {
    "fear": "Sakin başla. İlk düşünceden sonra kısacık dur, doğal sürdür.",
    "sorrow": "Güçlü görün. Son düşünceden önce bir an dur, sonunu net söyle.",
    "jealousy": "Nazik konuş. Son düşünceden önce gülümsemen bir an donsun.",
    "deception": "Rahat konuş. Son ayrıntıdan önce bir an tart, sonra net bitir.",
}
_HIDDEN_FEAR = {
    "kontrollü": "Sakin kal. İlk düşünceden sonra çok kısa durup akıcı sürdür.",
    "tutuk": "İlk düşünceden sonra bir an çekin, devamında sesini toparla.",
    "telaşlı": "İlk düşünceden sonra hızını bir an dizginle, net devam et.",
    "keskin": "Net başla. İlk düşünceden sonra kısacık dur, vurguyu yumuşat.",
}
_CLAUSE = re.compile(r"[.?,;]\s+(?=\S)")
_ABBREVIATION = re.compile(r"(?:^|\s)(?:[a-z]|[0-9]+|dr|prof|doc|sn|av|vb|vs|mr|mrs|no|sf|sok|mah)$")
_UNBROKEN = re.compile(r"\b(?:duraksama|durma|tereddut etme|beklemeden|hic durmadan|"
                       r"ara verme|ara vermeden|bir cirpida|kesintisiz|akisi bozma|hizlan\w*)\b")

_HIDE = r" (?:gizle|gizleyerek|gizlemeye calis|sakla|saklayarak|saklamaya calis|bastir|belli etme|belli etmeden)"
_DIRECTIONS = {
    "fear": re.compile(r"\b(?:korkunu|kaygini|telasini|tedirginligini|endiseni)" + _HIDE + r"\b"),
    "sorrow": re.compile(r"\b(?:uzuntunu|huznunu|kederini|kirginligini|acini)" + _HIDE + r"\b"),
    "jealousy": re.compile(r"\b(?:kiskancligini|hasetini)" + _HIDE + r"\b"),
    "deception": re.compile(r"\b(?:blof yap|blof yaparak|yalan soyle|yalan soyleyerek|bilerek yanilt)\b"),
}
_VETO = re.compile(r"\b(?:icten(?:likle)?|samimi(?:yetle)?|durustce|gercekten|acikca|"
                   r"gizleme|saklama|yalan soyleme|blof yapma|belli et|hic belli etme|"
                   r"sezdirme|duygusuz|tekduze|duz oku|tonunu degistirme|bir an bekle|"
                   r"tereddutsuz|duraksamadan|tek nefeste|soluksuz|nefes almadan|"
                   r"fisilda\w*|haykir\w*|bagir\w*|aglayarak|hickir\w*|taklit et)\b")
_DENIAL = re.compile(r"(?:(?:hayir|merak etme|merak etmeyin) )?(?:ben )?"
                     r"(?:(?:gayet |cok )?iyiyim|bir seyim yok|bana bir sey olmadi|her sey yolunda)")
_FEELINGS = {"fear": "fear", "worry": "fear", "sorrow": "sorrow"}


def deceptive(line, script):
    """Also used during incremental writing, before performance decisions are frozen."""
    if line.get("subtext") == "deception":
        return True
    cue = plain(radio_emotion._parts(line, script)[1])
    return bool(_DIRECTIONS["deception"].search(cue) and not _VETO.search(cue))


def _choose(line, cue, beat, recent):
    if (line.get("emotion") in ("neutral", "relief") or beat.get("stage") in ("release", "peak")
            or beat.get("source") in ("news", "warning") or _VETO.search(cue)
            or radio_emotion.RELEASE.search(cue) or radio_turns.CUT.search(cue)
            or radio_turns.WAIT.search(cue) or radio_turns.FAST.search(cue)):
        return None
    kinds = {k for k, pattern in _DIRECTIONS.items() if pattern.search(cue)}
    tag = line.get("subtext")
    if isinstance(tag, str) and tag in READINGS:
        kinds.add(tag)
    if kinds:
        return next(iter(kinds)) if len(kinds) == 1 else None

    # Only the speaker's own fresh, unrelieved distress can qualify a reassurance.
    # Never infer a lie or jealousy from the spoken words.
    kind = _FEELINGS.get(beat.get("emotion"))
    if not kind or "?" in line["text"]:
        return None
    if (beat.get("stage") == "held" and (recent or beat.get("source") == "script")
            and (beat.get("source") == "mask" or radio_emotion.MASK.search(cue))):
        return kind
    words = plain(line["text"])
    carry = recent and beat.get("source") in ("memory", "comfort") and beat.get("replies", 0) <= 1
    explicit = beat.get("source") == "script" and beat.get("unresolved")
    denial = _DENIAL.fullmatch(words) or (kind == "fear" and words in ("korkmuyorum", "hic korkmuyorum"))
    if denial and (carry or explicit) and not beat.get("from_emotion"):
        return kind
    return None


def prepare(script):
    """Freeze only per-line decisions. A new scene, report or aside ends implicit inference."""
    if script.get("subtext_style") != STYLE:
        return
    frames = radio_context.frames(script)
    number = 0
    for scene, beats in zip(script["scenes"], radio_emotion.arc(script), strict=True):
        recent = set()
        for line, beat in zip(scene["lines"], beats, strict=True):
            number += 1
            frame = next(frames)
            line.pop("undertone", None)
            line.pop("undertone_manner", None)
            if (line.get("speaker") in (None, "N") or line.get("perspective", "scene") != "scene"
                    or frame == "reported" or scene.get("space") == "telephone"
                    or line.get("space") == "telephone" or (line.get("pause_ms") or 0) < 0
                    or radio_address._QUOTED.search(line["text"])
                    or radio_address._REPORT.search(plain(line["text"])) or radio_emotion._time_cut(line)):
                recent.clear()
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            prior = (beat or {}).get("from_line")
            kind = _choose(line, cue, beat or {}, prior in recent and number-prior <= 3)
            if script.get("hesitation_style") == HESITATION_STYLE and _UNBROKEN.search(cue):
                kind = None
            if kind:
                line["undertone"] = kind
                actor = (script.get("cast") or {}).get(line["speaker"]) or {}
                manner = (actor.get("speech") or {}).get("fear")
                if kind == "fear" and isinstance(manner, str) and manner in _FEAR:
                    line["undertone_manner"] = manner
            if beat and beat["source"] in ("script", "direction", "news", "warning"):
                recent.add(number)


def performance(kind, manner):
    if kind == "fear" and manner in _FEAR:
        cue, wait = _FEAR[manner]
        return READINGS[kind]._replace(cue=cue, wait_ms=wait)
    return READINGS.get(kind)


def boundaries(text):
    """Word indices after complete thoughts. Ordinals and abbreviations stay attached."""
    breaks = []
    text = text.strip()
    for match in _CLAUSE.finditer(text):
        prefix = plain(text[:match.start()])
        if match[0].startswith(".") and _ABBREVIATION.search(prefix):
            continue
        if prefix:
            breaks.append(len(prefix.split()))
    return breaks


def prepare_hesitations(script):
    """One small hesitation per thought. Leave authored silences and stage business alone."""
    if script.get("hesitation_style") != HESITATION_STYLE or script.get("subtext_style") != STYLE:
        return
    for scene in script["scenes"]:
        last = {}
        for i, line in enumerate(scene["lines"]):
            line.pop("hesitation_after", None)
            kind, actor = line.get("undertone"), line.get("speaker")
            if (kind not in _INSIDE or i-last.get(actor, -4) < 4
                    or any(line.get(k) for k in ("physical_beat", "projection", "sound_beat", "sound_reply"))
                    or any(line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
                    or (i and scene["lines"][i-1].get("pause_ms", 0) < 0)):
                continue
            text = line["text"]
            if re.search(r"…|\.{2,}|[!—–]|\w-\s", text):
                continue
            points = boundaries(text)
            if not points or len(points) > 3:
                continue
            # Fear can leak through after the initial reassurance. The other
            # readings let a final detail or show of politeness cost a little effort.
            cut = points[0] if kind == "fear" else points[-1]
            remaining = len(plain(text).split()) - cut
            if remaining < 2 or (kind == "fear" and cut > 6) or (kind != "fear" and remaining > 9):
                continue
            line["hesitation_after"] = cut
            last[actor] = i


def inner_cue(kind, manner):
    if kind == "fear" and manner in _HIDDEN_FEAR:
        return _HIDDEN_FEAR[manner]
    return _INSIDE[kind]


def inflection(kind, manner):
    """Approach and release in dB, inside the existing performance limits."""
    if kind == "fear":
        return {"tutuk": (-.55, -.4), "kontrollü": (-.25, .15),
                "keskin": (.3, -.25), "telaşlı": (.25, -.45)}.get(manner, (-.4, -.15))
    return {"sorrow": (-.4, -.55), "jealousy": (-.35, .2), "deception": (-.2, .4)}[kind]


def reading(line, script, beat, *, response=None, entry=None):
    if (script.get("subtext_style") != STYLE or entry or response not in (None, "steady")
            or line.get("action_frame") == "reported" or (beat or {}).get("source") == "exchange"):
        return None
    kind, manner = line.get("undertone"), line.get("undertone_manner")
    note = performance(kind, manner)
    if note and script.get("hesitation_style") == HESITATION_STYLE and line.get("hesitation_after"):
        return note._replace(cue=inner_cue(kind, manner))
    return note


def mark(row, line, script):
    row["subtext"] = line["undertone"]
    if script.get("hesitation_style") == HESITATION_STYLE and type(line.get("hesitation_after")) is int:
        row["hesitation_after"] = line["hesitation_after"]
    if "undertone_manner" in line:
        row["subtext_manner"] = line["undertone_manner"]
    row["_keep_air"] = True
