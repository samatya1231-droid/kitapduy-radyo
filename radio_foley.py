"""Select and place brief details from the bundled library on the dry timeline."""
from functools import lru_cache
import re
import wave

import numpy as np

import radio_actions
import radio_alignment
import radio_door
import radio_floor
import radio_motion
from radio_actions import ACTIONS, _anchor, visible, words
from radio_director import BANK, INDEX, MOODS, DISTANCE, entries
from radio_score import SR, apply_space_to_sfx, lay, seed

STEPS = {"board", "carpet", "stone", "pavement", "snow", "grass", "path"}
BEDS = {"crowd", "crowd_room", "horse"}
FAMILIES = (
    STEPS | {"footsteps", "outside_walk", "running", "steps", "stairs", "steps_wood", "steps_gravel", "steps_corridor"},
    {"newsprint", "page_turn", "volumes", "book_close", "book_open", "book_set", "sheet", "leaf", "paper", "pages", "pages_rapid", "page_single"},
    {"knock", "door_soft", "door_urgent", "wood_tap", "wood_hit", "pair", "third", "latch", "rattle", "handle_rattle"},
    {"open", "swing", "door_open", "creak_open", "door_creak_open"},
    {"shut", "slam", "door_close", "creak_close"},
    {"glass", "glass_set", "glass_put", "glass_hit", "glass_break", "saucer"},
    {"change", "coins", "chip", "chips"}, {"keys", "keyring", "keys_jingle"},
    {"drawer", "drawer_wood", "drawer_open", "desk_rummage"},
    {"crowd", "crowd_room"}, {"bell", "bell_large", "chime"},
)
# High-certainty cues work offline too. Inference can also resolve indirect references.
RULES = (
    ("drawer_open", r"cekmece(?:yi|sini)? (?:cektim|cekti|actim|acti|acip|acildi)", "near"),
    ("drawer_shut", r"cekmece(?:yi|sini)? (?:ittim|itti|kapatti|kapattim|kapandi)", "near"),
    ("open", r"kapi(?:yi|sini|si)? (?:(?:yavasca|aniden|birden|usulca) )?(?:actim|acti|acildi|acip|acarken)", "near"),
    ("shut", r"kapi(?:yi|sini|si)? (?:(?:yavasca|aniden|birden|usulca|arkamdan|arkasindan|arkamizdan|ardimdan|ardindan|ardimizdan) ){0,2}(?:kapattim|kapattik|kapadi|kapatip|kapatti|kapandi)", "near"),
    ("keyring", r"anahtar(?:lari|larini|i|ligini) (?:aldim|aldi|cikardim|cikardi|salladi)", "near"),
    ("glass_put", r"(?:bardagi|fincani|kadehi) (?:masaya |sehpaya )?(?:koydu|koydum|birakti|biraktim)", "near"),
    ("book_open", r"(?:kitabi|defteri) (?:actim|acti|acip|acarken)", "near"),
    ("book_close", r"(?:kitabi|defteri) (?:kapattim|kapatti|kapatip)", "near"),
    ("board", rf"{radio_floor.STAIRS} (?:cikti|ciktim|ciktik|indi|indim|indik|inerken|cikarken)", "away"),
    ("path", rf"{radio_floor.WALK} (?:yurudu|yurudum|yuruduk|ilerledi|ilerledim|ilerledik)", "near"),
    ("crowd", r"(?:kaldirimda|sokakta|meydanda) (?:bir )?kalabalik (?:toplanmisti|vardi|toplandi)", "far"),
    ("horse", r"(?:at arabasi|fayton|nal sesleri) (?:geciyordu|gecti|yaklasti|uzaklasti)", "pass"),
    ("match", r"kibrit(?:i)? (?:cakti|caktim|yakti|yaktim)", "near"),
    ("switch", r"isigi (?:actim|acti|kapattim|kapatti|sondurdu|sondurdum)", "near"),
    ("cloth", r"(?:paltomu|paltosunu|ceketimi|ceketini) (?:cikardim|cikardi|giydim|giydi)", "near"),
    ("bump", r"(?:ihtiyara|adama|birine|birbirimize|cocuga|kadina|yasliya|ona|bana) "
             r"(?:carptim|carpmam|carpti|carptik|carpmasi)|carpistik", "near"),
)


