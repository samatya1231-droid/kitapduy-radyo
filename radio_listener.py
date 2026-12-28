"""One silent acting cue for the person who hears the previous line."""

import re

import radio_address
import radio_context
import radio_emotion
import radio_habits
import radio_knowledge
import radio_personal
import radio_turns
from radio_reaction import plain

LEGACY_STYLE = "listening-v1"
PREVIOUS_STYLE = "listening-v2"
STYLE = "listening-v3"
LISTENER_STYLE = "natural-replies-v1"
NEWS_STYLE = "heard-news-v1"
INTAKE_STYLE = radio_knowledge.INTAKE_STYLE
INTAKES = {
    "light": "Cevaptan önce tek, hafif bir nefes çek. Şaşkınlık ilk sözde duyulsun, sonra doğal tonuna dön.",
    "careful": "Önce usulca nefes al. İlk söze ölçülü bir şaşkınlıkla gir, sonra kendi tonuna dön.",
    "quick": "Tek, kısa bir nefes çekip irkil. İlk heceyi net söyle, sesini yükseltmeden toparlan.",
}
PERSONAL_STYLE = "personal-reply-v1"
REACTION_STYLE = "reaction-bed-v1"
PERSONAL = radio_personal.READINGS
STYLES = (LEGACY_STYLE, PREVIOUS_STYLE, STYLE)
LABELS = {"hold": "Şaşkınlıkla soluğunu tutma", "swallow": "Kaygıyla yutkunma",
          "consider": "Cevabı tartma", "disbelief": "Duyduğu söze inanamama",
          "receive": "Haberi sindirme"}
CUES = {
    "hold": "Son sözü duyunca soluğunu bir an tut. İlk söze doğal sesle gir.",
    "swallow": "Kaygını küçük bir yutkunmayla belli et. Sesini zorlamadan cevap ver.",
    "consider": "Son sözü sessizce tart. Karar verince tereddüdü bırakıp net cevap ver.",
    "disbelief": "Son sözü bir an tart. Kısa bir solukla, duyduğuna inanamadan ona sor.",
    "receive": "Haberi kısa bir nefesle karşıla. Sesini zorlamadan ilk sözü bul, sonra toparlan.",
}

# New takes only. Match the *way* the preceding words were delivered with
# the listener's own intention. No character names or script text in cues.
ECHOES = {"disbelief", "quiet_reveal", "urgent_reveal", "guarded_echo", "startled_echo"}
BEATS = {
    "quiet_reveal": ("Sakin açıklama → şaşkınlık", 540,
                     "Bunu böyle sakin söylemesine şaşır. Kısa bir soluk al, duyduğun söze takılıp sor."),
    "urgent_reveal": ("Telaş → şaşkınlık", 325,
                      "Telaşını duy. Soluğun bir an takılsın, kısa soruyla ne olduğunu anlamaya çalış."),
    "guarded_echo": ("Beklenmedik söz → temkin", 515,
                     "Duyduğun sözü sessizce tart. Soluğunu toparla, soruyu ölçülü bir kuşkuyla sor."),
    "startled_echo": ("Beklenmedik söz → irkilme", 345,
                      "Son sözle soluğun bir an tutulsun. Sorunun ilk vurgusunda şaşır, sonra toparlan."),
    "release": ("Güven veren haber → rahatlama", 460,
                "Haberin sonunu duyunca soluğunu bırak. İlk sözde gerginliğin çözülsün, sonra rahatça sürdür."),
    "reassure": ("Kaygı → güven verme", 305,
                 "Karşındakinin kaygısını duy. Yumuşak başla, son sözü güvenle söyle."),
}
NEWS = {
    "news_breath": ("Yeni haber · Kısa soluk", 420,
                    "Son sözü duyunca hafifçe nefes al. İlk kelimeyi net söyle, sonra kendi hızına dön."),
    "news_careful": ("Yeni haber · Temkinli karşılık", 490,
                     "Haberi bir an tart. İlk söze hafif tereddütle gir, cümleyi net bitir."),
    "news_startle": ("Yeni haber · Kısa irkilme", 315,
                     "Bir an soluğun takılsın. İlk heceyi yutmadan şaşkınlıkla karşılık ver."),
    "news_calm": ("Yeni haber · Ölçülü karşılık", 290,
                  "Haberi sessizce karşıla. Kısacık durup her zamanki sakin sesinle cevap ver."),
}
REACTIONS = {
    "smile_reply": ("Söze gülümseyerek karşılık", 285,
                    "Sözünün sonu yüzünü güldürsün. İlk sözü hafif gülümseyerek söyle, sonra doğal tonuna dön."),
    "small_breath": ("Şaşkınlıkla hafif soluk", 355,
                     "Son kelime seni şaşırtsın. Hafifçe soluk al, ilk heceyi net söyle. Sesini yükseltme."),
    "take_in": ("Duyduğunu tartma", 425,
                "Son sözü bir an sindir. Kararını bulunca cevaba doğal sesinle gir, sonunu netleştir."),
}
BEATS.update(REACTIONS)
BEATS.update(NEWS)
BEATS.update({key: (item.label, item.wait_ms, item.cue) for key, item in PERSONAL.items()})
LABELS.update({key: item[0] for key, item in BEATS.items()})
CUES.update({key: item[2] for key, item in BEATS.items()})

