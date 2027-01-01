"""Scene air, close movement and object detail on the final dry dialogue clock."""
from functools import lru_cache
from itertools import groupby
from pathlib import Path
import re
import wave

import numpy as np

import radio_alignment
import radio_foley
import radio_floor
from radio_actions import visible
from radio_director import entries
from radio_motion import INDOORS, WALK
from radio_score import SR, seed
from radio_wordmarks import words

ROOT = Path(__file__).parent / "audio" / "environment"
MS = SR // 1000
HOP = 20 * MS
STREET = re.compile(r"\b(?:sokak\w*|sokag\w*|cadde\w*|kaldirim\w*|meydan\w*|dar gecit\w*)\b")
RECALL = re.compile(r"\b(?:dun|eskiden|gecen (?:yil|hafta|gece)|o gun|hatirla\w*|"
                    r"ruya\w*|hayal\w*|anlatti\w*|rivayet\w*|duymustum|gibi|olsaydi|sanmistim|"
                    r"dedigine gore|anlattigina gore|duydum ki|gecen ay|yillar once)\b")


@lru_cache(maxsize=12)
def _sample(name):
    """Only internal cue names are passed here. Missing optional assets leave the old mix intact."""
    try:
        if name == "key_hand":
            return radio_foley.read_sample(name, 0)[:, None]
        with wave.open(str(ROOT / (name + ".wav")), "rb") as w:
            channels = w.getnchannels()
            frames = w.getnframes()
            if (w.getframerate() != SR or w.getsampwidth() != 2 or channels not in (1, 2)
                    or not 0 < frames <= 25*SR):
                return None
            buf = w.readframes(frames)
            if len(buf) == frames*channels*2 and any(buf):
                return np.frombuffer(buf, "<i2").reshape(-1, channels).astype(np.float32)/32768
    except (OSError, EOFError, wave.Error, ValueError, KeyError, IndexError):
        return None


def _rms(x):
    return float(np.sqrt(np.mean(np.square(x), dtype=np.float64))) if x.size else 0.


def _level(voice):
    """Only back off for soft voices. Loud lines should not pull up the room."""
    n = len(voice)//HOP
    if not n:
        return 0.
    blocks = voice[:n*HOP].reshape(-1, HOP)
    rms = np.sqrt(np.einsum("ij,ij->i", blocks, blocks)/HOP)
    active = rms[rms > .006]
    if not len(active):
        return 0.
    return float(np.clip(20*np.log10(np.percentile(active, 60)/.095), -9., 0.))


def _blocked(row):
    return (row.get("music_cue") == "cut_to_silence" or row.get("mode") == "inner"
            or row.get("space") == "telephone" or row.get("ambient_state") == "quiet")


def _air(row):
    if (_blocked(row) or row.get("ambient_state") in ("crowd", "downpour") or row.get("_window_bed")
            or any(d[0] in ("crowd", "crowd_room") for d in row.get("_details", ()))):
        return None
    space = row.get("space")
    if row.get("ambience") in ("rain", "station", "harbor"):
        return row["ambience"]
    if row.get("ambience") == "room" and space in INDOORS:
        return "interior"
    if row.get("ambience") == "none" and space == "exterior_open":
        return "outside"
    return None


