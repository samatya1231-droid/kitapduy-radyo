"""A surprising admission can colour one more reply from its actual listener."""

import re

import radio_address
import radio_emotion
import radio_habits
import radio_knowledge
import radio_listener
import radio_turns
from radio_profiles import DISCLOSURE_STYLE as STYLE
from radio_reaction import plain

LABELS = {"admission": "İtirafı ilk kez duyuyor", "reflection": "İtirafın ardından toparlanıyor"}
PAUSE_STYLE = "admission-pause-v1"
RECEPTION_STYLE = radio_knowledge.RECEPTION_STYLE
REACTIONS = {
    "disbelief": ("Şaşkınlık", "İlk sözü güçlükle bul. Şaşkınlık sesinde kalsın, yükselme.", 45),
    "empathy": ("Anlayış", "Nedenini kavrayınca ona dön. İlk sözden sonra sesin ısınsın.", -85),
    "hurt": ("Hayal kırıklığı", "İlk sözü ölçerek söyle. Son vurguda kırgınlığın duyulsun.", 95),
}
_RECEIVE = {
    None: "Son sözünü dinle, bir an sindir.",
    "soğukkanlı": "Bir an tart. Soğukkanlılığını koru.",
    "temkinli": "Duyduğunu tart, söze temkinle gir.",
    "kolay irkilir": "Bir an irkil. Toparlanıp ona karşılık ver.",
}
_HURT = re.compile(r"(?:(?:ben )?(?:bunu )?(?:senden|sizden) (?:hic )?beklemezdim|"
                   r"(?:bunu )?bana nasil yap(?:tin|abildin)|bunu benden neden sakladin|"
                      r"(?:ben )?(?:sana|size) (?:o kadar |cok )?guvenmistim|beni (?:cok )?kirdin)")
_EMPATHY = re.compile(r"(?:(?:ben )?(?:simdi )?(?:seni|sizi) (?:simdi |cok iyi )?anliyorum|"
                      r"(?:simdi )?neden (?:boyle )?yaptigini (?:simdi )?anliyorum|"
                      r"(?:ben )?seni suclamiyorum|zor olmus(?:tur)? (?:senin|sizin) icin)")
_STUNNED = re.compile(r"(?:inanamiyorum|nasil yani|sen mi|siz mi|hic aklima gelmezdi|hic beklemiyordum)")
NOTES = {"bu sana dokunsun": "hurt", "onu anla": "empathy", "inanmakta zorlan": "disbelief"}


def response(line, cue):
    """Use the listener's own words or local direction, never the subject of the confession."""
    text = line["text"].strip()
    if re.search(r"\b(?:ama|fakat|oysa|degil|zaten|saka\w*|aslinda)\b", plain(text)):
        return
    first = plain(re.split(r"[.!?…]", text, 1)[0])
    if _HURT.fullmatch(first):
        return "hurt"
    if _EMPATHY.fullmatch(first):
        return "empathy"
    if line.get("emotion") == "surprise" or _STUNNED.fullmatch(first):
        return "disbelief"
    return NOTES.get(cue)


def grave(script, line):
    """A marked first answer, never a later reflection or an old saved take."""
    return (script.get("admission_pause_style") == PAUSE_STYLE and reading(script, line) == "admission"
            and line["pace_turn"].get("grave") is True)


def reception(script, line, beat):
    """An explicit first flash of surprise or hurt can share the confession beat."""
    if script.get("reception_style") != RECEPTION_STYLE or not grave(script, line):
        return
    kind = line["pace_turn"].get("reaction")
    if kind not in REACTIONS:
        return
    if beat and (beat.get("stage") != "begin" or beat.get("source") not in ("script", "direction")
                 or beat.get("influence") or beat.get("scene_feeling") or beat.get("emotional_memory")
                 or beat.get("emotion") != {"disbelief": "surprise", "hurt": "sorrow"}.get(kind)):
        return
    return kind


