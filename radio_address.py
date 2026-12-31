"""Use a book's directional speech habits only when the listener is identifiable."""

import re
from typing import NamedTuple

import radio_dialogue
import radio_emotion
import radio_habits
import radio_memory
import radio_scene_flow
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
REBUILD_STYLE = "trust-return-v1"
RAPPORT_STYLE = "partner-warmth-v1"
# Same actor and form of address. Ease the attack and release rather than changing pitch.
RAPPORT = {
    "reserved": Manner("Bir an tart. Aranıza mesafe koy, sesini sertleştirme.", 105, (-.2, -.35)),
    "opening": Manner("İlk sözü ölçülü tut. Son vurguda azıcık ısın.", 70, (.05, -.3)),
    "easy": Manner("Tanıdığın birine rahatça cevap ver. Sıcak ve sade bitir.", -25, (.25, -.1)),
}
FORMAL_RAPPORT = {
    "reserved": Manner("Saygını koru. Cevabını kısa ve mesafeli bitir.", 105, (-.35, .15)),
    "opening": Manner("Saygılı gir. Son sözde çok hafif yumuşa.", 55, (-.25, .35)),
    "easy": Manner("Saygını koru. Ona rahatça, içten bir sesle karşılık ver.", 20, (-.1, .2)),
}
TRANSITIONS = {
    "temkinli": Manner("Sözü tartarak gir. İlk tereddüdü son söze taşıma.", 65, (-.4, -.15)),
    "yumuşayan": Manner("Temkini yavaşça bırak. Son sözü daha rahat söyle.", 20, (-.35, .2)),
}

# Only after the injured speaker acknowledges a change. The original form of
# address remains on the cast card, including after the last settling reply.
REBUILD = {
    "temkinli": Manner("İlk sözü tart. Biraz geri çekil, sesini kısmadan bitir.", 65, (-.4, -.15)),
    "mesafeli": MANNERS["mesafeli"],
    "ölçülü": Manner("Mesafeni koru. Son vurgudaki gerginliği biraz bırak.", 100, (-.15, -.45)),
    "yumuşayan": Manner("Söze temkinli gir. Son kelimede sesin hafifçe yumuşasın.", 60, (-.3, -.1)),
    "rahatlayan": Manner("Daha rahat gir. Onunla alıştığın konuşma ritmine dön.", 15, (-.1, .1)),
}
_TURNING_POINT = {
    "lost": "Kırılmayı bir an duyur. Suçlamayı büyütmeden geri çekil.",
    "repair": "Biraz rahatladığın duyulsun. Son sözü hâlâ temkinli bırak.",
    "restored": "İlk sözü tart. Kararını içtenlikle, abartmadan söyle.",
}
_FAMILIAR_RETURN = {
    "samimi": Manner("Rahatça karşılık ver. Son sözünde eski sıcaklığın duyulsun.", -20, (.15, -.15)),
    "şefkatli": Manner("Sesin yumuşasın. Eskisi gibi özenle, açık ve dolgun bitir.", 25, (-.4, .2)),
    "resmi": Manner("Gerginliği çöz. Alıştığın saygılı ve ölçülü tona dön.", 35, (-.2, .3)),
}

# Only a temporary change in how one actor addresses another. These forms
# never go into the cast's permanent speech habits or trust ledger.
HURT = {
    "onset": Manner("O söz canını acıttı. Kırgınlığı ilk vurguda duyur, sesini kısma.", 85, (-.45, -.10)),
    "distance": Manner("O söz hâlâ aklında. İlk kelimede azıcık mesafe duyulsun, sertleşme.", 85, (-.35, -.10)),
    "trace": Manner("Rahat konuş. Aranızdaki mesafe son vurguda çok hafif sezilsin.", 30, (0., -.20)),
    "declined": Manner("Özrü duydun, hâlâ kırgınsın. Yükselmeden kararlı bitir.", 65, (-.15, .20)),
    "accepted": Manner("Barışırken ilk sözü ölçülü tut, sonuna doğru içtenlikle yumuşa.", 60, (-.30, .15)),
    "ease": Manner("Söze daha rahat gir. Onunla her zamanki konuşma biçimine dön.", 0, (-.10, .10)),
}


# One reading per reply, replacing (never adding to) the generic contour. A
# family tie alone says nothing about closeness. Only refine compatible forms.
READINGS = {
    ("samimi", "ebeveyn"): Manner("Tanıdık bir rahatlıkla gir. Son sözü özenle bırak.", -25, (.1, -.45)),
    ("şefkatli", "ebeveyn"): Manner("Yumuşak gir. Son söze ince bir özen ver.", 60, (-.45, .1)),
    ("samimi", "evlat"): Manner("Sıcakça karşıla. Son sözü açık ve güvenli tut.", -35, (-.2, .35)),
    ("şefkatli", "evlat"): Manner("Önce yatıştır. Son söze güvenle yaslan.", 20, (-.65, .5)),
    ("samimi", "kardeş"): Manner("Söze çevik gir. Sonunu rahatça bırak.", -85, (.55, -.2)),
    ("samimi", "eş"): Manner("Yakın ve doğal gir. Son vurguyu hafifçe çöz.", -45, (-.15, -.45)),
    ("samimi", "dost"): Manner("Sözü hemen yakala. Sonunu sohbet gibi bağla.", -105, (.4, -.1)),
    ("resmi", "amir"): Manner("Bir an toparlan. Son sözü kararlı ve saygılı ver.", 110, (-.45, .5)),
    ("resmi", "ast"): Manner("Açık ve ölçülü gir. Son sözü sertleşmeden bağla.", 15, (.4, .1)),
    ("mesafeli", "kuşku"): Manner("Sözü tart. Son vurguyu açıkta bırak, suçlama.", 120, (-.35, .4)),
}


