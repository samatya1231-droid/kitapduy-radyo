"""Keep a playable exchange together and carry an actor's intention over a take boundary."""
import re

import radio_emotion
from radio_reaction import plain

STYLE = "scene-flow-v1"
REGISTER = "actor-register-v1"
SCENE_VOICE = "scene-voice-v1"

# Read only the local stage direction, never words being quoted in the script
# or an actor's permanent description. More specific coaching has priority.
_CUES = (
    ("worry", r"cekin\w*|tedirgin\w*|endise\w*|kaygi\w*|kusku\w*|kork\w*|suphe\w*|urk\w*"),
    ("resolve", r"sertles\w*|sertlestir\w*|ciddi\w*|uyar\w*|itiraz\w*|kararli\w*"),
    ("awe", r"hayran\w*|buyulen\w*|etkilend\w*"),
    ("surprise", r"hayret\w*|saskin\w*|sasil\w*|afalla\w*|inanama\w*"),
    ("ease", r"rahatla\w*|gevse\w*|ferahla\w*"),
    ("warm", r"ozlem\w*|sefkat\w*|icten\w*|sevgi\w*"),
    ("play", r"ovun\w*|sakani\w*|sakas\w*|takil\w*|gulumse\w*|gulmemek"),
    ("seek", r"merak\w*|ogrenmek|sorgula\w*|sirrini sor|anlamaya calis"),
)
_INTENTS = [(key, re.compile(r"\b(?:" + pattern + r")\b")) for key, pattern in _CUES]
_RESET = re.compile(r"\b(?:taklit|kiligin\w*|yasli gibi|sesini degistir|rol yap|baska ses|"
                    r"fisild\w*|haykir\w*|bagir\w*|duraksamadan|sozunu kes|beklemeden|"
                    r"bilerek bekle|uzun bir (?:es|ara)|susup|duygusuz|tekduze)\b")
_SPECIAL = ("_wait", "_interrupted", "_expressive", "_identity_protected", "_response", "_handoff",
            "_entrance", "_reply_shape", "_effort", "_rethink", "_shared_smile", "_smile", "_preparing",
            "turn_return", "projection", "movement", "perception", "physical_beat", "listening",
            "sound_reply", "sound_beat", "undertone", "subtext", "pace_turn", "trust", "private_exchange",
            "hurt", "rapport", "impulse", "affection", "insight", "reply_preparation", "gaze", "face")


def intent(local):
    cue = plain(local)
    if (_RESET.search(cue)
            or re.search(r"\b(?:duyurma\w*|belli etme\w*|gizle(?!meden|me\b)\w*|sakla(?!madan|ma\b)\w*|"
                         r"yansitma\w*|oynama|taklit etme|"
                         r"korkma|cekinme|kusku duyma|saka yapma|hos gor|karsindakinin|sesindeki)\b", cue)):
        return None
    if re.search(r"\b(?:(?:suphe|kusku|tereddut) birakma|sakanin bittigini|alayi birak|"
                 r"gulumsemen silinsin|gulumsemeyi birak)\b", cue):
        return "resolve"
    return next((key for key, pattern in _INTENTS if pattern.search(cue)), None)


def _scene(line):
    return (line["speaker"] != "N" and line.get("perspective", "scene") == "scene"
            and line.get("action_frame") != "reported" and line.get("space") != "telephone")


def _free(line):
    return (_scene(line) and not any(line.get(k) for k in _SPECIAL)
            and line.get("emotion") in (None, "", "neutral"))


def _ask(line):
    return line["text"].rstrip(" ”»’\"").endswith("?")


def _link(a, b, cast):
    """Cost of breaking the pair. None means a mandatory cut."""
    if (not (_scene(a) and _scene(b)) or a["speaker"] == b["speaker"]
            or not {a["speaker"], b["speaker"]} <= cast
            or a.get("after", "none") != "none" or b.get("before", "none") != "none"
            or a["pause_ms"] < 0):
        return None
    if a["pause_ms"] > 400:
        # A slightly longer beat after a short question is often the entire
        # exchange. Never absorb a scripted wait, a sound event or an entrance.
        if (a["pause_ms"] > 460 or not _ask(a) or not (_free(a) and _free(b))
                or any(t.get("during", "none") != "none" or t.get("music_cue", "none") != "none"
                       or _RESET.search(plain(t["direction"])) for t in (a, b))
                or len(a["text"].split()) > 6 or len(b["text"].split()) > 4):
            return None
    if ((a.get("_offer_sentence") and a["_offer_sentence"] == b.get("_finish_sentence"))
            or a.get("_smile") and b.get("_shared_smile")
            or b.get("_handoff") or b.get("_response") or b.get("perception")):
        return 80
    if _ask(a):
        return 16 if len(b["text"].split()) <= 6 else 10
    return 5 if b["text"].endswith(("!", "…")) else 1