def freeze(script, scenes):
    """Report only an acting instruction that survived the final take's direction budget."""
    if script.get("reception_style") != RECEPTION_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (turn for take in directed["lines"] for turn in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if kind := reception(script, line, None):
                line["pace_turn"]["played"] = turn.get("_reception") == kind

# The voice itself stays fixed. The first response and the next thought have
# different objectives, even if the recording splits the dialogue across takes.
_READINGS = {
    None: ("Son sözü bir an sindir. İlk sözü bul, sonra toparlan.",
           "Duyduğun hâlâ aklında. İlk sözü tart, sonra doğal ritmine dön.", 535),
    "soğukkanlı": ("Sözü sessizce tart. Tepkini tut, cevaba dengeli gir.",
                   "Ölçünü koru. Duyduğunun ağırlığı ilk vurguda kalsın.", 475),
    "temkinli": ("Son sözü tart. İlk söze temkinle gir, son heceyi net bırak.",
                 "İlk sözde biraz temkin kalsın. Sonra akışına dön.", 565),
    "kolay irkilir": ("Son söz bir an çarpsın. İlk vurgudan sonra toparlan.",
                      "İlk söze toparlanarak gir. Şaşkınlığı tekrarlama.", 420),
}

_ADMIT = re.compile(r"\b(?:itiraf et|itiraf ederek|sirri acikla|sirrini acikla)\b")
_SPOKEN = re.compile(r"^(?:sana |size )?itiraf ediyorum \w+")
_DENY = re.compile(r"\b(?:saka\w*|degil|olmadan|sanki|farz et|vazgec\w*|gibi|yalan\w*|"
                   r"sasirmadan|sasirma|sasirmamis\w*|olagan\w*|bilinen|duymazdan)\b")
_CONFIRM = re.compile(r"(?:evet|dogru|aynen|evet dogru|evet oyle|aynen oyle|oyle|oyle oldu|"
                      r"(?:evet )?(?:ben|bendim|ben yaptim|ben soyledim|benim|oydu|o bendim))")
_BACK = re.compile(r"^(?:peki )?(?:bunu (?:bana |benden )?(?:neden|niye|nasil|sen mi|sen )|"
                   r"bunca (?:zaman|yil) (?:bana|benden|bunu)|o zaman neden|o yuzden|"
                   r"simdi (?:anliyorum|anladim)|demek (?:ki|bu|o|sen)|"
                   r"(?:neden|niye|nasil) (?:bana|bunu|benden)|(?:neden|niye|nasil)(?: peki)?$)\b")


def reading(script, line):
    mark = line.get("pace_turn")
    if script.get("disclosure_style") == STYLE and isinstance(mark, dict) and mark.get("kind") in LABELS:
        return mark["kind"]


def performance(script, line):
    actor = (script.get("cast") or {}).get(line["speaker"]) or {}
    trait = radio_habits.surprise(actor)
    first, later, wait = _READINGS[trait]
    if reading(script, line) == "reflection":
        return later, 365 + (wait - 500)//3
    if grave(script, line):
        if kind := reception(script, line, None):
            _, cue, offset = REACTIONS[kind]
            return _RECEIVE[trait] + " " + cue, wait + 200 + offset
        return "Sözün ağırlığını hisset. " + first, wait + 200
    return first, wait


def _free(line, cue, *, hurt=False):
    return (not any(line.get(k) for k in ("listening", "turn_return", "physical_beat", "trust_change"))
            and line.get("music_cue", "none") == "none"
            and (line.get("emotion") in (None, "", "surprise") or hurt and line.get("emotion") == "sorrow")
            and not (radio_turns.FAST.search(cue) or radio_turns.WAIT.search(cue)
                     or radio_address._DIRECTED.search(cue) or radio_address._SPECIFIC.search(cue)
                     or radio_emotion.RELEASE.search(cue) or _DENY.search(cue)))


def admission(before, line, source, cue, *, hurt=False):
    """Require an actual admission plus evidence that it is new to this listener."""
    said, heard = before.get("insight") or {}, line.get("insight") or {}
    text = plain(before["text"])
    if (not (_ADMIT.search(source) or _SPOKEN.search(text))
            or not _free(line, cue, hurt=hurt) or _DENY.search(source)
            or radio_listener._FAMILIAR.search(plain(line["text"])+" "+cue)
            or radio_knowledge._UNCERTAIN.search(text) or "?" in before["text"]
            or before.get("trust_change") or before.get("listening")):
        return False
    if said or heard or line.get("knowledge") or before.get("knowledge"):
        return (said.get("kind") == "tell" and heard.get("kind") == "discover"
                and said.get("listener") == line.get("character") and heard.get("source") is not None
                and said.get("topic") and said["topic"] == heard.get("topic"))
    return True  # The caller already verified the listener's reaction.


def reflection(first, confirmation, line, source, cue):
    """A direct confirmation and a backward reference, never just the next line."""
    if (not _free(line, cue) or not _free(confirmation, source)
            or line.get("knowledge") or line.get("insight") or line.get("emotion") or confirmation.get("emotion")
            or first.get("character") != line.get("character")
            or "?" in confirmation["text"] or radio_listener._FAMILIAR.search(cue)
            or radio_knowledge._PRETEND.search(source+" "+cue)
            or radio_emotion._hint(cue) or radio_emotion._hint(source) or not _BACK.search(plain(line["text"]))):
        return False
    fact = confirmation.get("insight") or {}
    if fact or confirmation.get("knowledge"):
        return (fact.get("kind") == "tell" and fact.get("listener") == line["character"]
                and fact.get("topic") == (first.get("insight") or {}).get("topic"))
    return bool(_CONFIRM.fullmatch(plain(confirmation["text"])))
