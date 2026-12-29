"""Try one bounded, reversible edit pass on the lossless studio mix."""
from copy import copy
from dataclasses import dataclass
import math
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from radio_final import HOP, MS, _bands, _conflicts


@dataclass
class Edit:
    hit: dict
    start: int
    delta: np.ndarray
    cut_db: float

    @property
    def stop(self):
        return self.start + len(self.delta)

    def summary(self):
        return dict(kind=self.hit["kind"], line=self.hit["line"], at_ms=self.hit["at_ms"],
                    start_ms=self.start//MS, end_ms=self.stop//MS, cut_db=self.cut_db)


def _lower(source, db):
    # Both ears follow one gain curve. At the edges the correction and
    # its slope go to zero. All edit windows include the two ramps.
    change = np.full(len(source), 10**(-db/20) - 1, dtype=np.float32)
    for view, size in ((change, 40*MS), (change[::-1], 100*MS)):
        view[:size] *= .5-.5*np.cos(np.linspace(0., np.pi, size))
    return source * change[:, None]


def _mask(hit, trial, offset):
    saved = trial.excerpts.get((hit["line"], hit["at_ms"]-offset))
    if saved is None:
        return
    a, b, source = saved
    # A delta from the isolated bus leaves the voice, room and score intact.
    for cut in (1.5, 3., 4.5):
        delta = _lower(source, cut)
        measured = _bands(source + delta)
        if not any(_conflicts(trial.voice[a:b], measured)):
            return Edit(hit, offset*MS+a*HOP, delta, cut), (a, b, measured)


def _jump(hit, mix, rows, offset, dry):
    first, last = hit["start_ms"], hit["end_ms"]
    if last-first > 900:
        return
    a, b = (first-40)*MS, (last+100)*MS
    # Leave actor emphasis, reported dialogue, title and outro alone.
    # The guard also covers quiet breaths and imperfectly split joint takes.
    left, right = a-(offset+100)*MS, b-(offset-100)*MS
    if left < 0 or right > len(dry) or np.max(np.abs(dry[left:right])) > .003:
        return
    if any(r["start_frame"] < right and r["end_frame"] > left for r in rows):
        return
    cut = round(min(3., max(1.5, hit["rise_db"]-8.5)), 1)
    return Edit(hit, a, _lower(mix[a:b], cut), cut)


def _plan(check, findings, mix, rows, offset, dry):
    edits = []
    trial = copy(check)
    if check.fx is not None:
        trial.fx = check.fx.copy()
    for hit in findings:
        if hit["kind"] == "mask":
            result = _mask(hit, trial, offset)
            if not result:
                continue
            edit, (a, b, measured) = result
        elif hit["kind"] == "jump":
            edit = _jump(hit, mix, rows, offset, dry)
            if edit is None:
                continue
        elif hit["kind"] == "end_competition" and hit["line"] in trial.music_tails:
            # Only the isolated score changes. The first MP3 is kept unless
            # the same ending passes with no new warnings after encoding.
            a, source = trial.music_tails[hit["line"]]
            edit = Edit(hit, offset*MS+a, _lower(source, 6.), 6.)
        else:
            continue
        if any(e.start < edit.stop and e.stop > edit.start for e in edits):
            continue
        if hit["kind"] == "mask":
            trial.fx[a:b] = measured
        edits.append(edit)
    return trial, edits


def _verified_audio(edit, pcm, before, after):
    if edit.hit["kind"] == "jump":
        mid = edit.hit["at_ms"]*MS - edit.start
        focus = slice(mid-50*MS, mid+50*MS)
        return np.mean(after[focus]**2) <= np.mean(before[focus]**2)*10**(-1/10)

    # The isolated bus test alone is insufficient: check that the delivered
    # change follows the intended effect reduction, even after MP3 encoding.
    def dot(a, b):
        return np.sum(a*b, dtype=np.float64)

    gain = dot(pcm, before) / max(dot(pcm, pcm), 1.e-12)
    intended = gain*edit.delta
    change = after - before
    power = dot(intended, intended)
    if gain <= 0 or power <= 1.e-10:
        return False
    response = dot(change, intended) / power
    return .5 <= response <= 1.5


def _passes(original, candidate, expected, actual, edits):
    if (not all(math.isfinite(candidate[k]) for k in ("LUFS", "dBTP"))
            or abs(candidate["LUFS"]-original["LUFS"]) > .3
            or candidate["dBTP"] > min(-1., original["dBTP"]+.2)):
        return False
    # No new findings, displaced peaks or lost listening notes. All
    # targeted warnings must have cleared on the same programme clock.
    targets = [edit.hit for edit in edits]
    return actual == [h for h in expected if h not in targets]


def master(path, mix, check, rows, offset, dry, export, decode):
    """Keep the first MP3 until the replacement passes the full listening check."""
    original = export(path, mix)
    decoded = decode(path)
    # finish consumes temporary role measurements. Reuse them for the
    # second scan, never serialize them with the editor's timeline.
    trial_rows = [dict(row) for row in rows]
    baseline = check.finish(decoded, rows, offset, dry)
    baseline.update(adjustments=[], repair_status="unchanged")
    findings = baseline["findings"]
    if (dry is None or len(decoded) != len(mix)
            or not any(h["kind"] in ("jump", "mask", "end_competition") for h in findings)):
        return original, baseline
    trial, edits = _plan(check, findings, mix, rows, offset, dry)
    if not edits:
        return original, baseline
    before = [decoded[e.start:e.stop].copy() for e in edits]
    length = len(decoded)
    del decoded
    baseline["repair_status"] = "retained"
    # Work on short sections only, with no second full-length PCM copy.
    backups = [(e.start, mix[e.start:e.stop].copy()) for e in edits]
    try:
        for e in edits:
            mix[e.start:e.stop] += e.delta
        with TemporaryDirectory(dir=path.parent) as temp:
            target = Path(temp)/"candidate.mp3"
            candidate = export(target, mix)
            decoded = decode(target)
            if len(decoded) != length:
                return original, baseline
            result = trial.finish(decoded, trial_rows, offset, dry)
            if not _passes(original, candidate, findings, result["findings"], edits):
                return original, baseline
            heard = {e["line"] for e in result.get("endings", ()) if e["status"] == "present"}
            if any(e.hit["kind"] == "end_competition" and e.hit["line"] not in heard for e in edits):
                return original, baseline
            for edit, (_, raw), first in zip(edits, backups, before, strict=True):
                if not _verified_audio(edit, raw, first, decoded[edit.start:edit.stop]):
                    return original, baseline
            result.update(adjustments=[edit.summary() for edit in edits], repair_status="verified")
            target.replace(path)
            return candidate, result
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Düzeltme doğrulanamadı ({type(exc).__name__}). İlk miks korundu.")
        return original, baseline
    finally:
        for a, samples in backups:
            mix[a:a+len(samples)] = samples
