"""Check a dialogue handoff before ambience, music and foley reach the bus."""

from itertools import pairwise
from pathlib import Path
import re
import wave

import numpy as np

import radio_breath
import radio_cadence
import radio_habits
import radio_listener
import radio_preparation
import radio_rejoin
from radio_profiles import LISTENER_BEATS
from radio_reaction import ADAPTIVE, classify, plain
from radio_phrasing import _spans
from radio_score import SR

MS = SR//1000
_WAIT = {"hold": 325, "consider": 395, "swallow": 360, "disbelief": 495, "receive": 585}
_WAIT.update({key: item[1] for key, item in radio_listener.BEATS.items()})


def _pair(left, right, *, joint=False):
    return (left["scene"] == right["scene"] and left["name"] != right["name"]
            and left.get("space") == right.get("space")
            and left["end_frame"] <= right["start_frame"] <= left["end_frame"]+750*MS
            and left["after"] == right["before"] == "none"
            and not right.get("entrance") and right.get("handoff") not in ("cut_in", "pickup", "quick_answer")
            and not right.get("sound_reply") and not right.get("reaction")
            and all(r["mode"] == "scene" and r.get("space") not in ("telephone", "none")
                    and (joint or r.get("boundary") in ("tek", "ayrı")) and not r.get("_overlap")
                    and r.get("action_frame") != "reported" and not r.get("_intentional")
                    and not r.get("physical_beat") for r in (left, right)))


def _early_rest(stereo):
    """A short first word followed by a pause already plays the hesitation."""
    spans = [_spans(channel, SR) for channel in stereo[:2200*MS].T]
    for parts in spans:
        if (len(parts) < 2 or parts[0][1] > 1000*MS or parts[0][1]-parts[0][0] > 690*MS
                or parts[1][0]-parts[0][1] < 235*MS):
            return 0
    left, right = max(p[0][1] for p in spans), min(p[1][0] for p in spans)
    return round((right-left)/MS) if right-left >= 230*MS else 0


def insertion(base, prev, row, left, right):
    """Count the whole perceptual rest, splice only clean silence on both channels."""
    u, v = prev["end_frame"], row["start_frame"]
    if left <= u and u+45*MS <= v <= right and prev.get("group") != row.get("group"):
        left, right = u, v
    if np.max(np.abs(base[left:right])) < .0001:
        return left, right


def reply_target(script, prev, row, before, answer, base, left, right, *, reaction=None):
    """Leave time to receive a line, following the actual actors rather than a metronome."""
    role = (script.get("cast") or {}).get(answer.get("speaker")) or {}
    pace = (role.get("speech") or {}).get("pace")
    shift = {"atik": -20, "ölçülü": 25}.get(pace, 0)
    pulse = radio_cadence.pulse_at(base[:, 0], left, right, prev, row)
    if pulse:
        shift += round((pulse[0]-200)*.35)
    if reaction:
        if reaction == "small_breath":
            shift += {"temkinli": 35, "kolay irkilir": -25}.get(radio_habits.surprise(role), 0)
        return _WAIT[reaction]+shift
    kind = classify(before, answer)
    target = {"certain": 180, "follow_up": 210, "answer": 240, "reply": 215,
              "hesitant": 270, "reluctant": 270}.get(kind, 0)
    if not target:
        return 0
    if len(before["text"].split()) >= 14:
        target += 25
    return min(before["pause_ms"], max(160, min(285, target+shift)))


