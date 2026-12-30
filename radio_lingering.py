"""Let an actor change the subject before their voice has quite recovered."""
import re

from radio_reaction import plain

STYLE = "everyday-v1"
TAG = "routine"

# Distinct, playable notes across the actor's own next two mundane turns.
CUES = {
    "hurt": ("İlk söze biraz mesafeli gir. Günlük işine dönerken kırgınlığın sezilsin.",
             "Mesafe ilk hecede azıcık kalsın. Sonra kendi ritmine dön."),
    "sorrow": ("İlk vurguda hüznün duyulsun. İşine dönerken sözün açılsın.",
               "Hüzün ilk sözde hafifçe sezilsin, gerisi doğal aksın."),
    "shame": ("Mahcubiyetinle söze çekinerek gir. Son heceyi net bırak.",
              "İlk hecede biraz çekinip bildiğin rahatlığa dön."),
    "anger": ("İlk vurguda azıcık sertlik kalsın. Cümleyi yumuşatarak bitir.",
              "Sertlik ilk hecede çözülüp gitsin. Olağan hızında sürdür."),
    "fear": ("Korkudan kalan gerginlik ilk sözde duyulsun. Nefesin düzelsin.",
             "Nefesini toparlayıp kendi ritminde sürdür."),
    "worry": ("Aklın hâlâ orada. İlk sözde hafif kaygı duyulsun, sonra toparlan.",
              "Kaygı ilk vurguda azıcık kalsın. Sonrası rahat aksın."),
    "joy": ("Gülümsemen ilk kelimeye taşsın. Gündelik işine dönerken durul.",
            "İlk hecede hafif bir sıcaklık kalsın. Olağan ritmine dön."),
}
STRENGTH = (.48, .17)
_DAILY = re.compile(
    r"(?:(?:bir |biraz |sana |size |bir bardak |bir fincan )?(?:cay|kahve|su|yemek|corba) "
    r"(?:ister misin(?:iz)?|icer misin(?:iz)?|koyayim mi|alayim mi|hazir mi|hazir|kaldi mi)|"
    r"(?:bana )?(?:tuzu|ekmegi|suyu|bardagi|kasigi|sekeri|cantami|paltomu) "
    r"(?:uzatir misin(?:iz)?|verir misin(?:iz)?|getirir misin(?:iz)?|gordun mu)|"
    r"(?:tuz|seker|anahtarlar|anahtarim|bardaklar|cantam|paltom|ekmek|sut) (?:nerede|kaldi mi|var mi)|"
    r"(?:kapiyi|pencereyi|perdeyi|isigi) (?:ac|kapat)(?:ayim mi|ir misin|ar misin)|"
    r"saat kac|(?:otobus|tren|vapur) (?:kacta|saat kacta|ne zaman kalkiyor))")
_ANSWER = re.compile(r"(?:(?:evet |hayir )?(?:olur(?: sag ol| lutfen| tesekkurler)?|lutfen|sag ol|"
                     r"tesekkurler|tesekkur ederim|"
                     r"bir tane|az olsun|sekersiz|sade|istemem|kaldi|kalmadi|yok|var|orada|burada|"
                     r"mutfakta|dolapta|masada|masanin ustunde|(?:ust |alt )?rafta|hemen getiriyorum)|evet|hayir)")
_PROTECTED = ("listening", "trust", "trust_change", "knowledge", "insight", "subtext", "undertone",
              "perception", "projection", "physical_beat", "physical_state", "emotion_hold", "emotion_arc",
              "focus_word", "word_focus", "sound_reply", "sound_beat", "pace_turn", "turn_return", "affection",
              "rethink", "hesitation_after", "influence", "heard_request", "tone_repair")
_OTHER_READING = ("_wait", "_entrance", "_interrupted", "_handoff", "_yield_floor", "_identity_protected",
                  "_finish_sentence", "_offer_sentence", "word_focus", "_rethink", "_hurt",
                  "_pair_hint", "_pair_answer", "_tone_repair", "_influence", "_ambient", "_rapport")
_CONFLICT = re.compile(r"\b(?:alay\w*|saka\w*|itiraf\w*|ciglik\w*|acele\w*|tehdit\w*|"
                       r"sakinles\w*|tehlike\w*|yardim\w*|kos|unut\w*|baris\w*|affet\w*|ozur\w*)\b")
_REGRET = re.compile(r"\b(?:nasil unuttum ben|keske (?:seni )?arasaydim|benim hatam|mahcubum)$")


