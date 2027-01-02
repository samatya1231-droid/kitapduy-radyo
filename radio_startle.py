"""React to an audible, unexpected cue once. Never infer an impact from spoken words."""
import re

import radio_context
import radio_habits
import radio_sound_memory as memory
import radio_wordmarks
from radio_reaction import plain

LEGACY_STYLE = "sound-reaction-v1"
STYLE = "sound-reaction-v2"
ATTENTION_STYLE = "attention-return-v1"
REFOCUS_STYLE = "listener-return-v1"
RETURN_STYLE = "sound-return-v1"
SHARED_STYLE = "shared-sound-v1"
SIDES = ("left", "right")
KINDS = ("natural", "listen", "startle", "none")
NAMES = {"knock": "Kapı vuruşu", "glass_break": "Cam kırılması", "thunder": "Gök gürültüsü"}
BACKGROUND = {"train": "Yaklaşan tren", "bell": "Zil", "telephone": "Çalan telefon",
              "elevator_ding": "Asansör zili"}
SOURCES = {**NAMES, **BACKGROUND}
_HEAR = {"train": "trene", "bell": "zile", "telephone": "telefona", "elevator_ding": "zile"}
LABELS = {"listen": "Kulak kesiliyor", "startle": "İrkilip toparlanıyor"}
GUIDE = (
    "\nYalnız kaynakta o anda duyulan beklenmedik ses için tepki yaz. Kapı vuruşu knock, cam kırılması "
    "glass_break, gök gürültüsü thunder. Bardak bırakmak glass_set. Sesi bir kez yerleştir. "
    "Ses konuşanın dikkatini bir an dağıtırsa aynı replikte during kullan. Sözü doğal bir durakta "
    "böl, attention_after alanına duraktan hemen önceki tek sözcüğü noktalamasız yaz. "
    "Örneğin 'Zarfı çekmeceye bıraktım. Sabah alırsın.' için attention_after=bıraktım. "
    "Kişi kısaca sese yönelip önceki duygusuyla aynı düşünceyi sürdürsün. Repliği ikiye ayırma. "
    "Yalnız bu esnada gerçekten duyulan sesin yönü kaynakta belliyse sound_side=left veya right yaz. "
    "Kapı vuruşunun konumu sabit, yönünü boş bırak. Ayrıca hareket, efekt veya açıklama ekleme. "
    "Beklenmedik sesi duyan oyuncuya sound_reaction=natural ver, speech.surprise özelliğini gözet. "
    "Kaynak o anda özellikle dinlediğini veya irkildiğini söylüyorsa listen veya startle ile belirt. "
    "Aynı sesi karşısındaki de duyduysa hemen gelen cevabına da sound_reaction=natural ver. "
    "Her oyuncu kendi speech.surprise özelliğine göre davransın. Sesi, soluğu veya sözü tekrarlama. "
    "Kaynakta biri diğerinin irkildiğini fark edip yatıştırıyorsa ancak o zaman ilk uygun cevabının "
    "direction alanına 'Güven ver.' yaz. Teselli sözü uydurma. "
    "Sonraki sözde irkilen kişi gerçekten rahatladıysa emotion=relief seç. Yalnız teselli duyması yetmez. "
    "Tehlike sürüyorsa kaygıyı veya korkuyu emotion_hold ile koru. "
    "Tepki aynı repliğin during sesine, before=knock vuruşuna veya önceki repliğin after sesine bağlıdır. "
    "Tepki vermeyen veya duymayan kişiye none yaz. Sesi çıkaran kişiye, anıya veya rutin bir sese "
    "tepki ekleme. Diğer durumlarda null bırak." + memory.GUIDE +
    "\nKarşılıklı konuşmada oyuncu dikkatini gerçekten kısa süre çevredeki sese verip aynı düşünceye "
    "dönüyorsa during=train (garda yaklaşan tren), bell, telephone veya elevator_ding ile birlikte "
    "attention_after ve sound_reaction=natural kullan. Özellikle dinliyorsa sound_reaction=listen seç. "
    "Cümle arasında tek durak seç. İlk sözü tekrarlatma. "
    "Bir mekânda bulunmak, bir sesten bahsetmek veya sesi bizzat çıkarmak yeterli değildir."
)
_NO = re.compile(r"\b(?:aldirma\w*|umursama\w*|irkilme\w*|duraksama\w*|tepki verme\w*|"
                 r"istifini bozma\w*|ara vermeden|hic durmadan|sesini degistirme|beklenen|"
                 r"bekledigin|taklit\w*|sanki|gibi|hatirla\w*|hayal\w*|fisild\w*)\b")
