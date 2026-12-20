"""React to an audible, unexpected cue once. Never infer an impact from spoken words."""
import re

import radio_context
import radio_habits
from radio_reaction import plain

LEGACY_STYLE = "sound-reaction-v1"
STYLE = "sound-reaction-v2"
KINDS = ("natural", "listen", "startle", "none")
NAMES = {"knock": "Kapı vuruşu", "glass_break": "Cam kırılması", "thunder": "Gök gürültüsü"}
LABELS = {"listen": "Kulak kesiliyor", "startle": "İrkilip toparlanıyor"}
GUIDE = (
    "\nYalnız kaynakta o anda duyulan beklenmedik ses için tepki yaz. Kapı vuruşu knock, cam kırılması "
    "glass_break, gök gürültüsü thunder. Bardak bırakmak glass_set. Sesi bir kez yerleştir. "
    "Konuşanın sözü bölünürse during kullan ve iki kısa cümle arasına doğal bir durak koy. "
    "Beklenmedik sesi duyan oyuncuya sound_reaction=natural ver, speech.surprise özelliğini gözet. "
    "Kaynak o anda özellikle dinlediğini veya irkildiğini söylüyorsa listen veya startle ile belirt. "
    "Aynı sesi karşısındaki de duyduysa ilk cevabında etkiyi hafifçe sürdür, sesi veya sözü tekrarlama. "
    "Tepki aynı repliğin during sesine, before=knock vuruşuna veya önceki repliğin after sesine bağlıdır. "
    "Tepki vermeyen veya duymayan kişiye none yaz. Sesi çıkaran kişiye, anıya veya beklenen sese "
    "tepki ekleme. Diğer durumlarda null bırak."
)
_NO = re.compile(r"\b(?:aldirma\w*|umursama\w*|irkilme\w*|duraksama\w*|tepki verme\w*|"
                 r"istifini bozma\w*|ara vermeden|hic durmadan|sesini degistirme|beklenen|"
                 r"bekledigin|taklit\w*|sanki|gibi|hatirla\w*|hayal\w*|fisild\w*)\b")
_SELF = re.compile(r"\b(?:kapiyi caldim|kapiya vurdum|cami kirdim|bardagi kirdim|"
                   r"kapiya vur(?:arak|up)?|kapiyi cal(?:arak|ip)?|cami kir(?:arak|ip)?)\b")
_LISTEN = re.compile(r"\b(?:kulak kesil\w*|sese don\w*|kapiya don\w*|sesi dinle\w*|ansizin|birdenbire)\b")
_STARTLE = re.compile(r"\b(?:irkil\w*|saskinlikla sicra|urper\w*)\b")
_CALM = re.compile(r"\b(?:sogukkanli(?:ligini koru|ca)?|sakin kal|sakinligini koru|telaslanmadan)\b")
_AWAY = re.compile(r"\b(?:duymadi\w*|duymadan|duymuyor\w*|sagir|kulaklarini kapat\w*|"
                   r"(?:disaridan|uzaktan|yan odadan|kapinin (?:ardindan|otesinden)) "
                   r"(?:seslen|konus|cevap)\w*|iceri (?:gir\w*|gel\w*))\b")
_CUES = {
    ("listen", True): "İki cümle arasında bir an dinle, sonra kaldığın yerden sürdür.",
    ("startle", True): "Durakta hafif irkil, sonraki söze şaşkın girip toparlan.",
    ("listen", False): "Bir an kulak kesil, dikkatini toplayıp konuş.",
    ("startle", False): "Bir an irkil, ilk söze şaşkın girip hemen toparlan.",
}
# During a line, entering after a sound, and replying to the other actor.
# A reply carries the feeling without performing the initial impact again.
_READINGS = {
    "soğukkanlı": ("Durakta sesi tart, sakin ve net sürdür.",
                   "Sesi fark et, sakince söze gir.",
                   "Sesi duydun. Telaşsız, net cevap ver."),
    "temkinli": ("Durakta dinle, sonraki sözü tartarak söyle.",
                 "Önce dinle, ilk sözü dikkatle seç.",
                 "Hâlâ dinlerken temkinli cevap ver."),
    "kolay irkilir": ("Durakta hafif irkil, ilk sözde toparlan.",
                      "Bir an irkil, ilk söze girerken toparlan.",
                      "İlk sözde ürküntünün izi kalsın, sonra toparlan."),
}
TRAITS = {"soğukkanlı": "Sakin kalıyor", "temkinli": "Dikkatle dinliyor", "kolay irkilir": "İrkilip toparlanıyor"}
REPLIES = {"soğukkanlı": "Sakin cevap", "temkinli": "Temkinli cevap", "kolay irkilir": "Ürkek başlangıç"}


def label(beat):
    return TRAITS.get(beat.get("manner"), LABELS.get(beat.get("kind"), ""))


