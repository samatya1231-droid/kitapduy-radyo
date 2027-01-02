"""A nearby actor can hear a partner flinch and soften one supportive reply."""
import re

from radio_reaction import plain

STYLE = "heard-startle-v1"
SETTLE_STYLE = "after-support-v1"
AFTER = {
    "ease": "İlk sözde ürperti kalsın. Ondan güç al, iç çekmeden soluğunu gevşet, kendi ritmine dön.",
    "alert": "Sözlerinden güç al ama tetikte kal. Soluğun hâlâ kısa, son heceleri net bitir.",
}
AFTER_LABELS = {"ease": "Nefesi ve ritmi toparlanıyor", "alert": "Güvenceye rağmen tetikte"}
_STILL_UNSAFE = re.compile(r"\b(?:tehlike (?:gecmedi|suruyor)|guvende degiliz|kapiyi zorluyor\w*|"
                           r"hala (?:orada\w*|pesimizde\w*|geliyor\w*|korkuyorum)|rahatlamadim|"
                           r"rahatlayamiyorum|icim rahat degil)\b")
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
            or now["speaker"] == previous["speaker"]
            or (now.get("listening") and not (script.get("settle_style") == SETTLE_STYLE
                                             and now["listening"] == "reassure"))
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


def response(script, lines, directed, members, space, beat):
    """Only the actor who flinched can respond to the very next, performed reassurance."""
    i = len(directed)
    if (i < 2 or len(members) != 2 or script.get("settle_style") != SETTLE_STYLE
            or script.get("reassure_style") != STYLE):
        return
    support = directed[-1].get("_sound_support")
    if not support or CUES[support["tone"]] not in directed[-1]["direction"]:
        return
    import radio_address
    import radio_attunement
    import radio_breath_plan
    import radio_emotion
    import radio_habits

    startled, other, now = lines[i-2:i+1]
    room = now.get("space") or space
    if (now["speaker"] != startled["speaker"] or now["speaker"] == other["speaker"]
            or not room or room != (other.get("space") or space) or room in ("none", "telephone")
            or radio_address.listener(now, script["cast"], members) != other["speaker"]
            or not 0 <= other.get("pause_ms", 0) <= 700 or now.get("pause_ms", 0) < 0
            or now.get("perspective", "scene") != "scene" or now.get("action_frame") == "reported"
            or now.get("movement") not in (None, "none", "still") or radio_emotion._time_cut(now)
            or radio_habits.in_disguise(script, now) or radio_address._QUOTED.search(now["text"])
            or radio_address._REPORT.search(plain(now["text"])) or (now.get("rapport") or {}).get("stage") == "reserved"
            or any(now.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or any(now.get(k) for k in _BLOCK + ("sound_reaction", "sound_beat", "sound_reply", "emotion_arc",
                                                 "listening", "pace_turn", "phrase_intent", "rethink", "affection"))):
        return
    local = plain(radio_emotion._parts(now, script)[1])
    beat = beat or {}
    if (beat.get("stage") in ("held", "rise", "peak") or beat.get("source") == "exchange"
            or beat.get("emotion") not in (None, "fear", "worry", "surprise", "relief")
            or radio_emotion.MASK.search(local) or radio_attunement._DIRECTED.search(local)
            or radio_attunement._CONTRARY.search(local) or radio_breath_plan._RUSH.search(local)
            or re.search(r"\b(?:rol yap\w*|numara\w*|gibi|yalandan|kandir\w*|taklit\w*|gizle\w*)\b", local)):
        return
    # A promise alone is not a resolution. A fresh warning takes precedence.
    text = plain(now["text"])
    if (now.get("emotion_hold") or beat.get("unresolved") or now.get("emotion") in ("worry", "fear")
            or text in radio_emotion._WARNINGS or _STILL_UNSAFE.search(text)):
        return "alert"
    if (beat.get("stage") == "release" and beat.get("source") in ("script", "direction")
            and (now.get("emotion") == "relief" or radio_emotion.RELEASE.search(local))
            and len(text.split()) >= 2 and not re.search(r"[!?…]", now["text"])
            and not re.search(r"\b(?:ama|fakat|hala|gecmedi|rahatlama\w*|emin degil\w*)\b",
                              text+" "+local)):
        return "ease"


def freeze(script, scenes):
    """Record a decision only if it reached the final delivery."""
    if script.get("reassure_style") != STYLE:
        return
    for scene, group in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in group["lines"] for t in take.get("turns", [take]))
        lines = scene["lines"]
        for i, (line, turn) in enumerate(zip(lines, turns, strict=True)):
            line.pop("sound_support", None)
            note = turn.get("_sound_support")
            if note and CUES[note["tone"]] in turn["direction"]:
                line["sound_support"] = dict(note)
            if script.get("settle_style") == SETTLE_STYLE:
                line.pop("sound_settle", None)
                state = turn.get("_sound_settle")
                if i and state in AFTER and AFTER[state] in turn["direction"] and lines[i-1].get("sound_support"):
                    line["sound_settle"] = state