_SELF = re.compile(r"\b(?:kapiyi caldim|kapiya vurdum|cami kirdim|bardagi kirdim|"
                   r"kapiya vur(?:arak|up)?|kapiyi cal(?:arak|ip)?|cami kir(?:arak|ip)?)\b")
_LISTEN = re.compile(r"\b(?:kulak kesil\w*|sese don\w*|kapiya don\w*|sesi dinle\w*|ansizin|birdenbire)\b")
_STARTLE = re.compile(r"\b(?:irkil\w*|saskinlikla sicra|urper\w*)\b")
_CALM = re.compile(r"\b(?:sogukkanli(?:ligini koru|ca)?|sakin kal|sakinligini koru|telaslanmadan)\b")
_AWAY = re.compile(r"\b(?:duymadi\w*|duymadan|duymuyor\w*|sagir|kulaklarini kapat\w*|"
                   r"(?:disaridan|uzaktan|yan odadan|kapinin (?:ardindan|otesinden)) "
                   r"(?:seslen|konus|cevap)\w*|iceri (?:gir\w*|gel\w*))\b")
_SELF_SIGNAL = re.compile(
    r"\b(?:zile bas\w*|zili (?:cal|salla)\w*|telefonu (?:ac|kapat|kaldir)\w*|"
    r"numarayi cevir\w*|asansoru cagir\w*|sese aldirma\w*)\b")
_CUES = {
    ("listen", True): "İki cümle arasında bir an dinle, sonra kaldığın yerden sürdür.",
    ("startle", True): "Durakta hafif irkil, sonraki söze şaşkın girip toparlan.",
    ("listen", False): "Bir an kulak kesil, dikkatini toplayıp konuş.",
    ("startle", False): "Bir an irkil, ilk söze şaşkın girip hemen toparlan.",
}
# During a line, entering after a sound, and replying to the other actor.
# A reply carries the feeling without performing the initial impact again.
_READINGS = {
    "soğukkanlı": ("Durakta sesi tart, sakin ve net sürdür.",
                   "Sesi fark et, sakince söze gir.",
                   "Sesi duydun. Telaşsız, net cevap ver."),
    "temkinli": ("Durakta dinle, sonraki sözü tartarak söyle.",
                 "Önce dinle, ilk sözü dikkatle seç.",
                 "Hâlâ dinlerken temkinli cevap ver."),
    "kolay irkilir": ("Durakta hafif irkil, ilk sözde toparlan.",
                      "Bir an irkil, ilk söze girerken toparlan.",
                      "İlk sözde ürküntünün izi kalsın, sonra toparlan."),
}
_SHARED_REPLY = {
    "soğukkanlı": "Sesi duydun. Olağan ritminle, sakin cevap ver.",
    "temkinli": "Hâlâ dinliyorsun. İlk sözü temkinli tart, sonra akıcı konuş.",
    "kolay irkilir": "Az önce irkildin. İzini ilk hecede duyur, yeniden irkilme.",
}
TRAITS = {"soğukkanlı": "Sakin kalıyor", "temkinli": "Dikkatle dinliyor", "kolay irkilir": "İrkilip toparlanıyor"}
REPLIES = {"soğukkanlı": "Sakin cevap", "temkinli": "Temkinli cevap", "kolay irkilir": "Ürkek başlangıç"}


def label(beat):
    if beat.get("side") in SIDES and not beat.get("repeat"):
        import radio_emotion

        side = "Sola" if beat["side"] == "left" else "Sağa"
        mood = beat.get("continuation")
        detail = {"held": "Duygusunu saklıyor", "ease": "Yumuşayarak sürdürüyor"}.get(mood, "")
        if mood in radio_emotion.FEELING:
            detail = radio_emotion.FEELING[mood][0] + " sürüyor"
        manner = TRAITS.get(beat.get("manner"))
        title = side + " yönelip sözünü sürdürüyor"
        return " · ".join(part for part in (title, manner, detail) if part)
    if beat.get("refocus") and not beat.get("repeat"):
        return "Sesi dinleyip karşısındakine dönüyor"
    title = TRAITS.get(beat.get("manner"), LABELS.get(beat.get("kind"), ""))
    title = memory.LABELS.get(beat.get("repeat", {}).get("reading"), title)
    return title + " · Sözüne dönüyor" if beat.get("cut") else title


def reply_label(reply):
    title = memory.LABELS.get(reply.get("repeat", {}).get("reading"), REPLIES.get(reply.get("manner"), ""))
    return "Kısa soluk · " + title if reply.get("catch_ms") else title


