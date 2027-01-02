"""A nearby actor can hear a partner flinch and soften one supportive reply."""
import re

from radio_reaction import plain

STYLE = "heard-startle-v1"
CUES = {
    "warm": "İrkildiğini duydun. İlk sözü yumuşat, yanında olduğunu hissettir.",
    "steady": "İrkildiğini duydun. İlk söze yumuşak gir, sakin ve net sürdür.",
    "careful": "İrkildiğini duydun. Dikkatini koru, ilk sözü usulca yumuşat.",
}
LABELS = {"warm": "İçten güven veriyor", "steady": "Sakinleştiriyor", "careful": "Temkinle yatıştırıyor"}
_SUPPORT = re.compile(r"\b(?:guven ver|yatistir|teselli et|sakinlestir|rahatlat|icini rahatlat|"
                      r"yaninda oldugunu (?:hissettir|sezdir))\b")
_ACK = re.compile(r"tamam|peki|olur|haklisin|(?:(?:tamam|peki|olur|haklisin) )?"
                  r"(?:ben bakarim|ben hallederim|birlikte bakariz)")
_VETO = re.compile(r"\b(?:kac|kos|cabuk|acele\w*|derhal|tehlike\w*|saklan\w*|sus|yeter|"
                   r"abartma\w*|korkak\w*|sakinlesme|tehdit\w*|umursama\w*|dinleme\w*|"
                   r"azarl\w*|haykir\w*|cikis\w*|yanilt\w*|kandir\w*|alay\w*|sert\w*|"
                   r"duymadi\w*|fark etme\w*|mesafeli\w*|kinaye\w*|defol\w*|kes sesini|gibi|ama|fakat)\b")
_BLOCK = ("trust", "held_address", "trust_change", "hurt", "physical_beat", "physical_state",
          "projection", "undertone", "subtext", "perception", "notices", "insight", "silent_beat",
          "reply_preparation", "listener_beat", "turn_return", "private_exchange", "averted_gaze",
          "face_reaction", "focus_word", "word_focus", "intake", "deception_tone", "hesitation_after")


def choose(script, lines, directed, members, space):
    """Only A→B or A→B→A immediately after one performed, anchored sound."""
    i = len(directed)
    if script.get("reassure_style") != STYLE or not i or len(members) != 2:
        return
    now = lines[i]
    if now.get("sound_reply"):
        back = 1
    elif i >= 2 and lines[i-1].get("sound_reply"):
        back = 2
    else:
        return
    import radio_address
    import radio_attunement
    import radio_emotion
    import radio_habits
    import radio_listener
    import radio_startle
    from radio_profiles import plain as name_key

    start = i-back
    chain = lines[start:i+1]
    first, second = chain[:2]
    beat = first.get("sound_beat") or {}
    heard = second.get("sound_reply") or {}
    if (not beat.get("cut") or beat.get("slot") != "during" or beat.get("cue") != heard.get("cue")
            or not heard.get("alongside") or first.get("during") != beat.get("cue")
            or not directed[start].get("_sound_return") or beat.get("repeat") or heard.get("repeat")
            or heard.get("alongside") != beat.get("manner") or now.get("emotion") not in (None, "neutral", "resolve")
            or now.get("sound_reaction") == "none"):
        return
    if back == 1:
        if beat.get("kind") != "startle":
            return
        manner = heard.get("manner")
    else:
        if (heard.get("manner") != "kolay irkilir" or now["speaker"] != first["speaker"]
                or not (cue := radio_startle.instruction(second, script)) or cue not in directed[-1]["direction"]):
            return
        manner = beat.get("manner")
    if manner not in ("temkinli", "soğukkanlı"):
        return
    previous = lines[i-1]
    cast = script["cast"]
    room = now.get("space") or space
    if (not room or room in ("none", "telephone") or radio_habits.in_disguise(script, *chain)
            or previous.get("emotion") in ("anger", "urgency", "joy", "relief")
            or radio_emotion.MASK.search(plain(radio_emotion._parts(previous, script)[1]))
            or now["speaker"] == previous["speaker"] or now.get("listening")
            or radio_address.listener(now, cast, members) != previous["speaker"]
            or radio_address.listener(previous, cast, members) != now["speaker"]):
        return
    for j, t in enumerate(chain):
        if (t.get("perspective", "scene") != "scene" or t.get("action_frame") == "reported"
                or t.get("sound_reaction") == "none"
                or (t.get("space") or space) != room or t.get("movement") not in (None, "none", "still")
                or t.get("pause_ms", 0) < 0 or (j < back and t.get("pause_ms", 0) > 700)
                or radio_emotion._time_cut(t) or radio_address._QUOTED.search(t["text"])
                or radio_address._REPORT.search(plain(t["text"])) or any(t.get(k) for k in _BLOCK)
                or any(t.get(k, "none") != "none" for k in ("before", "after", "music_cue"))
                or (j and t.get("during", "none") != "none")
                or (t.get("rapport") or {}).get("stage") == "reserved"):
            return
    local = plain(radio_emotion._parts(now, script)[1])
    text = plain(now["text"])
    if ("!" in now["text"] or "?" in now["text"] or _VETO.search(local+" "+text)
            or radio_listener._UNRELIABLE.search(local)
            or radio_attunement._CONTRARY.search(local) or radio_attunement._DIRECTED.search(local)
            or radio_emotion.MASK.search(local) or radio_attunement._RETORT.search(text)):
        return
    role, other = cast[now["speaker"]], cast[previous["speaker"]]
    habits = radio_habits.clean(role.get("speech"))
    names = {name_key(n) for n in (other["name"], *other.get("aliases", []))}
    forms = {c["form"] for c in habits.get("address", []) if name_key(c["name"]) in names}
    if "mesafeli" in forms or len(forms) > 1:
        return
    warm = bool(forms & {"samimi", "şefkatli"}) or (now.get("rapport") or {}).get("stage") == "easy"
    if not (_SUPPORT.search(local) or radio_listener._COMFORT.search(text) or (warm and _ACK.fullmatch(text))):
        return
    tone = "careful" if manner == "temkinli" else "warm" if warm and "resmi" not in forms else "steady"
    return {"back": back, "tone": tone, "cue": beat["cue"]}


