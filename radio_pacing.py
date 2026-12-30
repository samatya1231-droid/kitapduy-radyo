"""Read the build and the turning point of a sustained two-person exchange."""

import re

import radio_address
import radio_confessor
import radio_context
import radio_dialogue
import radio_disclosure
import radio_emotion
import radio_exchange
import radio_habits
import radio_interplay
import radio_knowledge
import radio_listener
import radio_turns
from radio_reaction import classify, plain

STYLE = "dialogue-pace-v1"
LABELS = {"build": "Tartışma başlıyor", "push": "Israr artıyor",
          "peak": "Karşılıklar hızlanıyor", "reveal": "Gerçeği öğrenme", **radio_disclosure.LABELS}
CUES = {
    "build": "Son sözüne takıl, itirazını sesini yükseltmeden duyur.",
    "push": "Öncekinden daha çabuk karşılık ver, son heceyi açık söyle.",
    "peak": "Son hecesi biter bitmez gir, kelimeleri yutmadan konuş.",
    "reveal": "Duyduğun gerçeği bir an tart, cevabına ölçülü gir.",
}
_SHORTEN = {"build": 45, "push": 95, "peak": 145}
_PRESSURE = re.compile(r"\b(?:israr et|israrla|ustele|usteleyerek|itiraz et|itirazla|karsi cik|"
                       r"hesap sor|sikistir|ustune git|meydan oku|kendini savun|sucun\w* reddet|"
                       r"sucla|suclayarak|diren|diret|karsi koy|iddiani savun|yalanla)\b")
_CONFLICT = re.compile(r"^(?:haksizsin|yaniliyorsun|yalan soyluyorsun|bana yalan soyleme|"
                       r"bunu kabul etmiyorum|inkar etme|sana inanmiyorum|hayir sen|asil sen|"
                       r"sakin inkar etme|beni suclama|sana kac kere|ne hakla)\b")
_RESOLVED = re.compile(r"^(?:ozur dilerim|bagisla|affet|haklisin|peki oyle olsun|anlastik|"
                       r"sakin ol|tamam uzatma|barisalim|bos ver|vazgectim|sana inaniyorum)\b")
_RESET = re.compile(r"\b(?:ozur dile\w*|yatistir\w*|baris\w*|yumusa\w*|sakinles\w*|"
                    r"itiraz etme\w*|israr etme\w*|ustel\w*me|saka\w*|alay\w*|saka yap|"
                    r"fisild\w*|tereddut(?!suz)\w*|yavas\w*|duraks\w*|tek nefeste|aglay\w*|hickir\w*)\b")
_FIXED = re.compile(r"\b(?:hemen|aceleyle|bir cirpida|beklemeden|hizlan\w*|hizla|"
                    r"agirdan al|agir agir|tereddutsuz|acele etme|ara ver|ara birak)\b")
_DISCLOSE = re.compile(r"\b(?:itiraf et|itiraf ederek|gercegi (?:soyle|acikla)|sirri (?:acikla|ver)|"
                       r"gercegi itiraf et|sirri aciga cikar)\b")
_ACCEPT = re.compile(r"^(?:bunu bilmiyordum|inanamiyorum|hic aklima gelmezdi|simdi anladim|"
                     r"demek oyle|nasil yani|gercekten mi|hic beklemiyordum)\b")


def _discovery(before, line, source, cue, *, admission=False):
    """A fact needs a surprised recipient. Never expose a private or already known fact."""
    said, heard = before.get("insight") or {}, line.get("insight") or {}
    text = plain(line["text"])
    if (said.get("private") or heard.get("private") or heard.get("kind") in ("recognize", "aware", "verify")
            or radio_knowledge._ALREADY.search(text) or radio_knowledge._PRETEND.search(source+" "+cue)
            or radio_knowledge._WITHHELD.search(source) or radio_knowledge._WITHHELD.search(plain(before["text"]))
            or before["text"].rstrip().endswith(("?", "…", "...", "—", "–"))):
        return False
    if heard.get("kind") in ("discover", "weigh"):
        return (said.get("kind") == "tell" and said.get("topic") == heard.get("topic")
                and said.get("listener") == line.get("character"))
    if line.get("listening") in radio_listener.ECHOES:
        return True
    return bool((admission or _DISCLOSE.search(source) or said.get("kind") == "tell")
                and (_ACCEPT.search(text) or line.get("emotion") == "surprise"
                     or radio_emotion._hint(cue) == "surprise"))


def _reset(line, frame, script, cue, *, hurt=False):
    return (frame != "present" or line.get("speaker") in (None, "N")
            or line.get("perspective", "scene") != "scene"
            or line.get("emotion") in ("neutral", "fear", "urgency")
            or (line.get("emotion") == "sorrow" and not hurt)
            or radio_interplay._protected(line) or radio_habits.in_disguise(script, line)
            or radio_emotion._time_cut(line) or radio_emotion.MASK.search(cue)
            or radio_address._REPORT.search(plain(line["text"])) or radio_address._QUOTED.search(line["text"])
            or line.get("ambient_state") not in (None, "normal")
            or any(line.get(k) for k in ("subtext", "undertone", "perception", "hesitation_after",
                                        "sound_beat", "sound_reply", "trust"))
            or _RESOLVED.search(plain(line["text"])) or _RESET.search(cue)
            or radio_turns.CUT.search(cue) or radio_exchange._WAIT.search(cue)
            or radio_dialogue.waiting(cue) or radio_interplay.let_finish(cue))