def family(cue):
    return next((f for f in FAMILIES if cue in f), {cue})


@lru_cache(maxsize=64)
def read_sample(cue, variant):
    sequence = INDEX[cue]
    start = sequence[variant - 1][1] if variant else 0
    end = sequence[variant][1]
    with wave.open(str(BANK / (cue + ".wav")), "rb") as wav:
        if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, SR, 2):
            raise ValueError("Geçersiz efekt biçimi.")
        wav.setpos(start)
        data = wav.readframes(end - start)
    if len(data) != 2 * (end - start):
        raise ValueError("Eksik hareket kaydı.")
    return np.frombuffer(data, "<i2").astype(np.float32) / 32768.0


def candidates(line, plan):
    text = words(line["text"])
    omitted = set()
    for item in entries(plan, "effects"):
        if item["line"] != line["line"]:
            continue
        cue, distance = item.get("cue"), item.get("distance")
        start, end = item.get("start"), item.get("end")
        if not isinstance(cue, str) or cue not in INDEX or distance not in (*DISTANCE, "skip"):
            continue
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
            continue
        match = re.compile(r"\b" + re.escape(text[start:end]) + r"\b").match(text, start)
        if match and visible(line["text"], start, end):
            if distance == "skip":
                omitted.add(cue)
                continue
            yield cue, match, distance, "qwen" if plan.get("engine") == "qwen" else "groq"
    for cue, pattern, distance in RULES:
        if cue in omitted:
            continue
        match = re.search(r"\b(?:" + pattern + r")\b", text)
        if match and visible(line["text"], *match.span()):
            yield cue, match, distance, "local"


_SPOKEN = {
    "drawer": {"drawer_open","drawer_shut"}, "drawer_wood": {"drawer_open","drawer_shut"},
    "door_open": {"open"}, "door_creak_open": {"open"}, "door_close": {"shut"},
    "keys": {"keyring"}, "keys_jingle": {"keyring"}, "light_switch": {"switch"},
    "glass_set": {"glass_put"}, "glass": {"glass_put"}, "knock": {"door_soft"},
    "handle_rattle": {"latch"}, "paper": {"newsprint","page_turn"},
    "page_single": {"page_turn"}, "pages": {"page_turn"}, "pages_rapid": {"page_turn"},
}


def _spoken_matches(line, wanted):
    text = words(line["text"])
    return [m for cue, pattern, _ in (*RULES, *ACTIONS) if cue in wanted
            for m in re.finditer(r"\b(?:" + pattern + r")\b", text)
            if visible(line["text"], *m.span())]


def scripted_anchor(row, line):
    """Only override a generic intra-line pause when exactly one action matches the cue."""
    wanted = _SPOKEN.get(row.get("during"))
    if not wanted or not row.get("_clock") or "_during_frame" in row:
        return
    matches = _spoken_matches(line, wanted)
    if len(matches) == 1:
        # Let the latch land as the verb ends, before the next sentence.
        progress = .94 if row.get("during") == "door_close" else .12
        row["_during_frame"] = radio_alignment.locate(row, matches[0].end()-1, progress=progress)


