"""Shape only the underscore at story beats, on the final, retimed dialogue clock."""
from itertools import groupby
import subprocess

import numpy as np

import radio_chamber
import radio_motion
from radio_score import SR, apply_space_to_sfx, _decode_stem_file

MS = SR // 1000


def _ramp(size):
    return .5 - .5*np.cos(np.linspace(0., np.pi, size, dtype=np.float32))


def _gain(bus, left, right, start, stop):
    if right > left:
        bus[left:right] *= (start+(stop-start)*_ramp(right-left))[:, None]


def _event(events, row, cue, a, b, **info):
    events.append(dict(when="music", cue=cue, line=row["line"], dynamic=True,
                       start_ms=round(a/MS), end_ms=round(b/MS), **info))


def reserved(events, a, b):
    """Respect an existing dynamic, intentional rest or explicit musical cue."""
    return any(e.get("when") == "music" and not (e.get("music") and e.get("cue") == e.get("piece"))
               and e.get("start_ms", 0)*MS < b and e.get("end_ms", 0)*MS > a for e in events)


def after_admission(bed, rows, lead, duck, events, moments=()):
    """Let a verified first reaction land without the usual music swell in a pause."""
    for previous, row in zip(rows, rows[1:]):
        window = row.get("_admission_window")
        if not window:
            continue
        left, right = window
        start = max(previous["start_frame"], left-320*MS)
        end = min(row["end_frame"], right+660*MS)
        if (left-start < 120*MS or end-right < 200*MS
                or previous["scene"] != row["scene"]
                or any(r.get("music_mode") == "none" or r.get("music_cue", "none") != "none"
                       or r.get("_holds") or r.get("_overlap") for r in (previous, row))
                or any("music" in m.layers and m.start < end and m.end > start for m in moments)):
            continue
        a, b = lead+start, lead+end
        # Other dynamics, a sting or a deliberate stop own their interval.
        if (not 0 <= a < b <= len(bed)
                or reserved(events, a, b)
                or not np.any(np.abs(bed[lead+left:lead+right]) > 1e-6)):
            continue
        attack = left-start
        release = min(540*MS, end-right)
        weight = np.ones(b-a, dtype=np.float32)
        weight[:attack] = _ramp(attack)
        weight[-release:] = _ramp(release)[::-1]
        # The normal scene bed runs at -18 dB under speech. The common duck
        # envelope will be applied later, also to explicit cues. Compensate
        # for its pause lift on this bed alone, keeping rests at zero.
        baseline = 10**(-18/20)
        gain = 10**(-4.5/20)*baseline/np.maximum(duck[a:b], baseline)
        bed[a:b] *= (1. + weight*(gain-1.))[:, None]
        row["pace_turn"]["music_dip_db"] = -4.5
        _event(events, row, "after_admission", a, b, dip_db=-4.5,
               quiet_ms=round((lead+left)/MS), reply_ms=round((lead+right)/MS))


def _question(bus, a, b):
    """Use a single complete musical gesture only if space is actually free."""
    try:
        phrase = _decode_stem_file(radio_chamber.SCORE / "question.flac")
    except (OSError, ValueError, subprocess.CalledProcessError):
        return False
    n = min(len(phrase), b-a)
    if n < 4*SR:
        return False
    sound = apply_space_to_sfx(phrase[:n, 0], "wood_room", .04)[:n]
    # Introduce it quietly under the earlier exchange. Release before the answer.
    _gain(sound, 0, n-460*MS, .45, 1.03)
    _gain(sound, 0, 350*MS, 0., 1.)
    _gain(sound, n-460*MS, n, 1., 0.)
    bus[b-n:b] += sound
    return True


