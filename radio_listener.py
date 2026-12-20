"""One silent acting cue for the person who hears the previous line."""

import re

import radio_address
import radio_context
import radio_emotion
import radio_habits
import radio_turns
from radio_reaction import plain

STYLE = "listening-v1"
LABELS = {"hold": "Şaşkınlıkla soluğunu tutma", "swallow": "Kaygıyla yutkunma",
          "consider": "Cevabı tartma"}
CUES = {
    "hold": "Son sözü duyunca soluğunu bir an tut. İlk söze doğal sesle gir.",
    "swallow": "Kaygını küçük bir yutkunmayla belli et. Sesini zorlamadan cevap ver.",
    "consider": "Son sözü sessizce tart. Karar verince tereddüdü bırakıp net cevap ver.",
}
_VETO = re.compile(
    r"\b(?:hemen|acele\w*|bekleme\w*|duraksamadan|tereddutsuz|tereddut etme|yutkunma\w*|"
    r"tutma\w*|sasirma\w*|duygusuz\w*|tepkisiz\w*|sogukkanli\w*|taklit\w*|"
    r"gibi|sanki|degil\w*|sakla\w*|gizle\w*|fisild\w*|bagir\w*|haykir\w*|kisik sesle|"
    r"tek nefeste|uzun (?:ara|es)|nefes al|soluk al|olmadan|anlat|aktar|hatirla)\b")
_SWALLOW = re.compile(r"\byutkun(?:up|arak|urken)?\b")
_HOLD = re.compile(r"\b(?:nefesini|solugunu) (?:bir an |kisaca )?tut(?:up|arak)?\b")
_THINK = re.compile(r"\b(?:tereddut (?:et|ederek)|kararsiz\w*|duraksayarak|cevabi tart|sozu ara)\b")


def prepare(script):
    """Freeze a role-specific response in new scripts only, before take signatures."""
    if script.get("listening_style") != STYLE:
        return
    frames = radio_context.frames(script)
    cast = script.get("cast") or {}
    for scene in script["scenes"]:
        lines = scene["lines"]
        members = {t.get("speaker") for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        played = set()
        last = -3
        previous_ok = False
        for i, line in enumerate(lines):
            line.pop("listening", None)
            slot = line.get("speaker")
            present = (next(frames) == "present" and slot in members
                       and line.get("perspective", "scene") == "scene"
                       and (line.get("space") or scene.get("space")) not in ("telephone", "none")
                       and not radio_address._QUOTED.search(line["text"])
                       and not radio_address._REPORT.search(plain(line["text"])))
            can_reply, previous_ok = present and previous_ok, present
            if not can_reply or i-last < 3:
                continue
            before = lines[i-1]
            if ((before.get("pause_ms") or 0) < 0 or (line.get("pause_ms") or 0) < 0
                    or (i > 1 and (lines[i-2].get("pause_ms") or 0) < 0)
                    or any(line.get(k) for k in ("physical_beat", "perception", "undertone", "insight",
                                                "hesitation_after", "subtext", "sound_reply", "sound_beat"))
                    or radio_turns.protected(before, line)
                    or before["text"].rstrip().endswith(("…", "...", "—", "–"))
                    or radio_address.listener(before, cast, members) != slot):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if (_VETO.search(cue) or radio_turns.CUT.search(cue) or radio_turns.FAST.search(cue)
                    or line.get("emotion") in ("neutral", "anger", "urgency", "relief")):
                continue
            emotion = line.get("emotion") or radio_emotion._hint(cue)
            role = cast.get(slot) or {}
            if _SWALLOW.search(cue) or (emotion in ("worry", "fear")
                                       and re.search(r"\b(?:bogazin dugumlen\w*|guclukle konus)\b", cue)):
                kind = "swallow"
            elif _HOLD.search(cue) or (emotion == "surprise" and radio_habits.surprise(role) != "soğukkanlı"):
                kind = "hold"
            elif _THINK.search(cue) or (emotion == "doubt" and before["text"].rstrip().endswith("?")):
                kind = "consider"
            else:
                continue
            if (slot, kind) not in played:
                line["listening"] = kind
                played.add((slot, kind))
                last = i


def reading(script, line):
    kind = line.get("listening")
    if script.get("listening_style") == STYLE and isinstance(kind, str) and kind in CUES:
        return kind