def retime_after(rows, lines, voice, find_pauses):
    """Move a late scripted sound only after props, door continuity and reactions are resolved."""
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        cue = row.get("after")
        wanted = _SPOKEN.get(cue)
        if (not wanted or not row.get("_clock") or row["mode"] != "narration" or row.get("_after")
                or row.get("during") != "none" or row.get("_directed_cues")
                or row.get("motion") or row.get("reaction") or row.get("_overlap")
                or row.get("action_frame") == "reported" or row.get("space") == "telephone"
                or row.get("before") in family(cue) or "_during_frame" in row):
            continue
        if i+1 < len(rows):
            beat = lines[i+1].get("sound_beat")
            if (rows[i+1].get("reaction", {}).get("slot") == "after"
                    or (isinstance(beat, dict) and beat.get("slot") == "after")):
                continue
        text = line["text"]
        if (any(c in text for c in '«»“”"') or
                re.search(r"\b(?:guya|neredeyse|az kalsin|diye|hatirliyorum|dedi|demisti|"
                          r"sandim|anlatti|anlatmisti|ruyamda|eskiden)\b", words(text))):
            continue
        matches = _spoken_matches(line, wanted)
        if len(matches) != 1 or matches[0][0].split()[-1] in ("vur", "cal"):
            continue
        a, b = row["start_frame"], row["end_frame"]
        pauses = find_pauses(voice[a:b], min_ms=160, thresh_db=-44)
        hit = radio_alignment.action_break(row, matches[0].end()-1, pauses)
        if hit is None:
            continue
        index, at = hit
        taken = [(name, start, len(sample)) for name, start, sample, *_ in row.get("_details", ())
                 if name not in BEDS]
        taken.extend((name, start, len(radio_actions._sample(name)))
                     for name, start, _ in row.get("_actions", ()))
        if any(name in family(cue) or start-.45*SR < at < start+size+.10*SR
               for name, start, size in taken):
            continue
        row["_during_frame"] = radio_alignment.register(row, index, at)
        row["during"], row["after"] = cue, "none"
        row["_retimed"] = True


def apply(rows, lines, plan, voice, find_pauses, series):
    used, occupied = {}, []
    next_music = {}
    music = {e["line"]: e["mood"] for e in entries(plan, "music") if e.get("mood") in MOODS}
    last_variant = {}
    limits = {r["scene"]: r["end_frame"] for r in rows}
    for r, line in zip(rows, lines, strict=True):
        a, b, scene = r["start_frame"], r["end_frame"], r["scene"]
        scripted_anchor(r, line)
        walk_plan(r, line)
        if (r["line"] in music and "_mood" in r and not r["_mood"] and r.get("music_cue") == "none"
                and a >= next_music.get(scene, 0) and r.get("music_mode") != "none"):
            r["_mood"] = music[r["line"]]
            next_music[scene] = a + 32 * SR
        if r.get("action_frame") == "reported" or r.get("during") != "none" or b - a < .20 * SR:
            continue
        authored = {r.get("before"), r.get("after")}
        fixed = r.get("_actions", [])
        authored.update(name for name, _, _ in fixed)
        falling = any(name == "volumes" for name, _, _ in fixed)
        if len(fixed) >= 2 or (fixed and b - a < 9 * SR and not falling):
            continue
        text = words(line["text"])
        placed, pauses = [], None
        for cue, match, distance, source in candidates({"text": line["text"], "line": r["line"]}, plan):
            paired = cue == "bump" and falling
            if cue == "bump" and re.search(r"\b(?:neredeyse|az kalsin|kil payi)\b", text[max(0, match.start()-32):match.end()]):
                continue
            if falling and not paired and b - a < 9 * SR:
                continue
            if cue in ("coins", "change", "chip", "chips") and not re.search(
                    r"\b(?:saydi\w*|dokt\w*|sacil\w*|sikird\w*|cingird\w*|birakt\w*|atti\w*)\b", text):
                continue
            if cue in STEPS:
                cue = radio_floor.step_cue(match[0], cue, r.get("space"), r.get("_previous_floor"))
            if r.get("_period") == "horse_age" and cue in ("switch", "motor"):
                continue
            if cue in ("open", "swing", "shut", "slam") and not re.search(
                    r"\b(?:actim|actik|acti|acildi|acildi\w*|acip|acarken|ittim|kapadi|kapat\w*|kapandi|carpildi)\b", text):
                continue
            if cue == "horse" and not re.search(r"\b(?:at|ati|atlar|atli|arabacilar|fayton\w*|nal)\b", text):
                continue
            if cue in ("crowd", "crowd_room") and not re.search(r"\b(?:kalabalik\w*|topluluk\w*|insanlar\w*|ugultu\w*|gelip gecenler\w*)\b", text):
                continue
            if family(cue) & authored:
                continue
            ambient = cue in BEDS
            if not ambient and fixed and cue != "bump":
                continue
            if ambient and (scene, cue) in used:
                continue
            if not ambient and not paired and authored - {"none", None} and b - a < 5 * SR:
                continue
            if pauses is None:
                pauses = find_pauses(voice[a:b], min_ms=120, thresh_db=-41)
            at = _anchor(r, text, match, .25 if ambient else .72, pauses,
                         verb=not ambient and cue not in STEPS, sync=not ambient)
            if cue == "bump":
                # The shoulder hits ~135 ms into the clip. Put it just inside
                # the breath after the action verb, before the falling objects.
                pockets = [a + u - round(.068 * SR) for u, v in pauses if v-u >= .14 * SR
                           and -.18 * SR <= a + u - at <= 1.18 * SR and u > .07 * SR]
                if pockets:
                    at = pockets[0]
                if paired and at + .43 * SR > fixed[0][1]:
                    continue
            # A door can legitimately open, close and reopen in under six seconds.
            # The studio checks these against the actual state, including scripted cues.
            if cue not in radio_door.OPEN | radio_door.CLOSE and at < used.get((scene, cue), -100 * SR) + 6 * SR:
                continue
            if not paired and any(abs(at - hit) < SR * 1.4 for _, hit, _ in fixed):
                continue
            if any(start - .22 * SR < at < end + .38 * SR and bed == ambient for start, end, bed in occupied):
                continue
            count = len(INDEX[cue])
            variant = seed(series, scene, r["line"], cue) % count
            if last_variant.get(cue) == variant:
                variant = (variant + 1) % count
            try:
                sound = performance(cue, variant, series, r["line"])
            except (OSError, ValueError, wave.Error, EOFError):
                continue
            stop = min(limits[scene], at + len(sound), b + round(.25 * SR))
            if stop - at < SR * (.85 if ambient else .055):
                continue
            placed.append((cue, at, sound[:stop-at], variant, distance, source))
            last_variant[cue] = variant
            occupied.append((at, stop, ambient))
            used[scene, cue] = at
            authored.add(cue)
            if len(placed) + len(fixed) >= (2 if b - a > 7 * SR else 1):
                break
        if placed:
            r["_details"] = placed