_BREAK = re.compile(r"(?<![\w'’])([^\W\d_]{2,30})[.!?…;,]+\s+(?=\w)")
_ABBREVIATIONS = {"dr", "prof", "doç", "vb", "vs", "av", "sn", "no", "örn", "bkz", "mah", "sok"}


_TURKISH_CASE = str.maketrans("Iİ", "ıi")


def _key(word):
    return word.translate(_TURKISH_CASE).lower()


def _anchor(line):
    """Only use an actual clause boundary. The prompt never echoes free-form writer input."""
    text = line["text"]
    hint = line.get("attention_after")
    if hint is not None and (not isinstance(hint, str) or not re.fullmatch(r"[^\W\d_]{2,30}", hint)):
        return
    matches = [m for m in _BREAK.finditer(text) if _key(m[1]) not in _ABBREVIATIONS
               and (hint is None or _key(m[1]) == _key(hint))]
    if len(matches) != 1:
        return
    point = matches[0]
    cut = len(radio_wordmarks.words(text[:point.end()]).split())
    if 0 < cut < len(radio_wordmarks.words(text).split()):
        return cut, point[1]


def _during(script, line):
    if (script.get("refocus_style") == REFOCUS_STYLE and line.get("during") in BACKGROUND
            and line.get("attention_after") is not None):
        return script.get("attention_style") == ATTENTION_STYLE
    return (script.get("attention_style") == ATTENTION_STYLE and line.get("during") in NAMES
            and line.get("sound_reaction") != "none"
            and (line.get("attention_after") is not None or line.get("sound_reaction") in (*LABELS, "natural")))


def _manner(script, line, direction, kind):
    if script.get("reaction_style") != STYLE:
        return None
    actor = (script.get("cast") or {}).get(line["speaker"]) or {}
    trait = radio_habits.surprise(actor)
    # A specific acting instruction always outranks the standing habit.
    if kind == "startle" or (kind != "listen" and _STARTLE.search(direction)):
        return trait if trait == "kolay irkilir" else None
    if _CALM.search(direction):
        return "soğukkanlı"
    if kind == "listen" and trait == "kolay irkilir":
        return None
    return trait


def _reply(script, members, prior, line, direction, frame, room):
    """Only one immediately adjacent, identifiable listener can carry a shared beat."""
    from radio_address import listener
    from radio_emotion import _time_cut

    beat = prior.get("sound_beat")
    shared = (script.get("shared_sound_style") == SHARED_STYLE and beat and beat.get("cut")
              and beat.get("slot") == "during" and beat.get("side") in SIDES)
    if (not beat or frame != "present" or prior["speaker"] == line["speaker"]
            or prior.get("pause_ms", 0) > 700 or prior.get("after", "none") != "none"
            or any(line.get(k, "none") != "none" for k in ("before", "during", "after"))
            or any(line.get(k) for k in ("undertone", "subtext", "insight", "perception", "notices"))
            or line.get("emotion") not in (None, "neutral", "fear", "worry", "doubt")
            or _time_cut(line)
            or line.get("movement") in ("enter_room", "leave_room", "next_room", "behind_door", "far")):
        return
    # A passing train or phone is often local to just one actor. Require the
    # writer to confirm the listener heard it, not just that they were there.
    if beat.get("refocus") and not (shared and line.get("sound_reaction") == "natural"):
        return
    if shared and (len(members) != 2 or _time_cut(prior)
                   or (prior.get("space") or room) != (line.get("space") or room)
                   or line.get("movement") not in (None, "none", "still")
                   or _SELF_SIGNAL.search(direction+" "+plain(line["text"]))
                   or any(line.get(k) for k in ("intake", "listener_beat", "physical_state", "silent_beat"))):
        return
    # Don't carry a noise through a monologue or into an unrelated group.
    tail = prior["text"]
    if beat["slot"] == "during":
        if beat.get("cut"):
            tail = " ".join(radio_wordmarks.words(tail).split()[beat["cut"]:])
        else:
            tail = re.split(r"[.!?…;,]\s+", tail, maxsplit=1)[-1]
    cast = script.get("cast") or {}
    if (len(tail.split()) > 10 or listener(prior, cast, members) != line["speaker"]
            or listener(line, cast, members) != prior["speaker"]):
        return
    manner = _manner(script, line, direction, line.get("sound_reaction"))
    if manner:
        line["sound_reply"] = {"cue": beat["cue"], "manner": manner}
        if shared and beat.get("manner") in TRAITS:
            line["sound_reply"]["alongside"] = beat["manner"]
        if beat.get("refocus"):
            line["sound_reply"]["refocus"] = True


