"""A direct personal remark and the actor's immediate response to it."""
import re
from typing import NamedTuple

import radio_address
import radio_habits
import radio_turns
from radio_profiles import plain as name_key
from radio_reaction import plain


class Reply(NamedTuple):
    label: str
    wait_ms: int
    cue: str
    edges_db: tuple[float, float]


# One intention for the actor and one matching contour for the studio.
READINGS = {
    "hurt_close": Reply("Yakınından gelen kırıcı söz", 525,
                        "Bunu ondan beklemiyordun. Bir an dur, kırgınlığın ilk vurguda sezilsin.",
                        (-.65, .05)),
    "hurt_quiet": Reply("Kırgınlığını tutuyor", 475,
                        "Sözü bir an sindir. Sesini kısmadan ilk kelimeyi biraz zor çıkar, net bitir.",
                        (-.55, -.10)),
    "hurt_firm": Reply("İncinip kendini savunuyor", 340,
                       "İlk vurgunda kırgınlığın sezilsin. Sesini yükseltmeden kendini savun.",
                       (-.25, .45)),
    "moved": Reply("Güzel bir sözle duygulanıyor", 420,
                   "Bu söz sana iyi geldi. İlk vurgun ısınsın, abartmadan karşılık ver.",
                   (-.40, .15)),
    "moved_reserved": Reply("Takdiri ölçülü karşılıyor", 345,
                            "Duyduğun söz hoşuna gitti. Küçük bir gülümsemeyle kısa ve ölçülü karşılık ver.",
                            (-.25, .10)),
    "support": Reply("Karşısındakinin sıkıntısını duyuyor", 365,
                     "Önce onun sıkıntısını duy. Yumuşak gir, son sözünle yanında olduğunu hissettir.",
                     (-.50, .20)),
}

# Require the whole remark. A word like "kırıldım" elsewhere in the dialogue
# must never be enough to infer who hurt whom.
_REMARK = {
    "hurt": re.compile(r"(?:seni (?:bir daha |artik )?(?:gormek istemiyorum|sevmiyorum|istemiyorum)|"
                       r"sana (?:hic |artik )?guvenmiyorum|sana hic guvenmedim|"
                       r"(?:sen )?beni (?:cok |yine )?hayal kirikligina ugrattin|"
                       r"(?:sen )?benim icin artik yoksun|hayatimdan cik|senden (?:nefret ediyorum|utaniyorum))"),
    "moved": re.compile(r"(?:seninle (?:cok )?gurur duyuyorum|iyi ki varsin|iyi ki yanimdasin|"
                        r"sensiz basaramazdim|sen olmasaydin basaramazdim|beni hic yalniz birakmadin|"
                        r"sana (?:hep |her zaman )?inandim)"),
    "support": re.compile(r"(?:(?:kendimi )?(?:cok )?yalniz hissediyorum|(?:cok )?yalnizim|"
                          r"artik dayanamiyorum|ne yapacagimi bilmiyorum|(?:cok )?korkuyorum)"),
}
_ANSWER = {
    "hurt": re.compile(r"(?:bunu senden (?:hic )?beklemezdim|bunu bana nasil soylersin|"
                       r"bana bunu nasil soylersin|(?:cok )?kirildim|bu (?:sozun )?beni (?:cok )?kirdi)"),
    "moved": re.compile(r"(?:bunu duymak (?:bana )?(?:cok )?iyi geldi|iyi ki sen de varsin|"
                        r"bunu (?:senden )?duymaya ihtiyacim vardi|beni (?:cok )?duygulandirdin)"),
    "support": re.compile(r"(?:(?:ben )?(?:yanindayim|buradayim)|yalniz degilsin|istersen konusabiliriz|"
                          r"anlatmak ister misin|yaninda kalayim mi|seni dinliyorum)"),
}
_INTENT = {
    "hurt": re.compile(r"\b(?:incin\w*|gucen\w*|kirgin\w*|kirilarak|sozu agirina git\w*)\b"),
    "moved": re.compile(r"\b(?:duygulan\w*|icten tesekkur et|ici\w* isin\w*|sevincle)\b"),
    "support": re.compile(r"\b(?:teselli et|destek ol|guven ver|yatistir\w*)\b"),
}
_SHORT = {
    "hurt": {"peki", "anladim", "tamam", "oyle olsun", "demek oyle", "sahi mi", "neden"},
    "moved": {"tesekkur ederim", "sag ol", "cok sag ol", "tesekkurler", "gercekten mi"},
}
_AVOID = re.compile(r"\b(?:saka\w*|alay\w*|iron\w*|takil\w*|gulerek|gulums\w*|eger|farz et|"
                    r"rol yap\w*|taklit\w*|yalan\w*|blof|numara\w*|duymaz\w*|aldir\w*|"
                    r"uzulme\w*|incinme\w*|kirilm\w*|duygulanma\w*|belli etme\w*|"
                    r"tepki verme\w*|dikkate alma|soguk\w*|hissiz\w*|ofke\w*|"
                    r"bagir\w*|haykir\w*|fisilda\w*|kesin\w*|sert\w*|itiraf\w*|"
                    r"hemen|durak\w*|nefes\w*|soluk\w*|hizlan\w*|tereddut\w*)\b")
