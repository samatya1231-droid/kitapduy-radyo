"""The first answer to a change in the scene, shared by the booth and the edit."""
import re

import radio_dialogue
import radio_emotion
import radio_phrasing
import radio_turns
from radio_reaction import NO_DOUBT, plain
from radio_wordmarks import checked_frames, words

STYLE = "reply-v1"

# A playable direction, never text or an audio sample. A restrained actor
# shouldn't suddenly race through the same line as a hot-headed one.
CUES = {
    "loss": "Önce kısa, doğal bir nefes al. İlk söz zor gelsin, sonra toparlan.",
    "surprise": "Şaşkınlıkla bir an dur. İlk söze tutun, sonra doğal hızına dön.",
    "brisk": "Öfkeyle tempoyu sıkılaştır. Bağırmadan son sözü tane tane söyle.",
    "sharp": "Öfkeyle kısa ve keskin gir. Son sözü yavaşlat, bağırma.",
    "rush": "Öfkeyle hızlan, heceleri koru. Son sözü netleştir, bağırma.",
    "restrained": "Öfkeni dizginle. Ölçülü gir, son sözü biraz ağırlaştır.",
    "halting": "Öfkeni tutarken bir an dur. Sonra heceleri yutmadan toparlan.",
}
LABELS = {
    "loss": "Haberi sindirme", "surprise": "Şaşkınlık",
    "brisk": "Öfkeyle hızlanma", "sharp": "Keskin itiraz", "rush": "Telaşlı itiraz",
    "restrained": "Kontrollü öfke", "halting": "Tutuk öfke",
}
RESPONSES = {"loss": "absorb", "surprise": "shock", "restrained": "restrain", "halting": "restrain"}
_PACE = re.compile(r"\b(?:hemen|bekleme\w*|tereddut\w*|durak\w*|yavas\w*|hiz\w*|acele\w*|"
                   r"ara ver|es (?:ver|birak)|bir an dur|sakin\w*|nefes\w*|soluk\w*|"
                   r"duygusuz\w*|sasirma|ofkelenme|sesini degistir\w*)\b")


def choose(before, line, beat, script, *, pair, response=None, entry=None):
    """Respect explicit timing, reported speech, and feelings already in progress."""
    if (not before or not beat or not radio_dialogue._pair(before, line)
            or beat.get("stage") not in ("begin", "rise", "peak")
            or beat.get("source") not in ("news", "direction", "script")
            or before["pause_ms"] < 0 or line.get("emotion") == "neutral"
            or any(t.get("action_frame") == "reported" for t in (before, line))
            or entry in ("cut_in", "pickup", "quick_answer")
            or response not in (None, "absorb", "shock", "check", "insist", "rally", "probe")
            or radio_dialogue._ends(before, "…", "...", "—", "–")):
        return None
    cue = plain(radio_emotion._parts(line, script)[1])
    if (radio_dialogue.waiting(cue) or radio_turns.CUT.search(cue) or NO_DOUBT.search(cue)
            or radio_phrasing._STILL.search(cue) or radio_phrasing._AIR.search(cue)
            or radio_emotion.MASK.search(cue) or _PACE.search(cue)):
        return None
    emotion = beat["emotion"]
    if emotion == "sorrow" and pair:
        news = (re.search(r"\bkotu haberi (?:sindir|kabulleneme)\w*\b", cue)
                and not re.search(r'[?“”"«»]', before["text"]))
        if news or radio_emotion._direct_loss(before, line, pair):
            return "loss"
    if emotion == "surprise":
        return "surprise"
    if emotion == "anger":
        actor = (script.get("cast") or {}).get(line["speaker"]) or {}
        style = (actor.get("speech") or {}).get("anger")
        return {"keskin": "sharp", "telaşlı": "rush", "kontrollü": "restrained",
                "tutuk": "halting"}.get(style, "brisk")
    return None


def clause_break(row, line):
    """Only consider the first sentence break if both words were actually timed."""
    if (row.get("impulse") not in ("sharp", "brisk", "rush") or row.get("_overlap")
            or row.get("boundary") not in ("tek", "ayrı") or row.get("after", "none") != "none"):
        return None
    text = line["text"]
    first = re.match(r"^([^.!?…]+)[!.]\s+(\S.*)$", text)
    if not first or not first[2][0].isupper():
        return None
    opening = words(first[1]).split()
    n = len(opening)
    if n < 2 or len(opening[-1]) < 3 or len(words(first[2]).split()) < 2:
        return None
    start = row["start_frame"]
    stamps = checked_frames(row.get("_word_frames"), len(words(text).split()), row["end_frame"]-start)
    if stamps:
        return start+stamps[n-1][1], start+stamps[n][0]
