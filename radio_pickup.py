"""Play across a short narrative insert without changing the playback order."""
import re
from array import array

import radio_address
import radio_context
import radio_emotion
import radio_hurt
import radio_scene_flow
import radio_wordmarks
from radio_reaction import plain

STYLE = "dialogue-insert-v1"

# These are acting notes, never dialogue. The listener reacts in their own
# register. A physical aside is not a change of time or a new conversation.
NOTES = {
    "worry": ("Kaygını son heceye taşı.", "Kaygısını duy, cevaba usulca gir.", 510, 390),
    "play": ("Gülümsemeyi ona bırak.", "Şakasını sez, kendi tonunda karşılık ver.", 360, 260),
    "warm": ("Sesindeki sıcaklığı ona bırak.", "Sıcaklığını duyup ona yaklaş.", 420, 310),
    "resolve": ("Son vurguda ondan cevap bekle.", "Kararlılığını duy, kendi tonunu koru.", 450, 320),
    "surprise": ("Şaşkınlığın sorunun ucunda kalsın.", "Şaşkınlığını sez, ona dönerek yanıtla.", 470, 350),
    "seek": ("Cevabı gözlerinde ara.", "Merakını sez, doğrudan ona cevap ver.", 390, 280),
    "question": ("Sorunun ucunu ona bırak.", "Sorunun son vurgusuna cevap ver.", 430, 300),
}
_BREAK = re.compile(
    r"\b(?:sonra|once|ertesi|sabah\w*|aksam\w*|gece\w*|saat\w*|yil\w*|dakika\w*|"
    r"aradan|nihayet|uzun\w*|sessizlik|cevap vermedi|yanit vermedi|sustu\w*|"
    r"hatirla\w*|anlat\w*|demisti|demis|dedi\w*|sordu\w*|okudu\w*|"
    r"telefon\w*|gitti\w*|cikti\w*|girdi\w*|uzaklas\w*|ayrildi\w*|"
    r"baska yerde|bu sirada|oysa|ruya\w*|hayal\w*)\b")
_HERE = re.compile(
    r"\b(?:bakti\w*|bakiyor\w*|bakis\w*|goz\w*|yuzun\w*|yuzu\w*|"
    r"gulumse\w*|kaslar\w*|dudak\w*|basini|basimi|elini|elimi|"
    r"parmak\w*|solug\w*|nefes\w*|omuz\w*|duraksa\w*|kirpik\w*)\b")
_PROTECTED = ("movement", "projection", "physical_beat", "listening", "sound_reply", "sound_beat",
              "turn_return", "reply_preparation", "perception", "face", "gaze", "subtext",
              "undertone", "private_exchange", "silent_beat", "impulse", "hurt", "insight",
              "_interrupted", "_wait", "_handoff", "_response", "_entrance", "_identity_protected",
              "_rethink", "_effort", "_preparing", "_reply_shape")


def _live(lines, frames, members, scene, script):
    ask, aside, reply = lines
    if ((aside.get("perspective") != "narration" and aside.get("speaker") != "N")
            or aside.get("speaker") not in ("N", ask["speaker"], reply["speaker"])
            or not radio_scene_flow._ask(ask)
            or any(f != "present" for f in frames)
            or any(not 0 <= t.get("pause_ms", 0) <= 600 for t in (ask, aside))
            or reply.get("pause_ms", 0) < 0
            or any(t.get("space", scene.get("space")) != scene.get("space")
                   or any(t.get(k, "none") != "none" for k in ("before", "after", "during", "music_cue"))
                   or any(t.get(k) for k in _PROTECTED) for t in lines)):
        return
    text = plain(aside["text"])
    if (not 2 <= len(text.split()) <= 14 or not _HERE.search(text) or _BREAK.search(text)
            or radio_context.REPORT.search(text) or radio_emotion._time_cut(aside)
            or radio_address._QUOTED.search(aside["text"]) or re.search(r"[?!…:]", aside["text"])):
        return
    pair = radio_hurt.direct_pair(script, scene, ask, members, frames[0])
    if not pair or radio_hurt.direct_pair(script, scene, reply, members, frames[2]) != pair[::-1]:
        return
    local = [radio_emotion._parts(t, script)[1] for t in (ask, reply)]
    if (any(radio_scene_flow._RESET.search(plain(c)) for c in local)
            or radio_scene_flow._READY.match(plain(reply["text"]))):
        return
    intent = radio_scene_flow.intent(local[0])
    return intent if intent in NOTES else "question"


