"""Warmth belongs to an addressed line, never to an actor's permanent voice."""
import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_habits
import radio_subtext
import radio_turns
from radio_profiles import plain as name_key
from radio_reaction import plain

STYLE = "affection-v1"
REUNION_STYLE = "reunion-v1"
ENCOUNTER_LIMIT = 8
RECOGNITION_NOTE = "Yıllar sonra tanı."
GRIEVANCE_NOTE = "Eski kırgınlığını sezdir."


class Reading(NamedTuple):
    label: str
    cue: str
    reserved: str
    edges_db: tuple[float, float]


READINGS = {
    "love": Reading("Sevgi", "Sevgini ona rahatça duyur. Son sözü sıcak ve net bırak, fısıldama.",
                    "Sevgini ölçülü bir sıcaklıkla duyur. Son sözü açık söyle.", (-.12, .22)),
    "longing": Reading("Özlem", "Özlemini ilk sözde tut. Son vurguda içini aç, sesini kısma.",
                       "Özlemin yalnız son vurguda sezilsin. Sesini dolgun tut.", (-.25, .18)),
    "admiration": Reading("Hayranlık", "Hayranlığın bir an sesini canlandırsın. Takdirini yalın ve içten söyle.",
                          "Saygını koru. Hayranlığını tek, berrak bir vurguyla duyur.", (.12, .35)),
    "reunion": Reading("Kavuşma", "İlk sözcükte onu yeniden görmenin sevinci duyulsun. Sonra sıcak ve rahat konuş.",
                       "İlk sözde kavuşma sevincin sezilsin. Sonra ölçülü ve sıcak konuş.", (.52, -.12)),
}
MOMENTS = {
    "recognition": Reading("Yıllar sonra tanıma", "İlk sözde hafifçe şaşır. Onu tanıdıkça sesin açılsın, ünlem ekleme.",
                           "Tanıdığın anda hafifçe şaşır, sonra ölçünü koru.", (.24, .08)),
    "elapsed": Reading("Aradan geçen zaman", "Geçen süreyi şimdi fark etmiş gibi, son söze doğru yavaşça yumuşa.",
                       "Geçen yılları tek bir ölçülü vurguyla hissettir.", (.08, -.15)),
    "missed": Reading("Kavuşmada özlem", "Şimdi yüzüne bak. Özlemin sesine usulca yayılsın, son heceyi net bırak.",
                      "Özlemini tek sıcak vurguyla sezdir, mesafeni koru.", (-.14, .24)),
    "grievance": Reading("Eski kırgınlık", "İlk sözün yumuşak kalsın. Eski kırgınlık son vurguna hafifçe takılsın, çıkışma.",
                         "Eski kırgınlığın tek bir vurguda sezilsin. Ölçülü ve net kal.", (.08, -.22)),
    "mixed": Reading("Özlemden siteme", "Özlemini içten söyle. Siteme geçerken gülümsemen silinsin, sesini yükseltme.",
                     "İlk sıcaklığı siteme geçerken hafifçe geri çek. Net kal.", (.18, -.18)),
}


def entry(note):
    return MOMENTS.get(note.get("moment"), READINGS[note["kind"]])


_ECHO = {
    "love": "Sözü sana dokunsun. Cevabının sonuna sıcak bir gülümseme kat.",
    "longing": "Onun özlemini duy. Cevabına yumuşak gir, son heceyi net tut.",
    "reunion": "İlk heyecanı onunla paylaş. Cevabın sıcak bir gülümsemeyle bitsin.",
}
_EMOTIONS = {"love": (None, "joy"), "longing": (None, "sorrow", "joy"),
             "admiration": (None, "joy"), "reunion": (None, "joy", "surprise")}
_VOCATIVES = {"ebeveyn": {"anne", "annem", "anneciğim", "baba", "babam", "babacığım"},
              "evlat": {"kızım", "oğlum", "yavrum", "evladım"}, "kardeş": {"kardeşim", "abim", "ablam"},
              "dost": {"dostum", "arkadaşım"}}

# Require a whole statement. A character can talk about a feeling, quote it,
# deny it or pretend to feel it without actually directing it at the listener.
_LOVE = re.compile(r"(?:ben de |ben )?(?:seni|sizi) (?:(?:cok|o kadar|her seyden cok|canimdan cok|hep) )?"
                   r"(?:seviyorum|seviyorum iste|sevdim)|(?:sen|siz) benim icin cok degerli(?:sin|siniz)|"
                   r"(?:cok )?seviyorum (?:seni|sizi)")