def sidewalk(frames, series, number):
    """Three heel-to-toe contacts inside the existing entrance cue."""
    step = np.zeros(frames, np.float32)
    rng = np.random.default_rng(seed(series, number, "sidewalk"))
    variants = rng.permutation([0, 1, 2, 5])
    for index, (moment, weight) in enumerate(((.024, .63), (.351, .82), (.705, .96))):
        pos = round(frames*(moment + rng.uniform(-.009, .009)))
        for cue, variant, lag, gain in (("path", variants[index], .0, .59),
                                       ("bag_drop", index, .004, .47),
                                       ("stone", (index + number) % 5, .009, .48),
                                       ("pavement", (index + number) % 6, .036, .27)):
            sound = read_sample(cue, int(variant))
            a = pos + round(SR*lag)
            n = min(len(sound), frames - a)
            if n > 0:
                step[a:a+n] += sound[:n] * gain * weight
    step *= min(1., .196/max(.001, float(np.max(abs(step)))))
    return step


def performance(cue, variant, series, line_no):
    if cue == "bump":
        # A collision with a passerby has a clothing rustle as well as a dull impact.
        result = np.zeros(round(.62 * SR), np.float32)
        for name, version, delay, gain, speed in (
                ("cloth", variant, .012, .77, 1), ("bag_drop", variant, .107, 1.32, 1),
                ("bump", 2, .124, 1.53, .72), ("leather", variant, .21, .46, 1)):
            layer = read_sample(name, version % len(INDEX[name]))
            if speed != 1:
                layer = np.interp(np.arange(0, len(layer), speed), np.arange(len(layer)), layer)
            start = round(delay * SR)
            result[start:start+len(layer)] += gain * layer
        result *= min(1., .42 / max(1e-6, float(np.max(np.abs(result)))))
        return result
    if cue not in STEPS:
        return read_sample(cue, variant)
    rng = np.random.default_rng(seed(series, line_no, cue))
    output = np.zeros(round(SR * 2.1), np.float32)
    at = 0
    for step in range(4):
        foot = read_sample(cue, (variant + step) % len(INDEX[cue]))
        n = min(len(foot), len(output) - at)
        output[at:at+n] += foot[:n] * (1.28 if step % 2 else 1.53)
        if cue == "board":
            # Add a heel and a short sole scuff to the bass-heavy wooden impact.
            scuff = read_sample("path", (variant + step) % len(INDEX["path"]))
            start = at + round(.033 * SR)
            length = min(len(scuff), len(output) - start)
            output[start:start+length] += scuff[:length] * 1.35
        at += round(SR * rng.uniform(.36, .475))
    return output