def handoff(rows, i):
    """Keep the two people, room and order intact on both sides of any timing edit."""
    import radio_shared_sound
    from radio_score import SR

    if i < 2:
        return False
    startled, other, row = rows[i-2:i+1]
    return (row["name"] == startled["name"] != other["name"] and row["scene"] == other["scene"]
            and row.get("space") == other.get("space") and row.get("space") not in (None, "none", "telephone")
            and 0 <= row["start_frame"]-other["end_frame"] <= .8*SR
            and row["start_frame"]-other["start_frame"] <= 5*SR
            and radio_shared_sound.clear_turn(rows, i)
            and not any(row.get(k) for k in ("_directed_motion", "_directed_cues", "projection",
                                             "physical_beat", "contact_response", "floor_turn", "listening"))
            and (row.get("motion") or {}).get("kind") in (None, "still")
            and all(row.get(k, "none") == "none" for k in ("before", "during", "after", "music_cue")))


def _source(rows, i, note, *, planned=False):
    """Validate the same chain before editing and again on the final clock."""
    import radio_shared_sound
    from radio_score import SR

    back = note.get("back")
    if type(back) is not int or back not in (1, 2) or back > i or note.get("tone") not in CUES:
        return
    row = rows[i]
    first, second = rows[i-back:i-back+2]
    if planned:
        window = first.get("_sound_window")
        if (not window or not 0 <= second["start_frame"]-window[1] <= 3.6*SR
                or not 0 <= second["start_frame"]-first["end_frame"] <= .8*SR):
            return
        beat, reply = first.get("_sound_beat") or {}, second.get("_sound_reply") or {}
    else:
        beat, reply = first.get("reaction") or {}, second.get("sound_reply") or {}
        if "_attention" not in first or reply.get("source_line") != first["line"]:
            return
    manner = reply.get("manner") if back == 1 else beat.get("manner")
    if (not beat.get("cut") or beat.get("slot") != "during"
            or not first.get("space") or first["space"] in ("none", "telephone")
            or beat.get("repeat") or reply.get("repeat")
            or manner != ("temkinli" if note["tone"] == "careful" else "soğukkanlı")
            or first.get("during") != beat.get("cue") or first["name"] == second["name"]
            or reply.get("alongside") != beat.get("manner")
            or row.get("contact_response") or row.get("floor_turn")
            or beat.get("cue") != note.get("cue") or reply.get("cue") != beat.get("cue")
            or not reply.get("alongside")
            or (back == 1 and beat.get("kind") != "startle")
            or (back == 2 and (reply.get("manner") != "kolay irkilir" or first["name"] != row["name"]))
            or any(r["scene"] != first["scene"] or r.get("space") != first.get("space")
                   or r.get("_directed_motion") or r.get("_directed_cues") or r.get("projection")
                   or (r.get("motion") or {}).get("kind") not in (None, "still")
                   or not radio_shared_sound.clear_turn(rows, j)
                   for j, r in enumerate(rows[i-back:i+1], i-back))):
        return
    if back == 2 and (not 0 <= row["start_frame"]-second["end_frame"] <= .8*SR
                      or row["start_frame"]-second["start_frame"] > 4*SR
                      or any(row.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))):
        return
    return first["line"]


def rests(script, rows, lines, base, gaps, timed_handoff):
    """Let a rushed first word wait for a moment, only inside verified digital silence."""
    import numpy as np
    import radio_breath
    import radio_shared_sound
    from radio_score import SR

    ms = SR//1000
    for i, line in enumerate(lines):
        if line.get("sound_settle") != "ease" or not handoff(rows, i):
            continue
        other, row = rows[i-1:i+1]
        support = lines[i-1].get("sound_support") or {}
        if (_source(rows, i-1, support, planned=True) is None
                or any(g.line == row["line"] for g in gaps)):
            continue
        span = timed_handoff(base, other, row, lines[i-1:i+1])
        if not span:
            continue
        left, right = span
        duration = right-left
        if (not 105*ms <= duration < 320*ms or np.max(abs(base[left:right])) >= .0001
                or any(g.left < right and left < g.right for g in gaps)
                or radio_breath.leading_air(base[row["start_frame"]:row["end_frame"]],
                                            radio_shared_sound.first_word(row))):
            continue
        speech = script["cast"][line["speaker"]].get("speech") or {}
        target = 315 + {"atik": -25, "ölçülü": 25}.get(speech.get("pace"), 0)
        extra = min(target*ms-duration, 90*ms)
        if extra >= 35*ms:
            yield row["line"], left, right, extra


def confirm(script, rows, lines):
    """Require the actual sound and the two identified listeners on the edited clock."""
    if script.get("reassure_style") != STYLE:
        return

    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        row.pop("sound_support", None)
        row.pop("sound_settle", None)
        if (script.get("settle_style") == SETTLE_STYLE and line.get("sound_settle") in AFTER
                and handoff(rows, i) and rows[i-1].get("sound_support")):
            previous = rows[i-1]
            row["sound_settle"] = dict(state=line["sound_settle"], from_line=previous["line"],
                                       source_line=previous["sound_support"]["source_line"])
        note = line.get("sound_support") or {}
        if note and (source := _source(rows, i, note)) is not None:
            row["sound_support"] = dict(note, source_line=source)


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