_MISS = re.compile(r"(?:ben de |ben )?(?:seni|sizi|sesini|sesinizi) "
                   r"(?:(?:cok|o kadar|ne kadar|ne cok|ne kadar cok|nasil|oyle|pek|cok ama cok) )?"
                   r"(?:ozledim|ozlemisim|ozluyorum)|(?:cok )?ozledim (?:seni|sizi)|"
                   r"(?:seni|sizi) (?:gormeyi|duymayi) (?:cok )?ozledim")
_ADMIRE = re.compile(r"(?:(?:sana|size|cesaretine|cesaretinize|azmine|azminize|sabrina|sabriniza|"
                      r"yaptiklarina|yaptiklariniza) (?:gercekten |hep )?hayran(?:im| kaldim)|"
                      r"hayranim (?:sana|size)|(?:seninle|sizinle) (?:cok )?gurur duyuyorum|"
                      r"(?:seni|sizi) (?:gercekten |gonulden )?takdir ediyorum)")
_TOGETHER = re.compile(r"(?:(?:yillar sonra|sonunda|nihayet) )?(?:(?:sana |size )?kavustum|"
                        r"kavustuk|(?:yeniden|yine|tekrar) (?:kavustuk|bir aradayiz|bulustuk)|"
                        r"(?:seni|sizi) (?:yeniden|yine|tekrar) gormek (?:ne|ne kadar|cok) guzel|"
                        r"(?:seni|sizi) (?:yeniden|yine|tekrar) gordugume (?:cok )?sevindim)")
_RETURN = re.compile(r"(?:(?:sonunda |nihayet |yillar sonra )?(?:dondun|geldin|dondunuz|geldiniz)|"
                     r"hos geldin(?:iz)?|yillar (?:sonra|oldu)|bunca (?:yil|zaman) sonra)(?: |$)")
_MEET = re.compile(r"\b(?:kavus\w*|yeniden gor\w*|yillar sonra karsilas\w*|tekrar bulus\w*)\b")
_IMPLIED = {
    "love": (r"sevgi\w*|sefkat\w*", (r"iyi ki varsin(?:iz)?|iyi ki yanimdasin|seninle gecirdigim|"
                                    r"sen benim (?:bir tanem\w*|en kiymetli\w*)|senin yerin (?:bende|kalbimde)")),
    "longing": (r"ozlem\w*|hasret\w*", (r"(?:hep )?yolunu gozledim|gozum yollarda kaldi|"
                                        r"senin (?:sesini|donusunu|ayak seslerini) bekledim|sensiz gecen|yoklugunda")),
    "admiration": (r"hayran\w*|takdir\w*", (r"inanilmazsin|muthissin|harikasin|senin (?:azmin\w*|cesaretin\w*|"
                                           r"sabrin\w*)|bunu ancak sen (?:basarabilirdin|yapabilirdin)")),
    "reunion": (r"kavus\w*|yeniden gor\w*", (r"sonunda (?:dondun|geldin)|yillar sonra (?:seni|yine)|"
                                            r"bunca (?:yil|zaman) sonra|yeniden karsimdasin")),
}
_AMBIGUOUS = re.compile(r"\b(?:ama|fakat|lakin|keske|eger|sanki|belki|dedi\w*|diye|degil\w*|"
                        r"demedim|saka\w*|hayir|asla|hic|sanma\w*|nefret\w*|pisman\w*|olmasa\w*)\b")
_SKIP = re.compile(r"\b(?:alay\w*|saka\w*|iron\w*|taklit\w*|rol yap\w*|gibi davran\w*|"
                   r"yalan\w*|kandir\w*|sahte\w*|gizle\w*|sakla\w*|belli etme\w*|"
                   r"duygusuz\w*|mesafeli\w*|soguk\w*|tekduze\w*|duz oku|tonunu degistirme|"
                   r"duyurma|yansitma|olmadan|degil|sitem\w*|ofke\w*|kirgin\w*|"
                   r"fisilda\w*|bagir\w*|haykir\w*|vurgula\w*|tek nefeste|nefes\w*|"
                   r"aglay\w*|hickir\w*|dedi|demisti\w*|diye|hayal et\w*)\b")
