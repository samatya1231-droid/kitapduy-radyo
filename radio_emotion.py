"""Scene-local acting continuity. No calls to a writer or voice service."""

import re

from pilot_gemini import extract_local_direction
from radio_profiles import EMOTIONS
from radio_reaction import plain


# Prefer an authored turn. For older scripts only interpret clear acting cues,
# never a feeling mentioned by a character in the dialogue itself.
CUES = (
    ("fear", r"urk|urkmus|dehsetle|korkuyla|korku(yu|nu)?|korkarak|korkmus|panikle"),
    ("anger", r"ofke(li|yle|len|ni)?|sinirlen|kizgin(la|likla)?|hiddetlen|huysuz"),
    ("sorrow", r"huzun(le|len|lu)?|keder(le|li)?|uzgun|kirgin|sesin kirilsin"),
    ("shame", r"mahcup|utanarak|utancla|pisman(sin)?|utan|ozur dile"),
    ("worry", r"endise(li|yle|len|ni)?|kaygi(li|yla|ni)?|tedirgin|telas(li|la|i)?|sabirsiz"),
    ("doubt", r"tereddut(le| et)?|kararsiz|karar veremeyip|emin olamayip|cekinerek|anlamaya calis"),
    ("urgency", r"acele et|telaslan|aceleyle|aciliyetle|acil bir emir"),
    ("surprise", r"saskin(likla)?|sasir(ip|arak)?|inanamayarak|inanmak iste"),
    ("joy", r"sevin(c|cle|erek)?|sevincini|neseyle|mutlulukla|gulerek|memnun ol"),
    ("resolve", r"kararlilikla|kararli|ciddiles|ciddi bir teklife gec|kesin karar|sakayi birak(ip)?"),
)
RELEASE = re.compile(r"\b(?:rahatla|rahatlayarak|rahatlayip|rahatlikla|sakinles|yat(is|istiktan sonra)|"
                     r"gerilimi birak|kendini toparla|kendini toparlarken|icine su serpilsin)\b")
MASK = re.compile(r"\b(?:sakla|saklamaya|belli etme|bastir|gizle|gizlemeye|belli etmeden)\b")
GROW = re.compile(r"\b(?:sabirsiz|giderek|arttir|daha da|sonunda urk|sabrin tuken|iyice|artik daha)\b")
PEAK = re.compile(r"\b(?:panikle|haykir|feryat et|patla|dehsetle|korkuyla hizlansin)\b")
ALARM = re.compile(r"^(?:cabuk|kos|hemen|yardim edin|acele et)\b")

# Compact, playable cues, rather than a number or another actor's spoken words.
FEELING = {
    "worry": ("Kaygı", "Kaygını"), "fear": ("Korku", "Korkunu"),
    "anger": ("Öfke", "Öfkeni"), "sorrow": ("Hüzün", "Hüznünü"),
    "shame": ("Mahcubiyet", "Mahcubiyetini"), "joy": ("Sevinç", "Sevincini"),
    "surprise": ("Şaşkınlık", "Şaşkınlığını"), "urgency": ("Telaş", "Telaşını"),
    "resolve": ("Kararlılık", "Kararlılığını"), "doubt": ("Tereddüt", "Tereddüdünü"),
    "relief": ("Rahatlama", "Rahatlamanı"),
}
STAGE = {"held": "gizli", "begin": "başlıyor", "rise": "artıyor", "peak": "dorukta",
         "carry": "sürüyor", "release": "çözülüyor"}


def _hint(cue):
    if not MASK.search(cue) and re.search(r"\b(?:degil|konusma|yansitma|oynama|ekleme|olmadan)\b", cue):
        return None
    return next((kind for kind, pattern in CUES if re.search(rf"\b(?:{pattern})\b", cue)), None)


def _parts(line, script):
    role = (script.get("cast") or {}).get(line.get("speaker")) or {}
    override = (script.get("performance") or {}).get(line.get("character"))
    if override:
        role = dict(role, delivery=override)
    full = line.get("direction", "")
    if (not isinstance(role, dict) or not role.get("delivery")
            or not full.startswith(role["delivery"].strip().rstrip(".")+". ")):
        return "", full
    return role["delivery"], extract_local_direction(full, role)


