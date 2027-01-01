"""Local, synthetic cast only. Never serialize a speaker vector or infer a real person's identity."""

import hashlib
import os
from collections import defaultdict
from functools import lru_cache
from itertools import combinations, groupby
from pathlib import Path

import numpy as np

from radio_score import SR

MODEL_SHA = "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b"
# These are cosine margins for this encoder, not confidence percentages.
MIN_PAIR = 0.53
PAIR_MEAN = 0.57
MAX_OWN = 0.34
MIN_RIVAL = 0.55
# Keep the first mutually consistent pair independent of later performances.
# These conservative thresholds are for the pinned synthetic-cast encoder.
PAIR_AGREEMENT = 0.54
MAX_DRIFT = 0.34
RECOVERED = 0.47


@lru_cache(maxsize=1)
def encoder():
    path = os.getenv("RADIO_SPEAKER_MODEL")
    if not path:
        return None
    try:
        import sherpa_onnx

        model = Path(path)
        if (
            model.stat().st_size != 26530589
            or hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA
        ):
            raise ValueError("Model doğrulanamadı")
        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(model), num_threads=2
        )
        return sherpa_onnx.SpeakerEmbeddingExtractor(config)
    except (ImportError, OSError, ValueError, RuntimeError, AttributeError):
        print("Ses modeli açılamadı. Perde ve tını denetimi sürüyor.", flush=True)
        return None


def unit(v):
    norm = np.linalg.norm(v)
    if np.isfinite(norm) and norm > 1e-6:
        return v / norm


# Band-limit before the 24 -> 16 kHz conversion. Two phases, with zero relative delay.
_t = np.arange(-30, 31)
_filter = np.sinc(_t / 3) * np.hanning(len(_t))
_filter *= 2 / _filter.sum()


def resample(x):
    y = np.zeros(len(x) * 2, np.float32)
    y[::2] = x
    return np.convolve(y, _filter, mode="same")[::3].astype(np.float32)


def vector(signal):
    model = encoder()
    if model is None or len(signal) < 2 * SR:
        return None
    # Reject silence and long pauses with only a few words.
    n = len(signal) // 480
    rms = np.std(signal[: n * 480].reshape(n, 480), axis=1)
    if (
        np.count_nonzero(rms > max(0.006, rms.max() * 0.04)) < 70
        or not np.isfinite(rms).all()
    ):
        return None
    try:
        stream = model.create_stream()
        stream.accept_waveform(16000, resample(signal))
        stream.input_finished()
        if model.is_ready(stream):
            return unit(np.asarray(model.compute(stream), dtype=np.float32))
    except (ValueError, RuntimeError, OSError):
        print("Repliğin ses kimliği ölçülemedi. Onaylı kayıt korunuyor.", flush=True)
    return None


def protected(line):
    from radio_delivery import disguised, intentional

    return (
        intentional(line.get("direction"))
        or disguised(line.get("direction"))
        or line.get("_identity_protected")
        or bool(line.get("physical_beat"))
        or line.get("_expressive")
        or bool(line.get("smile_reading"))
        or line.get("emotion")
        in ("anger", "fear", "surprise", "sorrow", "urgency", "joy")
        or (line.get("projection") or {}).get("kind") in ("far", "call", "away")
    )


def anchor(samples):
    """Require two distinct agreeing recordings and a strict majority."""
    if len(samples) < 2:
        return None
    matrix = np.stack(samples)
    matching = matrix @ matrix.T >= PAIR_AGREEMENT
    idx = matching.sum(axis=1).argmax()
    if matching[idx].sum() > len(samples) // 2:
        return unit(matrix[matching[idx]].mean(axis=0))


def first_pair(samples):
    """The earliest confirmed reading, not necessarily the first recorded one."""
    for j, other in enumerate(samples):
        for i in range(j):
            if float(samples[i] @ other) >= PAIR_AGREEMENT:
                return i, j


