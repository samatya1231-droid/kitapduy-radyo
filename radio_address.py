"""Use a book's directional speech habits only when the listener is identifiable."""

import re
from typing import NamedTuple

import radio_dialogue
import radio_emotion
import radio_habits
import radio_turns
from radio_profiles import plain as name_key
from radio_reaction import classify, plain

STYLE = "address-v1"
PRIORITY = "local-intent-v1"


class Manner(NamedTuple):
    cue: str
    wait_ms: int
    edges_db: tuple[float, float]


# An offset from this actor's measured tempo, not a prescribed length of silence.
MANNERS = {
    "samimi": Manner("Sözü rahatça karşıla. Son vurguyu sıcak bırak.", -65, (.5, -.35)),
    "resmi": Manner("Ölçülü gir. Son heceyi net ve saygılı bitir.", 75, (-.35, .6)),
    "mesafeli": Manner("Bir an tart. Kısa, kontrollü bitir. Sesini kısma.", 135, (.15, -.7)),
    "şefkatli": Manner("Yumuşak gir. Son sözde güven ver, fısıldama.", 35, (-.75, .25)),
}
TRUST_STYLE = "trust-v1"
TRANSITIONS = {
    "temkinli": Manner("Sözü tartarak gir. İlk tereddüdü son söze taşıma.", 65, (-.4, -.15)),
    "yumuşayan": Manner("Temkini yavaşça bırak. Son sözü daha rahat söyle.", 20, (-.35, .2)),
}


def manner(form):
    return TRANSITIONS[form] if form in TRANSITIONS else MANNERS[form]


_DIRECTED = re.compile(
    r"\b(?:samimi|sicak|icten|resmi|mesafe|sefkat|soguk|sert|alay|saka|koruyucu|"
    r"duygusuz|tekduze|duz oku|tonunu degistirme|vurgula|sakin|yumusak|olculu|"
    r"hemen|acele|durak|es ver|es birak|ara ver|bekle|hiz|yavas|nefes|soluk|"
    r"tereddut|dusunmeden|fisild|bagir|sesini|haykir)\w*")
_QUOTED = re.compile(r"""[“”"«»‘]|(?<!\w)'|['’](?!\w)""")
_REPORT = re.compile(r"\b(?:dedi|diyordu|demisti|diye bagirdi|anlatti|soylemisti)\b")
_GROUP = re.compile(r"\b(?:hepiniz\w*|ikiniz\w*|arkadaslar|herkes\w*|beyler|hanimlar)\b")
_SPECIFIC = re.compile(r"\b(?:kirgin\w*|sitem\w*|incin\w*|gucen\w*|israr\w*|ustele\w*|"
                       r"itiraz\w*|hesap sor|karsi cik|hayal kirikligi\w*|ofke\w*|kizgin\w*)\b")
_TITLE = re.compile(r"\s+(?:bey|hanım|efendi|paşa)$")


def _vocatives(text, cast):
    """Match whole names including registered aliases. Never guess from a first name."""
    parts = text.strip().strip(".?!…—– ").split(",")
    if len(parts) < 2:
        return set()
    chunks = {name_key(part) for part in parts}
    chunks |= {_TITLE.sub("", part) for part in chunks}
    return {slot for slot, role in cast.items() if role and role.get("name")
            and any(name_key(n) in chunks for n in (role["name"], *role.get("aliases", [])))}


def listener(line, cast, members):
    """Only infer an unnamed partner in a two-person scene."""
    speaker = line.get("speaker")
    if speaker not in members or _GROUP.search(plain(line["text"])):
        return None
    named = _vocatives(line["text"], cast)
    if not named and len(members) == 2:
        # An unrecognised title or multiple addressees outrank the two-person fallback.
        chunks = line["text"].split(",")
        if len(chunks) > 1 and any(_TITLE.search(name_key(c.strip(".?!… "))) or " ve " in name_key(c)
                                   for c in (chunks[0], chunks[-1])):
            return None
        named = members - {speaker}
    if len(named) != 1 or speaker in named or not named <= members:
        return None
    return named.pop()


def choose(before, line, beat, script, members, *, heard=None):
    """Called for ordinary replies after interruption and dramatic cues have priority."""
    cast = script.get("cast") or {}
    actor = cast.get(line.get("speaker")) or {}
    contacts = radio_habits.clean(actor.get("speech")).get("address", [])
    shift = line.get("trust") if script.get("trust_style") == TRUST_STYLE else None
    if (not (contacts or shift) or not before or beat or (heard or {}).get("source") == "exchange"
            or not radio_dialogue._pair(before, line) or before["pause_ms"] < 0
            or line.get("pause_ms", 0) < 0 or line.get("emotion") not in (None, "", "neutral")
            or any(t.get("action_frame") == "reported" or t.get("space") == "telephone"
                   or _QUOTED.search(t["text"]) or _REPORT.search(plain(t["text"]))
                   for t in (before, line))):
        return None
    local = radio_emotion._parts(line, script)[1]
    cue = plain(local)
    # A familiar relationship does not make a reproach or a discovery cheerful.
    if script.get("address_priority") == PRIORITY and (line.get("pace_turn") or _SPECIFIC.search(cue)):
        return None
    if (_DIRECTED.search(cue) or radio_turns.WAIT.search(cue) or radio_turns.CUT.search(cue)
            or radio_turns.FAST.search(cue)
            or classify(before, dict(line, direction=local)) not in ("reply", "answer", "certain", "follow_up")):
        return None
    target = listener(line, cast, members)
    role = cast.get(target) or {}
    if not role.get("name"):
        return None
    if shift and shift.get("name") == role["name"]:
        if shift.get("event") or shift.get("form") not in (*TRANSITIONS, "mesafeli"):
            return None
        return {"name": role["name"], "form": shift["form"], "reply": target == before["speaker"],
                "trust": True}
    if radio_habits.in_disguise(script, before, line):
        return None
    aliases = {name_key(n) for n in (role["name"], *role.get("aliases", []))}
    forms = {c["form"] for c in contacts if name_key(c["name"]) in aliases}
    if len(forms) != 1:
        return None
    return {"name": role["name"], "form": forms.pop(), "reply": target == before["speaker"]}
