"""Follow repeated pressure and reassurance within one audible conversation."""
import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_habits
import radio_impulse
import radio_tension
import radio_turns
from radio_reaction import plain

STYLE = "partner-influence-v1"


class Reading(NamedTuple):
    role: str
    label: str
    cue: str
    strength: float


# Strength controls only the existing, small phrase contour. The actor plays
# the intention. Raising the level of the whole recording would change identity.
READINGS = {
    "defend": Reading("defend", "İtiraz sertleşiyor",
                      "Üsteledikçe ilk vurgun sertleşsin. Sesini yükseltmeden açıklamanı net bitir.", .54),
    "stand": Reading("defend", "Karşısında geri adım atmıyor",
                     "Bu kez geri çekilme. Sesini yükseltmeden son sözüne daha çok ağırlık ver.", .84),
    "flinch": Reading("flinch", "Baskıyla çekiniyor",
                      "Üstelediğini duyunca biraz çekin. İlk heceyi açık söyle, sonra kendini toparla.", .44),
    "brace": Reading("flinch", "Çekinse de sözünü tamamlıyor",
                     "Söze girmek biraz daha zor gelsin. Sesini kısmadan düşünceni tamamla.", .65),
    "soothe": Reading("soothe", "Gerilimi düşürmeye çalışıyor",
                      "Onun sertliğine kapılma. İlk sözü sıcak, devamını kararlı söyle.", .46),
    "anchor": Reading("soothe", "Sakinliğini koruyor",
                      "Yeniden üstelese de sakin kal. Bu kez son vurgun daha güven versin.", .62),
    "guarded": Reading("guarded", "Daha temkinli cevap veriyor",
                       "Üstelediğini duy. İlk sözde gerilimin sezilsin, sonra ölçülü konuş.", .43),
    "firm": Reading("guarded", "Ölçülü bir kararlılıkla cevap veriyor",
                    "Gerilimi içinde tut. Cümlenin sonunu biraz daha kararlı bitir.", .64),
    "ease": Reading("anger", "Yatıştırıcı söze kulak veriyor",
                    "İlk sözde önceki sertliğin kalsın. Onu dinledikçe cümlenin sonuna doğru yumuşa.", .50),
    "recover": Reading("guarded", "Kendi ritmine dönüyor",
                       "Başta hafif bir gerginlik kalsın. Konuşurken kendi rahat ritmine dön.", .26),
}
_STEPS = {"defend": "stand", "flinch": "brace", "soothe": "anchor", "guarded": "firm"}
_CALM = re.compile(r"\b(?:yatistir|yatistirarak|sakinlestir|gerilimi dusur|teselli et|guven ver)\b")
_SUPPORT = re.compile(r"^(?:lutfen )?(?:ben )?(?:(?:seni|sizi) (?:dinliyorum|(?:(?:cok )?iyi )?anliyorum)|"
                      r"(?:senin |sizin )?yanin(?:iz)?dayim|(?:sana|size) guveniyorum|"
                      r"(?:bunu )?birlikte (?:cozeriz|halledelim|hallederiz)|"
                      r"sakin ol(?:un)?|bir soluk al(?:in)?|anlatabilirsin(?:iz)?)\b")
_DEFEND = re.compile(r"^(?:hayir )?(?:ben yapmadim|benim sucum degil|bana haksizlik ediyor\w*|"
                     r"haksizsin\w*|bunu kabul etmiyorum|beni suclama)\b")
_CONTRARY = re.compile(r"\b(?:alay\w*|saka\w*|ironi\w*|taklit\w*|sanki|oynar gibi|soguk\w*|"
                       r"tepkisiz\w*|duygusuz\w*|tepki verme|belli etme|yatistirma\w*|"
                       r"yumusama\w*|sesini degistir\w*|fisild\w*|tek nefeste|bagirma|"
                       r"kendini savunma|itiraz etme|cekinme|sakinlestirme\w*)\b")
_REBUFF = re.compile(r"^(?:hayir|sus|kes|yeter|cekil|istemiyorum|umurumda degil|beni dinle)\b|"
                     r"\b(?:inanmiyorum|inanmayacagim|guvenmiyorum|guvenmeyecegim|sakin olamam|"
                     r"sakin ol(?:un)? deme\w*|sakinlesmeyecegim|beni (?:rahat|yalniz) birak\w*|"
                     r"yalan soyluyor\w*|sacmal\w*|sanma(?:yin)?|beni yatistirma\w*)\b")
_BUSY = ("emotion_arc", "emotion_hold", "subtext", "undertone", "trust_change", "trust",
         "hurt", "affection", "projection", "physical_beat", "physical_state", "perception",
         "sound_reply", "sound_beat", "pace_turn", "turn_return", "hesitation_after", "knowledge",
         "insight", "focus_word", "word_focus", "rethink")


def _available(line, frame, cue, beat):
    text = line["text"].strip()
    statement = radio_tension._statement(line)
    return (line.get("speaker") not in (None, "N") and line.get("perspective", "scene") == "scene"
            and frame == "present" and line.get("space") not in ("none", "telephone")
            and line.get("listening") in (None, "take_in")
            and line.get("emotion") not in ("neutral", "relief") and line.get("pause_ms", 0) >= 0
            and not (beat.get("unresolved") or beat.get("stage") in ("held", "release")
                     or beat.get("phase") in ("apology", "accepted", "rejected", "heard_apology"))
            and not any(line.get(k) for k in _BUSY)
            and not (radio_emotion._time_cut(line) or radio_emotion.MASK.search(cue)
                     or radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue) or _CONTRARY.search(cue)
                     or radio_address._QUOTED.search(text) or radio_impulse._REPORTED.search(plain(text))
                     or text.endswith(("…", "...", "—", "–")))
            and not radio_tension._APOLOGY.fullmatch(statement)
            and statement not in radio_tension._ACCEPT | radio_tension._REJECT | radio_tension._FORGIVE)