_SURE = re.compile(r"\b(?:sade ve kesin|sakin ve net|sogukkanlilikla|sakin bir kesinlikle|"
                   r"sakince|sakin bir sesle|olagan bir seymis gibi|sakinlikle|sakin (?:soyle|konus))\b")
_FAMILIAR = re.compile(r"\b(?:biliyordum|biliyorum|tahmin etmistim|sasirmadim|teyit\w*|"
                       r"bildigini|zaten biliyor\w*|dogrula\w*|sina|yokla|alay\w*|ironi\w*)\b")
_UNRELIABLE = re.compile(r"\b(?:saka\w*|alay\w*|rol yap\w*|taklit\w*|kandir\w*|gizle\w*|"
                         r"sakla\w*|sakin olma|telaslanma|panikleme|sesini degistir\w*|"
                         r"kesin konusma|sakin soyleme|sakin konusma|olmadan|degil)\b")
_GOOD_NEWS = re.compile(r"(?:(?:o|artik|simdi|hepimiz|herkes) )?(?:tehlike gecti|"
                        r"sag salim (?:geldi|dondu|dondum|donduk)|guvende(?:yim|yiz|ler)?|"
                        r"kurtulduk|kurtuldu|her sey yolunda|iyiyim|iyi(?:yiz|ler))")
_COMFORT = re.compile(r"^(?:ben )?(?:yanindayim|yaninizdayim|buradayim|merak etme(?:yin)?|"
                      r"korkma(?:yin)?|sakin ol(?:un)?|gececek)\b")
_REACTION = re.compile(r"(?:nasil yani|ne dedin(?:iz)?|yanlis mi duydum|nasil olur|bu nasil olur)")
_VETO = re.compile(
    r"\b(?:hemen|acele\w*|bekleme\w*|duraksamadan|tereddutsuz|tereddut etme|yutkunma\w*|"
    r"tutma\w*|sasirma\w*|duygusuz\w*|tepkisiz\w*|sogukkanli\w*|taklit\w*|"
    r"gibi|sanki|degil\w*|sakla\w*|gizle\w*|fisild\w*|bagir\w*|haykir\w*|kisik sesle|"
    r"tek nefeste|uzun (?:ara|es)|nefes al|soluk al|olmadan|anlat|aktar|hatirla)\b")
_SWALLOW = re.compile(r"\byutkun(?:up|arak|urken)?\b")
_HOLD = re.compile(r"\b(?:nefesini|solugunu) (?:bir an |kisaca )?tut(?:up|arak)?\b")
_THINK = re.compile(r"\b(?:tereddut (?:et|ederek)|kararsiz\w*|duraksayarak|cevabi tart|sozu ara)\b")
_DOUBT = re.compile(r"\b(?:duydugunu (?:anlamaya calis|sindir)|kulaklarina inanama\w*|"
                    r"inanamayarak|inanamadan|hayretle|saskinlikla|anlam vereme\w*)\b")
_NEWS = re.compile(r"\b(?:kotu|aci|sarsici|beklenmedik) haberi (?:sindir|kabulleneme\w*)\b")
_VISUAL = re.compile(r"\b(?:gordugune|gorduklerine|manzaraya|goruntuye|gorunce|"
                    r"\w+in adina|bakinca|okuyunca)\s+(?:bir an )?(?:sasir\w*|hayret\w*)\b")


