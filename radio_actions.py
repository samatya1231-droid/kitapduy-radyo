"""Small action sounds aligned to an approved performance. No network or extra dialogue."""
import re
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

import radio_floor
import radio_alignment
import radio_space
from radio_score import SR, apply_space_to_sfx, lay, seed
from radio_wordmarks import words

ROOT = Path(__file__).resolve().parent / "audio" / "actions"


def visible(text, start, end):
    """Reject negated, imagined and questioned actions in the same clause."""
    parts = re.findall(r"[^.?!;…]+[.?!;…]*", text)
    cursor = 0
    for part in parts:
        plain = words(part)
        right = cursor + len(plain)
        if cursor <= start < end <= right:
            if "?" in part:
                return False
            return not re.search(
                r"\b(?:diyelim|sanki|keske|eger|belki|hayal|dusundum|olabilir|hicbir|degil\w*|yoktu|"
                r"\w+(?:madi|medi|miyor|mamis|memis|mamislar|memisler|mayacak|meyecek|masaydi|meseydi)"
                r"(?:m|n|k|lar|ler|siniz|niz)?|\w+(?:saydi|seydi)(?:m|n|k|niz|lar|ler)?|"
                r"(?:ac|kapat|cek|vur|gir|cal|yuru|kos)(?:sa|se)(?:m|n|k)?|"
                r"\w+(?:mayi|meyi) (?:dusun\w*|planla\w*|iste\w*))\b", plain)
        if plain:
            cursor = right + 1
    return False


_BOOKS = (r"(?:(?P<count>iki|uc|dort|bes|2|3|4|5|birkac) (?:kitap|kitabi)|"
          r"kitaplar(?:i|im|ini|imiz|imi|imizi)?) "
          r"(?:elimden |elinden |kucagindan |kucagimdan )?"
          r"(?:birbir(?:ine|lerine) carp(?:arak|ip|ti ve) )?"
          rf"(?:(?P<target>{radio_floor.LANDING}) )?"
          r"(?:birbir(?:ine|lerine) carp(?:arak|ip|ti ve) )?"
          r"(?:sacildi|sacildilar|dustu|dustuler|dusurdu|dusurdum|dokuldu|yayildi|"
          r"duserken birbir(?:ine|lerine) carpti(?:lar)?)")
STACK = re.compile(r"\b"+_BOOKS+r"\b")


def stack_info(row, text, match):
    row["_book_floor"] = radio_floor.resolve(match["target"] or "", text[:match.start()],
                                             row.get("_previous_floor"), row.get("space"))
    # A large pile is represented by a handful of audible landings.
    row["_book_count"] = {"iki": 2, "2": 2, "uc": 3, "3": 3, "birkac": 3}.get(match["count"], 4)


# Match actions, not objects. In particular "kapı", "gazete" or "çalmadı" are not cues.
ACTIONS = (
    ("newsprint", r"gazete(?:yi|mi|sini)? (?:elime |eline |elimize )?(?:aldim|aldi|aldik|ac(?:tim|ti|tigimda|tiginda)|katladim|actik|alip|acip)", .20),
    ("page_turn", r"sayfa(?:yi|sini|lari|larini)? (?:cevirdim|cevirdi|cevirip|cevirirken|cevirdigimde)", -.20),
    ("door_soft", r"kapi(?:ya|yi)? (?:(?:iki|uc) (?:kez |defa )?)?(?:vurdum|vurdu|caldi|caldim|calindi|tiklatti|tiklattim|tiklatildi|vuruldu|vur|cal)", .76),
    ("latch", r"(?:kapi(?:nin)? kolunu|tokmagi) (?:cevirdi|cevirdim|zorladim|zorladi|indirdi|indirdim)", .68),
    ("underline", r"altini (?:cizdim|cizdi)", .91),
    ("pencil", r"(?:not (?:aldim|aldi)|bir kenara (?:yazdim|yazdi)|kalemle yazdim)", .60),
    ("coins", r"(?:bozuk |gumus |altin )?paralari (?:saydi|saydim|doktu|doktum|sacildi|sacildilar)", .73),
    ("volumes", _BOOKS, .61),
)
PAN = {"door_soft": radio_space.DOOR_SIDE, "door_urgent": radio_space.DOOR_SIDE,
       "latch": radio_space.DOOR_SIDE, "pair": -.19, "third": -.19,
       "newsprint": .18, "page_turn": .19, "coins": -.14, "hurry": .28, "volumes": 0}