_COUNTED = re.compile(r"\b(bir|tek|iki|uc|dort|[1-4]) adim (?:at(?:ti[mkn]?|tilar|ip|iyorum|iyor|tik)|ilerledi[mkn]?|yurudu[mkn]?)\b")
_COUNTS = {"bir": 1, "tek": 1, "iki": 2, "uc": 3, "dort": 4}
_WALK_CUES = {"steps_wood": "board", "steps": "path", "footsteps": "path",
              "steps_corridor": "stone", "outside_walk": "pavement"}


def walk_plan(row, line):
    """Attach a count or a real stopping point to an authored walking bed."""
    cue = row.get("during")
    if (cue not in _WALK_CUES or row.get("_walk") or row.get("_overlap")
            or row.get("motion") or row.get("reaction")):
        return
    text = words(line["text"])
    if (row.get("action_frame") == "reported" or row.get("mode") == "inner"
            or re.search(r"\badim (?:bile )?(?:atma(?:di|dan|mis)|atama|atmiyor|atmayacak)", text)):
        row["_omit_steps"] = True
        return
    count = list(_COUNTED.finditer(text))
    if len(count) == 1:
        match = count[0]
        if not visible(line["text"], *match.span()):
            row["_omit_steps"] = True
            return
        amount = _COUNTS.get(match[1]) or int(match[1])
        at = radio_alignment.locate(row, match.end()-1, progress=.65)
        if at is None and match.start() == 0:
            at = row["start_frame"] + round(.60*SR)
        if at is not None and row["end_frame"]-row["start_frame"] >= (.37+.435*(amount-1))*SR:
            row["_counted"] = amount, at
        else:
            row["_omit_steps"] = True
    elif cue == "outside_walk" and row["end_frame"]-row["start_frame"] > 4*SR:
        row["_route"] = True
        for pattern, key in ((r"\b(?:durup|durdu[mkn]?|bekledi[mkn]?)\b", "stand"),
                             (r"\b(?:indik|indim|ciktik|ciktim)\b", "begin"),
                             (r"\b(?:vardik|vardim|ulastik|ulastim)\b", "arrive")):
            hit = re.search(pattern, text)
            if hit and visible(line["text"], *hit.span()):
                pos = radio_alignment.locate(row, hit.start(), progress=.55)
                if pos is not None:
                    row["_route_"+key] = pos