def direct(takes, scene, script):
    """Commit the two directions together, even on models using solo takes."""
    if script.get("pickup_style") != STYLE or scene.get("space") == "telephone":
        return
    originals = scene["lines"]
    members = {t["speaker"] for t in originals if t.get("speaker") not in (None, "N")
               and t.get("perspective", "scene") == "scene"}
    if len(members) != 2:
        return
    frames = list(radio_context.frames({"scenes": [scene]}))
    played = [t for take in takes for t in take.get("turns", [take])]
    for turn in played:
        turn.pop("_pickup", None)
        turn.pop("_pickup_end", None)
    for i in range(1, len(played)-1):
        if played[i].get("perspective") != "narration" and played[i]["speaker"] != "N":
            continue
        kind = _live(originals[i-1:i+2], frames[i-1:i+2], members, scene, script)
        ask, aside, reply = played[i-1:i+2]
        if (not kind or ask.get("_pickup_end") or any(t.get(k) for t in (ask, reply) for k in _PROTECTED)
                or (ask.get("_scene_flow") or {}).get("kind") not in (None, "ground")
                or reply.get("_scene_flow")
                or reply.get("_expressive") or reply.get("emotion") not in (None, "", "neutral")):
            continue
        opening, answer = NOTES[kind][:2]
        left = ask["direction"] + " " + opening
        right = reply["direction"].replace("Anıdan o ana dön, karşındakine seslen.", "").strip()
        right = " ".join((right + " " + answer).split())
        from radio_delivery import _VOICE
        if len(left) > 250:
            left = left.replace(_VOICE, "Tını, yaş ve aksan sabit.", 1)
        if len(right) > 250:
            right = right.replace(_VOICE, "Tını, yaş ve aksan sabit.", 1)
        if max(len(left), len(right)) <= 250:
            ask["direction"], reply["direction"] = left, right
            aside["_pickup"] = kind
            reply["_pickup_end"] = True


def freeze(script, scenes):
    if script.get("pickup_style") != STYLE:
        return
    for source, scene in zip(script["scenes"], scenes, strict=True):
        lines = (t for take in scene["lines"] for t in take.get("turns", [take]))
        notes = {str(i): t["_pickup"] for i, t in enumerate(lines, 1) if t.get("_pickup") in NOTES}
        for target in (source, scene):
            if notes:
                target["pickups"] = notes
            else:
                target.pop("pickups", None)


def mark(script, rows):
    """Resolve local line numbers on the full timeline. Ignore incomplete excerpts."""
    if (script or {}).get("pickup_style") != STYLE:
        return
    offset = 0
    for scene in script["scenes"]:
        notes = scene.get("pickups") or {}
        for i in range(1, len(scene["lines"])-1):
            kind = notes.get(str(i+1))
            if kind not in NOTES:
                continue
            triplet = rows[offset+i-1:offset+i+2]
            if (len(triplet) == 3 and len({r["scene"] for r in triplet}) == 1
                    and [r["mode"] for r in triplet] == ["scene", "narration", "scene"]
                    and triplet[0]["name"] != triplet[2]["name"]
                    and all(r.get("action_frame") != "reported" for r in triplet)):
                triplet[1]["pickup"] = kind
        offset += len(scene["lines"])


def pair(left, aside, right):
    """Only fold whole, alternating dialogue takes. Never renumber a playback slot."""
    if aside.get("_pickup") not in NOTES:
        return
    turns = [*left.get("turns", [left]), *right.get("turns", [right])]
    if (len(turns) <= 6 and len(" ".join(t["text"] for t in turns)) <= 450
            and len({t["speaker"] for t in turns}) == 2
            and all(radio_scene_flow._scene(t) for t in turns)
            and all(a["speaker"] != b["speaker"] for a, b in zip(turns, turns[1:]))):
        return turns


def split(pcm, marks, left, right):
    """Cut only inside a verified quiet word gap. Preserve every PCM sample."""
    words = radio_wordmarks.words
    count = len(words(left["text"]).split())
    total = count + len(words(right["text"]).split())
    if (not 0 < count < total or len(pcm) % 2
            or not radio_wordmarks.checked_frames(marks, total, len(pcm)//2)):
        return
    start, end = marks[count-1][1], marks[count][0]
    ms = radio_wordmarks.SR // 1000
    if not 80*ms <= end-start <= 900*ms:
        return
    # Do not rely on an ASR time alone. A breath, voicing or a rushed
    # consonant at the midpoint must not be assigned to the other actor.
    mid = (start+end)//2
    quiet = array("h", pcm[2*(mid-35*ms):2*(mid+35*ms)])
    if max(map(abs, quiet)) > 95 or sum(x*x for x in quiet) > len(quiet)*32**2:
        return
    return ((pcm[:mid*2], marks[:count]),
            (pcm[mid*2:], [[a-mid, b-mid] for a, b in marks[count:]]))