_BUSY = ("knowledge", "insight", "trust", "trust_change", "subtext", "undertone", "perception",
         "notices", "emotion_arc", "emotion_hold", "physical_beat", "projection", "sound_reply",
         "sound_beat", "pace_turn", "turn_return", "hesitation_after")


def _words(text, target):
    """Remove only a single known vocative, not a qualification or another remark."""
    parts = text.strip(" .?!").split(",")
    if len(parts) == 2:
        names = {name_key(n) for n in (target["name"], *target.get("aliases", []))}
        for i, part in enumerate(parts):
            if name_key(part) in names:
                return plain(parts[1-i])
    return plain(text)


def choose(before, line, cast, members, source, cue):
    """The writer may flag an unusual remark, but the reply must corroborate it."""
    actor, sender = cast.get(line["speaker"]), cast.get(before["speaker"])
    if (not actor or not sender or not actor.get("name") or not sender.get("name")
            or actor["name"] == sender["name"]
            or any(t.get(k) for t in (before, line) for k in _BUSY)
            or before.get("emotion") not in (None, "sorrow", "worry", "fear", "joy")
            or any(c in before["text"] for c in "?…") or "..." in before["text"]
            or line["text"].rstrip().endswith(("!", "…", "...", "—", "–"))
            or _AVOID.search(source+" "+cue) or radio_turns.WAIT.search(cue)
            or radio_address.listener(line, cast, members) != before["speaker"]):
        return
    words, answer = _words(before["text"], actor), _words(line["text"], sender)
    if not words or not answer or re.search(r"\b(?:saka\w*|eger|farz et|diyelim ki)\b", words+" "+answer):
        return
    signal = line.get("word_reaction")
    matched = next((k for k, pattern in _REMARK.items() if pattern.fullmatch(words)), None)
    if signal and signal != matched and matched:
        return
    kind = matched or signal
    if not isinstance(kind, str) or kind not in _REMARK:
        return
    mood = line.get("emotion")
    if mood and mood != {"hurt": "sorrow", "moved": "joy", "support": "worry"}[kind]:
        return
    habits = radio_habits.clean(actor.get("speech"))
    names = {name_key(n) for n in (sender["name"], *sender.get("aliases", []))}
    forms = {a["form"] for a in habits.get("address", []) if name_key(a["name"]) in names}
    close = len(forms) == 1 and bool(forms & {"samimi", "şefkatli"})
    # Don't presume intimacy from a family tie, a shared voice or the other
    # person's form of address. A generic "Peki" alone is not evidence.
    evidence = _ANSWER[kind].fullmatch(answer) or _INTENT[kind].search(cue)
    if not evidence and not (matched and close and answer in _SHORT.get(kind, ())):
        return
    if kind == "support":
        return "support"
    if kind == "moved":
        return "moved" if close else "moved_reserved"
    if habits.get("conflict") == "kendini savunur" and (line["text"].rstrip().endswith("?")
                                                        or "savun" in cue):
        return "hurt_firm"
    if close and habits.get("conflict") != "çekinir":
        return "hurt_close"
    return "hurt_quiet"