# Rustle and graphite have little low-mid energy. Retain their transients under a voiced clause.
SPEECH_GAIN = {"newsprint": .80, "page_turn": .72, "pencil": .66, "volumes": .31}
PAPER = {"paper", "pages_rapid", "page_single"}
SURFACE_SAMPLES = {
    "volumes": {"stone": "volumes_stone", "wood": "volumes_wood", "carpet": "volumes_carpet"},
    "hurry": {"stone": "hurry_stone", "carpet": "hurry_carpet"},
}


def _anchor(row, text, match, fraction, valleys, *, verb=False, sync=True):
    """Estimate the word from its relative position, favor a nearby breath, never a distant pause."""
    a, b = row["start_frame"], row["end_frame"]
    pos = match.start() + fraction * len(match[0])
    if sync and row.get("_clock"):
        if verb:
            return radio_alignment.locate(row, match.end()-1, progress=.12)
        return radio_alignment.locate(row, max(match.start(), pos), lead_ms=65 if fraction < 0 else 0)
    guess = a + round((b - a) * max(0, min(1, pos / len(text))))
    choices = [a + u + min(round(.045 * SR), (v - u) // 4) for u, v in valleys]
    nearest = min(choices, key=lambda t: abs(t - guess), default=guess)
    return nearest if abs(nearest - guess) < .52 * SR else guess


def _three_knocks(row, line, text, voice, find_pauses):
    """Place an authored knock on the action, before its narrated consequence."""
    if (not row.get("_clock") or row.get("mode") != "narration" or row.get("_directed_cues")
            or row.get("_overlap") or row.get("_attention") or row.get("space") == "telephone"
            or row["before"] != "none" or row["during"] != "none"):
        return None
    hit = re.search(r"\bkapi(?:yi|ya) (?:ucuncu (?:kez|defa)|uc (?:kez|defa)) "
                    r"(?:caldigimda|caldiginda|vurunca|vurdugumda|vurdugunda|calinca)\b", text)
    if not hit or not visible(line["text"], *hit.span()):
        return None
    a, b = row["start_frame"], row["end_frame"]
    # Reserve a measured pause for all three impacts. Earlier taps would
    # otherwise be masked by the verb or attenuated under the reply.
    for index, (_, right, _, end, source) in enumerate(row["_clock"]):
        if right != hit.end():
            continue
        radius = (.18 if source == "word" else .36) * SR
        rests = find_pauses(voice[a:b], min_ms=430, thresh_db=-41)
        near = [a + u for u, v in rests if abs(a+u-end) <= radius and b-a-v >= .65*SR]
        if near:
            start = min(near, key=lambda t: abs(t-end)) + round(.012*SR)
            return radio_alignment.register(row, index, start)
        break
    return None


def plan(rows, lines, voice, find_pauses):
    """Derive a non-destructive cue list on dry audio only. Preserve authored effects."""
    previous = ""
    previous_scene = None
    pavement_scene = None
    last_knock = None
    last_end = -SR
    for index, (row, line) in enumerate(zip(rows, lines, strict=True)):
        text = words(line["text"])
        a, b = row["start_frame"], row["end_frame"]
        if (row["scene"] != previous_scene or row.get("space") != "exterior_open"
                or row.get("action_frame") == "reported"
                or re.search(r"\b(?:cakil\w*|toprak\w*|cimen\w*|patika\w*|iceri|merdiven\w*)\b", text)):
            pavement_scene = None
        if row.get("action_frame") == "reported":
            previous, previous_scene = "", None
            continue
        before, after = row["before"], row["after"]
        if (before == "footsteps" and row.get("space") in ("exterior_open", "harbor_open")
                and any(visible(line["text"], *m.span()) for m in
                        re.finditer(r"\b(?:kaldirimda|kaldirima|asfaltta|kaldirim taslarinda)\b", text))):
            row["_pavement"] = True
            pavement_scene = row["scene"]
        if after == "steps_gravel" and pavement_scene == row["scene"]:
            row["_exit_pavement"] = True
        if index and previous_scene == row["scene"] and rows[index-1].get("space") == row.get("space"):
            past = lines[index-1]["text"]
            floor = radio_floor.recent(previous, lambda start, end: visible(past, start, end))
            if floor:
                row["_previous_floor"] = floor
        explicit = {before, row["during"], after} - {"none"}
        hits = []

        def add(name, frame, gain=1.0, replaces=None):
            hits.append((name, int(frame), gain, replaces))

        if before == "knock":
            urgent = last_knock == row["scene"] and "!" in line["text"]
            at = row.get("_knock_at", max(0, a - round(.99 * SR)))
            add("door_urgent" if urgent or "_knock_at" in row else "door_soft", at, 1, "before")
            last_knock = row["scene"]
        if after == "knock":
            at = _three_knocks(row, line, text, voice, find_pauses)
            if at is not None:
                add("door_soft", at, 1., "after")
                last_knock = row["scene"]
        if after == "running":
            row["_run_floor"] = radio_floor.resolve("", text, row.get("_previous_floor"), row.get("space"))
            add("hurry", b - round(.035 * SR), 1.06, "after")
        if (previous_scene == row["scene"] and "kapi" in previous and "dene" in previous
                and "donmuyor" in text and "kilitlemis" in text and not explicit):
            # A locked handle answers the preceding request, just before the spoken reply.
            add("latch", max(0, a - round(.48 * SR)))
        pauses = None
        if row["during"] == "none":
            for name, pattern, fraction in ACTIONS:
                match = re.search(r"\b(?:" + pattern + r")\b", text)
                if not match or not visible(line["text"], *match.span()):
                    continue
                if text[match.end():].startswith((" mi ", " mu ")) or text[match.end():] in (" mi", " mu"):
                    continue
                if name == "door_soft" and ("?" in line["text"] or explicit & {"knock", "bell"}):
                    continue
                if name == "volumes":
                    if (row.get("mode") == "inner" or row.get("space") == "telephone" or row.get("_overlap")
                            or re.search(r"\b(?:az kalsin|neredeyse|dun|gecen hafta)\b", text[:match.start()])
                            or (not match["target"] and match[0].endswith(("yayildi", "dokuldu")))):
                        continue
                if name == "latch" and explicit & {"handle_rattle", "lock_click"}:
                    continue
                replaces = None
                if name in ("newsprint", "page_turn", "volumes") and explicit & PAPER:
                    if name == "volumes" and after == "pages_rapid":
                        replaces = "after"
                    elif before == "paper" and name != "volumes":
                        replaces = "before"
                    else:
                        continue
                if pauses is None:
                    pauses = find_pauses(voice[a:b], min_ms=115, thresh_db=-41)
                at = _anchor(row, text, match, fraction, pauses,
                             verb=name in {"door_soft", "latch", "underline", "pencil", "coins", "volumes"})
                if name == "volumes":
                    stack_info(row, text, match)
                if name == "door_soft" and text.endswith(("kapiya vur", "kapiyi cal")):
                    following = rows[index + 1] if index + 1 < len(rows) else None
                    if following and (following["scene"] != row["scene"] or following["before"] == "knock"):
                        continue
                    at = b + round(.04 * SR) if following else max(a, b - round(.85 * SR))
                add(name, at, 1, replaces)
                if name == "underline":
                    again = re.search(r"\bbir daha cizdim\b", text)
                    if again:
                        add(name, _anchor(row, text, again, .94, pauses), 1.14)
            # Two remembered taps, then the more urgent third one, separated by Watson's pause.
            pair = re.search(r"\bilk iki vurusun ardindan\b", text)
            third = re.search(r"\bucuncusunu bekledim\b", text)
            if pair and third and pair.end() < third.start() and "knock" not in explicit:
                pauses = find_pauses(voice[a:b], min_ms=145, thresh_db=-41)
                add("pair", _anchor(row, text, pair, 1, pauses))
                add("third", _anchor(row, text, third, .84, pauses))
        # Keep space between details. Never drop a replacement for a scripted cue.
        selected = []
        for name, at, gain, replacement in sorted(hits, key=lambda hit: hit[1]):
            if not (ROOT / (name + ".wav")).is_file():
                continue
            if not replacement and (at - last_end < .16 * SR or len(selected) >= 2):
                continue
            if replacement:
                row["_" + replacement] = True
            selected.append((name, at, gain))
            last_end = at + len(_sample(name))
        if selected:
            row["_actions"] = selected
        previous, previous_scene = text, row["scene"]


@lru_cache(maxsize=24)
def _sample(name):
    with wave.open(str(ROOT / (name + ".wav")), "rb") as w:
        if (w.getframerate(), w.getsampwidth(), w.getnchannels()) != (SR, 2, 1):
            raise ValueError("Hareket sesi 24 kHz mono PCM olmalı.")
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def surface_sample(name, row):
    floor = row.get("_book_floor" if name == "volumes" else "_run_floor")
    variant = SURFACE_SAMPLES.get(name, {}).get(floor)
    if variant and (ROOT / (variant + ".wav")).is_file():
        return variant, floor
    if name == "volumes":
        return name, "neutral"
    return name, "wood" if name == "hurry" else None


def falling_books(take, surface, count=4, variant=0):
    """A short cascade. The spine of the next volume catches the cover of the last."""
    from radio_foley import read_sample
    soft = surface == "carpet"
    # Do not leave an entire pre-recorded pile under a two-book fall.
    dry = take * (.34 if soft else .46)
    rng = np.random.default_rng(variant)
    times = [0., .145, .386, .653][:count]
    for i in range(1, len(times)):
        times[i] += rng.uniform(-.016, .016)
    end = round((times[-1]+(.24 if soft else .45))*SR)
    dry = dry[:end].copy()
    if count < 4:
        # Use the opening only. Keep later hits out of a counted fall.
        dry *= np.clip((.146-np.arange(len(dry))/SR)/.055, 0., 1.)

    def layer(sample, index, delay, gain, seconds):
        clip = read_sample(sample, index)[:round(seconds*SR)].copy()
        start = round(delay * SR)
        n = min(len(clip), len(dry)-start)
        if n > 0:
            fade = min(round(.037*SR), n)
            clip[n-fade:n] *= np.linspace(1., 0., fade)
            dry[start:start+n] += gain*clip[:n]

    for i, at in enumerate(times):
        # Spine against cover just before an independent ground impact.
        if i:
            layer("book_close", 0, at-.069, .32 if soft else .58, .11)
        weight = (.36 if soft else 1.)*rng.uniform(.85, 1.03)*(1.-.08*i)
        layer("book_set", (variant+i) % 3, at, 1.03*weight, .197)
        layer("bag_drop", (variant+i) % 5, at+.026, .93*weight, .16)
        layer("leaf", (i % 2)+1, at+.065, .23*weight, .16)
    layer("leather", variant % 2, times[-1]+.032, .13 if soft else .29, .19)
    layer("sheet", 4, times[-1]+.075, .10 if soft else .29, .34)
    if soft:
        dry = (.45*dry+.55*np.convolve(dry, np.hanning(13)/6, mode="same")).astype(np.float32)
    dry *= min(1., .37 / max(1e-6, float(np.max(np.abs(dry)))))
    dry[-round(.06*SR):] *= np.linspace(1., 0., round(.06*SR))
    return dry


def _quick_knocks(take):
    """Shorten only the gaps of the bundled three knocks. Preserve pitch."""
    if len(take) < round(.85*SR):
        return take
    result = np.zeros(round(.52*SR), dtype=take.dtype)
    for source, target, size in ((0, 0, 162), (250, 143, 175), (570, 316, 204)):
        a, b, n = (round(ms*SR/1000) for ms in (source, target, size))
        clip = take[a:a+n].copy()
        clip[-SR//25:] *= np.linspace(1, 0, SR//25)
        result[b:b+n] += clip
    return result


def mix_actions(mix, voice, row, space, lead_frames, events):
    for name, frame, gain in row.get("_actions", []):
        sample, surface = surface_sample(name, row)
        take = _sample(sample)
        if name == "door_soft" and row.get("_after") and row.get("after") == "knock" and frame >= row["start_frame"]:
            take = _quick_knocks(take)
        if name == "volumes":
            count = row.get("_book_count", 4)
            try:
                take = falling_books(take, surface, count, seed(row["scene"], row["line"], surface))
            except (OSError, KeyError, ValueError, IndexError, wave.Error, EOFError):
                # Optional layers must not stop the episode. Retain the base fall.
                count = None
        # Keep the last verb intelligible. When replacing an authored trailing
        # rustle, let the books land in the gap, only if the entire hit fits.
        if name == "volumes" and row.get("_after") and row.get("after") == "pages_rapid":
            landing = row["end_frame"] + round(.035 * SR)
            stop = landing + len(take)
            if (0 <= landing - frame <= .95 * SR and stop + lead_frames <= len(mix)
                    and np.max(np.abs(voice[landing:stop]), initial=0) < .012):
                frame = landing
        at = frame + lead_frames
        length = min(len(take), len(mix) - at)
        if length < .06 * SR:
            continue
        sig = take[:length].copy()
        # 60 ms RMS at 10 ms intervals. Soften only hits covered by actual words.
        window = np.pad(voice[frame:frame + length], (0, length + 1440))[:length + 1440]
        sums = np.r_[0, np.cumsum(np.square(window, dtype=np.float64))]
        pos = np.arange(0, length, 240)
        rms = np.sqrt((sums[pos + 1440] - sums[pos]) / 1440)
        depth = 1 - SPEECH_GAIN.get(name, .53)
        sig *= np.interp(np.arange(length), pos, 1 - depth * np.clip(rms / .085, 0, 1))
        pan = row.get("_run_pan", PAN["hurry"]) if name == "hurry" else PAN.get(name, .12)
        route = None
        if name == "hurry" and space not in ("telephone", "none"):
            start = pan if "_run_pan" in row else 0.
            end = .66 if pan >= 0 else -.66
            sig, route = radio_space.recede(sig, start, end)
            sound = apply_space_to_sfx(sig, space, pan=route)[:len(mix) - at]
        else:
            sound = apply_space_to_sfx(sig, space, pan=pan)[:len(mix) - at]
        if name in ("hurry", "door_soft", "door_urgent", "latch", "door_open", "door_close"):
            radio_space.reflect(mix, at, sig, space, gain=1.4*gain)
        if name == "volumes":
            # Each binding lands in a different spot. The last cover slides outwards.
            t = np.arange(len(sound)) / SR
            position = np.interp(t, [0, .115, .154, .34, .411, .58, .68, 1.23],
                                 [-.19, -.19, .18, .18, -.32, -.32, .21, .48])
            sound[:, 0] *= np.sqrt(1-position)
            sound[:, 1] *= np.sqrt(1+position)
        fade = min(round(.05 * SR), len(sound) // 3)
        sound[-fade:] *= np.linspace(1, 0, fade)[:, None]
        lay(mix, at / SR, sound, gain)
        when = "before" if frame < row["start_frame"] else "after" if frame >= row["end_frame"] else "during"
        events.append({"line": row["line"], "when": when, "cue": name, "aligned": "action",
                       "start_ms": round(1000 * at / SR), "end_ms": round(1000 * (at + len(sound)) / SR)})
        radio_alignment.mark(events[-1], row, frame, lead_frames)
        if surface:
            events[-1]["surface"] = surface
        if name == "volumes" and count is not None:
            events[-1].update(settling="collisions", book_impacts=count)
        if route is not None:
            events[-1]["pan"] = [round(float(route[0]), 3), round(float(route[-1]), 3)]