_BUSY = ("trust", "trust_change", "hurt", "listening", "knowledge", "insight", "perception", "notices",
         "emotion_arc", "emotion_hold", "focus_word", "physical_beat", "projection", "subtext", "undertone",
         "hesitation_after", "sound_reply", "sound_beat", "pace_turn", "turn_return", "word_reaction")


def _recognize(words, cue, hint, reply):
    """A writer hint can disambiguate a greeting but cannot create a feeling."""
    echo = None
    greeting = _RETURN.match(words)
    statement = words[greeting.end():] if greeting else words
    reunion = hint == "reunion" or _MEET.search(cue)
    if _TOGETHER.fullmatch(words) or (greeting and not statement and reunion):
        kind = "reunion"
    elif words in ("ben de seni", "ben de sizi") and reply in _ECHO:
        kind = reply
    elif _LOVE.fullmatch(words):
        kind = "love"
        if re.fullmatch(r"(?:seni|sizi) .*seviyorum", words):
            echo = kind
    elif _ADMIRE.fullmatch(words):
        kind = "admiration"
    elif _MISS.fullmatch(statement):
        kind = "reunion" if reunion or greeting else "longing"
        if statement.startswith(("seni ", "sizi ")) and "gormeyi" not in statement and "duymayi" not in statement:
            echo = kind
    elif isinstance(hint, str) and hint in _IMPLIED and not _AMBIGUOUS.search(words):
        intent, evidence = _IMPLIED[hint]
        if not re.search(rf"\b(?:{intent})\b", cue) or not re.search(rf"\b(?:{evidence})\b", words):
            return
        kind = hint
    else:
        return
    if hint and hint != kind:
        return
    return kind, echo


def _contacts(actor, role):
    names = {name_key(n) for n in (role["name"], *role.get("aliases", []))}
    style = radio_habits.clean(actor.get("speech"))
    return [a for a in style.get("address", ()) if name_key(a["name"]) in names]


def _target(line, cast, members, *, encounter=False):
    # A name exclaimed at the beginning counts as an explicit vocative too.
    text = re.sub(r"[!?.]\s+" if encounter else r"!\s+", ", ", line["text"].strip())
    target = radio_address.listener(dict(line, text=text), cast, members)
    role = cast.get(target) or {}
    if not role.get("name"):
        return None, ""
    names = {name_key(n) for n in (role["name"], *role.get("aliases", []))}
    # A term of address cannot establish a family tie or identify a third
    # person. Only strip it when this book already records that relationship.
    if len(members) == 2:
        for contact in _contacts(cast[line["speaker"]], role):
            names.update(_VOCATIVES.get(contact.get("relation"), ()))
    parts = text.strip(" .!").split(",")
    if len(parts) > 1:
        for index in (0, -1):
            if radio_address._TITLE.sub("", name_key(parts[index])) in names:
                parts.pop(index)
                break
    return target, plain(" ".join(parts))


_YEARS = (r"(?:(?:tam |neredeyse )?(?:(?:on|yirmi|otuz|kirk|elli) )?(?:bir|iki|uc|dort|bes|alti|yedi|sekiz|"
          r"dokuz|on|yirmi|otuz|kirk|elli|altmis|\d{1,2}) (?:yil|sene)|bunca (?:yil|sene|zaman)|"
          r"yillar|seneler|uzun (?:yillar|zaman))")
_ELAPSED = re.compile(rf"{_YEARS} (?:sonra|oldu|olmus|gecmis|gecmis aradan)|"
                      rf"aradan {_YEARS} gecmis|(?:seni |sizi )?(?:yillardir|senelerdir) gormedim")
_FACE = re.compile(rf"(?:{_YEARS} sonra )?(?:(?:gercekten |bu )?(?:sen misin|siz misiniz|sen ha|sen burada|"
                   r"siz burada)|gozlerime inanamiyorum|yeniden karsimdasin|sonunda dondun)")