def _step(line, previous, first, script):
    delivery, intention = _parts(line, script)
    cue = plain(intention)
    authored = line.get("emotion") if line.get("emotion") in EMOTIONS else None
    if authored == "neutral":
        return None
    hint = _hint(cue)
    prior = previous and previous["emotion"]
    kind = authored or hint
    source = "script" if authored else "direction"
    held = MASK.search(cue)
    if not kind and first and MASK.search(plain(delivery)):
        kind = _hint(plain(delivery))
        held = bool(kind)
        source = "delivery"
    # Distinguish the urgent instruction from the underlying fear motivating it.
    alarm = bool(ALARM.match(plain(line.get("text"))) and "!" in line.get("text", ""))
    if not authored and not kind and alarm:
        kind = prior if prior in ("fear", "worry", "anger") else "urgency"
        source = "exclamation"
    release = authored == "relief" or (not authored and RELEASE.search(cue))
    if release:
        kind = (hint if authored == "relief" else kind) or prior or "relief"
        stage = "release"
    elif not kind and not prior:
        return None
    elif held:
        kind, stage = kind or prior, "held"
    elif (alarm or PEAK.search(cue)) and (kind or prior) in ("fear", "worry", "anger", "urgency"):
        kind, stage = kind or prior, "peak"
    elif prior and (GROW.search(cue) or (prior == "worry" and kind == "fear")):
        kind, stage = kind or prior, "rise"
    elif kind and kind != prior:
        stage = "begin"
    else:
        if not kind:
            source = "memory"
        kind = kind or prior
        stage = "held" if previous["stage"] == "held" and not authored and not hint else "carry"
    return dict(emotion=kind, stage=stage, source=source)


def plan(lines, script):
    """Build each actor's arc before the scene is split into separate API takes."""
    memory = {}
    seen = set()
    beats = []
    for line in lines:
        key = line.get("speaker") or line.get("character")
        if not key or key == "N" or line.get("perspective", "scene") != "scene":
            beats.append(None)
            continue
        beat = _step(line, memory.get(key), key not in seen, script)
        seen.add(key)
        memory[key] = beat if beat and beat["stage"] != "release" else None
        beats.append(beat)
    return beats


def note(beat):
    kind, stage = beat["emotion"], beat["stage"]
    noun, obj = FEELING[kind]
    if stage == "release":
        return "İlk sözü tut, sona doğru gevşe."
    if stage == "held":
        return f"{obj} yalnız son hecede hafifçe sezdir."
    if stage == "rise":
        return f"{noun} son söze doğru daha çok duyulsun."
    if stage == "peak":
        return f"{obj} ilk söze yükle. Bağırmadan net kal."
    if stage == "carry":
        return f"{noun} hâlâ içinde. Aynı tınıyla sürdür."
    return f"{noun} sesine yeni giriyor."


def coach(lines, script):
    result = []
    for line, beat in zip(lines, plan(lines, script), strict=True):
        direction = line["direction"]
        delivery, _ = _parts(line, script)
        # A legacy cast card can include a temporary instruction like
        # "hide your worry". Do not re-impose it after the reveal.
        if (line.get("speaker") != "N" and line.get("perspective", "scene") == "scene"
                and delivery and (not beat or beat["stage"] != "held")):
            prefix = delivery.strip().rstrip(".") + ". "
            if direction.startswith(prefix) and len(direction) > len(prefix):
                sentences = re.split(r"(?<=[.!?])\s+", prefix.strip())
                direction = " ".join([s for s in sentences if not (MASK.search(plain(s)) and _hint(plain(s)))]
                                     + [direction[len(prefix):]])
        if beat:
            cue = note(beat)
            if len(direction) + len(cue) >= 250:
                cue = FEELING[beat["emotion"]][0] + " " + STAGE[beat["stage"]] + "."
            if len(direction) + len(cue) < 250:
                direction += " " + cue
        result.append(dict(line, direction=direction))
    return result


def mark(rows, script):
    beats = [beat for scene in script["scenes"] for beat in plan(scene["lines"], script)]
    for row, beat in zip(rows, beats, strict=True):
        if beat:
            row["acting"] = beat


def events(rows, offset):
    for row in rows:
        if "acting" in row:
            yield dict(line=row["line"], when="acting", start_ms=row["start_ms"] + offset,
                       end_ms=row["end_ms"] + offset, **row["acting"])