def _echo(statement, question):
    """Match the final word in Turkish, allowing only a change of person."""
    def tokens(text):
        return re.findall(r"\w+", text.translate(str.maketrans("Iİ", "ıi")).lower())

    words = tokens(statement)
    if not words or len(words[-1]) < 3 or plain(words[-1]) in radio_turns.PARTICLES:
        return False
    last = words[-1]
    forms = {last}
    if len(last) >= 5 and re.search(r"[dt][ıiuü][mn]$", last):
        forms.add(last[:-1] + ("n" if last.endswith("m") else "m"))
    return bool(forms.intersection(tokens(question)))


def _response(before, line, cue, emotion, role, pair, *, responsive=False):
    # A repeated word can also be routine confirmation. Require evidence
    # of disbelief in the listener's own direction or authored emotion.
    if (radio_habits.surprise(role) == "soğukkanlı" or radio_turns.WAIT.search(cue)
            or re.search(r"\b(?:alay\w*|saka\w*|teyit\w*|sasirmadan|sakin\w*|olagan\w*|yavas\w*)\b", cue)):
        return None
    if _NEWS.search(cue) or (emotion in (None, "", "sorrow", "worry", "fear", "surprise")
                             and radio_emotion._direct_loss(before, line, pair)):
        return "receive"
    text = line["text"].strip()
    if (text.endswith("?") and len(text.split()) <= 5 and not re.search(r"[.!?…]", text[:-1])
            and not before["text"].rstrip().endswith("?")
            and (emotion in ("doubt", "surprise") or _DOUBT.search(cue))
            and (_echo(before["text"], text)
                 or (responsive and emotion == "surprise" and _REACTION.fullmatch(plain(text))))):
        return "disbelief"


def _heard(before, line, script, role, cue, kind):
    """A statement and its immediate answer must both support the reading."""
    source = plain(radio_emotion._parts(before, script)[1])
    last = re.split(r"[.!?…]+", before["text"].strip().rstrip(".!"))[-1].strip()
    if (not last or any(t.get("trust") or t.get("subtext") or t.get("undertone")
                        or t.get("projection") for t in (before, line))
            or _UNRELIABLE.search(source) or radio_emotion.MASK.search(source)
            or radio_turns.WAIT.search(cue) or _UNRELIABLE.search(cue)
            or _HOLD.search(cue) or _SWALLOW.search(cue) or _THINK.search(cue)):
        return
    sent = before.get("emotion") or radio_emotion._hint(source)
    if kind == "disbelief" and line.get("emotion") in (None, "surprise", "doubt"):
        manner = radio_habits.surprise(role)
        if manner == "temkinli":
            return "guarded_echo"
        if manner == "kolay irkilir":
            return "startled_echo"
        if sent in ("urgency", "fear", "worry"):
            return "urgent_reveal"
        if _SURE.search(source) and sent not in ("anger", "sorrow"):
            return "quiet_reveal"
    if kind or "?" in line["text"]:
        return
    if (line.get("emotion") == "relief" and _GOOD_NEWS.fullmatch(plain(last))
            and sent not in ("fear", "anger", "worry", "urgency", "sorrow")):
        return "release"
    if (sent in ("fear", "worry") and line.get("emotion") in (None, "resolve")
            and _COMFORT.search(plain(line["text"]))
            and re.search(r"\b(?:yatistir\w*|teselli\w*|guven ver\w*|sakinlestir\w*)\b", cue)):
        return "reassure"


def _present(line, scene, members, frame):
    return (frame == "present" and line.get("speaker") in members and line.get("perspective", "scene") == "scene"
            and (line.get("space") or scene.get("space")) not in ("telephone", "none")
            and not radio_address._QUOTED.search(line["text"])
            and not radio_address._REPORT.search(plain(line["text"])))