_GRIEVANCE = re.compile(r"(?:bunca (?:yil|zaman) |yillardir |senelerdir )?(?:bana |beni )?"
                        r"(?:(?:neden |niye )?(?:hic |bir kez bile |bir kere bile |bir defa bile )?"
                        r"(?:aramadin|yazmadin|haber vermedin|donmedin)(?:iz)?|"
                        r"(?:bir kez |bir kere |bir defa )(?:olsun )?(?:arayabilirdin|yazabilirdin)(?:iz)?|"
                        r"(?:bir mektup|bir satir|tek satir|iki satir) (?:bile )?yazmadin(?:iz)?)|"
                        r"(?:sana |size )?hala (?:sana |size )?kirginim|beni (?:orada )?birakip gittin(?:iz)?")
_REUNION_FEELINGS = {"recognition": (None, "surprise", "joy"), "elapsed": (None, "surprise", "sorrow"),
                      "missed": _EMOTIONS["longing"], "grievance": (None, "sorrow"), "mixed": (None, "sorrow")}


class _Turn(NamedTuple):
    pair: tuple[str, str]
    words: str
    face: bool
    years: bool
    cue: str


def _encounter_turn(script, line, members, cue):
    cast = script["cast"]
    actor = line.get("speaker")
    text = line["text"]
    if (radio_address._REPORT.search(plain(text)) or line.get("emotion") not in (None, "joy", "sorrow", "surprise")
            or line.get("affection_hint") not in (None, "reunion", "longing")):
        return
    target, words = _target(line, cast, members, encounter=True)
    if not target or cast[target]["name"] == cast[actor]["name"]:
        return
    named = radio_address.named_roles([text.strip(" .!?")], cast) == {target}
    tagged = line.get("affection_hint") == "reunion" and cue == plain(RECOGNITION_NOTE)
    greeting = words in ("hos geldin", "hos geldiniz") and tagged
    called = (re.fullmatch(rf"{_YEARS} sonra", words)
              and radio_address.named_roles(re.split(r"[,.!?]", text), cast) == {target})
    face = bool((_FACE.fullmatch(words) or named or greeting or called)
                and line.get("emotion") in _REUNION_FEELINGS["recognition"]
                and line.get("affection_hint") != "longing")
    years = bool(_ELAPSED.fullmatch(words) or (face and re.match(rf"{_YEARS} sonra ", words)) or tagged)
    return _Turn((actor, target), words, face, years, cue)


def _encounters(script, lines, turns):
    """A recognition and a long absence must coincide or be exchanged by the same pair."""
    seen = set()
    for start, first in enumerate(turns):
        if not first or not first.face or first.pair in seen:
            continue
        actor, target = first.pair
        reply = turns[start+1] if start+1 < len(turns) else None
        if not first.years and not (reply and reply.pair == (target, actor) and _ELAPSED.fullmatch(reply.words)):
            continue
        pairs = {first.pair, (target, actor)}
        seen.update(pairs)
        played = set()
        for i in range(start, min(start+ENCOUNTER_LIMIT, len(lines))):
            current = turns[i]
            if not current or current.pair not in pairs:
                break
            (who, to), words, face, years, cue = current
            line = lines[i]
            note = line.get("affection") or {}
            left, _, right = words.partition(" ama ")
            if i == start or (i == start+1 and face and who == target):
                moment = "recognition"
            elif i == start+1 and years and _ELAPSED.fullmatch(words):
                moment = "elapsed"
            elif _MISS.fullmatch(left) and _GRIEVANCE.fullmatch(right) and "?" not in line["text"]:
                moment = "mixed"
            elif _GRIEVANCE.fullmatch(words) and (
                    cue == plain(GRIEVANCE_NOTE) or re.search(r"\b(?:bile|olsun|hala|hic|birakip)\b", words)):
                moment = "grievance"
            elif note.get("kind") == "longing" and note["name"] == script["cast"][to]["name"]:
                moment = "missed"
            else:
                continue
            kind = "longing" if moment == "missed" else "reunion"
            if ((who, moment) in played or line.get("emotion") not in _REUNION_FEELINGS[moment]
                    or line.get("affection_hint") not in (None, kind)):
                continue
            played.add((who, moment))
            role = script["cast"][to]
            forms = {a["form"] for a in _contacts(script["cast"][who], role)}
            reserved = bool(forms & {"resmi", "mesafeli"} or re.search(r"\b(?:siz|sizi|size|sesinizi|sizinle)\b", words))
            line["affection"] = dict(note, kind=kind, name=role["name"], reserved=reserved,
                                     moment=moment, encounter=start+1)
            if moment in ("mixed", "grievance"):
                break


