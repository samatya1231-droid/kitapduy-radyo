"""Direct the end of a hint and the beginning of its answer as one beat."""

import re
from typing import NamedTuple

STYLE = "implied-request-v1"
GUIDE = """Son sözde ne duydum, ondan ne istiyorum? Cevap bir ayrıntıdan doğsun.
Duyguyu açıklamadan karar değişimini duyur. Olumsuzluğu koru. İki direction da kısa olsun.
Yalnız kaynak destekliyorsa yanıtın reply_intent alanını seç. Örtük kal davetini kabul stay,
nazikçe ayrılma leave, dinleme listen, zaman tanıma give_time, somut güvence reassure,
sorudan konu değiştirerek kaçış deflect. Diğerlerinde null."""


class Reading(NamedTuple):
    label: str
    rest_ms: int
    hint: str
    reply: str


READINGS = {
    "stay": Reading("Kalmasını istiyor · daveti sezdi", 520,
                    "Kalmasını iste. Son sözü gündelik tut, cevabı ona bırak.",
                    "Daveti fark et. İlk sözde durul, kalmaya konuşurken karar ver."),
    "leave": Reading("Kalmasını istiyor · incitmeden ayrılıyor", 575,
                     "Kalmasını iste. Son sözü gündelik tut, cevabı ona bırak.",
                     "Daveti duy. İlk hece yumuşak, gitme kararın sonunda netleşsin."),
    "listen": Reading("Söylemeye çekiniyor · alan açıyor", 650,
                      "Söze gir, en zor yerine gelince vazgeçecek gibi ol.",
                      "Sözünü tamamlamasını bekle. İlk kelimeyle ona yer aç."),
    "give_time": Reading("Henüz hazır değil · acele ettirmiyor", 695,
                         "Bitirmek istediğin cümle ağır gelsin. Son heceyi yutma.",
                         "Tereddüdünü duy. Bir an bekle, ilk sözde baskıyı kaldır."),
    "reassure": Reading("Kaygısını sezdi · somut güvence veriyor", 385,
                        "Asıl kaygın sorunun sonuna azıcık sızsın.",
                        "Sorunun ardındaki kaygıyı duy. Güvenceyi somut ayrıntıya ver."),
    "deflect": Reading("Cevabı bekliyor · konuyu değiştiriyor", 485,
                       "Sorunun sonunda cevabı gerçekten bekle.",
                       "Cevap ağzına gelsin. İlk sözü tartıp başka konuya sığın."),
}

_WAIT = re.compile(r"(?:(?:bu kez |bu sefer )?(?:ben )?beklerim|acelem yok|acele etme|"
                   r"hazir olunca konusuruz|ne zaman istersen|vaktim var)")
_LISTEN = re.compile(r"(?:(?:seni )?dinliyorum|vaktim var|anlatabilirsin|buradayim|acelem yok)")
_INVITE = re.compile(r"\b(?:daha|henuz|hala|fazla|iki|ikinci|sana da|senin icin|"
                     r"sicak|yeni|erken|gec degil|yer var|vakit var|vaktimiz var)\b")
_STAY = re.compile(r"\b(?:kalayim|kalirim|kaliyorum|oturayim|icerim|iceyim|"
                   r"otururum|gitmiyorum|biraz daha kalabilirim|acelem yok)\b")
_LEAVE = re.compile(r"\b(?:kalamam|gitmeliyim|gitmem (?:gerek|lazim|gerekiyor)|"
                    r"yetismem (?:gerek|lazim)|cikmam lazim|baska sefere|bir dahaki sefere)\b")
_CONTRARY = re.compile(r"\b(?:alay\w*|ironik|saka\w*|tersle\w*|umursama\w*|soguk\w*|"
                       r"tereddutsuz|hemen cevap|cevabin hazir|duraksamadan|sozunu kes\w*)\b")
_BUSY = ("subtext", "undertone", "perception", "notices", "rethink", "trust", "trust_change",
         "knowledge", "insight", "emotion_hold", "emotion_arc", "projection", "physical_beat",
         "affection", "hurt", "sound_reply", "word_focus", "focus_word", "turn_return", "pace_turn")