def regroup(takes, cast, joint):
    """Choose boundaries over the whole scene. Keep current cuts on a tie.

    Rank by number of requests, cost of splitting reactions, solo turns, then
    changes to the original plan. Never cut an existing special exchange.
    """
    lines, cuts = [], set()
    for take in takes:
        lines.extend(take.get("turns", [take]))
        cuts.add(len(lines))
    n = len(lines)
    costs = [None] + [_link(a, b, cast) for a, b in zip(lines, lines[1:])] + [None]
    best = {n: ((0, 0, 0, 0), n)}
    for i in reversed(range(n)):
        if i and i not in cuts and (costs[i] == 80 or not _free(lines[i]) or not _free(lines[i-1])):
            continue
        options = []
        size = 0
        for j in range(i+1, min(i+6, n)+1):
            size += len(lines[j-1]["text"]) + int(j > i+1)
            if (size > 450 or (j > i+1 and costs[j-1] is None)
                    or (j > i+2 and lines[j-1]["speaker"] != lines[j-3]["speaker"])):
                break
            if j in best:
                count, loss, singles, changes = best[j][0]
                options.append(((count+1, loss+(costs[j] or 0), singles+(j == i+1), changes+(j not in cuts)), j))
        if options:
            best[i] = min(options)
    if 0 not in best or best[0][0][0] > len(takes):
        return takes
    i, result = 0, []
    while i < n:
        j = best[i][1]
        result.append(joint(lines[i:j]) if j > i+1 else lines[i])
        i = j
    return result

# Play the pivot, not two unrelated emotions. No character names or previous
# dialogue enter the spoken text. Each cue is short enough to remain intact.
_PIVOTS = {
    ("surprise", "awe"): "Şaşkınlık nefeste kalsın, hayranlığı vurguda ver.",
    ("awe", "seek"): "Hayranlığın sürsün, son sözde işin aslını ara.",
    ("awe", "worry"): "Hayranlık çekilirken kaygı son hecede duyulsun.",
    ("play", "resolve"): "Gülümsemen silinirken ritmi sıkılaştır.",
    ("seek", "worry"): "Merakın son söze doğru kaygıya dönsün.",
    ("worry", "resolve"): "Kaygın ilk seste kalsın, sonra kararlı ol.",
    ("worry", "ease"): "Girişteki gerginlik konuşurken çözülsün.",
    ("resolve", "warm"): "Başta ölçünü koru, sesin cümle içinde ısınsın.",
    ("worry", "warm"): "Kaygını hemen atma, sonlara doğru yumuşa.",
    ("resolve", "worry"): "Kararlılığın altından kaygın duyulsun.",
}
_RETURN = {
    "worry": "Kaygını baştan oynama, nefesinde sürsün.",
    "resolve": "Önceki kararlılığını aynı perdede sürdür.",
    "play": "Gülümsemenin izi sesinde kalsın.",
    "seek": "Aynı merakla devam et, son ayrıntıya yaslan.",
    "warm": "İlk sıcaklığı koru, vurguyu tekrarlama.",
}
_HEARD = {
    "worry": "Tedirginliğini sez, cevaba yumuşak gir.",
    "resolve": "Kararlılığını duy, taklit etmeden karşıla.",
    "play": "Sesindeki şakayı yakala, kendi tonunda kal.",
    "surprise": "Şaşkınlığını fark et, ona dönerek karşıla.",
    "ease": "Rahatladığını duyup ritmini biraz gevşet.",
}
_READY = re.compile(r"\b(?:dur|hayir|dikkat|yapma|hemen|sus|kos|acele|bekle)\b")


def _cue(now, own, heard, held, question):
    if (own, now) in _PIVOTS:
        return "pivot", _PIVOTS[own, now]
    if own and own == now and own in _RETURN:
        return "carry", _RETURN[own]
    if now in ("worry", "resolve", "awe", "surprise"):
        return "ground", "Perdeni koru, değişimi soluk ve vurguda ver."
    if heard in _HEARD and now is None:
        return "listen", _HEARD[heard]
    if held and question and not now:
        return "answer", "Sorunun bittiği yerden doğal tonunla gir."
    if held and own in _RETURN and not now:
        return "carry", _RETURN[own]
    return None


