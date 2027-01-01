"""One musical idea for a whole book, played on the final dialogue clock."""
from dataclasses import dataclass
from itertools import groupby

import numpy as np

import radio_dynamics
import radio_genre
import radio_score as score
from radio_score import SR


BANK = score.AUDIO_DIR / "score" / "solo-notes.flac"
# Four seconds per note. Pitches are sounding MIDI numbers.
SAMPLES = {"piano": (0, (48, 55, 60, 67, 72)), "bow": (5, (43, 50, 57, 60)),
           "pizz": (9, (43, 50, 57, 60)), "violin": (13, (60, 67))}
NAMES = {"opening": "Eserin ana teması", "intimate": "Yakınlık ve hatırlama",
         "question": "Gizem", "danger": "Yaklaşan tehlike", "motion": "Hareket",
         "relief": "Rahatlama", "return": "Temanın dönüşü",
         "unresolved": "Devam edecek", "final": "Çözülme"}
COLOUR = {"polisiye": "question", "dram": "intimate", "macera": "motion",
          "gerilim": "danger", "romantik": "intimate", "tarih": "return", "korku": "danger",
          "komedi": "relief", "fantastik": "return", "bilimkurgu": "question"}


@dataclass(frozen=True)
class Theme:
    key: str
    root: int
    notes: tuple
    beats: tuple
    speed: float


def identity(series, genre):
    """Episode number, cast order and TTS provider never select the tune."""
    key = score.seed(radio_genre.STORY_STYLE, series)
    rng = np.random.default_rng(key)
    root = 55 + int(rng.integers(8))
    scale = ((0, 2, 4, 7, 9, 12) if genre in ("macera", "komedi", "romantik", "fantastik")
             else (0, 2, 3, 7, 10, 12))
    # A call, a breath, then a two-note answer within the same octave.
    steps = [int(rng.integers(3))]
    for i in range(1, 5):
        options = [k for k in range(6) if 0 < abs(k-steps[-1]) <= (3 if i == 3 else 2)]
        if i == 2 and steps[0] in options and len(options) > 1:
            options.remove(steps[0])
        steps.append(int(rng.choice(options)))
    beats = (0., float(rng.choice((.5, .75, 1.))), 1.5,
             float(rng.choice((2.75, 3., 3.25))), float(rng.choice((3.75, 4., 4.5))))
    speed = float(np.clip(score.PALETTES[genre][-1], .61, 1.02))*float(rng.uniform(.93, 1.07))
    return Theme(f"{key:016x}", root, tuple(root+scale[i] for i in steps), beats, speed)


def _note(bank, instrument, pitch, seconds):
    offset, pitches = SAMPLES[instrument]
    j = min(range(len(pitches)), key=lambda i: abs(pitch-pitches[i]))
    sample = bank[offset+j]
    step = 2.**((pitch-pitches[j])/12.)
    count = min(round(seconds*SR), int((len(sample)-1)/step))
    t = np.arange(count)
    position = t*step
    left = position.astype(int)
    w = position-left
    audio = sample[left]*(1.-w) + sample[left+1]*w
    attack, release = (.32, .62) if instrument in ("bow", "violin") else (.009, .32)
    edge = np.minimum(1., np.minimum(t/min(count*.34, attack*SR),
                                     (count-1-t)/min(count*.49, release*SR)))
    return audio*np.sin(.5*np.pi*edge)**2


def phrase(bank, theme, variation, frames, *, actor=None, colour=None, piano_only=False):
    """The book owns the tune. A character answers it with a stable rhythm."""
    part = colour or variation
    dark = part in ("danger", "question", "unresolved")
    bright = part in ("motion", "relief")
    speed = theme.speed*(.81 if bright else 1.11 if part == "intimate" else 1.)
    if variation in ("final", "unresolved"):
        speed *= 1.12
    beat = min(speed, (frames/SR-1.55)/theme.beats[-1])
    if beat <= 0:
        raise ValueError("Tema için süre yetersiz.")
    out = np.zeros((frames, 2), np.float32)
    root = theme.root

    def play(instrument, at, pitch, length, gain, pan):
        if piano_only and instrument != "piano":
            return
        duration = min(length, frames/SR-at)
        if duration > .12:
            score.lay(out, at, _note(bank, instrument, pitch, duration), gain, pan)

    start = .39
    play("bow", .04, root-12, 2.95*beat+.72, .29, -.18)
    play("bow", 2.55*beat, root-5, 2.4*beat+1.12, .23 if dark else .18, .17)
    if dark or bright:
        for j, pulse in enumerate((.12, 1.62, 2.48, 3.8)):
            play("pizz", pulse*beat, root-(12 if j%2 == 0 else 5), .84, .31 if bright else .19, -.14)
    notes = list(theme.notes)
    if variation == "unresolved":
        notes[-1] = root+2 if notes[-2] != root+2 else root+7
    elif variation == "final":
        notes[-1] = root+12 if notes[-2] > root+6 else root
    # A short closing tail has room for the answer, not the entire tune sped up.
    short = piano_only and frames < 4.7*SR
    if short:
        beat = min(speed, (frames/SR-1.55)/(theme.beats[-1]-theme.beats[-2]))
    for i, (note, at) in enumerate(zip(notes, theme.beats)):
        if short:
            if i < 3:
                continue
            at -= theme.beats[-2]
        length = (1.42, .91, 1.71, 1.03, 2.32)[i]*beat
        gain = (.87, .57, .72, .76, .58)[i]
        play("piano", start+at*beat, note, length+.34, gain, -.095)
    # Vary the countervoice only after the call. A cast slot can change
    # between episodes, the name of the character remains the same.
    offset = score.seed(theme.key, actor or "") % 3
    if variation in ("final", "unresolved"):
        end = start+theme.beats[-1]*beat
        play("bow", end-.15, root-12 if variation == "final" else root-5, 2.05, .34, -.14)
    elif part in ("intimate", "relief", "return"):
        play("violin", start+beat*(1.66+.16*offset), notes[2], 2.25*beat, .19, .29)
    elif actor:
        play("pizz", start+beat*(2.01+.15*offset), root-5, .74, .28, .21)

    for delay, scale in ((.033, .13), (.058, .085), (.094, .048)):
        d = round(delay*SR)
        out[d:] += out[:-d, ::-1]*scale
    return score._finalize_cue(out, frames)