def _texture(bus, clip, gain, key):
    """Overlap different sections in equal power. Bound working memory to one clip."""
    rng = np.random.default_rng(key)
    overlap = min(SR, len(clip)//5, len(bus)//3)
    pos = 0
    while pos < len(bus):
        start = int(rng.integers(0, max(1, len(clip)//3)))
        n = min(len(bus)-pos, len(clip)-start)
        t = np.arange(n, dtype=np.float32)
        end = pos+n == len(bus)
        env = np.sin(np.minimum(1., np.minimum(t, n-1-t)/max(1, overlap))*np.pi/2)
        bus[pos:pos+n] += clip[start:start+n]*env*gain
        if end:
            break
        pos += n-overlap


def ambience(bed, rows, lines, voice, series, *, onsite=False):
    """Feed the original window, ducking, silence and transition processing."""
    for (_, kind), group in groupby(zip(rows, lines, strict=True),
                                    lambda pair: (pair[0]["scene"], _air(pair[0]))):
        group = list(group)
        if not kind:
            continue
        first, last = group[0][0], group[-1][0]
        a, b = first["start_frame"], last["end_frame"]
        if b-a < SR or not 0 <= a < b <= len(bed):
            continue
        if kind in ("rain", "station", "harbor"):
            # Use the existing location recording. Leave the stereo platform alone.
            if kind == "station" and onsite and first.get("space") == "exterior_open":
                continue
            clip = bed[a:b]
            rms = _rms(clip)
            if rms <= .0001:
                continue
            gain = min(6., -37 + _level(voice[a:b]) - 20*np.log10(rms), -16 - 20*np.log10(np.max(abs(clip))))
            if gain >= .75:
                ramp = min(b-a, SR)//2
                scale = 10**(gain/20)
                edge = np.linspace(1, scale, ramp, dtype=np.float32)
                clip[:ramp] *= edge
                clip[ramp:-ramp] *= scale
                clip[-ramp:] *= edge[::-1]
                first["scene_air"] = dict(cue=kind, end_line=last["line"], gain_db=round(float(gain), 1))
            continue
        if kind == "outside" and not any(
            r.get("action_frame") != "reported" and not RECALL.search(words(line["text"])) and
            (r.get("_tone") == "street" or r.get("during") == "outside_walk"
             or (r["mode"] == "narration" and STREET.search(words(line["text"]))))
            for r, line in group
        ):
            continue
        raw = _sample(kind)
        if raw is None:
            continue
        # Do not stack a second room over a stronger authored bed.
        target = 10**(((-42 if kind == "interior" else -34) + _level(voice[a:b]))/20)
        power = target**2 - _rms(bed[a:b])**2
        if power <= 0:
            continue
        mono = raw.mean(axis=1)
        _texture(bed[a:b], mono, np.sqrt(power)/max(.001, _rms(mono)),
                 seed(series, first["line"], kind))
        first["scene_air"] = dict(cue=kind, end_line=last["line"])


# Short sources use peak levels. Continuous sources use RMS before speech protection.
LEVELS = {"fire": -39, "water": -33, "carriage": -27, "boards": -30,
          "sleeve": -19, "paper_tear": -17, "floor_creak": -20, "dismount": -20, "key_hand": -18}
BEDS = {"fire", "water", "carriage"}
CORRIDOR = {"boards", "stone_steps", "carpet_steps"}
LEVELS.update(stone_steps=-32, carpet_steps=-34)
KEYS = {"keys", "keyring", "keys_jingle", "key_hand", "key_pocket", "key_firm"}
CONFLICTS = {
    "floor_creak": {"creaky_floor", "creak"},
    "paper_tear": {"paper", "page_turn", "newsprint", "sheet", "leaf", "page_single", "letter_unfold"},
    "sleeve": {"cloth", "cloth_drop", "leather"}, "carriage": {"horse", "carriage"},
    "water": {"waves", "water"},
    "key_hand": KEYS, "dismount": WALK | radio_foley.STEPS,
}
ACTIONS = {
    "paper_tear": r"(?:kagidi|mektubu|zarfi|sayfayi) (?:ikiye |hizla )?yirt(?:ti[mnk]?|arak|ip|iyor\w*)|"
                  r"(?:duvar kagidindan|kagittan) (?:bir )?parca (?:kaldi|koptu)",
    "sleeve": r"(?:bilegimi|bilegini|kolumu|kolunu|kolumdan|kolundan|yakamdan|yakasindan|"
              r"yenimden|kolumun yeninden) (?:sikica |usulca |hafifce )?(?:tuttu[mnk]?|yakaladi[mnk]?|"
              r"cekti[mnk]?|kavradi[mnk]?|yokladi[mnk]?|tutup|tutuyor\w*)",
    "floor_creak": r"(?:tahta\w*|doseme\w*|parke\w*|basamak\w*) (?:hafifce |ayagimin altinda )?gicirdadi",
    "boards": r"(?:(?:(?:tas|mermer|ahsap|hali kapli) )?koridor\w*|tahta doseme\w*|ahsap zemin\w*) "
              r"(?:boyunca |sonunda |uzerinde |sessizce |"
              r"saga |sola |yavasca ){0,3}(?:dondu[mnk]?|yurudu[mnk]?|ilerledi[mnk]?|gecti[mnk]?)",
    "fire": r"(?:somine\w*|soba\w*|kamp atesi|odunlar) (?:bir |ates\w* |odunlar |gurul gurul |hafifce ){0,2}"
            r"(?:yaniyor(?:du)?|citirdiyor(?:du)?|alevlendi|tutus(?:tu|uyor))",
    "water": r"(?:selale\w*|caglayan\w*) (?:sesi |hemen |yanimizda |dibinde |onunde |yaninda |oyle ){0,3}"
             r"(?:gurledi|gurluyor(?:du)?|cagliyordu|cagliyor|durdu[mnk]?|yankilandi|ulasti[mnk]?)",
}
ACTIONS = {name: re.compile(r"\b(?:" + pattern + r")\b") for name, pattern in ACTIONS.items()}
RIDE = re.compile(r"\b(fayton|at arabasi|araba)(?:a|ya|na|da|nda|nin|min)? "
                  r"(?:(?:icinde |hizla |yavasca )?(?:bindi[mnk]?|hareket etti|yola (?:koyuldu|cikti)|"
                  r"ilerliyordu)|yerimi(?:zi)? (?:aldim|aldik))\b")
STOP = re.compile(r"\b(?:burada iniyoruz|(?:fayton|at arabasi|araba) durdu|"
                  r"(?:fayton|at arabasi|araba)(?:dan|ndan) indi[mnk]?)\b")


def _present(row, *, boundary=True):
    return (not _blocked(row) and row.get("action_frame") != "reported" and not row.get("_overlap")
            and not row.get("_directed_cues") and not row.get("attention_skipped")
            and not row.get("_holds") and (not boundary or row.get("boundary") != "tahmini"))


def _position(row, text, hit, start=False):
    char = hit.start() if start else hit.end()-1
    if row.get("_clock"):
        return radio_alignment.locate(row, char, progress=.06 if start else .60)
    a, b = row["start_frame"], row["end_frame"]
    # Place on the verb rather than the last character of a short utterance.
    if not start:
        left = text.rfind(" ", hit.start(), hit.end())+1
        char = left + .55*(hit.end()-left)
    return a + round((b-a)*char/len(text))


def _match(pattern, raw, text):
    return next((hit for hit in pattern.finditer(text) if visible(raw, *hit.span())), None)


def plan(rows, lines, direction, voice):
    """Only add actions on the represented stage. A director's exclusion wins."""
    skip = {e["line"] for e in entries(direction, "effects") if e.get("distance") == "skip"}
    actions = []
    for i, (r, line) in enumerate(zip(rows, lines, strict=True)):
        if not _present(r, boundary=False) or r["line"] in skip:
            continue
        raw = line["text"]
        text = words(raw)
        if RECALL.search(text):
            continue
        a, b = r["start_frame"], r["end_frame"]
        space = r.get("space")
        outside = space == "exterior_open"
        next_row = rows[i+1] if i+1 < len(rows) and rows[i+1]["scene"] == r["scene"] else None
        # Two independent observations: a key in view, followed by its actual lock cue.
        # A question by itself must not produce the sound of a key.
        if (next_row and _present(next_row, boundary=False) and next_row["line"] not in skip
                and next_row["start_frame"]-b <= SR and b-a <= 4*SR
                and next_row.get("during") == "lock_click" and re.search(r"\banahtar\w*\b", text)
                and not re.search(r"\b(?:yok\w*|degil\w*|kayip|kaybet\w*|unutt\w*|olsa\w*)\b", text)
                and i and rows[i-1]["scene"] == r["scene"] and _present(rows[i-1])
                and rows[i-1]["line"] not in skip):
            left = rows[i-1]["end_frame"]+40*MS
            if 190*MS <= a-left <= SR and _rms(voice[max(left, a-410*MS):a-25*MS]) < .008:
                actions.append((r, "key_hand", max(left, a-410*MS), a-25*MS))
        if r["mode"] != "narration" or not _present(r):
            continue
        for name, pattern in ACTIONS.items():
            if name in ("boards", "floor_creak") and space not in INDOORS:
                continue
            if name == "water" and not outside:
                continue
            if name == "fire" and r.get("ambience") == "rain" and outside:
                continue
            hit = _match(pattern, raw, text)
            if not hit:
                continue
            at = _position(r, text, hit, start=name in BEDS or name == "boards")
            end = b
            if name == "boards":
                surface = radio_floor.material(hit[0]) or radio_floor.ROOMS.get(space)
                if surface not in radio_floor.STEPS:
                    continue
                if surface != "wood":
                    name = surface + "_steps"
                # A corridor may end half-way through a long narrated sentence.
                end = min(end, _position(r, text, hit) + SR)
            if name in ("fire", "water"):
                # Carry the environment across a reply without chasing references to past events.
                for j in range(i+1, min(len(rows), i+6)):
                    follow = rows[j]
                    if (follow["scene"] != r["scene"] or follow.get("space") != space
                            or not _present(follow) or follow["line"] in skip
                            or follow.get("during", "none") != "none"
                            or re.search(r"\b(?:sondu|sondurdu\w*|uzaklasti\w*|kesildi|sustu|ciktik)\b",
                                         words(lines[j]["text"]))):
                        break
                    end = follow["end_frame"]
            if next_row and name not in BEDS and name not in CORRIDOR:
                end = min(end+SR//2, next_row["start_frame"]-40*MS)
            actions.append((r, name, at, end))
        ride = _match(RIDE, raw, text)
        if (not ride or not outside or (ride[1] == "araba" and r.get("_period") != "horse_age")
                or _sample("carriage") is None or r.get("during", "none") != "none"
                or any(d[0] == "horse" for d in r.get("_details", ()))):
            continue
        if ride.start() < len(text)*.55:
            at = max(a-SR//3, rows[i-1]["end_frame"] if i else 0)
        else:
            at = _position(r, text, ride, start=True)
        end = b
        for j in range(i, min(i+6, len(rows))):
            other = rows[j]
            if (other["scene"] != r["scene"] or not _present(other) or other["line"] in skip
                    or other.get("space") != space or other["start_frame"] > at+18*SR):
                break
            phrase = words(lines[j]["text"])
            stop = _match(STOP, lines[j]["text"], phrase)
            if stop and (j != i or stop.start() > ride.end()):
                end = _position(other, phrase, stop, start=True)
                if (stop[0] == "burada iniyoruz" and j+1 < len(rows) and _present(rows[j+1])
                        and rows[j+1]["line"] not in skip):
                    land = other["end_frame"]
                    if rows[j+1]["scene"] == r["scene"] and rows[j+1]["start_frame"]-land >= 240*MS:
                        actions.append((other, "dismount", land, rows[j+1]["start_frame"]-20*MS))
                break
            if j > i and (other.get("_setting") or other.get("during", "none") != "none"):
                break
            end = other["end_frame"]
        if end-at >= 2*SR:
            if r.get("_setting", (None,))[0] == "carriage":
                r.pop("_setting")
            actions.append((r, "carriage", at, end))
    return actions


def _range(event, lead):
    return event["start_ms"]*MS-lead, event["end_ms"]*MS-lead


def _balance(bus, voice, lead, rows, cues):
    """Raise quiet, isolated close-up effects only. Never sum boosts on overlaps."""
    ordered = sorted(cues, key=lambda e: e["start_ms"])
    last = -1
    for i, event in enumerate(ordered):
        a, b = _range(event, lead)
        prior, last = last, max(last, b)
        name = event.get("cue") or event.get("after")
        row = rows[event["line"]-1]
        movement = row.get("motion") or {}
        paced = bool(name in WALK and event.get("source") == "movement" and movement.get("contacts"))
        # A shared recording can have real pause boundaries on both sides.
        # Unlock only this isolated recorded walk, never other effects in it.
        verified = paced and movement.get("verified_edges")
        if (a < prior or a < 0 or b > len(voice) or b-a < 60*MS or not _present(row, boundary=not verified)
                or (i+1 < len(ordered) and _range(ordered[i+1], lead)[0] < b)
                or event.get("distance", "near") != "near" or event.get("force") in ("soft", "gentle")
                or event.get("source") == "period"):
            continue
        walk = name in WALK or name in radio_foley.STEPS
        if not (walk or (event.get("source") in {"prop", "gesture", "contact", "local"}
                         and name not in radio_foley.BEDS)
                or name in KEYS | {"lock_click", "door_close", "door_creak_open", "paper", "page_turn",
                                  "keys_jingle", "glass_set", "newsprint", "volumes", "latch"}):
            continue
        clip = bus[lead+a:lead+b]
        peak = float(np.max(np.abs(clip)))
        if peak < .002:
            continue
        reference = _level(voice[row["start_frame"]:row["end_frame"]])
        gain = min(9. if walk else 4., (-17 if walk else -16) + reference - 20*np.log10(peak))
        if paced:
            # Retain the surface contrast and distance across the whole
            # stride. Normalizing each step would undo the retreat.
            gain = min(gain, 3. if event.get("surface") == "carpet" else 6.)
        if gain < .75:
            continue
        ramp = np.clip(np.minimum(np.arange(len(clip)), np.arange(len(clip))[::-1])/(12*MS), 0, 1)
        clip *= (1 + (10**(gain/20)-1)*ramp[:, None])
        event["detail_gain_db"] = round(float(gain), 1)


def _render(name, clip, voice, key):
    n = len(voice)
    bed = name in BEDS or name in CORRIDOR
    start = 0
    if name in ("water", "fire") and n < len(clip):
        start = key % (len(clip)-n+1)
    sound = clip[start:start+n]
    peak = float(np.max(np.abs(sound)))
    scale = _rms(sound) if bed else peak
    if scale < .0001:
        return None
    level = LEVELS[name] + _level(voice)
    gain = min(10**(level/20)/scale, .174/peak)
    # One smooth control curve for both ears. Leave consonants and soft endings clear.
    rms = np.sqrt(np.mean(np.pad(voice, (0, (-n) % HOP)).reshape(-1, HOP)**2, axis=1))
    activity = np.convolve(np.pad(np.clip(rms/.085, 0, 1), 4), np.hanning(9)/4, "valid")
    t = np.arange(n, dtype=np.float32)
    duck = 1 - .35*np.interp(t, np.arange(len(activity))*HOP, activity)
    fade = min(n//3, (750 if name in BEDS else 160 if bed else 15)*MS)
    env = np.clip(np.minimum(t, n-1-t)/max(1, fade), 0, 1)
    pos = .23 if key % 2 else -.23
    if name in CORRIDOR:
        pos = np.linspace(-pos, pos, n)
    pan = np.sqrt(np.array([1-pos, 1+pos], np.float32).T)
    return sound*pan*(gain*env*duck)[:, None]


def mix(bus, voice, rows, lead, events, actions, series):
    cues = [e for e in events if e.get("line") and "end_ms" in e and
            (e.get("when") in ("before", "during", "after") or e.get("after"))]
    _balance(bus, voice, lead, rows, cues)
    for row, name, at, stop in sorted(actions, key=lambda v: v[2]):
        anchor = at
        if name in CORRIDOR:
            # Let a preceding touch settle before the first step. Preserve the
            # destination and the word reference, never move a foot across a cut.
            for event in cues:
                left, right = _range(event, lead)
                if (event.get("source") == "environment" and event.get("cue") not in BEDS
                        and left <= anchor < right+100*MS and right-anchor <= 450*MS):
                    at = max(at, right+110*MS)
        if name in ("stone_steps", "carpet_steps"):
            count = min(5*SR, stop-at, len(voice)-at)
            if count < SR:
                continue
            try:
                clip = radio_foley.corridor(name.split("_")[0], count, row, series)[:, None]
            except (OSError, KeyError, ValueError, EOFError, wave.Error):
                continue
        else:
            clip = _sample(name)
        if clip is None:
            continue
        end = min(at+len(clip), stop, len(voice))
        if at < 0 or end-at < (SR if name in BEDS else 600*MS if name in CORRIDOR else 130*MS):
            continue
        # Leave existing chair, breath, cloth and prop cues undisturbed.
        family = (CORRIDOR | WALK | radio_foley.STEPS if name in CORRIDOR
                  else CONFLICTS.get(name, set()) | {name})
        for event in cues:
            left, right = _range(event, lead)
            close = left < end+100*MS and right > at-100*MS
            if (event.get("cue") or event.get("after")) in family and (
                    event["line"] == row["line"] or close):
                break
            if close and name not in BEDS and event.get("cue") not in BEDS:
                break
        else:
            sound = _render(name, clip, voice[at:end], seed(series, row["line"], name))
            if sound is None:
                continue
            bus[lead+at:lead+end] += sound
            event = dict(line=row["line"], when="during", cue=name, source="environment",
                         aligned="continuous" if name in BEDS else "action",
                         start_ms=round((at+lead)/MS), end_ms=round((end+lead)/MS))
            if name in CORRIDOR:
                event["surface"] = "wood" if name == "boards" else name.split("_")[0]
            radio_alignment.mark(event, row, anchor, lead)
            if anchor != at:
                event["shift_ms"] = round((at-anchor)/MS)
            cues.append(event)
            events.append(event)