def direct(takes, scene, script, originals, beats):
    """Only carry state along a heard exchange, never across a change of partner."""
    if scene.get("space") == "telephone":
        return
    from radio_delivery import _VOICE
    from radio_address import listener
    last = {}
    partner = None
    members = {t["speaker"] for t in originals if _scene(t)}
    spoken = []
    for k, take in enumerate(takes):
        spoken.extend((k, t) for t in take.get("turns", [take]))
    for i, ((group, turn), original, beat) in enumerate(zip(spoken, originals, beats, strict=True)):
        actor = turn["speaker"]
        if not _scene(original):
            # A very short live aside can carry a look or an unfinished laugh,
            # never its narrator voice. A time jump resets the entire exchange.
            if (original.get("perspective") != "narration" or original.get("action_frame") == "reported"
                    or len(turn["text"].split()) > 14 or turn.get("pause_ms", 0) > 600
                    or re.search(r"\b(?:sonra|ertesi|sabah|aksam|yil|saat|gun|ay)\b", plain(turn["text"]))):
                last.clear()
                partner = None
            continue
        local = radio_emotion._parts(original, script)[1]
        before = spoken[i-1][1] if i else None
        if (original.get("pause_ms", 0) < 0 or _RESET.search(plain(local))
                or (before and (not 0 <= before.get("pause_ms", 0) <= 700
                                or before.get("after", "none") != "none"))
                or original.get("before", "none") != "none"):
            last.clear()
            partner = None
            continue
        if partner is not None and actor not in last and len(last) >= 2:
            last.clear()
            partner = None
        if partner == actor:
            last.clear()
            partner = None
        previous = last.get(actor)
        heard = last.get(partner) if partner and partner != actor else None
        own = previous[0] if previous else None
        now = intent(local) if _free(turn) and not beat else None
        prior_partner = partner
        last[actor] = (now, group, i)
        partner = actor
        if (not _free(turn) or beat or not heard or not before
                or _READY.match(plain(turn["text"]))
                or _VOICE not in turn["direction"]):
            continue
        # Never infer a listener among three people. A dialogue can resume
        # once the returning pair is unambiguous.
        if (prior_partner != before["speaker"] or not _scene(before)
                or (len(members) > 2 and (
                    listener(original, script.get("cast") or {}, members) != prior_partner
                    or listener(originals[i-1], script.get("cast") or {}, members) != actor))):
            continue
        new_take = heard[1] != group or (previous is not None and previous[1] != group)
        # A solo repair must receive exactly the same cue as the joint take.
        # Infer a held beat from the script, never the number of requests.
        held = before.get("pause_ms", 0) > 400
        selected = _cue(now, own, heard[0], held, _ask(before))
        if not selected:
            continue
        kind, cue = selected
        if (kind not in ("pivot", "carry") or not now) and (
                not _free(spoken[heard[2]][1]) or beats[heard[2]]):
            continue
        if kind == "listen" and "Son vurguyu sıcak bırak." in turn["direction"]:
            continue
        # Replace only the neutral identity reminder. Keep the actor card,
        # fully played stage directions and pronunciation guidance verbatim.
        for reminder in (_VOICE, "Tını, yaş ve aksan sabit."):
            candidate = turn["direction"].replace(_VOICE, reminder+" "+cue, 1)
            if len(candidate) <= 250:
                turn["direction"] = candidate
                turn["_scene_flow"] = dict(kind=kind, across=bool(new_take), partner=heard[2]+1,
                                            own=previous[2]+1 if previous else None)
                break


def keep_voice(takes, scene, script, originals, beats):
    """Use the very same actor instruction in a joint take and a solo retry."""
    if script.get("register_style") != REGISTER or scene.get("space") == "telephone":
        return
    from radio_delivery import _VOICE, intentional, disguised

    turns = (t for take in takes for t in take.get("turns", [take]))
    for turn, source, beat in zip(turns, originals, beats, strict=True):
        local = source.get("direction", "")
        if (not _scene(source) or intentional(local) or disguised(local)
                or turn.get("_identity_protected") or turn.get("_effort")
                or source.get("projection") or source.get("physical_beat")):
            continue
        change = turn.get("_scene_flow") or {}
        if not (change or beat or turn.get("_expressive") or source.get("undertone")
                or source.get("emotion") not in (None, "", "neutral")):
            continue
        # The long version keeps the usual age/accent line. Do not truncate
        # names, diction or a more specific emotional instruction to fit.
        direction = turn["direction"]
        if "Perdeni koru" in direction or "aynı perdede" in direction:
            continue
        for reminder in (_VOICE, "Tını, yaş ve aksan sabit."):
            if reminder not in direction:
                continue
            for note in ("Kendi ses aralığında kal, duyguyu vurguyla ver.", "Ana perdeni koru."):
                candidate = direction.replace(reminder, reminder + " " + note, 1)
                if len(candidate) <= 250:
                    turn["direction"] = candidate
                    break
            break


