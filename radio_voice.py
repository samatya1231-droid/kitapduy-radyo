"""Per-series acoustic references, independent of episode slot letters and API keys."""

from collections import defaultdict
import hashlib
import json

import numpy as np

from radio_listen import analyze, split_turns
from radio_score import SR


def profile(samples):
    """Use a consistent majority. Two contradictory readings cannot lock a role."""
    if len(samples) < 2:
        return None
    # A high first take, an octave error, or a strong change of microphone
    # should not establish the baseline used to reject the following takes.
    def agrees(a, b):
        p, c = difference(a, b)
        return abs(p) <= 5 and c < 5 and not drift(a, b)

    pitches = np.array([m["pitch"] for m in samples])
    colors = np.array([m["color"] for m in samples])
    center = {"pitch": float(np.median(pitches)), "color": np.median(colors, axis=0)}
    def rank(m):
        p, c = difference(center, m)
        return abs(p)*.5 + c

    representative = min(samples, key=rank)
    keep = [m for m in samples if agrees(representative, m)]
    if len(keep) <= len(samples)//2:
        return None
    samples = keep
    return {"pitch": round(float(np.median([m["pitch"] for m in samples])), 1),
            "color": np.median([m["color"] for m in samples], axis=0).round(2).tolist(),
            "samples": len(samples)}


def difference(ref, measured):
    semitones = 12 * float(np.log2(measured["pitch"] / ref["pitch"]))
    color = float(np.mean(np.abs(np.subtract(measured["color"], ref["color"]))))
    return semitones, color


def drift(ref, measured):
    # Pitch alone changes with emotion. Only act when both measurements disagree.
    pitch, color = difference(ref, measured)
    return (abs(pitch) >= 2.8 and color >= 3.0) or (abs(pitch) >= 1.65 and color >= 4.7)


def role(line):
    return line.get("character") or line["speaker"], (
        "narration" if line["speaker"] == "N" else line.get("perspective") or "scene")


def emotional_take(line):
    return (line.get("_expressive") or bool(line.get("smile_reading")) or line.get("_response") or line.get("_handoff")
            or line.get("emotion") in ("anger", "fear", "surprise", "sorrow", "urgency", "joy"))


def valid(ref):
    try:
        return (isinstance(ref["samples"], int) and ref["samples"] >= 2
                and 65 <= ref["pitch"] <= 350 and len(ref["color"]) == 6
                and all(-95 <= v <= 95 for v in ref["color"]))
    except (TypeError, KeyError):
        return False


def read_profiles(script, data):
    recording = script.get("recording", {})
    if not data or not recording or data.get("model") != recording["model"]:
        return {}
    refs = {}
    for scene in script["scenes"]:
        for line in scene["lines"]:
            name, mode = role(line)
            voice = recording["voices"][line["speaker"]]
            entry = data.get("voices", {}).get(voice, {})
            ref = entry.get(mode)
            if entry.get("name") == name and valid(ref):
                refs[name, mode] = ref
    return refs


def measurements(pcm, lines, timing=None):
    from radio_identity import approved_spans
    signal = np.frombuffer(pcm, "<i2").astype(float) / 32768
    if len(signal) < SR * 1.35:
        return []
    spans = split_turns(signal, {"start": 0, "end": len(signal),
                                 "bounds": approved_spans(pcm, lines, timing) or []}, lines)
    found = []
    for line, (a, b, _) in zip(lines, spans):
        count = len(line["text"].split())
        if count < 3 or b - a < 1.35 * SR:
            continue
        m = analyze(signal[a:b], count)
        if m and "pitch" in m and m["level"] > -39 and m["silence_s"] <= 1.9:
            found.append((role(line), m))
    return found


