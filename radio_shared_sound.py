"""An off-mic listener may catch their breath inside the speaker's existing rest."""
from itertools import pairwise
import wave

import numpy as np

import radio_breath
import radio_joint
from radio_score import SR

MS = SR // 1000


def clear_turn(rows, index):
    """A shared take needs real word marks and confirmed speaker boundaries."""
    row = rows[index]
    if (row.get("_overlap") or row.get("_intentional") or row.get("reply_alignment") == "uncertain"
            or row.get("mode") != "scene" or row.get("action_frame") == "reported"):
        return False
    if row.get("boundary") in ("tek", "ayrı"):
        return True
    if row.get("boundary") != "tahmini" or not radio_joint.separated(rows, index):
        return False
    if clock := row.get("_clock"):
        # After alignment, only verified word marks have this source.
        return all(source == "word" for _, _, _, _, source in clock)
    from radio_wordmarks import checked_frames

    marks = row.get("_word_frames")
    return bool(marks and checked_frames(marks, row.get("words"), row["end_frame"]-row["start_frame"]))


def first_word(row):
    clock = row.get("_clock")
    if clock and clock[0][-1] == "word":
        return clock[0][2]-row["start_frame"]
    if marks := row.get("_word_frames"):
        return marks[0][0]
    return None


def _eligible(rows, i, lead, other, reply):
    beat = lead.get("reaction") or {}
    return (reply.get("manner") == "kolay irkilir" and reply.get("alongside") in ("temkinli", "soğukkanlı")
            and beat.get("manner") == reply["alongside"] and reply.get("source_line") == lead["line"]
            and beat.get("slot") == "during" and beat.get("cut") and "_attention" in lead
            and lead.get("during") == beat.get("cue") == reply.get("cue")
            and lead["scene"] == other["scene"] and lead["name"] != other["name"]
            and lead.get("space") not in (None, "none", "telephone") and lead["space"] == other.get("space")
            and "_seat" in other and not (beat.get("repeat") or reply.get("repeat"))
            and clear_turn(rows, i) and clear_turn(rows, i+1)
            and all(r.get("music_cue", "none") == "none" and (r.get("motion") or {}).get("kind") in (None, "still")
                    and not any(r.get(k) for k in ("_walk", "_directed_motion", "_directed_cues", "_holds", "_intake_start",
                                                   "listening", "projection", "physical_beat", "silent_action"))
                    for r in (lead, other)))


def mix(track, rows, dry, offset, events):
    """Place at most one quiet intake per scene. Do not lengthen a gap or restage the cue."""
    from radio_reply_mix import _listener_sound

    used = set()
    last = -16*SR
    for i, (lead, other) in enumerate(pairwise(rows)):
        reply = other.get("sound_reply")
        if not reply or "alongside" not in reply:
            continue
        reply.pop("catch_ms", None)
        if lead["scene"] in used or not _eligible(rows, i, lead, other, reply):
            continue
        hit, resume = lead["_attention"]
        start = hit + offset
        if start-last < 16*SR or not 0 <= hit < resume <= len(dry):
            continue
        hits = [e for e in events if e.get("line") == lead["line"] and e.get("when") == "during"
                and e.get("cue") == reply["cue"] and e.get("start_ms") == round(start/MS)]
        # Ignore isolated room-floor peaks at the word edges, but never place
        # another sound over a recorded breath or a sustained quiet syllable.
        hop = 20*MS
        rest = dry[hit:hit+((resume-hit)//hop)*hop]
        if not len(rest) or len(hits) != 1 or np.max(np.mean(rest.reshape(-1, hop)**2, axis=1)) > .002**2:
            continue
        # Do not add a second catch over a real intake on the answering turn.
        a, b = other["start_frame"], other["end_frame"]
        if not resume <= a < b <= len(dry) or b-a < 180*MS:
            continue
        voice = dry[a:b]
        onset = voice[:2*SR]
        if radio_breath.leading_air(np.column_stack((onset, onset)), first_word(other)):
            continue
        level = float(np.std(voice))
        if not .008 <= level <= .35:
            continue
        try:
            clip = _listener_sound("catch")
        except (OSError, ValueError, EOFError, wave.Error):
            continue
        if not 100*MS <= len(clip) <= 200*MS or np.std(clip) < .001:
            continue
        # Listen between transients. Leave the return consonant completely clear.
        first = start + 140*MS
        stop = min(start + 390*MS, resume + offset - len(clip) - 115*MS)
        if stop < first or stop+len(clip) > len(track):
            continue
        slots = (t for t in range(first, stop+1, 10*MS)
                 if np.max(abs(dry[t-offset-25*MS:t-offset+len(clip)+25*MS])) <= .002)
        at = min(slots, key=lambda t: np.mean(track[t:t+len(clip)]**2), default=None)
        if at is None:
            continue
        end = at+len(clip)
        if any(e is not hits[0] and e.get("when") != "ambience" and e.get("start_ms", 0)*MS < end+80*MS
               and e.get("end_ms", 0)*MS > at-80*MS for e in events):
            continue
        pan = float(np.clip(other["_seat"], -.75, .75))
        gain = min(.05/np.max(abs(clip)), min(.11, level)*10**(-21/20)/np.std(clip))
        track[at:end] += (clip*gain)[:, None]*np.sqrt([1.-pan, 1.+pan])
        reply["catch_ms"] = round(at/MS)
        events.append(dict(when="sound_listener", line=other["line"], actor=other["name"],
                           source_line=lead["line"], start_ms=reply["catch_ms"], end_ms=round(end/MS), pan=pan))
        last = at
        used.add(lead["scene"])
