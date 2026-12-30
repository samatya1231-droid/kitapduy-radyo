"""The person who confessed can break a silence or respond to a short first reaction."""

import re

from radio_reaction import plain
from radio_wordmarks import words

STYLE = "speaker-after-confession-v1"
SILENCE = {"yanit gelmeyince acikla": "explain", "yanit gelmeyince pismanligini sezdir": "regret",
           "yanit gelmeyince yokla": "probe"}
REPLY = "karsilik alinca acikla"
NOTES = {*SILENCE, REPLY}
ADMISSIONS = {"itiraf et", "agir bir gercegi itiraf et"}
FRESH = "new_to_listener"
INLINE = {"silent_explain", "silent_regret", "silent_probe"}
RETURN = {"resume_explain", "resume_regret", "resume_probe"}
ANSWER = {"after_disbelief", "after_hurt", "after_empathy"}
KINDS = INLINE | RETURN | ANSWER

GUIDE = (
    " Kaynakta itiraftan sonra karşısındaki susuyor ve itiraf eden yeniden konuşuyorsa, "
    "iki cümleyi tek replikte tut. İlk cümle itiraf, ikincisi devamı olsun. İtirafa knowledge.event=reveal ver. "
    "İtiraf yönergesinin sonuna duruma göre ‘Yanıt gelmeyince açıkla.’, "
    "‘Yanıt gelmeyince yokla.’ veya yalnız açık pişmanlıkta ‘Yanıt gelmeyince pişmanlığını sezdir.’ ekle. "
    "Dinleyen kısa bir karşılık vermişse susmuş sayma. İtirafçı hemen aynı konuyu açıklıyorsa "
    "kendi sonraki repliğine ‘Karşılık alınca açıkla.’ yaz. Sessizlik, gerekçe, özür veya pişmanlık uydurma."
)
_PROBE = re.compile(r"(?:(?:bana )?bir sey (?:soyle|desene|soylesene|soylemeyecek misin)|"
                    r"(?:neden|niye) (?:sustun|susuyorsun|bir sey soylemiyorsun|konusmuyorsun)|"
                    r"(?:beni )?duydun mu|hicbir sey demeyecek misin)")
_REGRET = re.compile(r"\b(?:pismanim|keske|yanlis yaptim|hata ettim|hataydi|yapmamaliydim|"
                     r"\w+(?:memeliydim|mamaliydim)|geri alabilsem|hakkim yoktu)\b")
_AVOID = re.compile(r"\b(?:pisman degilim|pisman olmadim|yine olsa yine|saka\w*|vazgectim|"
                    r"bos ver|neyse|birak simdi|konuyu degistir|ozur dilerim|affet|senin sucun)\b")
_SENTENCES = re.compile(r"([^.!?…]+)[.!]\s+([^.!?…]+)[.!?]?")
_UNANSWERED = re.compile(r"(?:neden|niye) (?:sustun|susuyorsun|bir sey soylemiyorsun|konusmuyorsun)")


def admission_note(cue):
    """The suffix is a stage direction, never evidence by itself."""
    for suffix in SILENCE:
        if cue.endswith(" "+suffix):
            return cue[:-len(suffix)-1]
    return cue


def split_statement(text, cue):
    """With no stage note, only a direct reference to the listener falling silent qualifies."""
    base = admission_note(cue)
    halves = _SENTENCES.fullmatch(text.strip())
    if base not in ADMISSIONS or not halves or len(words(halves[1]).split()) < 2:
        return
    kind = SILENCE.get(cue.removeprefix(base).strip())
    if not kind and _UNANSWERED.fullmatch(plain(halves[2])):
        kind = "probe"
    if kind and suitable(kind, halves[2], text):
        return halves[1], "silent_"+kind