def rests(script, rows, lines, base, gaps, quiet_at, gap_type):
    """Use only one pause. Never cut a recorded breath, swallow or consonant."""
    modern = script.get("listening_style") in (radio_listener.PREVIOUS_STYLE, radio_listener.STYLE)
    for i, (prev, row) in enumerate(pairwise(rows), 1):
        kind = radio_listener.reading(script, lines[i])
        joint = (modern and prev.get("boundary") == row.get("boundary") == "tahmini"
                 and prev.get("group") is not None and prev["group"] == row.get("group"))
        if (not kind or not _pair(prev, row, joint=joint) or row.get("response") in ("hesitate", "weigh", "finish")
                or (row.get("impulse") not in (None, "surprise")
                    and not (kind == "receive" and row.get("impulse") == "loss"))
                or row.get("hesitation_after")
                or prev["during"] != "none" or row["during"] != "none"):
            continue
        a, b = row["start_frame"], row["end_frame"]
        mid = (prev["end_frame"]+a)//2
        edit = next((g for g in gaps if g.line == row["line"] and g.left <= mid <= g.right), None)
        if modern:
            # The listener owns this handoff even when a word mark or breath
            # makes the boundary unsafe. Never fall back to trimming an echo.
            if edit:
                if (edit.response not in ("shock", "answer", "hesitant", "reply", "search", "check",
                                          "decide", "echo", "follow_up", "absorb")
                        and not (kind in ("reassure", "support") and edit.response == "steady")):
                    continue
                gaps.remove(edit)
            row["_keep_air"] = True
        intake = radio_listener.directed_intake(script, lines[i], prev["line"])
        quiet = quiet_at(base[:, 0], prev["start_frame"], b, mid)
        small = kind in radio_listener.REACTIONS
        if joint or small:
            # The speaker split is estimated. Require one common quiet span
            # across it, bounded by voice on both tracks, even for a long rest.
            other = quiet_at(base[:, 1], prev["start_frame"], b, mid)
            if not quiet or not other:
                continue
            u, v = max(quiet[0], other[0]), min(quiet[1], other[1])
            if (v-u < (65 if small and not joint else 105)*MS or min(mid-u, v-mid) < (25 if small else 35)*MS
                    or (small and (abs(quiet[0]-other[0]) > 10*MS or abs(quiet[1]-other[1]) > 10*MS))
                    or (small and joint and not (prev.get("_word_frames") and row.get("_word_frames")))
                    or (prev.get("_word_frames") and prev["start_frame"]+prev["_word_frames"][-1][1] > u)
                    or (row.get("_word_frames") and a+row["_word_frames"][0][0] < v)):
                continue
            quiet = (u, v)
        row["_keep_air"] = True
        info = row["listening"] = {"kind": kind, "from_line": prev["line"]}
        if intake:
            info["intake"] = intake
        responsive = (script.get("news_reaction_style") == radio_listener.NEWS_STYLE
                      or kind in radio_listener.PERSONAL or small or intake)
        if responsive:
            marks = row.get("_word_frames")
            air = radio_breath.leading_air(base[a:b], marks[0][0] if marks else None)
            if air:
                info["recorded_air_ms"] = air
        inside = _early_rest(base[a:b])
        if inside:
            info["recorded_rest_ms"] = inside
        # Count leading room and a recorded inhale as part of the actor's wait.
        # The silence editor alone can miss those, especially on noisy takes.
        tail = max(prev["start_frame"], prev["end_frame"]-1800*MS)
        left = _spans(base[tail:prev["end_frame"]].mean(axis=1), SR)
        right = _spans(base[a:min(b, a+1800*MS)].mean(axis=1), SR)
        if not left or not right:
            continue
        end = tail+left[-1][1]
        start = a+right[0][0]
        room = max(start-end, quiet[1]-quiet[0]) if joint or small else start-end
        if modern:
            info["recorded_gap_ms"] = round(room/MS)
        target = _WAIT[kind]
        if small:
            target = reply_target(script, prev, row, lines[i-1], lines[i], base, *quiet, reaction=kind)
        if kind in radio_listener.BEATS or intake:
            info["target_ms"] = target
        # A short intake can run straight into a consonant. Don't lengthen
        # that handoff even when it cannot be positively identified as air.
        occupied = responsive and quiet and start-quiet[1] >= 40*MS
        limit = {"smile_reply": 125, "small_breath": 175, "take_in": 215}.get(kind, 145)
        wanted = 0 if inside or occupied or info.get("recorded_air_ms") else min(limit*MS, target*MS-room)
        # Suppress an automatic edit at the handoff only. Leave authored rests
        # inside either line and deliberate pauses on the script intact.
        if edit and not modern:
            if edit.response not in ("shock", "answer", "hesitant", "reply", "search", "check", "decide"):
                continue
            gaps.remove(edit)
        if (wanted < 60*MS or (lines[i-1].get("pause_ms") or 0) > 400
                or (modern and row.get("music_cue", "none") != "none")):
            continue
        if not quiet:
            continue
        u, v = quiet
        if (v-u >= (65 if small and not joint else 105)*MS
                and (not prev.get("_word_frames") or prev["start_frame"]+prev["_word_frames"][-1][1] <= u)
                and (not row.get("_word_frames") or a+row["_word_frames"][0][0] >= v)
                and all(v <= g.left or u >= g.right for g in gaps)):
            if small:
                span = insertion(base, prev, row, u, v)
                if not span:
                    continue
                u, v = span
            elif np.max(np.abs(base[u:v])) >= .0001:
                continue
            gaps.append(gap_type(row["line"], "listening", u, v, -int(wanted)))
            info["added_ms"] = round(wanted/MS)


