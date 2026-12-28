"""Let an addressed listener respond to a hint in the immediately preceding turn."""

import re

import radio_address
import radio_context
import radio_dialogue
import radio_emotion
import radio_exchange
import radio_subtext
import radio_turns
from radio_profiles import PERCEPTION_STYLE as STYLE
from radio_reaction import plain, play
from radio_subtext import Reading

READINGS = {
    "probe": Reading("Tereddüdü yokluyor", "Bir an tart. Hafif kuşkuyla sor, cevabı bekle.", 105, (-.4, .4)),
    "verify": Reading("Sözü sınamak istiyor", "Kuşkunu hafif tut. Tek bir ayrıntıyı yokla.", 85, (.2, -.4)),
    "comfort": Reading("Destek veriyor", "Yumuşak gir. Son sözünle güven ver.", 70, (-.55, .25)),
    "tact": Reading("Üstelemiyor", "Anladığını belli belirsiz sezdir. Son vurguyu bırak.", 135, (.1, -.6)),
}
_CHECK = re.compile(r"(?:gercekten |sahi )?(?:iyi mi(?:sin|siniz)|emin mi(?:sin|siniz)|"
                    r"bir seyin(?:iz)? mi var|(?:benden |bizden )?bir sey mi sakliyor(?:sun|sunuz)|"
                    r"sesin(?:iz)? neden titriyor)")
_SUPPORT = {"istersen konusabiliriz", "isterseniz konusabiliriz", "yanindayim", "yaninizdayim",
            "anlatmak ister misin", "anlatmak ister misiniz", "yaninda kalayim mi", "yalniz degilsin"}
_TACT = {"ustelemeyecegim", "peki sormuyorum", "sormayacagim",
         "anlatmak zorunda degilsin", "anlatmak zorunda degilsiniz", "istersen burada birakalim"}
_OVERRIDE = re.compile(r"\b(?:fark etme\w*|sezme\w*|anlamadan|suphelenme\w*|kuskulanma\w*|"
                       r"oldugu gibi inan|hic suphe\w*|hic kusku\w*|aldir\w*|konuyu degistir|"
                       r"sezdirme|aldan\w*|inanarak|kuskusuz|suphesiz|inanmis|farkina varma\w*|"
                       r"duygusuz|tekduze|duz oku|tonunu degistirme|tereddutsuz|es ver|es birak|"
                       r"bekle|duraksama\w*|soluksuz|tek nefeste|alay\w*|saka\w*|sert\w*|ofke\w*|"
                       r"fisil\w*|bagir\w*|haykir\w*|hickir\w*|taklit et|sesini degistir)\b")


def _words(line, speaker):
    """Strip only a verified form of address, never qualifiers in the sentence."""
    parts = line["text"].strip(".?!… ").split(",")
    if len(parts) == 2:
        names = {plain(n) for n in (speaker["name"], *speaker.get("aliases", []))}
        for i, part in enumerate(parts):
            if re.sub(r" (?:bey|hanim|efendi|pasa)$", "", plain(part)) in names:
                return plain(parts[1-i])
    return plain(line["text"])


def _intent(line, speaker, hidden):
    requested = line.get("notices")
    if requested == "miss":
        return None
    question = line["text"].rstrip().endswith("?")
    words = _words(line, speaker)
    # With no writer signal, require a direct check or a clear offer of support.
    if not requested:
        if question and _CHECK.fullmatch(words):
            requested = "probe"
        elif words in _SUPPORT:
            requested = "comfort"
        elif not question and words in _TACT:
            requested = "tact"
    if requested == "probe" and question:
        return "verify" if hidden == "deception" else "probe"
    if requested == "comfort" and hidden in ("fear", "sorrow", "shame", "worry"):
        return "comfort"
    if requested == "tact" and not question:
        return "tact"
    return None


def _pair(a, b, cast, members, beat):
    if (not radio_dialogue._pair(a, b) or b.get("undertone") or b.get("subtext")
            or b.get("trust", {}).get("event") or b.get("insight", {}).get("kind") not in (None, "curious", "theory")
            or b.get("emotion") not in (None, "worry", "doubt")
            or (beat and (beat["emotion"] not in ("worry", "doubt") or beat["stage"] != "begin"))
            or a["text"].rstrip().endswith(("…", "...", "–", "—"))
            or radio_emotion._time_cut(b) or "!" in b["text"]):
        return False
    for line, other in ((a, b), (b, a)):
        cue = plain(line["direction"])
        if (line["action_frame"] != "present" or line.get("space") == "telephone" or line["pause_ms"] < 0
                or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))
                or _OVERRIDE.search(cue) or radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue)
                or radio_address.listener(line, cast, members) != other["speaker"]):
            return False
    return not radio_turns.FAST.search(plain(b["direction"]))


def _responses(lines, replies, beats):
    for j, reply in enumerate(replies):
        if reply:
            yield reply.kind
        elif j:
            yield play(lines[j-1], lines[j], beats[j-1], beats[j])
        else:
            yield None


def prepare(script, *, planner, sources=None):
    """Freeze a local acting choice after the story, trust and knowledge passes."""
    if script.get("perception_style") != STYLE or script.get("subtext_style") != radio_subtext.STYLE:
        return
    cast = script["cast"]
    frames = radio_context.frames(script)
    count = 0
    for scene, beats in zip(script["scenes"], planner(script), strict=True):
        if sources is None:
            for line in scene["lines"]:
                line.pop("perception", None)
        lines = [dict(t, action_frame=next(frames)) for t in scene["lines"]]
        first = count
        count += len(lines)
        if scene.get("space") == "telephone" or not any(t.get("undertone") for t in lines):
            continue
        members = {t["speaker"] for t in lines if t.get("speaker") in cast and t.get("perspective", "scene") == "scene"}
        local, replies, entries, waits = radio_exchange.score(lines, beats, script)

        responses = list(_responses(local, replies, beats))
        for i in range(1, len(lines)):
            a, b = local[i-1:i+1]
            # A late check-in only updates its immediate listener. Leave
            # existing staging and unrelated conversations intact.
            if sources is not None and (first+i not in sources or any(
                    b.get(k) for k in ("perception", "physical_beat", "listening", "sound_reply",
                                       "sound_beat", "projection", "pace_turn", "turn_return", "hurt"))):
                continue
            if (not a.get("undertone") or waits[i-1] or waits[i] or entries[i] not in (None, "press")
                    or (i+1 < len(lines) and entries[i+1] == "cut_in")
                    or not _pair(a, b, cast, members, beats[i])
                    or not radio_subtext.reading(a, script, beats[i-1], response=responses[i-1], entry=entries[i-1])):
                continue
            kind = _intent(b, cast[a["speaker"]], a["undertone"])
            if not kind or responses[i] not in (None, "check", "probe", "offer", "steady"):
                continue
            scene["lines"][i]["perception"] = {"kind": kind, "source": first+i}


def reading(line, script):
    if script.get("perception_style") == STYLE:
        return READINGS.get((line.get("perception") or {}).get("kind"))
