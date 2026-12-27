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


def _target(line, cast, members):
    # A name exclaimed at the beginning counts as an explicit vocative too.
    text = re.sub(r"!\s+", ", ", line["text"].strip())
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
        for line in scene["lines"]:
            line.pop("affection", None)
            last, previous = previous, None
            actor = line.get("speaker")
            if (next(frames) != "present" or actor not in members or line.get("perspective") != "scene"
                    or not (cast.get(actor) or {}).get("name") or scene.get("space") == "telephone"
                    or line.get("space") == "telephone" or line.get("pause_ms", 0) < 0
                    or any(line.get(k) for k in _BUSY) or any(p in line["text"] for p in ("?", "…", "...", "—", "–"))
                    or radio_address._QUOTED.search(line["text"]) or radio_habits.in_disguise(script, line)
                    or radio_subtext.deceptive(line, script)):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if (_SKIP.search(cue) or radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue)
                    or radio_turns.FAST.search(cue)):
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


def reading(script, original, turn, previous, beat, members):
    note = original.get("affection") or {}
    if (script.get("affection_style") != STYLE or note.get("kind") not in READINGS
            or original.get("action_frame") == "reported" or any(original.get(k) for k in _BUSY)
            or any(turn.get(k) for k in ("_response", "_entrance", "_wait", "_handoff", "_interrupted",
                                         "_yield_floor", "_offer_sentence", "_finish_sentence"))
            or radio_habits.in_disguise(script, previous, original)):
        return
    if beat and (beat.get("source") not in ("script", "direction") or beat.get("stage") in ("held", "peak", "release")
                 or beat.get("emotion") not in _EMOTIONS[note["kind"]]):
        return
    cast = script.get("cast") or {}
    target, _ = _target(original, cast, members)
    if not target or cast[target]["name"] != note["name"]:
        return
    entry = READINGS[note["kind"]]
    if note.get("answer") and not note["reserved"]:
        return _ECHO.get(note["kind"], entry.cue)
    return entry.reserved if note["reserved"] else entry.cue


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
