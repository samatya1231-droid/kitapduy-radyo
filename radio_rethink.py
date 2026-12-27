"""A speaker reconsiders a thought in the same take. Never rewrite dialogue."""

import re
from typing import NamedTuple

from radio_reaction import plain
from radio_wordmarks import words

LEGACY_STYLE = "rethink-v1"
STYLE = "rethink-v2"
STYLES = (LEGACY_STYLE, STYLE)


class Reading(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    # Subtle changes towards the end of the first thought and into the next one.
    edges_db: tuple[float, float]


THOUGHTS = {
    "find_word": Reading("Sözü arayıp bulma",
                         "Sözü ararken kısaca dur. Bulunca doğal hızına dön.", 275, (-.35, .20)),
    "connect": Reading("Bağlantıyı o anda kurma",
                       "Kısa bir esle bağlantıyı kur, sesin hafifçe canlansın.", 255, (-.2, .45)),
    "settle": Reading("Emin olmaya başlama",
                      "Önce tart. Kısa bir esle netleş, sesi yükseltme.", 285, (-.25, .25)),
    "revise": Reading("Kararını yeniden tartma",
                      "İlk fikri bırak. Kısaca dur, yeni karara ağırlık ver.", 320, (-.35, .3)),
}

READINGS = {
    **THOUGHTS,
    "correct": Reading("Kendini düzeltme",
                       "Yanıldığını o anda fark et. Kısaca dur, doğru sözü net vurgula.", 300, (-.35, .55)),
    "regret": Reading("Söylediğine pişman olma",
                      "Söylediğine o anda pişman ol. Bir an dur, sesini kısmadan yumuşa.",
                      420, (.20, -.65)),
    "withdraw": Reading("Söylemekten vazgeçme",
                        "Söyleyecek gibi başla. Son anda dur, vazgeçtiğini sezdirerek açıkça bitir.",
                        380, (-.55, -.30)),
}

GUIDE = (
    "\nKaynakta kişi aynı replikte kendini düzeltiyor, söylediğine pişman oluyor veya "
    "söylemekten vazgeçiyorsa iki düşünceyi aynı replikte tut. Dönüşü uygun noktalamayla "
    "göster, niyeti direction alanına yaz. Kaynakta olmayan özür, tekrar veya tereddüt ekleme. "
    "Kişi konuşurken doğru sözü buluyor, bir bağlantı kuruyor, emin oluyor veya karar değiştiriyorsa "
    "yalnız o dönüşü direction içinde belirt. Örneğin “İki olayı birleştir.” ya da “Sözü ara.” "
    "Düşünceyi repliğin içinde duyur. Başına bekleme, dolgu sesi veya fazladan üç nokta ekleme."
)

_BREAK = re.compile(r"(?:\.{3}|…|[—–]|[.!]+(?=\s)|,(?=\s))\s*")
_REPORT = re.compile(r"\b(?:dedi|dedim ki|demisti\w*|diyordu\w*|diye|soylemisti\w*|anlatti\w*)\b")
_SKIP = re.compile(r"\b(?:alay\w*|saka\w*|rol yap\w*|taklit\w*|tekduze\w*|duz oku|tek nefeste|"
                   r"duraksama(?:dan)?|duraklama yapma|hic durma|soluksuz|beklemeden|bir cirpida|"
                   r"aceleyle|tereddutsuz|nefes\w*|uzun (?:es|durak\w*)|araya gir\w*|sozunu kes\w*|"
                   r"vurgula\w*|pisman degil\w*|pisman olma|pismanlik duyma|duzeltme|vazgecme|duygusuz\w*)\b")
_REGRET = re.compile(r"(?:(?:bunu|boyle|oyle|onu|sunu|bu sozu) )?(?:soylememeliydim|dememeliydim)|"
                     r"keske (?:(?:bunu|boyle|onu) )?(?:soylemeseydim|demeseydim)|"
                     r"(?:sozumu|lafimi|soyledigimi) geri aliyorum|"
                     r"(?:soyledigime|soylediklerime|bu sozume) pismanim")
_WITHDRAW = re.compile(r"(?:neyse |yok )?(?:bos ver|bosver|bos verin|vazgectim|onemli degil|"
                       r"soylemeyecegim|unut gitsin)|neyse")
_CHANGE = re.compile(r"^(?:hayır|hayir|yok|pardon)\s*[,!]\s*\w", re.IGNORECASE)

# A pause alone says nothing about the speaker's intention. Require a
# specific phrase in the dialogue or a matching local direction at the break.
_POINT = re.compile(r"(?:…|\.{3}|[.!?](?=\s))")
_FAST = re.compile(r"\b(?:hemen|aninda|hizla|hizlan\w*|acele\w*|dusunmeden|tereddut etme|"
                   r"kesintisiz|tek solukta|uzatma|durma|bekleme|es verme|ara verme|"
                   r"duraklama\w*|kesinlikle|panikle|uyar|soluk\w*|es ver|es birak|ara ver|"
                   r"(?:sozu|kelimeyi|sozcugu) arama|dusunme|kararsiz kalma)\b")
_WORD = re.compile(r"\b(?:sozu|kelime(?:yi|lerini)|sozcugu|dogru ifadeyi|adi(?:ni)?) "
                   r"(?:ara|ararken|arayarak|bul|sec|hatirla)\b")
_LINK = re.compile(r"\b(?:baglanti\w* (?:o anda )?(?:kur|fark et)|(?:iki )?(?:olayi|ipucunu|parcayi|"
                   r"ipuclarini|olaylari|parcalari) birlestir|oyununu coz|o anda (?:anla|kavra|fark et))\b")
_CERTAINTY = re.compile(r"\b(?:emin ol|eminles|netles|kesinlestir|kararini ver|karara var)\b")
_REVISION = re.compile(r"\b(?:(?:kararini|fikrini|dusunceni) (?:degistir|yeniden tart)|"
                       r"yeniden karar ver|ilk (?:fikrinden|kararindan) vazgec)\b")
_NEW_PLAN = re.compile(r"(?:vazgectim|aslinda|yok en iyisi|en iyisi|fikrimi degistirdim) ")
_INFERENCE = re.compile(r"(?:demek|oyleyse|o halde|dur bakayim|simdi anladim|iste bu yuzden)\b")
_SEARCHING = re.compile(r"\b(?:nasil desem|nasil soylesem|nasil anlatsam|ne desem|adi neydi|neydi adi)$")


def thought(text, cue):
    """Locate one playable change within a line, including a concluding question."""
    if (not text or re.search(r'[“”"«»‘—–]|\d|(?<!\w)[’\x27]|[’\x27](?!\w)', text)
            or _REPORT.search(plain(text)) or _SKIP.search(cue) or _FAST.search(cue)
            or len(re.findall(r"…|\.{3}", text)) > 1):
        return
    matches = []
    for point in _POINT.finditer(text):
        before, after = text[:point.start()], text[point.end():].strip()
        left, right = plain(before), plain(after)
        if not left or not right or after.startswith(("…", "...")):
            continue
        suspended = point.group() in ("…", "...")
        if re.match(r"(?:cabuk|kos|kacin|hemen|dikkat|yardim edin)\b", right):
            return
        if _REVISION.search(cue) and _NEW_PLAN.match(right):
            kind = "revise"
        elif (_LINK.search(cue) and _INFERENCE.match(right)
              or suspended and re.match(r"dur bakayim .+", right) and after.endswith("?")):
            kind = "connect"
        elif (suspended and _CERTAINTY.search(cue)
              and (re.search(r"\b(?:kadariyla|sanirim|galiba|belki|emin degilim|bir bakayim)$", left)
                   or re.match(r"(?:evet|tamam|iste|simdi) ", right))):
            kind = "settle"
        elif (not after.endswith("?")
              and (suspended and (_SEARCHING.search(left) or _WORD.search(cue))
                   or point.group() == "?" and _SEARCHING.search(left) and _WORD.search(cue))):
            kind = "find_word"
        else:
            continue
        matches.append((kind, len(words(before).split())))
    if len(matches) == 1:
        return matches[0]


def performance(kind, local):
    """Use an existing directed stop instead of asking for a second one."""
    if kind in THOUGHTS and re.search(r"\b(?:dur|durup|durakla|duraksayarak)\b", plain(local)):
        return {
            "find_word": "Sözü bulunca doğal hızına dön.",
            "connect": "Bağlantıyı o anda kur, sesin hafifçe canlansın.",
            "settle": "Sesini yükseltmeden netleş.",
            "revise": "Yeni kararına ağırlık ver.",
        }[kind]
    return READINGS[kind].cue


def identify(text, cue):
    """Require a single unambiguous switch. Never infer regret from an apology alone."""
    if (not text or re.search(r'[“”"«»‘?]|\d|(?<!\w)[’\x27]|[’\x27](?!\w)', text)
            or _REPORT.search(plain(text)) or _SKIP.search(cue)):
        return
    matches = []
    for point in _BREAK.finditer(text):
        before, after = text[:point.start()].strip(), text[point.end():].strip()
        if not before or not after or not words(before):
            continue
        marker = point.group().strip()
        broken = marker in ("—", "–", "…", "...")
        tail = plain(after)
        if marker != "," and (_REGRET.fullmatch(tail)
                or (tail in ("ozur dilerim", "affet beni", "beni affet")
                    and re.search(r"\b(?:pisman\w*|incittigini anla)\b", cue))):
            kind = "regret"
        elif broken and _WITHDRAW.fullmatch(tail):
            kind = "withdraw"
        elif (re.match(r"^daha dogrusu \w", tail)
              or (broken and _CHANGE.match(after) and not _WITHDRAW.fullmatch(tail))
              or (broken and re.match(r"^(?:yani|demek istedigim|yok yok) \w", tail)
                  and re.search(r"\b(?:duzelt\w*|yanildigini)\b", cue))):
            kind = "correct"
        else:
            continue
        matches.append((kind, len(words(before).split())))
    if len(matches) == 1:
        return matches[0]


def _choice(script, text, cue):
    choice = identify(text, cue)
    if choice or script.get("rethink_style") != STYLE:
        return choice
    return thought(text, cue)


def direction(script, original, turn, beat, local, space, actor, *, address=None):
    if (space == "telephone" or original.get("space") == "telephone"
            or original.get("action_frame") == "reported" or original.get("emotion") == "neutral"
            or original.get("pause_ms", 0) < 0 or turn.get("_response") not in (None, "repair", "search")
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_entrance", "_handoff",
                                         "_yield_floor", "_offer_sentence", "_finish_sentence"))
            or any(original.get(k) for k in ("emotion_arc", "trust", "knowledge", "listening", "perception",
                                             "physical_beat", "sound_reply", "sound_beat", "subtext", "projection",
                                             "turn_return", "focus_word", "word_focus", "pace_turn",
                                             "hesitation_after"))
            or any(original.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or (beat and (beat.get("stage") in ("held", "peak") or beat.get("source") == "exchange"))):
        return
    choice = _choice(script, original["text"], plain(local))
    if not choice:
        return
    kind, cut = choice
    if kind in THOUGHTS:
        # A mild trace of the earlier feeling can stay in the delivery. Don't
        # flatten active emotion, a trust change or a response to another actor.
        if (turn.get("_response") == "repair"
                or (address and (not address["reply"] or address.get("trust") or address.get("relation") == "kuşku"))
                or any(original.get(k) for k in ("hurt", "affection", "undertone", "insight", "physical_state"))
                or (beat and not (beat.get("source") == "memory" and beat.get("stage") == "carry"
                                   and beat.get("strength", 1) <= .5 and not beat.get("unresolved")))):
            return
    elif address or turn.get("_response") == "search":
        return
    if script.get("rethink_locked"):
        saved = original.get("rethink")
        return saved if valid(saved, choice) else None
    pace = (actor.get("speech") or {}).get("pace")
    target = READINGS[kind].wait_ms + {"atik": -30, "ölçülü": 35}.get(pace, 0)
    return {"kind": kind, "after_word": cut, "target_ms": target}


def valid(saved, choice):
    return (isinstance(saved, dict) and choice and (saved.get("kind"), saved.get("after_word")) == choice
            and type(saved["after_word"]) is int and type(saved.get("target_ms")) is int
            and saved["target_ms"]-READINGS[choice[0]].wait_ms in (-30, 0, 35))


def freeze(script, scenes):
    """Keep only decisions that fit beside the voice identity and local direction."""
    if script.get("rethink_style") not in STYLES or script.get("rethink_locked"):
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("rethink", None)
            if turn.get("_rethink"):
                line["rethink"] = dict(turn["_rethink"])
    script["rethink_locked"] = True


def mark(script, rows, lines):
    if script.get("rethink_style") not in STYLES or not script.get("rethink_locked"):
        return
    from radio_emotion import _parts

    for row, line in zip(rows, lines, strict=True):
        saved = line.get("rethink")
        if (saved and row["mode"] == "scene"
                and valid(saved, _choice(script, line["text"], plain(_parts(line, script)[1])))):
            row["rethink"] = dict(saved, status="directed")
            row["_keep_air"] = True
