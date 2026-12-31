"""Visible expressions of a listener and the speaker's own avoidance of eye contact."""
import re
from typing import NamedTuple

import radio_line_arc
from radio_reaction import plain
from radio_wordmarks import words

STYLE = "face-reaction-v1"
GAZE_STYLE = "averted-gaze-v1"
TURN_STYLE = "face-turn-v1"


class Gaze(NamedTuple):
    label: str
    cue: str
    compact: str
    rest_ms: int
    mood: str


GAZES = {
    "shame": Gaze("Utanç", "Gözlerini indir. Mahcup ve ağırdan gir, ilk vurguyu hafiflet. Son heceyi net bırak.",
                  "Gözlerini indir. Mahcup ve yavaş gir, net bitir.", 465, "shame"),
    "guilt": Gaze("Suçluluk", "Bakışını kaçır. Sesinde pişmanlık sezilsin. İlk sözden sonra toparlan, açıkça söyle.",
                  "Bakışını kaçır. Pişmanlıkla ağır gir, toparlan.", 535, "shame"),
    "shyness": Gaze("Çekingenlik", "Gözlerini kaçır. İlk sözü yumuşak ve çekingen söyle, sonra doğal ritmine dön.",
                    "Gözlerini kaçır. Çekingen gir, ritmine dön.", 385, "doubt"),
}
GAZE_SCHEMA = {
    "type": "object", "required": ["listener", "reason"],
    "properties": {"listener": {"type": "string"}, "reason": {"type": "string", "enum": list(GAZES)}},
}


class Reading(NamedTuple):
    label: str
    cue: str
    db: float


READINGS = {
    "downcast": Reading("Yüzü düştü", "karşındakinin yüzü düşünce biraz yavaşla, sesini yumuşat.", -.45),
    "smile": Reading("Gülümsedi", "karşındaki gülümseyince sesine hafif bir sıcaklık kat.", .22),
    "puzzled": Reading("Kafası karıştı", "anlamadığını yüzünden oku. Kalanını tane tane söyle.", -.15),
    "afraid": Reading("Gözlerinde korku belirdi", "gözlerindeki korkuyu gör. Ürkütmeden, sakin ve net konuş.", -.5),
}


class Turn(NamedTuple):
    expression: str
    label: str
    start: str
    change: str
    restrained: str