def prepare(script):
    if script.get("reaction_style") not in (STYLE, LEGACY_STYLE):
        return
    import radio_address
    import radio_emotion

    frames = radio_context.frames(script)
    modern = script["reaction_style"] == STYLE
    for scene in script["scenes"]:
        positions = {}
        members = {t["speaker"] for t in scene["lines"] if t.get("speaker") in (script.get("cast") or {})
                   and t.get("perspective", "scene") == "scene"}
        last = -3
        prev_frame = None
        for i, line in enumerate(scene["lines"]):
            line.pop("sound_beat", None)
            line.pop("sound_reply", None)
            prior = scene["lines"][i-1] if i else {}
            prior_frame, prev_frame = prev_frame, next(frames)
            kind = line.get("sound_reaction")
            if (kind == "none" or prev_frame == "reported" or line.get("speaker") in ("N", None)
                    or line.get("perspective", "scene") != "scene" or scene.get("space") == "telephone"
                    or line.get("physical_beat") or line.get("projection")
                    or line.get("music_cue", "none") != "none"
                    or min(line.get("pause_ms", 0), prior.get("pause_ms", 0)) < 0):
                continue
            direction = plain(radio_emotion._parts(line, script)[1])
            if (_NO.search(direction) or _SELF.search(direction) or _SELF.search(plain(line["text"]))
                    or (modern and (_AWAY.search(direction) or line.get("space") == "telephone"))):
                continue
            candidates = [(slot, source[slot]) for slot, source in (
                ("after", prior), ("before", line), ("during", line)) if source.get(slot) in NAMES]
            refocus = (modern and line.get("during") in BACKGROUND and _during(script, line))
            if refocus:
                if (candidates or kind not in ("listen", "natural") or prev_frame != "present"
                        or line.get("before", "none") != "none" or line.get("after", "none") != "none"
                        or (line["during"] == "train" and scene.get("ambience") != "station")
                        or radio_emotion._time_cut(line) or line.get("undertone") or line.get("subtext")
                        or not radio_address.listener(line, script.get("cast") or {}, members)
                        or _SELF_SIGNAL.search(direction+" "+plain(line["text"]))):
                    continue
                candidates.append(("during", line["during"]))
                # Retain an explicit listen, but let natural follow this speaker's temperament.
                if script.get("shared_sound_style") != SHARED_STYLE:
                    kind = "listen"
            if (modern and not candidates and prior.get("sound_beat")
                    and not (i >= 2 and prior["sound_beat"]["slot"] == "after"
                             and scene["lines"][i-2]["speaker"] == line["speaker"]
                             and _SELF.search(plain(scene["lines"][i-2]["text"])))):
                _reply(script, members, prior, line, direction, prior_frame, scene.get("space"))
            if len(candidates) != 1:
                continue
            slot, cue = candidates[0]
            if (slot == "after" and (prior_frame == "reported" or line.get("before", "none") != "none"
                                     or prior.get("perspective") == "inner")):
                continue
            if (slot == "after" and prior.get("speaker") == line["speaker"]
                    and _SELF.search(plain(prior["text"]))):
                continue
            anchor = None
            if slot == "during" and _during(script, line):
                anchor = _anchor(line)
                if (not anchor or radio_address._QUOTED.search(line["text"])
                        or radio_address._REPORT.search(plain(line["text"]))
                        or line.get("movement") not in (None, "none", "still")
                        or line.get("after") == cue or line.get("before") == cue):
                    continue
                kind = kind or "natural"
            manner = _manner(script, line, direction, kind)
            if kind not in LABELS:
                if kind != "natural" and i-last < 3:
                    continue
                if _STARTLE.search(direction):
                    kind = "startle"
                elif manner and (kind == "natural" or cue == "glass_break" or _LISTEN.search(direction)
                                 or (slot == "during" and cue == "knock")):
                    kind = "startle" if manner == "kolay irkilir" else "listen"
                elif cue == "glass_break":
                    kind = "startle"
                elif kind == "natural" or _LISTEN.search(direction):
                    kind = "listen"
                else:
                    continue
            if slot == "during" and not re.search(r"[.!?…;,]\s+\S", line["text"]):
                continue
            line["sound_beat"] = {"kind": kind, "slot": slot, "cue": cue}
            if refocus:
                line["sound_beat"]["refocus"] = True
            if anchor:
                line["sound_beat"]["cut"] = anchor[0]
                if modern and script.get("sound_return_style") == RETURN_STYLE:
                    # Keep an offstage source in one place through a dialogue.
                    source = cue, plain(line.get("sound_source") or ""), line.get("space") or scene.get("space")
                    side = line.get("sound_side")
                    if cue == "knock":
                        side = "left"
                    line["sound_beat"]["side"] = positions.setdefault(source, side if side in SIDES else "right")
            if manner:
                line["sound_beat"]["manner"] = manner
            last = i
    memory.prepare(script, _STARTLE, _LISTEN)


