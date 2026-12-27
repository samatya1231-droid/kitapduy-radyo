"""Brief, actor-local physical direction. Never synthesize a breath or edit the words."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_turns
from radio_reaction import plain

STYLE = "physical-v1"
GESTURE_STYLE = "gesture-v1"
TEARS_STYLE = "held-tears-v1"


class Reading(NamedTuple):
    label: str
    onset: str
    recovery: str
    pause_ms: int


READINGS = {
    "winded": Reading("Koşudan sonra",
                      "Soluğun kısa. Sözleri anlam gruplarında böl, heceleri tam söyle. Ek ses çıkarma.",
                      "Nefesin düzene giriyor. Cümleyi kendi ritminde tamamla.", 470),
    "waking": Reading("Yeni uyanmış",
                      "İlk söz biraz ağır gelsin, sonra dikkatin açılsın. Esnemeden net konuş.",
                      "Dikkatin açıldı. İlk sözü tartıp doğal hızına dön.", 505),
    "holding_tears": Reading("Ağlamasını tutuyor",
                             "Sesin bir an hafif titresin. Ağlamadan toparlan, son heceyi net söyle.",
                             "Sözün başında kendini topla. Sesin durulsun, duyguyu içinde tut.", 490),
}

# Fallback for a clear, local acting note only. Dialogue is never positive evidence.
_LOCAL = {
    "winded": re.compile(r"\b(?:nefes nefese|soluk soluga|kosudan sonra solugun kesik)\b"),
    "waking": re.compile(r"\b(?:uykudan yeni uyan(?:din|mis|irken)|yeni uyanmis|mahmur bir sesle)\b"),
    "holding_tears": re.compile(r"\b(?:aglamani|gozyaslarini|goz yaslarini) (?:tut|tutarak|bastir|gizle)\b"),
}
# These are actor instructions, never a search of the words spoken on air.
_RESTRAIN = re.compile(
    r"\b(?:aglamamak icin (?:kendini tut|diren|dudagini isir)|aglamamaya (?:calis|calisarak)|"
    r"(?:aglamani|goz ?yaslarini) (?:zorla |guclukle )?(?:tut|tutarak|tutmaya calis|bastir|bastirarak|gizle|sakla))\b")
_CONFLICT = re.compile(
    r"\b(?:aglamasini|goz ?yaslarini (?:tutan|bastiran|gizleyen)|aglamamak icin kendini tutan|"
    r"(?:onun|baskasinin|cocugun|karsindakinin) goz ?yaslarini|bastirma|saklama|"
    r"titretme|titremeden|titremesin|titremeyen|aglar gibi|aglamaya basla|aglamayi birak|"
    r"sesin duzeldi|kendini topladin|sesin duruldu|rol yap|numara yap)\b")
_SETTLE = "Titremeyi tekrarlama. Duygun sürsün, kendi konuşma ritmine yumuşakça dön."
_HELD = {
    "brief": Reading("Ağlamasını tutuyor",
                     "Ağlamanı tut. Sesin bir an çok hafif titreyip durulsun. Sözü uzatma, son sesi yutma.",
                     _SETTLE, 490),
    "phrase": Reading("Ağlamasını tutuyor",
                      "Ağlamanı tut. İlk vurguda sesin bir kez hafif titresin. Söz ilerledikçe durul, son heceyi net söyle.",
                      _SETTLE, 490),
}


def is_restraint(note):
    return bool(_RESTRAIN.search(plain(note)))


def held_reading(beat):
    if beat.get("kind") == "holding_tears" and isinstance(beat.get("shape"), str):
        return _HELD.get(beat["shape"])
# "Nefes nefese gelen adama seslen" describes the person being addressed.
_OTHER = re.compile(
    r"\b(?:(?:nefes nefese|soluk soluga) (?:gelen|kalan|kosan|olan)|"
    r"(?:nefes nefese|soluk soluga|yeni uyanmis|mahmur|gozyaslarini tutan) "
    r"(?:adam|kadin|cocuk|arkadas|karsindak|kiz|oglan|birine|ona|biri|kisi|yolcu|genc)\w*|"
    r"anlat|anlatirken|aktar|hatirla|betimle|tasvir et)\b")
_VETO = re.compile(
    r"\b(?:degil\w*|olmadan|gibi yapma|taklit\w*|sesini degistir|nefes almadan|tek nefeste|"
    r"hic durmadan|soluksuz|duz oku|tonunu degistirme|tekduze|duygusuz|tutma|gizleme|"
    r"fisild\w*|haykir\w*|bagir\w*|hickir\w*|aglayarak|esneyerek|uyanik|toparlandin|"
    r"nefesin duzeldi|solugun duzeldi|sesin titremesin|nefes nefese olma|taklit etme)\b")


def prepare(script):
    """Freeze the onset and at most one nearby recovery when making a new script."""
    if script.get("physical_style") != STYLE:
        return
    frames = radio_context.frames(script)
    modern = script.get("tears_style") == TEARS_STYLE
    number = 0
    for scene in script["scenes"]:
        pending = {}
        settled = set()
        words = 0
        for i, line in enumerate(scene["lines"]):
            number += 1
            line.pop("physical_beat", None)
            prior_pause = (scene["lines"][i-1].get("pause_ms") or 0) if i else 0
            if prior_pause > 700:
                pending.clear()
                settled.clear()
            slot = line.get("speaker")
            frame = next(frames)
            if (slot in (None, "N") or line.get("perspective", "scene") != "scene"
                    or frame == "reported" or scene.get("space") == "telephone"
                    or line.get("space") == "telephone" or radio_emotion._time_cut(line)
                    or radio_address._QUOTED.search(line["text"])
                    or radio_address._REPORT.search(plain(line["text"]))):
                pending.clear()
                settled.clear()
                continue
            previous = pending.pop(slot, None)
            before = words
            words += len(line["text"].split())
            tag = line.get("physical_state")
            cue = plain(radio_emotion._parts(line, script)[1])
            held = modern and (tag == "holding_tears" or bool(_RESTRAIN.search(cue)))
            if not held:
                settled.discard(slot)
            if (tag == "steady" or line.get("emotion") in ("neutral", "relief")
                    or prior_pause < 0 or (line.get("pause_ms") or 0) < 0 or _VETO.search(cue)
                    or _OTHER.search(cue)
                    or radio_turns.CUT.search(cue) or radio_emotion.RELEASE.search(cue)):
                continue
            hints = {kind for kind, pattern in _LOCAL.items() if pattern.search(cue)}
            if modern and (held or (previous and previous[0] == "holding_tears")):
                if (_CONFLICT.search(cue) or radio_turns.FAST.search(cue)
                        or line.get("emotion") in ("anger", "resolve") or slot in settled):
                    continue
                if held:
                    hints.add("holding_tears")
            if isinstance(tag, str) and tag in READINGS:
                hints.add(tag)
            if len(hints) > 1:
                continue
            kind = next(iter(hints), None)
            if previous:
                last, source, start_words = previous
                if number-source <= 3 and before-start_words <= 28 and kind in (None, last):
                    if modern and last == "holding_tears":
                        # A repeated tag is still the same event. A grieving actor
                        # can steady their voice without ceasing to be sad.
                        settled.add(slot)
                        if (not line.get("perception") and not line.get("undertone")
                                and line.get("emotion") in (None, "sorrow", "shame", "worry")):
                            line["physical_beat"] = {"kind": last, "stage": "recovery", "source": source,
                                                     "shape": "phrase"}
                        continue
                    if (not line.get("perception") and not line.get("undertone")
                            and not line.get("emotion") and not radio_turns.FAST.search(cue)):
                        line["physical_beat"] = {"kind": last, "stage": "recovery", "source": source}
                    continue
            if not kind:
                continue
            line["physical_beat"] = {"kind": kind, "stage": "onset", "source": number}
            if modern and kind == "holding_tears":
                line["physical_beat"]["shape"] = "brief" if words - before <= 2 else "phrase"
                # Only intervening speech counts. A long confession can still
                # be followed immediately by a quiet, more composed reply.
                pending[slot] = kind, number, words
            else:
                pending[slot] = kind, number, before


def reading(line, script):
    beat = line.get("physical_beat")
    if (script.get("physical_style") != STYLE or not isinstance(beat, dict)
            or line.get("speaker") == "N" or line.get("perspective", "scene") != "scene"
            or line.get("action_frame") == "reported" or beat.get("stage") not in ("onset", "recovery")):
        return None
    kind = beat.get("kind")
    if script.get("tears_style") == TEARS_STYLE and kind == "holding_tears":
        return held_reading(beat) or READINGS[kind]
    return READINGS.get(kind) if isinstance(kind, str) else None


def freeze(script, scenes):
    """Only list an actual acting cue in the listening guide, including on resume."""
    if script.get("tears_style") != TEARS_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            beat = line.get("physical_beat") or {}
            if held_reading(beat) and not turn.get("_held_tears"):
                line.pop("physical_beat", None)


def mark(script, rows, lines):
    """Protect the real intake of breath and exclude marked takes from neutral references."""
    if script.get("physical_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        if reading(line, script):
            row["physical_beat"] = dict(line["physical_beat"])
            row["_keep_air"] = row["_intentional"] = True


def label(mark):
    name = READINGS[mark["kind"]].label
    return name if mark["stage"] == "onset" else name + " · Toparlanma"