def _intake_clip(form):
    """Small original, wordless Foley takes. Never fetch sounds while mixing."""
    file = "quick.wav" if form == "quick" else "soft.wav"
    with wave.open(str(Path(__file__).parent / "audio" / "intakes" / file), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, SR):
            raise ValueError("Soluk efekti tek kanallı, 24 kHz ve 16 bit olmalı.")
        return np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2").astype(float)/32768


def mix_intakes(stereo, rows, dry, quiet_at):
    """Only fill an empty handoff. Leave both actors, the dry stem and timing intact."""
    last = -12*SR
    for prev, row in pairwise(rows):
        note = row.get("listening") or {}
        form = note.get("intake")
        if (form not in radio_listener.INTAKES or note.get("from_line") != prev["line"]
                or row.get("reply_detail")
                or note.get("recorded_air_ms") or note.get("foley_ms") or not _pair(prev, row, joint=True)
                or any(r.get("during", "none") != "none" or r.get("music_cue", "none") != "none"
                       or r.get("_holds") or r.get("_turns") or r.get("sound_beat") for r in (prev, row))):
            continue
        a, b = row["start_frame"], row["end_frame"]
        mid = (prev["end_frame"]+a)//2
        if mid-last < 12*SR:
            continue
        spans = [quiet_at(x, prev["start_frame"], b, mid) for x in (dry, *stereo.T)]
        if not all(spans):
            continue
        left, right = max(p[0] for p in spans), min(p[1] for p in spans)
        marks = row.get("_word_frames")
        older = prev.get("_word_frames")
        if (not 350*MS <= right-left <= 1250*MS or min(mid-left, right-mid) < 65*MS
                or (marks and a+marks[0][0] < right)
                or (older and prev["start_frame"]+older[-1][1] > left)
                or (prev["group"] == row["group"] and not (marks and older)
                    and (right-left < 460*MS or min(mid-left, right-mid) < 120*MS))
                or radio_breath.leading_air(stereo[a:b], marks[0][0] if marks else None)):
            continue
        # Quiet sound on either edge may be an inhalation, not a word.
        if (left-prev["start_frame"] < 100*MS or b-right < 160*MS
                or min(np.std(dry[left-100*MS:left]), np.std(dry[right:right+100*MS])) < .015):
            continue
        end = right-{"quick": 70, "light": 90, "careful": 115}[form]*MS
        clip = _intake_clip(form)
        length = min(335*MS if form == "light" else len(clip), end-left-80*MS)
        start = end-length
        if (length < .72*len(clip) or np.max(abs(dry[start:end])) > .0015
                or np.max(abs(stereo[start:end])) > .0025):
            continue
        if length < len(clip):
            clip = np.interp(np.linspace(0, len(clip)-1, length), np.arange(len(clip)), clip)
        # Follow the reply's level and stereo position. No boost on speech.
        level = np.std(stereo[right:min(b, right+360*MS)], axis=0)
        depth = {"quick": 23, "light": 25, "careful": 27}[form]
        gain = np.minimum(.055, level*10**(-depth/20)/max(np.std(clip), .001))
        stereo[start:end] += clip[:, None]*gain
        note.update(foley_ms=round(length/MS), foley_lead_ms=round((right-end)/MS))
        row["_intake_start"] = start
        last = mid


