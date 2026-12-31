"""Book-local speaking habits. Directions never become part of the spoken text."""
import re
from statistics import median

import radio_breath_plan
import radio_habits as habits
from radio_reaction import plain

STYLE = "role-prosody-v1"

_SPEED = re.compile(r"\b(?:acele\w*|agir agir|atik|sakin\w*|hiz\w*|yavas\w*|tempo\w*|"
                    r"cabuk|cevik|akici|olculu|duraksamadan|kesik kesik|telas\w*)\b")
_AIR = re.compile(r"\b(?:nefes\w*|soluk\w*|solug\w*|ic cek\w*|ara ver\w*|es ver\w*)\b")
_ACCENT = re.compile(r"\b(?:vurgu\w*|vurgula\w*|vurguyu|one cikar\w*|yaslan\w*|bastir\w*|"
                     r"uzat\w*|hece\w*|sesini\w*)\b")
_FIELDS = ("pace", "breath", "emphasis")
# Existing silence only. Never shorten a pause that an actor actually played.
BREATH_MS = {"kısa": 245, "rahat": 320, "bağlı": 215}


def traits_for(script, slot):
    """Only a matching series role, model and voice can supply a missing pace."""
    actor = (script.get("cast") or {}).get(slot) or {}
    speech = habits.clean(actor.get("speech"))
    if "pace" in speech or not actor.get("name"):
        return speech
    rec = script.get("recording") or {}
    profiles = script.get("voice_profiles") or {}
    voice = (rec.get("voices") or {}).get(slot)
    if not voice or not rec.get("model") or rec["model"] != profiles.get("model"):
        return speech
    entry = (profiles.get("voices") or {}).get(voice) or {}
    if entry.get("name") == actor["name"]:
        rate = (entry.get("scene") or {}).get("typical_rate")
        if type(rate) in (int, float) and 2 <= rate <= 8.5:
            speech["pace"] = "ölçülü" if rate < 4.5 else ("atik" if rate > 6.3 else "akıcı")
    return speech


def ordinary(line):
    """Stable traits are neither learned from nor imposed on exceptional delivery."""
    from radio_delivery import intentional, disguised

    cue = line.get("direction", "")
    return (line.get("speaker") != "N" and line.get("perspective", "scene") == "scene"
            and line.get("space") != "telephone" and line.get("action_frame") != "reported"
            and line.get("pause_ms", 0) >= 0 and line.get("emotion") in (None, "", "neutral")
            and not intentional(cue) and not disguised(cue)
            and not any(line.get(k) for k in ("_identity_protected", "_interrupted", "_wait", "_response",
                        "_handoff", "_entrance", "_effort", "_expressive", "_breathing", "_scene_flow",
                        "_sentence", "_rethink", "projection", "physical_beat", "sound_beat", "sound_reply",
                        "undertone", "subtext", "perception", "listening", "hesitation_after", "pace_turn",
                        "reply_intent", "breath_reading", "turn_return", "affection", "rethink")))


def direct(takes, scene, script, originals, beats):
    """Run after focus, emotion and pronunciation. Never drop a higher priority cue."""
    if script.get("prosody_style") != STYLE or scene.get("space") == "telephone":
        return
    turns = (t for take in takes for t in take.get("turns", [take]))
    for turn, source, beat in zip(turns, originals, beats, strict=True):
        actor = script["cast"].get(source["speaker"]) or {}
        speech = traits_for(script, source["speaker"])
        if (not speech or not ordinary(source) or not ordinary(turn) or beat
                or habits.in_disguise(script, source) or len(source["text"].split()) < 3):
            continue
        local = source["direction"].removeprefix((actor.get("delivery") or "").strip()).strip()
        stage = plain(local)
        if habits._FIXED.search(stage) or radio_breath_plan._protected(source):
            continue
        direction = turn["direction"]
        applied = []
        breath = speech.get("breath")
        if (breath and script.get("breath_style") == radio_breath_plan.DYNAMIC
                and not _AIR.search(stage) and len(source["text"].split()) >= 9):
            point = radio_breath_plan.choose(source, "scene", natural=True)
            if point and point.cue in direction:
                cue = point.cue.replace(habits.BREATH["kısa"], habits.BREATH[breath])
                direction = direction.replace(point.cue, cue, 1)
                applied.append("breath")
        pace = speech.get("pace")
        emphasis = speech.get("emphasis")
        # A general rhythm note can ask for a sharp ending over a soft
        # emphasis, or for a second breath in the same clause.
        if pace and not _SPEED.search(stage) and (emphasis or "breath" in applied):
            generic = habits.RHYTHMS[{"atik": "brisk", "akıcı": "flowing", "ölçülü": "measured"}[pace]][0]
            if generic not in source["direction"]:
                direction = direction.replace(generic, habits.PACE[pace], 1)
        # Retain the semantic focus word. Only change HOW it is played.
        if emphasis and not _ACCENT.search(stage):
            cue = habits.EMPHASIS[emphasis]
            mark = turn.get("word_focus")
            if mark:
                old = f'“{mark["word"]}” sözcüğünü hafifçe vurgula.'
                new = f'“{mark["word"]}” sözcüğünü ' + {
                    "net": "net vurgula.", "yumuşak": "yumuşakça vurgula.",
                    "ritmik": "ritimle öne çıkar."}[emphasis]
                if old in direction and len(direction)-len(old)+len(new) <= 250:
                    direction = direction.replace(old, new, 1)
                    applied.append("emphasis")
            elif (len(source["text"].split()) >= 5 and not _ACCENT.search(plain(direction))
                  and len(direction)+1+len(cue) <= 250):
                direction += " " + cue
                applied.append("emphasis")
        if pace and not _SPEED.search(stage):
            cue = habits.PACE[pace]
            kind = {"atik": "brisk", "akıcı": "flowing", "ölçülü": "measured"}[pace]
            if cue in direction or habits.RHYTHMS[kind][0].split(".")[0] in direction:
                applied.append("pace")
            elif not _SPEED.search(plain(direction)) and len(direction)+1+len(cue) <= 250:
                direction += " " + cue
                applied.append("pace")
        if applied and len(direction) <= 250:
            turn["direction"] = direction
            turn["_prosody"] = applied


