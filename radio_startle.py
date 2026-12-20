"""React to an audible, unexpected cue once. Never infer an impact from spoken words."""
import re

import radio_context
from radio_reaction import plain

STYLE = "sound-reaction-v1"
KINDS = ("listen", "startle", "none")
NAMES = {"knock": "Kapı vuruşu", "glass_break": "Cam kırılması", "thunder": "Gök gürültüsü"}
LABELS = {"listen": "Kulak kesiliyor", "startle": "İrkilip toparlanıyor"}
GUIDE = (
    "\nYalnız kaynakta o anda duyulan beklenmedik ses için tepki yaz. Kapı vuruşu knock, cam kırılması "
    "glass_break, gök gürültüsü thunder. Bardak bırakmak glass_set. Sesi bir kez yerleştir. "
    "Konuşanın sözü bölünürse during kullan ve iki kısa cümle arasına doğal bir durak koy. "
    "Dinleyen oyuncunun repliğinde sound_reaction=listen veya irkilirse startle seç. "
    "Tepki aynı repliğin during sesine, before=knock vuruşuna veya önceki repliğin after sesine bağlıdır. "
    "Sesi çıkaran kişiye, anıya veya beklenen sese tepki ekleme. Diğer durumlarda null bırak."
)
_NO = re.compile(r"\b(?:aldirma\w*|umursama\w*|irkilme\w*|duraksama\w*|tepki verme\w*|"
                 r"istifini bozma\w*|ara vermeden|hic durmadan|sesini degistirme|beklenen|"
                 r"bekledigin|taklit\w*|sanki|gibi|hatirla\w*|hayal\w*|fisild\w*)\b")
_SELF = re.compile(r"\b(?:kapiyi caldim|kapiya vurdum|cami kirdim|bardagi kirdim|"
                   r"kapiya vur(?:arak|up)?|kapiyi cal(?:arak|ip)?|cami kir(?:arak|ip)?)\b")
_LISTEN = re.compile(r"\b(?:kulak kesil\w*|sese don\w*|kapiya don\w*|sesi dinle\w*|ansizin|birdenbire)\b")
_STARTLE = re.compile(r"\b(?:irkil\w*|saskinlikla sicra|urper\w*)\b")
_CUES = {
    ("listen", True): "İki cümle arasında bir an dinle, sonra kaldığın yerden sürdür.",
    ("startle", True): "Durakta hafif irkil, sonraki söze şaşkın girip toparlan.",
    ("listen", False): "Bir an kulak kesil, dikkatini toplayıp konuş.",
    ("startle", False): "Bir an irkil, ilk söze şaşkın girip hemen toparlan.",
}


def prepare(script):
    if script.get("reaction_style") != STYLE:
        return
    import radio_emotion

    frames = radio_context.frames(script)
    for scene in script["scenes"]:
        last = -3
        prev_frame = None
        for i, line in enumerate(scene["lines"]):
            line.pop("sound_beat", None)
            prior = scene["lines"][i-1] if i else {}
            prior_frame, prev_frame = prev_frame, next(frames)
            kind = line.get("sound_reaction")
            if (kind == "none" or prev_frame == "reported" or line.get("speaker") in ("N", None)
                    or line.get("perspective", "scene") != "scene" or scene.get("space") == "telephone"
                    or line.get("physical_beat") or line.get("projection")
                    or line.get("music_cue", "none") != "none"
                    or min(line.get("pause_ms", 0), prior.get("pause_ms", 0)) < 0):
                continue
            candidates = [(slot, source[slot]) for slot, source in (
                ("after", prior), ("before", line), ("during", line)) if source.get(slot) in NAMES]
            if len(candidates) != 1:
                continue
            slot, cue = candidates[0]
            if (slot == "after" and (prior_frame == "reported" or line.get("before", "none") != "none"
                                     or prior.get("perspective") == "inner")):
                continue
            direction = plain(radio_emotion._parts(line, script)[1])
            if (_NO.search(direction) or _SELF.search(direction) or _SELF.search(plain(line["text"]))
                    or (slot == "after" and prior.get("speaker") == line["speaker"]
                        and _SELF.search(plain(prior["text"])))):
                continue
            if kind not in KINDS:
                if i-last < 3:
                    continue
                if _STARTLE.search(direction) or cue == "glass_break":
                    kind = "startle"
                elif _LISTEN.search(direction):
                    kind = "listen"
                else:
                    continue
            if slot == "during" and not re.search(r"[.!?…;,]\s+\S", line["text"]):
                continue
            line["sound_beat"] = {"kind": kind, "slot": slot, "cue": cue}
            last = i


def instruction(original, script):
    if script.get("reaction_style") != STYLE:
        return None
    beat = original.get("sound_beat") or {}
    return _CUES.get((beat.get("kind"), beat.get("slot") == "during"))


def mark(script, rows, lines):
    """Check the final edited cue again before reserving any space on the dry track."""
    if script.get("reaction_style") != STYLE:
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        beat = line.get("sound_beat")
        if (not isinstance(beat, dict) or beat.get("kind") not in LABELS or beat.get("cue") not in NAMES
                or row["mode"] != "scene" or row.get("_overlap") or row.get("_intentional")
                or row.get("space") == "telephone" or row.get("action_frame") == "reported"):
            continue
        slot = beat.get("slot")
        if slot not in ("before", "during", "after"):
            continue
        source = rows[i-1] if slot == "after" and i else row
        if (source.get(slot) != beat["cue"] or source["scene"] != row["scene"]
                or source.get("action_frame") == "reported"
                or (slot == "after" and (not i or row["before"] != "none" or source.get("_overlap")))
                or (slot == "before" and beat["cue"] != "knock")):
            continue
        row["_sound_beat"] = {"slot": slot, "kind": beat["kind"], "cue": beat["cue"]}
        row["_projected"] = row["_keep_air"] = True