def _listener_sound(kind):
    if kind == "shift":
        from radio_foley import read_sample
        sound = read_sample("leather", 1).copy()
    else:
        sound = _intake_clip("quick" if kind in ("catch", "impatient") else "light")
        length = {"breath": 290, "catch": 145, "withhold": 195, "prepare": 225, "impatient": 135}[kind]
        sound = sound[:length*MS].copy()
    edge = np.minimum(np.arange(len(sound)), np.arange(len(sound))[::-1])
    fade = 48 if kind == "withhold" else 20
    return sound * np.sin(np.minimum(1., edge/(fade*MS))*np.pi/2)**2


def _with_word_frames(row):
    """The alignment pass converts local word frames to a verified absolute clock."""
    clock = row.get("_clock")
    if not clock or any(source != "word" for _, _, _, _, source in clock):
        return row
    start = row["start_frame"]
    return dict(row, _word_frames=[[x-start, y-start] for _, _, x, y, _ in clock])


def _preparation_gap(prev, row, stereo, dry, clip, gap, valleys):
    """Prefer a measured clause pause before the handoff. Never move a syllable."""
    a, b, reply, stop = prev["start_frame"], prev["end_frame"], row["start_frame"], row["end_frame"]
    words = row.get("_word_frames") or []
    older = prev.get("_word_frames") or []
    if (radio_breath.leading_air(stereo[reply:stop], words[0][0] if words else None)
            or (prev["group"] == row["group"] and not (words and older) and not row.get("_dialogue_pause"))):
        return
    # A breath already recorded in the handoff belongs to the actors. An absent
    # boundary also means we can't safely attribute air to the listener.
    if not gap or not 0 < gap[1]-gap[0] <= 1450*MS:
        return
    left, right = gap
    if (np.max(abs(dry[left:right])) > .002
            or (older and a+older[-1][1] > left) or (words and reply+words[0][0] < right)):
        return
    if older and words:
        margin = 220 if row["reply_preparation"]["kind"] == "withhold" else 150
        for u, v in reversed(valleys(dry[a:b], min_ms=260, thresh_db=-55)):
            # Sliding RMS can include the first sample of the next consonant.
            # Leave both edges outside the candidate, then check every sample.
            u, v = u+8*MS, v-8*MS
            if not (u > 330*MS and 220*MS < b-a-v < 2300*MS and len(clip)+180*MS <= v-u <= 1200*MS):
                continue
            if (not any(y <= u for _, y in older) or not any(x >= v for x, _ in older)
                    or any(x < v and y > u for x, y in older)
                    or any(x < a+v and y > a+u for _, _, x, y, _ in prev.get("_clock", ()))):
                continue
            if np.max(abs(dry[a+u:a+v])) > .002:
                continue
            # Room returns can decay at different rates. Use only their shared
            # silent tail, without skipping a sound in the middle of the rest.
            occupied = np.flatnonzero(np.any(abs(stereo[a+u:a+v]) > .003, axis=1))
            trim = int(occupied[-1])+1 if len(occupied) else 0
            if trim <= 170*MS and v-u-trim >= len(clip)+margin*MS:
                return a+u+trim, a+v
    return gap