def off_voice(v, pair, consensus):
    # A soft line can differ from one sample. Require disagreement with both
    # readings and with the broader cast reference, if one is available.
    return (v is not None and pair is not None
            and max(float(v @ p) for p in pair) < MAX_DRIFT
            and (consensus is None or float(v @ consensus) < MAX_DRIFT))


def reference(samples, pair):
    """Allow a stable pair to survive a run of very different performances."""
    center = anchor(samples)
    if center is None and pair is not None:
        return unit(pair[0] + pair[1])
    return center


def clash(key, v, refs):
    if key not in refs:
        return None
    own = float(v @ refs[key])
    rivals = [
        (float(v @ ref), k)
        for k, ref in refs.items()
        if k[0] != key[0] and k[1] == key[1]
    ]
    if rivals:
        other, rival = max(rivals)
        if own < MAX_OWN and other >= MIN_RIVAL and other - own >= 0.22:
            return rival


def pair_risks(keys, vectors):
    """A single similar vowel or one uncertain response cannot trigger a retake."""
    hits = []
    for i in range(len(keys) - 2):
        a, b, c = keys[i : i + 3]
        if a != c or a[0] == b[0] or a[1] != "scene" or b[1] != "scene":
            continue
        x, y, z = vectors[i : i + 3]
        if x is None or y is None or z is None:
            continue
        ab, bc = float(x @ y), float(y @ z)
        if min(ab, bc) >= MIN_PAIR and (ab + bc) / 2 >= PAIR_MEAN:
            hits.append(i)
    return hits


