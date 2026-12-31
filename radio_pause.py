"""Give a dramatic turn room only inside a confirmed pause in one actor's recording."""
import re

import numpy as np

import radio_subtext
import radio_rethink
from radio_drama import turning_point
from radio_exchange import correction
from radio_reaction import plain
from radio_score import SR
from radio_wordmarks import checked_frames, words as spoken_words

MS = SR//1000
TARGET = {"stillness": 840, "loss": 720, "discovery": 585, "doubt": 640, "clue": 535, "rethink": 365}
LABELS = {"stillness": "Sessizliği dinleme", "loss": "Kaybı hissetme",
          "discovery": "Fark ediş", "doubt": "Soruyu tartma", "clue": "İpucunu değerlendirme",
          "rethink": "Sözünü düzeltmeden önce düşünme"}
_STOP = re.compile(r"\b(?:beklemeden|bir cirpida|soluksuz|hizlan\w*|tereddutsuz|duraksamadan)\b")


def cues(text):
    """The weight predicts a search region only, never a cut location."""
    clauses = re.findall(r"[^.!?…]+[.!?…]*", text)
    if len(clauses) < 2:
        return
    weights = [len(re.findall("[aeiou]", plain(c))) + 2 + c.count(",") for c in clauses]
    total = sum(weights)
    for i, clause in enumerate(clauses):
        turn = turning_point(clause)
        if not turn or turn[0] not in TARGET:
            continue
        kind = turn[0]
        # Let the question form before it is asked. Give a discovery time to land afterwards.
        boundary = i if kind == "doubt" else i+1
        if 0 < boundary < len(clauses):
            yield kind, sum(weights[:boundary]) / total


def _pauses(voice, *, margin=100):
    step = 5*MS
    frames = voice[:len(voice)//step*step].reshape(-1, step)
    # A dry take can have a faint noise floor even between words. Require
    # a continuous quiet interval, then check its centre more strictly.
    quiet = (np.mean(frames**2, axis=1) < 1e-5) & (np.max(abs(frames), axis=1) < .010)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False].astype(np.int8))).reshape(-1, 2)
    for a,b in edges:
        if a >= margin and b <= len(frames)-margin and b-a >= 30:
            yield int(a*step), int(b*step)


