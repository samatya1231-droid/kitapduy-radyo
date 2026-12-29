"""Scene context and turning points. All indices refer to the original spoken lines."""
import re
from pathlib import Path

from radio_actions import words

STORIES = Path(__file__).resolve().parent / "stories"
PERIODS = ("horse_age", "modern", "unknown")
TONES = ("danger", "intimate", "inquiry", "street", "neutral")
# The acoustic palette is constrained before any model suggestion is considered.
TURNS = (
    ("impact", r"\b(?:carpmam|carptim|sacildi|yere dustu|kirildi|kapi carpildi)\b",
     ("pause", "soften")),
    ("doubt", r"\b(?:nasil (?:cikmis|girmis|olmus|mumkun|kurtulmus|olabilir)\w*|nereye kaybol\w*|"
              r"peki (?:kim|neden)|iyi de (?:nasil|kim)|hic dusmedim)\b",
     ("question", "pause", "soften")),
    ("discovery", r"\b(?:aklima takildi|takildi aklima?|birden (?:anladim|fark ettim)|o an anladim|"
                  r"iste o (?:an|anda)|nihayet anladim|gercegi anladim|farkina vardim|gozume ilisti)\b",
     ("deduction", "soften", "pause")),
    ("loss", r"\b(?:ozledim|oleli|yildir bostu|yillardir bos|hatirladim|eski gunlerdeki gibi|"
            r"son kez gordum|bir daha goremedim)\b",
     ("returning", "soften", "pause")),
    ("stillness", r"\b(?:sonra durdum|cit cikmadi|sessizlik oldu|sessizlik coktu|nefesimi tuttum|"
                  r"ses bile gelmemisti|derin bir sessizlik|herkes sustu)\b",
     ("pause", "soften")),
    ("clue", r"\b(?:bir kenara yazdim|altini cizdim|kilitlemis|iceriden kilitliydi|hicbir iz yoktu)\b",
     ("soften", "pause")),
)


_AUDIBLE = (
    ({"knock", "door_knock"}, {"kapi calindi", "kapi caldi", "kapiya vuruldu"}),
    ({"door_open"}, {"kapi acildi", "kapiyi acti", "kapiyi actim"}),
    ({"door_close"}, {"kapi kapandi", "kapiyi kapatti", "kapiyi kapattim"}),
    ({"telephone"}, {"telefon caldi", "telefon caliyordu"}),
)


def adaptation(script):
    """Flag listening candidates, without rewriting dialogue or sending it anywhere."""
    result = []
    base = 0
    for scene in script["scenes"]:
        lines = scene["lines"]
        modes = ["narration" if l.get("speaker") == "N" else l.get("perspective","scene") for l in lines]
        spoken = [words(l["text"]).split() for l in lines]
        total = sum(map(len, spoken))
        narr = sum(len(w) for w,m in zip(spoken, modes) if m == "narration")
        players = {l.get("speaker") for l,m in zip(lines, modes) if m == "scene"}
        checks = []
        if len(players) > 1 and total >= 80 and narr/total >= .55:
            idx = max((i for i,m in enumerate(modes) if m=="narration"),key=lambda i:len(spoken[i]))
            checks.append(dict(line=base+idx+1, reason="long_narration"))
        for i, (line, mode, phrase) in enumerate(zip(lines, modes, spoken, strict=True)):
            if (mode != "narration" or line.get("action_frame") == "reported"
                    or "?" in line["text"] or not phrase):
                continue
            around = [j for j in (i-1, i+1) if 0 <= j < len(lines) and modes[j] == "scene"]
            nearby = {line.get("before"), line.get("during"), line.get("after")}
            for j in around:
                nearby.add(lines[j].get("after" if j < i else "before"))
            if any(nearby & cues and " ".join(phrase) in texts for cues,texts in _AUDIBLE):
                checks.append(dict(line=base+i+1, reason="audible_action"))
            elif len(phrase)>=4 and any(spoken[j] == phrase for j in around):
                checks.append(dict(line=base+i+1, reason="same_words"))
        result.append(dict(scene=len(result)+1, words=total, narration_words=narr, checks=checks))
        base += len(lines)
    return result


def period(script):
    """Only use a date grounded in the opening, an explicit setting, or strong period evidence."""
    if script.get("period") in PERIODS:
        return script["period"]
    origin = script.get("series_cast", "")
    opening = ""
    if isinstance(origin, str) and re.fullmatch(r"kadrolar/[^/\\:]+\.json", origin):
        path = (STORIES / Path(origin).with_suffix(".txt").name).resolve()
        if path.parent == STORIES.resolve() and path.is_file():
            try:
                with path.open("r", encoding="utf-8-sig") as source:
                    opening = source.read(650)
            except (OSError, UnicodeError):
                pass
    lines = [line["text"] for scene in script["scenes"] for line in scene["lines"]]
    start = words(opening + " " + " ".join(lines[:3]))
    story = words(" ".join(lines))
    dated = re.search(r"\b(1[6-9]\d\d|20\d\d) (?:yili\w*|senesi\w*|bahari\w*|kisi\w*|sonbahari\w*|"
                      r"ilkbahari\w*|yazi\w*|ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik)\b", start)
    if re.search(r"\b(?:cep telefonu\w*|akilli telefon\w*|internet\w*|e posta|bilgisayar\w*|mesaj atti\w*)\b", story):
        return "modern"
    if dated:
        year = int(dated[1])
        return "horse_age" if year < 1910 else "modern" if year >= 1945 else "unknown"
    if re.search(r"\b(?:fayton\w*|at arabasi\w*|gaz lambasi\w*|arabacilar)\b", story):
        return "horse_age"
    return "unknown"


def turning_point(text):
    plain = words(text)
    if re.search(r"\b(?:sanki|keske|eger|belki de|olsaydi|olmasaydi)\b", plain):
        return None
    for name, pattern, options in TURNS:
        match = re.search(pattern, plain)
        if match:
            return name, match, options
    return None


def choices(table):
    """A compact answer key, distinct from free additional Foley proposals."""
    questions = {}
    for item in table:
        scene = item.get("scene", 1)
        questions.setdefault(f"S{scene}", TONES)
        if item.get("hint"):
            questions[f"F{item['id']}"] = ("near", "far", "approach", "away", "pass", "skip")
        turn = turning_point(item["text"])
        if turn:
            questions[f"T{item['id']}"] = turn[2]
    return questions


def bind_choices(obj, table, links, result):
    reads = obj.get("reads")
    if not isinstance(reads, dict):
        return
    allowed = choices(table)
    result["scenes"], result["turns"] = [], []
    for key, options in allowed.items():
        choice = reads.get(key)
        if choice not in options:
            continue
        n = int(key[1:])
        if key.startswith("S"):
            result["scenes"].append({"scene": n, "tone": choice})
            continue
        item = table[n-1]
        line, anchor = links[n]
        if key.startswith("F"):
            result["effects"].insert(0, dict(line=line, quote=anchor, cue=item["hint"], distance=choice))
        else:
            kind, match, _ = turning_point(item["text"])
            result["turns"].append(dict(line=line, kind=kind, phrase=match[0], choice=choice))