def approved_spans(pcm, lines, timing):
    from radio_alignment import turn_frames

    if len(lines) == 1:
        return [(0, len(pcm) // 2)]
    marks = (timing or {}).get(hashlib.sha256(pcm).digest())
    turns = turn_frames({"start": 0, "end": len(pcm) // 2, "word_frames": marks}, lines)
    if all(turns):
        return [(t[0][0], t[-1][1]) for t in turns]


class CastCheck:
    """A per-production reference bank, rebuilt on resume from approved takes."""

    def __init__(self):
        self.samples = defaultdict(dict)
        self.fixed = {}
        self.cache = {}

    def extract(self, pcm):
        digest = hashlib.sha256(pcm).digest()
        if digest not in self.cache:
            if len(self.cache) >= 192:
                self.cache.pop(next(iter(self.cache)))
            self.cache[digest] = vector(
                np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
            )
        return self.cache[digest]

    def learn(self, key, pcm):
        bank = self.samples[key]
        digest = hashlib.sha256(pcm).digest()
        if len(bank) >= 9 or digest in bank:
            return
        v = self.extract(pcm)
        if v is None or off_voice(v, self.fixed.get(key), reference(list(bank.values()), self.fixed.get(key))):
            return
        bank[digest] = v
        if key not in self.fixed:
            samples = list(bank.values())
            match = first_pair(samples)
            if match:
                self.fixed[key] = tuple(samples[i] for i in match)

    def evaluate(self, pcm, lines, timing):
        from radio_voice import role

        keys = [role(line) for line in lines]
        # Exact word alignment belongs to one specific take. Never transfer
        # timestamps from the original to the replacement.
        spans = approved_spans(pcm, lines, timing)
        if not spans:
            return None
        pieces = [pcm[2 * a : 2 * b] for a, b in spans]
        vectors = [
            self.extract(piece)
            if len(line["text"].split()) >= 4 and not protected(line)
            else None
            for piece, line in zip(pieces, lines)
        ]
        refs = {
            k: ref
            for k, bank in self.samples.items()
            if (ref := reference(list(bank.values()), self.fixed.get(k))) is not None
        }
        return Evidence(keys, vectors, refs, self.fixed)


class Evidence:
    def __init__(self, keys, vectors, refs, fixed=None):
        self.keys, self.vectors, self.refs = keys, vectors, refs
        self.fixed = dict(fixed or {})
        self.departures = {
            i for i, (key, v) in enumerate(zip(keys, vectors))
            if off_voice(v, self.fixed.get(key), refs.get(key))
        }
        self.clashes = {
            i: k
            for i, (key, v) in enumerate(zip(keys, vectors))
            if v is not None and (k := clash(key, v, refs))
        }
        self.pairs = pair_risks(keys, vectors)
        self.suspect = {keys[i] for i in self.clashes.keys() | self.departures}
        for i in self.pairs:
            self.suspect.update(keys[i : i + 2])

    def accepts(self, other):
        if other is None:
            return not self.suspect
        if other.keys != self.keys or other.suspect:
            return False
        for i, (key, prev, new) in enumerate(
            zip(self.keys, self.vectors, other.vectors)
        ):
            if prev is None:
                continue
            if new is None:
                return False
            if key in self.fixed:
                pair = self.fixed[key]
                target = unit(pair[0] + pair[1])
                delta = float((new - prev) @ target)
                if delta < (0.14 if i in self.departures else -0.08):
                    return False
                if i in self.departures and (new @ target < RECOVERED
                                             or min(new @ p for p in pair) < MAX_DRIFT):
                    return False
            if key in self.refs:
                delta = float((new - prev) @ self.refs[key])
                if delta < (0.14 if i in self.clashes else -0.08):
                    return False
                if i in self.clashes and (
                    new @ self.refs[key] < 0.46
                    or new @ self.refs[key] < new @ self.refs[self.clashes[i]] + 0.08
                ):
                    return False

        def proximity(vectors, index):
            a, b, c = vectors[index : index + 3]
            return float(b @ (a + c)) / 2

        for i in self.pairs:
            if proximity(other.vectors, i) > proximity(self.vectors, i) - 0.09:
                return False
        return True


def speech_bands(x, minimum=4 * SR):
    """Relative presence and treble energy, excluding pauses and isolated breaths."""
    if len(x) < minimum or not np.isfinite(x).all():
        return None
    frames = x[: len(x) // 960 * 960].reshape(-1, 960)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    voiced = frames[rms > max(0.005, np.quantile(rms, 0.84) * 0.23)]
    if len(voiced) < min(75, len(frames) // 2):
        return None
    power = (abs(np.fft.rfft(voiced * np.hanning(960))) ** 2).sum(0)
    low = power[4:80].sum()
    if low < 1e-6:
        return None
    return np.array([power[80:160].sum(), power[160:320].sum()]) / low


def brightness(x):
    """Relative 2–8 kHz energy. Never a retake trigger."""
    bands = speech_bands(x)
    return None if bands is None else float(10 * np.log10(bands.sum() + 1e-12))


def short_dialogue(signal, rows, lines):
    """Compare pooled turns only within a confirmed short dialogue. No profile or retake."""
    from radio_joint import separated

    comparisons = []
    for _, it in groupby(enumerate(rows), key=lambda item: item[1]["group"]):
        actors = defaultdict(list)
        group = list(it)
        if not 2 <= len(group) <= 6 or len({r["scene"] for _, r in group}) != 1:
            continue
        for i, row in group:
            if (row["mode"] != "scene" or row.get("_overlap") or row.get("_projected")
                    or row.get("voice_intent") or protected(lines[i])
                    or row.get("reply_alignment") == "uncertain"
                    or not (row.get("_word_frames") or separated(rows, i))):
                continue
            actors[row["name"]].append(row)
        if sum(len(turns) >= 2 for turns in actors.values()) < 2:
            continue
        samples = []
        for turns in actors.values():
            if len(turns) < 2 or sum(t["words"] for t in turns) < 5:
                continue
            clips = []
            for t in turns:
                a, b = t["start_frame"], t["end_frame"]
                marks = t.get("_word_frames")
                if marks:
                    a, b = a + marks[0][0], min(b, a + marks[-1][1])
                clips.append(signal[a:b])
            v = vector(np.concatenate(clips))
            if v is not None:
                samples.append((turns[0]["line"], v))
        for (a, left), (b, right) in combinations(samples, 2):
            comparisons.append(dict(anchor=a, line=b, review=float(left @ right) >= PAIR_MEAN))
    return comparisons


def audit(signal, rows, lines):
    """Screen dry takes before mixing. Estimated timing can only suggest a listening comparison."""
    from radio_delivery import disguised

    use_model = encoder() is not None
    hits, vectors, keys, levels = [], [], [], []
    banks = defaultdict(list)
    roles = {}
    previous = {}
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        key = row["name"], row["mode"]
        keys.append(key)
        a, b = row["start_frame"], row["end_frame"]
        marks = row.get("_word_frames")
        if marks:
            a, b = a + marks[0][0], a + marks[-1][1]
        x = signal[a:b]
        safe = (
            not row.get("_overlap") and row["words"] >= 4 and not row.get("_projected")
        )
        masked = disguised(line.get("direction"))
        neutral = safe and not protected(line) and not row.get("voice_intent")
        levels.append(brightness(x) if neutral else None)
        v = vector(x) if use_model and safe and (neutral or masked) else None
        vectors.append(v if neutral else None)
        if neutral and v is not None and row["boundary"] != "tahmini":
            banks[key].append((i, v))
        if masked and v is not None:
            if key in roles:
                j, prev = roles[key]
                p = (row.get("measure") or {}).get("pitch")
                q = (rows[j].get("measure") or {}).get("pitch")
                if (
                    row["scene"] == rows[j]["scene"]
                    and p
                    and q
                    and abs(12 * np.log2(p / q)) >= 4
                    and v @ prev < 0.45
                ):
                    hits.append(("mask", j, i))
            roles[key] = (i, v)
        elif not masked:
            roles.pop(key, None)
        # Follow this voice through a brief answer, never through a scene change.
        j = previous.get(key)
        if (
            j is not None
            and i - j <= (3 if key[1] == "scene" else 1)
            and row["scene"] == rows[j]["scene"]
            and row.get("space") == rows[j].get("space")
            and levels[j] is not None
            and levels[i] is not None
            and abs(levels[i] - levels[j]) >= 6
        ):
            hits.append(("color", j, i))
        previous[key] = i

    refs, fixed = {}, {}
    for key, group in banks.items():
        samples = [v for _, v in group]
        match = first_pair(samples[:9])
        pair = None
        if match:
            fixed[key] = tuple(group[j] for j in match)
            pair = [samples[j] for j in match]
        center = reference(samples, pair)
        if center is not None:
            refs[key] = center
    for i, (key, v) in enumerate(zip(keys, vectors)):
        if v is not None and clash(key, v, refs):
            _, j = max((float(vec @ refs[key]), j) for j, vec in banks[key])
            hits.append(("role", j, i))
        elif key in fixed and i > fixed[key][1][0]:
            pair = [vec for _, vec in fixed[key]]
            if off_voice(v, pair, refs.get(key)):
                hits.append(("drift", fixed[key][0][0], i))
    for i in pair_risks(keys, vectors):
        if rows[i]["group"] == rows[i + 2]["group"] and not any(
            t[0] == "pair" and rows[t[1]]["group"] == rows[i]["group"] for t in hits
        ):
            hits.append(("pair", i, i + 1))
    findings = [
        {
            "kind": kind,
            "anchor": a + 1,
            "line": b + 1,
            "estimated": any(
                rows[t]["boundary"] == "tahmini" and not rows[t].get("_word_frames")
                for t in (a, b)
            ),
        }
        for kind, a, b in hits
    ]
    return {
        "enabled": use_model,
        "measured": sum(v is not None for v in vectors),
        "references": len(refs),
        "findings": findings,
    }