def clean_break(base, left, right):
    """Both channels must be quiet at the splice, with speech on either side."""
    quiet = base[left:right]
    mid = len(quiet)//2
    return (len(quiet) >= 150*MS and left >= SR//4 and right+SR//4 <= len(base)
            and np.max(abs(quiet)) < .009 and np.max(np.mean(quiet**2, axis=0)) < .0025**2
            and np.max(np.mean(quiet[mid-SR//50:mid+SR//50]**2, axis=0)) < .0025**2
            and np.max(abs(base[left-SR//4:left, 0])) >= .015
            and np.max(abs(base[right:right+SR//4, 0])) >= .015)


def _hidden_break(row, text, base):
    """Choose a recorded break, never a splice computed from the text alone."""
    a, b = row["start_frame"], row["end_frame"]
    cut = row["hesitation_after"]
    words = plain(text).split()
    points = radio_subtext.boundaries(text)
    if not 0 < cut < len(words) or cut not in points or b-a < SR:
        return
    spans = list(_pauses(base[a:b, 0], margin=55))
    if row.get("_word_frames") is not None:
        marks = checked_frames(row["_word_frames"], len(words), b-a)
        if not marks:
            return
        start, stop = marks[cut-1][1], marks[cut][0]
        matches = [(lo, hi) for lo, hi in spans if start <= (lo+hi)//2 <= stop]
        if len(matches) != 1:
            return
        lo, hi = matches[0]
        # Never extend an already played hesitation because the transcript
        # assigned part of it to the words either side.
        if hi-lo >= 300*MS or lo < start-20*MS or hi > stop+20*MS:
            return
        lo, hi = max(start, lo), min(stop, hi)
    else:
        if row.get("boundary") not in ("tek", "ayrı") or len(spans) != len(points):
            return
        # Compare speech time only. The first pause may itself be several
        # hundred milliseconds long and mustn't skew a later boundary.
        weights = [max(1, len(re.findall("[aeiou]", word))) for word in words]
        spoken = b-a-sum(r-l for l, r in spans)
        elapsed = 0
        for j, (point, (l, r)) in enumerate(zip(points, spans, strict=True), 1):
            guess = spoken*(sum(weights[:point])+j)/(sum(weights)+len(points)+1)
            if abs(l-elapsed-guess) > min(460*MS, .16*spoken):
                return
            elapsed += r-l
        lo, hi = spans[points.index(cut)]
    if clean_break(base, a+lo, a+hi):
        return a+lo, a+hi


def turn(base, prev, row, before, line, kind, quiet):
    """Place thought either before the answer or inside it. Never silence a speaker."""
    edges = []
    for item, text, last in ((prev, before["text"], True), (row, line["text"], False)):
        if item.get("_overlap") or item.get("_intentional"):
            return
        a, b = item["start_frame"], item["end_frame"]
        if item.get("_word_frames") is not None:
            marks = checked_frames(item["_word_frames"], len(spoken_words(text).split()), b-a)
            if not marks:
                return
            edges.append(a+(marks[-1][1] if last else marks[0][0]))
        elif item.get("boundary") in ("tek", "ayrı"):
            edges.append(b if last else a)
        else:
            return
    left, right = edges
    if left > right:
        return
    pause = max(right-left, quiet[1]-quiet[0] if quiet else 0)
    if kind == "hesitate":
        if pause > 400*MS:
            return
        # The script supplies the ellipsis. Only lengthen a single matching
        # pause, never cut after a predicted syllable.
        text = re.sub(r"\s*(?:…|\.{3})\s*", ". ", line["text"])
        span = _hidden_break(dict(row, hesitation_after=1), text, base)
        if span:
            lo, hi = span
            extra = min(145*MS, 340*MS-(hi-lo))
            if extra >= 60*MS:
                return lo, hi, -extra
        return
    if kind == "stop":
        # Use only the space outside both takes or their verified words.
        # Preserve a soft trailing consonant and a full attack on either side.
        trim = min(420*MS, right-left-150*MS)
        if trim < 45*MS:
            return
        samples = base[left:right]
        n = len(samples)//(5*MS)
        blocks = samples[:n*5*MS].reshape(n, 5*MS, 2)
        if np.max(abs(samples)) < .010 and np.max(np.mean(blocks**2, axis=1)) < 1e-5:
            return left, right, trim
        return
    if kind != "weigh" or not quiet or pause >= 450*MS or right-left < 105*MS:
        return
    # Do not stack silence when the actor is already thinking aloud.
    a = row["start_frame"]
    if any(lo < 950*MS for lo, _ in _pauses(base[a:row["end_frame"], 0], margin=45)):
        return
    left, right = max(left, quiet[0]), min(right, quiet[1])
    extra = min(220*MS, 510*MS-pause)
    if (right-left >= 105*MS and np.max(abs(base[left:right])) < .0001):
        return left, right, -extra


def hesitations(rows, lines, base, gaps):
    last = -6*SR
    for row, line in zip(rows, lines, strict=True):
        private = row.get("subtext_manner") == radio_subtext.CONCEALED or row.get("verified_denial")
        guarded = row.get("subtext") == "deception" and row.get("subtext_manner") in radio_subtext.DECEPTIONS
        if (not row.get("hesitation_after") or row["mode"] != "scene"
                or (row.get("action_frame") == "reported" and not private) or row.get("space") == "telephone"
                or any(row.get(key) for key in ("_overlap", "_intentional", "impulse", "physical_beat",
                                               "handoff", "response", "perception", "projection", "_sound_beat"))
                or any(row.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
                or any(g.line == row["line"] for g in gaps)):
            continue
        # For a guarded denial keep a natural hesitation if the word boundary
        # cannot be verified. Never guess near an unvoiced consonant.
        if guarded and row.get("reply_alignment") == "uncertain":
            continue
        if (private or guarded) and row.get("_word_frames") is None:
            continue
        span = _hidden_break(row, line["text"], base)
        if not span:
            continue
        left, right = span
        if left-last < 6*SR or any(left < g.right and right > g.left for g in gaps):
            continue
        if right-left >= 300*MS:
            continue
        manner = row.get("subtext_manner")
        budget = radio_subtext.performance(row["subtext"], manner).wait_ms
        ceiling = {"tutuk": 395, "kontrollü": 325, "keskin": 305, "telaşlı": 320}.get(manner, 345)
        if private or guarded:
            ceiling = 245
        extra = min(budget*MS, ceiling*MS-(right-left))
        if extra >= 50*MS:
            yield row["line"], left, right, extra
            last = right


def _thought_break(row, text, audio, info):
    """Locate one sustained break between the two words, never inside either one."""
    cut = info["after_word"]
    tokens = spoken_words(text).split()
    if not 0 < cut < len(tokens) or len(audio) < 850*MS:
        return
    marks = row.get("_word_frames")
    if marks is None and info["kind"] in radio_rethink.THOUGHTS:
        # A searching voice can have several small gaps. Never choose one
        # by estimating the word position from the length of the sentence.
        return
    if marks is not None:
        if not checked_frames(marks, len(tokens), len(audio)):
            return
        start, stop = marks[cut-1][1], marks[cut][0]
    elif row.get("boundary") not in ("tek", "ayrı"):
        return
    spans = []
    for channel in audio.T:
        pauses = list(_pauses(channel, margin=36))
        if row.get("face_reaction") and marks:
            # The 5 ms meter can straddle the word clock by one frame.
            # Intersect the two, never extending silence into a word.
            pauses = [(max(a, start), min(b, stop)) for a, b in pauses
                      if start-5*MS <= a < b <= stop+5*MS]
        elif marks:
            pauses = [(a, b) for a, b in pauses if start <= a and b <= stop]
        if len(pauses) != 1:
            return
        spans.append(pauses[0])
    if any(abs(x-y) > 10*MS for x, y in zip(*spans, strict=True)):
        return
    left, right = max(s[0] for s in spans), min(s[1] for s in spans)
    if not 150*MS <= right-left <= 650*MS or np.max(abs(audio[left:right])) >= .001:
        return
    if marks:
        # Don't move a breath or add to a pause that was already played.
        if max(left-start, stop-right) > 60*MS:
            return
    else:
        weights = [max(1, len(re.findall("[aeiou]", word))) for word in tokens]
        speech = len(audio)-(right-left)
        guess = speech*(sum(weights[:cut])+1)/(sum(weights)+2)
        if abs(left-guess) > min(350*MS, .12*speech):
            return
    for edge in (audio[left-150*MS:left], audio[right:right+150*MS]):
        if np.min(np.mean(edge**2, axis=0)) < .009**2:
            return
    return left, right


def _long_redirect(row, text, audio):
    """Shorten only a continuous quiet stretch inside a verified change of subject."""
    info = row["rethink"]
    cut = info["after_word"]
    marks = checked_frames(row.get("_word_frames"), len(spoken_words(text).split()), len(audio))
    if not marks or not 0 < cut < len(marks):
        return
    start, stop = marks[cut-1][1], marks[cut][0]
    if not 900*MS <= stop-start <= 1900*MS or min(start, len(audio)-stop) < 150*MS:
        return
    for edge in (audio[start-150*MS:start], audio[stop:stop+150*MS]):
        if np.min(np.mean(edge**2, axis=0)) < .009**2:
            return
    # Do not bridge even a single frame of breath on either channel.
    step = 5*MS
    origin = start+80*MS
    if info["kind"] in radio_rethink.RESTARTS and np.max(abs(audio[origin:stop-80*MS])) >= .0001:
        return
    count = (stop-80*MS-origin)//step
    frames = audio[origin:origin+count*step].reshape(count, step, 2)
    quiet = np.max(abs(frames), axis=(1, 2)) < .0001
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    if not len(edges):
        return
    first, last = max(edges.reshape(-1, 2).tolist(), key=lambda pair: pair[1]-pair[0])
    left, right = origin+first*step, origin+last*step
    trim = min(280*MS, (stop-start)//4, stop-start-750*MS, right-left-240*MS)
    trim = trim//step*step
    if trim >= 100*MS:
        return left, right, trim, start, stop


def reconsider(rows, lines, base, gaps, *, tighten=False):
    """Adjust only silence within an existing change of mind."""
    last = -8*SR
    for row, line in zip(rows, lines, strict=True):
        remorse = (row.get("face_reaction") or {}).get("remorse")
        if remorse and (not row.get("_word_frames") or row.get("reply_alignment") == "uncertain"):
            continue
        info = row.get("rethink") or remorse
        if (not info or not info.get("after_word")
                or info["kind"] in ("held_farewell", "own_fault", "apology", "need_time")):
            continue
        a, b = row["start_frame"], row["end_frame"]
        if (a-last < 6*SR or row.get("action_frame") == "reported" or row.get("space") == "telephone"
                or any(row.get(k) for k in ("_overlap", "_intentional", "_projected", "physical_beat",
                                           "response", "handoff", "entrance", "listening", "reaction"))
                or any(row.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
                or (not remorse and any(g.left < b and g.right > a for g in gaps))):
            continue
        if info["kind"] in radio_rethink.RESTARTS and row.get("reply_alignment") == "uncertain":
            continue
        span = _thought_break(row, line["text"], base[a:b], info)
        if not span:
            if tighten and info["kind"] in radio_rethink.REDIRECTS:
                edit = _long_redirect(row, line["text"], base[a:b])
                if edit:
                    left, right, trim, start, stop = edit
                    info.update(status="shortened", start_ms=round(start/MS), recorded_ms=round((stop-start)/MS),
                                added_ms=0, removed_ms=round(trim/MS), duration_ms=round((stop-start-trim)/MS))
                    last = a+right
                    yield row["line"], a+left, a+right, -trim
            continue
        left, right = span
        if remorse:
            # Joint takes can include part of the next inter-speaker gap.
            # A change there is safe, a second edit inside the speech isn't.
            marks = row["_word_frames"]
            if any(g.left < a+marks[-1][1] and g.right > a+marks[0][0] for g in gaps):
                continue
        limit = 90 if remorse or info["kind"] in radio_rethink.THOUGHTS else 145
        extra = min(limit*MS, info["target_ms"]*MS-(right-left))
        if extra < 50*MS:
            extra = 0
        info.update(status="measured", start_ms=round(left/MS), recorded_ms=round((right-left)/MS),
                    added_ms=round(extra/MS), duration_ms=round((right-left+extra)/MS))
        last = a+right
        if extra:
            yield row["line"], a+left, a+right, extra


def planned(rows, lines, voice, *, corrections=False, repetitions_only=False):
    last = -12*SR
    for row, line in zip(rows, lines, strict=True):
        a, b = row["start_frame"], row["end_frame"]
        if row.get("rethink") or row.get("affection") or (row.get("face_reaction") or {}).get("remorse"):
            continue
        repair = (corrections and row["mode"] == "scene" and line.get("action_frame") != "reported"
                  and row.get("response") in (None, "repair")
                  and correction(line["text"], repetitions_only=repetitions_only))
        if (row["mode"] not in ("scene", "narration") or row.get("boundary") not in ("tek", "ayrı")
                or row.get("_overlap") or row.get("action_frame") == "reported"
                or row.get("during", "none") != "none" or b-a < (1.4 if repair else 3)*SR
                or row.get("music_cue", "none") not in ("none", "cut_to_silence")
                or row.get("handoff") or (row.get("response") and not repair) or row.get("_intentional")
                or _STOP.search(plain(line.get("direction")))):
            continue
        if repair:
            # Estimate the position, then require a unique physical break in the actor's own take.
            weights = [1+len(re.findall("[aeiou]", part)) for part in repair]
            candidates = [("rethink", weights[0]/sum(weights))]
        else:
            candidates = list(cues(line["text"]))
        if not candidates:
            continue
        slots = list(_pauses(voice[a:b], margin=35 if repair else 100))
        if repair and len(slots) != 1:
            continue
        for kind, fraction in candidates:
            guess = fraction*(b-a)
            near = sorted((abs((l+r)/2-guess), l, r) for l,r in slots)
            if (not near or near[0][0] > min(.78*SR, .11*(b-a))
                    or (len(near)>1 and near[1][0]-near[0][0] < .16*SR)):
                continue
            _, l, r = near[0]
            left, right = a+l, a+r
            extra = min(TARGET[kind]*MS - (right-left), 380*MS)
            mid = (left+right)//2
            center = voice[mid-25*MS:mid+25*MS]
            if repair and np.max(abs(voice[left:right])) >= .001:
                continue
            if (extra < 90*MS or left-last < 10*SR
                    or np.max(abs(center)) >= .006 or np.mean(center**2) >= 5e-6):
                continue
            yield row["line"], kind, left, right, extra
            last = right
            break