def prepare(script):
    """Freeze a role-specific response in new scripts only, before take signatures."""
    if script.get("listening_style") not in STYLES:
        return
    modern = script["listening_style"] != LEGACY_STYLE
    responsive = script["listening_style"] == STYLE
    frames = radio_context.frames(script)
    cast = script.get("cast") or {}
    for scene in script["scenes"]:
        lines = scene["lines"]
        members = {t.get("speaker") for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        played = set()
        last = -3
        previous_ok = False
        for i, line in enumerate(lines):
            line.pop("listening", None)
            slot = line.get("speaker")
            present = _present(line, scene, members, next(frames))
            can_reply, previous_ok = present and previous_ok, present
            if not can_reply or i-last < 3:
                continue
            before = lines[i-1]
            # Only a closing bridge can move behind the listener's last
            # question. Other musical and physical cues retain priority.
            bridge = (modern and scene is script["scenes"][-1] and i == len(lines)-1
                      and line.get("music_cue") == "sting_bridge" and line.get("after", "none") == "none")
            if ((before.get("pause_ms") or 0) < 0 or (line.get("pause_ms") or 0) < 0
                    or (i > 1 and (lines[i-2].get("pause_ms") or 0) < 0)
                    or any(line.get(k) for k in ("physical_beat", "perception", "undertone", "insight",
                                                "hesitation_after", "subtext", "sound_reply", "sound_beat"))
                    or radio_turns.protected(before, dict(line, music_cue="none") if bridge else line)
                    or (modern and radio_habits.in_disguise(script, before, line))
                    or before["text"].rstrip().endswith(("…", "...", "—", "–"))
                    or radio_address.listener(before, cast, members) != slot):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            if (_VETO.search(cue) or radio_turns.CUT.search(cue) or radio_turns.FAST.search(cue)
                    or (modern and _VISUAL.search(cue))
                    or line.get("emotion") in ("neutral", "anger", "urgency")
                    or (line.get("emotion") == "relief" and not responsive)):
                continue
            emotion = line.get("emotion") or radio_emotion._hint(cue)
            if (responsive and (_FAMILIAR.search(cue) or _FAMILIAR.search(plain(line["text"])))
                    and (emotion in ("surprise", "doubt") or _DOUBT.search(cue))):
                continue
            role = cast.get(slot) or {}
            kind = (_response(before, line, cue, emotion, role, len(members) == 2,
                              responsive=responsive) if modern else None)
            heard = _heard(before, line, script, role, cue, kind) if responsive else None
            if heard:
                kind = heard
            elif line.get("emotion") == "relief":
                continue
            elif _SWALLOW.search(cue) or (emotion in ("worry", "fear")
                                       and re.search(r"\b(?:bogazin dugumlen\w*|guclukle konus)\b", cue)):
                kind = "swallow"
            elif _HOLD.search(cue) or (not kind and emotion == "surprise"
                                      and radio_habits.surprise(role) != "soğukkanlı"):
                kind = "hold"
            elif _THINK.search(cue) or (emotion == "doubt" and before["text"].rstrip().endswith("?")):
                kind = "consider"
            if not kind and responsive and script.get("personal_style") == PERSONAL_STYLE:
                source = plain(radio_emotion._parts(before, script)[1])
                kind = radio_personal.choose(before, line, cast, members, source, cue)
            if not kind or (bridge and kind not in ECHOES):
                continue
            key = (slot, "disbelief" if kind in ECHOES else "personal" if kind in PERSONAL else kind)
            if key not in played:
                line["listening"] = kind
                played.add(key)
                last = i


_NEW_REPLY = re.compile(r"(?:sahi mi|gercekten mi|bu dogru mu|nasil yani|olamaz|"
                        r"buna inanamiyorum|inanamiyorum|hic aklima gelmezdi|bunu bilmiyordum)")
_NO_NEWS = re.compile(r"\b(?:itiraf\w*|hayal\w*|gordug\w*|gorunce|okuyunca|manzara\w*|"
                      r"bekliyordum|bekledigim|sasirmadan|duraksama|nefes\w*|soluk\w*|"
                      r"irkilme\w*|sakin\w*|tepkisiz\w*|sasirmam\w*)\b")


def _first_news(before, line, cue, source, number):
    """A marked discovery needs the right subject, sender and recipient."""
    fact, heard = before.get("insight") or {}, line.get("insight") or {}
    answer = plain(line["text"])
    if (_FAMILIAR.search(answer+" "+cue) or _NO_NEWS.search(answer+" "+cue)
            or radio_knowledge._ALREADY.search(answer)
            or radio_knowledge._PRETEND.search(source+" "+cue)
            or radio_knowledge._WITHHELD.search(source) or "itiraf" in source
            or before["text"].rstrip().endswith(("?", "…", "...", "—", "–"))
            or _VISUAL.search(cue) or radio_emotion.MASK.search(cue)):
        return False
    surprised = line.get("emotion") == "surprise" or radio_emotion._hint(cue) == "surprise" or _DOUBT.search(cue)
    if fact or heard or before.get("knowledge") or line.get("knowledge"):
        return (fact.get("kind") == "tell" and heard.get("kind") == "discover"
                and not fact.get("private") and not heard.get("private")
                and heard.get("source") == number-1 and fact.get("topic") and fact["topic"] == heard.get("topic")
                and fact.get("listener") == line.get("character")
                and (surprised or _NEW_REPLY.fullmatch(answer) or _THINK.search(cue)))
    # Without a knowledge track require both an unmistakable answer and an acting note.
    return surprised and _NEW_REPLY.fullmatch(answer) and not radio_knowledge._UNCERTAIN.search(plain(before["text"]))


def prepare_news(script):
    """Leave directed beats, confessions and existing handoffs in charge of their timing."""
    if script.get("news_reaction_style") != NEWS_STYLE or script.get("listening_style") != STYLE:
        return
    cast = script.get("cast") or {}
    frames = radio_context.frames(script)
    number = 0
    for scene in script["scenes"]:
        lines = scene["lines"]
        members = {t["speaker"] for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        played = set()
        previous_ok = False
        for i, line in enumerate(lines):
            number += 1
            slot = line.get("speaker")
            present = _present(line, scene, members, next(frames))
            pair, previous_ok = previous_ok and present, present
            if line.get("listening") in NEWS:
                line.pop("listening")
            if not pair or slot in played:
                continue
            before = lines[i-1]
            if (line.get("listening") not in (None, "hold", "consider")
                    or line.get("emotion") not in (None, "surprise", "doubt")
                    or before.get("emotion") in ("anger", "urgency", "sorrow")
                    or any(t.get("listening") for t in lines[max(0, i-2):i]+lines[i+1:i+3])
                    or any((t.get("pause_ms") or 0) < 0 for t in lines[max(0, i-2):i+1])
                    or any(t.get(k) for t in (before, line) for k in (
                        "physical_beat", "perception", "undertone", "hesitation_after", "subtext",
                        "sound_reply", "sound_beat", "pace_turn", "turn_return", "emotion_arc", "projection", "trust"))
                    or radio_turns.protected(before, line) or radio_habits.in_disguise(script, before, line)
                    or before["speaker"] == slot or radio_address.listener(before, cast, members) != slot):
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            source = plain(radio_emotion._parts(before, script)[1])
            if (_VETO.search(cue) or radio_turns.CUT.search(cue) or radio_turns.FAST.search(cue)
                    or radio_turns.WAIT.search(cue) or _HOLD.search(cue) or _SWALLOW.search(cue)
                    or not _first_news(before, line, cue, source, number)):
                continue
            manner = radio_habits.surprise(cast.get(slot) or {})
            if _THINK.search(cue) or line.get("emotion") == "doubt":
                manner = "temkinli"
            line["listening"] = {"temkinli": "news_careful", "kolay irkilir": "news_startle",
                                 "soğukkanlı": "news_calm"}.get(manner, "news_breath")
            played.add(slot)


_SMILE = re.compile(r"\b(?:gulumseyerek|gulumsemeyle|gulumse|yuzun gulsun|sakasina gulums\w*)\b")
_PLAYFUL = re.compile(r"\b(?:takil|takilarak|sakaci\w*|saka yap|espri\w*|neseyle|muzip\w*|gulums\w*)\b")
_WARM_REPLY = re.compile(r"^(?:sen de hic degismemissin|hic degismemissin|yine bildigin gibi|"
                         r"bunu diyecegini biliyordum|beni iyi taniyorsun|haklisin|elbette|tabii)\b")
_CONSIDER = re.compile(r"\b(?:duydugunu|soyledigini|sozunu|soylediklerini|(?:son )?sozu) "
                       r"(?:(?:bir an|kisaca) )?(?:tart|sindir|dusun|degerlendir)\b")
_SURPRISED = re.compile(r"\b(?:sasir|sasirarak|saskinlikla|hayretle|inanamayarak|beklemiyordun)\b")
_CAUTION = re.compile(r"\b(?:alay\w*|ironi\w*|igney\w*|kucumse\w*|sahte\w*|yapmacik\w*|aciyla|"
                       r"gulme|gulumseme|gulumsuz\w*|gulumsemeden|gulmeden|soguk\w*|agla\w*|"
                       r"gulums\w* bastir|uzgun\w*|ofke\w*|taklit\w*|kork\w*|"
                       r"bekle|durakla\w*|es ver|belli etme|tepki verme|soluk\w*|nefes\w*)\b")


def _small_reply(before, line, cue, source, role):
    """A listener reacts to the partner, never to a stage action or a quoted remark."""
    answer = plain(line["text"])
    if (_CAUTION.search(cue) or _CAUTION.search(source) or _VISUAL.search(cue)
            or radio_emotion.MASK.search(cue) or radio_emotion.MASK.search(source)
            or _VETO.search(cue) or _HOLD.search(cue) or _SWALLOW.search(cue)
            or any(radio_turns.CUT.search(c) or radio_turns.FAST.search(c)
                   or radio_turns.WAIT.search(c) for c in (source, cue))
            or radio_turns.classify(before, line) in ("urgent", "interrupt")):
        return
    if (line.get("emotion") in (None, "surprise") and radio_habits.surprise(role) != "soğukkanlı"
            and not before["text"].rstrip().endswith("?") and not _FAMILIAR.search(cue+" "+answer)
            and (_SURPRISED.search(cue) or line.get("emotion") == "surprise")
            and (re.search(r"\b(?:duyduguna|duyunca|sozune|soyledigine)\b", cue)
                 or re.match(r"^(?:bunu beklemiyordum|sen miydin|hic dusunmemistim|demek sen|gercekten mi)\b",
                             answer))):
        return "small_breath"
    if line.get("emotion") in (None, "doubt") and _CONSIDER.search(cue):
        return "take_in"
    if (_SMILE.search(cue) and not line.get("emotion")
            and (re.search(r"\b(?:sozune|sakasina|esprisine|karsilik ver)\b", cue)
                 or (_PLAYFUL.search(source) and _WARM_REPLY.search(answer)
                     and re.fullmatch(r"(?:hafifce )?gulumse(?:yerek (?:soyle|cevap ver))?", cue)))):
        return "smile_reply"


def prepare_reactions(script):
    """Fill unclaimed turns after the story, news and personal reactions are known."""
    if script.get("listener_style") != LISTENER_STYLE or script.get("listening_style") != STYLE:
        return
    cast = script.get("cast") or {}
    frames = radio_context.frames(script)
    for scene in script["scenes"]:
        lines = scene["lines"]
        members = {t["speaker"] for t in lines if t["speaker"] != "N"
                   and t.get("perspective", "scene") == "scene"}
        present = [_present(t, scene, members, next(frames)) for t in lines]
        for t in lines:
            if t.get("listening") in REACTIONS:
                t.pop("listening")
        played = set()
        for i in range(1, len(lines)):
            a, b = lines[i-1:i+1]
            if (not (present[i-1] and present[i]) or a["speaker"] == b["speaker"]
                    or b.get("listening") not in (None, "consider", "hold")
                    or any(t.get("listening") for t in lines[max(0, i-2):i]+lines[i+1:i+3])
                    or any(t.get("pause_ms", 0) < 0 for t in lines[max(0, i-2):i+1])
                    or a["text"].rstrip().endswith(("…", "...", "—", "–"))
                    or radio_turns.protected(a, b) or radio_habits.in_disguise(script, a, b)
                    or any(t.get("emotion") in ("anger", "fear", "sorrow", "urgency", "worry", "shame")
                           or any(t.get(k) for k in ("physical_beat", "perception", "undertone", "insight",
                               "hesitation_after", "subtext", "sound_reply", "sound_beat", "pace_turn",
                               "turn_return", "emotion_arc", "projection", "trust", "knowledge", "affection", "hurt"))
                           for t in (a, b))
                    or radio_address.listener(a, cast, members) != b["speaker"]
                    or radio_address.listener(b, cast, members) != a["speaker"]):
                continue
            source, cue = (plain(radio_emotion._parts(t, script)[1]) for t in (a, b))
            kind = _small_reply(a, b, cue, source, cast.get(b["speaker"]) or {})
            if kind and (b["speaker"], kind) not in played:
                b["listening"] = kind
                played.add((b["speaker"], kind))


def prepare_intakes(script):
    """Refine one existing reaction, never add another beat or a sound effect."""
    if script.get("intake_style") != INTAKE_STYLE or script.get("listening_style") != STYLE:
        return
    cast = script["cast"]
    frames = radio_context.frames(script)
    number = 0
    for scene in script["scenes"]:
        lines = scene["lines"]
        members = {t["speaker"] for t in lines if t.get("speaker") in cast
                   and t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
        used = set()
        previous = False
        for i, line in enumerate(lines):
            number += 1
            line.pop("intake", None)
            present = _present(line, scene, members, next(frames))
            pair, previous = previous and present, present
            kind = reading(script, line)
            slot = line.get("speaker")
            if (not pair or slot in used or line.get("emotion") not in (None, "surprise")
                    or not (kind in NEWS or kind in ECHOES or kind == "small_breath")):
                continue
            before = lines[i-1]
            if (before["speaker"] == slot or radio_turns.protected(before, line)
                    or radio_address.listener(before, cast, members) != slot
                    or radio_address.listener(line, cast, members) != before["speaker"]
                    or radio_habits.in_disguise(script, before, line)
                    or any(t.get("pause_ms", 0) < 0 or any(t.get(k) for k in (
                        "pace_turn", "turn_return", "physical_beat", "perception", "trust", "undertone",
                        "subtext", "sound_beat", "sound_reply", "projection", "hurt", "affection"))
                           for t in (before, line))):
                continue
            source, cue = (plain(radio_emotion._parts(t, script)[1]) for t in (before, line))
            if line.get("emotion") != "surprise" and not _SURPRISED.search(cue):
                continue
            if (line.get("notices") == "miss" or _CAUTION.search(cue) or _UNRELIABLE.search(source) or _VETO.search(cue)
                    or _HOLD.search(cue) or _THINK.search(cue) or _NO_NEWS.search(cue)
                    or radio_knowledge._WITHHELD.search(plain(before["text"])) or "itiraf" in source
                    or _FAMILIAR.search(cue+" "+plain(line["text"])) or radio_emotion.MASK.search(cue)
                    or radio_turns.FAST.search(cue) or radio_turns.CUT.search(cue)
                    or radio_turns.WAIT.search(cue) or before["text"].rstrip().endswith("?")
                    or radio_knowledge._UNCERTAIN.search(plain(before["text"]))):
                continue
            if any(t.get("knowledge") or t.get("insight") for t in (before, line)):
                if not _first_news(before, line, cue, source, number):
                    continue
            manner = radio_habits.surprise(cast[slot])
            if manner == "soğukkanlı":
                continue
            form = {"temkinli": "careful", "kolay irkilir": "quick"}.get(manner, "light")
            line["intake"] = {"form": form, "source": number-1}
            used.add(slot)


def freeze_intakes(script, scenes):
    """A higher priority cue or a long voice description may displace the intake."""
    if script.get("intake_style") != INTAKE_STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for group in directed["lines"] for t in group.get("turns", [group]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if mark := line.get("intake"):
                mark["directed"] = turn.get("_intake") == mark["form"]


def directed_intake(script, line, source):
    mark = line.get("intake") or {}
    if (script.get("intake_style") == INTAKE_STYLE and mark.get("directed")
            and mark.get("source") == source and mark.get("form") in INTAKES):
        return mark["form"]


def reading(script, line):
    kind = line.get("listening")
    style = script.get("listening_style")
    if isinstance(kind, str) and kind in REACTIONS and script.get("listener_style") != LISTENER_STYLE:
        return
    if isinstance(kind, str) and kind in NEWS and script.get("news_reaction_style") != NEWS_STYLE:
        return
    if isinstance(kind, str) and kind in PERSONAL and script.get("personal_style") != PERSONAL_STYLE:
        return
    if (style in STYLES and isinstance(kind, str) and kind in CUES
            and (style == STYLE or (style == PREVIOUS_STYLE and kind not in BEATS)
                 or kind in ("hold", "swallow", "consider"))):
        return kind


def bridge_start(row, lead, limit, original):
    """Wait for the last short reply, provided there is room for the musical phrase."""
    note = row.get("listening") or {}
    if (note.get("kind") in ECHOES and row.get("music_cue") == "sting_bridge"
            and 0 < row["end_ms"]-row["start_ms"] <= 3000):
        after = lead + row["end_ms"]/1000 + .12
        if after + 2.0 <= limit:
            return after
    return original
