"""Read-only listening checks. All public markers use the delivered MP3 clock."""
from collections import defaultdict
from itertools import pairwise

import numpy as np

import radio_endings
import radio_joint
import radio_onset
import radio_speech_check
import radio_transitions
from radio_listen import distance
from radio_score import SR
from radio_timbre import expressive
from radio_voice import drift, profile

MS = SR // 1000
HOP = 20 * MS
WINDOW = np.hanning(HOP).astype(np.float32)


def _db(power):
    return 10 * np.log10(power + 1e-12)


def _power(audio):
    """20 ms, mean power across both ears. Limit temporary copies to 5 s."""
    out = np.empty(len(audio)//HOP, np.float32)
    for i in range(0, len(out), 250):
        block = audio[i*HOP:min(i+250, len(out))*HOP]
        out[i:i+250] = np.mean((block**2).reshape(len(block)//HOP, -1), axis=1)
    return out


def _speech_reference(dry, offset, levels, a, b, prior):
    """At a first stressed syllable compare speech to speech, not to a quiet intro."""
    if dry is None:
        return prior
    left, right = a*HOP-offset*MS, (b+4)*HOP-offset*MS
    if left < 0 or right > len(dry) or np.mean(dry[left:right]**2) < 1.e-4:
        return prior
    # Prefer the previous 3.5 s. Only look ahead at an entrance, excluding
    # the loud event itself and its release from the reference.
    def voiced(lo, hi):
        lo = max(lo, (offset*MS+HOP-1)//HOP)
        hi = min(hi, len(levels), (len(dry)+offset*MS)//HOP)
        if hi <= lo:
            return np.empty(0)
        active = _power(dry[lo*HOP-offset*MS:hi*HOP-offset*MS]) > 1.e-4
        return levels[lo:hi][active]

    ref = voiced(a-175, a)
    if len(ref) < 12:
        ref = voiced(b+10, b+110)
    return ref if len(ref) >= 12 else prior


def _bands(stereo):
    """Compare speech body and articulation separately, without mono cancellation."""
    out = np.full((len(stereo)//HOP, 2), -120., np.float32)
    scale = 2 / (HOP * np.sum(WINDOW**2))
    for i in range(0, len(out), 250):
        block = stereo[i*HOP:min(i+250, len(out))*HOP]
        if not np.any(block):
            continue
        samples = block.reshape(-1, HOP, 2) * WINDOW[None, :, None]
        power = np.mean(abs(np.fft.rfft(samples, axis=1))**2, axis=2) * scale
        for j, band in enumerate((slice(7, 25), slice(25, 100))):  # 350–1250 and 1250–5000 Hz
            out[i:i+250, j] = _db(power[:, band].sum(axis=1))
    return out


def _runs(mask, minimum):
    edges = np.diff(np.r_[False, mask, False].astype(np.int8))
    for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if b-a >= minimum:
            yield int(a), int(b)


def _conflicts(voice, fx):
    # At least 100 ms of real competing energy in the same band.
    conflict = (voice > -41) & (fx > -39) & (fx >= voice-3)
    return _runs(conflict.any(axis=1), 5)


def _masked_speech(voice, music, source):
    """Require 240 ms of competition, bridging only short breaks between syllables."""
    same_band = (voice > -41) & (music > -42) & (music >= voice-3)
    busy = np.flatnonzero(same_band.any(axis=1) & (source > -42))
    for group in np.split(busy, np.flatnonzero(np.diff(busy) > 4)+1):
        if len(group) >= 12 and len(group) >= .6*(group[-1]-group[0]+1):
            yield int(group[0]), int(group[-1])+1


def _silences(source, delivered, rows, lines):
    """Quiet in both the retimed voice and the MP3, with real speech on both sides."""
    size = min(len(source), len(delivered))
    quiet = (source[:size] < -48) & (delivered[:size] < -46)
    protected = np.zeros(size, dtype=bool)
    for row in rows:
        spans = []
        if row.get("_holds"):
            spans.append(row["_holds"][1:])
        for key in ("rest", "hesitation"):
            if row.get(key):
                start = row["start_frame"] + row[key]["start_ms"]*MS
                spans.append((start, start+row[key]["duration_ms"]*MS))
        for a, b in spans:
            protected[max(0, a//HOP):max(0, (b+HOP-1)//HOP)] = True
    for a, b in _runs(quiet, 100):
        if (protected[a:b].any() or np.count_nonzero(source[max(0, a-50):a] > -38) < 5
                or np.count_nonzero(source[b:b+50] > -38) < 5):
            continue
        # A gap can include silence recorded at either end of the neighbouring takes.
        left = next((r for r in reversed(rows) if r["start_frame"] < a*HOP), None)
        right = next((r for r in rows if r["end_frame"] > b*HOP), None)
        if not left or not right or left.get("scene") != right.get("scene"):
            continue
        if any(r.get("_overlap") or r.get("boundary") not in ("tek", "ayrı")
               or r.get("music_cue") == "cut_to_silence" for r in (left, right)):
            continue
        if right is not left:
            if (right["line"] != left["line"]+1 or b-a < 125
                    or left.get("after", "none") != "none" or right.get("before", "none") != "none"
                    or right.get("_keep_air") or right.get("_reply_window")
                    or (lines and lines[left["line"]-1].get("pause_ms", 0) >= 1000)):
                continue
        yield left, a, b


def _edge_is_hot(x):
    # An immediate start deserves a listen, but cannot prove a word was cut.
    near = x[:60*MS].reshape(6, -1)
    db = _db(np.mean(near**2, axis=1))
    return min(db[:2]) > -32 and min(db[:2]) > np.max(db)-10 and sum(db > -35) >= 5


def _changes(rows):
    groups = defaultdict(list)
    for r in rows:
        check = r.pop("_final_voice", None)
        if (check and not expressive(r) and not r.get("_overlap")
                and r["boundary"] != "tahmini" and r.get("space") != "telephone"):
            groups[r["name"], r["mode"]].append((r, check))
    for group in groups.values():
        # One independent vote per recording. Never elect a reference from
        # two contradictory takes or compare two parts of the same take.
        unique = {r["group"]: m for r, m in group}
        ref = profile(list(unique.values()))
        if not ref:
            continue
        for r, m in group:
            others = [(s, v) for s, v in group if s["group"] != r["group"] and not drift(ref, v)]
            if others:
                anchor, example = min(others, key=lambda item: distance(ref, item[1]))
                changed = drift(ref, m) and drift(example, m)
                # Do not judge a level change on a single take or a role in motion.
                delta = None
                if not changed and "level" in m and not r.get("motion"):
                    levels = {s["group"]: v["level"] for s, v in others
                              if "level" in v and not s.get("motion")}
                    if len(levels) >= 2:
                        typical = float(np.median(list(levels.values())))
                        stable = {g for g, level in levels.items() if abs(level-typical) <= 2.}
                        if (len(stable) > len(levels)//2 and abs(m["level"]-typical) >= 7.
                                and abs(m["level"]-example.get("level", m["level"])) >= 6.
                                and anchor["group"] in stable):
                            delta = round(m["level"]-typical, 1)
                yield r, anchor, changed, delta


class FinalCheck:
    """Consume the isolated tracks where they exist, then check the encoded copy."""
    def __init__(self, lines=()):
        self.lines = lines
        self.voice = None
        self.fx = None
        self.score_bands = None
        self.music_tails = {}
        self.excerpts = {}
        self.openings = {}
        self.opening_changes = []
        self.endings = {}
        self.ending_changes = []
        self.joint = {}
        self.scene_changes = []

    def dialogue(self, directed, rows=(), dry=None, edits=()):
        self.voice = _bands(directed)
        self.openings = radio_onset.collect(rows, dry, directed, edits) if dry is not None else {}
        self.opening_changes = []
        self.endings = radio_onset.collect(rows, dry, directed, ending=True) if dry is not None else {}
        self.ending_changes = []
        for line in self.openings.keys() & self.endings.keys():
            # A short word may occupy both windows. Never duck its backing twice.
            if self.endings[line].start - self.openings[line].start < 390*MS:
                self.endings[line].protect = False
        for prev, curr in pairwise(rows):
            ending, opening = self.endings.get(prev["line"]), self.openings.get(curr["line"])
            if ending and opening and opening.start - ending.start < 100*MS:
                ending.protect = False
        # Only add these read-only references after all decisions about the
        # backing tracks. They must not affect protection on adjacent takes.
        self.joint = radio_joint.measure(rows, self.lines, dry) if dry is not None else {}
        if self.joint:
            shared = [r | self.joint[r["line"]] for r in rows if r["line"] in self.joint]
            starts = radio_onset.collect(shared, dry, directed)
            stops = radio_onset.collect(shared, dry, directed, ending=True)
            for line in list(self.joint):
                if line not in starts or line not in stops:
                    del self.joint[line]
                    continue
                self.openings[line] = starts[line]
                self.endings[line] = stops[line]

    def protect_edges(self, bus, layer):
        self.opening_changes.extend(radio_onset.protect(self.openings, bus, layer))
        self.ending_changes.extend(radio_onset.protect(self.endings, bus, layer))

    def music(self, scored):
        self.score_bands = _bands(scored)
        # Shared takes have read-only voice references. Retain just the music
        # around a potentially masked ending for a delivery-verified second pass.
        self.music_tails.clear()
        for line in self.joint:
            ref = self.endings[line]
            a, b = ref.start-180*MS, ref.start+120*MS
            if not 0 <= a < b <= len(scored):
                continue
            score = ref.read(scored, 120*MS)
            loud = (np.mean(score.reshape(6, -1)**2, axis=1)
                    > .6*np.mean(ref.voice[:120*MS].reshape(6, -1)**2, axis=1))
            if np.any(loud[1:] & loud[:-1]):
                self.music_tails[line] = (a, scored[a:b].copy())

    def effects(self, protected, rows=()):
        self.fx = _bands(protected)
        self.excerpts.clear()
        if self.voice is None:
            return
        # The effects buffer becomes the mix next. Save only short,
        # confirmed collisions with room for a smooth attack and release.
        for r in rows:
            if r.get("_overlap") or r["boundary"] not in ("tek", "ayrı"):
                continue
            lo, hi = (r["start_frame"]+HOP-1)//HOP, r["end_frame"]//HOP
            for p, q in _conflicts(self.voice[lo:hi], self.fx[lo:hi]):
                if q-p > 75 or p < 2 or lo+q+5 > hi:
                    continue
                a, b = lo+p-2, lo+q+5
                key = r["line"], (2*lo+p+q)*10
                self.excerpts[key] = (a, b, protected[a*HOP:b*HOP].copy())

    def finish(self, mp3, rows, offset, dry):
        duration = len(mp3)//MS
        hits = []
        result = dict(duration_ms=duration, edges_checked=0, compared_lines=0, music_checked=0,
                      isolated=dry is not None, findings=hits)
        if self.scene_changes:
            result["scene_changes"] = radio_transitions.inspect(mp3, self.scene_changes)

        def note(kind, at, row=None, **extra):
            at = min(duration, max(0, int(at)))
            hits.append(dict(kind=kind, at_ms=at, line=row["line"] if row else None, **extra))

        # The 100 ms window avoids treating a single transient as a sustained jump.
        power = _power(mp3)
        if len(power) >= 5:
            levels = _db(power)
            sustained = _db(np.convolve(power, np.full(5, .2), "valid"))
            peak = int(sustained.argmax())
            result["loudest_ms"] = peak*20+50
            active = levels[levels > -38]
            floor = max(-11.5, np.percentile(active, 60)+8.0) if len(active) else 0
            last = -100
            for a, b in _runs(sustained > floor, 1):
                i = a + int(sustained[a:b].argmax())
                # Compare with other strong syllables, not a pause or quiet
                # underscoring immediately before a new sentence.
                prior = levels[max(0, a-175):a]
                prior = prior[prior > -38]
                if i-last < 75 or len(prior) < 12:
                    continue
                prior = _speech_reference(dry, offset, levels, a, b, prior)
                rise = float(sustained[i]-np.percentile(prior, 75))
                longer = _db(power[max(0, i-2):i+8].mean())
                if (rise >= 10 and max(levels[a-3:a]) < sustained[i]-3
                        and (longer > -12 or sustained[i] > -8.5)):
                    note("jump", i*20+50, rise_db=round(rise, 1),
                         start_ms=a*20, end_ms=(b+4)*20)
                    last = i
        if dry is None:
            return result

        start = offset*MS
        onsets = []
        result["onsets"] = onsets
        result["onset_protection"] = self.opening_changes
        result["endings"] = []
        result["ending_protection"] = self.ending_changes
        delivered = _db(_power(mp3[start:start+len(dry)]))
        source = _db(_power(dry))
        for row, p, q in _silences(source, delivered, rows, self.lines):
            note("silence", offset+(p+q)*10, row, start_ms=offset+p*20,
                 end_ms=offset+q*20, length_ms=(q-p)*20)
        checked = [r | self.joint[r["line"]] if r["line"] in self.joint else r for r in rows]
        if self.lines:
            result["speech"], speech_hits = radio_speech_check.audit(checked, self.lines, dry, offset)
            for hit in speech_hits:
                hit["at_ms"] = max(0, min(duration, hit["at_ms"]))
            hits.extend(speech_hits)
        for index, r in enumerate(checked):
            # Keep continuous coverage of the original recording for dropouts,
            # truncation and effects even between the measured speech windows.
            lo = (rows[index]["start_frame"]+HOP-1)//HOP
            hi = rows[index]["end_frame"]//HOP
            if hi-lo < 5:
                continue
            a, b = r["start_frame"], r["end_frame"]
            if not r.get("_overlap") and r["boundary"] in ("tek", "ayrı", "ölçülen"):
                result["edges_checked"] += 1
                opening = self.openings.get(r["line"])
                hot = _edge_is_hot(dry[a:b])
                if opening is not None:
                    at = min(duration, offset+round(opening.start/MS))
                    state = radio_onset.compare(opening, mp3[start:])
                    onsets.append({"line": r["line"], "at_ms": at, "status": state,
                                   "immediate": bool(hot), "preroll_ms": opening.preroll})
                    if state in ("studio_loss", "mix_loss", "competition"):
                        note(state, at, r)
                        hot = False
                    elif opening.preroll and state == "present":
                        # The line marker sits inside an approved pronunciation
                        # edit. Its earlier onset was checked on the MP3 itself.
                        hot = False
                if hot:
                    note("head", offset+round(a/MS), r)
                hot_tail = _edge_is_hot(dry[a:b][::-1])
                ending = self.endings.get(r["line"])
                if ending is not None:
                    at = min(duration, offset+round(ending.start/MS))
                    state = radio_onset.compare(ending, mp3[start:start+len(dry)])
                    record = {"line": r["line"], "at_ms": at, "status": state, "abrupt": bool(hot_tail)}
                    if r.get("_clock") and r["_clock"][-1][4] == "word":
                        record["word_timing"] = True
                    result["endings"].append(record)
                    if state in ("studio_loss", "mix_loss", "competition"):
                        note("end_" + state, at, r)
                        hot_tail = False
                    if index < len(self.lines):
                        short = radio_endings.rushed_word(r, self.lines[index], ending.start)
                        if short is not None:
                            record["rushed_ms"] = short
                            note("rushed_word", at, r, word_ms=short)
                    if index+1 < min(len(rows), len(self.lines)):
                        nxt = checked[index+1]
                        reply = self.openings.get(nxt["line"])
                        if reply and radio_endings.exchange(r, nxt):
                            gap = round((reply.start-ending.start)/MS)
                            record["reply_gap_ms"] = gap
                            if nxt.get("reply_space_ms"):
                                record["added_ms"] = nxt["reply_space_ms"]
                            if not radio_endings.ordinary(r, nxt, self.lines[index], self.lines[index+1]):
                                record["directed"] = True
                            elif gap < 120:
                                note("early_reply", at, r, gap_ms=gap)
                if hot_tail:
                    note("tail", offset+round(b/MS), r)
            # Compare the final file with the same retimed, unpadded voice.
            # Ignore the fade zone on either side of the line.
            left, right = lo+2, min(hi-2, len(delivered))
            if right > left:
                missing = (source[left:right] > -34) & (delivered[left:right] < -56)
                for p, q in _runs(missing, 3):
                    note("dropout", offset+(left+p)*20, r, length_ms=(q-p)*20)
            if hi-len(delivered) >= 3 and np.any(source[max(lo,len(delivered)):hi] > -34):
                note("truncated", duration, r)
                break
            if self.voice is None or r.get("_overlap"):
                continue
            if self.score_bands is not None and r["boundary"] in ("tek", "ayrı"):
                stop = min(hi, len(self.voice), len(self.score_bands), len(source), len(delivered))
                if stop-lo >= 12:
                    result["music_checked"] += 1
                    for p, q in _masked_speech(self.voice[lo:stop], self.score_bands[lo:stop], source[lo:stop]):
                        note("music", offset+(2*lo+p+q)*10, r, length_ms=(q-p)*20,
                             start_ms=offset+(lo+p)*20, end_ms=offset+(lo+q)*20)
            if self.fx is None:
                continue
            voice, fx = self.voice[lo:hi], self.fx[lo:hi]
            for p, q in _conflicts(voice, fx):
                note("mask", offset+lo*20+(p+q)*10, r, length_ms=(q-p)*20)

        if any(r["boundary"] == "tahmini" for r in rows):
            result["joint_turns"] = radio_joint.summary(checked, onsets, result["endings"])
        for row, anchor, changed, delta in _changes(rows):
            result["compared_lines"] += 1
            if changed:
                note("voice", offset+round(row["start_frame"]/MS), row, reference=anchor["line"])
            elif delta is not None:
                note("voice_level", offset+round(row["start_frame"]/MS), row,
                     reference=anchor["line"], delta_db=delta)
        hits.sort(key=lambda item: item["at_ms"])
        return result
