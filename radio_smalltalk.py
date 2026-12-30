"""How a tentative return to ordinary conversation lands after an argument."""
import re
from typing import NamedTuple

from radio_reaction import plain

STYLE = "after-argument-v1"
OFFER = "konuyu degistirip ortami yumusat"
DISTANT = "kisa ve mesafeli cevap ver"
WARM = "yakinliga karsilik ver"
NOTES = {OFFER, DISTANT, WARM}
GUIDE = (
    " Tartışma sonrası aynı iki kişinin gündelik sözlerinde reply_intent=routine kullan. "
    "Yalnız kaynakta biri sıradan bir işle havayı yumuşatmaya çalışırsa ilk teklifinin direction alanına "
    "‘Konuyu değiştirip ortamı yumuşat.’ yaz. Kısa ve soğuk karşılıkta ‘Kısa ve mesafeli cevap ver.’, "
    "gerçekten sıcaklıkla karşılık verirse ‘Yakınlığa karşılık ver.’ yaz. Diğer yanıtlarda niyeti koru. "
    "Nezaketi tek başına yakınlık sayma. Sırf bu geçiş için konu, replik veya barışma ekleme.")


class Reading(NamedTuple):
    label: str
    role: str
    strength: float
    cue: str


READINGS = {
    "offer": Reading("Ortamı yumuşatmayı deniyor", "soothe", .46,
                     "İlk söze biraz çekinerek gir. Sonuna hafif sıcaklık ver, cevabı zorlamadan bekle."),
    "distant": Reading("Mesafesini koruyor", "guarded", .76,
                       "Teklifi duy. Yalnız sorulana karşılık ver, son heceyi net ve mesafeli bırak."),
    "space": Reading("Mesafeyi sezince üstelemiyor", "guarded", .49,
                     "Kısa cevabı duyunca geri çekil. Üstelemeden, işinle ilgilenerek söyle."),
    "careful": Reading("Temkinli devam ediyor", "guarded", .39,
                       "Gündelik söze dön. İlk vurguda temkinin kalsın, fazladan neşe katma."),
    "open": Reading("Karşılık veriyor", "soothe", .31,
                    "Başta mesafeni biraz koru. Onu da işin içine alırken son vurgun hafifçe ısınsın."),
    "meet": Reading("Karşılıklı rahatlıyorlar", "soothe", .16,
                    "Sıcak karşılığı duyunca gerilimi biraz bırak. Kendi ritminde, abartmadan karşılık ver."),
}
_REFUSAL = re.compile(r"(?:hayir |yok )?(?:istemem|istemiyorum|gerek yok|simdi degil|kalsin)")
_CLOSED = re.compile(r"\b(?:istem\w*|hayir|yok|degil|olmaz|yalniz|birak|sakin|vazgec\w*|"
                     r"oturma\w*|gelme\w*|icme\w*|olma\w*|git|kirgin\w*|kizgin\w*)\b")
_INVITE = re.compile(r"(?:olur |gel )?(?:sen de otur|siz de oturun)(?: (?:birlikte|beraber) (?:icelim|yiyelim))?")
_THANKS = re.compile(r"(?:(?:olur|peki|evet|cok) )*(?:sag ol(?:un)?|tesekkurler|tesekkur ederim|zahmet olmasin)")


def _reply(previous, line, cue):
    from radio_lingering import _ANSWER

    words = plain(line["text"])
    if _REFUSAL.fullmatch(words):
        return "distant"
    if _CLOSED.search(words):
        return
    if cue == DISTANT:
        return "distant" if len(words.split()) <= 5 else None
    if previous == "distant":
        # The person who made the offer can't supply the missing warmth on the other's behalf.
        return "space"
    if (_INVITE.fullmatch(words) or (cue == WARM and len(words.split()) >= 3
                                     and not (_ANSWER.fullmatch(words) or _THANKS.fullmatch(words)))):
        return "meet" if previous == "open" else "open"
    return "careful"