def return_reading(original, script, emotion):
    """One actor, one take. The noise is a diversion, not a new emotional objective."""
    import radio_emotion

    beat = original.get("sound_beat") or {}
    if (script.get("sound_return_style") != RETURN_STYLE or not beat.get("cut")
            or beat.get("side") not in SIDES or beat.get("slot") != "during"
            or not _during(script, original) or beat.get("cue") != original.get("during")
            or original.get("action_frame") == "reported" or original.get("sound_reaction") == "none"):
        return
    anchor = _anchor(original)
    if not anchor or anchor[0] != beat["cut"]:
        return
    emotion = emotion or {}
    memory_note = emotion.get("emotional_memory") or {}
    mood = emotion.get("emotion")
    if (emotion.get("stage") == "held" or memory_note.get("hidden")
            or original.get("undertone") or original.get("subtext")):
        mood, carry = "held", "Duygunu yine sakla."
    elif original.get("emotion") == "neutral" or emotion.get("source") in ("exchange", "delivery", "exclamation"):
        mood, carry = "same", "Tonunu koru."
    elif emotion.get("stage") == "release":
        mood, carry = "ease", "Yumuşamayı sürdür."
    elif mood in radio_emotion.FEELING:
        faint = emotion.get("stage") == "carry" and not (emotion.get("unresolved") or memory_note.get("sustained"))
        carry = radio_emotion.FEELING[mood][1] + (" hafifçe sezdir." if faint else " koru.")
    else:
        mood, carry = "same", "Tonunu koru."
    word = anchor[1]
    if beat.get("repeat"):
        # The previous hearing controls the size and nature of this reaction.
        repeat = memory.instruction(beat, word)
        if not repeat or beat["repeat"].get("reading") not in ("recognize", "settled"):
            return
        return mood, (f"{repeat} {carry}",)
    side = "sola" if beat["side"] == "left" else "sağa"
    listen = {"soğukkanlı": "sakince dinle", "temkinli": "kulak kesil"}.get(
        beat.get("manner"), "hafif irkil" if beat["kind"] == "startle" else "bir an dinle")
    return mood, (f"«{word}» bitince {listen}, başını {side} çevir. {carry} Dönüp sözünü sürdür.",
                  f"«{word}» bitince {side} kulak ver. {carry} Sürdür.")


def freeze(script, scenes):
    """Keep only the emotional intention that fit the recorded take."""
    if script.get("sound_return_style") != RETURN_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            beat = line.get("sound_beat") or {}
            beat.pop("continuation", None)
            if beat.get("side") in SIDES and turn.get("_sound_return") not in (None, "same"):
                beat["continuation"] = turn["_sound_return"]


def instruction(original, script):
    if script.get("reaction_style") not in (STYLE, LEGACY_STYLE):
        return None
    beat = original.get("sound_beat") or {}
    recall = script.get("sound_memory_style") == memory.STYLE
    if beat.get("cut") and _during(script, original):
        anchor = _anchor(original)
        if not anchor or anchor[0] != beat["cut"]:
            return None
        if recall and (cue := memory.instruction(beat, anchor[1])):
            return cue
        if beat.get("refocus") and beat.get("cue") in BACKGROUND:
            return (f"«{anchor[1]}» bitince {_HEAR[beat['cue']]} kısaca kulak ver. "
                    "Karşındakine dön, aynı duyguyla sözünü sürdür.")
        response = {"soğukkanlı": "sakince dinle", "temkinli": "kulak kesil"}.get(
            beat.get("manner"), "hafif irkil" if beat["kind"] == "startle" else "bir an dinle")
        return f"«{anchor[1]}» bitince {response}, aynı düşünceyi sürdür."
    if script["reaction_style"] == STYLE:
        reply = original.get("sound_reply") or {}
        if recall and (cue := memory.instruction(beat or reply)):
            return cue
        if script.get("shared_sound_style") == SHARED_STYLE and reply.get("alongside") in TRAITS:
            if cue := _SHARED_REPLY.get(reply.get("manner")):
                color = {"worry": " Kaygın sürsün.", "fear": " Korkun sürsün.", "doubt": " Kuşkun sürsün."}
                return cue + color.get(original.get("emotion"), "")
        if reply.get("manner") in _READINGS:
            return _READINGS[reply["manner"]][2]
        if beat.get("manner") in _READINGS:
            return _READINGS[beat["manner"]][0 if beat["slot"] == "during" else 1]
    return _CUES.get((beat.get("kind"), beat.get("slot") == "during"))