def prepare(script):
    """Freeze the trajectory in script order. Do not depend on take grouping or look ahead."""
    if script.get("pace_style") != STYLE:
        return
    frames = radio_context.frames(script)
    cast = script.get("cast") or {}
    responsive = script.get("disclosure_style") == radio_disclosure.STYLE
    reception = (responsive and script.get("reception_style") == radio_disclosure.RECEPTION_STYLE
                 and script.get("admission_pause_style") == radio_disclosure.PAUSE_STYLE)
    number = 0
    for scene in script["scenes"]:
        members = {t["speaker"] for t in scene["lines"] if t["speaker"] != "N"
                   and t.get("perspective", "scene") == "scene"}
        run = []
        level = 0
        for index, line in enumerate(scene["lines"]):
            number += 1
            line.pop("pace_turn", None)
            frame = next(frames)
            cue = plain(radio_emotion._parts(line, script)[1])
            actor = line["speaker"]
            partner = radio_address.listener(line, cast, members)
            if run:
                prev, target, _, source = run[-1]
                if (prev["speaker"] != partner or target != actor or prev["pause_ms"] > 400
                        or prev.get("after", "none") != "none" or prev.get("space") != line.get("space")
                        or prev.get("music_cue", "none") != "none"
                        or prev["text"].rstrip().endswith(("…", "...", "—", "–"))):
                    run, level = [], 0
            if run and script.get("confessor_style") == radio_confessor.STYLE:
                source = radio_confessor.admission_note(source)
            important = bool(reception and run and radio_knowledge.grave_note(source))
            reaction = radio_disclosure.response(line, cue) if important else None
            hurt = reaction == "hurt" and line.get("emotion") == "sorrow"
            if (not partner or scene.get("space") == "telephone" or _reset(line, frame, script, cue, hurt=hurt)
                    or type(line.get("pause_ms")) is not int or line["pause_ms"] < 0
                    or line.get("during", "none") != "none" or (index and line.get("before", "none") != "none")):
                run, level = [], 0
                continue
            pressure = bool(_PRESSURE.search(cue) or _CONFLICT.search(plain(line["text"]))
                            or line.get("emotion") == "anger" or radio_emotion._hint(cue) == "anger")
            run.append((line, partner, pressure, cue))
            if responsive and len(run) >= 2:
                if (not pressure and radio_disclosure.admission(prev, line, source, cue, hurt=hurt)
                        and _discovery(prev, line, source, cue, admission=True)):
                    line["pace_turn"] = {"kind": "admission", "from_line": number+1-len(run)}
                    # Read only the local acting note, never text or a cast trait.
                    if (script.get("admission_pause_style") == radio_disclosure.PAUSE_STYLE
                            and (source == "agir bir gercegi itiraf et" or important)):
                        line["pace_turn"]["grave"] = True
                        if reaction:
                            line["pace_turn"]["reaction"] = reaction
                            line["pace_turn"]["from_line"] = number - 1
                    # Keep just the listener. A scene cut, a new interlocutor or
                    # a protected turn will clear this before the next reply.
                    run, level = run[-1:], 0
                    continue
                if hurt:
                    run, level = [], 0
                    continue
                first = run[0][0]
                if (len(run) == 3 and not pressure and radio_disclosure.reading(script, first) == "admission"
                        and radio_disclosure.reflection(first, prev, line, source, cue)):
                    line["pace_turn"] = {"kind": "reflection", "from_line": first["pace_turn"]["from_line"]}
                    run, level = [], 0
                    continue
            if len(run) < 4:
                continue
            start = number+1-len(run)
            if _discovery(prev, line, source, cue):
                line["pace_turn"] = {"kind": "reveal", "from_line": start}
                run, level = [], 0
                continue
            # A strong line from one actor alone must not accelerate both speakers.
            pushing = {t["speaker"] for t, _, pushes, _ in run[-4:] if pushes}
            if not pressure or len(pushing) != 2:
                level = max(0, level-1)
                continue
            level = min(3, level+1)
            if (line.get("turn_return") or line.get("listening") or line.get("insight")
                    or len(line["text"].split()) > 24 or len(prev["text"].split()) > 24
                    or line.get("music_cue", "none") != "none" or _FIXED.search(cue)
                    or classify(prev, dict(line, direction=cue)) not in ("reply", "answer", "certain", "follow_up")):
                continue
            line["pace_turn"] = {"kind": ("build", "push", "peak")[level-1], "from_line": start}


def reading(script, line):
    mark = line.get("pace_turn")
    if script.get("pace_style") == STYLE and isinstance(mark, dict) and mark.get("kind") in LABELS:
        if mark["kind"] in radio_disclosure.LABELS:
            return radio_disclosure.reading(script, line)
        return mark["kind"]


def target(kind, ordinary_ms, recorded_ms, pause, pace, pulse):
    """Absolute target relative to the normal edit, never relative to a preceding acceleration."""
    bias = {"atik": -20, "ölçülü": 25}.get(pace, 0)
    if kind == "reveal":
        return max(ordinary_ms, recorded_ms, 505+bias, pause)
    # Let a sustained argument breathe with the speakers instead of repeating
    # the same short interval on every subsequent retort.
    adjustment = 5*round((pulse-200)/15) if kind == "peak" else 0
    return max(175+bias, pause, ordinary_ms-_SHORTEN[kind]+adjustment)
