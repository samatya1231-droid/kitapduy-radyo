"""Play short, through-composed acoustic cues from the scene and story, leaving space for acting."""
import re
from itertools import groupby
from pathlib import Path

import numpy as np
import radio_listener

from radio_actions import words
from radio_score import MUSIC_DIR, SR, STEM_NAMES, _decode_stem_file, apply_space_to_sfx

SCORE = Path(__file__).resolve().parent / "audio" / "score"
MOODS = (
    ("street", r"\b(?:faytonda|arabada yerimi aldim|arabaya bindik|atli arabayla)\b"),
    ("inquiry", r"\b(?:ucurumun kenarinda|silahina bile davranmadi|bogazima sarildi|birlikte sendeledik|pesimize dustuler)\b"),
    ("deduction", r"\b(?:ayak izi yoktu|ayak izlerini|geriye donen tek|bir iz bile yoktu)\b"),
    ("empty_chair", r"\b(?:eski koltuguma oturdum|bir eksigim vardi|bir yan[iı]m eksikti)\b"),
    ("empty_chair", r"\b(?:aradan .*yil gecti|hasret|ozlem|hatirladim|yalniz kalmistim|yasini tutuyordum)\b"),
    ("street", r"\b(?:kaldirimda|sokaga ciktim|caddeye ciktik|pesine dustum|izini surdum)\b"),
    ("inquiry", r"\b(?:sorusturma|sorguya|ifadeleri|bulmacayi|ayni noktaya|silah yoktu)\b"),
    ("trace", r"\b(?:banknot|ipucu|delil|kanit|izleri|supheli|gizemi|gizemli|o penceredeydi)\b"),
    ("memory", r"\b(?:dostumun|eski gunlerdeki|gecmisi|anilarim|hatirliyorum)\b"),
)
BY_MODE = {"drone": "trace", "theme": "memory", "tension": "trace", "pulse": "inquiry"}
BY_CUE = {"theme_enter": "memory", "sting_reveal": "reveal", "sting_bridge": "reveal"}


def mark(rows, lines):
    # An explicitly installed stem takes precedence over the bundled score.
    if any((MUSIC_DIR / "polisiye" / (name + ext)).exists() for name in STEM_NAMES for ext in (".wav", ".flac")):
        return
    if not all((SCORE / (name + ".flac")).is_file() for name in {m for m, _ in MOODS} | {"reveal"}):
        return
    for row, line in zip(rows, lines, strict=True):
        text = words(line["text"])
        row["_mood"] = next((mood for mood, pattern in MOODS if re.search(pattern, text)), None)


def has_direction(rows):
    # One isolated keyword should not change the musical treatment of a whole episode.
    hits = [r for r in rows if r.get("_mood")]
    return (len(hits) >= 2 or any(r.get("music_mode") for r in hits)
            or any("_mood" in r and r.get("_turns") and r.get("music_mode") for r in rows))