def freeze(script, scenes):
    if script.get("prosody_style") != STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recorded["lines"] for t in take.get("turns", [take]))
        notes = {str(i): t["_prosody"] for i, t in enumerate(turns, 1) if t.get("_prosody")}
        if notes:
            scene["prosody"] = recorded["prosody"] = notes
        else:
            scene.pop("prosody", None)
            recorded.pop("prosody", None)


def mark(script, rows):
    if script.get("prosody_style") != STYLE:
        return
    cards = {}
    pos = 0
    for scene in script["scenes"]:
        notes = scene.get("prosody") or {}
        for i, line in enumerate(scene["lines"], 1):
            row = rows[pos]
            pos += 1
            role = script["cast"].get(line["speaker"]) or {}
            if (row["mode"] != "scene" or role.get("name") != row["name"]
                    or row.get("space") == "telephone" or row.get("_overlap")):
                continue
            speech = traits_for(script, line["speaker"])
            traits = {k: speech[k] for k in _FIELDS if k in speech}
            if not traits:
                continue
            card = cards.setdefault(row["name"], dict(traits=traits, examples={}))
            used = notes.get(str(i)) if isinstance(notes, dict) else None
            if not isinstance(used, list) or not ordinary(line):
                continue
            for k in traits:
                if k in used:
                    if k == "emphasis" and line.get("word_focus"):
                        card["examples"][k] = row["line"]
                    else:
                        card["examples"].setdefault(k, row["line"])
                    if k == "breath":
                        row["breath_habit"] = traits[k]
    return cards


def steady_rate(samples):
    """Require three distinct calm deliveries and a majority at a similar pace."""
    if len(samples) < 3:
        return None
    middle = median(samples)
    close = [s for s in samples if abs(s-middle) <= middle*.15]
    if len(close) >= 3 and len(close)*2 > len(samples):
        return round(median(close), 2)


def report(cards, rows, measures, refs):
    """Keep intentions separate from measured speaking rates."""
    values = {}
    for item in measures:
        if (item["first_line"] != item["last_line"] or item["method"] in ("group", "speech")
                or item["expressive"] or item["syllables"] < 12):
            continue
        row = rows[item["first_line"]-1]
        if (row["mode"] == "scene" and row["boundary"] != "tahmini"
                and not any(row.get(k) for k in ("_overlap", "_projected", "_intentional", "voice_intent",
                                                "physical_beat", "subtext", "breath_reading"))
                and (row.get("acting") or {}).get("emotion") in (None, "neutral")):
            values.setdefault(row["name"], []).append(item)
    for name, card in (cards or {}).items():
        ref = refs.get((name, "scene"), {}).get("typical_rate")
        if isinstance(ref, (int, float)) and 2 <= ref <= 8.5:
            card["series_rate"] = ref
        samples = values.get(name, [])
        if len(samples) >= 3:
            rate = round(median(s["syllables_per_second"] for s in samples), 2)
            card.update(episode_rate=rate, measured=len(samples))
            if card.get("series_rate") and abs(rate-ref) > .25*ref:
                card["compare_line"] = min(samples, key=lambda s: abs(s["syllables_per_second"]-rate))["first_line"]
    return cards or {}