def _admission(bus, sequence, lead, events, allow_phrase):
    """Follow the questioning pair, never start a cue under an unrelated speaker."""
    row, ask = sequence[-1], sequence[-2]
    if row["name"] == ask["name"]:
        return False
    # A shared take's estimated split is unsafe unless the rhythm pass found a real gap.
    gap = row.get("_reply_window")
    if not gap and row.get("boundary") == "tahmini" and ask["group"] == row["group"]:
        return False
    first, last = gap or (ask["end_frame"], row["start_frame"])
    start = lead+last
    cut = min(start-145*MS, lead+first+25*MS)
    a = max(lead+ask["start_frame"], cut-8*SR)
    if (len(sequence) >= 4 and ask.get("response") in ("pivot", "return_question", "probe", "check")
            and sequence[-3]["name"] == row["name"] and sequence[-4]["name"] == ask["name"]):
        a = max(lead+sequence[-4]["start_frame"], cut-8*SR)
    end = min(lead+row["end_frame"], start+2800*MS)
    if cut-a < 280*MS or end-start < 300*MS:
        return False
    quiet_end = min(start+1650*MS, end-250*MS)
    inserted = False
    if np.any(bus[a:cut]):
        # Reuse the existing score. Do not fill its internal rests with a second tune.
        peak = cut-min(470*MS, (cut-a)//3)
        _gain(bus, a, peak, 1., 1.21)
        _gain(bus, peak, cut, 1.21, 0.)
    elif allow_phrase and not np.any(bus[cut:end]):
        inserted = _question(bus, a, cut)
    if not inserted and not np.any(bus[a:end]):
        return False
    bus[cut:quiet_end] = 0.
    _gain(bus, quiet_end, end, 0., 1.)
    _event(events, row, "admission", a, end, quiet_ms=round(cut/MS),
           resume_ms=round(quiet_end/MS), added_phrase=inserted)
    return inserted


def _perspective(bus, row, lead, events):
    """Do not let a pause swell drown out hesitation or a receding actor."""
    a, b = lead+row["start_frame"], lead+row["end_frame"]
    if b-a < 240*MS:
        return
    response = row.get("response")
    motion = row.get("motion")
    if response in ("decide", "search", "absorb"):
        b = min(b, a+1450*MS)
        a -= min(400*MS, row["start_frame"])
        if np.any(bus[a:b]):
            fade = min(240*MS, (b-a)//4)
            _gain(bus, a, a+fade, 1., .57)
            bus[a+fade:b-fade] *= .57
            _gain(bus, b-fade, b, .57, 1.)
            _event(events, row, "hesitation", a, b)
    elif motion and np.any(bus[a:b]):
        # Match the distance in the performance, without moving the orchestra in stereo.
        _, depth, off = radio_motion.voice_curve(row, np.arange(0, b-a, 20*MS))
        attenuation = np.clip(.34*depth+.14*off, 0., .42)
        if np.max(attenuation) < .10:
            return
        amount = np.interp(np.arange(b-a), np.arange(len(depth))*20*MS, attenuation)
        fade = min(220*MS, (b-a)//3)
        amount[:fade] *= _ramp(fade)
        amount[-fade:] *= _ramp(fade)[::-1]
        bus[a:b] *= (1.-amount)[:,None]
        _event(events, row, "distance", a, b)


def _suspicion(bus, row, lead, events):
    """Build into a question or a deduction. Respect every pre-existing musical silence."""
    a = lead+row["start_frame"]
    seen_clue = False
    for beat in row.get("_turns", ()):
        kind = beat["kind"]
        if kind == "clue":
            seen_clue = True
        if not (kind == "doubt" or (seen_clue and kind == "discovery")):
            continue
        at = lead+beat["at"]
        start, stop = max(a, at-7100*MS), at-140*MS
        if stop-start < 2600*MS or not np.any(bus[start:stop]):
            continue
        fade = min(900*MS, (stop-start)//4)
        _gain(bus, start, start+fade, 1., .68)
        _gain(bus, start+fade, stop-fade, .68, 1.24)
        _gain(bus, stop-fade, stop, 1.24, 1.)
        _event(events, row, "suspicion", start, stop)
        return


def shape(bus, rows, lead, events, *, chamber=False):
    """Receive only music, never the voice, effects, explicit cue or ambience tracks."""
    last_insert = -50*SR
    for _, group in groupby(rows, lambda r:r.get("scene", 1)):
        scene = list(group)
        enabled = scene[0].get("music_mode") != "none"
        exchange = []
        for row in scene:
            cue = row.get("music_cue") or "none"
            if cue == "cut_to_silence":
                enabled = False
            elif cue == "theme_enter":
                enabled = True
            if (not enabled or cue != "none" or row.get("_overlap")
                    or "start_frame" not in row or "end_frame" not in row):
                exchange.clear()
                continue
            if row.get("mode") != "scene":
                exchange.clear()
                if row.get("mode") == "narration":
                    _suspicion(bus, row, lead, events)
                continue
            if exchange and row["start_frame"]-exchange[-1]["end_frame"] > 1800*MS:
                exchange.clear()
            exchange = exchange[-3:]+[row]
            if len(exchange) >= 2 and row.get("response") == "admit":
                # Only the bundled detective score can supply a missing phrase.
                can_add = (chamber and row.get("music_mode") in ("pulse", "tension")
                           and row["start_frame"]-last_insert > 45*SR
                           and not any(r.get("_turns") or r.get("_holds") for r in exchange))
                if _admission(bus, exchange, lead, events, can_add):
                    last_insert = row["start_frame"]
                exchange.clear()
            else:
                _perspective(bus, row, lead, events)