def _response(script, line, cue, supportive):
    text = plain(line["text"])
    if supportive:
        return "soothe"
    if _DEFEND.search(text) or re.search(r"\b(?:kendini savun|sucu reddet|itiraz et|hakkini savun)\b", cue):
        return "defend"
    if re.search(r"\b(?:cekinerek|sinerek|urker\w*|irkil\w*)\b", cue):
        return "flinch"
    role = (script.get("cast") or {}).get(line["speaker"]) or {}
    habits = radio_habits.clean(role.get("speech"))
    return radio_habits.CONFLICT.get(habits.get("conflict"), "guarded")


def choices(script, scene, beats):
    """Keep the first reaction. Only a repeated, directed outburst builds pressure."""
    if script.get("influence_style") != STYLE or scene.get("space") in ("telephone", "none"):
        return {}
    lines = scene["lines"]
    members = {t.get("speaker") for t in lines if t.get("speaker") not in (None, "N")
               and t.get("perspective", "scene") == "scene"}
    frames = radio_context.frames({"scenes": [scene]})
    cast, result = script.get("cast") or {}, {}
    previous = angry = calming = None
    count = origin = last_anger = 0
    for i, (line, beat, frame) in enumerate(zip(lines, beats, frames, strict=True)):
        beat = beat or {}
        actor = line["speaker"]
        cue = plain(radio_emotion._parts(line, script)[1])
        partner = radio_address.listener(line, cast, members)
        if (not partner or not _available(line, frame, cue, beat)
                or radio_habits.in_disguise(script, line)):
            previous = angry = calming = None
            continue
        if (previous != (partner, actor) or radio_turns.protected(lines[i-1], line)
                or (line.get("character") and lines[i-1].get("character") == line["character"])):
            angry = calming = None
        previous = actor, partner
        if (beat.get("emotion") == "anger" and beat.get("source") in ("script", "direction")
                and beat.get("stage") in ("begin", "rise", "carry", "peak")):
            # The anger must concern this listener. A complaint about someone
            # else cannot make them defend themselves.
            if (i+1 == len(lines) or lines[i+1].get("speaker") != partner
                    or not radio_impulse.addressed(line, lines[i+1], script, len(members) == 2)):
                angry = calming = None
                continue
            if angry != actor or calming is not None or i-last_anger != 2:
                count, origin = 0, i
            angry, last_anger, calming = actor, i, None
            count += 1
            continue
        if not angry:
            continue
        if (line.get("emotion") or beat.get("source") not in (None, "memory", "exchange")
                or beat.get("emotional_memory") and beat.get("emotion") != "anger"
                or radio_turns.FAST.search(cue)):
            angry = calming = None
            continue
        text = plain(line["text"])
        supportive = bool(_CALM.search(cue))
        if supportive and (not _SUPPORT.search(text) or "?" in line["text"] or _REBUFF.search(text)
                           or re.search(r"\b(?:ama|fakat|yalniz|ancak|sakin olma|yalan)\b", text)):
            # A contested or ambiguous reassurance must not trigger either response.
            angry = calming = None
            continue
        if actor != angry:
            if calming is not None:
                if _DEFEND.search(text) or _REBUFF.search(text):
                    angry = calming = None
                continue
            if supportive:
                calming = i
            if i-last_anger == 1 and count in (2, 3):
                role = _response(script, line, cue, supportive)
                result[i] = (role if count == 2 else _STEPS[role], origin, last_anger)
        elif calming is not None and i-calming in (1, 3):
            if (_REBUFF.search(text) or _DEFEND.search(text) or "!" in line["text"]
                    or re.search(r"\b(?:itiraz|sert\w*|reddet\w*|ofke\w*|kizgin\w*)\b", cue)):
                angry = calming = None
                continue
            result[i] = ("ease" if i-calming == 1 else "recover", origin, calming)
            if i-calming == 3:
                angry = calming = None
        else:
            angry = calming = None
    return result


def freeze(script, scenes):
    """Persist only a cue that really fitted alongside the actor's own directions."""
    if script.get("influence_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("influence", None)
            if turn.get("_influence"):
                line["influence"] = turn["_influence"]


def mark(script, rows):
    """Recheck both partners before using a saved direction in the mix."""
    if script.get("influence_style") != STYLE:
        return
    offset = 0
    for scene in script["scenes"]:
        group = rows[offset:offset+len(scene["lines"])]
        beats = [row.get("acting") for row in group]
        for i, (key, origin, heard) in choices(script, scene, beats).items():
            row = group[i]
            if (scene["lines"][i].get("influence") != key
                    or any(r.get("_overlap") or r.get("mode") != "scene"
                           or r.get("action_frame") == "reported" for r in group[origin:i+1])):
                continue
            reading = READINGS[key]
            row["acting"] = dict(emotion="tension", source="exchange", stage="carry", phase="influence",
                                 influence=key, strength=reading.strength, role=reading.role,
                                 description=reading.label, direction=reading.cue, replies=1,
                                 origin=group[origin]["line"], from_line=group[heard]["line"])
        offset += len(group)