# The speaker's initial intention and the listener's visible response are
# separate pieces of evidence. A downcast face alone does not imply a joke.
TURNS = {
    "harsh": Turn("downcast", "Sert çıkıştan pişmanlığa", "Sert başla.",
                  "yüzünün düştüğünü gör. Dur, pişmanlıkla yumuşa. Sesin net kalsın.",
                  "kırıldığını gör. Bir an dur, vurgun çözülsün. Pişmanlığın usulca duyulsun."),
    "teasing": Turn("downcast", "Şakadan ciddiyete", "Şakayla başla.",
                    "yüzü düşünce gülüşün sönsün. Kalanını içten ve ciddi söyle.",
                    "yüzü düşünce sesindeki ince gülüş kaybolsun. Sade ve ciddi bitir."),
    "pressing": Turn("afraid", "Isrardan yatıştırmaya", "Üsteleyerek başla.",
                     "korkusunu görünce üstelemeyi bırak. Sesini yumuşatıp güven ver.",
                     "ürktüğünü gör. Sonraki vurguyu hafiflet, sakin bitir."),
    "guarded": Turn("smile", "Mesafeden sıcaklığa", "Mesafeli başla.",
                    "gülümsediğini görünce rahatla. Son sözlerin biraz ısınsın.",
                    "gülümsemesini gör. Yalnız son sözünde hafif bir sıcaklık sezilsin."),
    "assured": Turn("puzzled", "Kendinden emin anlatımdan açıklamaya", "Kendinden emin başla.",
                    "anlamadığını fark et. Kalanını ona tane tane anlat.",
                    "yüzündeki soruyu gör. Sesini yükseltmeden sözcükleri ayır."),
}
_OPENINGS = {plain(turn.start): key for key, turn in TURNS.items()}
_NEUTRAL = {"ona bak", "ona don", "gozlerine bak", "yuzune bak", "karsindakine bak"}
SCHEMA = {
    "type": "object", "required": ["listener", "expression", "after_word"],
    "properties": {
        "listener": {"type": "string"},
        "expression": {"type": "string", "enum": list(READINGS)},
        "after_word": {"type": "string", "maxLength": 30},
        "opening": {"type": "string", "enum": list(TURNS)},
    },
}
GUIDE = (
    "\nYalnız kaynakta konuşan, kendi repliği sürerken karşısındakinin yüzündeki değişimi görüp "
    "söyleyişini değiştiriyorsa konuşana face_reaction ver. listener dinleyenin kadrodaki tam adı. "
    "expression yüzü düştüyse downcast, gülümsediyse smile, anlamadığı belliyse puzzled, korktuysa afraid. "
    "after_word değişimden hemen önceki doğal durağın son kelimesi olsun, metinde bir kez geçsin. "
    "Her biri en az iki kelimelik 2–4 düşünce gerekir. opening boşsa direction ilk niyeti versin. emotion, emotion_arc, "
    "phrase_intent ve focus_word boş kalsın. Mimik veya söz uydurma, tepkiyi sesli metne ekleme. "
    "Telefon, anı, görünmeyen yüz veya belirsizlikte face_reaction null. "
    "Kaynakta aynı söz içinde iki aşama da açıksa face_reaction.opening seç. Şaka yaparken karşısındakinin "
    "yüzü düşünce ciddileşiyorsa teasing + downcast, ısrar ederken korkuyu görünce yatıştırıyorsa "
    "pressing + afraid, mesafeli başlayıp gülümsemeye ısınıyorsa guarded + smile, kendinden emin anlatırken "
    "anlaşılmadığını görüp açıklıyorsa assured + puzzled. Sert çıkışının muhatabını incittiğini yüzünden "
    "görüp hemen aynı replikte sözünü açıkça geri alıyorsa harsh + downcast, after_word sert kısmın son sözcüğü. "
    "Bu durumlarda direction yalnız ‘Ona bak.’ olsun. "
    "İki kısmı aynı replikte tut. Mimik şimdi görülüyorsa action_frame=present kullan. Başlangıç niyeti "
    "belirsizse opening null. Özür veya kırgınlık uydurma."
    "\nKonuşanın kendisi karşısındakinden gözlerini kaçırıyorsa ve kaynak nedenini de açıkça veriyorsa "
    "yalnız o repliğe averted_gaze yaz. listener karşısındakinin tam adı, reason utanç için shame, "
    "suçluluk duygusu için guilt, çekingenlik için shyness. Bakıştan suçluluk veya yalan çıkarma. "
    "Yalnız bu duygu ya da yalnız bakış varsa, telefonda, anıda ve anlatımda null bırak. "
    "Mimiği text alanına ekleme. direction kısa sahne amacı olsun. Aynı anda face_reaction, emotion, "
    "subtext, movement veya durak notu verme."
)
_HIDDEN = re.compile(r"\b(?:telefon\w*|telsiz\w*|karanlikta|sirt\w* donuk|arkasi donuk|"
                     r"goz\w* kapali|yuzunu (?:gorme\w*|gorem\w*|sakla\w*|cevir\w*)|"
                     r"baska oda\w*|yan oda\w*|kapi\w* ardi\w*|bakis\w* kacir\w*)\b")
_EYE_CONTACT = re.compile(r"\b(?:goz\w* (?:icine )?(?:bak\w*|dik\w*|ayirma\w*|kacirma\w*)|"
                          r"bakis\w* (?:ayirma\w*|kacirma\w*|kilitle\w*|surdur\w*)|goz temasi\w* (?:kur\w*|surdur\w*)|"
                          r"goz goze\w*|yuzune bak\w*|dimdik\w*|tereddutsuz\w*|kararli\w*)\b")
_DIRECTION = re.compile(r"(?:gozlerini|bakis(?:ini|larini)) (?:kacir|indir)")
_CONFLICTS = ("emotion_arc", "emotion_hold", "phrase_intent", "focus_word", "smile_hint",
              "smile_exchange", "physical_state", "physical_beat", "sound_beat", "sound_reply", "sound_reaction",
              "listening", "notices", "knowledge", "insight", "perception", "subtext", "undertone", "trust_change",
              "private_exchange", "checked_anger", "pace_turn", "turn_return", "hesitation_after", "rethink",
              "listener_beat", "word_reaction", "affection", "hurt", "trust", "reply_intent")


def _lower(text):
    return text.replace("İ", "i").replace("I", "ı").lower()


def boundary(text, anchor):
    """Locate the end of one thought. Never accept a fragment, a repeated word or a guessed offset."""
    counts = radio_line_arc.sections(text, minimum=2)
    if not counts or not isinstance(anchor, str) or not re.fullmatch(r"[^\W\d_]{1,30}", anchor):
        return
    tokens = re.findall(r"\w+", text)
    if (len(tokens) != sum(counts) or words(text).split().count(words(anchor)) != 1):
        return
    index = 0
    for cut, count in enumerate(counts[:-1], 1):
        index += count
        word = tokens[index-1]
        if _lower(word) == _lower(anchor):
            return cut, word


def _visible(script, line, *, averting=False):
    from radio_emotion import _parts

    local = _parts(line, script)[1]
    if averting:
        local = re.sub(r"\bbakis\w* kacir\b", "", plain(local))
    return (line.get("perspective", "scene") == "scene" and line.get("space") != "telephone"
            and line.get("movement") in (None, "near", "still", "turn")
            and (line.get("projection") or {}).get("kind") in (None, "near")
            and not _HIDDEN.search(plain(local+" "+line["text"])))


