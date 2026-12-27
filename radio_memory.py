"""Keep a personal concern distinct from a passing reaction in the same exchange."""

STYLE = "actor-v1"
SCENE_STYLE = "scene-feeling-v1"
HURT_STYLE = "directed-hurt-v1"

# Only direct news, a confirmed threat or a sustained, authored feeling may
# start a second layer. Do not infer one from a word in the actor's dialogue.
_PERSISTENT = {"sorrow", "worry", "fear", "anger", "shame"}
_PASSING = {"resolve", "surprise", "urgency", "doubt"}
_LIMIT = 5
_NAMES = {"sorrow": "hüzün", "worry": "kaygı", "fear": "korku", "anger": "öfke", "shame": "mahcubiyet"}
_ACTIONS = {"resolve": "Kararını net söyle", "surprise": "Şaşkınlığını belli et",
            "urgency": "Hemen karşılık ver", "doubt": "Yanıtını tart"}
_RETURN = {
    "sorrow": "İlk sözü toparlayarak söyle, hüzün sesinde kalsın.",
    "worry": "Cevaba ölçülü gir, son sözde kaygın sezilsin.",
    "fear": "Nefesini toparla, korkun ilk sözde duyulsun.",
    "anger": "Sesini yükseltme, ilk vurguda öfken sezilsin.",
    "shame": "Söze çekinerek gir, sonunu net getir.",
}

# These are directions for the actor, never words to insert into the script.
_LANDING = {
    **_RETURN,
    "joy": "Gülümsemen ilk sözde duyulsun, sonra rahatça konuş.",
}
_EASING = {
    "anger": "İlk vurgudaki sertliği cümle boyunca yumuşat.",
    "worry": "Kaygın hafiflesin, son söze doğru ritmini bul.",
    "fear": "Korkunu dizginle, nefesin cümlenin sonunda düzelsin.",
    "sorrow": "Hüzün sürsün, sesin yavaşça toparlansın.",
    "shame": "Çekingenliğin azalsın, cümlenin sonuna güvenle gel.",
    "joy": "Sevincin sakin bir gülümsemeye dönsün.",
}


def across_scene(beat, prior):
    """Ease an actor's existing feeling. A new cut cannot restart the decay."""
    if (not beat or not prior or beat["source"] not in ("memory", "previous_scene")
            or beat["stage"] != "carry" or beat.get("unresolved") or beat.get("emotional_memory")
            or beat["emotion"] not in _LANDING):
        return
    trace = prior.get("scene_feeling")
    if not trace and not prior.get("_return"):
        return
    # Use the actor's total reply count, including replies before the cut.
    curve = (.82, .65, .48, .33, .20) if beat["emotion"] == "sorrow" else (.80, .48, .22)
    step = beat["replies"]
    if step > len(curve):
        return
    phase = "arrival" if step == 1 else "settle" if step == len(curve) else "ease"
    beat["scene_feeling"] = {"origin": trace["origin"] if trace else prior["_line"], "phase": phase}
    beat["strength"] = min(curve[step-1], prior.get("strength", 1.))


def carries(prior):
    return prior and (prior["emotion"] in _LANDING or prior.get("emotional_memory"))


def underlying(prior):
    """Restore the underlying feeling for the next decision, never change a prior performance."""
    state = (prior or {}).get("emotional_memory")
    if not state or state["phase"] != "reaction":
        return prior
    return {**prior, "emotion": state["emotion"], "stage": "held" if state["hidden"] else "carry",
            "replies": state["age"], "unresolved": state["sustained"]}


def track(beat, prior, line, number, news):
    if not beat or beat["stage"] == "release" or line.get("action_frame") == "reported":
        return beat
    old = (prior or {}).get("emotional_memory")
    kind = beat["emotion"]
    explicit = line.get("emotion_hold") is True and kind in _PERSISTENT
    if (explicit or beat["source"] in ("news", "warning")
            or (news and (kind == "sorrow" or kind in _PASSING))):
        feeling = "sorrow" if news and kind in _PASSING else kind
        if feeling not in _PERSISTENT:
            return beat
        state = {"emotion": feeling, "origin": number, "age": 0,
                 "sustained": explicit or beat.get("unresolved", False),
                 "hidden": beat["stage"] == "held", "phase": "onset" if feeling == kind else "reaction"}
    elif old:
        age = old["age"] + 1
        if age > _LIMIT and not old["sustained"]:
            return beat
        feeling = old["emotion"]
        if kind in _PASSING:
            phase = "reaction"
        elif kind == feeling or {kind, feeling} <= {"fear", "worry"}:
            if beat["stage"] == "held":
                phase = "held"
            elif old["phase"] == "reaction":
                phase = "return"
            elif age >= 3:
                phase = "settle"
            else:
                phase = "carry"
        else:
            return beat
        state = {**old, "age": age, "phase": phase}
        if phase != "reaction":
            state.update(emotion=kind, hidden=beat["stage"] == "held")
            if beat["source"] in ("memory", "previous_scene"):
                beat["strength"] = round(max(.60 if state["sustained"] else .30, 1-.13*age), 2)
    else:
        return beat
    beat["emotional_memory"] = state
    return beat


def direction(beat):
    if trace := beat.get("scene_feeling"):
        mood = beat["emotion"]
        if trace["phase"] == "arrival":
            return _LANDING[mood]
        if trace["phase"] == "ease":
            return _EASING[mood]
        name = "sevinç" if mood == "joy" else _NAMES[mood]
        return f"Doğal ritmine dön, {name} hafifçe sezilsin."
    state = beat.get("emotional_memory")
    if not state or beat["source"] in ("news", "warning", "comfort", "mask"):
        return ""
    mood = state["emotion"]
    name = _NAMES[mood]
    if state["phase"] == "reaction":
        if state["hidden"] or beat["stage"] == "held":
            return f"{_ACTIONS[beat['emotion']]}. İçindeki duyguyu belli etme."
        return f"{_ACTIONS[beat['emotion']]}. İlk sözde {name} sezilsin."
    if beat["source"] not in ("memory", "previous_scene") or state["hidden"]:
        return ""
    if state["phase"] == "return" or state["age"] == 1:
        return _RETURN[mood]
    if state["phase"] == "settle" and state["sustained"]:
        return f"Ritmini toparla, {name} son vurguda kalsın."
    if state["phase"] == "settle":
        return f"Doğal ritmine dön, {name} hafifçe sezilsin."
    return f"Cevabın sonunda {name} sezilsin."


def label(beat):
    if trace := beat.get("scene_feeling"):
        return {"arrival": "önceki sahneden sürüyor", "ease": "hafifliyor",
                "settle": "doğal ritmine dönüyor"}[trace["phase"]]
    state = beat.get("emotional_memory")
    if not state:
        return ""
    name = _NAMES[state["emotion"]]
    if state["phase"] == "reaction":
        return f"{name} gizli" if state["hidden"] else f"{name} sürüyor"
    if state["phase"] == "return":
        return "ilk duyguya dönüş"
    return ""
