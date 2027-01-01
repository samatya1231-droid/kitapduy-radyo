"""Close contacts on the edited dialogue clock. No generated speech or external samples."""
import re
import wave
import numpy as np

import radio_alignment
import radio_continuity
import radio_foley
from radio_actions import visible, words
from radio_score import SR


_REMOTE = re.compile(r"\b(?:guya|diye|dedi|demisti|sanki|hayal\w*|ruya\w*|hatirla\w*|eskiden|dun|"
                     r"anlatti\w*|az kalsin|neredeyse|belki|ifadesinde|farz|dusundum|sandim)\b")
_CUP = re.compile(r"\b(?:bardag|fincan|kadeh)(?:i|imi|ini) (?:(?:usulca|yavasca) )?"
                  r"(?:masaya|sehpaya|tezgaha|tabagina) (?:koydu[mk]?|birakti[mk]?)\b")
_STIR = re.compile(r"\b(?:kasigi (?:benim |onun )?(?:bardag|fincan)(?:imda|inda|da) "
                   r"(?:cevirdi[mk]?|cevirmeye basladi[mk]?)|(?:cayi|kahveyi) kasikla karistirdi[mk]?)\b")
_DROP = re.compile(r"\b(?:bir |tek bir )?anahtar(?:la bir (?:kagit|not))? (?:yere |masaya )?dustu$")
_INSERT = re.compile(r"\b(?:kilide|kilidine) (?:anahtari )?(?:soktu[mk]?|takti[mk]?)\b")
_TURN = re.compile(r"\b(?:anahtari |bir daha |tekrar |yeniden )?cevirdi[mk]?(?: ve (?:kilit |kapi )?acildi)?$")
_SAMPLES = {
    # Milliseconds from first contact, recording, take, relative gain
    "table": [(0, "saucer", 0, .98), (6, "glass", 7, .57), (115, "saucer", 1, .15)],
    "stir": [(0, "glass", 7, .36), (126, "glass", 1, .17), (260, "glass", 7, .27),
             (372, "glass", 3, .13), (500, "glass", 7, .19)],
    "single": [(0, "key_set", 0, 1.05)],
    "insert": [(0, "key_insert", 0, 1.6)],
    "turn": [(0, "key_turn", 0, 1.16)],
}