def carry_voices(script, scenes):
    """Give recurring roles the same playable starting register on independent calls."""
    if script.get("scene_voice_style") != SCENE_VOICE or len(scenes) < 2:
        return
    from radio_delivery import _VOICE, disguised, intentional
    from radio_habits import in_disguise

    appearances = {}
    entries = []
    for index, (scene, group) in enumerate(zip(script["scenes"], scenes, strict=True)):
        turns = (turn for take in group["lines"] for turn in take.get("turns", [take]))
        entered = set()
        for line, turn in zip(scene["lines"], turns, strict=True):
            mode = "narration" if line["speaker"] == "N" else line.get("perspective") or "scene"
            key = line["speaker"], line.get("character"), mode
            local = line.get("direction", "")
            if (mode not in ("scene", "narration") or key in entered
                    or (line.get("space") or scene.get("space")) == "telephone"
                    or line.get("action_frame") == "reported" or intentional(local)
                    or disguised(local) or in_disguise(script, line)
                    or any(line.get(k) for k in ("physical_beat", "projection", "sound_beat"))
                    or any(turn.get(k) for k in ("_identity_protected", "_effort", "_interrupted"))):
                continue
            appearances.setdefault(key, set()).add(index)
            entered.add(key)
            entries.append((key, turn))
    for key, turn in entries:
        if len(appearances[key]) < 2:
            continue
        direction = turn["direction"]
        if re.search(r"\b(?:perde\w*|ses aralig\w*|tiz\w*|pes\w*)\b", plain(direction)):
            continue
        # Every call gets the actor card itself. A TTS call cannot hear a previous take.
        cue = "Kendi doğal ses perdenle başla."
        if key[2] == "narration":
            cue = "Doğal anlatım tonunla başla."
        if cue in direction:
            continue
        candidate = (direction.replace(_VOICE, _VOICE + " " + cue, 1)
                     if _VOICE in direction else direction + " " + cue)
        if len(candidate) > 250 and _VOICE in direction:
            # Keep specific pronunciation and acting notes intact on crowded cards.
            candidate = direction.replace(_VOICE, "Tını, yaş ve aksan sabit. " + cue, 1)
        if len(candidate) <= 250:
            turn["direction"] = candidate


def freeze(script, scenes):
    """Save only stage decisions that fit the final prompt. Indices are local to the scene."""
    if script.get("scene_flow_style") != STYLE:
        return
    for scene, recording in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recording["lines"] for t in take.get("turns", [take]))
        notes = {}
        for i, turn in enumerate(turns, 1):
            if turn.get("_scene_flow"):
                notes[str(i)] = dict(turn["_scene_flow"])
        if notes:
            scene["scene_flow"] = recording["scene_flow"] = notes
        else:
            scene.pop("scene_flow", None)
            recording.pop("scene_flow", None)


def review(rows, script):
    """Compare the same actor on the final timeline, without promoting an estimate to a retake."""
    from math import isfinite, log2
    from radio_score import SR

    decisions = changes = 0
    examples = []
    start = 0
    for scene in script["scenes"]:
        lines = scene["lines"]
        group = rows[start:start+len(lines)]
        notes = scene.get("scene_flow", {}) if script.get("scene_flow_style") == STYLE else {}
        last = {}
        for i, current in enumerate(group):
            note = notes.get(str(i+1)) if isinstance(notes, dict) else None
            if not isinstance(note, dict):
                note = {}
            if note:
                decisions += 1
                changes += bool(note.get("across"))
            if current["mode"] != "scene":
                if (current["mode"] != "narration" or current.get("words", 0) > 14
                        or current.get("action_frame") == "reported"):
                    last.clear()
                continue
            name = current["name"]
            j = last.get(name)
            last[name] = i
            if j is None or not 2 <= i-j <= 3:
                continue
            prior = group[j]
            dialogue = [r for r in group[j:i+1] if r["mode"] == "scene"]
            if (len(dialogue) != 3 or dialogue[1]["name"] == name
                    or any(r.get("space") != current.get("space") or r.get("space") == "telephone"
                           or r.get("_overlap") or r.get("_disguise") or r.get("_projected")
                           or r.get("action_frame") == "reported" for r in dialogue)
                    or not 0 <= current["start_frame"]-prior["end_frame"] <= 24*SR):
                continue
            across = prior["group"] != current["group"]
            estimated = any(r["boundary"] == "tahmini" for r in (prior, current))
            pitches = [(r.get("measure") or {}).get("pitch") for r in (prior, current)]
            delta = None
            if (not estimated and all(r.get("words", 0) >= 4 for r in (prior, current))
                    and all(p and p > 0 and isfinite(p) for p in pitches)):
                delta = round(12*log2(pitches[1]/pitches[0]), 1)
            matched = (current.get("correction") or {}).get("reference") == "diyalog"
            if not note and not matched and not (delta and abs(delta) >= 4):
                continue
            kind = note.get("kind") or ("ground" if matched else None)
            examples.append(dict(anchor=prior["line"], line=current["line"], kind=kind,
                                 across=across, estimated=estimated, dry_shift=delta))
        start += len(lines)
    return dict(directed=decisions, linked=changes, examples=examples)
