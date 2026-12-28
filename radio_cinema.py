"""Stage foreground discoveries and transitions on the retimed dialogue clock."""
from dataclasses import dataclass, field

import numpy as np

import radio_listener
import radio_rhythm
from radio_score import SR

MS = SR // 1000


@dataclass
class Moment:
    line: int
    kind: str
    start: int
    focus: int
    end: int
    music: bool
    layers: list = field(default_factory=list)


@dataclass(kw_only=True)
class Reaction(Moment):
    reason: str
    reply: int
    release: int


# Peak reductions in dB, relative to the bed already ducked under speech.
# Routine news, comfort, gratitude and simple confirmation keep the normal mix.
_DEPTH = {
    "admission": (7., 4.), "receive": (7., 4.),
    "hurt_close": (6., 3.5), "hurt_quiet": (5., 3.),
    "news_startle": (4., 2.), "surprise_intake": (4., 2.), **dict.fromkeys(radio_listener.ECHOES, (4., 2.)),
}


def reactions(rows, stereo, moments, *, music=True):
    """Follow a verified listener's pause on the final clock without editing the take."""
    last = -10*SR
    for i, row in enumerate(rows):
        if not i or row["scene"] != rows[i-1]["scene"]:
            muted = False
            enabled = row.get("music_mode") != "none"
        cue = row.get("music_cue", "none")
        if cue == "cut_to_silence":
            muted = True
        elif cue == "theme_enter":
            muted, enabled = False, True
        if not i or muted:
            continue
        prev = rows[i-1]
        heard = row.get("listening") or {}
        window = row.get("_admission_window")
        reason = "admission" if window else heard.get("kind")
        if not window and heard.get("intake") in radio_listener.INTAKES:
            reason = "surprise_intake"
        if (reason not in _DEPTH or (not window and heard.get("from_line") != prev["line"])
                or prev["scene"] != row["scene"] or prev["name"] == row["name"]
                or prev.get("space") != row.get("space") or row.get("space") == "telephone"
                or prev["end_frame"] > row["start_frame"]
                or prev.get("after", "none") != "none" or row.get("before", "none") != "none"
                or any(r["mode"] != "scene" or r.get("action_frame") == "reported"
                       or r.get("music_cue", "none") != "none" or r.get("during", "none") != "none"
                       or r.get("_overlap") or r.get("_holds") or r.get("_turns")
                       or r.get("_intentional") or r.get("physical_beat") for r in (prev, row))):
            continue
        if not window:
            mid = (prev["end_frame"]+row["start_frame"])//2
            window = radio_rhythm.shared_quiet(stereo, prev, row, mid)
        if not window:
            continue
        left, reply = window
        if not 150*MS <= reply-left <= 1500*MS or left-last < 7*SR:
            continue
        start = max(prev["start_frame"], left-340*MS)
        # Hold through a short answer. For a monologue let the room return
        # within a few seconds. Finish before another speaker or scene.
        limit = row["end_frame"]
        if i+1 < len(rows):
            following = rows[i+1]
            limit = min(limit, following["start_frame"])
            if (following["scene"] == row["scene"] and following.get("music_cue", "none") == "none"
                    and row.get("after", "none") == following.get("before", "none") == "none"):
                limit = following["start_frame"]
        marks = row.get("_word_frames")
        last_word = row["start_frame"]+marks[-1][1] if marks else row["end_frame"]
        target = min(last_word, row["end_frame"], reply+2300*MS)
        end = min(limit, target+900*MS, len(stereo))
        release = min(target, end-min(420*MS, (end-reply)//2))
        if (left-start < 120*MS or release-reply < 140*MS
                or any(m.start < end and m.end > start for m in moments)):
            continue
        moments.append(Reaction(row["line"], "reaction_space", start, left, end, music and enabled,
                                reason=reason, reply=reply, release=release))
        last = end
    moments.sort(key=lambda m: m.start)


def plan(rows, lines, voice, valleys):
    """Use the existing dramatic decisions. A preview ending is not a scene cut."""
    moments = []
    scene = None
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        if scene != row["scene"]:
            scene = row["scene"]
            enabled = row.get("music_mode") != "none"
            muted = False
        cue = row.get("music_cue", "none")
        if cue == "cut_to_silence":
            muted = True
        elif cue == "theme_enter":
            muted, enabled = False, True
        if (muted or cue != "none" or row.get("_overlap") or row.get("mode") == "inner"
                or row.get("space") == "telephone" or row.get("action_frame") == "reported"):
            continue
        a, b = row["start_frame"], row["end_frame"]
        hold = row.get("_holds")
        # Build into the unanswered beat. The existing hold still owns the
        # silence itself and the next knock stays in the foreground.
        if hold and hold[0] == "waiting" and i:
            prev = rows[i-1]
            focus = hold[1]
            start = max(prev["start_frame"], focus-3700*MS)
            if (prev["scene"] == scene and not prev.get("_overlap") and focus-start >= 900*MS
                    and prev.get("music_cue", "none") == "none"):
                if moments and moments[-1].line == prev["line"]:
                    moments.pop()
                moments.append(Moment(row["line"], "anticipation", start, focus, hold[2], enabled))
            continue
        if b-a < SR or row.get("boundary") == "tahmini":
            continue
        turns = row.get("_turns", ())
        acting = row.get("acting") or {}
        if (not turns and not hold and row.get("mode") == "scene"
                and acting.get("stage") in ("rise", "peak")
                and acting.get("emotion") in ("fear", "urgency")
                and b-a >= 2100*MS and (not moments or a-moments[-1].end > 7*SR)):
            moments.append(Moment(row["line"], "anticipation", max(a, b-4*SR), b-470*MS, b, enabled))
        new_scene = i+1 < len(rows) and rows[i+1]["scene"] != scene
        closing = (row["mode"] == "narration" and line["text"].rstrip(' ”»"').endswith("?")
                   and (new_scene or i+1 == len(rows)))
        for turn in turns:
            kind, at = turn["kind"], turn["at"]
            if kind == "doubt" and closing and 0 < b-at <= 6*SR:
                # Let the last question land on its own. The bridge below
                # additionally requires that the next recorded scene exists.
                focus = max(a, at-320*MS)
                start = max(a, focus-4800*MS)
                end = b
                name = "open_question"
            elif kind in ("clue", "discovery"):
                # Reach the dip at the breath before the clue.
                gaps = valleys(voice[a:b], min_ms=115, thresh_db=-42)
                possible = [a+y for x, y in gaps if 230*MS <= at-(a+y) <= 2100*MS]
                focus = max(possible, default=max(a, at-850*MS))
                start = max(a, focus-1900*MS)
                end = min(b, at+480*MS)
                if kind == "discovery" and turn.get("choice") == "deduction":
                    # Make room for the musical answer already scored at the reveal.
                    end = min(b, at-90*MS)
                name = "clue_focus"
            else:
                continue
            if (focus-start < 540*MS or end-focus < 240*MS
                    or (moments and (moments[-1].end > start
                                     or (moments[-1].line == row["line"] and moments[-1].kind == name)))):
                continue
            moments.append(Moment(row["line"], name, start, focus, end, enabled))
    return moments


def _ramp(size):
    return .5-.5*np.cos(np.linspace(0., np.pi, size, dtype=np.float32))


def _dark(signal):
    """Low-pass a short excerpt without shifting transients or changing its length."""
    kernel = np.hanning(23)
    kernel /= kernel.sum()
    if signal.ndim == 1:
        return np.convolve(signal, kernel, "same")
    return np.column_stack([np.convolve(ch, kernel, "same") for ch in signal.T])


def _reaction_gain(moment, music, duck):
    """Hide the pause swell, then leave a lighter dip under the first words."""
    n = moment.end-moment.start
    peak = moment.focus-moment.start
    reply = moment.reply-moment.start
    release = moment.release-moment.start
    ease = min(280*MS, release-reply)
    depth = _DEPTH[moment.reason][0 if music else 1]
    weight = np.ones(n, dtype=np.float32)
    weight[:peak] = _ramp(peak)
    weight[release:] = _ramp(n-release)[::-1]
    db = np.full(n, depth, dtype=np.float32)
    db[reply:reply+ease] *= 1.-.65*_ramp(ease)
    db[reply+ease:] *= .35
    # Music is ducked downstream, ambience upstream. In either case remove
    # only the lift above normal dialogue level, never amplify a quieter bed.
    if duck is not None:
        baseline = 10**((-18. if music else -3.8)/20)
        db += 20*np.log10(np.maximum(1., duck/baseline))
    return 10**(-weight*db/20)


def shape(bus, moments, *, lead=0, music=False, duck=None):
    """Colour only the bed. Never fill a rest, replace a cue or process dialogue."""
    for moment in moments:
        if music and not moment.music:
            continue
        audio = bus[lead+moment.start:lead+moment.end]
        if len(audio) != moment.end-moment.start or not np.any(audio):
            continue
        if isinstance(moment, Reaction):
            env = None if duck is None else duck[lead+moment.start:lead+moment.end]
            gain = _reaction_gain(moment, music, env)
            if not np.any(abs(audio[moment.focus-moment.start:moment.reply-moment.start]) > 1.e-6):
                continue
            audio *= gain[:, None] if audio.ndim == 2 else gain
            moment.layers.append("music" if music else "ambience")
            continue
        peak = moment.focus - moment.start
        n = len(audio)
        fade = min(n-peak, 540*MS)
        weight = np.ones(n, dtype=np.float32)
        weight[:peak] = _ramp(peak)
        weight[-fade:] = _ramp(fade)[::-1]
        dark = _dark(audio)
        if music:
            # Hold back the orchestra through the clause. The sharper
            # existing stop, when present, stays exactly where it was.
            weight = weight[:, None]
            target = .50 if moment.kind == "anticipation" else .30
            coloured = target * (.35*audio + .65*dark)
        else:
            # Let the low room sound come forward in anticipation, then
            # recede as attention turns to the evidence or the question.
            if moment.kind == "clue_focus":
                coloured = .37*dark
            else:
                level = float(np.sqrt(np.mean(audio**2)))
                rise = min(2.8, max(1., .008 / max(level, 1.e-6)))
                coloured = dark * rise
                release = min(peak//2, 440*MS)
                coloured[peak-release:peak] *= 1-.86*_ramp(release)
                coloured[peak:] *= .14
        adjusted = audio + weight*(coloured-audio)
        adjusted[audio == 0] = 0
        if not np.any(abs(adjusted-audio) > 1e-6):
            continue
        audio[:] = adjusted
        moment.layers.append("music" if music else "ambience")


def bridge(bus, rows, moments, lead, events):
    """Bring forward only a distant texture already approved for the next location."""
    closing = {m.line for m in moments if m.kind == "open_question"}
    for left, right in zip(rows, rows[1:]):
        if (left["line"] not in closing or left["scene"] == right["scene"]
                or left.get("after", "none") != "none" or right.get("_overlap")
                or right.get("mode") == "inner" or right.get("action_frame") == "reported"
                or right.get("music_cue", "none") != "none"
                or right.get("ambience", "none") != "none"
                or right.get("before", "none") not in ("none", "footsteps")):
            continue
        space = right.get("space")
        cue = {"exterior_open": "crowd", "wood_room": "crowd_room"}.get(space)
        if not cue or not left.get("space") or space == left["space"]:
            continue
        onset = right["start_frame"]
        # Use a short, diffuse portion of the actual room/crowd recording,
        # never a discrete action, speech, music or a guessed new sample.
        detail = next(((at, sig) for name, at, sig, _, distance, _ in right.get("_details", ())
                       if name == cue and onset <= at <= onset+6*SR and distance != "pass"), None)
        if detail is None:
            continue
        arrival, source = detail
        start = max(left["end_frame"]+290*MS, onset-2100*MS)
        stop = min(onset+550*MS, right["end_frame"], arrival)
        n = stop-start
        if onset-start < 650*MS or n < 900*MS or len(source) < 2*n:
            continue
        # Separate late excerpts avoid replaying the nearby sound's attack.
        tail = source[-2*n:]
        layer = _dark(np.column_stack((tail[:n], tail[n:])))
        level = float(np.sqrt(np.mean(layer**2)))
        if level < .0001:
            continue
        layer *= min(1., .009/level, .045/max(.0001, float(np.max(abs(layer)))))
        rise = min(900*MS, n//2)
        layer[:rise] *= _ramp(rise)[:, None]
        layer[rise:] *= _ramp(n-rise)[::-1, None]
        bus[lead+start:lead+stop] += layer
        events.append(dict(when="cinema", line=right["line"], cue="sound_bridge", source=cue,
                           start_ms=round((lead+start)/MS), focus_ms=round((lead+onset)/MS),
                           end_ms=round((lead+stop)/MS), layers=["ambience"]))


def markers(moments, lead):
    for m in moments:
        if m.layers:
            extra = {}
            if isinstance(m, Reaction):
                extra = dict(reason=m.reason, reply_ms=round((lead+m.reply)/MS),
                             release_ms=round((lead+m.release)/MS))
            yield dict(when="cinema", line=m.line, cue=m.kind, layers=m.layers,
                       start_ms=round((lead+m.start)/MS), focus_ms=round((lead+m.focus)/MS),
                       end_ms=round((lead+m.end)/MS), **extra)
