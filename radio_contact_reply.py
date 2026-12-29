"""A dropped object briefly interrupts a thought. Keep the recorded words intact."""
import re

import radio_address
import radio_habits
from radio_reaction import plain

STYLE = "contact-reply-v1"
_OBJECT = re.compile(r"\b(?:anahtar\w*|(?:madeni|bozuk|gumus|altin) para\w*|sikke\w*|"
                     r"kitaplar\w*|(?:iki|uc|dort|bes|birkac) (?:kitap|kitabi))\b")
_ACCIDENT = re.compile(r"\b(?:dusur|dusurdum|dustu|dustuler|dusup|duserken|sacildi|dokuldu)\b")
_VETO = re.compile(r"\b(?:bilerek|kasten|usulca|yavasca|dikkatlice|firlat\w*|ofkeyle|"
                   r"beklenen|duym\w*|duymaz\w*|aldirma\w*|umursama\w*|irkilme\w*|"
                   r"duraksama\w*|istifini bozma\w*|hic durmadan|ara vermeden|tepki verme\w*|"
                   r"fisild\w*|taklit\w*|sanki|keske|dun|hatirla\w*|az kalsin|neredeyse)\b")
_SOFT = re.compile(r"\b(?:hali(?:ya|nin|da)?|kilim\w*|kumas|deri|ortulu|kadife|yastik\w*)\b")
_READ = {
    "soğukkanlı": ("Bir an dur. Düşünceni kaybetmeden sakin sürdür.",
                    "Duraksamayı fark et. Konuyu büyütmeden ona cevap ver."),
    "temkinli": ("Sesle bir an dur. İlk sözü tart, sonra akışına dön.",
                 "Önce sesi, sonra onu dinle. Söze dikkatli gir, açıl."),
    "kolay irkilir": ("Kısacık irkil. İlk sözü net tut, cümle içinde toparlan.",
                      "Duraksaması sana geçsin. İlk sözde şaşır, ardından toparlan."),
    "doğal": ("Bir an sözün aksasın. Aynı düşünceyi kaldığın yerden tamamla.",
              "Duraksamasını duy. Sese dönüp yeniden ona cevap ver."),
}
_MS = {"soğukkanlı": 315, "temkinli": 410, "kolay irkilir": 485, "doğal": 375}


def _eligible(line):
    return (line.get("speaker") not in ("N", None) and line.get("perspective", "scene") == "scene"
            and line.get("action_frame") != "reported" and line.get("sound_reaction") != "none"
            and not re.search(r'[«»“”"]', line["text"])
            and line.get("space") != "telephone" and line.get("pause_ms", 0) >= 0
            and not _VETO.search(plain(line.get("direction")))
            and not any(line.get(k) for k in ("physical_beat", "projection", "sound_beat", "sound_reply",
                                               "hesitation_after", "body_action", "perception", "undertone"))
            and all(line.get(k, "none") == "none" for k in ("before", "during", "after")))


def incident(line):
    if not _eligible(line):
        return False
    for spoken, raw in ((False, line.get("direction", "")), (True, line["text"])):
        for part in re.split(r"[.;!…]", raw):
            text = plain(part)
            if ("?" in part or _VETO.search(text) or _SOFT.search(text)
                    or not _OBJECT.search(text) or not _ACCIDENT.search(text)):
                continue
            if spoken and re.search(r"\b(?:dusur|mi|mu)\b", text):
                continue
            return True
    return False


def _manner(script, line):
    if line.get("sound_reaction") == "startle":
        return "kolay irkilir"
    if line.get("sound_reaction") == "listen":
        return "temkinli"
    return radio_habits.surprise((script.get("cast") or {}).get(line["speaker"], {})) or "doğal"


def _partners(script, source, reply, members):
    if (not source or not _eligible(reply) or source["speaker"] == reply["speaker"]
            or incident(reply)
            or source.get("pause_ms", 0) > 750):
        return False
    cast = script.get("cast") or {}
    return (radio_address.listener(source, cast, members) == reply["speaker"]
            and radio_address.listener(reply, cast, members) == source["speaker"])


def instruction(script, line, previous, members):
    """Only give performance direction. The studio supplies all object sounds."""
    if script.get("contact_reply_style") != STYLE or not _eligible(line):
        return
    if incident(line) and not (previous and incident(previous)):
        return _READ[_manner(script, line)][0]
    if previous and incident(previous) and _partners(script, previous, line, members):
        return _READ[_manner(script, line)][1]


def _safe(rows, i):
    from radio_joint import separated
    r = rows[i]
    return (r.get("mode") == "scene" and r.get("space") != "telephone"
            and r.get("action_frame") != "reported" and r.get("reply_alignment") != "uncertain"
            and (r.get("boundary") in ("tek", "ayrı") or separated(rows, i) or r.get("_word_frames"))
            and (r.get("motion") or {}).get("kind") in (None, "still")
            and not any(r.get(k) for k in ("_overlap", "_attention", "_directed_motion", "reaction",
                                             "sound_reply", "_intentional", "_walk", "_directed_cues",
                                             "_hearing", "physical_beat", "hesitation", "rest", "projection")))


