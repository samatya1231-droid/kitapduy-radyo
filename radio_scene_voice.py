"""Compare returns of one fictional role across scenes of this performance only."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

import radio_delivery
import radio_habits
import radio_identity
import radio_joint
import radio_register
import radio_timbre
from radio_listen import analyze
from radio_score import SR
from radio_voice import difference, profile


@dataclass
class Sample:
    index: int
    measure: dict
    neutral: bool
    clear: bool


@dataclass
class Reading:
    scene: int
    samples: list
    measure: dict
    vector: np.ndarray | None
    stable: bool

    @property
    def first(self):
        return self.samples[0].index


def _sample(i, rows, line, script, dry):
    row = rows[i]
    start, end = row["start_frame"], row["end_frame"]
    if (row["mode"] not in ("scene", "narration") or row.get("space") == "telephone"
            or row.get("action_frame") == "reported" or line.get("action_frame") == "reported"
            or row.get("reply_alignment") == "uncertain" or row.get("words", 0) < 2
            or not 0 <= start < end <= len(dry) or not .65*SR <= end-start <= 24*SR
            or any(row.get(k) for k in ("_intentional", "_disguise", "_overlap", "_projected",
                                        "_review_shift", "physical_beat", "ambient_voice", "correction"))
            or line.get("projection") or line.get("physical_beat") or line.get("pause_ms", 0) < 0
            or radio_delivery.intentional(line.get("direction"))
            or radio_delivery.disguised(line.get("direction"))
            or radio_habits.in_disguise(script, line)):
        return
    clear = row["boundary"] in ("tek", "ayrı")
    if not clear and not (radio_joint.separated(rows, i) or row.get("_word_frames")):
        return
    # Never edit an estimated join. For review, require a quiet turn boundary.
    if not clear:
        for j, edge in ((i-1, start), (i+1, end)):
            if 0 <= j < len(rows) and rows[j]["group"] == row["group"]:
                if np.max(np.abs(dry[max(0, edge-SR//25):edge+SR//25])) > .007:
                    return
    m = row.get("measure") or {}
    if not (m.get("level", -100) > -36 and m.get("silence_s", 99) < 1.8):
        return
    neutral = (not radio_identity.protected(line) and not radio_timbre.expressive(row)
               and not any(line.get(k) for k in ("subtext", "undertone", "sound_beat", "rethink",
                                                  "emotion_arc", "hesitation_after", "averted_gaze"))
               and line.get("movement") in (None, "none", "still")
               and not row.get("acting") and line.get("emotion") in (None, "neutral", ""))
    return Sample(i, m, neutral, clear)


def _reading(dry, rows, parts, enabled):
    # Bound the speaker encoder on long scenes. Keep all line measurements.
    eligible = [s for s in parts if s.neutral] or parts
    ordered = eligible
    if len(ordered) > 4:
        ordered = [ordered[round(i*(len(ordered)-1)/3)] for i in range(4)]

    def excerpt(sample):
        r = rows[sample.index]
        a, b = r["start_frame"], r["end_frame"]
        return dry[a:min(b, a+5*SR)]

    voice = np.concatenate([excerpt(s) for s in ordered])
    if len(voice) < 2*SR:
        return
    usable = [s for s in ordered if 75 <= s.measure.get("pitch", 0) <= 340
              and len(s.measure.get("color", [])) == 6]
    measure = profile([s.measure for s in usable])
    stable = False
    anchors = []
    if measure:
        # One long turn or several parts of one take must not establish a role.
        close = []
        for s in usable:
            pitch, color = difference(measure, s.measure)
            if abs(pitch) <= 1.5 and color <= 3.0:
                close.append(s)
        anchors = [s for s in close if s.clear and s.neutral and rows[s.index]["words"] >= 4
                   and len(excerpt(s)) >= 2*SR]
        if close:
            best = (anchors or close)[0]
            eligible = [best] + [s for s in eligible if s is not best]
    else:
        measure = analyze(voice, sum(rows[s.index]["words"] for s in ordered))
    if not measure or "pitch" not in measure or len(measure.get("color", ())) != 6:
        return
    vector = None
    if enabled and len({rows[s.index]["group"] for s in anchors}) >= 2:
        # Matching register alone does not prove that two takes share an actor.
        first = radio_identity.vector(excerpt(anchors[0]))
        last = next(s for s in reversed(anchors)
                    if rows[s.index]["group"] != rows[anchors[0].index]["group"])
        second = radio_identity.vector(excerpt(last))
        if first is not None and second is not None and first @ second >= radio_identity.PAIR_AGREEMENT:
            vector = radio_identity.unit(first + second)
            stable = vector is not None
    if enabled and vector is None:
        vector = radio_identity.vector(voice)
    return Reading(rows[parts[0].index]["scene"], eligible, measure, vector, stable)


def _similarity(earlier, current):
    if earlier.vector is not None and current.vector is not None:
        return float(earlier.vector @ current.vector)


def _mismatch(similarity, rival):
    return similarity is not None and (
        similarity < radio_identity.MAX_DRIFT
        or (rival >= radio_identity.MIN_RIVAL and rival > similarity + .12))


def _deviation(reference, measure):
    if "pitch" not in measure or len(measure.get("color", ())) != 6:
        return 0.
    pitch, color = difference(reference, measure)
    # A raised question or a vowel change alone is insufficient.
    if (abs(pitch) >= 3.2 and color >= 1.25) or (abs(pitch) >= 1.65 and color >= 3.25):
        return abs(pitch)*.5 + color
    return 0.


def _trial(stereo, dry, rows, sample, reference, prior, rivals, shift_pitch):
    """Only make a small move on an independently bounded, steady, neutral line."""
    row = rows[sample.index]
    a, b = row["start_frame"], row["end_frame"]
    if (not sample.neutral or not sample.clear or row["words"] < 4 or not 2*SR <= b-a <= 15*SR
            or row.get("movement") not in (None, "none", "still") or row.get("voice_intent")
            or row.get("during", "none") != "none" or row.get("handoff") or row.get("response")
            or row.get("correction") or row.get("ensemble") or row.get("smile_reading")):
        return
    w = dry[a:b]
    before = analyze(w, row["words"], contour=True)
    if not before or not before.get("thirds"):
        return
    pitch, color = difference(reference, before)
    if not (1.25 <= color <= 4.5 and abs(pitch) <= 5.5):
        return
    step = float(np.clip(radio_register._step(before, reference), -.7, .7))
    if not step and color < 2.3:
        return
    own = radio_identity.vector(w)
    if own is None:
        return
    similarity = float(own @ prior.vector)
    rival = max((float(own @ v) for v in rivals), default=-1.)
    if _mismatch(similarity, rival):
        # A scene majority may hide a single line read by the wrong actor.
        row["_review_voice"] = True
        return
    if similarity < radio_identity.PAIR_AGREEMENT or similarity-rival < .18:
        return
    result = radio_register.verified_trial(
        w, row["words"], reference, before, step, own, prior.vector, rivals, shift_pitch,
        limit=.9, reference="sahneler arası")
    if result:
        trial, change = result
        change.update(anchor_line=rows[prior.first]["line"], anchor_scene=prior.scene)
        row["correction"] = change
        stereo[a:b] = trial[:, None]
        return row["line"]


def _independent_pair(prior, current, similarity, rows):
    """Two short scenes with one isolated take each can confirm a returning role."""
    if (similarity is None or similarity < radio_identity.PAIR_AGREEMENT
            or prior.stable or current.stable or len(prior.samples) != 1 or len(current.samples) != 1):
        return
    pair = [prior.samples[0], current.samples[0]]
    if any(not s.neutral or not s.clear or rows[s.index]["words"] < 4
           or "pitch" not in s.measure for s in pair):
        return
    if rows[pair[0].index]["group"] == rows[pair[1].index]["group"]:
        return
    pitch, color = difference(prior.measure, current.measure)
    if abs(pitch) <= 1.5 and color <= 3.:
        ref = profile([prior.measure, current.measure])
        if ref:
            return Reading(prior.scene, pair, ref, radio_identity.unit(prior.vector + current.vector), True)


def apply(stereo, dry, rows, lines, script, locked, audit, shift_pitch, *, alerts=()):
    """Return only scene and line numbers, never speaker embeddings or audio."""
    result = dict(compared=0, roles=0, adjusted=[], pairs=[])
    if len(script["scenes"]) < 2:
        return result
    veto = {hit[k] for hit in (*alerts, *audit["findings"]) for k in ("anchor", "line")}
    groups = defaultdict(list)
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        if row["line"] in veto:
            continue
        if sample := _sample(i, rows, line, script, dry):
            # Names alone cannot distinguish two roles with the same display name.
            key = line.get("speaker"), row["name"], row["mode"]
            groups[row["scene"], key].append(sample)

    seen = defaultdict(set)
    for scene, key in groups:
        seen[key].add(scene)
    readings = {}
    scene_vectors = defaultdict(dict)
    for (scene, key), samples in groups.items():
        if len(seen[key]) > 1 or audit["enabled"]:
            reading = _reading(dry, rows, samples, audit["enabled"])
            if reading:
                readings[scene, key] = reading
                if reading.vector is not None:
                    scene_vectors[scene, key[2]][key[0]] = reading.vector

    history, compared = {}, set()
    for (scene, key), current in readings.items():
        prior = history.get(key)
        if prior is None:
            history[key] = current
            continue
        compared.add(key)
        result["compared"] += 1
        prior_neutral = prior.samples[0].neutral
        neutral = current.samples[0].neutral
        similarity = _similarity(prior, current)
        rivals = [v for slot, v in scene_vectors[scene, key[2]].items() if slot != key[0]]
        rival = -1.
        if similarity is not None and rivals:
            rival = max(float(current.vector @ v) for v in rivals)
        mismatch = _mismatch(similarity, rival)

        reference = prior.measure
        series = locked.get(key[1:])
        conflict = False
        if series:
            shift, color = difference(series, reference)
            conflict = abs(shift) > 1.75 or color > 3.
            reference = series
        deviations = [(s, _deviation(reference, s.measure)) for s in current.samples]
        strongest, changed = max(deviations, key=lambda pair: pair[1])
        changed = changed or _deviation(reference, current.measure)
        adjusted = []
        if (changed and not mismatch and not conflict and neutral and prior.stable
                and similarity is not None and similarity >= radio_identity.PAIR_AGREEMENT
                and (not rivals or similarity-rival >= .16)):
            for sample, delta in deviations:
                if delta and (line := _trial(stereo, dry, rows, sample, reference, prior, rivals, shift_pitch)):
                    adjusted.append(line)
        if mismatch:
            # An actor mix-up cannot be fixed by matching the pitch of a different voice.
            for sample in current.samples:
                rows[sample.index]["_review_voice"] = True
        review = next((s for s in current.samples if rows[s.index].get("_review_voice")), None)
        status = ("review" if review else "adjusted" if adjusted else "expression"
                  if not neutral or not prior_neutral else "compare" if changed else "stable")
        target = rows[strongest.index]["line"]
        if review and not mismatch:
            target = rows[review.index]["line"]
        elif adjusted:
            target = adjusted[0]
        result["pairs"].append(dict(anchor=rows[prior.first]["line"], line=target, status=status))
        result["adjusted"].extend(adjusted)
        # Keep the first reliable scene fixed. A temporary expressive reading
        # can be auditioned but never becomes a training sample.
        if neutral and not mismatch:
            if not prior_neutral or (not prior.stable and current.stable):
                history[key] = current
            elif not conflict and similarity is not None and similarity-rival >= .16:
                history[key] = _independent_pair(prior, current, similarity, rows) or prior
    result["roles"] = len(compared)
    return result