def prepare(script):
    """Resolve the named listener against the staged scene before sending any direction to TTS."""
    faces = script.get("face_style") == STYLE
    gazes = script.get("gaze_style") == GAZE_STYLE
    turns = script.get("face_turn_style") == TURN_STYLE
    if not (faces or gazes):
        return
    import radio_context
    import radio_emotion
    import radio_hurt
    import radio_turns

    for scene in script["scenes"]:
        lines = scene["lines"]
        if not any("face_reaction" in line or "averted_gaze" in line for line in lines):
            continue
        frames = list(radio_context.frames({"scenes": [scene]}))
        members = {t["speaker"] for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        for i, line in enumerate(lines):
            face = line.pop("face_reaction", None) if faces else None
            gaze = line.pop("averted_gaze", None) if gazes else None
            if face is not None and gaze is not None:
                continue
            averting = gaze is not None
            note = gaze if averting else face
            if not isinstance(note, dict):
                continue
            kind = note.get("reason" if averting else "expression")
            pause = line.get("pause_ms", 0)
            local = plain(radio_emotion._parts(line, script)[1])
            if (not isinstance(kind, str) or kind not in (GAZES if averting else READINGS)
                    or any(line.get(k) for k in _CONFLICTS)
                    or not isinstance(pause, (int, float)) or pause < 0 or not _visible(script, line, averting=averting)
                    or any(p.search(local) for p in (radio_line_arc._SKIP, radio_turns.WAIT,
                                                     radio_turns.CUT, radio_turns.FAST))):
                continue
            if line.get("emotion") is not None and (not averting or line["emotion"] != GAZES[kind].mood):
                continue
            opening = None
            if turns and not averting:
                explicit = note.get("opening")
                inferred = _OPENINGS.get(local)
                if explicit is not None:
                    if (not isinstance(explicit, str) or explicit not in TURNS
                            or (local not in _NEUTRAL and inferred != explicit)):
                        continue
                    opening = explicit
                elif inferred and TURNS[inferred].expression == kind and (
                        inferred != "harsh" or script.get("remorse_style") == radio_hurt.REMORSE_STYLE):
                    opening = inferred
                if opening and TURNS[opening].expression != kind:
                    continue
            pair = radio_hurt.direct_pair(script, scene, line, members, frames[i],
                                          allow_joke_opening=opening == "teasing")
            if not pair or script["cast"][pair[1]]["name"] != note.get("listener"):
                continue
            # A later return cannot make a listener who just turned away visible retroactively.
            j = i-1 if i and lines[i-1].get("speaker") == pair[1] else i+1
            if (j >= len(lines) or lines[j].get("speaker") != pair[1] or frames[j] != "present"
                    or not _visible(script, lines[j]) or (lines[j].get("pause_ms") or 0) < 0
                    or (line.get("projection") or {}).get("listener", note["listener"]) != note["listener"]):
                continue
            if turns or averting:
                partner = lines[j]
                if ((line.get("space") or scene.get("space")) != (partner.get("space") or scene.get("space"))
                        or (i and (lines[i-1].get("pause_ms") or 0) < 0)):
                    continue
                if not averting and ((line.get("space") or scene.get("space")) == "none"
                                     or any(radio_emotion._time_cut(t) for t in (line, partner))):
                    continue
            if averting:
                if (_EYE_CONTACT.search(local) or line["text"].rstrip().endswith(("…", "...", "-", "—", "–"))
                        or any(t.get(k) for t in (line, partner) for k in ("sound_reply", "physical_beat"))):
                    continue
                line["averted_gaze"] = dict(listener=note["listener"], reason=kind)
                continue
            point = boundary(line["text"], note.get("after_word"))
            if point:
                cut, word = point
                if opening == "harsh":
                    from radio_rethink import regrets_words
                    # The word is unique and at a clause boundary. Check the whole
                    # remainder so a denial or a renewed attack can't count as regret.
                    end = next(m.end() for m in re.finditer(r"\w+", line["text"]) if m.group() == word)
                    if (script.get("remorse_style") != radio_hurt.REMORSE_STYLE
                            or not regrets_words(line["text"][end:].lstrip(".,!?;: "))):
                        continue
                line["face_reaction"] = dict(listener=note["listener"], expression=kind, after_word=word, cut=cut)
                if opening:
                    line["face_reaction"]["opening"] = opening


def turn_for(script, note):
    key = note.get("opening")
    if script.get("face_turn_style") == TURN_STYLE and isinstance(key, str):
        turn = TURNS.get(key)
        if turn and turn.expression == note.get("expression"):
            return turn


_REGRET = {
    "keskin": ("kırıldığını gör. Bir an dur, sert vurgun çözülsün. Pişman ama net bitir.", 355),
    "tutuk": ("kırıldığını gör. Bir an tutul, pişmanlığın duyulsun. Toparlanıp net bitir.", 455),
    "telaşlı": ("kırıldığını gör. Hızını kes, pişmanlıkla yumuşa. Heceleri net bırak.", 380),
    "kontrollü": ("kırıldığını gör. Bir an dur. Pişmanlığın hafifçe duyulsun, net konuş.", 405),
}


def cue(note, turn=None, *, measured=False, anger=None):
    if turn:
        change = turn.restrained if measured else turn.change
        if turn == TURNS["harsh"] and anger in _REGRET:
            change = _REGRET[anger][0]
        return f'{turn.start} «{note["after_word"]}» sözünden sonra {change}'
    return f'«{note["after_word"]}» sözünden sonra {READINGS[note["expression"]].cue}'


def gaze_direction(reading, parts, local, near_cue):
    """Shorten only the stage directions. Keep the actor card, local objective and diction."""
    instructed = any(_DIRECTION.fullmatch(plain(part)) for part in local)
    for cue in (reading.cue, reading.compact):
        if instructed:
            cue = cue.split(". ", 1)[1]
        direction = " ".join(parts+[cue])
        if len(direction) <= 250:
            return direction
        if near_cue in parts:
            brief = ["Yakından, net konuş." if part == near_cue else part for part in parts]
            direction = " ".join(brief+[cue])
            if len(direction) <= 250:
                return direction


def freeze(script, scenes):
    """Only report a change the actor actually received."""
    if script.get("face_style") != STYLE and script.get("gaze_style") != GAZE_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if script.get("face_style") == STYLE and not turn.get("_face"):
                line.pop("face_reaction", None)
            if script.get("gaze_style") == GAZE_STYLE and not turn.get("_gaze"):
                line.pop("averted_gaze", None)


def mark_gaze(script, rows, lines):
    """Keep the reading local to its speaker and reserve the actor's natural breath."""
    if script.get("gaze_style") != GAZE_STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        note = line.get("averted_gaze")
        if (isinstance(note, dict) and isinstance(note.get("reason"), str) and note["reason"] in GAZES
                and row["mode"] == "scene" and row.get("space") != "telephone"
                and row.get("action_frame") != "reported" and row["name"] == line.get("character")
                and row["name"] != note.get("listener") and isinstance(note.get("listener"), str)):
            row["averted_gaze"] = dict(note)
            row["_keep_air"] = True


def mark(script, rows, lines):
    if script.get("face_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        note = line.get("face_reaction")
        if (isinstance(note, dict) and row["mode"] == "scene" and row.get("space") != "telephone"
                and isinstance(note.get("listener"), str) and isinstance(note.get("expression"), str)
                and row.get("action_frame") != "reported" and note["expression"] in READINGS
                and boundary(line["text"], note.get("after_word")) == (note.get("cut"), note.get("after_word"))):
            mark = {key: note[key] for key in ("listener", "expression", "after_word", "cut")}
            if turn_for(script, note):
                mark["opening"] = note["opening"]
                mark["word_index"] = words(line["text"]).split().index(words(note["after_word"])) + 1
                if mark["opening"] == "harsh":
                    from radio_hurt import REMORSE_STYLE
                    if script.get("remorse_style") != REMORSE_STYLE:
                        continue
                    actor = script["cast"][line["speaker"]]
                    habit = (actor.get("speech") or {}).get("anger")
                    mark["remorse"] = dict(kind="regret", after_word=mark["word_index"],
                                           target_ms=_REGRET.get(habit, (None, 390))[1])
            row["face_reaction"] = dict(mark, status="directed")
            row["_keep_air"] = True


def stamp(rows, offset):
    """Locate the requested change in the master, without guessing at a word or emotion."""
    from radio_score import SR

    for row in rows:
        note = row.get("face_reaction")
        clock = row.get("_clock")
        if (not note or not note.get("opening") or not clock or row.get("_overlap")
                or row.get("reply_alignment") == "uncertain" or row.get("action_frame") == "reported"):
            continue
        count = note.get("word_index")
        if not count or not 0 < count < len(clock):
            continue
        left, right = clock[count-1:count+1]
        if (left[4] == right[4] == "word" and row["start_frame"] <= left[2] < left[3]
                <= right[2] < right[3] <= row["end_frame"]):
            note["change_ms"] = offset + round((left[3]+right[2])*500/SR)


def levels(note, spans, samples):
    """Make only a small move on the first phrase after the glance, preserving the opening."""
    if not radio_line_arc.balanced(spans, samples):
        return
    levels = [(0., 0.)] * len(spans)
    levels[note["cut"]] = (0., READINGS[note["expression"]].db)
    return levels