def _routine(line, previous, script):
    from radio_emotion import MASK, _parts
    from radio_turns import WAIT, CUT, FAST

    text = plain(line["text"])
    cue = plain(_parts(line, script)[1])
    if (not text or len(text.split()) > 12 or line["text"].rstrip().endswith(("!", "…", "...", "—"))
            or line.get("emotion") or line.get("reply_intent") not in (None, TAG)
            or any(line.get(k) for k in _PROTECTED) or any(
                line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or any(pattern.search(cue) for pattern in (MASK, WAIT, CUT, FAST, _CONFLICT))
            or re.search(r"\b(?:duygusuz|tepkisiz|neseyle|espri\w*|sarkastik|taklit\w*)\b", cue)
            # "Bir bardak alayım" is an offer, not an instruction to mock the listener.
            or _CONFLICT.search(re.sub(r"\balayim\b", "", text))):
        return False
    return bool(line.get("reply_intent") == TAG or _DAILY.fullmatch(text) or previous and _ANSWER.fullmatch(text))


def _plan(script, scene, lines, beats, played, members):
    """Index a feeling by speaker, not by the last voice heard or the number of lines."""
    import radio_emotion
    import radio_hurt

    states = {}
    conversation = previous = None
    for i, (line, beat, turn) in enumerate(zip(lines, beats, played, strict=True)):
        pair = radio_hurt.direct_pair(script, scene, line, members, line.get("action_frame"))
        if (not pair or radio_emotion._time_cut(line) or line.get("pause_ms", 0) < 0
                or line.get("space") == "none"):
            states.clear()
            conversation = previous = None
            continue
        if conversation != set(pair):
            states.clear()
            conversation, previous = set(pair), None
        slot, partner = pair
        beat = beat or {}
        mood = beat.get("emotion")
        hurt = (line.get("hurt") or {}).get("phase")
        repair = turn.get("_tone_repair")
        if repair:
            # The speaker before this reply revealed the actual feeling.
            actual = {"hurt_anger": "hurt", "fear_anger": "fear", "worry_blame": "worry",
                      "fear_distance": "fear"}.get(repair["kind"])
            if actual:
                states[partner] = (actual, i-1, 0)
            if _REGRET.search(plain(line["text"])):
                states[slot] = ("shame", i, 0)
            else:
                states.pop(slot, None)
        elif hurt == "onset" and turn.get("_hurt") == "onset":
            states[slot] = ("hurt", i, 0)
        elif (line.get("emotion") in ("neutral", "relief") or beat.get("unresolved")
              or beat.get("stage") in ("held", "release") or hurt in ("accepted", "ease", "declined")):
            states.pop(slot, None)
        elif beat.get("source") in ("script", "direction", "news") and mood in CUES:
            states[slot] = (mood, i, 0)
        elif beat and (beat.get("source") != "memory" or beat.get("stage") != "carry"):
            states.pop(slot, None)

        everyday = _routine(line, previous == partner, script)
        previous = slot if everyday else None
        if slot not in states:
            continue
        feeling, origin, step = states[slot]
        if not everyday:
            if step or i-origin > 2:
                states.pop(slot)
            continue
        if (origin >= i or (not step and i-origin > 4) or (beat and mood != feeling)
                or (hurt and hurt != "held")):
            states.pop(slot, None)
            continue
        # After the fade, don't revive a longer generic sorrow/anger curve on
        # the next everyday line. There is no effect to apply without a beat.
        if step == 2 and not beat:
            states.pop(slot)
            continue
        states[slot] = (feeling, origin, min(2, step+1))
        yield i, {"feeling": feeling, "origin": origin+1, "step": step+1, "speaker": slot, "partner": partner}


def direct(script, scene, originals, turns, beats, members):
    if script.get("lingering_style") != STYLE or scene.get("space") in ("none", "telephone"):
        return
    import radio_delivery

    for i, mark in _plan(script, scene, originals, beats, turns, members):
        original, turn = originals[i], turns[i]
        if script.get("lingering_locked") and original.get("lingering") != mark:
            continue
        if any(turn.get(k) for k in _OTHER_READING):
            continue
        # Keep the emotion across a change of subject. Only the optional
        # emphasis on a new fact can yield to it, never a dramatic reading.
        if turn.get("_reply_shape") not in (None, "time_answer", "place_answer", "choice_answer"):
            continue
        # A mundane reply after a confession is not a second confession.
        if turn.get("_response") and not (turn["_response"] == "admit" and mark["feeling"] == "shame"):
            continue
        step = mark["step"]
        cue = CUES[mark["feeling"]][step-1] if step <= 2 else "Kendi ritminde gündelik söyle."
        direction = radio_delivery.everyday(original, script, cue, serious=step <= 2 and mark["feeling"] != "joy")
        if direction:
            turn.pop("_response", None)
            turn.pop("_reply_shape", None)
            turn.update(direction=direction, _lingering=mark, _expressive=True)


def freeze(script, scenes):
    if script.get("lingering_style") != STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recorded["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("lingering", None)
            if turn.get("_lingering"):
                line["lingering"] = dict(turn["_lingering"])
    script["lingering_locked"] = True


def mark(script, rows):
    """Only replay a recorded reading on the same actor and conversational beat."""
    if script.get("lingering_style") != STYLE or not script.get("lingering_locked"):
        return
    import radio_context

    offset = 0
    for scene in script["scenes"]:
        frames = radio_context.frames({"scenes": [scene]})
        lines = [dict(t, action_frame=f) for t, f in zip(scene["lines"], frames, strict=True)]
        group = rows[offset:offset+len(lines)]
        offset += len(lines)
        if scene.get("space") in ("none", "telephone") or not any(t.get("lingering") for t in lines):
            continue
        members = {t["speaker"] for t in lines if t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
        played = [{"_tone_repair": r.get("tone_repair"),
                   "_hurt": "onset" if (l.get("hurt") or {}).get("played") else None}
                  for l, r in zip(lines, group, strict=True)]
        beats = [r.get("acting") for r in group]
        for i, note in _plan(script, scene, lines, beats, played, members):
            row = group[i]
            if (note != lines[i].get("lingering") or row.get("mode") != "scene"
                    or row.get("name") != lines[i].get("character") or row.get("_overlap")
                    or row.get("reply_alignment") == "uncertain" or row.get("action_frame") == "reported"):
                continue
            step = note["step"]
            if step == 3:
                row.pop("acting", None)
                continue
            kind = note["feeling"]
            row["lingering"] = dict(note, origin=group[note["origin"]-1]["line"])
            row["acting"] = dict(emotion="sorrow" if kind == "hurt" else kind, stage="carry",
                                 source="memory", strength=STRENGTH[step-1], replies=step,
                                 lingering=kind, from_line=row["lingering"]["origin"])