def _shared_start(prev, row, stereo, dry, clip):
    """Let the second actor draw breath just before the first actor's short false start."""
    first, second = _with_word_frames(prev), _with_word_frames(row)
    if not first.get("_word_frames") or not second.get("_word_frames") or not len(clip):
        return
    a, b = first["start_frame"], second["start_frame"]
    onset = a+first["_word_frames"][0][0]
    answer = b+second["_word_frames"][0][0]
    stop = onset-35*MS
    room = stop-a-35*MS
    if room < 95*MS or not a < onset < first["end_frame"] <= b < answer < row["end_frame"]:
        return
    if room < len(clip):
        # Fade in the voiced part of the intake and retain its natural release.
        clip = clip[-room:].copy()
        clip[:15*MS] *= np.sin(np.linspace(0., np.pi/2, 15*MS))**2
    start = stop-len(clip)
    if (not 130*MS <= answer-onset <= 850*MS
            or np.max(abs(dry[start-35*MS:stop])) > .002
            or np.max(abs(stereo[start-35*MS:stop])) > .003
            or np.std(dry[onset:min(onset+230*MS, b)]) < .009
            or np.std(dry[answer:row["end_frame"]]) < .009
            or any(radio_breath.leading_air(stereo[t["start_frame"]:t["end_frame"]], t["_word_frames"][0][0])
                   for t in (first, second))):
        return
    # Keep the short, wordless gesture on the incoming actor's side. No
    # change to the voice stem, word clock or length of the existing pause.
    level = np.clip(np.std(stereo[b:row["end_frame"]]), .018, .11)
    gain = min(.12, level*10**(-26/20)/max(.001, np.std(clip)))
    row["_silent_reply"] = ("breath", start, clip*gain, float(row["_seat"]), "shared_start")
    return stop