def mark(script, rows, lines, *, dry=True):
    """Check the final edited cue again before reserving any space on the dry track."""
    if script.get("reaction_style") not in (STYLE, LEGACY_STYLE):
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        beat = line.get("sound_beat")
        anchored = _during(script, line) and row.get("during") == line.get("during")
        if anchored:
            # Never let the generic foley fallback guess a different instant.
            # Only place() may release this cue after checking the recording.
            row["attention_skipped"] = line["during"]
        if (not dry or row["mode"] != "scene" or row.get("_overlap") or row.get("_intentional")
                or (anchored and script.get("sound_return_style") == RETURN_STYLE
                    and (row.get("_directed_motion") or "during" in row.get("_directed_cues", ())))
                or row.get("space") == "telephone" or row.get("action_frame") == "reported"):
            continue
        reply = line.get("sound_reply")
        if i and script["reaction_style"] == STYLE and isinstance(reply, dict) and not beat:
            prior = rows[i-1]
            shared = script.get("shared_sound_style") == SHARED_STYLE
            if (reply.get("manner") in REPLIES and (reply.get("cue") in NAMES or (
                    shared and reply.get("refocus") and prior.get("_sound_beat", {}).get("refocus")))
                    and prior.get("_sound_beat", {}).get("cue") == reply["cue"]
                    and prior["scene"] == row["scene"] and prior["name"] != row["name"]
                    and not any(row.get(k, "none") != "none" for k in ("before", "during", "after"))):
                if shared and (row.get("space") != prior.get("space") or row.get("_directed_motion")
                               or row.get("_directed_cues") or line.get("sound_reaction") == "none"):
                    continue
                row["_sound_reply"] = dict(reply)
                source = prior["_sound_beat"]
                if not (shared and source.get("cut") and source.get("manner") == reply.get("alongside")):
                    row["_sound_reply"].pop("alongside", None)
                row["_projected"] = row["_keep_air"] = True
            continue
        if not isinstance(beat, dict) or beat.get("kind") not in LABELS or beat.get("cue") not in SOURCES:
            continue
        if beat["cue"] in BACKGROUND and not (anchored and beat.get("refocus")):
            continue
        slot = beat.get("slot")
        if slot not in ("before", "during", "after"):
            continue
        if anchored:
            anchor = _anchor(line)
            if slot != "during" or not anchor or anchor[0] != beat.get("cut"):
                continue
        source = rows[i-1] if slot == "after" and i else row
        if (source.get(slot) != beat["cue"] or source["scene"] != row["scene"]
                or source.get("action_frame") == "reported"
                or (slot == "after" and (not i or row["before"] != "none" or source.get("_overlap")))
                or (slot == "before" and beat["cue"] != "knock")):
            continue
        row["_sound_beat"] = {"slot": slot, "kind": beat["kind"], "cue": beat["cue"]}
        if beat.get("refocus"):
            row["_sound_beat"]["refocus"] = True
        if anchored:
            row["_sound_beat"]["cut"] = anchor[0]
            if script.get("sound_return_style") == RETURN_STYLE and beat.get("side") in SIDES:
                row["_sound_beat"]["side"] = beat["side"]
                if beat.get("continuation"):
                    row["_sound_beat"]["continuation"] = beat["continuation"]
        if script.get("sound_memory_style") == memory.STYLE and beat.get("repeat"):
            row["_sound_beat"]["repeat"] = beat["repeat"]
        if script["reaction_style"] == STYLE and beat.get("manner") in _READINGS:
            row["_sound_beat"]["manner"] = beat["manner"]
        row["_projected"] = row["_keep_air"] = True


def _at_word(row, line, base, cut):
    """Align the requested word edge with one recorded pause, even in a joint take."""
    import radio_pause
    from radio_score import SR

    a, b = row["start_frame"], row["end_frame"]
    words = radio_wordmarks.words(line["text"]).split()
    spans = list(radio_pause._pauses(base[a:b, 0], margin=55))
    if row.get("_word_frames") is not None:
        marks = radio_wordmarks.checked_frames(row["_word_frames"], len(words), b-a)
        if not marks or not 0 < cut < len(marks):
            return
        low, high = marks[cut-1][1], marks[cut][0]
        # Two gaps around a breath or another word are not a single clean break.
        spans = [(max(lo, low), min(hi, high)) for lo, hi in spans if lo < high and hi > low]
    elif (row.get("boundary") not in ("tek", "ayrı") or len(re.findall(r"[.!?…;,]+\s+", line["text"])) != 1):
        return
    if len(spans) != 1:
        return
    lo, hi = spans[0]
    if row.get("_word_frames") is None:
        # A solo take needs one unambiguous break near the spoken syllable ratio.
        weights = [max(1, len(re.findall("[aeiou]", w))) for w in words]
        duration = b-a-(hi-lo)
        if abs(lo-duration*sum(weights[:cut])/sum(weights)) > min(.4*SR, .16*duration):
            return
    if radio_pause.clean_break(base, a+lo, a+hi):
        return a+lo, a+hi