def prepare(script):
    if script.get("affection_style") != STYLE:
        return
    frames = radio_context.frames(script)
    cast = script.get("cast") or {}
    for scene in script["scenes"]:
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        seen = set()
        previous = None
        turns = [None] * len(scene["lines"]) if script.get("reunion_style") == REUNION_STYLE else []
        for i, line in enumerate(scene["lines"]):
            line.pop("affection", None)
            last, previous = previous, None
            actor = line.get("speaker")
            if (next(frames) != "present" or actor not in members or line.get("perspective") != "scene"
                    or not (cast.get(actor) or {}).get("name") or scene.get("space") == "telephone"
                    or line.get("space") == "telephone" or line.get("pause_ms", 0) < 0
                    or any(line.get(k) for k in _BUSY) or any(p in line["text"] for p in ("…", "...", "—", "–"))
                    or radio_address._QUOTED.search(line["text"]) or radio_habits.in_disguise(script, line)
                    or radio_subtext.deceptive(line, script)):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue) or radio_turns.FAST.search(cue):
                continue
            skip = _SKIP.search(cue)
            if turns and (not skip or cue == plain(GRIEVANCE_NOTE)):
                turns[i] = _encounter_turn(script, line, members, cue)
            if skip or "?" in line["text"]:
                continue
            target, words = _target(line, cast, members)
            if not target or cast[target]["name"] == cast[actor]["name"]:
                continue
            reply = last[2] if last and last[:2] == (target, actor) else None
            result = _recognize(words, cue, line.get("affection_hint"), reply)
            if not result:
                continue
            kind, echo = result
            if line.get("emotion") not in _EMOTIONS[kind]:
                continue
            previous = actor, target, echo
            if (actor, target, kind) in seen:
                continue
            seen.add((actor, target, kind))
            forms = {a["form"] for a in _contacts(cast[actor], cast[target])}
            reserved = bool(forms & {"resmi", "mesafeli"}) or bool(re.search(r"\b(?:sizi|size|sizinle)\b", words))
            line["affection"] = {"kind": kind, "name": cast[target]["name"], "reserved": reserved}
            if reply == kind and words in ("ben de seni", "ben de sizi"):
                line["affection"]["answer"] = True
        if turns:
            _encounters(script, scene["lines"], turns)


def reading(script, original, turn, previous, beat, members):
    note = original.get("affection") or {}
    if (script.get("affection_style") != STYLE or note.get("kind") not in READINGS
            or original.get("action_frame") == "reported" or any(original.get(k) for k in _BUSY)
            or any(turn.get(k) for k in ("_response", "_entrance", "_wait", "_handoff", "_interrupted",
                                         "_yield_floor", "_offer_sentence", "_finish_sentence"))
            or radio_habits.in_disguise(script, previous, original)):
        return
    moment = note.get("moment")
    if moment and (script.get("reunion_style") != REUNION_STYLE or moment not in MOMENTS):
        return
    emotions = _REUNION_FEELINGS[moment] if moment else _EMOTIONS[note["kind"]]
    if beat and (beat.get("source") not in ("script", "direction") or beat.get("stage") in ("held", "peak", "release")
                 or beat.get("emotion") not in emotions):
        return
    cast = script.get("cast") or {}
    target, _ = _target(original, cast, members, encounter=bool(moment))
    if not target or cast[target]["name"] != note["name"]:
        return
    choice = entry(note)
    if note.get("answer") and not note["reserved"]:
        return _ECHO.get(note["kind"], choice.cue)
    return choice.reserved if note["reserved"] else choice.cue


def freeze(script, scenes):
    if script.get("affection_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if not turn.get("_affection"):
                line.pop("affection", None)


def mark(script, rows, lines):
    if script.get("affection_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        note = line.get("affection") or {}
        if (note.get("kind") in READINGS and row["mode"] == "scene" and row.get("action_frame") != "reported"
                and line.get("action_frame") != "reported" and row.get("space") != "telephone"
                and isinstance(note.get("name"), str)):
            row["affection"] = dict(note, status="directed")
            # Exclude this expressive take from neutral voice references and
            # retain its inflection through automatic timbre correction.
            row.setdefault("voice_intent", note["kind"])
            row["_keep_air"] = True