def _colour(row, genre):
    """Use existing direction. A hidden emotion must not give the plot away."""
    beat = row.get("acting") or {}
    feeling = beat.get("emotion") if beat.get("stage") != "held" else None
    mood = row.get("_mood")
    tone = row.get("_tone")
    if feeling in ("fear", "tension", "anger") or tone == "danger":
        return "danger"
    if feeling in ("relief", "joy"):
        return "relief"
    if (feeling in ("sorrow", "shame") or tone == "intimate"
            or mood in ("memory", "empty_chair") or row.get("affection")):
        return "intimate"
    if (feeling in ("doubt", "worry") or tone == "inquiry"
            or mood in ("trace", "deduction", "inquiry", "reveal")):
        return "question"
    if feeling == "urgency" or tone == "street" or mood == "street":
        return "motion"
    return COLOUR[row.get("score_theme", genre)]


def _protected(row):
    return (row.get("music_mode") == "none" or row.get("music_cue", "none") != "none"
            or row.get("_overlap") or row.get("_holds") or row.get("_admission_window")
            or row.get("space") == "telephone" or row.get("response") == "admit"
            or row.get("reply_alignment") == "uncertain")


def piano_scenes(info, spans, series, genre, lead, end):
    """Keep automatic, sustained theme scenes clear of the repeating accompaniment."""
    if (not series or not BANK.is_file() or genre not in COLOUR
            or any(s["theme"] not in COLOUR for s in info.values())
            or score.has_music_stems({genre, *(s["theme"] for s in info.values())})):
        return {}
    return {sc: (max(lead, round(a*SR)), min(end, round(b*SR)))
            for sc, (a, b) in spans.items() if info[sc]["mode"] == "theme"
            and info[sc]["last_s"]-info[sc]["first_s"] >= 16}


def piano_return(series, genre, size, variation):
    bank = score._decode_stem_file(BANK)[:, 0].reshape(15, 4*SR)
    return .64*phrase(bank, identity(series, genre), variation, size, piano_only=True)


