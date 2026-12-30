"""Track what each named character has learned, in spoken order."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_confessor
import radio_emotion
import radio_habits
import radio_rethink
import radio_subtext
import radio_turns
from radio_profiles import DISCLOSURE_STYLE, KNOWLEDGE_EVENTS, PRIVACY_STYLE, name_key
from radio_reaction import plain

STYLE = "knowledge-v1"
INTAKE_STYLE = "surprised-reply-v1"
RECEPTION_STYLE = "confession-reply-v1"
CONCEAL_STYLE = radio_subtext.CONCEAL_STYLE
LIMIT = 24


class Reading(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    edges_db: tuple[float, float]


# Only these fixed directions reach the actors. Never read out the topic or the solution.
READINGS = {
    "curious": Reading("Merak ediyor", "Soruyu içten bir merakla sor. Cevabı bekle.", -40, (-.2, .65)),
    "theory": Reading("Şüpheleniyor", "İhtimali tart. Son sözü açık bırak.", 55, (.15, -.45)),
    "aware": Reading("Zaten biliyor", "Bildiğin ayrıntıyı sakin bir kesinlikle söyle.", -25, (.3, -.2)),
    "verify": Reading("Bildiğini sınıyor", "Cevabı biliyorsun. Sorarken tepkisini yokla.", 35, (.4, -.25)),
    "tell": Reading("Açıklıyor", "Ayrıntıyı net söyle. Karşındakine alan bırak.", 0, (-.15, .55)),
    "discover": Reading("İlk kez öğreniyor", "Bir an dur. İlk şaşkınlıktan sonra toparlan.", 155, (-.8, .4)),
    "weigh": Reading("Şüphesini değerlendiriyor", "Duyduğunu tahmininle tart. Son sözü netleştir.", 95, (-.45, .5)),
    "recognize": Reading("Bilgiyi hatırlıyor", "Tanıdık ayrıntıyı hemen kavra. Rahatça sürdür.", -55, (.35, -.35)),
}

_UNCERTAIN = re.compile(
    r"\b(?:belki|galiba|sanirim|herhalde|olabilir|olsa gerek|ihtimal\w*|suphe\w*|"
    r"eger|farz et|varsay\w*|diyelim|duydum|deniyor|rivayet\w*|soylenti\w*|kimse|biri|birisi|"
    r"bilmiyorum|bilmem|emin degilim|anlamadim|ogrenemedim|yaniliyorsam|"
    r"\w+(?:mis|mus|saydi|seydi|irsa|irse)|mi|mu)\b")
_PRETEND = re.compile(r"\b(?:saka\w*|alay\w*|ironi\w*|rol yap\w*|blof\w*|yalan soyle\w*|"
                      r"taklit\w*|gibi yap\w*|kandir\w*|yanilt\w*)\b")
_WITHHELD = re.compile(r"\b(?:soyleyemem|soylemem|soylemeyecegim|anlatamam|anlatmayacagim|"
                       r"aciklayamam|aciklamayacagim|aramizda kalsin demisti|sir olarak kalacak|"
                       r"sakla\w*|gizle\w*|belli etme|aciga vurma|agzindan kacirma)\b")
_REACTION = re.compile(r"^(?:demek|simdi anladim|anliyorum|anladim|o halde|oyle mi|nasil yani|"
                       r"inanamiyorum|hic aklima gelmezdi|zaten biliyordum|biliyordum|tahmin etmistim)\b")
_ALREADY = re.compile(r"\b(?:(?:zaten |bunu )?biliyordum|sasirmadim|bunu biliyorum|yeni degil)\b")
_NEW_TO_ME = re.compile(r"^(?:(?:ben )?bunu (?:hic )?bilmiyordum|(?:bunu )?ilk kez duyuyorum)$")
_QUESTION = re.compile(r"([\wçğıöşü]+(?: [\wçğıöşü]+){0,2}) kim (yazdı|açtı|aldı|gönderdi|buldu|getirdi)\?")
_DENIAL = re.compile(
    r"(?:(?:ben de |ben |hic |inan )?(?:bilmiyorum|bilmem|hatirlamiyorum|gormedim|duymadim|"
    r"haberim yok|(?:hicbir )?fikrim yok|ilk kez duyuyorum)|bu konuda (?:bir sey )?bilmiyorum)")
_REVERSAL = re.compile(r"\b(?:aslinda|saka\w*|biliyorum|hatirladim|soyleyecegim|itiraf\w*|yalan\w*)\b")


def _conceals(script, scene, question, answer, prior, members, states):
    """Only a directed denial of an already known fact. Never infer intent from ignorance."""
    if answer.get("_possible_denial") and answer.get("speaker") in script["cast"]:
        answer = dict(answer, action_frame="present", undertone="deception")
        members = members | {answer["speaker"]}
    if (prior["kind"] != "curious" or prior.get("private")
            or answer.get("undertone") != "deception" or answer.get("subtext") != "deception"
            or answer.get("emotion") or answer.get("trust") or scene.get("space") == "telephone"
            or radio_habits.in_disguise(script, question, answer)
            or any(t.get("speaker") not in members or t.get("perspective", "scene") != "scene"
                   or t["action_frame"] != "present" or t.get("space") == "telephone"
                   or t.get("pause_ms", 0) < 0 or radio_address._QUOTED.search(t["text"])
                   or radio_address._REPORT.search(plain(t["text"])) for t in (question, answer))
            or any(answer.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))):
        return False
    cast = script["cast"]
    speaker, asker = answer["speaker"], question["speaker"]
    if (states.get((cast[speaker]["name"], prior["topic"])) != "known"
            or radio_address.listener(question, cast, members) != speaker
            or radio_address.listener(answer, cast, members) != asker):
        return False
    marker = answer.get("knowledge")
    if marker and (not isinstance(marker, dict) or marker.get("event") != "know"
                   or _topic(marker.get("topic")) != prior["topic"]):
        return False
    text = answer["text"].strip()
    if re.search(r"[?!…—–]|\.{2,}", text) or _REVERSAL.search(plain(text)):
        return False
    return bool(_DENIAL.fullmatch(plain(re.split(r"[.,;]\s+", text, 1)[0])))


def _topic(value):
    if not isinstance(value, str) or len(value) > 48:
        return ""
    key = name_key(value)
    return key if re.fullmatch(r"[^\W_]+(?:[ '’\-][^\W_]+){0,5}", key) else ""


def opening(roster, episode):
    previous = (roster or {}).get("previous") or {}
    if episode <= 1 or previous.get("episode") != episode - 1:
        return []
    names = {a["name"] for a in roster.get("actors", [])}
    return _export(_states(previous.get("knowledge"), names))


def _states(entries, names=None):
    result = {}
    for item in entries[-LIMIT:] if isinstance(entries, list) else []:
        if not isinstance(item, dict):
            continue
        actor, topic, state = item.get("name"), _topic(item.get("topic")), item.get("state")
        if (isinstance(actor, str) and actor and (names is None or actor in names)
                and topic and state in ("asked", "suspects", "known")):
            result[actor, topic] = state
    return result


def _export(states):
    return [{"name": actor, "topic": topic, "state": state}
            for (actor, topic), state in list(states.items())[-LIMIT:]]


def _event(line, previous):
    """A narrow fallback for scripts without annotations. Never look ahead for an answer."""
    text = line["text"].strip()
    marker = line.get("knowledge")
    if isinstance(marker, dict) and marker.get("event") in KNOWLEDGE_EVENTS and _topic(marker.get("topic")):
        topic, event = _topic(marker["topic"]), marker["event"]
        if event == "ask" and not text.endswith("?"):
            return None
        if event == "know" and text.endswith("?"):
            return topic, "verify"
        if event in ("know", "learn", "reveal") and (
                "?" in text or text.endswith(("...", "…", "—")) or _UNCERTAIN.search(plain(text))):
            return None
        return topic, event
    match = _QUESTION.fullmatch(name_key(text))
    if match:
        topic = _topic(match[0][:-1])
        return (topic, "ask") if topic else None
    if previous and previous["kind"] in ("curious", "verify"):
        question = _QUESTION.fullmatch(previous["topic"] + "?")
        if question and not _UNCERTAIN.search(plain(text)):
            subject, verb = question.groups()
            # A capitalized answer can be a name. "Mektubu güzel yazdı" is not an identification.
            tokens = text.split()
            if (len(tokens) >= 3 and tokens[-2][0].isupper()
                    and re.fullmatch(rf"{re.escape(subject)} [^\W\d_]+ {verb}[.!]?", name_key(text))):
                return previous["topic"], "reveal"
    return None


def grave_note(cue):
    return cue in ("agir bir gercegi itiraf et", "bas basasiniz agir bir gercegi itiraf et",
                   "agir bir gercegi itiraf et bas basasiniz")


def _acknowledges(line, topic, *, responsive=False, intake=False, confession=None):
    """An explicit reaction can precede a follow-up request about a different thing."""
    marker = line.get("knowledge")
    if marker and (not isinstance(marker, dict) or marker.get("event") != "learn"
                   or _topic(marker.get("topic")) != topic):
        return False
    text = line["text"]
    # A listener may ask a hurt question or repeat the verb back to the speaker.
    # Only a same-topic learn immediately after a directed confession can qualify.
    if confession and marker and text.strip().endswith("?") and text.count("?") == 1:
        question = plain(text)
        if question in ("bunu bana nasil yaptin", "bunu bana nasil yapabildin",
                        "bunu benden neden sakladin", "bunu bana neden soylemedin"):
            return True
        echo = re.fullmatch(r"sen mi (\w+[dt][iu]n)", question)
        if (echo and line.get("emotion") == "surprise"
                and plain(confession).split()[-1:] == [echo[1][:-1]+"m"]):
            return True
    # "Babamdan mı? On yıldır bana tek satır yazmadı." A short echo
    # can open a longer reply. Require an explicit learn on this topic.
    if (intake and marker and line.get("emotion") == "surprise" and text.count("?") == 1
            and re.match(r"^[^.!?…]{1,46}\?(?:\s|$)", text)
            and re.search(r"\b(?:mi|mu)$", plain(text.split("?", 1)[0]))):
        return True
    # A question alone proves nothing. Only accept the writer's explicit
    # same-topic "learn" immediately after a verified, addressed disclosure.
    if responsive and marker and text.strip().endswith("?") and plain(text) in ("gercekten mi", "sahi mi"):
        return True
    first = re.match(r"^([^.!?…]+)[.!](?:\s|$)", text)
    return _REACTION.search(plain(text)) or (first and _NEW_TO_ME.fullmatch(plain(first[1])))


def track(script, initial):
    """Resolve a disclosure only to a listener who is present. Inner speech stays private."""
    cast = script["cast"]
    states = _states(initial)
    frames = radio_context.frames(script)
    marks = []

    def remember(actor, topic, state):
        key = actor, topic
        states.pop(key, None)
        states[key] = state

    for scene in script["scenes"]:
        lines = [dict(t, action_frame=next(frames)) for t in scene["lines"]]
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") in cast
                   and t.get("perspective", "scene") == "scene" and t.get("action_frame") != "reported"}
        pending = None
        unsaid = None
        concealed = set()
        for i, line in enumerate(lines):
            heard, pending = pending, None
            withheld, unsaid = unsaid, None
            prior = marks[-1] if i and lines[i-1].get("speaker") != line.get("speaker") else None
            marks.append(None)
            slot = line.get("speaker")
            mode = line.get("perspective", "scene")
            if (script.get("conceal_style") == CONCEAL_STYLE and prior
                    and (slot, prior["topic"]) not in concealed
                    and _conceals(script, scene, lines[i-1], line, prior, members, states)):
                # An evasion neither discloses the fact nor erases what the speaker knows.
                marks[-1] = {"kind": "conceal", "topic": prior["topic"], "source": len(marks)-1,
                             "listener": cast[lines[i-1]["speaker"]]["name"]}
                concealed.add((slot, prior["topic"]))
                continue
            if (slot not in cast or mode not in ("scene", "inner")
                    or radio_subtext.deceptive(line, script)
                    or scene["lines"][i].get("action_frame") == "reported"
                    or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))
                    or _PRETEND.search(plain(radio_emotion._parts(line, script)[1]))):
                continue
            actor = cast[slot]["name"]
            # A held-back statement cannot teach the listener what it withholds.
            if (script.get("privacy_style") == PRIVACY_STYLE and (line.get("privacy") or {}).get("event") == "hold"
                    and (line.get("knowledge") or {}).get("event") == "reveal"):
                unsaid = _topic(line["knowledge"].get("topic"))
                continue
            statement = line
            speaker_reply = script.get("confessor_style") == radio_confessor.STYLE
            confession = False
            if speaker_reply and mode == "scene" and (line.get("knowledge") or {}).get("event") == "reveal":
                cue = plain(radio_emotion._parts(line, script)[1])
                confession = radio_confessor.admission_note(cue) in radio_confessor.ADMISSIONS
                # A following "Neden sustun?" is not part of the disclosed fact.
                if split := radio_confessor.split_statement(line["text"], cue):
                    statement = dict(line, text=split[0])
            event = _event(statement, prior if len(members) == 2 and mode == "scene" and prior
                           and not prior.get("private") else None)
            # A writer can mistakenly mark an abandoned disclosure and
            # its immediate reply as a reveal/learn pair. Neither is evidence.
            if withheld and event == (withheld, "learn"):
                continue
            if event and event[1] == "reveal" and mode == "scene":
                cue = plain(radio_emotion._parts(line, script)[1])
                if (radio_rethink.farewell(script, line["text"], cue, slot)
                        or (script.get("redirect_style") == radio_rethink.REDIRECT_STYLE
                            and radio_rethink.redirect(line["text"], cue, radio_rethink.restart(script, line)))):
                    unsaid = event[0]
                    continue
            # A past action can be the answer to a question right now. Keep the
            # foley frame intact while crediting the person who heard this answer.
            if (mode == "scene" and line["action_frame"] == "reported"
                    and not (event and event[1] == "reveal" and prior and not prior.get("private")
                             and prior["topic"] == event[0] and prior["kind"] in ("curious", "verify"))):
                continue
            if heard and heard[0] == actor and mode == "scene":
                _, topic, earlier = heard
                # A different subject, a new participant or a scene boundary ends the reaction.
                responsive = script.get("disclosure_style") == DISCLOSURE_STYLE
                spoken = None
                if (script.get("reception_style") == RECEPTION_STYLE and "?" in line["text"]
                        and grave_note(plain(radio_emotion._parts(lines[i-1], script)[1]))):
                    spoken = lines[i-1]["text"]
                if event == (topic, "learn") or (not event and _acknowledges(
                        line, topic, responsive=responsive, intake=script.get("intake_style") == INTAKE_STYLE,
                        confession=spoken)):
                    if earlier == "known" or _ALREADY.search(plain(line["text"])):
                        kind = "recognize"
                    else:
                        kind = "weigh" if earlier == "suspects" else "discover"
                    marks[-1] = {"topic": topic, "kind": kind, "source": len(marks)-1}
                    continue
            if not event:
                continue
            topic, action = event
            if action == "reveal" and (_WITHHELD.search(plain(statement["text"]))
                                       or _WITHHELD.search(plain(radio_emotion._parts(line, script)[1]))):
                continue
            previous = states.get((actor, topic))
            if action == "ask":
                kind = "verify" if previous == "known" else "curious"
                remember(actor, topic, previous or "asked")
            elif action == "suspect":
                if previous == "known":
                    continue
                kind = "theory"
                remember(actor, topic, "suspects")
            else:
                kind = "verify" if action == "verify" else "aware"
                if action == "learn":
                    kind = {"known": "recognize", "suspects": "weigh"}.get(previous, "discover")
                    if _ALREADY.search(plain(line["text"])):
                        kind = "recognize"
                remember(actor, topic, "known")
            mark = {"topic": topic, "kind": kind}
            if mode == "inner":
                mark["private"] = True
            elif action == "reveal":
                mark["kind"] = "tell"
                target = radio_address.listener(line, cast, members)
                adjacent = any(t.get("speaker") == target and t.get("perspective", "scene") == "scene"
                               and t["action_frame"] == "present" for t in lines[max(0, i-1):i+2])
                if (target and (adjacent or target in radio_address._vocatives(line["text"], cast))
                        and line.get("pause_ms", 0) >= 0):
                    listener = cast[target]["name"]
                    mark["listener"] = listener
                    pending = listener, topic, states.get((listener, topic))
                    if confession and pending[2] not in ("known", "suspects"):
                        mark[radio_confessor.FRESH] = True
                    remember(listener, topic, "known")
            marks[-1] = mark
    return marks, _export(states)


def prepare(script):
    """Freeze the line decisions before the first take. Never reinterpret a resumed recording."""
    marks, closing = track(script, script.pop("knowledge_start", []))
    for line, mark in zip((t for s in script["scenes"] for t in s["lines"]), marks, strict=True):
        line.pop("insight", None)
        line.pop("concealment", None)
        line.pop("_possible_denial", None)
        if mark and mark["kind"] == "conceal":
            line["undertone"] = "deception"
            line["undertone_manner"] = radio_subtext.CONCEALED
            line["concealment"] = {"source": mark["source"], "listener": mark["listener"]}
        elif mark:
            line["insight"] = mark
    if closing:
        script["knowledge_end"] = closing


def freeze(script, scenes):
    """Only use the special studio contour when the actor received the direction."""
    if script.get("conceal_style") != CONCEAL_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (turn for group in directed["lines"] for turn in group.get("turns", [group]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if note := line.get("concealment"):
                note["played"] = bool(turn.get("_concealed"))


def reading(line, script, beat):
    mark = line.get("insight") or {}
    if (script.get("knowledge_style") != STYLE or not mark or mark.get("private") or beat
            or line.get("trust") or line.get("emotion")
            or (line.get("action_frame") == "reported" and mark.get("kind") != "tell")
            or line.get("perspective", "scene") != "scene" or line.get("pause_ms", 0) < 0):
        return None
    cue = plain(radio_emotion._parts(line, script)[1])
    if (radio_address._DIRECTED.search(cue) or radio_turns.CUT.search(cue)
            or radio_turns.WAIT.search(cue) or radio_turns.FAST.search(cue) or radio_emotion.MASK.search(cue)):
        return None
    return READINGS.get(mark.get("kind"))
