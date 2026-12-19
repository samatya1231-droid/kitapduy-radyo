"""Distinguish actions on stage from reports, recollections and imagined actions."""

import re

from radio_reaction import plain

REPORT = re.compile(r"\b(?:dun(?: gece)?|evvelsi gun|o gece|o sirada|o zaman|daha once|gecen (?:yil|gun|hafta|ay)|"
                    r"onceki (?:gece|gun)|hatirladigim kadariyla|ifadesine gore|anlattigina gore|"
                    r"gordum|duydum|hatirliyorum|tanik oldum|sesinden tanidim|soylemisti)\b")
PAST = re.compile(r"\b\w+(?:misti|mustu|misti[mnk]|mustu[mnk]|[dt][iu](?:m|k|lar|ler)?|yordu[mkn]?)\b")
QUESTION = re.compile(r"\b(?:nereden biliyor\w*|gordunuz|gordun|duydunuz|duydun|kim|ne zaman|ne oldu|ne yapti\w*|"
                      r"neredeydin\w*|o (?:aksam|gun|gece)|nasil oldu|emin misiniz|nasil anladin\w*)\b")
NOW = re.compile(r"\b(?:simdi|su anda)\b")
INDIRECT = re.compile(r"\b(?:orada degildim|ne zaman .{0,80}sa|ne zaman .{0,80}se|"
                      r"eskiden|her seferinde|her defasinda|anilarimda|hayal et\w*|"
                      r"anlatilanlara gore|[a-z]+nin anlattigina gore)\b")


def frames(script):
    """Keep question/answer context inside one scene. Explicit staging wins."""
    for scene in script["scenes"]:
        question = ""
        for line in scene["lines"]:
            text = plain(line["text"])
            mode = "narration" if line.get("speaker") == "N" else line.get("perspective", "scene")
            frame = line.get("action_frame")
            if frame not in ("reported", "present"):
                reported = mode == "inner" or INDIRECT.search(text)
                if mode == "scene" and not NOW.search(text):
                    reported = reported or (PAST.search(text) and (REPORT.search(text) or question))
                    reported = reported or re.search(r"\b\w+(?:misti|mustu)(?:m|k|n)?\b", text)
                if mode == "narration" and re.search(r"\b(?:sorgulamisti|ifadesine gore|anlattigina gore|duymamisti|"
                                                      r"tutanaga gore|taniklarin anlattigi|rivayete gore)\b", text):
                    reported = True
                frame = "reported" if reported else "present"
            yield frame
            question = mode == "scene" and "?" in line["text"] and QUESTION.search(text)


def apply(script, rows, settings):
    """Suppress speculative sounds, not the user's own production overrides."""
    episode = str((script.get("episode") or {}).get("number", 1))
    events = ((settings or {}).get("episodes") or {}).get(episode, {}).get("events", [])
    notes = {(e["scene"], e["line"], slot) for e in events for slot in ("before", "during", "after", "movement") if slot in e}
    counts = {}
    for row, frame in zip(rows, frames(script), strict=True):
        scene = row["scene"]
        counts[scene] = counts.get(scene, 0)+1
        row["action_frame"] = frame
        if (scene, counts[scene], "movement") in notes:
            row["_directed_motion"] = True
        fixed = [slot for slot in ("before", "during", "after") if (scene, counts[scene], slot) in notes]
        if fixed:
            row["_directed_cues"] = fixed
        if frame == "reported":
            for slot in ("before", "during", "after"):
                if (scene, counts[scene], slot) not in notes:
                    row[slot] = "none"
