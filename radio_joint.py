"""Find pauses in shared takes and check speaker edges on the retimed dialogue clock."""
import re
from itertools import combinations, groupby, pairwise

import numpy as np

from radio_alignment import HOP, _runs, _speech, speech_weight
from radio_wordmarks import words

MS = HOP // 10


def separated(rows, i):
    """Both internal edges of this turn coincide with measured dialogue pauses."""
    group = rows[i].get("group")
    if group is None:
        return False
    left = i > 0 and rows[i-1].get("group") == group
    right = i+1 < len(rows) and rows[i+1].get("group") == group
    return ((left or right) and (not left or rows[i].get("_dialogue_pause"))
            and (not right or rows[i+1].get("_dialogue_pause")))


def _pauses(signal, speech, timed):
    """Keep both sides of a break, ignoring short stops and noisy valleys."""
    frames = signal[:len(signal)//HOP*HOP].reshape(-1, HOP)
    quiet = (np.std(frames, axis=1) < .002) & (np.max(np.abs(frames), axis=1) < .007)
    minimum = 10 if timed else 18
    for p in np.flatnonzero(np.diff(speech) > minimum) + 1:
        a, b = int(speech[p-1])+1, int(speech[p])
        if any(j-i >= 10 for i, j in _runs(quiet[a:b])):
            yield a*HOP, b*HOP, int(p)


def _quiet_span(dry, a, b):
    # A sigh can sit inside a long pause. Keep the marker in actual quiet.
    frames = dry[a:b].reshape(-1, HOP)
    quiet = (np.std(frames, axis=1) < .002) & (np.max(np.abs(frames), axis=1) < .007)
    i, j = max(_runs(quiet), key=lambda span: span[1]-span[0])
    return a+int(i)*HOP, a+int(j)*HOP


def _quiet_center(dry, a, b):
    lo, hi = _quiet_span(dry, a, b)
    return (lo+hi)//2


def word_pauses(dry, group, marks):
    """Resolve a shared take only if every handoff has a unique pause between words."""
    names = [line.get("character") or line.get("speaker") for line in group]
    if (not all(names) or any(a == b for a, b in pairwise(names))
            or any(line.get("perspective", "scene") != "scene" or line.get("speaker") == "N"
                   or line.get("pause_ms", 0) < 0 for line in group)
            or len(marks) != len(group) or not all(marks)):
        return
    speech = _speech(dry)
    if speech is None or len(speech) < 28*len(group):
        return
    frames = speech*HOP
    if any(not np.any((frames >= a-2*HOP) & (frames < b+2*HOP))
           for turn in marks for a, b in turn):
        return
    gaps = list(_pauses(dry, speech, True))
    cuts, positions = [], [0]
    for before, after in pairwise(marks):
        left, right = before[-1][1], after[0][0]
        matches = [(a, b, p) for a, b, p in gaps if left <= (a+b)//2 <= right]
        if len(matches) != 1:
            return
        a, b, pos = matches[0]
        start, end = _quiet_span(dry, a, b)
        lo, hi = max(start, left), min(end, right)
        if hi-lo < 6*HOP:
            return
        cuts.append((lo+hi)//2)
        positions.append(pos)
    if min(np.diff([*positions, len(speech)])) >= 28:
        return cuts


def name_pauses(dry, group):
    """Match an entire exchange including isolated names. Never promote estimates to word marks."""
    names = {words(line.get("character") or "") for line in group}
    if len(names) != 2 or "" in names:
        return
    weights, cuts = [], []
    for line in group:
        text = line["text"]
        if (line.get("perspective") != "scene" or line.get("pause_ms", 0) < 0
                or any(c.isdigit() for c in text)):
            return
        head, *rest = re.split(r"[.!?,…]+\s+", text.strip(), maxsplit=1)
        other = names - {words(line["character"])}
        chunks = [head, rest[0]] if rest and words(head) in other else [text]
        weights.extend(sum(map(speech_weight, words(chunk).split())) for chunk in chunks)
        cuts.append(len(weights))
    if len(weights) == len(group) or not min(weights):
        return
    speech = _speech(dry)
    if speech is None or not len(speech):
        return
    gaps = list(_pauses(dry, speech, False))
    if len(gaps) != len(weights)-1:
        return
    lengths = np.diff([0, *[pos for _, _, pos in gaps], len(speech)])
    expected = np.array(weights)*len(speech)/sum(weights)
    if np.any(lengths < 20) or np.any((lengths < .60*expected) | (lengths > 1.85*expected)):
        return
    return [_quiet_center(dry, *gaps[cut-1][:2]) for cut in cuts[:-1]]


def dialogue_pauses(dry, group):
    """Resolve turns only when one division of the spoken clauses fits the whole take."""
    names = [line.get("character") or line.get("speaker") for line in group]
    if (not 2 <= len(group) <= 6 or not all(names) or len(set(names)) != 2
            or any(a == b for a, b in pairwise(names))):
        return
    weights, turns = [], []
    for line in group:
        text = line["text"].strip()
        if (line.get("perspective", "scene") != "scene" or line.get("speaker") == "N"
                or line.get("pause_ms", 0) < 0 or any(c.isdigit() for c in text)):
            return
        # The actor may pause within a turn, especially between admitting a
        # mistake and asking for forgiveness. Account for either delivery.
        for chunk in re.split(r"(?:[.!?…,;:]+\s+|\s+(?=(?:ama|fakat|yine de)\s))", text, flags=re.I):
            weights.append(sum(map(speech_weight, words(chunk).split())))
        turns.append(len(weights))
    if not min(weights) or len(weights)-len(turns) > 8:
        return
    speech = _speech(dry)
    if speech is None or len(speech) < 20*len(group):
        return
    gaps = list(_pauses(dry, speech, False))
    count = len(gaps)+1
    if not len(group) <= count <= len(weights):
        return
    lengths = np.diff([0, *[pos for _, _, pos in gaps], len(speech)])
    if min(lengths) < 20:
        return
    optional = [i for i in range(1, len(weights)) if i not in turns]
    cumulative = np.cumsum([0, *weights])*len(speech)/sum(weights)
    found = None
    for internal in combinations(optional, count-len(turns)):
        edges = sorted([0, *turns, *internal])
        expected = np.diff(cumulative[edges])
        if np.any((lengths < .60*expected) | (lengths > 1.75*expected)):
            continue
        assignment = [edges.index(t)-1 for t in turns[:-1]]
        if found is not None and found != assignment:
            return
        found = assignment
    if found:
        return [_quiet_center(dry, *gaps[i][:2]) for i in found]


def short_answer_edge(dry, pair, edge):
    """Recover a one-word answer which the length estimate attached to the question.

    Change the analysis boundary only. Require a simple question and two
    distinct pauses bracketing the answer, with further speech on its right.
    """
    left, right = pair
    if (left.get("speaker") == right.get("speaker") or any(
            l.get("perspective", "scene") != "scene" or l.get("speaker") == "N"
            or l.get("pause_ms", 0) < 0 or l.get("rethink") for l in pair)):
        return
    question = left["text"].strip()
    answer = re.fullmatch(r"([^.!?,;…]+)[.!?,]\s+(.+)", right["text"].strip())
    if (not re.fullmatch(r"[^.!?,;…:]+\?", question) or not answer
            or words(answer[1]) not in {"evet", "hayir", "var", "yok", "olur", "tabii", "tamam", "peki"}
            or len(words(answer[2]).split()) < 2 or any(c.isdigit() for c in question)):
        return
    speech = _speech(dry)
    if speech is None:
        return
    gaps = np.flatnonzero(np.diff(speech) >= 21)+1
    if len(gaps) != 2:
        return
    p, q = gaps
    a, b = int(speech[p-1]+1)*HOP, int(speech[p])*HOP
    last = int(speech[q-1]+1)*HOP
    if (not b-40*MS <= edge <= last+220*MS or b-a < 280*MS
            or not 16 <= q-p <= 70 or p < 52 or len(speech)-q < 26):
        return
    # The isolated syllable can be slower than the question. Reject an
    # implausibly long tail or a breath in place of the answer.
    expected = sum(map(speech_weight, words(question).split()))
    if not .35 <= ((q-p)/p)*expected/speech_weight(words(answer[1])) <= 4.5:
        return
    mid = (a+b)//2
    peak = np.std(dry[b:last])
    if (peak >= .012 and np.std(dry[a: b]) < .12*peak
            and np.max(abs(dry[mid-45*MS:mid+45*MS])) < .013
            and abs(mid-edge) < 1_200*MS):
        return mid


def reply_seam(dry, lines, marks, origin):
    """Keep a restart with its speaker. Return no estimate when two pauses compete."""
    if all(marks):
        left, right = origin+marks[0][-1][1], origin+marks[1][0][0]
        if 0 < left <= right < len(dry):
            return (left+right)//2, "word"
        return
    if any(marks) or any(c.isdigit() for line in lines for c in line["text"]):
        return
    speech = _speech(dry)
    if speech is None or len(speech) < 56:
        return
    weights = [sum(map(speech_weight, words(line["text"]).split())) for line in lines]
    if not min(weights):
        return
    expected = np.array(weights)*len(speech)/sum(weights)
    tolerance = min(65, 16+.18*min(expected))
    options = []
    for a, b, pos in _pauses(dry, speech, False):
        lengths = np.array([pos, len(speech)-pos])
        if (abs(pos-expected[0]) <= tolerance and min(lengths) >= 28
                and np.all((lengths >= .60*expected) & (lengths <= 1.60*expected))):
            options.append((a, b))
    if len(options) != 1:
        return
    return _quiet_center(dry, *options[0]), "speech"


def _resolve(group, script, dry):
    origin, stop = group[0]["start_frame"], group[-1]["end_frame"]
    if not 0 <= origin < stop <= len(dry):
        return
    for row, line in zip(group, script):
        if (row["boundary"] != "tahmini" or row.get("_overlap") or row.get("mode") != "scene"
                or not row.get("name") or row["start_frame"] >= row["end_frame"]
                or (line.get("character") and row["name"] != line["character"])):
            return
    for i, (left, right) in enumerate(pairwise(group)):
        if (left["scene"] != right["scene"] or left["name"] == right["name"]
                or left["end_frame"] != right["start_frame"] or script[i].get("pause_ms", 0) < 0):
            return

    signal = dry[origin:stop]
    speech = _speech(signal)
    if speech is None or len(speech) < 28*len(group):
        return
    tokens = [words(line["text"]).split() for line in script]
    if not all(tokens):
        return
    # Never mix partial word evidence with a conflicting estimate. _clock
    # comes from alignment.prepare after word count, bounds and speech checks.
    timed = any(row.get("_clock") for row in group)
    if timed:
        for row, text in zip(group, tokens):
            marks = row.get("_clock", ())
            if len(marks) != len(text):
                return
            last = row["start_frame"]
            for _, _, a, b, source in marks:
                if source != "word" or not last <= a < b <= row["end_frame"]:
                    return
                last = b
    elif any(c.isdigit() for line in script for c in line["text"]):
        return

    # Compare elapsed voiced time for the full script, not the length of
    # the nearest silence. A speaker can pause mid-sentence for longer.
    weights = [sum(map(speech_weight, text)) for text in tokens]
    expected = np.asarray(weights) * (len(speech)/sum(weights))
    pauses = list(_pauses(signal, speech, timed))
    starts, ends, positions = [origin], [], [0]
    for i, (left, right) in enumerate(pairwise(group)):
        seam = left["end_frame"] - origin
        candidates = []
        for a, b, pos in pauses:
            mid = (a+b)//2
            if timed:
                if not left["_clock"][-1][3] <= origin+mid <= right["_clock"][0][2]:
                    continue
            else:
                tolerance = min(80, 18 + .18*min(expected[i:i+2]))
                # A second plausible break close to the edit marker can
                # be a hesitation. Do not silently give it to either actor.
                if abs(pos-sum(expected[:i+1])) > tolerance or not a-200*MS <= seam <= b+200*MS:
                    continue
            candidates.append((a, b, pos))
        if len(candidates) != 1:
            return
        a, b, pos = candidates[0]
        if pos <= positions[-1] or (not timed and not a-20*MS <= seam <= b+20*MS):
            return
        # Preserve short consonants at either side. A single midpoint can
        # put a real onset outside the detector's 480 ms search window.
        ends.append(origin + min(a + 60*MS, (a+b)//2))
        starts.append(origin + max(b - 60*MS, (a+b)//2))
        positions.append(pos)
    lengths = np.diff([*positions, len(speech)])
    if np.any(lengths < 28) or (not timed and np.any((lengths < .60*expected) | (lengths > 1.60*expected))):
        return
    ends.append(stop)
    for row, a, b in zip(group, starts, ends):
        yield row["line"], {"start_frame": a, "end_frame": b, "boundary": "ölçülen",
                            "method": "word" if timed else "speech"}


def suspect_seams(rows, lines, dry):
    """Flag competing pauses for listening only. Text length cannot prove who spoke."""
    for key, it in groupby(rows, key=lambda r: r.get("group")):
        group = list(it)
        if (key is None or not 2 <= len(group) <= 6
                or any(r["boundary"] != "tahmini" or r.get("_word_frames")
                       or r.get("_overlap") for r in group)):
            continue
        origin = group[0]["start_frame"]
        audio = dry[origin:group[-1]["end_frame"]]
        speech = _speech(audio)
        if speech is None or len(speech) < 100:
            continue
        weights = [sum(map(speech_weight, words(lines[r["line"]-1]["text"]).split())) for r in group]
        if not min(weights):
            continue
        pauses = list(_pauses(audio, speech, False))
        for i, (left, right) in enumerate(pairwise(group), 1):
            if left["name"] == right["name"]:
                continue
            edge = right["start_frame"] - origin
            expected = len(speech)*sum(weights[:i])/sum(weights)
            delta = abs(np.searchsorted(speech*HOP, edge)-expected)
            if delta < 45:
                continue
            # A much stronger pause could explain the discrepancy, including
            # cases where both candidates straddle the expected turn equally.
            current = max((b-a for a,b,_ in pauses if a <= edge <= b), default=0)
            if any(350*MS <= abs((a+b)//2-edge) <= 2400*MS
                   and left["start_frame"] < origin+a < origin+b < right["end_frame"]
                   and b-a >= max(current+160*MS, 300*MS) and abs(pos-expected) <= delta+6
                   for a,b,pos in pauses):
                yield dict(kind="boundary", anchor=left["line"], line=right["line"], estimated=True)


def measure(rows, lines, dry):
    """A whole take must agree. Never overwrite an edit, an actor reference or a script marker."""
    windows = {}
    for key, members in groupby(rows, key=lambda r: r.get("group")):
        group = list(members)
        if key is None or not 2 <= len(group) <= 6 or group[0]["boundary"] != "tahmini":
            continue
        first = group[0]["line"] - 1
        if (first < 0 or first+len(group) > len(lines)
                or any(row["line"] != first+i for i, row in enumerate(group, 1))):
            continue
        windows.update(_resolve(group, lines[first:first+len(group)], dry))
    return windows


def confirm_pauses(rows, lines, stereo, takes):
    """Confirm an entire shared take on the edited clock without moving any speech."""
    confirmed = []
    for key, it in groupby(rows, key=lambda r: r["group"]):
        group = list(it)
        if (not 2 <= len(group) <= 6 or not 1 <= key <= len(takes)
                or all(r.get("_dialogue_pause") for r in group[1:])):
            continue
        take = takes[key-1]
        if (take.get("count") != len(group) or take.get("bounds") or "word_frames" in take
                or any(lines[r["line"]-1].get("pause_ms", 0) < 0 for r in group)
                or any(r.get("_word_frames") or r.get("reply_alignment") == "uncertain"
                       or r.get("_overlap") for r in group)):
            continue
        # A hesitation can occur at an unpunctuated word. Independently compare the
        # voiced lengths of all turns, then require quiet at the cut on BOTH channels.
        start, stop = group[0]["start_frame"], group[-1]["end_frame"]
        windows = measure(group, lines, stereo[:, 0])
        if len(windows) != len(group):
            continue
        for left, right in pairwise(group):
            mid = right["start_frame"]
            a, b = mid-30*MS, mid+30*MS
            if (not start < a < b < stop
                    or not windows[left["line"]]["end_frame"] <= mid <= windows[right["line"]]["start_frame"]
                    or not np.max(np.abs(stereo[a:b])) < .010
                    or not np.max(np.std(stereo[a:b].reshape(3, 20*MS, 2), axis=1)) < .002):
                break
        else:
            for row in group[1:]:
                if not row.get("_dialogue_pause"):
                    row["_dialogue_pause"] = True
                    confirmed.append(row["line"])
    return confirmed


def summary(rows, onsets, endings):
    """Report only observed edges, with timestamps on the delivered MP3 clock."""
    starts = {item["line"]: item for item in onsets}
    stops = {item["line"]: item for item in endings}
    eligible = sum(r["boundary"] in ("tahmini", "ölçülen") for r in rows)
    checked = {r["line"] for r in rows if r["boundary"] == "ölçülen"} & starts.keys() & stops.keys()
    matched = sum(starts[n]["status"] == stops[n]["status"] == "present" for n in checked)
    transitions = []
    for left, right in pairwise(rows):
        i, j = left["line"], right["line"]
        if i not in checked or j not in checked or left["group"] != right["group"]:
            continue
        a, b = stops[i]["at_ms"], starts[j]["at_ms"]
        if a < b:
            transition = {"line": i, "reply": j, "end_ms": a, "onset_ms": b, "method": left["method"]}
            if stops[i]["status"] != "present" or starts[j]["status"] != "present":
                transition["review"] = True
            transitions.append(transition)
    return {"eligible": eligible, "checked": len(checked), "matched": matched,
            "skipped": eligible-len(checked), "transitions": transitions}