def _inside(row, line, base):
    """Use only a real break with speech on both sides, never an estimated turn."""
    import radio_pause
    from radio_score import SR

    a, b = row["start_frame"], row["end_frame"]
    marks = row.get("_word_frames")
    if b-a < SR:
        return
    if cut := row.get("_sound_beat", {}).get("cut"):
        return _at_word(row, line, base, cut)
    if row.get("boundary") not in ("tek", "ayrı") and not (
            row.get("_sound_beat", {}).get("manner") and marks
            and len(marks) == len(plain(line["text"]).split())
            and 0 <= marks[0][0] < marks[-1][1] <= b-a):
        return
    points = list(re.finditer(r"[.!?…;,]\s+(?=\S)", line["text"]))
    if not points:
        return
    bounds = []
    for point in points:
        index = len(plain(line["text"][:point.start()]).split())
        if marks and 0 < index < len(marks):
            bounds.append((marks[index-1][1], marks[index][0]))
    candidates = []
    for lo, hi in radio_pause._pauses(base[a:b, 0], margin=65):
        if marks:
            lo, hi = max(((max(lo, left), min(hi, right)) for left, right in bounds),
                         key=lambda span: span[1]-span[0], default=(0, 0))
            if hi-lo < round(.15*SR):
                continue
        elif min(abs((lo+hi)/2-(b-a)*p.start()/len(line["text"])) for p in points) > .21*(b-a):
            continue
        if radio_pause.clean_break(base, a+lo, a+hi):
            candidates.append((hi-lo, a+lo, a+hi))
    if candidates:
        _, left, right = max(candidates)
        return left, right


def plan(rows, lines, base, gaps):
    """All edits are insertions. A protected gap or an existing entrance wins."""
    import numpy as np

    from radio_score import SR

    ms = SR//1000
    heard = {}
    for i, row in enumerate(rows):
        reply = row.get("_sound_reply")
        if reply and i:
            prev = rows[i-1]
            window = prev.get("_sound_window")
            if (window and 0 <= row["start_frame"]-prev["end_frame"] <= 800*ms
                    and 0 <= row["start_frame"]-window[1] <= 3600*ms):
                memory.confirm(reply, heard, row, window[0], SR)
        beat = row.get("_sound_beat")
        if not beat or row.get("action_frame") == "reported":
            continue
        slot = beat["slot"]
        source = rows[i-1] if slot == "after" else row
        if source.get(slot) != beat["cue"] or source.get("action_frame") == "reported":
            continue
        if slot == "during":
            span = _inside(row, lines[i], base)
            if not span:
                continue
            left, right = span
        else:
            if i and (rows[i-1]["scene"] != row["scene"] or rows[i-1]["group"] == row["group"]):
                continue
            left, right = rows[i-1]["end_frame"] if i else 0, row["start_frame"]
            if right-left < 60*ms or np.max(abs(base[left:right])) >= .0001:
                continue
        if any(not (right <= g.left or left >= g.right) for g in gaps):
            continue
        memory.confirm(beat, heard, row, left, SR)
        target = {"knock": 1150, "glass_break": 780, "thunder": 650, "train": 870,
                  "telephone": 730, "bell": 630, "elevator_ding": 660}[beat["cue"]]
        if beat.get("manner") == "soğukkanlı":
            target -= 140
        elif beat.get("manner") == "kolay irkilir":
            target += 260
        elif beat["kind"] == "startle":
            target += 90
        if beat.get("repeat"):
            floor = 1000 if beat["cue"] == "knock" else 400
            target = round(floor+(target-floor)*memory.strength(beat))
        limit = 1300 if beat.get("manner") == "kolay irkilir" else 1000
        if beat.get("refocus"):
            limit = 560
        extra = min(limit*ms, max(0, target*ms-(right-left)))
        row["_sound_window"] = left, right
        if extra:
            yield row["line"], left, right, extra