def listeners(rows, lines, stereo, dry, quiet, valleys, *, preparation=False):
    """Reserve a small reaction in an existing rest, never over a word or another intake."""
    last = -20*SR
    seen = set()
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        handoff = row.get("resumption") or {}
        shared = (handoff.get("kind") == radio_rejoin.SHARED and handoff.get("role") == "enter"
                  and handoff.get("status") in ("adjusted", "kept"))
        kind = "impatient" if shared else line.get("listener_beat")
        if (not i or not isinstance(kind, str) or kind not in LISTENER_BEATS or row["scene"] in seen
                or row["start_frame"]-last < 16*SR or "_seat" not in row):
            continue
        prev = rows[i-1]
        planned = not shared and preparation and kind in radio_preparation.CUES
        if planned and (row.get("reply_preparation") or {}).get("kind") != kind:
            continue
        if not shared and not preparation and kind in ("impatient", "prepare"):
            continue
        if (not _pair(prev, row, joint=True) or line.get("action_frame") == "reported"
                or any(r.get("during", "none") != "none" or r.get("music_cue", "none") != "none"
                       or r.get("reply_alignment") == "uncertain"
                       or any(r.get(k) for k in ("_details", "_actions", "_intentional", "_turns", "_holds",
                                                  "_attention", "_hearing", "motion", "_admission_window", "_intake_start",
                                                  "sound_beat", "_directed_cues", "projection", "_walk"))
                       or any((r.get("listening") or {}).get(k) for k in ("foley_ms", "recorded_air_ms", "intake"))
                       for r in (prev, row))):
            continue
        try:
            clip = _listener_sound(kind)
        except (KeyError, IndexError, OSError, ValueError, EOFError, wave.Error):
            continue
        if shared:
            if prev["start_frame"]-last >= 16*SR and (end := _shared_start(prev, row, stereo, dry, clip)):
                seen.add(row["scene"])
                last = end
            continue
        a, b = prev["start_frame"], prev["end_frame"]
        reply = row["start_frame"]
        aligned = row.get("_dialogue_pause", False)
        boundary = (b+reply)//2
        if planned:
            first, second = _with_word_frames(prev), _with_word_frames(row)
            gap = quiet(stereo, first, second, boundary, aligned=aligned)
            gap = _preparation_gap(first, second, stereo, dry, clip, gap, valleys)
        else:
            gap = quiet(stereo, prev, row, boundary, aligned=aligned)
        if not gap or not 0 < gap[1]-gap[0] <= 1450*MS:
            continue
        if not planned and kind in ("shift", "withhold"):
            # A fidget can happen at a clause break, before the speaker finishes.
            inside = [(a+u, a+v) for u,v in valleys(dry[a:b], min_ms=330, thresh_db=-48)
                      if u > 330*MS and 250*MS < b-a-v < 2400*MS and v-u >= len(clip)+160*MS
                      and not any(l < a+v and r > a+u for _,_,l,r,_ in prev.get("_clock", ()))]
            if inside:
                gap = inside[-1]
        left, right = gap
        if right-left < len(clip)+(220 if kind == "withhold" else 140)*MS or left-last < 16*SR:
            continue
        start = left+min(125*MS, (right-left-len(clip))//2)
        end = start+len(clip)
        if (not len(clip) or start < a or end > row["end_frame"]
                or np.max(abs(dry[start:end])) > .002 or np.max(abs(stereo[start:end])) > .003
                or np.std(dry[a:left]) < .009 or np.std(dry[reply:row["end_frame"]]) < .009):
            continue
        level = np.clip(np.std(stereo[reply:row["end_frame"]]), .018, .11)
        gain = min(.12, level*10**((-24 if kind == "catch" else -28)/20)/max(.001, np.std(clip)))
        placement = "inside" if right < boundary else "handoff"
        row["_silent_reply"] = (kind, start, clip*gain, float(row["_seat"]), placement)
        seen.add(row["scene"])
        last = end


def mix_listeners(mix, rows, lead, events):
    for row in rows:
        cue = row.pop("_silent_reply", None)
        if cue is None:
            continue
        kind, at, clip, pan, placement = cue
        start, stop = lead+at, lead+at+len(clip)
        if any(e.get("start_ms", 0)*MS < stop+100*MS and e.get("end_ms", 0)*MS > start-100*MS
               and e.get("when") != "ambience" for e in events):
            continue
        mix[start:stop] += clip[:, None]*np.sqrt([1.-pan, 1.+pan])
        start_ms, end_ms = round(start/MS), round(stop/MS)
        if note := row.get("reply_preparation"):
            end_ms = start_ms + round(len(clip)/MS)
            note.update(status="mixed", start_ms=start_ms, end_ms=end_ms, placement=placement)
        event = dict(line=row["line"], when="listening", actor=row["name"], listener_beat=kind,
                     start_ms=start_ms, end_ms=end_ms, pan=pan)
        if placement == "shared_start":
            event["placement"] = placement
            row["resumption"]["breath_ms"] = end_ms-start_ms
        events.append(event)


def _level(stereo, tail):
    """Measure local speech, leaving pauses out and rejecting noise and short hits."""
    hop = 20*MS
    n = len(stereo)//hop
    if n < 12:
        return None
    power = np.mean(stereo[:n*hop].reshape(n, hop, 2)**2, axis=(1, 2))
    ref = np.percentile(power, 85)
    if not np.isfinite(ref) or ref < .0004:
        return None
    voiced = np.flatnonzero(power > ref*.04)
    if len(voiced) < 10:
        return None
    if tail:
        voiced = voiced[voiced >= voiced[-1]-35]
    else:
        voiced = voiced[voiced <= voiced[0]+39]
    if len(voiced) < 10:
        return None
    db = 10*np.log10(np.mean(power[voiced]))
    return float(db), int(voiced[0])*hop, int(voiced[-1]+1)*hop


_FORCE = re.compile(r"\b(?:bagir\w*|haykir\w*|ciglik\w*|fisild\w*|kisik sesle|yuksek sesle|"
                    r"sesini (?:yukselt|alcalt)\w*|gurle\w*|patla\w*)\b")


def forced(line):
    return bool(_FORCE.search(plain(line.get("direction"))))


def balance(stereo, rows, lines):
    """Compare the staged voices, including microphone distance. Never raise a quiet reply."""
    # Work backwards so a correction does not recursively quiet the next speaker.
    for i in range(len(rows)-1, 0, -1):
        prev, row = rows[i-1], rows[i]
        note = row.get("partner_reply") or {}
        adjustment = ADAPTIVE.get(note.get("kind"))
        joint = prev["group"] == row["group"]
        aligned = note.get("alignment") == "speech" or (prev.get("_word_frames") and row.get("_word_frames"))
        if (joint and not (adjustment and note.get("gap_ms") and aligned)
                or not _pair(prev, row, joint=joint)
                or row.get("reply_balance") or row.get("ambient_voice")
                or any(forced(t) for t in lines[i-1:i+1])
                or row.get("response") in ("retort", "defend", "urgent", "rally", "insist")
                or any(((r.get("acting") or {}).get("emotion") in ("anger", "urgency")
                        and not (adjustment and r is prev))
                       or (r.get("projection") or {}).get("kind") in ("room", "far")
                       for r in (prev, row))):
            continue
        a, b = row["start_frame"], row["end_frame"]
        left = _level(stereo[max(prev["start_frame"], prev["end_frame"]-1400*MS):prev["end_frame"]], True)
        right = _level(stereo[a:min(b, a+1400*MS)], False)
        if not left or not right:
            continue
        delta = right[0]-left[0]
        if delta >= 13.:
            continue
        # Keep some of the near/far contrast. Apply one smooth envelope to
        # both channels. Relax before a quiet ending, never change playback rate.
        if adjustment and (joint or delta <= 2.4):
            # A very small settling of the first accent. Keep an already
            # tender answer as it was and never amplify an urgent one.
            if delta-adjustment.ceiling_db < .35:
                continue
            db = -min(1.2, delta-adjustment.ceiling_db)
        elif delta > 2.4:
            db = -min(3.6, delta-1.25)
        else:
            continue
        first = right[1]
        stop = min(b-a, first+1950*MS)
        release = max(first, stop-min(520*MS, (stop-first)//3))
        follow = _level(stereo[a+right[2]:min(b, a+stop)], False)
        if follow:
            # Keep a loud restart after a one-word hesitation under control,
            # then give a softer ending its natural volume back.
            release = right[2] if follow[0] < left[0]+1 else right[2]+follow[2]
            release = min(release, b-a-160*MS)
            stop = min(b-a, release+300*MS)
        t = np.arange(stop)
        env = np.clip(np.minimum(t/max(1, first+30*MS), (stop-1-t)/max(1, stop-release)), 0., 1.)
        stereo[a:a+stop] *= (10**(db*(.5-.5*np.cos(np.pi*env))/20))[:, None]
        row["reply_balance"] = dict(from_line=prev["line"], difference_db=round(delta, 2),
                                    gain_db=round(db, 2), duration_ms=round(stop/MS))


def events(rows, offset):
    for row in rows:
        if "_intake_start" in row:
            start = round(row["_intake_start"]/MS)+offset
            yield dict(line=row["line"], when="intake", start_ms=start,
                       end_ms=start+row["listening"]["foley_ms"])
        for when in ("listening", "reply_balance"):
            info = row.get(when)
            if info:
                start = row["start_ms"]+offset
                yield dict(line=row["line"], when=when, start_ms=start,
                           end_ms=min(row["end_ms"]+offset, start+info.get("duration_ms", 1800)), **info)