def decisions(script, scene):
    """Resolve within a scene. The returned offsets are relative to the affected line."""
    import radio_address
    import radio_context
    import radio_emotion
    import radio_habits
    import radio_subtext

    cast, lines = script.get("cast") or {}, scene["lines"]
    if scene.get("space") in ("none", "telephone"):
        return {}
    if not any((t.get("insight") or {}).get(FRESH) for t in lines):
        return {}
    frames = list(radio_context.frames({"scenes": [scene]}))
    members = {t["speaker"] for t, frame in zip(lines, frames, strict=True)
               if t.get("speaker") in cast and t.get("perspective", "scene") == "scene" and frame == "present"}

    def live(i):
        t = lines[i]
        return (t["speaker"] in members and t.get("perspective", "scene") == "scene"
                and frames[i] == "present" and t.get("space") != "telephone" and t.get("pause_ms", 0) >= 0
                and not radio_emotion._time_cut(t) and not radio_address._QUOTED.search(t["text"])
                and not radio_address._REPORT.search(plain(t["text"])) and t.get("ambient_state") in (None, "normal")
                and not radio_habits.in_disguise(script, t) and not radio_subtext.deceptive(t, script)
                and not any(t.get(k) for k in ("undertone", "subtext", "trust", "trust_change", "projection",
                                               "physical_beat", "sound_reply", "private_exchange", "listening"))
                and all(t.get(k, "none") == "none" for k in ("before", "during", "after", "music_cue")))

    def cue(i):
        return plain(radio_emotion._parts(lines[i], script)[1])

    def addressed(i, speaker, listener):
        return (lines[i]["speaker"] == speaker and live(i)
                and radio_address.listener(lines[i], cast, members) == listener)

    result = {}
    for i, source in enumerate(lines):
        mark = source.get("insight") or {}
        if (not mark.get(FRESH) or mark.get("kind") != "tell" or not mark.get("listener")
                or not live(i) or source.get("emotion") in ("neutral", "anger", "urgency")):
            continue
        speaker = source["speaker"]
        target = radio_address.listener(source, cast, members)
        note = cue(i)
        if not target or cast[target]["name"] != mark["listener"] or admission_note(note) not in ADMISSIONS:
            continue
        if statement := split_statement(source["text"], note):
            first, kind = statement
            result[i] = len(words(first).split()), 0, kind, mark["listener"]
        elif note not in ADMISSIONS:
            continue
        elif (i+1 < len(lines) and cue(i+1) in SILENCE and source.get("pause_ms", 0) >= 500
              and addressed(i+1, speaker, target)):
            continuation = lines[i+1]
            kind = "resume_"+SILENCE[cue(i+1)]
            if continues(source, continuation, kind):
                result[i+1] = 0, 1, kind, mark["listener"]
        if (i+2 < len(lines) and cue(i+2) == REPLY and addressed(i+1, target, speaker)
                and addressed(i+2, speaker, target)):
            heard = lines[i+1]
            pace = heard.get("pace_turn") or {}
            if (not pace.get("grave") or pace.get("kind") != "admission"
                    or pace.get("reaction") not in ("disbelief", "hurt", "empathy")
                    or (heard.get("insight") or {}).get("topic") != mark["topic"]
                    or len(words(heard["text"]).split()) > 6 or heard.get("pause_ms", 0) > 600):
                continue
            kind = "after_"+pace["reaction"]
            if continues(source, lines[i+2], kind):
                result[i+2] = 0, 2, kind, mark["listener"]
    return result


def continues(source, line, kind):
    return (not line.get("knowledge") and not line.get("insight") and line.get("space") == source.get("space")
            and suitable(kind, line["text"], line["text"]))


def suitable(kind, body, text):
    phrase = plain(body)
    if (_AVOID.search(phrase) or len(phrase.split()) < 2 or text.rstrip().endswith(("…", "...", "—"))):
        return False
    if kind.endswith("probe"):
        return bool(_PROBE.fullmatch(phrase))
    if "?" in text or _PROBE.fullmatch(phrase):
        return False
    return not kind.endswith("regret") or bool(_REGRET.search(phrase))