def _intent(a, b, cast):
    from radio_personal import _words

    key = b.get("reply_intent")
    left = _words(a["text"], cast[b["speaker"]])
    right = _words(b["text"], cast[a["speaker"]])
    if not left or not right or "!" in b["text"]:
        return None
    # Without the writer's judgement, recognise only two tightly bounded exchanges.
    unfinished = a["text"].rstrip().endswith(("…", "..."))
    if key in (None, "give_time") and _WAIT.fullmatch(right) and "?" not in b["text"]:
        if (unfinished and left in ("seni affetmek istiyorum ama", "isterdim ama", "istiyorum ama")
                or left in ("bana biraz zaman ver", "henuz hazir degilim", "daha hazir degilim")):
            return "give_time"
    if key in (None, "listen") and _LISTEN.fullmatch(right) and "?" not in b["text"]:
        if (unfinished and re.fullmatch(r"(?:sana )?bir sey (?:soyleyecektim|diyecektim)(?: ama)?", left)
                or left in ("nasil soyleyecegimi bilmiyorum", "nereden baslasam bilmiyorum")):
            return "listen"
    if key in ("stay", "leave") and _INVITE.search(left) and "?" not in b["text"]:
        if re.search(r"\b(?:git|kalma|istemiyorum|degildir|gerek yok|kal|kalsana)\b", left):
            return None
        stay, leave = bool(_STAY.search(right)), bool(_LEAVE.search(right))
        if stay != leave and stay == (key == "stay") and not re.search(r"\b(?:ama|fakat|sanma|yoksa)\b", right):
            return key
    if key == "reassure" and "?" in a["text"] and "?" not in b["text"]:
        if re.search(r"\b(?:kontrol ettim|yanimda|guvende|kilitledim|yanindayim|merak etme)\b", right):
            if not re.search(r"\b(?:degil\w*|ama|fakat|sandim|sanmistim|belki|hayir)\b", right):
                return key
    if key == "deflect" and "?" in a["text"] and "?" in b["text"] and len(right.split()) >= 4:
        if not set(left.split()).intersection(right.split()) - {"mi", "mu", "sen", "ben", "de", "da", "bir"}:
            return key
    return None


def _available(line, script):
    import radio_address
    import radio_emotion
    import radio_impulse
    import radio_turns
    from radio_reaction import plain

    cue = plain(radio_emotion._parts(line, script)[1])
    return (line.get("perspective", "scene") == "scene" and line.get("action_frame") == "present"
            and line.get("space") not in ("none", "telephone") and line.get("pause_ms", 0) >= 0
            and not line.get("emotion") and not any(line.get(k) for k in _BUSY)
            and not (radio_emotion._time_cut(line) or radio_address._QUOTED.search(line["text"])
                     or radio_impulse._REPORTED.search(plain(line["text"])) or _CONTRARY.search(cue)
                     or radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue)))


def choices(script, scene, lines, members):
    """Return non-overlapping pairs only when the two actors address each other."""
    if script.get("subtext_pair_style") != STYLE or scene.get("space") in ("telephone", "none"):
        return {}
    import radio_address
    import radio_turns

    cast = script.get("cast") or {}
    pairs = {}
    for i, (a, b) in enumerate(zip(lines, lines[1:])):
        if len(pairs) == 2:
            break
        if (i-1 in pairs or a["speaker"] == b["speaker"] or radio_turns.protected(a, b)
                or not all(t["speaker"] in members and (cast.get(t["speaker"]) or {}).get("name") for t in (a, b))
                or script.get("subtext_pairs_locked") and not b.get("heard_request")):
            continue
        key = _intent(a, b, cast)
        if (key and key not in pairs.values() and _available(a, script) and _available(b, script)
                and radio_address.listener(a, cast, members) == b["speaker"]
                and radio_address.listener(b, cast, members) == a["speaker"]
                and (not script.get("subtext_pairs_locked") or b["heard_request"] == _mark(key, a, b))):
            pairs[i] = key
    return pairs


def direct(lines, pairs):
    """Commit both readings or neither, after focus and higher priority acting decisions."""
    for i, key in pairs.items():
        a, b = lines[i:i+2]
        start, answer = a.pop("_pair_option", None), b.pop("_pair_option", None)
        if not start or not answer or a.get("word_focus") or b.get("word_focus"):
            continue
        a.update(direction=start, _expressive=True, _pair_hint=key)
        b.update(direction=answer, _expressive=True, _pair_answer=key)


def _mark(key, a, b):
    return {"kind": key, "from": a["speaker"], "to": b["speaker"]}


def freeze(script, scenes):
    if script.get("subtext_pair_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        previous = None
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("heard_request", None)
            key = turn.get("_pair_answer")
            if key and previous and previous.get("_pair_hint") == key:
                line["heard_request"] = _mark(key, previous, turn)
            previous = turn
    script["subtext_pairs_locked"] = True


def mark(script, rows):
    if script.get("subtext_pair_style") != STYLE or not script.get("subtext_pairs_locked"):
        return
    import radio_context

    offset = 0
    for scene in script["scenes"]:
        frames = radio_context.frames({"scenes": [scene]})
        lines = [dict(t, action_frame=f) for t, f in zip(scene["lines"], frames, strict=True)]
        members = {t["speaker"] for t in lines if t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
        for i, key in choices(script, scene, lines, members).items():
            a, b = rows[offset+i:offset+i+2]
            if all(t.get("mode") == "scene" and not t.get("_overlap") for t in (a, b)):
                b["heard_request"] = {"kind": key, "from_line": a["line"]}
        offset += len(lines)