def _plan(script, scene, lines, beats, members):
    """Only refine an existing two-person argument. Stop at a cut or a new intention."""
    import radio_emotion
    import radio_hurt
    import radio_lingering
    import radio_tension
    import radio_turns

    origin = start = previous = pair = None
    for i, (line, beat) in enumerate(zip(lines, beats, strict=True)):
        partner = radio_hurt.direct_pair(script, scene, line, members, line.get("action_frame"))
        space = line.get("space") or scene.get("space")
        if (not partner or space == "none" or line.get("pause_ms", 0) < 0 or radio_emotion._time_cut(line)):
            origin = None
            continue
        if radio_tension._outburst(beat, line):
            origin, pair, start, previous = i, partner, None, None
            continue
        if origin is None:
            continue
        before = lines[i-1]
        if (partner != pair[::-1] or space != (before.get("space") or scene.get("space"))
                or radio_turns.protected(before, line) or line.get("projection")
                or (line.get("hurt") or {}).get("phase") in ("accepted", "declined", "ease")):
            origin = None
            continue
        pair = partner
        if i == origin+1 or (start is None and line.get("checked_anger")):
            continue
        if not beat or beat.get("source") != "exchange" or beat.get("phase") != "carry":
            origin = None
            continue
        cue = plain(radio_emotion._parts(line, script)[1])
        if start is None and cue != OFFER:
            continue
        if (not radio_lingering._routine(line, start is not None, script)
                or radio_tension._BLOCK.search(cue) or line.get("private_exchange")
                or radio_tension._statement(line) in radio_tension._FORGIVE):
            origin = None
            continue
        if start is None:
            if _CLOSED.search(plain(line["text"])):
                origin = None
                continue
            start, kind = i, "offer"
        else:
            kind = _reply(previous, line, cue)
        if not kind:
            origin = None
            continue
        yield i, dict(kind=kind, start=start, origin=beat["origin"], partner=pair[1])
        previous = kind
        if kind == "meet":
            origin = None


def direct(script, scene, originals, turns, beats, members):
    if script.get("smalltalk_style") != STYLE or not beats:
        return
    import radio_delivery
    import radio_lingering

    for i, note in _plan(script, scene, originals, beats, members):
        line, turn = originals[i], turns[i]
        if ((script.get("smalltalk_locked") and line.get("smalltalk") != note)
                or (i > note["start"] and not turns[i-1].get("_smalltalk"))
                or any(turn.get(k) for k in radio_lingering._OTHER_READING + (
                    "_response", "_checked_anger", "_lingering", "_outburst_reply", "_breathing", "_trust_form"))
                or turn.get("_reply_shape") not in (None, "time_answer", "place_answer", "choice_answer")):
            continue
        direction = radio_delivery.everyday(line, script, READINGS[note["kind"]].cue, serious=True)
        if direction:
            turn.pop("_reply_shape", None)
            turn.pop("smalltalk", None)
            turn.update(direction=direction, _smalltalk=note, _expressive=True)


def freeze(script, scenes):
    if script.get("smalltalk_style") != STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recorded["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("smalltalk", None)
            if turn.get("_smalltalk"):
                line["smalltalk"] = dict(turn["_smalltalk"])
    script["smalltalk_locked"] = True


def mark(script, rows):
    """Recheck the frozen performance against the aligned actors before mixing."""
    if script.get("smalltalk_style") != STYLE or not script.get("smalltalk_locked"):
        return
    import radio_context

    offset = 0
    for scene in script["scenes"]:
        group = rows[offset:offset+len(scene["lines"])]
        offset += len(group)
        if not any(t.get("smalltalk") for t in scene["lines"]):
            continue
        frames = radio_context.frames({"scenes": [scene]})
        lines = [dict(t, action_frame=f) for t, f in zip(scene["lines"], frames, strict=True)]
        members = {t["speaker"] for t in lines if t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
        beats = [row.get("acting") for row in group]
        for i, note in _plan(script, scene, lines, beats, members):
            row = group[i]
            start = note["origin"] - group[0]["line"]
            if (start < 0 or lines[i].get("smalltalk") != note
                    or (i > note["start"] and not (beats[i-1] or {}).get("smalltalk"))
                    or any(r.get("mode") != "scene" or r.get("name") != lines[j]["character"]
                           or r.get("action_frame") == "reported" or r.get("reply_alignment") == "uncertain"
                           or r.get("space") != row.get("space") or r.get("scene") != row.get("scene")
                           or any(r.get(k) for k in ("_overlap", "_intentional", "_projected"))
                           for j, r in enumerate(group[start:i+1], start))):
                continue
            reading = READINGS[note["kind"]]
            beats[i].update(smalltalk=note["kind"], role=reading.role, strength=reading.strength,
                            description=reading.label, direction=reading.cue, from_line=group[i-1]["line"])