def _manner(script, line, direction, kind):
    if script.get("reaction_style") != STYLE:
        return None
    actor = (script.get("cast") or {}).get(line["speaker"]) or {}
    trait = radio_habits.surprise(actor)
    # A specific acting instruction always outranks the standing habit.
    if kind == "startle" or (kind != "listen" and _STARTLE.search(direction)):
        return trait if trait == "kolay irkilir" else None
    if _CALM.search(direction):
        return "soğukkanlı"
    if kind == "listen" and trait == "kolay irkilir":
        return None
    return trait


def _reply(script, members, prior, line, direction, frame):
    """Only one immediately adjacent, identifiable listener can carry a shared beat."""
    from radio_address import listener
    from radio_emotion import _time_cut

    beat = prior.get("sound_beat")
    if (not beat or frame != "present" or prior["speaker"] == line["speaker"]
            or prior.get("pause_ms", 0) > 700 or prior.get("after", "none") != "none"
            or any(line.get(k, "none") != "none" for k in ("before", "during", "after"))
            or any(line.get(k) for k in ("undertone", "subtext", "insight", "perception", "notices"))
            or line.get("emotion") not in (None, "neutral", "fear", "worry", "doubt")
            or _time_cut(line)
            or line.get("movement") in ("enter_room", "leave_room", "next_room", "behind_door", "far")):
        return
    # Don't carry a noise through a monologue or into an unrelated group.
    tail = prior["text"]
    if beat["slot"] == "during":
        tail = re.split(r"[.!?…;,]\s+", tail, maxsplit=1)[-1]
    cast = script.get("cast") or {}
    if (len(tail.split()) > 10 or listener(prior, cast, members) != line["speaker"]
            or listener(line, cast, members) != prior["speaker"]):
        return
    manner = _manner(script, line, direction, line.get("sound_reaction"))
    if manner:
        line["sound_reply"] = {"cue": beat["cue"], "manner": manner}


def prepare(script):
    if script.get("reaction_style") not in (STYLE, LEGACY_STYLE):
        return
    import radio_emotion

    frames = radio_context.frames(script)
    modern = script["reaction_style"] == STYLE
    for scene in script["scenes"]:
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") in (script.get("cast") or {})
                   and t.get("perspective", "scene") == "scene"}
        last = -3
        prev_frame = None
        for i, line in enumerate(scene["lines"]):
            line.pop("sound_beat", None)
            line.pop("sound_reply", None)
            prior = scene["lines"][i-1] if i else {}
            prior_frame, prev_frame = prev_frame, next(frames)
            kind = line.get("sound_reaction")
            if (kind == "none" or prev_frame == "reported" or line.get("speaker") in ("N", None)
                    or line.get("perspective", "scene") != "scene" or scene.get("space") == "telephone"
                    or line.get("physical_beat") or line.get("projection")
                    or line.get("music_cue", "none") != "none"
                    or min(line.get("pause_ms", 0), prior.get("pause_ms", 0)) < 0):
                continue
            direction = plain(radio_emotion._parts(line, script)[1])
            if (_NO.search(direction) or _SELF.search(direction) or _SELF.search(plain(line["text"]))
                    or (modern and (_AWAY.search(direction) or line.get("space") == "telephone"))):
                continue
            candidates = [(slot, source[slot]) for slot, source in (
                ("after", prior), ("before", line), ("during", line)) if source.get(slot) in NAMES]
            if (modern and not candidates and prior.get("sound_beat")
                    and not (i >= 2 and prior["sound_beat"]["slot"] == "after"
                             and scene["lines"][i-2]["speaker"] == line["speaker"]
                             and _SELF.search(plain(scene["lines"][i-2]["text"])))):
                _reply(script, members, prior, line, direction, prior_frame)
            if len(candidates) != 1:
                continue
            slot, cue = candidates[0]
            if (slot == "after" and (prior_frame == "reported" or line.get("before", "none") != "none"
                                     or prior.get("perspective") == "inner")):
                continue
            if (slot == "after" and prior.get("speaker") == line["speaker"]
                    and _SELF.search(plain(prior["text"]))):
                continue
            manner = _manner(script, line, direction, kind)
            if kind not in LABELS:
                if kind != "natural" and i-last < 3:
                    continue
                if _STARTLE.search(direction):
                    kind = "startle"
                elif manner and (kind == "natural" or cue == "glass_break" or _LISTEN.search(direction)
                                 or (slot == "during" and cue == "knock")):
                    kind = "startle" if manner == "kolay irkilir" else "listen"
                elif cue == "glass_break":
                    kind = "startle"
                elif kind == "natural" or _LISTEN.search(direction):
                    kind = "listen"
                else:
                    continue
            if slot == "during" and not re.search(r"[.!?…;,]\s+\S", line["text"]):
                continue
            line["sound_beat"] = {"kind": kind, "slot": slot, "cue": cue}
            if manner:
                line["sound_beat"]["manner"] = manner
            last = i


