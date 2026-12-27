"""Apply grounded period sound and speech-relative dramatic timing to an approved recording."""
from pathlib import Path
import re
import wave
from functools import lru_cache

import numpy as np

from radio_actions import words, _anchor
from radio_director import entries
from radio_drama import PERIODS, TONES, period, turning_point
from radio_score import SR, apply_space_to_sfx, lay

PERIOD_DIR = Path(__file__).resolve().parent / "audio" / "period"


def interpret(script, rows, lines, plan, voice, find_pauses):
    era = plan.get("period")
    if era not in PERIODS:
        era = period(script)
    tones = {}
    for item in plan.get("scenes", []) if isinstance(plan.get("scenes"), list) else []:
        if isinstance(item, dict) and item.get("tone") in TONES and type(item.get("scene")) is int:
            tones.setdefault(item["scene"], item["tone"])
    reads = {(v["line"], v.get("phrase")): v.get("choice") for v in entries(plan, "turns")
             if isinstance(v.get("phrase"), str)}
    count = 0
    for row, line in zip(rows, lines, strict=True):
        row["_period"] = era
        row["_tone"] = tones.get(row["scene"], "neutral")
        a, b = row["start_frame"], row["end_frame"]
        text = words(line["text"])
        cursor, turns, pauses = 0, [], None
        for part in re.findall(r"[^.?!;…]+[.?!;…]*", line["text"]):
            clause = words(part)
            start = text.find(clause, cursor)
            if not clause or start < 0:
                continue
            cursor = start + len(clause)
            event = turning_point(part)
            if not event:
                continue
            kind, matched, options = event
            if kind == "loss" and matched[0] == "ozledim" and row.get("affection"):
                continue
            match = re.compile(re.escape(matched[0])).match(text, start + matched.start())
            if not match or (turns and kind == turns[-1]["kind"]):
                continue
            choice = reads.get((row["line"], matched[0]))
            verified = choice in options
            choice = choice if verified else options[0]
            count += int(verified)
            if pauses is None:
                pauses = find_pauses(voice[a:b], min_ms=120, thresh_db=-41)
            # The question and the impact need room before they are heard.
            if kind == "doubt":
                match = re.compile(re.escape(clause)).match(text, start)
            at = _anchor(row, text, match, 0 if kind == "doubt" else .67, pauses, sync=False)
            if kind == "impact":
                targets = [at_f for n, at_f, _ in row.get("_actions", []) if n == "volumes"]
                targets += [v[1] for v in row.get("_details", []) if v[0] == "bump"]
                if targets:
                    at = min(targets)
            turns.append(dict(kind=kind, choice=choice, at=at, source=plan.get("engine") if verified else "local"))
        if turns:
            row["_turns"] = turns
    return {"period": era, "tones": tones, "turns": count}


def stage_period(rows, lines):
    """Use location and action evidence as well as the era. Never just loop a costume-drama bed."""
    used = set()
    for row, line in zip(rows, lines, strict=True):
        if row.get("action_frame") == "reported" or row.get("_period") != "horse_age" or row.get("during") != "none":
            continue
        text = words(line["text"])
        occupied = {v[0] for v in row.get("_details", [])}
        if (occupied & {"horse", "crowd_room"} or row.get("music_cue") == "cut_to_silence"
                or re.search(r"\b(?:sanki|olsa|olsaydi|yoktu|hayal ettim|kimse yok|bos sokak\w*)\b", text)):
            continue
        a, b = row["start_frame"], row["end_frame"]
        if b-a < 2*SR:
            continue
        if (row.get("space") == "exterior_open"
                and re.search(r"\b(?:kaldirim\w*|cadde\w*|sokak\w*|sokaga|meydanda)\b", text)
                and ("crowd" in occupied or re.search(r"\b(?:fayton\w*|araba\w*|kalabalik\w*)\b", text))):
            name, at = "carriage", a + round(.29*SR)
        elif ("arabacilar" in text and re.search(r"\b(?:bekliyor\w*|duruyor\w*|durmus\w*)\b", text)
              and not occupied & {"crowd"}):
            name = "harness"
            at = a + round((b-a)*max(0, text.index("arabacilar") / len(text) - .10))
        elif (row.get("space") not in ("exterior_open", "harbor_open") and row["mode"] == "narration"
              and re.search(r"\b(?:muayenehanem\w*|calisma odasi\w*|salonum\w*|duvar saati\w*)\b", text)
              and not re.search(r"\b(?:durmustu|durdu|calismiyor|susmustu)\b", text)):
            name = "pendulum"
            at = a + round(.22*SR)
        else:
            continue
        if name in used:
            continue
        stop = b
        if name == "pendulum":
            for fx, trigger, _ in row.get("_actions", []):
                if fx in ("pair", "third", "door_soft", "door_urgent"):
                    stop = min(stop, trigger - round(.42*SR))
        if stop-at >= SR*2:
            row["_setting"] = (name, at, stop)
            used.add(name)


@lru_cache(maxsize=3)
def atmosphere(name):
    if name not in ("pendulum", "harness", "carriage"):
        raise ValueError("Geçersiz dönem sesi.")
    with wave.open(str(PERIOD_DIR / (name + ".wav")), "rb") as wav:
        if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (SR, 2, 1):
            raise ValueError("Geçersiz dönem kaydı.")
        return np.frombuffer(wav.readframes(wav.getnframes()), "<i2").astype(np.float32)/32768


def render(mix, row, voice, lead, events):
    if "_setting" not in row:
        return
    name, at, stop = row["_setting"]
    sig = atmosphere(name)[:stop-at]
    n = len(sig)
    t = np.linspace(0, 1, n, dtype=np.float32)
    if name == "carriage":
        pan = .68 * np.cos(np.pi*t)
        gain = (.24 + .65*np.sin(np.pi*t)**2) * (1.08 if row["_tone"] == "street" else .96)
    else:
        pan = -.22 if name == "harness" else .24
        gain = np.full(n, .74 if name == "harness" else 1.08, np.float32)
    pos = np.arange(0, n, 480)
    energy = np.r_[0, np.cumsum(np.pad(voice[at:at+n], (0, 1920)).astype(np.float64)**2)]
    rms = np.sqrt((energy[pos+1920] - energy[pos])/1920)
    gain *= np.interp(np.arange(n), pos, 1-.32*np.clip(rms/.095, 0, 1))
    fade = min(n//3, round(.51*SR))
    gain[-fade:] *= np.linspace(1, 0, fade)
    stereo = apply_space_to_sfx(sig*gain, "wood_room" if name == "pendulum" else "exterior_open")[:n]
    stereo[:, 0] *= np.sqrt(1-pan)
    stereo[:, 1] *= np.sqrt(1+pan)
    lay(mix, (at+lead)/SR, stereo, 1)
    events.append(dict(line=row["line"], cue=name, when="during", aligned="action", source="period",
                       start_ms=round((at+lead)*1000/SR), end_ms=round((at+lead+n)*1000/SR)))
