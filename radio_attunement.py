"""One actor adjusts to an audible feeling in the other actor's last line."""

import re

import radio_address
import radio_emotion
import radio_habits
import radio_turns
from radio_reaction import plain

STYLE = "audible-partner-v1"
DYNAMIC = "audible-partner-v2"
_MOODS = {"sorrow": "comfort", "shame": "considerate", "anger": "contain", "fear": "ground",
          "worry": "ground", "urgency": "brisk", "joy": "share"}
_DIRECTED = re.compile(
    r"\b(?:yavas\w*|hizli\w*|hizlan\w*|acele\w*|agir agir|tek nefeste|tane tane|"
    r"kisik|yuksek|alcak|fisilda\w*|bagir\w*|sesini (?:kis|indir|yukselt|alcalt)\w*|"
    r"duz bir sesle|ifadesiz|notr|tepkisiz|bekle\w*|durakla\w*|ara ver|es ver|hemen)\b")

# A temporary change of manner, never a rewrite of the voice card. Only
# remove positive modifiers in the stable prefix, never a local direction.
_HUMOR = re.compile(
    r"(?:^|, | ve | )(?:(?:hafif(?:çe)?|ince|kuru|biraz) )*(?:bir )?"
    r"(?:mizahla|mizahlı|alayla|alaycı|şakacı|esprili|iğneleyici|sarkastik)"
    r"(?: bir (?:tonla|tonda|tavırla))?(?= (?:konuş|söyle|anlat|seslen|bir sesle|ol|ve|ama)\b|[,.]|$)", re.I)
_DROP_HUMOR = re.compile(
    r"\b(?:(?:alayi|sakayi|mizahi|espriyi) (?:birak|kes)|alay etme|alayci olma|"
    r"saka yapma|gulumseme|gulmeden|gulme|sakasiz|alaysiz|mizahsiz)\b")
_CONTRARY = re.compile(
    r"\b(?:alay\w*|saka\w*|mizah\w*|ignele\w*|gul\w*|espri\w*|kucumse\w*|sert\w*|"
    r"tersle\w*|soguk\w*|yumusama|tepkisiz\w*|duygusuz\w*|umursama\w*|"
    r"kendini savun\w*|karsi cik\w*|sucu reddet|irkil\w*|cekin\w*|sinerek|"
    r"kusku\w*|suphe\w*|ustel\w*|sitem\w*|ofke\w*|kizgin\w*|tepki verme)\b")
_RETORT = re.compile(
    r"^(?:hayir|sus|kes sesini|sana ne|umurumda degil|hak ettin|ben yapmadim|"
    r"benim sucum degil|haksizsin\w*|yeter|cekil|kos|kac|cabuk)\b")


def drops_humor(local):
    """A deliberate change of tone can also carry a separate emotion, e.g. resolve."""
    return _DROP_HUMOR.search(plain(local))


def serious(parts):
    """Keep pitch, age, accent and pace even when humor shares their clause."""
    result = []
    for part in parts:
        clean = _HUMOR.sub("", part).strip(" ,")
        if clean != part:
            clean = re.sub(r"^(?:ve|ama) ", "", clean)
            if re.fullmatch(r"(?:bir sesle )?(?:konus|soyle|anlat|seslen|ol)?", plain(clean)):
                continue
        result.append(clean)
    return result


def choose(script, previous, original, line, heard, local, members, address, *, space):
    """Use a performed beat, never the mention of grief or a punctuation mark."""
    dynamic = script.get("attunement_style") == DYNAMIC
    if (not previous or not heard or heard.get("emotion") not in (_MOODS if dynamic else ("anger", "sorrow"))
            or heard.get("source") not in ("script", "direction")
            or heard.get("stage") not in ("begin", "rise", "peak")
            or previous.get("undertone") or previous.get("subtext")
            or original.get("emotion") or original.get("notices") in ("miss", "probe")
            or previous["speaker"] == original["speaker"] or space == "telephone"
            or (previous.get("character") and previous["character"] == original.get("character"))
            or previous["text"].rstrip().endswith(("…", "...", "—", "–"))
            # A written pause can carry a feeling across separate recordings.
            # Ignore only the automatic 400 ms grouping limit, never a sound cue.
            or not 0 <= previous.get("pause_ms", 0) <= 700 or original.get("pause_ms", 0) < 0
            or radio_turns.protected(dict(previous, pause_ms=0), original)
            or radio_emotion._time_cut(original) or radio_habits.in_disguise(script, previous, original)
            or any(line.get(k) for k in ("_interrupted", "_wait", "_entrance", "_handoff",
                                         "_offer_sentence", "_finish_sentence", "_yield_floor"))
            or any(original.get(k) for k in ("emotion_arc", "undertone", "subtext", "insight", "turn_return",
                                             "pace_turn", "trust", "hurt", "affection", "physical_state"))
            or (address and (not address["reply"] or address.get("relation") == "kuşku"))):
        return None
    cast = script.get("cast") or {}
    for turn, partner in ((previous, original), (original, previous)):
        if (turn["speaker"] == "N" or turn.get("perspective", "scene") != "scene"
                or turn.get("action_frame", "present") != "present" or turn.get("space") == "telephone"
                or turn.get("projection") or turn.get("sound_reply") or turn.get("sound_beat")
                or radio_address._QUOTED.search(turn["text"]) or radio_address._REPORT.search(plain(turn["text"]))
                or radio_address.listener(turn, cast, members) != partner["speaker"]):
            return None
    # “Alay etme” and “şakayı bırak” agree with a serious reply. Keep the
    # director's wording intact, excluding it only from the veto check.
    cue = _DROP_HUMOR.sub("", plain(local))
    if dynamic and (space == "none" or _DIRECTED.search(cue)
                    or (heard["emotion"] == "joy" and drops_humor(local))
                    or radio_emotion.MASK.search(plain(radio_emotion._parts(previous, script)[1]))
                    or any(original.get(k) for k in ("reply_intent", "rethink", "focus_word", "word_focus",
                                                       "hesitation_after", "perception", "trust_change"))
                    or previous.get("space") != original.get("space")):
        return None
    if ("!" in original["text"] or _RETORT.search(plain(original["text"])) or _CONTRARY.search(cue)
            or radio_emotion.MASK.search(cue) or radio_turns.CUT.search(cue)
            or radio_turns.WAIT.search(cue) or radio_turns.FAST.search(cue)):
        return None
    if heard["emotion"] == "anger":
        actor = cast.get(original["speaker"]) or {}
        habits = radio_habits.clean(actor.get("speech"))
        # Leave defensive and timid reactions to the existing conflict planner.
        if habits.get("conflict") in ("çekinir", "kendini savunur"):
            return None
        if (habits.get("conflict") == "yatıştırır" or habits.get("anger") == "kontrollü"
                or radio_habits.surprise(actor) == "soğukkanlı" or habits.get("pace") == "ölçülü"
                or re.search(r"\b(?:sakin\w*|yatistir\w*|gerilimi dusur)\b", cue)):
            return "contain" if dynamic else "composure"
        return None
    if dynamic:
        if (original.get("notices") == "tact" or (address or {}).get("form") in ("resmi", "mesafeli")):
            if heard["emotion"] in ("sorrow", "shame"):
                return "considerate"
            if heard["emotion"] == "joy":
                return None
        return _MOODS[heard["emotion"]]
    if original.get("notices") == "tact" or (address or {}).get("form") in ("resmi", "mesafeli"):
        return "tact"
    return "sympathy"