def instruction(original, script):
    if script.get("reaction_style") not in (STYLE, LEGACY_STYLE):
        return None
    beat = original.get("sound_beat") or {}
    if script["reaction_style"] == STYLE:
        reply = original.get("sound_reply") or {}
        if reply.get("manner") in _READINGS:
            return _READINGS[reply["manner"]][2]
        if beat.get("manner") in _READINGS:
            return _READINGS[beat["manner"]][0 if beat["slot"] == "during" else 1]
    return _CUES.get((beat.get("kind"), beat.get("slot") == "during"))


def mark(script, rows, lines):
    """Check the final edited cue again before reserving any space on the dry track."""
    if script.get("reaction_style") not in (STYLE, LEGACY_STYLE):
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        beat = line.get("sound_beat")
        if (row["mode"] != "scene" or row.get("_overlap") or row.get("_intentional")
                or row.get("space") == "telephone" or row.get("action_frame") == "reported"):
            continue
        reply = line.get("sound_reply")
        if i and script["reaction_style"] == STYLE and isinstance(reply, dict) and not beat:
            prior = rows[i-1]
            if (reply.get("manner") in REPLIES and reply.get("cue") in NAMES
                    and prior.get("_sound_beat", {}).get("cue") == reply["cue"]
                    and prior["scene"] == row["scene"] and prior["name"] != row["name"]
                    and not any(row.get(k, "none") != "none" for k in ("before", "during", "after"))):
                row["_sound_reply"] = reply
                row["_projected"] = row["_keep_air"] = True
            continue
        if not isinstance(beat, dict) or beat.get("kind") not in LABELS or beat.get("cue") not in NAMES:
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
        if script["reaction_style"] == STYLE and beat.get("manner") in _READINGS:
            row["_sound_beat"]["manner"] = beat["manner"]
        row["_projected"] = row["_keep_air"] = True


def _inside(row, line, base):
    """Use only a real break with speech on both sides, never an estimated turn."""
    import numpy as np

    import radio_pause
    from radio_score import SR

    a, b = row["start_frame"], row["end_frame"]
    marks = row.get("_word_frames")
    if b-a < SR:
        return
    if row.get("boundary") not in ("tek", "ayrı") and not (
            row.get("_sound_beat", {}).get("manner") and marks
            and len(marks) == len(plain(line["text"]).split())
            and 0 <= marks[0][0] < marks[-1][1] <= b-a):
        return
    points = list(re.finditer(r"[.!?…;,]\s+(?=\S)", line["text"]))
    if not points:
        return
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
        if beat.get("manner") == "soğukkanlı":
            target -= 140
        elif beat.get("manner") == "kolay irkilir":
            target += 260
        elif beat["kind"] == "startle":
            target += 90
        limit = 1300 if beat.get("manner") == "kolay irkilir" else 1000
        extra = min(limit*ms, max(0, target*ms-(right-left)))
        row["_sound_window"] = left, right
        if extra:
            yield row["line"], left, right, extra


def place(rows, remap):
    """Resolve the effect and the actor's return on the same edited sample clock."""
    from radio_score import SR

    ms = SR//1000
    for i, row in enumerate(rows):
        reply = row.pop("_sound_reply", None)
        if reply and i and "_attention" in rows[i-1]:
            prior = rows[i-1]
            # An answering voice can retain a trace of surprise. No second
            # effect, gap or head turn. Check the *edited* time between them.
            if (row.get("action_frame") != "reported" and 0 <= row["start_frame"]-prior["end_frame"] <= 800*ms
                    and 0 <= row["start_frame"]-prior["_attention"][1] <= 3600*ms):
                row["sound_reply"] = dict(reply, source_line=prior["line"])
        beat = row.pop("_sound_beat", None)
        window = row.pop("_sound_window", None)
        if not beat or not window:
            continue
        left, right = map(remap, window)
        if beat["slot"] == "during":
            at = left+55*ms
            row["_during_frame"] = at
        elif beat["slot"] == "before":
            lead = {"soğukkanlı": 980, "kolay irkilir": 1380}.get(beat.get("manner"), 1120)
            at = max(left, right-lead*ms)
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
    strength, speed, recovery = {
        "soğukkanlı": (.48, .30, .32), "temkinli": (.9, .22, .63), "kolay irkilir": (1.16, .14, .68)
    }.get(row["reaction"].get("manner"), (1., .24, .55))
    attack = np.clip((t-at-.085*SR)/(speed*SR), 0., 1.)
    release = np.clip((resume+recovery*SR-t)/(recovery*SR), 0., 1.)
    weight = strength*np.sin(np.minimum(attack, release)*np.pi/2)**2
    target = DOOR_SIDE if row["reaction"]["cue"] == "knock" else .22
    return pan+(.43*weight)*(target-pan), 10**(-.85*weight/20)


def reply_gain(row, frames):
    """Let the initial emphasis settle without moving the answering actor."""
    import numpy as np

    from radio_score import SR

    db = {"temkinli": -.7, "kolay irkilir": .85}.get(row["sound_reply"]["manner"], 0.)
    end = min(.53*SR, .7*len(frames))
    return 10**(db*np.cos(np.minimum(frames/max(1, end), 1.)*np.pi/2)**2 / 20)
