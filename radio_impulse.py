"""The first answer to a change in the scene, shared by the booth and the edit."""
import re

import radio_address
import radio_dialogue
import radio_emotion
import radio_habits
import radio_outburst
import radio_phrasing
import radio_turns
from radio_reaction import NO_DOUBT, PLAYS, plain
from radio_wordmarks import checked_frames, words

LEGACY_STYLE = "reply-v1"
STYLE = "reply-v2"

# A playable direction, never text or an audio sample. A restrained actor
# shouldn't suddenly race through the same line as a hot-headed one.
CUES = {
    **{key: PLAYS[key].cue for key in radio_habits.CONFLICT.values()},
    "loss": "Önce kısa, doğal bir nefes al. İlk söz zor gelsin, sonra toparlan.",
    "surprise": "Şaşkınlıkla bir an dur. İlk söze tutun, sonra doğal hızına dön.",
    "brisk": "Öfkeyle tempoyu sıkılaştır. Bağırmadan son sözü tane tane söyle.",
    "sharp": "Öfkeyle kısa ve keskin gir. Son sözü yavaşlat, bağırma.",
    "rush": "Öfkeyle hızlan, heceleri koru. Son sözü netleştir, bağırma.",
    "restrained": "Öfkeni dizginle. Ölçülü gir, son sözü biraz ağırlaştır.",
    "halting": "Öfkeni tutarken bir an dur. Sonra heceleri yutmadan toparlan.",
}
LABELS = {
    **{key: PLAYS[key].label for key in radio_habits.CONFLICT.values()},
    "loss": "Haberi sindirme", "surprise": "Şaşkınlık",
    "brisk": "Öfkeyle hızlanma", "sharp": "Keskin itiraz", "rush": "Telaşlı itiraz",
    "restrained": "Kontrollü öfke", "halting": "Tutuk öfke",
}
RESPONSES = {"loss": "absorb", "surprise": "shock", "restrained": "restrain", "halting": "restrain",
             **{key: key for key in radio_habits.CONFLICT.values()}}
_PACE = re.compile(r"\b(?:hemen|bekleme\w*|tereddut\w*|durak\w*|yavas\w*|hiz\w*|acele\w*|"
                   r"ara ver|es (?:ver|birak)|bir an dur|sakin\w*|nefes\w*|soluk\w*|"
                   r"duygusuz\w*|sasirma|ofkelenme|sesini degistir\w*)\b")


_ADDRESS = re.compile(
    r"\b(?:sen|siz|seni|senin|sana|sizin|size|sizi|senden|sizden|"
    r"(?:yapti|etti|soyledi|cagirdi|birakti|unuttu|sakladi|geldi|gitti|verdi|aldi|gordu|sustu)n(?:iz|uz)?|"
    r"(?:yapar|eder|der|mi)sin(?:iz)?|(?:musun|yapiyorsun|istiyorsun|diyorsun)(?:uz)?|"
    r"dinle|dinleyin|cevap ver(?:in)?|sus|susun)\b")
_OMISSION = re.compile(r"\b(?:etme|yapma|soyleme|anlatma|verme|dinleme|arama|gelme|haber verme)din(?:iz)?\b")
_QUOTE = re.compile(r"""[“”"«»‘]|(?<!\w)'|['’](?!\w)""")
_REPORTED = re.compile(r"\b(?:dedi|diyordu|demisti|diye bagirdi|anlatti|soylemisti)\b")
_DO_NOT_PLAY = re.compile(
    r"\b(?:alay\w*|saka\w*|sogukkanli\w*|duygusuz\w*|tepkisiz\w*|dalgaci\w*|"
    r"kendini savunma|cekinme|cekinmeden|yatistirma|yumusama|itiraz etme|umursama|gulumse\w*)\b")


def addressed(before, line, script, pair):
    # Without a clear vocative, don't guess who was addressed in a group.
    text = before["text"].strip()
    if any(_QUOTE.search(t) or _REPORTED.search(plain(t)) for t in (text, line["text"])):
        return False
    if script.get("outburst_style") == radio_outburst.STYLE:
        cast = script.get("cast") or {}
        members = {before.get("speaker"), line.get("speaker")}
        if radio_address.listener(before, cast, members) != line.get("speaker"):
            return False
        if radio_address._vocatives(text, cast):
            return True
        return bool(pair and (_ADDRESS.search(plain(text)) or _OMISSION.search(plain(text))))
    name = plain(line.get("character"))
    parts = text.split(",")
    addresses = {plain(parts[0]), plain(parts[-1])} if len(parts) > 1 else set()
    named = name and name in addresses
    if not named and any(plain(role.get("name")) in addresses for role in (script.get("cast") or {}).values()
                         if role and role.get("name")):
        return False
    words = plain(text)
    # Previously signed dialogue takes used only the original address list.
    omission = script.get("tension_style") and _OMISSION.search(words)
    return bool(named or (pair and (_ADDRESS.search(words) or omission)))


