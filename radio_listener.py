"""One silent acting cue for the person who hears the previous line."""

import re

import radio_address
import radio_context
import radio_emotion
import radio_habits
import radio_turns
from radio_reaction import plain

LEGACY_STYLE = "listening-v1"
STYLE = "listening-v2"
STYLES = (LEGACY_STYLE, STYLE)
LABELS = {"hold": "Şaşkınlıkla soluğunu tutma", "swallow": "Kaygıyla yutkunma",
          "consider": "Cevabı tartma", "disbelief": "Duyduğu söze inanamama",
          "receive": "Haberi sindirme"}
CUES = {
    "hold": "Son sözü duyunca soluğunu bir an tut. İlk söze doğal sesle gir.",
    "swallow": "Kaygını küçük bir yutkunmayla belli et. Sesini zorlamadan cevap ver.",
    "consider": "Son sözü sessizce tart. Karar verince tereddüdü bırakıp net cevap ver.",
    "disbelief": "Son sözü bir an tart. Kısa bir solukla, duyduğuna inanamadan ona sor.",
    "receive": "Haberi kısa bir nefesle karşıla. Sesini zorlamadan ilk sözü bul, sonra toparlan.",
}
_VETO = re.compile(
    r"\b(?:hemen|acele\w*|bekleme\w*|duraksamadan|tereddutsuz|tereddut etme|yutkunma\w*|"
    r"tutma\w*|sasirma\w*|duygusuz\w*|tepkisiz\w*|sogukkanli\w*|taklit\w*|"
    r"gibi|sanki|degil\w*|sakla\w*|gizle\w*|fisild\w*|bagir\w*|haykir\w*|kisik sesle|"
    r"tek nefeste|uzun (?:ara|es)|nefes al|soluk al|olmadan|anlat|aktar|hatirla)\b")
_SWALLOW = re.compile(r"\byutkun(?:up|arak|urken)?\b")
_HOLD = re.compile(r"\b(?:nefesini|solugunu) (?:bir an |kisaca )?tut(?:up|arak)?\b")
_THINK = re.compile(r"\b(?:tereddut (?:et|ederek)|kararsiz\w*|duraksayarak|cevabi tart|sozu ara)\b")
_DOUBT = re.compile(r"\b(?:duydugunu (?:anlamaya calis|sindir)|kulaklarina inanama\w*|"
                    r"inanamayarak|inanamadan|hayretle|saskinlikla|anlam vereme\w*)\b")
_NEWS = re.compile(r"\b(?:kotu|aci|sarsici|beklenmedik) haberi (?:sindir|kabulleneme\w*)\b")
_VISUAL = re.compile(r"\b(?:gordugune|gorduklerine|manzaraya|goruntuye|gorunce|"
                    r"\w+in adina|bakinca|okuyunca)\s+(?:bir an )?(?:sasir\w*|hayret\w*)\b")


def _echo(statement, question):
    """Match the final word in Turkish, allowing only a change of person."""
    def tokens(text):
        return re.findall(r"\w+", text.translate(str.maketrans("Iİ", "ıi")).lower())

    words = tokens(statement)
    if not words or len(words[-1]) < 3 or plain(words[-1]) in radio_turns.PARTICLES:
        return False
    last = words[-1]
    forms = {last}
    if len(last) >= 5 and re.search(r"[dt][ıiuü][mn]$", last):
        forms.add(last[:-1] + ("n" if last.endswith("m") else "m"))
    return bool(forms.intersection(tokens(question)))


def _response(before, line, cue, emotion, role, pair):
    # A repeated word can also be routine confirmation. Require evidence
    # of disbelief in the listener's own direction or authored emotion.
    if (radio_habits.surprise(role) == "soğukkanlı" or radio_turns.WAIT.search(cue)
            or re.search(r"\b(?:alay\w*|saka\w*|teyit\w*|sasirmadan|sakin\w*|olagan\w*|yavas\w*)\b", cue)):
        return None
    if _NEWS.search(cue) or (emotion in (None, "", "sorrow", "worry", "fear", "surprise")
                             and radio_emotion._direct_loss(before, line, pair)):
        return "receive"
    text = line["text"].strip()
    if (text.endswith("?") and len(text.split()) <= 5 and not re.search(r"[.!?…]", text[:-1])
            and not before["text"].rstrip().endswith("?")
            and (emotion in ("doubt", "surprise") or _DOUBT.search(cue))
            and _echo(before["text"], text)):
        return "disbelief"


def prepare(script):
    """Freeze a role-specific response in new scripts only, before take signatures."""
    if script.get("listening_style") not in STYLES:
        return
    modern = script["listening_style"] == STYLE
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
            # Only a closing bridge can move behind the listener's last
            # question. Other musical and physical cues retain priority.
            bridge = (modern and scene is script["scenes"][-1] and i == len(lines)-1
                      and line.get("music_cue") == "sting_bridge" and line.get("after", "none") == "none")
            if ((before.get("pause_ms") or 0) < 0 or (line.get("pause_ms") or 0) < 0
                    or (i > 1 and (lines[i-2].get("pause_ms") or 0) < 0)
                    or any(line.get(k) for k in ("physical_beat", "perception", "undertone", "insight",
                                                "hesitation_after", "subtext", "sound_reply", "sound_beat"))
                    or radio_turns.protected(before, dict(line, music_cue="none") if bridge else line)
                    or (modern and radio_habits.in_disguise(script, before, line))
                    or before["text"].rstrip().endswith(("…", "...", "—", "–"))
                    or radio_address.listener(before, cast, members) != slot):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if (_VETO.search(cue) or radio_turns.CUT.search(cue) or radio_turns.FAST.search(cue)
                    or (modern and _VISUAL.search(cue))
                    or line.get("emotion") in ("neutral", "anger", "urgency", "relief")):
                continue
            emotion = line.get("emotion") or radio_emotion._hint(cue)
            role = cast.get(slot) or {}
            kind = _response(before, line, cue, emotion, role, len(members) == 2) if modern else None
            if _SWALLOW.search(cue) or (emotion in ("worry", "fear")
                                       and re.search(r"\b(?:bogazin dugumlen\w*|guclukle konus)\b", cue)):
                kind = "swallow"
            elif _HOLD.search(cue) or (not kind and emotion == "surprise"
                                      and radio_habits.surprise(role) != "soğukkanlı"):
                kind = "hold"
            elif _THINK.search(cue) or (emotion == "doubt" and before["text"].rstrip().endswith("?")):
                kind = "consider"
            if not kind or (bridge and kind != "disbelief"):
                continue
            if (slot, kind) not in played:
                line["listening"] = kind
                played.add((slot, kind))
                last = i


def reading(script, line):
    kind = line.get("listening")
    style = script.get("listening_style")
    if (style in STYLES and isinstance(kind, str) and kind in CUES
            and (style == STYLE or kind in ("hold", "swallow", "consider"))):
        return kind


def bridge_start(row, lead, limit, original):
    """Wait for the last short reply, provided there is room for the musical phrase."""
    note = row.get("listening") or {}
    if (note.get("kind") == "disbelief" and row.get("music_cue") == "sting_bridge"
            and 0 < row["end_ms"]-row["start_ms"] <= 3000):
        after = lead + row["end_ms"]/1000 + .12
        if after + 2.0 <= limit:
            return after
    return original