def _ranges(bus, gate, rows, lead, events, moments, presenter, piano=None):
    """Find continuous scored passages. Silent intervals are never reinstated."""
    hop = SR//10
    n = len(bus)//hop
    chunks = bus[:n*hop].reshape(n, hop*2)
    energy = np.einsum("ij,ij->i", chunks, chunks)
    active = energy > 2*hop*.001**2
    # Allow the original quiet attack and decay at the edges of the file,
    # without treating an empty pre-roll as an invitation to play.
    if not presenter and n >= 4:
        active[:2] = energy[:2] > 0
        active[-2:] = energy[-2:] > 0
    # These explicitly scored spans start empty to avoid generating a loop.
    # Apply the same cuts, director reservations and protected speech to both.
    for a, b in (piano or {}).values():
        active[(a+hop-1)//hop:b//hop] = True
    active &= gate[:n*hop].reshape(n, hop).min(axis=1) > .99

    def reserve(a, b):
        active[max(0, a//hop-1):max(0, (b+hop-1)//hop+1)] = False

    for m in moments:
        if m.music:
            reserve(lead+m.start, lead+m.end)
    for e in events:
        if (e.get("when") == "music" and
                not (e.get("music") and e.get("piece") and e.get("cue") == e["piece"])):
            reserve(round(e["start_ms"]*SR/1000), round(e["end_ms"]*SR/1000))
    for _, group in groupby(rows, key=lambda r: r["scene"]):
        scene = list(group)
        muted = False
        for r in scene:
            if r.get("music_cue") == "cut_to_silence":
                muted = True
            elif r.get("music_cue") == "theme_enter":
                muted = False
            if muted or _protected(r):
                reserve(lead+r["start_frame"], lead+r["end_frame"])
        lo = max(0, (lead+scene[0]["start_frame"]+hop-1)//hop)
        hi = min(n, (lead+scene[-1]["end_frame"])//hop)
        if not presenter and scene[0] is rows[0] and not _protected(rows[0]):
            lo = 0
        if not presenter and scene[-1] is rows[-1] and not muted and not _protected(rows[-1]):
            hi = n
        if hi <= lo:
            continue
        edges = np.flatnonzero(np.diff(np.r_[False, active[lo:hi], False]))
        for left, right in edges.reshape(-1, 2):
            if right-left >= 47:
                end = (lo+int(right))*hop
                if not presenter and end == n*hop and np.all(gate[end:] > .99):
                    end = len(bus)
                yield scene, (lo+int(left))*hop, end


def _blend(bed, clip, *, first, last):
    """Replace the accompaniment briefly at comparable power, before speech ducking."""
    size = len(bed)
    power = np.mean(bed**2, axis=1)
    cumulative = np.cumsum(np.r_[0., power], dtype=np.float64)
    t = np.arange(size)
    lo, hi = np.maximum(t-SR//4, 0), np.minimum(t+SR//4, size)
    local = np.sqrt((cumulative[hi]-cumulative[lo])/(hi-lo))
    # Do not follow individual attacks. Follow the room left by the original score.
    level = min(score.TARGET_RMS, float(np.sqrt(np.mean(power))))
    gain = np.minimum(level, 1.5*local)/score.TARGET_RMS
    edge = np.ones(size)
    if not first:
        edge = np.minimum(edge, t/(.76*SR))
    if not last:
        edge = np.minimum(edge, (size-1-t)/(.76*SR))
    angle = np.sin(.5*np.pi*edge)**2 * np.pi/2
    bed[:] = bed*np.cos(angle[:, None]) + clip*(gain*np.sin(angle))[:, None]


def arrange(bus, rows, series, genre, lead, gate, events, moments, *, continues, presenter=False, piano=None):
    """Play the call, infrequent variations, and a cadence when the scene allows."""
    if not rows or genre not in COLOUR or not series or not BANK.is_file():
        return
    # A production with its own stems retains the director's score.
    colours = {genre, *(r.get("score_theme", genre) for r in rows)}
    if not colours.issubset(COLOUR) or score.has_music_stems(colours):
        return
    theme = identity(series, genre)
    bank = None
    last = previous = None
    finish = lead+rows[-1]["end_frame"]
    played = set()
    for scene, lo, hi in _ranges(bus, gate, rows, lead, events, moments, presenter, piano):
        sc = scene[0]["scene"]
        solo = sc in (piano or {})
        if solo:
            lo, hi = max(lo, piano[sc][0]), min(hi, piano[sc][1])
            if any(r.get("music_cue") == "theme_enter" for r in scene):
                # The writer has already chosen when the theme should return.
                continue
        closing = scene[-1] is rows[-1] and finish-hi <= SR and not _protected(rows[-1])
        span = round((4.9+1.6*theme.speed)*SR)
        close_at = max(lo, hi-span-round(.65*SR))
        # A held scene may have many lines. Pick changes in intention, not
        # every new speaker. Never anticipate a revelation on a future line.
        choices = [(lo, None)]
        for r in scene:
            at = lead+r["start_frame"]
            if lo < at < hi:
                choices.append((at, None))
        if closing and (lo > lead+9*SR or close_at-lo >= 12*SR):
            choices.append((close_at, "unresolved" if continues else "final"))
        choices.sort(key=lambda pair: (pair[0], pair[1] is None))
        for a, cadence in choices:
            if solo and not cadence and sc in played:
                continue
            if hi-a < 4.7*SR:
                continue
            row = next((r for r in scene if lead+r["end_frame"] > a), scene[-1])
            colour = _colour(row, genre)
            if last is not None:
                rest = (5 if cadence else 8 if colour != previous else 36)*SR
                if a-last < rest:
                    continue
                if not cadence and closing and a+span+5*SR > close_at:
                    continue
            variation = cadence or ("opening" if last is None else colour)
            if cadence and last is None:
                continue
            b = hi if cadence else min(hi, a+span)
            if bank is None:
                samples = score._decode_stem_file(BANK)
                if len(samples) != 15*4*SR:
                    return
                bank = samples[:, 0].reshape(15, 4*SR)
            actor = row.get("name") if row.get("mode") == "scene" else None
            clip = phrase(bank, theme, variation, b-a, actor=actor, colour=cadence or colour, piano_only=solo)
            if solo:
                bus[a:b] = .64*clip
                played.add(sc)
            else:
                _blend(bus[a:b], clip, first=a == 0, last=b == len(bus))
            radio_dynamics._event(events, row, "story_motif", a, b, variation=variation,
                                  colour=cadence or colour, actor=actor, theme_id=theme.key)
            if solo:
                events[-1]["instrument"] = "piano"
            last, previous = b, colour