class VoiceCoach:
    def __init__(self, script, state):
        import radio_identity
        self.cast_check = radio_identity.CastCheck() if radio_identity.encoder() is not None else None
        self.state = state
        self.refs = read_profiles(script, script.get("voice_profiles"))
        self.samples = defaultdict(list)
        self.learned = set()
        import radio_prosody
        self.rates = defaultdict(dict) if script.get("prosody_style") == radio_prosody.STYLE else None
        self.recording = script["recording"]
        self.labels = {role(line)[0]: self.recording["voices"][line["speaker"]]
                       for scene in script["scenes"] for line in scene["lines"]}

    def reference(self, key):
        return self.refs.get(key) or profile(self.samples[key])

    def learn(self, pcm, lines, *, marks=None):
        from radio_identity import PAIR_AGREEMENT, protected, approved_spans
        # An aligned exchange may confirm a solo sample, never establish a
        # voice by itself. Do not persist a joint cut in the series profile.
        if len(lines) > 1 and self.cast_check and marks:
            timing = {hashlib.sha256(pcm).digest(): marks}
            spans = approved_spans(pcm, lines, timing)
            for line, (a, b) in zip(lines, spans or ()):
                key = role(line)
                if (len(line["text"].split()) < 4 or emotional_take(line) or protected(line)
                        or not self.cast_check.samples.get(key) or key in self.cast_check.fixed):
                    continue
                part = pcm[2*a:2*b]
                v = self.cast_check.extract(part)
                if v is not None and any(float(v @ p) >= PAIR_AGREEMENT
                                         for p in self.cast_check.samples[key].values()):
                    self.cast_check.learn(key, part)
            return
        if len(lines) != 1 or emotional_take(lines[0]) or protected(lines[0]):
            return
        receipt = role(lines[0]), hashlib.sha256(pcm).digest()
        if receipt in self.learned:
            return
        for key, m in measurements(pcm, lines):
            ref = self.reference(key)
            if ref and drift(ref, m):
                continue
            if self.cast_check and len(lines[0]["text"].split()) >= 4:
                # A rejected speaker must not teach pitch, colour or tempo either.
                if key in self.cast_check.fixed:
                    evidence = self.cast_check.evaluate(pcm, lines, None)
                    if evidence and key in evidence.suspect:
                        continue
                self.cast_check.learn(key, pcm)
            self.learned.add(receipt)
            if self.rates is not None and key[1] == "scene" and "typical_rate" not in self.refs.get(key, {}):
                self._learn_rate(key, lines[0], pcm)
            if key in self.refs:
                continue
            if len(self.samples[key]) >= 9:
                if ref:
                    continue
                self.samples[key].pop(0)
            self.samples[key].append(m)

    def _learn_rate(self, key, line, pcm):
        """Only isolated, ordinary lines count. Replaying a checkpoint is not new evidence."""
        from radio_prosody import ordinary
        from radio_speech_check import VOWELS, rehearsal_rate, words
        from radio_turns import FAST
        from radio_reaction import plain

        samples = self.rates[key]
        text = words(line["text"])
        if (len(samples) >= 9 or text in samples or not ordinary(line) or len(text.split()) < 5
                or sum(ch in VOWELS for ch in text) < 12 or FAST.search(plain(line.get("direction")))
                or any(ch.isdigit() for ch in line["text"])):
            return
        rate = rehearsal_rate(pcm, line["text"])
        if rate is not None and 2 <= rate <= 8.5:
            samples[text] = rate

    def restore(self, path, lines):
        pcm = path.read_bytes()
        spans = path.with_suffix(".spans")
        if len(lines) == 1 or not spans.is_file():
            marks = None
            if len(lines) > 1 and self.cast_check:
                from radio_wordmarks import read
                marks = read(path, pcm, " ".join(t["text"] for t in lines), 0, len(pcm)//2)
            self.learn(pcm, lines, marks=marks)
            return
        try:
            data = json.loads(spans.read_text(encoding="utf8"))
        except (ValueError, OSError, RecursionError):
            return
        if not isinstance(data, dict) or data.get("sha256") != hashlib.sha256(pcm).hexdigest():
            return
        frames = data.get("frames")
        if not isinstance(frames, list) or len(frames) != len(lines):
            return
        last = 0
        for span in frames:
            if (not isinstance(span, list) or len(span) != 2 or not all(type(i) is int for i in span)
                    or not last <= span[0] < span[1] <= len(pcm)//2):
                return
            last = span[1]
        for line, (a, b) in zip(lines, frames):
            self.learn(pcm[2*a:2*b], [line])

    def compare(self, pcm, lines, timing=None):
        scores = defaultdict(list)
        for key, m in measurements(pcm, lines, timing):
            ref = self.reference(key)
            if ref:
                p, c = difference(ref, m)
                scores[key].append((p, c, drift(ref, m)))
        return scores

    def select(self, slot, pcm, lines, record_verified, *, timing=None):
        """Only retry a verified take once. On a joint take require corroboration."""
        from radio_delivery import disguised, intentional

        scores = self.compare(pcm, lines, timing)
        suspect = set()
        for key, values in scores.items():
            actor = [t for t in lines if role(t) == key]
            if any(intentional(t.get("direction")) or disguised(t.get("direction"))
                   or t.get("_identity_protected") for t in actor):
                continue
            # A single emotional question can rise naturally. Two turns drifting
            # in both register and colour on the same side merit a comparison.
            repeated = abs(sum(np.sign(p) for p, c, off in values
                               if off and abs(p) >= 4.5 and c >= 3.)) >= 2
            if (not repeated and any(emotional_take(t) for t in actor)
                    and all(c < 4.7 for _, c, _ in values)):
                continue
            signed = [np.sign(p) for p, _, off in values if off]
            if abs(sum(signed)) >= (1 if len(lines) == 1 else 2):
                suspect.add(key)
        acoustic = suspect.copy()
        evidence = self.cast_check.evaluate(pcm, lines, timing) if self.cast_check else None
        if evidence:
            suspect.update(evidence.suspect)
        if not suspect:
            return pcm
        # This recording session includes resumptions after quota or service errors.
        marker = self.state / (slot + ".voice-retry")
        if marker.exists() or len(list(self.state.glob("*.voice-retry"))) >= 2:
            print(f"{slot} tını kontrolü için dinleme öneriliyor. Ek deneme sınırı korundu.")
            return pcm
        marker.touch()
        if evidence and evidence.departures:
            reason = "ses ilk iki uyumlu okumadan uzaklaştı"
        elif evidence and evidence.suspect:
            reason = "sesler birbirine yaklaştı"
        else:
            reason = "perde ve tını birlikte değişti"
        print(f"{slot} {reason}. Aynı oyuncularla tek ek deneme.", flush=True)
        try:
            candidate = record_verified(suspect)
        except RuntimeError:
            print(f"{slot} ek deneme doğrulanamadı. Onaylı ilk kayıt korunuyor.", flush=True)
            return pcm
        if evidence and not evidence.accepts(self.cast_check.evaluate(candidate, lines, timing)):
            print(f"{slot} rol ayrımı iyileşmedi. Onaylı ilk kayıt korunuyor.", flush=True)
            return pcm
        new = self.compare(candidate, lines, timing)

        def cost(data):
            return float(np.mean([abs(p) * .5 + c for p, c, _ in data]))

        for key, previous in scores.items():
            if len(new[key]) < len(previous) or any(bad for _, _, bad in new[key]):
                return pcm
            if cost(new[key]) > cost(previous) + (-.55 if key in acoustic else .5):
                return pcm
        print(f"{slot} karaktere daha yakın olan doğrulanmış kayıt seçildi.", flush=True)
        return candidate

    def persist(self, store):
        from radio_prosody import steady_rate

        additions = {key: ref for key, v in self.samples.items() if (ref := profile(v))}
        # A resumed episode may have finished its rehearsal on a different runner.
        additions.update(self.refs)
        if not additions:
            return
        for _ in range(3):
            roster, version = store.load()
            if not roster or roster["model"] != self.recording["model"]:
                return
            data = roster.setdefault("voice_profiles", {"model": roster["model"], "voices": {}})
            if data["model"] != roster["model"]:
                return
            changed = False
            for (name, mode), ref in additions.items():
                voice = self.labels[name]
                cast = {a["voice"]: a["name"] for a in roster["actors"]}
                if voice != roster["narrator"] and cast.get(voice) != name:
                    continue
                entry = data["voices"].setdefault(voice, {"name": name})
                if entry["name"] == name and mode not in entry:
                    entry[mode] = dict(ref)
                    changed = True
                if (self.rates is not None and entry["name"] == name and valid(entry.get(mode))
                        and "typical_rate" not in entry[mode]):
                    rate = steady_rate(list(self.rates[name, mode].values()))
                    if rate is not None:
                        entry[mode]["typical_rate"] = rate
                        changed = True
            if not changed or store.commit(roster, version):
                return
        print("Ses profilleri bu çalıştırmada kadroya yazılamadı.", flush=True)