def _inside(row, line, base):
    """Use only a real break with speech on both sides, never an estimated turn."""
    import numpy as np

    import radio_pause
    from radio_score import SR

    a, b = row["start_frame"], row["end_frame"]
    if row.get("boundary") not in ("tek", "ayrı") or b-a < SR:
        return
    points = list(re.finditer(r"[.!?…;,]\s+(?=\S)", line["text"]))
    if not points:
        return
    marks = row.get("_word_frames")
    bounds = []
    for point in points:
        index = len(plain(line["text"][:point.start()]).split())
        if marks and 0 < index < len(marks):
            bounds.append((marks[index-1][1], marks[index][0]))
    candidates = []
    for lo, hi in radio_pause._pauses(base[a:b, 0], margin=65):
        if marks:
            lo, hi = max(((max(lo, left), min(hi, right)) for left, right in bounds),
                         key=lambda span: span[1]-span[0], default=(0, 0))
            if hi-lo < round(.15*SR):
                continue
        elif min(abs((lo+hi)/2-(b-a)*p.start()/len(line["text"])) for p in points) > .21*(b-a):
            continue
        quiet = base[a+lo:a+hi]
        # Check both channels, including the exact splice, on a noisy dry track.
        mid = len(quiet)//2
        if (np.max(abs(quiet)) >= .009 or np.max(np.mean(quiet**2, axis=0)) >= .0025**2
                or np.max(np.mean(quiet[mid-SR//50:mid+SR//50]**2, axis=0)) >= .0025**2
                or np.max(abs(base[a+lo-SR//4:a+lo, 0])) < .015
                or np.max(abs(base[a+hi:a+hi+SR//4, 0])) < .015):
            continue
        candidates.append((hi-lo, a+lo, a+hi))
    if candidates:
        _, left, right = max(candidates)
        return left, right


def plan(rows, lines, base, gaps):
    """All edits are insertions. A protected gap or an existing entrance wins."""
    import numpy as np

    from radio_score import SR

    ms = SR//1000
    for i, row in enumerate(rows):
        beat = row.get("_sound_beat")
        if not beat or row.get("action_frame") == "reported":
            continue
        slot = beat["slot"]
        source = rows[i-1] if slot == "after" else row
        if source.get(slot) != beat["cue"] or source.get("action_frame") == "reported":
            continue
        if slot == "during":
            span = _inside(row, lines[i], base)
            if not span:
                continue
            left, right = span
        else:
            if i and (rows[i-1]["scene"] != row["scene"] or rows[i-1]["group"] == row["group"]):
                continue
            left, right = rows[i-1]["end_frame"] if i else 0, row["start_frame"]
            if right-left < 60*ms or np.max(abs(base[left:right])) >= .0001:
                continue
        if any(not (right <= g.left or left >= g.right) for g in gaps):
            continue
        target = {"knock": 1150, "glass_break": 780, "thunder": 650}[beat["cue"]]
        if beat["kind"] == "startle":
            target += 90
        extra = min(1000*ms, max(0, target*ms-(right-left)))
        row["_sound_window"] = left, right
        if extra:
            yield row["line"], left, right, extra


def place(rows, remap):
    """Resolve the effect and the actor's return on the same edited sample clock."""
    from radio_score import SR

    ms = SR//1000
    for row in rows:
        beat = row.pop("_sound_beat", None)
        window = row.pop("_sound_window", None)
        if not beat or not window:
            continue
        left, right = map(remap, window)
        if beat["slot"] == "during":
            at = left+55*ms
            row["_during_frame"] = at
        elif beat["slot"] == "before":
            at = max(left, right-1120*ms)
            row["_knock_at"] = at
        else:
            at = left+80*ms
        row["reaction"] = dict(beat, pause_ms=round((right-left)/ms), return_ms=round((right-at)/ms))
        row["_attention"] = at, right


def stamp(rows, offset):
    """Annotate the acting beat in master time. The effect already has its own event."""
    from radio_score import SR

    for row in rows:
        if "_attention" in row:
            at, resume = row["_attention"]
            row["reaction"].update(sound_ms=offset+round(at*1000/SR), resume_ms=offset+round(resume*1000/SR))


def turn(row, frames, pan):
    """Briefly aim the head at the source, without changing the seat or voice pitch."""
    import numpy as np

    from radio_score import SR
    from radio_space import DOOR_SIDE

    at, resume = row["_attention"]
    t = frames+row["start_frame"]
    attack = np.clip((t-at-.085*SR)/(.24*SR), 0., 1.)
    release = np.clip((resume+.55*SR-t)/(.55*SR), 0., 1.)
    weight = np.sin(np.minimum(attack, release)*np.pi/2)**2
    target = DOOR_SIDE if row["reaction"]["cue"] == "knock" else .22
    return pan+(.43*weight)*(target-pan), 10**(-.85*weight/20)