def _listener(before, line, heard, beat, script, pair, cue):
    """React to an audible outburst aimed at this actor. Do not copy the anger."""
    if (not heard or heard.get("emotion") != "anger"
            or heard.get("source") not in ("script", "direction")
            or heard.get("stage") not in ("begin", "rise", "peak")
            or _DO_NOT_PLAY.search(cue) or (beat and (
                beat.get("unresolved") or beat.get("stage") in ("held", "release", "peak")
                or beat.get("source") in ("mask", "warning", "comfort", "news")))
            or not addressed(before, line, script, pair)):
        return None
    actor = (script.get("cast") or {}).get(line["speaker"]) or {}
    modern = script.get("outburst_style") == radio_outburst.STYLE
    if modern and re.search(r"\b(?:irkilme\w*|urkme\w*|tepki verme|geri cekilme|sesini yukseltme)\b", cue):
        return None
    # The actor's current intention takes precedence over their general habit.
    answer = plain(line["text"])
    mood = (beat or {}).get("emotion") or line.get("emotion")
    if re.search(r"\b(?:yatistir\w*|teselli et|gerilimi dusur|sakinlestir\w*)\b", cue):
        kind = "soothe"
    elif re.search(r"\b(?:kendini savun|sucu reddet|itiraz et|hakkini savun)\b", cue):
        kind = "defend"
    elif re.search(r"\b(?:cekinerek|sinerek|urker\w*|irkil\w*)\b", cue):
        kind = "flinch"
    elif re.match(r"(?:lutfen )?(?:sakin ol(?:un)?|beni dinle(?:yin)? lutfen|kizma(?:yin)?|bir soluk al)\b", answer):
        kind = "soothe"
    elif re.match(r"(?:hayir )?(?:ben yapmadim|benim sucum degil|bana haksizlik ediyor\w*|haksizsin\w*)\b", answer):
        kind = "defend"
    elif mood in ("fear", "worry", "doubt"):
        kind = "flinch"
    else:
        speech = radio_habits.clean(actor.get("speech"))
        kind = radio_habits.CONFLICT.get(speech.get("conflict"))
        if (modern and not kind and radio_habits.surprise(actor) == "kolay irkilir"
                and radio_outburst.mode(script, before) == "raised"):
            kind = "flinch"
    if mood and not ((kind == "flinch" and mood in ("fear", "worry", "doubt"))
                     or (kind == "defend" and mood == "resolve")):
        return None
    return kind


def choose(before, line, beat, script, *, pair, response=None, entry=None, heard=None):
    """Respect explicit timing, reported speech, and feelings already in progress."""
    if (not before or not radio_dialogue._pair(before, line)
            or before["pause_ms"] < 0 or line.get("emotion") == "neutral"
            or any(t.get("action_frame") == "reported" for t in (before, line))
            or entry in ("cut_in", "pickup", "quick_answer")
            or response not in (None, "absorb", "shock", "check", "insist", "rally", "probe")
            or radio_dialogue._ends(before, "…", "...", "—", "–")):
        return None
    cue = plain(radio_emotion._parts(line, script)[1])
    if heard and heard.get("emotion") == "anger":
        cue = re.sub(r"\bsakinlestir", "yatistir", cue)
    if (radio_dialogue.waiting(cue) or radio_turns.CUT.search(cue) or NO_DOUBT.search(cue)
            or radio_phrasing._STILL.search(cue) or radio_phrasing._AIR.search(cue)
            or radio_emotion.MASK.search(cue) or _PACE.search(cue)):
        return None
    reaction = _listener(before, line, heard, beat, script, pair, cue)
    if reaction:
        return reaction
    if (not beat or beat.get("stage") not in ("begin", "rise", "peak")
            or beat.get("source") not in ("news", "direction", "script")):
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
        # A generic retort can say "bağırma" over an explicit "bağır".
        if script.get("outburst_style") == radio_outburst.STYLE and radio_outburst.mode(script, line):
            return None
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