def _impact(row):
    for at, detail in row.get("_props", {}).items():
        if (detail.get("status") == "mixed" and detail["action"] == "drop"
                and detail.get("settling") == "bounce" and detail["actor"] == row["name"]):
            return at, detail["pan"][1], detail["cue"]
    for cue, at, _ in row.get("_actions", ()):
        if cue == "volumes" and row.get("_book_floor") != "carpet":
            return at, -.19, cue


def _quiet(base, row, at, valleys, ms):
    """Find a real interior rest and a strictly quieter stereo centre inside it."""
    import numpy as np

    a, b = row["start_frame"], row["end_frame"]
    for u, v in valleys(base[a:b].mean(axis=1), min_ms=155, thresh_db=-41):
        lo, hi = a+u, a+v
        if not (a+170*ms < lo <= at+50*ms and at-85*ms <= hi < b-180*ms):
            continue
        # Keep a breath or a final consonant at either edge. Only the
        # centre must be silent. Veto speech masked by averaging channels.
        if (np.max(abs(base[lo-160*ms:lo])) < .018 or np.max(abs(base[hi:hi+160*ms])) < .018
                or np.max(np.mean(base[lo:hi]**2, axis=0)) > .009**2):
            continue
        if row.get("_word_frames") and not any(
                a+left[1] <= lo+25*ms and a+right[0] >= hi-25*ms
                for left, right in zip(row["_word_frames"], row["_word_frames"][1:])):
            continue
        for mid in range(max(lo+40*ms, at+15*ms), hi-35*ms, 5*ms):
            core = base[mid-30*ms:mid+30*ms]
            if np.max(abs(core)) < .006 and np.max(np.mean(core**2, axis=0)) < .0018**2:
                return lo, mid, hi


def _original(mid, gaps, ms):
    """Invert earlier edits only outside occupied rests."""
    removed = 0
    for gap in gaps:
        if mid < gap.left-removed-35*ms:
            break
        removed += gap.trim
        if mid < gap.right-removed+35*ms:
            return
    return mid+removed


def direct(script, rows, lines, base, gaps, valleys, *, propose=False):
    """Use only sounds present after cue placement and the director's vetoes."""
    if script.get("contact_reply_style") != STYLE:
        return []
    import numpy as np
    from radio_rhythm import Gap, MS

    members = {}
    for row, line in zip(rows, lines):
        if row["mode"] == "scene" and line.get("speaker") in (script.get("cast") or {}):
            members.setdefault(row["scene"], set()).add(line["speaker"])
    edits, seen = [], set()
    for i, (row, line) in enumerate(zip(rows, lines)):
        hit = _impact(row)
        if not hit or not _safe(rows, i) or not incident(line) or row["scene"] in seen:
            continue
        at, side, cue = hit
        seen.add(row["scene"])
        rest = _quiet(base, row, at, valleys, MS)
        manner = _manner(script, line)
        if propose:
            if rest:
                lo, mid, hi = rest
                raw = _original(mid, gaps, MS)
                extra = min(185*MS, _MS[manner]*MS-(hi-lo))
                if raw is not None and extra >= 35*MS:
                    edits.append(Gap(row["line"], "contact_pause", raw-25*MS, raw+25*MS, -extra))
            continue
        details = dict(source_line=row["line"], cue=cue, side=side)
        if rest:
            lo, _, hi = rest
            row["contact_response"] = dict(details, role="speaker", manner=manner,
                                           pause_ms=round((hi-lo)/MS), resume_ms=round((hi-row["start_frame"])/MS))
        if i+1 == len(rows):
            continue
        other, reply = rows[i+1], lines[i+1]
        if (other["scene"] != row["scene"] or other.get("space") != row.get("space")
                or not 0 <= other["start_frame"]-row["end_frame"] <= 750*MS
                or not 0 < other["start_frame"]-at <= 2550*MS or not _safe(rows, i+1)
                or not _partners(script, line, reply, members.get(row["scene"], set()))):
            continue
        start, end = other["start_frame"], other["end_frame"]
        voice = np.flatnonzero(np.max(abs(base[start:end]), axis=1) > .024)
        if len(voice) and voice[0] < 620*MS and voice[-1]-voice[0] > 235*MS:
            other["contact_response"] = dict(details, role="listener", manner=_manner(script, reply),
                                             resume_ms=round(int(voice[0])/MS))
    return edits


def facing(row, frames, pan):
    """A slight off-axis opening and return. Never relocate the whole character."""
    import numpy as np
    from radio_score import SR
    beat = row["contact_response"]
    start = beat["resume_ms"]*SR/1000
    duration = min(.56*SR, .78*(len(frames)-start))
    manner = beat["manner"]
    amount = {"soğukkanlı": .46, "temkinli": .88, "kolay irkilir": 1.}.get(manner, .75)
    enter = np.clip((frames-start+.105*SR)/(.095*SR), 0., 1.)
    leave = np.clip((frames-start)/max(1., duration), 0., 1.)
    envelope = amount*np.sin(enter*np.pi/2)**2*np.cos(leave*np.pi/2)**2
    listener = beat["role"] == "listener"
    turn = (.30 if listener else .18)*envelope
    gain = 10**((-.85 if listener else -1.1)*envelope/20)
    return pan+(beat["side"]-pan)*turn, gain