def measured_walk(row, series, a, b):
    """A finite recorded gesture, or a walk which pauses while the listener stops."""
    if not row.get("_counted") and not row.get("_route"):
        return
    rng = np.random.default_rng(seed(series, row["scene"], row["line"], "walk"))
    counted = row.get("_counted")
    if counted:
        n, anchor = counted
        spacing = round(.435*SR)
        first = max(a+round(.10*SR), anchor - (n-1)*spacing)
        first = min(first, b-round(.27*SR)-(n-1)*spacing)
        if first < a+round(.09*SR):
            return
        moments = [first+j*spacing for j in range(n)]
    else:
        start = max(a+round(.2*SR), row.get("_route_begin", a)-round(.09*SR))
        stop = min(b-round(.28*SR), row.get("_route_arrive", b)-round(.07*SR))
        pause = row.get("_route_stand")
        moments = []
        at = start
        while at < stop:
            if pause is None or not pause-.15*SR <= at < pause+1.3*SR:
                moments.append(at)
            at += round(SR*rng.uniform(.43, .61))
        if not moments:
            return
    start = moments[0]-round(.085*SR)
    end = min(b, moments[-1]+round(.36*SR))
    out = np.zeros(end-start, np.float32)
    cue = _WALK_CUES[row["during"]]
    prev = -1
    for j, at in enumerate(moments):
        index = (prev+int(rng.integers(1,len(INDEX[cue])))) % len(INDEX[cue])
        prev = index
        weight = (1 if j%2 == 0 else .82)*rng.uniform(.84, 1.04)
        if not counted:
            weight *= .69+.31*np.cos(j*.65)
        # Actual shoe and surface samples share one footfall, with a slight sole drag.
        for name, delay, scale in ((cue,0,1.), ("path",.029,.35), ("board",.008,.33 if cue=="pavement" else 0.)):
            if not scale:
                continue
            foot = read_sample(name, index % len(INDEX[name]))
            pos = at-start+round(delay*SR)
            length = min(len(foot),len(out)-pos)
            if length > 0:
                out[pos:pos+length] += foot[:length]*weight*scale
    out *= (.137 if counted else .084)/max(.001,float(np.max(abs(out))))
    out[-480:] *= np.linspace(1,0,480)
    return start, out, len(moments), {"board":"wood", "pavement":"stone"}.get(cue, cue)


def _footfalls(cue, frames, row, series, *, resumed=False, stopping=False, contacts=None, offset=0):
    """Place individual recorded steps along one walk, with room to come to rest."""
    out = np.zeros(frames, np.float32)
    if frames < .40*SR:
        return out
    step = seed(series, row.get("name", ""), "stride") % 86 + 510
    pace = (row.get("motion") or {}).get("pace")
    step *= {"quick": .80, "slow": 1.24}.get(pace, 1.)
    rng = np.random.default_rng(seed(series, row["scene"], row["line"], cue, "resume" if resumed else "route"))
    samples = [read_sample(cue, i) for i in range(len(INDEX[cue]))]
    # The last oak take is a weight transfer followed by the sole settling.
    # Reserve it for a deliberate stop, never two clacks per walking step.
    settle = samples.pop() if cue == "shoe_oak" else None
    # Keep the attacks out of the fades and let the last recording finish.
    first = round(.115*SR)
    last = frames-max(map(len, samples))-round(.09*SR)
    if stopping and settle is not None:
        # The heel leads the final sole contact by 120 ms. Let the second
        # contact land on the breath, with a short fade before absolute rest.
        settle = settle[:round(.257*SR)].copy()
        settle[-720:] *= np.linspace(1., 0., 720)
        last = frames-len(settle)
    if last < first:
        return out
    count = 1 + round((last-first)/(step*SR/1000))
    times = np.linspace(last if stopping and count == 1 else first, last, count)
    if count > 2:
        times[1:-1] += rng.uniform(-.046, .046, count-2)*SR
    previous = -1
    for i, at in enumerate(times.round().astype(int)):
        pick = int(rng.integers(len(samples)))
        if pick == previous:
            pick = (pick+1) % len(samples)
        previous = pick
        foot = settle if stopping and i == count-1 and settle is not None else samples[pick]
        weight = (.82 if i % 2 else 1.)*rng.uniform(.87, 1.05)
        if i == count-1:
            weight *= .82
        out[at:at+len(foot)] += foot*weight
        if contacts is not None:
            # Mark the first substantial attack of the selected shoe, not
            # the file's leading air or the second tap of a settling sole.
            peak = np.abs(foot)
            if peak.size and peak.max() > 1e-6:
                contacts.append(int(offset + at + np.argmax(peak >= .24*peak.max())))
    return out


