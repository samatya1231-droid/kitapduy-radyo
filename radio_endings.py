"""Last-word timing and room for the next speaker on the edited dialogue clock."""
from itertools import pairwise
from statistics import median

import numpy as np

import radio_turns
from radio_reaction import classify, plain
from radio_score import SR
from radio_wordmarks import words

MS = SR // 1000
QUICK = {"cut_in", "pickup", "urgent", "interrupt", "echo", "quick_answer", "rally",
         "finish", "retort", "press", "repair", "keep_floor"}


def exchange(prev, curr):
    return (prev["scene"] == curr["scene"] and prev["name"] != curr["name"]
            and prev["mode"] == curr["mode"] == "scene" and prev["end_frame"] <= curr["start_frame"]
            and all(r.get("boundary") in ("tek", "ayrı", "ölçülen") and not r.get("_overlap")
                    for r in (prev, curr)))


def ordinary(prev, curr, before, answer):
    """Explicit timing, acting and sound cues own their transition."""
    pause = before.get("pause_ms")
    if (type(pause) is not int or pause < 140 or not exchange(prev, curr)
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


def spacing(base, rows, lines, gaps, quiet_at):
    """Only extend an existing clean gap. Never separate joined speech or move a timed word."""
    for i, (prev, curr) in enumerate(pairwise(rows)):
        if not 0 <= curr["start_frame"]-prev["end_frame"] < 120*MS:
            continue
        if not ordinary(prev, curr, lines[i], lines[i+1]):
            continue
        mid = (prev["end_frame"] + curr["start_frame"])//2
        quiet = quiet_at(base[:, 0], prev["start_frame"], curr["end_frame"], mid)
        if quiet is None:
            continue
        left, right = quiet
        if not 45*MS <= right-left < 120*MS or any(g.left < right and g.right > left for g in gaps):
            continue
        if (not left <= prev["end_frame"] <= curr["start_frame"] <= right
                or (prev.get("_word_frames") and prev["start_frame"]+prev["_word_frames"][-1][1] > left)
                or (curr.get("_word_frames") and curr["start_frame"]+curr["_word_frames"][0][0] < right)
                or np.max(np.abs(base[left:right])) > .0001):
            continue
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