def freeze(script, scenes):
    """Record a decision only if it reached the final delivery."""
    if script.get("reassure_style") != STYLE:
        return
    for scene, group in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in group["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("sound_support", None)
            note = turn.get("_sound_support")
            if note and CUES[note["tone"]] in turn["direction"]:
                line["sound_support"] = dict(note)


def confirm(script, rows, lines):
    """Require the actual sound and the two identified listeners on the edited clock."""
    if script.get("reassure_style") != STYLE:
        return
    import radio_shared_sound
    from radio_score import SR

    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        row.pop("sound_support", None)
        note = line.get("sound_support") or {}
        back = note.get("back")
        if type(back) is not int or back not in (1, 2) or back > i or note.get("tone") not in CUES:
            continue
        first, second = rows[i-back:i-back+2]
        beat, reply = first.get("reaction") or {}, second.get("sound_reply") or {}
        manner = reply.get("manner") if back == 1 else beat.get("manner")
        if (not beat.get("cut") or beat.get("slot") != "during" or "_attention" not in first
                or not first.get("space") or first["space"] in ("none", "telephone")
                or beat.get("repeat") or reply.get("repeat")
                or manner != ("temkinli" if note["tone"] == "careful" else "soğukkanlı")
                or first.get("during") != beat.get("cue") or first["name"] == second["name"]
                or reply.get("alongside") != beat.get("manner")
                or row.get("contact_response") or row.get("floor_turn")
                or beat.get("cue") != note.get("cue") or reply.get("cue") != beat.get("cue")
                or reply.get("source_line") != first["line"] or not reply.get("alongside")
                or (back == 1 and beat.get("kind") != "startle")
                or (back == 2 and (reply.get("manner") != "kolay irkilir" or first["name"] != row["name"]))
                or any(r["scene"] != first["scene"] or r.get("space") != first.get("space")
                       or r.get("_directed_motion") or r.get("_directed_cues") or r.get("projection")
                       or (r.get("motion") or {}).get("kind") not in (None, "still")
                       or not radio_shared_sound.clear_turn(rows, j)
                       for j, r in enumerate(rows[i-back:i+1], i-back))):
            continue
        if back == 2 and (not 0 <= row["start_frame"]-second["end_frame"] <= .8*SR
                          or row["start_frame"]-second["start_frame"] > 4*SR
                          or any(row.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))):
            continue
        row["sound_support"] = dict(note, source_line=first["line"])


def gain(row, frames, voice):
    """Ease just the opening accent. Do not move, stretch or transpose speech."""
    import numpy as np
    from radio_score import SR
    from radio_shared_sound import first_word

    start = first_word(row)
    if start is None:
        active = np.flatnonzero(abs(voice[:SR]) > .02)
        if not len(active):
            return 1.
        start = int(active[0])
    length = min(.55*SR, .7*(len(voice)-start))
    if length < .12*SR:
        return 1.
    attack = np.clip((frames-start+.03*SR)/(.03*SR), 0., 1.)
    release = np.clip((frames-start)/length, 0., 1.)
    depth = {"warm": .95, "steady": .72, "careful": .55}[row["sound_support"]["tone"]]
    return 10**(-depth*attack*np.cos(release*np.pi/2)**2/20)