def corridor(surface, frames, row, series):
    """A short stretch of narrated travel ending in the same scene."""
    return _footfalls(radio_floor.STEPS[surface], frames, row, series, stopping=True)


def actor_steps(row, series, frames=None, *, contacts=None):
    """Choose an actual footfall recording for an inferred walk."""
    floor = row["_walk"]
    if floor == "auto":
        floor = row.get("_previous_floor") or radio_floor.ROOMS.get(row.get("space"))
    cue = radio_floor.STEPS.get(floor, "path")
    motion = row.get("motion") or {}
    if cue == "board" and motion.get("stride") and frames is not None and frames >= .68*SR:
        cue = "shoe_oak"
    if frames is not None and "rest" in motion:
        # The bed may begin a few ms after the line. Its end is the arrival.
        origin = motion["end"]-frames
        a, b = (p-origin for p in motion["rest"])
        take = np.zeros(frames, np.float32)
        take[:a] = _footfalls(cue, a, row, series, stopping=True, contacts=contacts)
        take[b:] = _footfalls(cue, frames-b, row, series, resumed=True, contacts=contacts, offset=b)
    else:
        variant = seed(series, row["scene"], row["line"], cue) % len(INDEX[cue])
        take = (_footfalls(cue, frames, row, series, contacts=contacts) if frames is not None
                else performance(cue, variant, series, row["line"]))
    return take * (.12/max(1e-6, float(np.max(np.abs(take))))), floor or "path"


def bed_span(row, frames):
    """Sample offsets relative to the start of this line, shared by voice and effects."""
    offset = round(.080*SR) if frames >= round(.24*SR) else 0
    motion = row.get("motion")
    if (motion and motion["kind"] in radio_motion.TRAVEL and row.get("during") in radio_motion.WALK
            and motion["end"] > motion["start"] and not row.get("_overlap")):
        return max(offset, motion["start"]), min(frames, motion["end"])
    return offset, frames


def sync_walks(rows, series):
    """Cast the feet before positioning the voice. Reuse this very take in the mix."""
    for row in rows:
        motion = row.get("motion") or {}
        if not (motion.get("pace") and motion.get("stride") and row.get("_stride")):
            continue
        if (row.get("during") not in radio_motion.WALK or row.get("_omit_steps")
                or row.get("attention_skipped") == row["during"] or row.get("_overlap")
                or row.get("_counted") or row.get("_route")):
            continue
        start, end = bed_span(row, row["end_frame"]-row["start_frame"])
        if end-start < .40*SR or end != motion["end"]:
            continue
        contacts = []
        row["_shoe_take"] = actor_steps(row, series, end-start, contacts=contacts)
        if contacts:
            motion["contacts"] = [t+start for t in contacts]


def street_tail(mix, rows, lead, events):
    """Carry an established outdoor crowd quietly under the following exchange."""
    for i, row in enumerate(rows):
        if (row.get("space") != "exterior_open" or row.get("ambience") != "none"
                or row.get("action_frame") != "present"):
            continue
        for cue, frame, mono, _, distance, _ in row.get("_details", ()):
            if cue != "crowd" or distance in ("pass", "away") or len(mono) < 4*SR:
                continue
            end = frame + len(mono)
            stop = row["end_frame"]
            dialogue = False
            for following in rows[i+1:]:
                if (following["scene"] != row["scene"] or following.get("space") != row["space"]
                        or following.get("ambience") != "none" or following.get("action_frame") != "present"
                        or following["start_frame"] - stop > 3*SR
                        or following["start_frame"] >= end + 50*SR
                        or any(d[0] == "crowd" for d in following.get("_details", ()))):
                    break
                if following["mode"] == "scene":
                    dialogue = True
                elif dialogue:
                    break
                stop = following["end_frame"]
            n = min(stop-end, 50*SR, len(mix)-lead-end)
            if not dialogue or n < 2*SR:
                continue
            # Crossfade overlapping, offset stretches so the crowd never restarts
            # with a hard edge. No new foreground action or identifiable words.
            start = end - SR
            bed = np.zeros(n + SR, dtype=np.float32)
            sample = np.convolve(mono, np.ones(9)/9, mode="same").astype(np.float32)
            sample *= min(.52, .006 / max(1e-6, float(np.mean(sample**2))**.5))
            ramp = np.sin(np.linspace(0., np.pi/2, SR))**2
            sample[:SR] *= ramp
            sample[-SR:] *= ramp[::-1]
            for at in range(0, len(bed), len(sample)-SR):
                size = min(len(bed)-at, len(sample))
                bed[at:at+size] += sample[:size]
            bed[-SR:] *= ramp[::-1]
            mix[lead+start:lead+start+len(bed)] += bed[:, None] * np.array([.92, 1.06])
            events.append(dict(line=row["line"], when="ambience", cue="street_crowd",
                               start_ms=round((lead+start)*1000/SR),
                               end_ms=round((lead+start+len(bed))*1000/SR)))