def arrange(bus, rows, lead, events):
    """One voice-led music track. A cut holds to the next scene or explicit entrance."""
    end = len(bus) / SR
    previous = None
    last_end = -10.0
    scenes = [list(group) for _, group in groupby(rows, lambda r: r["scene"])]
    for i, scene in enumerate(scenes):
        mode = scene[0].get("music_mode")
        enabled = mode != "none"
        limit = end if i + 1 == len(scenes) else lead + scenes[i + 1][0]["start_ms"] / 1000 - .25
        pending = []
        closing_rest = None
        for index, row in enumerate(scene):
            start = lead + row["start_ms"] / 1000
            cue = row.get("music_cue", "none")
            if cue == "cut_to_silence":
                pending.append((start, row, None))
                enabled = False
                continue
            if cue in BY_CUE:
                if cue == "theme_enter":
                    enabled = True
                if cue == "sting_reveal" and row.get("mode") == "narration":
                    # Let the listener discover the character before the orchestra does.
                    start += max(0, (row["end_ms"]-row["start_ms"])/1000 - 1.18)
                at = max(0, start - .17)
                if row is rows[-1]:
                    delayed = radio_listener.bridge_start(row, lead, limit, at)
                    if delayed > at:
                        # End the preceding phrase at its original boundary.
                        # Delaying only the bridge would fill the rest with music.
                        closing_rest = at
                        at = delayed
                pending.append((at, row, BY_CUE[cue]))
                continue
            if not enabled:
                continue
            mood = row.get("_mood")
            if index == 0 and not mood:
                mood = BY_MODE.get(mode, "memory" if not i else "trace")
            if mood:
                # Open a little space for a paper/pen gesture before the first pizzicato.
                delay = min(4.9, (row["end_ms"] - row["start_ms"]) / 2000) if mood == "inquiry" and row.get("_actions") else 0
                pending.append((start + delay, row, mood))
        for j, (at, row, mood) in enumerate(pending):
            cue = row.get("music_cue", "none")
            if mood is None:
                events.append({"line": row["line"], "when": "music", "cue": cue,
                               "start_ms": round(at * 1000), "end_ms": round(at * 1000)})
                continue
            if cue == "none" and row is not scene[0] and (at < last_end + 1 or (previous == mood and at < last_end + 14)):
                continue
            stop = next((t for t, r, _ in pending[j + 1:] if r.get("music_cue", "none") != "none"), limit)
            stop = min(stop, limit)
            if closing_rest is not None and at < closing_rest:
                stop = min(stop, closing_rest)
            if mood == "reveal":
                stop = min(stop, at + (4.5 if cue == "sting_bridge" else 6.8))
            elif j + 1 < len(pending) and pending[j + 1][0] - at > 15:
                stop = min(stop, pending[j + 1][0] - 1.2)
            if stop - at < .22:
                continue
            source = _decode_stem_file(SCORE / (mood + ".flac"))
            start = round(at * SR)
            count = min(len(source), round(stop * SR) - start, len(bus) - start)
            sound = apply_space_to_sfx(source[:count, 0], "wood_room", -.055)[:count]
            fade = min(round(1.32 * SR), count // 3)
            sound[-fade:] *= np.cos(np.linspace(0, np.pi / 2, fade))[:, None] ** 2
            intensity = {"danger": 1.06, "intimate": .91, "inquiry": .97, "street": .88}
            bus[start:start + count] += sound * (.98 if mood == "inquiry" else 1.10) * intensity.get(row.get("_tone"), 1.)
            last_end = (start + count) / SR
            previous = mood
            events.append({"line": row["line"], "when": "music", "piece": mood,
                           "music": ("bridge" if i else "intro") if row is scene[0] else "underscore",
                           "cue": mood if cue == "none" else cue, "start_ms": round(at * 1000),
                           "end_ms": round(last_end * 1000)})
        react(bus, scene, lead, limit, events)


def dip(bus, start, end, depth, attack=.23, release=.51):
    """Hold a gain reduction around a dramatic beat, leaving both edges smooth."""
    first, last = max(0, round(start * SR)), min(len(bus), round(end * SR))
    if last <= first:
        return
    a = max(0, first-round(attack*SR))
    b = min(len(bus), last+round(release*SR))
    bus[a:first] *= np.linspace(1, depth, first-a, dtype=np.float32)[:, None]
    bus[first:last] *= depth
    bus[last:b] *= np.linspace(depth, 1, b-last, dtype=np.float32)[:, None]


def react(bus, scene, lead, limit, events):
    """React inside a sentence, never restart an explicit cut or mask a spoken reveal."""
    enabled = scene[0].get("music_mode") != "none"
    last_insert = -20
    for i, row in enumerate(scene):
        cue = row.get("music_cue", "none")
        if cue == "cut_to_silence":
            enabled = False
        elif cue == "theme_enter":
            enabled = True
        if not enabled or cue != "none":
            continue
        start = lead + row["start_ms"]/1000
        end = min(lead + row["end_ms"]/1000, limit)
        next_cue = next((lead+r["start_ms"]/1000-(0 if r["music_cue"] == "cut_to_silence" else .17)
                         for r in scene[i+1:]
                         if r.get("music_cue", "none") != "none"), limit)
        for beat in row.get("_turns", ()):
            at = min(limit, lead + beat["at"]/SR)
            choice, kind = beat["choice"], beat["kind"]
            if kind == "doubt" and choice == "question":
                # The question closes an unresolved phrase. Leave the actual words clear.
                entrance = max(start, at-7.25)
                stop = min(at-.17, next_cue)
                piece = "question"
            else:
                piece = choice if choice in ("deduction", "returning") else None
                entrance = max(start, at-.07)
                stop = min(next_cue, end+.44)
            if piece and stop-entrance > 2.15 and entrance-last_insert > 5:
                source = _decode_stem_file(SCORE / (piece+".flac"))
                left = round(entrance*SR)
                n = min(len(source), round(stop*SR)-left, len(bus)-left)
                right = (left+n)/SR
                accent = apply_space_to_sfx(source[:n, 0], "wood_room", .06)[:n]
                f = min(round(.66*SR), n//3)
                accent[-f:] *= np.cos(np.linspace(0, np.pi/2, f))[:, None]**2
                dip(bus, entrance, right, .06, .42, .62)
                bus[left:left+n] += accent * (.82 if choice in ("soften", "pause") else 1.06)
                last_insert = right
                events.append(dict(line=row["line"], when="music", cue=piece, piece=piece,
                                   source=beat["source"], decision=choice,
                                   start_ms=round(entrance*1000), end_ms=round(right*1000)))
            if kind in ("impact", "doubt") or choice in ("soften", "pause"):
                hold = end+.12 if kind in ("impact","doubt") else at+1.15
                until = min(limit, hold, next_cue)
                depth = 0 if choice in ("pause", "question") else .31 if kind == "impact" else .5
                if until <= at or (not np.any(bus[round(at*SR):round(until*SR)]) and choice != "question"):
                    continue
                dip(bus, at, until, depth, .31, .48)
                events.append(dict(line=row["line"], when="music", cue="pause" if not depth else "soften",
                                   source=beat["source"], beat=kind,
                                   start_ms=round(at*1000), end_ms=round(until*1000)))
