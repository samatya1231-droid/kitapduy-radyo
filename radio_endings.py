"""Last-word timing and room for the next speaker on the edited dialogue clock."""
from itertools import pairwise
from statistics import median

import numpy as np

import radio_breath
import radio_listener
import radio_reply_mix
import radio_turns
from radio_reaction import classify, plain
from radio_score import SR
from radio_wordmarks import words

MS = SR // 1000
QUICK = {"cut_in", "pickup", "urgent", "interrupt", "echo", "quick_answer", "rally",
         "finish", "retort", "press", "repair", "keep_floor"}


def exchange(prev, curr, *, timed=False):
    return (prev["scene"] == curr["scene"] and prev["name"] != curr["name"]
            and prev["mode"] == curr["mode"] == "scene" and prev["end_frame"] <= curr["start_frame"]
            and all((r.get("boundary") in ("tek", "ayrı", "ölçülen")
                     or (timed and r.get("boundary") == "tahmini" and r.get("_word_frames")))
                    and not r.get("_overlap")
                    for r in (prev, curr)))


def ordinary(prev, curr, before, answer, *, timed=False):
    """Explicit timing, acting and sound cues own their transition."""
    pause = before.get("pause_ms")
    if (type(pause) is not int or pause < 140 or not exchange(prev, curr, timed=timed)
            or prev.get("after", "none") != "none" or curr.get("before", "none") != "none"
            or before["text"].rstrip(' ”»"').endswith(("—", "–", "...", "…"))
            or any(curr.get(key) for key in ("handoff", "entrance", "impulse", "sound_reply", "reaction"))
            or curr.get("response") in QUICK or answer.get("_handoff") or answer.get("_entrance")):
        return False
    for row in (prev, curr):
        if (row.get("_intentional") or row.get("_keep_air")
                or row.get("physical_beat") or row.get("space") == "telephone"
                or row.get("during", "none") != "none" or row.get("music_cue", "none") != "none"):
            return False
    direction = plain(answer.get("direction"))
    return not (radio_turns.CUT.search(direction) or radio_turns.FAST.search(direction)
                or classify(before, answer) in QUICK)


def spacing(base, rows, lines, gaps, quiet_at, *, script=None):
    """Only extend an existing clean gap. Never separate joined speech or move a timed word."""
    natural = (script or {}).get("listener_style") == radio_listener.LISTENER_STYLE
    ceiling = (285 if natural else 120)*MS
    for i, (prev, curr) in enumerate(pairwise(rows)):
        if not 0 <= curr["start_frame"]-prev["end_frame"] < ceiling:
            continue
        if not ordinary(prev, curr, lines[i], lines[i+1], timed=natural):
            continue
        mid = (prev["end_frame"] + curr["start_frame"])//2
        quiet = quiet_at(base[:, 0], prev["start_frame"], curr["end_frame"], mid)
        if quiet is None:
            continue
        left, right = quiet
        # The 5 ms detector may leave a fraction of the digital gap in the
        # first voiced frame. Cover it only if both channels are silent.
        if natural and prev.get("group") != curr.get("group"):
            u, v = prev["end_frame"], curr["start_frame"]
            if (v-u >= 45*MS and left-5*MS <= u and v <= right+5*MS
                    and np.max(np.abs(base[u:v])) < .0001):
                left, right = min(u, left), max(v, right)
        if not 45*MS <= right-left < ceiling or any(g.left < right and g.right > left for g in gaps):
            continue
        if (not left <= prev["end_frame"] <= curr["start_frame"] <= right
                or (prev.get("_word_frames") and prev["start_frame"]+prev["_word_frames"][-1][1] > left)
                or (curr.get("_word_frames") and curr["start_frame"]+curr["_word_frames"][0][0] < right)):
            continue
        if natural:
            before, answer = lines[i:i+2]
            if (prev.get("space") != curr.get("space") or prev.get("space") == "none"
                    or any(t.get("action_frame") == "reported" or t.get("listening")
                           or t.get("pace_turn") or t.get("turn_return") or t.get("projection")
                           or t.get("emotion") in ("urgency", "anger") for t in (prev, curr, before, answer))
                    or radio_turns.WAIT.search(plain(answer.get("direction")))):
                continue
            other = quiet_at(base[:, 1], prev["start_frame"], curr["end_frame"], mid)
            voice = base[curr["start_frame"]:curr["end_frame"]]
            if (not other or max(abs(other[0]-left), abs(other[1]-right)) > 10*MS
                    or radio_breath.leading_air(voice) or radio_reply_mix._early_rest(voice)):
                continue
            target = radio_reply_mix.reply_target(script, prev, curr, before, answer, base, left, right)
            extra = min(135*MS, target*MS-(right-left))
            if extra >= 35*MS:
                span = radio_reply_mix.insertion(base, prev, curr, left, right)
                if span:
                    yield curr["line"], *span, extra
        elif np.max(np.abs(base[left:right])) <= .0001:
            target = min(160, lines[i]["pause_ms"])*MS
            yield curr["line"], left, right, min(100*MS, target-(right-left))


def rushed_word(row, line, edge):
    """Suggest listening only when an unusually short multi-syllable word has real marks."""
    clock = row.get("_clock")
    if (not clock or len(clock) < 4 or any(mark[4] != "word" for mark in clock)
            or row.get("_intentional") or row.get("_keep_air") or row.get("impulse")
            or row.get("response") in QUICK or row.get("mode") == "inner"
            or row.get("space") == "telephone" or radio_turns.FAST.search(plain(line.get("direction")))
            or line["text"].rstrip(' ”»"').endswith(("—", "–", "...", "…"))):
        return None
    text = words(line["text"])
    pace = []
    for left, right, start, end, _ in clock[-9:]:
        word = text[left:right]
        syllables = sum(c in "aeiou" for c in word)
        duration = (end-start)/MS
        if (end == clock[-1][3] and word.isalpha() and syllables >= 3 and len(pace) >= 3
                and abs(edge-end) <= 90*MS and duration/syllables < min(70, .5*median(pace))):
            return round(duration)
        if word.isalpha() and syllables >= 2 and 75 <= duration/syllables <= 350:
            pace.append(duration/syllables)
    return None