def place(rows, remap):
    """Resolve the effect and the actor's return on the same edited sample clock."""
    from radio_score import SR

    ms = SR//1000
    for i, row in enumerate(rows):
        reply = row.pop("_sound_reply", None)
        if reply and i and "_attention" in rows[i-1]:
            prior = rows[i-1]
            # An answering voice can retain a trace of surprise. No second
            # effect, gap or head turn. Check the *edited* time between them.
            if (row.get("action_frame") != "reported" and 0 <= row["start_frame"]-prior["end_frame"] <= 800*ms
                    and 0 <= row["start_frame"]-prior["_attention"][1] <= 3600*ms):
                row["sound_reply"] = dict(reply, source_line=prior["line"])
        beat = row.pop("_sound_beat", None)
        window = row.pop("_sound_window", None)
        if not beat or not window:
            continue
        left, right = map(remap, window)
        if beat["slot"] == "during":
            at = left+55*ms
            row["_during_frame"] = at
            row.pop("attention_skipped", None)
        elif beat["slot"] == "before":
            lead = {"soğukkanlı": 980, "kolay irkilir": 1380}.get(beat.get("manner"), 1120)
            if beat.get("repeat"):
                lead = round(940+(lead-940)*memory.strength(beat))
            at = max(left, right-lead*ms)
            row["_knock_at"] = at
        else:
            at = left+80*ms
        row["reaction"] = dict(beat, pause_ms=round((right-left)/ms), return_ms=round((right-at)/ms))
        if beat.get("repeat"):
            row["reaction"]["kind"] = "listen"
        row["_attention"] = at, right


def stamp(rows, offset):
    """Annotate the acting beat in master time. The effect already has its own event."""
    from radio_score import SR

    for row in rows:
        if "_attention" in row:
            at, resume = row["_attention"]
            row["reaction"].update(sound_ms=offset+round(at*1000/SR), resume_ms=offset+round(resume*1000/SR))


def source_pan(beat):
    """The voice and the effect share the same source, including fixed doors."""
    from radio_space import DOOR_SIDE

    if beat["cue"] == "knock":
        return DOOR_SIDE
    if beat.get("side") in SIDES:
        return -.36 if beat["side"] == "left" else .36
    return .22


def turn(row, frames, pan):
    """Briefly aim the head at the source, without changing the seat or voice pitch."""
    import numpy as np

    from radio_score import SR

    at, resume = row["_attention"]
    t = frames+row["start_frame"]
    strength, speed, recovery = {
        "soğukkanlı": (.48, .30, .32), "temkinli": (.9, .22, .63), "kolay irkilir": (1.16, .14, .68)
    }.get(row["reaction"].get("manner"), (1., .24, .55))
    familiar = memory.strength(row["reaction"])
    if row["reaction"].get("refocus"):
        strength *= .75
        recovery = .31
    returning = row["reaction"].get("side") in SIDES
    if returning:
        recovery = min(recovery, .42)
    strength *= familiar
    recovery *= .6+.4*familiar
    if row["reaction"].get("cut"):
        # Even a short final phrase should reach the listener before the next voice.
        marks = row.get("_word_frames")
        end = row["start_frame"]+marks[-1][1] if marks else row["end_frame"]
        recovery = min(recovery, max(.08, .85*(end-resume)/SR))
    attack = np.clip((t-at-.085*SR)/(speed*SR), 0., 1.)
    release = np.clip((resume+recovery*SR-t)/(recovery*SR), 0., 1.)
    weight = strength*np.sin(np.minimum(attack, release)*np.pi/2)**2
    target = source_pan(row["reaction"])
    if returning:
        # This is a head movement. Keep the actor at their original seat.
        delta = weight*np.clip(.43*(target-pan), -.105, .105)
    else:
        delta = (.43*weight)*(target-pan)
    return pan+delta, 10**(-.85*weight/20)


def reply_gain(row, frames):
    """Let the initial emphasis settle without moving the answering actor."""
    import numpy as np

    from radio_score import SR

    db = {"temkinli": -.7, "kolay irkilir": .85}.get(row["sound_reply"]["manner"], 0.)
    db *= memory.strength(row["sound_reply"])
    if row["sound_reply"].get("alongside"):
        # In a shared take the row can begin well before the first word.
        from radio_shared_sound import first_word
        first = first_word(row)
        if first and 0 < first < len(frames):
            rise = np.clip((frames-first+.045*SR)/(.045*SR), 0., 1.)
            db = db*rise
            frames = np.maximum(0, frames-first)
    end = min(.53*SR, .7*len(frames))
    return 10**(db*np.cos(np.minimum(frames/max(1, end), 1.)*np.pi/2)**2 / 20)
