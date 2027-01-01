"""Short-lived memory of a particular sound, separately for each actor in a scene."""
import re

import radio_context
from radio_reaction import plain

STYLE = "sound-memory-v1"
GUIDE = (
    "\nYalnız kaynakta gerçekten tekrarlanan kapı vuruşları ve gök gürültüsü için her olayda "
    "sound_reaction=natural kullan. Aynı kaynağa aynı kısa sound_source adını ver (ör. ön kapı). "
    "Kaynak değişirse ayrı ad ver. Tek bir vuruş dizisini ayrı olaylara bölme. Sabırsızlık veya "
    "kızgınlık varsa yerel oyunculuk notunda belirt. Yeni tehlike veya şiddetlenen ses için startle kullan. "
    "Sırf tepki göstermek için ses veya replik ekleme. Diğer durumlarda sound_source null olsun."
)
LABELS = {"recognize": "Sesi tanıyor", "settled": "Sese alıştı",
          "impatient": "Sabırsızlanıyor", "annoyed": "Kızgınlığını tutuyor"}
_REACTIONS = {
    "recognize": "tanıdık sese kısaca kulak ver",
    "settled": "sesi fark edip akışı koru",
    "impatient": "hafif sabırsızlıkla söze dön",
    "annoyed": "sesini yükseltmeden hafifçe sitem et",
}
_REPLIES = {"recognize": "Aynı sesi tanıdın. Kısaca karşılık ver.",
            "settled": "Sese alıştın. Dikkatin karşındakinde kalsın."}
_THREAT = re.compile(r"\b(?:tehlike\w*|tehdit\w*|zorla\w*|korkuyla|panikle|dehset\w*|"
                     r"baska (?:bir )?(?:ses|kapi|yerden)|bu kez sert\w*|daha (?:sert\w*|yuksek|guclu|siddetli))\b")
_HURRY = re.compile(r"\b(?:sabirsiz(?:ca|likla)?|aceleyle|beklesene|geliyorum|bir saniye)\b")
_ANNOYED = re.compile(r"\b(?:yeter artik|tamam duyduk|kac kere|of yine|biktim|kizgin(?:ca|ligini)?|sinirli(?:ce)?|sitem\w*)\b")
_RESTRAIN = re.compile(r"\b(?:sabirsizlanma|kiz(?:ma|madan)|sitem etme|sakin|sakinlikle|telaslanmadan)\b")
_LEAVE = {"enter_room", "leave_room", "next_room", "behind_door", "far"}


def _reading(count, note, line, direction, text):
    if note.get("cut"):
        text = " ".join(text.split()[note["cut"]:])
    if (note.get("slot") and note["cue"] == "knock" and note.get("manner") != "soğukkanlı"
            and not _RESTRAIN.search(direction)):
        if line.get("emotion") == "anger" or _ANNOYED.search(direction+" "+text):
            return "impatient" if count == 2 else "annoyed"
        if _HURRY.search(direction+" "+text):
            return "impatient"
    return "recognize" if count == 2 else "settled"


def prepare(script, startle, listen):
    """Link earlier *hearings*, never mentions or multiple taps in a single effect."""
    if script.get("sound_memory_style") != STYLE:
        return
    import radio_emotion

    frames = radio_context.frames(script)
    for scene in script["scenes"]:
        heard = {}
        words = 0
        source = None
        for i, line in enumerate(scene["lines"]):
            frame = next(frames)
            actor = line.get("speaker")
            beat = line.get("sound_beat")
            note = beat or line.get("sound_reply")
            words += len(line["text"].split())
            if frame != "present" or radio_emotion._time_cut(line) or line.get("pause_ms", 0) > 3000:
                heard.clear()
                continue
            if line.get("movement") in _LEAVE or line.get("space") == "telephone":
                heard.pop(actor, None)
                continue
            if not note:
                if any(line.get(k) in ("door_open", "door_close", "glass_break", "knock", "thunder")
                       for k in ("before", "during")):
                    heard.clear()
            else:
                cue = note["cue"]
                origin = scene["lines"][i-1] if beat and beat["slot"] == "after" else line
                if beat:
                    current = (cue, plain(origin.get("sound_source")), line.get("space") or scene.get("space"))
                    if current != source:
                        heard.clear()
                    source = current
                direction = plain(radio_emotion._parts(line, script)[1])
                text = plain(line["text"])
                if ((cue not in ("knock", "thunder") and not note.get("refocus"))
                        or line.get("emotion") in ("fear", "urgency", "surprise")
                        or line.get("subtext") or _THREAT.search(direction+" "+text)):
                    heard.clear()
                    continue
                recent = [(j, at) for j, at in heard.get(actor, ()) if i-j <= 6 and words-at <= 45]
                if (recent and line.get("sound_reaction") in (None, "natural")
                        and not startle.search(direction) and not listen.search(direction)):
                    count = len(recent)+1
                    note["repeat"] = {"back": i-recent[-1][0], "count": count,
                                      "reading": _reading(count, note, line, direction, text)}
                    if len(recent) == 2:
                        note["repeat"]["fallback"] = i-recent[0][0]
                else:
                    recent = []
                heard[actor] = recent[-1:] + [(i, words)]
            if line.get("after") in ("door_open", "door_close", "glass_break"):
                heard.clear()


def instruction(note, word=None):
    reading = (note.get("repeat") or {}).get("reading")
    if reading not in LABELS:
        return
    if "slot" not in note:
        return _REPLIES.get(reading)
    action = _REACTIONS[reading]
    if word:
        pause = "kısaca dur, " if reading != "recognize" else ""
        return f"«{word}» bitince {pause}{action}."
    if reading == "recognize":
        return "Sesi tanıdın. Kısaca dinleyip konuş."
    if reading == "settled":
        return "Sese alıştın. Konuşmanın akışını koru."
    return "Aynı vuruşu duyunca "+action+"."


def confirm(note, heard, row, when, rate):
    """Recount on the dry timeline. A rejected pause cannot make the next sound familiar."""
    repeat = note.pop("repeat", None)
    count = 1
    if isinstance(repeat, dict) and repeat.get("reading") in LABELS:
        for back in (repeat.get("back"), repeat.get("fallback")):
            if type(back) is not int or not 0 < back <= 6:
                continue
            prior = heard.get(row["line"]-back)
            if (not prior or prior[:3] != (row["scene"], row["name"], note["cue"])
                    or not 0 < when-prior[3] <= 24*rate):
                continue
            count = min(3, prior[4]+1)
            reading = repeat["reading"]
            if count == 2:
                reading = {"settled": "recognize", "annoyed": "impatient"}.get(reading, reading)
            note["repeat"] = dict(back=back, count=count, reading=reading)
            break
    heard[row["line"]] = row["scene"], row["name"], note["cue"], when, count


def strength(note):
    count = note.get("repeat", {}).get("count", 1)
    return {2: .62, 3: .32}.get(count, 1.)