def manner(form, relation=None):
    if (form, relation) in READINGS:
        return READINGS[form, relation]
    return TRANSITIONS[form] if form in TRANSITIONS else MANNERS[form]


def performance(contact):
    if contact.get("rebuild"):
        if contact.get("event") in _TURNING_POINT:
            return Manner(_TURNING_POINT[contact["event"]], 0, (0., 0.))
        if contact["form"] == "rahatlayan" and contact.get("usual") in _FAMILIAR_RETURN:
            return _FAMILIAR_RETURN[contact["usual"]]
        return REBUILD[contact["form"]]
    if contact.get("hurt") in HURT:
        return HURT[contact["hurt"]]
    if contact.get("rapport") in RAPPORT:
        readings = FORMAL_RAPPORT if contact["form"] == "resmi" else RAPPORT
        return readings[contact["rapport"]]
    return manner(contact["form"], contact.get("relation"))


_DOUBT = re.compile(r"(?:^|[.!?])\s*Karşındakinden kuşkulan\s*(?:[.!?]|$)", re.I)
_CAUTION = re.compile(r"\b(?:kusk\w*|suphe\w*|temkin\w*|guvensiz\w*|tedirgin\w*)\b")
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
    return named_roles(parts, cast)


def named_roles(parts, cast):
    """Look up complete address fragments, including aliases and courtesy titles."""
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


def choose(before, line, beat, script, members, *, heard=None, studio=False):
    """Called for ordinary replies after interruption and dramatic cues have priority."""
    cast = script.get("cast") or {}
    actor = cast.get(line.get("speaker")) or {}
    contacts = radio_habits.clean(actor.get("speech")).get("address", [])
    shift = line.get("trust") if script.get("trust_style") == TRUST_STYLE else None
    warmth = line.get("rapport") if script.get("rapport_style") == RAPPORT_STYLE else None
    relational = script.get("relationship_style") == radio_habits.RELATION_STYLE
    if (not (contacts or shift or relational or warmth) or not before or beat or (heard or {}).get("source") == "exchange"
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
    if script.get("rebuild_style") == REBUILD_STYLE and line.get("held_address") == role["name"]:
        return None
    if shift and shift.get("name") == role["name"]:
        if script.get("rebuild_style") == REBUILD_STYLE:
            if radio_habits.in_disguise(script, before, line) or _CAUTION.search(cue):
                return None
            if shift.get("event") in _TURNING_POINT:
                if studio or target != before["speaker"]:
                    return None
                return {"name": role["name"], "form": "doğal", "reply": True,
                        "trust": True, "rebuild": True, "event": shift["event"]}
            if shift.get("form") not in REBUILD or (studio and not line.get("trust_played")):
                return None
            aliases = {name_key(n) for n in (role["name"], *role.get("aliases", []))}
            forms = {c["form"] for c in contacts if name_key(c["name"]) in aliases}
            return {"name": role["name"], "form": shift["form"], "reply": target == before["speaker"],
                    "trust": True, "rebuild": True, "usual": forms.pop() if len(forms) == 1 else None}
        if shift.get("event") or shift.get("form") not in (*TRANSITIONS, "mesafeli"):
            return None
        return {"name": role["name"], "form": shift["form"], "reply": target == before["speaker"],
                "trust": True}
    if script.get("hurt_style") == radio_memory.HURT_STYLE and line.get("hurt"):
        # Do not restore a familiar, cheerful delivery in the middle of a rift.
        return None
    if radio_habits.in_disguise(script, before, line):
        return None
    reply = target == before["speaker"]
    if relational and _DOUBT.search(local) and not _QUOTED.search(local):
        # One explicitly directed turn. Never write it back to either actor's card.
        return {"name": role["name"], "form": "mesafeli", "reply": reply, "relation": "kuşku"}
    if relational and _CAUTION.search(cue):
        return None
    aliases = {name_key(n) for n in (role["name"], *role.get("aliases", []))}
    matches = [c for c in contacts if name_key(c["name"]) in aliases]
    forms = {c["form"] for c in matches}
    stage = None
    if (warmth and warmth.get("name") == role["name"] and warmth.get("stage") in RAPPORT
            and (not studio or warmth.get("played")) and not heard and not _CAUTION.search(cue)):
        stage = warmth["stage"]
    if stage and not forms:
        return {"name": role["name"], "form": "doğal", "reply": reply, "rapport": stage}
    if len(forms) != 1:
        return None
    if (script.get("scene_flow_style") == radio_scene_flow.STYLE and not stage
            and forms == {"samimi"} and not any(c.get("relation") for c in matches)
            and radio_scene_flow.intent(local) in ("resolve", "worry", "surprise", "awe", "seek")):
        return None
    result = {"name": role["name"], "form": forms.pop(), "reply": reply}
    if stage and (stage == "reserved" or result["form"] in ("mesafeli", "resmi")):
        result["rapport"] = stage
    if relational:
        labels = {c["relation"] for c in matches if "relation" in c}
        if len(labels) == 1:
            relation = labels.pop()
            if (result["form"], relation) in READINGS:
                result["relation"] = relation
    return result