def mix_details(mix, voice, row, space, lead, events):
    for cue, frame, mono, variant, distance, source in row.get("_details", []):
        # Keep the centre free for actors. Motion, surface, and playback level are local decisions.
        n = len(mono)
        side = .26 if seed(cue, row["scene"]) % 2 else -.26
        if cue in radio_door.FIXED:
            side = radio_door.SIDE
        motion = np.linspace(0, 1, n, dtype=np.float32)
        prop = row.get("_props", {}).get(frame) if source == "prop" else None
        gesture = row.get("_gesture") if source == "gesture" else None
        envelope = {"near": (1, 1), "far": (.58, .58), "approach": (.36, 1.03),
                    "away": (1, .31), "pass": (.49, .49)}[distance]
        gain = np.linspace(*envelope, n, dtype=np.float32)
        if cue in BEDS:
            # A diffuse background is already mastered well below one-shot actions.
            gain *= 2.35 if distance == "far" else 1.45
        if distance == "pass":
            gain += .42 * np.sin(np.pi * motion)
        pos = np.arange(0, n, 240)
        dry = np.pad(voice[frame:frame+n], (0, 1440))
        energy = np.r_[0, np.cumsum(dry.astype(np.float64)**2)]
        rms = np.sqrt((energy[pos + 1440] - energy[pos]) / 1440)
        gain *= np.interp(np.arange(n), pos, 1 - .39 * np.clip(rms / .095, 0, 1))
        fade = min(n // 3, round((.68 if cue in BEDS else .045) * SR))
        gain[-fade:] *= np.linspace(1, 0, fade)
        if (cue in STEPS and row.get("motion") and distance not in ("pass", "far")
                and row["motion"]["kind"] in radio_motion.TRAVEL):
            sound = radio_motion.walking_sound(mono * gain, row, space, frame-row["start_frame"])[:n]
        else:
            pan = side * 2 * (motion * 2 - 1) if distance == "pass" and cue not in radio_door.FIXED else side
            if prop or gesture:
                left, right = (prop or gesture)["pan"]
                pan = left + (right-left)*motion*motion*(3-2*motion)
            sound = apply_space_to_sfx(mono * gain, space, pan=pan)[:n]
        at = (lead + frame) / SR
        lay(mix, at, sound, 1.0)
        events.append(dict(line=row["line"], cue=cue, variant=variant+1, when="during", aligned="action",
                           distance=distance, source=source, start_ms=round(at*1000), end_ms=round((at+n/SR)*1000)))
        radio_alignment.mark(events[-1], row, frame, lead)
        if gesture:
            events[-1].update(gesture)
        if cue in STEPS:
            events[-1]["surface"] = {"board": "wood", "pavement": "stone"}.get(cue, cue)
        if prop:
            events[-1].update(prop=prop["item"], action=prop["action"], actor=prop["actor"],
                              recipient=prop.get("recipient"), pan=prop["pan"])
            for key in ("material", "place", "staged", "weight", "force", "settling", "contact_offsets_ms", "sequence"):
                if key in prop:
                    events[-1][key] = prop[key]