def sound(kind):
    try:
        parts = [(ms*(SR//1000), radio_foley.read_sample(name, index), gain)
                 for ms, name, index, gain in _SAMPLES[kind]]
    except (KeyError, OSError, ValueError, IndexError, EOFError, wave.Error):
        return None
    out = np.zeros(max(at+len(x) for at, x, _ in parts), np.float32)
    for at, x, gain in parts:
        y = x*gain
        n = min(len(y), SR//50)
        y[-n:] *= np.linspace(1, 0, n)
        out[at:at+len(x)] += y
    return out


def _rest(row, char, gaps):
    """A punctuation mark alone is never a reason to move a contact."""
    clock = row["_clock"]
    for i, (a, b, _, end, source) in enumerate(clock[:-1]):
        if not a <= char < b:
            continue
        slack = round((.22 if source == "word" else .10)*SR)
        hits = [(u, v) for u, v in gaps if v-u >= .252*SR and abs(u-end) <= slack and v < clock[-1][3]
                and u < clock[i+1][3] and clock[-1][3]-end > .65*SR]
        if len(hits) == 1:
            u, v = hits[0]
            return i, u+round(.032*SR), v


def _clause(row, match, raw, audio, gaps):
    """Recover a skipped clause break when the local estimated word clock slipped.

    A missing pause earlier in a paragraph can pull all subsequent words into
    the wrong clause. Accept a single wide gap that agrees independently with
    the amount of speech on BOTH sides. Never override verified word marks.
    """
    clock = row["_clock"]
    if not gaps or clock[0][-1] != "speech":
        return None
    tokens = words(raw).split()
    index = len(words(raw)[:match.end()].split())-1
    if index < 1 or len(tokens)-index < 3 or len(tokens) != len(clock):
        return None
    breaks, count = [], 0
    for sentence in re.finditer(r"[^.!?…;]+[.!?…;]+", raw):
        count += len(words(sentence[0]).split())
        breaks.append(count)
    if index+1 not in breaks:
        return None
    speech = radio_alignment._speech(audio)
    if speech is None or len(speech) < 180:
        return None
    speech = speech*radio_alignment.HOP + row["start_frame"]
    weights = np.cumsum([radio_alignment.speech_weight(t) for t in tokens])
    fractions = weights/weights[-1]
    target = fractions[index]
    hits = []
    for u, v in gaps:
        if v-u < .36*SR or v+.55*SR > speech[-1]:
            continue
        portion = np.searchsorted(speech, u)/len(speech)
        if (abs(portion-target) <= .045
                and all(abs(portion-fractions[b-1]) > .075 for b in breaks if b != index+1)):
            # Keep a soft word-final consonant clear when the acoustic boundary is approximate.
            lead = min(.115*SR, (v-u)*.18)
            hits.append((index, u+round(lead), v))
    if len(hits) == 1:
        return *hits[0], "clause"


def _place(row, cue, kind, hit):
    if not hit:
        return False
    i, at, stop, *method = hit
    x = sound(kind)
    if x is None:
        return False
    room = min(stop, row["end_frame"])-at
    if room < min(len(x), (.38 if kind == "insert" else .22)*SR):
        return False
    if room < len(x):
        x = x[:room].copy()
        x[-SR//20:] *= np.linspace(1, 0, SR//20)
    if method:
        row.setdefault("_hits", {})[at] = (i+1, at, at, method[0])
    else:
        radio_alignment.register(row, i, at)
    row.setdefault("_details", []).append((cue, at, x, 0, "near", "contact"))
    return True


def stage(rows, lines, voice, find_pauses, direction):
    """Keep explicit edits, memories, occupied beats and uncertain speakers out of this pass."""
    skipped = {e["line"] for e in radio_foley.entries(direction, "effects") if e.get("distance") == "skip"}
    for n, (r, line) in enumerate(zip(rows, lines, strict=True)):
        if (not radio_continuity.present(r) or r["mode"] != "narration" or not r.get("_clock")
                or r["line"] in skipped or r.get("before", "none") != "none"
                or r.get("during", "none") != "none" or r.get("_directed_cues")
                or r.get("_during_frame") is not None or r.get("_after") or r.get("reaction")
                or r.get("_details") or r.get("_actions") or r.get("motion")
                or line.get("action_frame") == "reported"):
            continue
        if n+1 < len(rows):
            beat = lines[n+1].get("sound_beat")
            if ((rows[n+1].get("reaction") or {}).get("slot") == "after"
                    or (isinstance(beat, dict) and beat.get("slot") == "after")):
                continue
        raw, cue = line["text"], r.get("after", "none")
        text = words(raw)
        if _REMOTE.search(text) or any(c in raw for c in '«»“”"?'):
            continue
        clock, a, b = r["_clock"], r["start_frame"], r["end_frame"]

        def pause(match):
            audio = voice[a:b]
            gaps = [(a+u, a+v) for u, v in find_pauses(audio, min_ms=180, thresh_db=-44)]
            hit = _rest(r, match.end()-1, gaps)
            if hit or clock[0][-1] != "speech":
                return hit
            # Recheck a loud take at 24 dB below its active level, capped at -39 dBFS.
            level = 10*np.log10(1e-12+np.mean(np.square(audio, dtype=np.float64)))
            threshold = min(-39., level-24.)
            if threshold > -44:
                gaps = [(a+u, a+v) for u, v in find_pauses(audio, min_ms=180, thresh_db=threshold)]
            hit = _clause(r, match, raw, audio, gaps)
            if not hit:
                print(f"Temas · {r['line']}. replikte {len(gaps)} durak incelendi. "
                      "Harekete uygun tek bir boşluk bulunamadı.")
            return hit

        def sole(pattern):
            hits = list(pattern.finditer(text))
            if len(hits) == 1 and visible(raw, *hits[0].span()):
                return hits[0]

        if cue in ("glass_set", "glass") and (hit := sole(_CUP)):
            r["_contact"] = "table"
            if _place(r, cue, "table", pause(hit)):
                r["after"] = "none"
                r["_retimed"] = True
        elif cue == "none" and (hit := sole(_STIR)):
            if hit.end() == len(text) and len(clock) >= 2:
                at = max(clock[-2][2], clock[-1][3]-round(.53*SR))
                _place(r, "glass", "stir", (len(clock)-1, at, b))
            else:
                _place(r, "glass", "stir", pause(hit))
        elif cue in ("keys", "keys_jingle") and sole(_DROP) and not re.search(
                r"\b(?:iki|uc|dort|birkac|demet\w*|anahtarlar\w*|\d+)\b", text):
            r["_contact"] = "single"
        elif (cue == "lock_click" and re.search(r"\banahtari\b", text)
              and (hit := sole(_INSERT)) and (turn := sole(_TURN)) and hit.end() < turn.start()):
            r["_contact"] = "turn"
            _place(r, "key_insert", "insert", pause(hit))
