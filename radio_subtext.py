"""Play the gap between a character's words and their intention, one turn at a time."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_turns
from radio_reaction import plain

STYLE = "subtext-v1"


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


def reading(line, script, beat, *, response=None, entry=None):
    if (script.get("subtext_style") != STYLE or entry or response not in (None, "steady")
            or line.get("action_frame") == "reported" or (beat or {}).get("source") == "exchange"):
        return None
    return performance(line.get("undertone"), line.get("undertone_manner"))


def mark(row, line):
    row["subtext"] = line["undertone"]
    if "undertone_manner" in line:
        row["subtext_manner"] = line["undertone_manner"]
    row["_keep_air"] = True
