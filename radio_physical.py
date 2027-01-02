"""Brief, actor-local physical direction. Never synthesize a breath or edit the words."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_turns
from radio_reaction import plain
from radio_profiles import MOVING_STATES

STYLE = "physical-v1"
GESTURE_STYLE = "gesture-v1"
INTERACTION_STYLE = "interaction-v1"
PROP_STYLE = "prop-space-v1"
SYNC_STYLE = "gesture-sync-v2"
SYNC_STYLES = ("gesture-sync-v1", SYNC_STYLE)
TEARS_STYLE = "held-tears-v1"
EFFORT_STYLE = "effort-v1"
MOVEMENT_VOICE_STYLE = "movement-voice-v1"
POSTURE_STYLE = "posture-v1"
RECOVERY_STYLE = "breath-recovery-v1"
EMOTION_STYLE = "effort-emotion-v1"


class Reading(NamedTuple):
    label: str
    onset: str
    recovery: str
    pause_ms: int


READINGS = {
    "winded": Reading("Koşudan sonra",
                      "Soluğun kısa. Sözleri anlam gruplarında böl, heceleri tam söyle. Ek ses çıkarma.",
                      "Nefesin düzene giriyor. Cümleyi kendi ritminde tamamla.", 470),
    "waking": Reading("Yeni uyanmış",
                      "İlk söz biraz ağır gelsin, sonra dikkatin açılsın. Esnemeden net konuş.",
                      "Dikkatin açıldı. İlk sözü tartıp doğal hızına dön.", 505),
    "holding_tears": Reading("Ağlamasını tutuyor",
                             "Sesin bir an hafif titresin. Ağlamadan toparlan, son heceyi net söyle.",
                             "Sözün başında kendini topla. Sesin durulsun, duyguyu içinde tut.", 490),
}

# Fallback for a clear, local acting note only. Dialogue is never positive evidence.
_LOCAL = {
    "winded": re.compile(r"\b(?:nefes nefese|soluk soluga|kosudan sonra solugun kesik)\b"),
    "waking": re.compile(r"\b(?:uykudan yeni uyan(?:din|mis|irken)|yeni uyanmis|mahmur bir sesle)\b"),
    "holding_tears": re.compile(r"\b(?:aglamani|gozyaslarini|goz yaslarini) (?:tut|tutarak|bastir|gizle)\b"),
}
# These are actor instructions, never a search of the words spoken on air.
_RESTRAIN = re.compile(
    r"\b(?:aglamamak icin (?:kendini tut|diren|dudagini isir)|aglamamaya (?:calis|calisarak)|"
    r"(?:aglamani|goz ?yaslarini) (?:zorla |guclukle )?(?:tut|tutarak|tutmaya calis|bastir|bastirarak|gizle|sakla))\b")
_CONFLICT = re.compile(
    r"\b(?:aglamasini|goz ?yaslarini (?:tutan|bastiran|gizleyen)|aglamamak icin kendini tutan|"
    r"(?:onun|baskasinin|cocugun|karsindakinin) goz ?yaslarini|bastirma|saklama|"
    r"titretme|titremeden|titremesin|titremeyen|aglar gibi|aglamaya basla|aglamayi birak|"
    r"sesin duzeldi|kendini topladin|sesin duruldu|rol yap|numara yap)\b")
_SETTLE = "Titremeyi tekrarlama. Duygun sürsün, kendi konuşma ritmine yumuşakça dön."
_HELD = {
    "brief": Reading("Ağlamasını tutuyor",
                     "Ağlamanı tut. Sesin bir an çok hafif titreyip durulsun. Sözü uzatma, son sesi yutma.",
                     _SETTLE, 490),
    "phrase": Reading("Ağlamasını tutuyor",
                      "Ağlamanı tut. İlk vurguda sesin bir kez hafif titresin. Söz ilerledikçe durul, son heceyi net söyle.",
                      _SETTLE, 490),
}

_CATCH = "Soluğun düzene girsin. Kendi hızına dön, son heceyi tamamla."
_STAND = "Duruşun oturdu. Öfken yalnız vurguda kalsın, doğal hızına dön."
_EFFORT = {
    "posture": {
        "rise": Reading("Ayağa kalkış",
                        "Kalkarken ilk anlam aralığında bir an dur. Doğrulunca sözü tamamla, hece yutma.",
                        _CATCH, 310),
        "brisk": Reading("Hızlı yürüyüş",
                         "Hızlı adımda soluğun biraz kısalsın. Söz öbekleri arasında nefesini tazele, heceleri yutma.",
                         _CATCH, 300),
        "rise_brisk": Reading("Kalkıp hızla yürüme",
                              "Kalkışta ilk anlam aralığında kısaca dur. Hızlı adımda soluğun biraz kısalsın, heceler net kalsın.",
                              _CATCH, 315),
        "sit": Reading("Otururken gevşeme",
                       "Oturunca omuzların gevşesin. Soluğu bırakıp sözü doğal hızında sürdür. İç çekme.",
                       _CATCH, 360),
    },
    "lifting": {
        "brief": Reading("Yükü kaldırıyor", "Yükü alırken sözü kısa, sıkı ve net ver. İnleme.",
                         "Yük dengede. İlk sözü rahatlat, tınıyı koru.", 335),
        "phrase": Reading("Yükü kaldırıyor", "Kaldırırken ilk vurgu biraz sıkışsın. Anlam arasında soluk al, son hece net kalsın.",
                          "Yük dengede. İlk sözü rahatlat, tınıyı koru.", 430),
    },
    "carrying": {
        "brief": Reading("Yük taşıyor", "Yükü tutarken kısa solukla net söyle. Sesini kalınlaştırma.",
                         "Soluğu dengele, sesi zorlamadan sürdür.", 320),
        "phrase": Reading("Yük taşıyor", "Ağırlığı taşı. Söz öbeklerini biraz kısalt, nefesi aralarında tazele. İnleme.",
                          "Soluğu dengele, sesi zorlamadan sürdür.", 415),
    },
    "setting_down": {
        "release": Reading("Yükü bırakıyor", "İlk sözde ağırlığı hisset. Yük elinden çıkınca soluğun açılsın. Son heceyi tamamla.",
                           "Omuzların rahatladı. Kendi konuşma ritmine dön, ek ses çıkarma.", 385),
    },
    "climbing": {
        "brief": Reading("Yokuş veya merdiven çıkıyor", "Çıkarken sözü bir adım arasına sığdır. Hece yutma.",
                         _CATCH, 350),
        "phrase": Reading("Yokuş veya merdiven çıkıyor", "Çıkarken kısa öbeklerle konuş. Anlam arasında soluğunu tazele. Hece yutma.",
                          _CATCH, 455),
    },
    "walking": {
        "stride": Reading("Yürüyerek konuşuyor", "Adımların akışı söze hafifçe geçsin. Nefesin rahat, vurguların serbest kalsın.",
                          "Durunca sözü biraz yay. Kendi ritmine dön.", 275),
    },
    "winded": {
        "stairs": Reading("Hızlı tırmanıştan sonra",
                          "Tırmanışı yeni bitirdin. İlk sözde soluğun biraz kısa, hecelerin net olsun. Ek ses çıkarma.",
                          _CATCH, 430),
        "brief": Reading("Koşudan sonra kısa söz",
                         "Tek kısa solukta net söyle. Son heceyi koru, ek ses çıkarma.", _CATCH, 365),
        "phrase": Reading("Koşudan sonra konuşma",
                          "Kısa solukla gir. Anlam aralarında toparlan, sonunu net söyle. Ek ses çıkarma.",
                          _CATCH, 470),
    },
    "rising_angry": {
        "firm": Reading("Öfkeyle ayağa kalkış",
                        "Ayağa kalkışın gücünü ilk vurguya ver. Bağırmadan kararlı bitir.", _STAND, 265),
        "contained": Reading("Öfkesini tutarak ayağa kalkış",
                             "Kalkarken ilk sözü sıkı tut. Öfkeni bastır, heceleri açık bırak.", _STAND, 330),
    },
}
_ARRIVE = re.compile(r"\b(?:kosarak|kosup|kosar adim) (?:iceri |yanina |buraya )?"
                     r"(?:gel|geldin|gir|girdin|yetis|yetistin)\b")
_RISE = re.compile(r"\b(?:ayaga|yerinden|sandalyeden|koltuktan|kanepeden) "
                   r"(?:(?:ofkeyle|hiddetle|hizla|birden) )?(?:kalk|kalkip|kalkarken|firla|firlayip|firlarken)\b")
_ANGER = re.compile(r"\b(?:ofkeyle|ofkelenip|hiddetle|kizginlikla|ofkeli|ofkeni (?:dizginle|tut|bastir))\b")
_CONTAIN = re.compile(r"\b(?:ofkeni (?:tut|dizginle|kontrol et|bastir)|kontrollu|olculu|kendini tut)\b")
_NO_EFFORT = re.compile(
    r"\b(?:sanki|gibi|hayal\w*|rol yap\w*|otur(?!dugun yerden)\w*|kalkma\w*|kosma\w*|firlama\w*|"
    r"(?:kosarak|kosup) (?:iceri )?(?:gelen|giren|gelme\w*|girme\w*)|ayaga (?:kalkan|firlayan)|"
    r"nefes nefese kalma|solugun yerinde|"
    r"ofkelenme\w*|ofkeli olma|ofken gecti|sakin kal|nefesin normal|dun|gecmiste|daha once)\b")


_LOAD = (r"(?:bavulu|valizi|sandigi|koliyi|kasayi|cuvali|cantayi|yuku|paketi|sepeti|mobilyayi|masayi|"
         r"dolabi|sedyeyi|bidonu|sirt cantasini|bavulunu|cantani|valizini|yukunu|yuk|esyalari)")
_HEAVY = re.compile(r"\b(?:agir|agirligi|agirligini|yuk|yuku|yukunu|iki elinle|guclukle|zorlanarak|zorlanirken)\b")
_MOVES = {
    "lifting": re.compile(rf"\b{_LOAD} (?:\w+ ){{0,3}}(?:kaldir|kaldirirken|kaldirip|sirtlanirken|omzuna alirken)\b"),
    "carrying": re.compile(rf"\b{_LOAD} (?:\w+ ){{0,3}}(?:tasirken|tasiyarak|tasiyorsun|tutarken|gotururken)\b"),
    "setting_down": re.compile(rf"\b{_LOAD} (?:\w+ ){{0,3}}(?:indir|indirirken|indirip|indirince|birakirken|birakip|birakinca|koyarken|uzat|uzatirken|devrederken|devredince)\b"),
    "climbing": re.compile(r"\b(?:merdiven\w*|basamak\w*|yokus\w*) (?:hizla |agir agir )?(?:cikarken|tirmanirken|cikarak)\b"),
    "walking": re.compile(r"\b(?:yururken|yuruyerek|adim atarken) (?:konus|soyle|yanit ver|cevap ver|sor)\b"),
}
_NO_MOVE = re.compile(
    r"\b(?:sanki|gibi|hayal\w*|mecaz\w*|dun|yarin|eskiden|gecmis\w*|hafif|agir degil|hatirla\w*|"
    r"rol yap\w*|numara yap\w*|anlat\w*|aktar\w*|istenen|iste|rica et|emret|seyret\w*|izle\w*|"
    r"dinle\w*|bakarken|bakarak|karsindaki\w*|baskasi\w*|otur\w*|dururken|beklerken|"
    r"(?:kaldir|birak|tas[i]?|indir|uzat|tirman|cik|yuru)(?:ma\w*|me\w*|an|yen|iyor|iyorlar|yor|di|ti)|"
    r"nefesin normal|zorlanma\w*|yorgun degil\w*|tasi[yr]an|kaldiran|elinde tutan|cikan|"
    r"(?:basini|gozlerini|sesini|kasini|kaslarini|bakislarini) (?:yavasca )?(?:kaldir|indir)\w*|"
    r"onun|baskasina|kaldirmadan|cikmadan|yuruyen|tasiman gerekmiyor|adim atma)\b")
_STOPPED = re.compile(r"\b(?:durup|durdun|durunca|soluklan|soluklanarak|sahanliga vardin|zirveye vardin)\b")
_STAIR_ARRIVAL = re.compile(
    r"\b(?:(?:hizla|kosarak|aceleyle) (?:merdivenler(?:i|den)|basamaklari|yokusu)|"
    r"(?:merdivenler(?:i|den)|basamaklari|yokusu) (?:hizla|kosarak|aceleyle|ikiser ikiser)) "
    r"(?:ciktin|tirmandin|(?:cikip|tirmanip) (?:durdun|dur|soluklan|sahanliga vardin))\b")
_LANDING = re.compile(
    r"\b(?:(?:sahanlikta|yukarida|zirvede|son basamakta|merdivenin basinda|ust katta) "
    r"(?:dur|bekle|durduktan sonra)|(?:sahanliga|yukariya|ust kata|zirveye) (?:ulas|ulastin|var|vardin)|"
    r"merdivenleri (?:ciktin|bitirdin)|tirmanisi bitirdin)\b")
_STILL_CLIMBING = re.compile(r"\b(?:merdiven\w*|basamak\w*|yokus\w*) (?:cikmaya|tirmanmaya) devam et\b")
_RECOVERED = re.compile(
    r"\b(?:(?:solugun|nefesin) (?:normal\w*|acildi|yerinde|duzene girdi)|"
    r"(?:nefesini|solugunu) (?:topladin|duzelttin)|yorgunlugun gecti|dinlendin)\b")

# Estimated scene time is only used to retire acting cues before recording.
# The studio always uses the real audio for its pauses.
_EASE_MS = 6500
_RESTED_MS = 12500
_PHASES = {
    "continuing": ("Tırmanış sürüyor", "Aynı adımla devam et. Kısa soluklarını koru. Heceleri tamamla, ek ses çıkarma."),
    "easing": ("Soluk açılıyor", "Soluğun hâlâ biraz kısa. Sözün sonuna doğru biraz açılsın. Hece yutma, ek ses çıkarma."),
    "settled": ("Doğal ritme dönüş", "Soluğun artık rahat. İlk vurgudan itibaren kendi konuşma ritmine dön. Ek ses çıkarma."),
}


class _Breath(NamedTuple):
    source: int
    kind: str
    shape: str
    since_ms: int
    phase: str


def _speech_ms(text):
    tokens = plain(text).split()
    syllables = sum(max(1, sum(c in "aeiou" for c in word)) for word in tokens)
    return max(300, 180*syllables)


def _recover(state, line, cue, now, repeat, *, combined):
    """Advance only on this actor's turn. A pause alone cannot end a climb."""
    if repeat:
        line["effort_repeat"] = True
    if state.phase == "settled":
        return state if repeat else None
    # "Hızla" in a copied stair direction describes the steps, not the answer.
    speech = _MOVES["climbing"].sub("", _STAIR_ARRIVAL.sub("", cue)) if repeat else cue
    if ((line.get("emotion") and not combined) or _distant(line) or radio_turns.FAST.search(speech)
            or line.get("movement") not in (None, "still")
            or any(line.get(k) for k in ("body_action", "silent_beat", "sound_beat", "reply_intent",
                                         "hesitation_after", "rethink", "listening", "affection", "insight"))):
        return
    elapsed = now-state.since_ms
    if state.phase in ("climbing", "continuing"):
        if not (_STOPPED.search(cue) or _LANDING.search(cue)):
            if state.phase == "climbing" and (repeat or _STILL_CLIMBING.search(cue)):
                line["physical_beat"] = dict(kind=state.kind, source=state.source, shape=state.shape,
                                             stage="sustain", phase="continuing")
                return state._replace(phase="continuing")
            return state
        state = state._replace(since_ms=now)
        elapsed = 0
    phase = "settled" if state.phase == "easing" or elapsed >= _EASE_MS else "easing"
    line["physical_beat"] = dict(kind=state.kind, source=state.source, shape=state.shape,
                                 stage="recovery", phase=phase)
    return state._replace(phase=phase)


def _distant(line):
    return (line.get("projection") or {}).get("kind") in ("far", "call", "away", "approach")


def _movement(tag, cue, other_names):
    # The local actor note may corroborate an authored state, never the spoken text.
    if _NO_MOVE.search(cue) or "degil" in cue.split():
        return None
    # "Can ağır bavulu kaldırırken" and "bavulu Can'a uzat" have different movers.
    if any(re.search(rf"\b{re.escape(name)}\b(?! y?[ae]\b)", cue) for name in other_names):
        return None
    kinds = {kind for kind, pattern in _MOVES.items() if pattern.search(cue)}
    if tag in MOVING_STATES:
        return tag if not kinds or kinds == {tag} else None
    if tag or len(kinds) != 1:
        return None
    kind = kinds.pop()
    if kind in ("lifting", "carrying", "setting_down") and not _HEAVY.search(cue):
        return None
    return kind


def effort_reading(beat):
    if isinstance(beat.get("kind"), str) and isinstance(beat.get("shape"), str):
        reading = _EFFORT.get(beat["kind"], {}).get(beat["shape"])
        phase = beat.get("phase")
        if reading and beat.get("stage") == "sustain" and phase == "continuing":
            return reading._replace(onset=_PHASES[phase][1])
        if reading and beat.get("stage") == "recovery" and phase in ("easing", "settled"):
            return reading._replace(recovery=_PHASES[phase][1])
        return reading


def performance(beat):
    """Use the same shape for the spoken cue, the studio pause and the listening guide."""
    if beat["kind"] == "rising_angry":
        return effort_reading(beat) or _EFFORT["rising_angry"]["firm"]
    return effort_reading(beat) or held_reading(beat) or READINGS[beat["kind"]]


# Keep the physical instruction about breath and the emotional one about
# inflection. Neither may ask for a different pitch, accent or vocal age.
_BREATH_CUES = {
    "brief": "Tek kısa solukta net söyle.",
    "phrase": "Kısa öbeklerle gir, heceleri tamamla.",
    "stairs": "Tırmanış bitti. Kısa solukla net gir.",
    "climbing": "Adım aralarında kısa ve net konuş.",
    "continuing": "Adımını ve kısa soluklarını koru.",
    "easing": "Soluğun hâlâ kısa, sona doğru açılsın.",
    "settled": "Soluğun düzeldi. Kendi ritmine dön.",
    "brisk": "Hızlı adımda soluğun biraz kısalsın.",
    "rise_brisk": "Kalkışta durakla, hızlanınca soluğun kısalsın.",
    "lifting": "Yükü alırken ilk sözü sıkı ve net ver.",
    "carrying": "Yükü taşırken kısa soluklarla net söyle.",
    "setting_down": "Yükü bırakırken soluğun açılsın.",
}
_INFLECTION = {
    "worry": "Kaygın son vurguda sezilsin.",
    "fear": "Korkunu ilk söze hafifçe taşı.",
    "sorrow": "Hüznünü cümle sonunda sezdir.",
    "anger": "Öfkeni bağırmadan ilk vurguya taşı.",
    "urgency": "Telaşı vurguyla ver, son heceyi koru.",
    "shame": "Mahcubiyetle gir, son sözü net bırak.",
    "doubt": "Tereddüdünü ilk sözde duyur.",
    "resolve": "Kararlılığın son sözde duyulsun.",
    "joy": "Sevincin sesine hafif bir gülüş katsın.",
    "surprise": "Şaşkınlığın ilk söze yansısın.",
    "relief": "Rahatlaman son vurguda duyulsun.",
}


def combined_cue(script, original, beat):
    """Read this actor's existing emotional arc, without inferring feelings from dialogue."""
    if (script.get("effort_emotion_style") != EMOTION_STYLE or script.get("recovery_style") != RECOVERY_STYLE
            or original.get("emotion") == "neutral" or not beat
            or beat.get("source") in ("exchange", "delivery", "exclamation", "mask")
            or beat.get("stage") == "held" or original.get("action_frame") == "reported"):
        return
    movement = original["physical_beat"]
    kind = movement["kind"]
    phase = movement.get("phase")
    if kind in ("winded", "climbing"):
        key = phase or ("climbing" if kind == "climbing" else movement["shape"])
    elif kind == "posture":
        key = movement["shape"]
        if key == "rise_brisk" and len(original["text"].split()) < 3:
            key = "brisk"
    elif kind in ("lifting", "carrying", "setting_down"):
        key = "settled" if movement["stage"] == "recovery" else kind
    else:
        return
    if key not in _BREATH_CUES:
        return
    # A release beat often still carries the old feeling's name.
    mood = "relief" if beat.get("stage") == "release" else beat.get("emotion")
    if mood not in _INFLECTION:
        return
    memory = beat.get("emotional_memory") or {}
    if memory.get("hidden"):
        return
    color = _INFLECTION[mood]
    noun, obj = radio_emotion.FEELING[mood]
    if beat.get("source") == "comfort":
        color = f"Biraz yumuşa, {noun.lower()} hâlâ duyulsun."
    elif memory.get("phase") == "reaction":
        color = radio_emotion.note(beat)
    elif beat.get("source") == "warning" or beat.get("stage") in ("rise", "peak"):
        color = f"{obj} son vurguda güçlendir, bağırma."
    elif beat.get("stage") == "carry":
        if beat.get("unresolved") or memory.get("sustained"):
            color = f"{noun} son vurguda sürsün."
        else:
            color = f"{obj} yalnız hafifçe sezdir."
    return mood, f"{_BREATH_CUES[key]} {color} Ek ses çıkarma."


def _effort_shape(script, line, kind, cue):
    if kind == "setting_down":
        return "release"
    if kind == "walking":
        return "stride"
    if kind in ("winded", "lifting", "carrying", "climbing"):
        return "brief" if len(line["text"].split()) <= 3 else "phrase"
    actor = (script.get("cast") or {}).get(line["speaker"]) or {}
    habit = (actor.get("speech") or {}).get("anger")
    return "contained" if _CONTAIN.search(cue) or habit in ("kontrollü", "tutuk") else "firm"


def describes_effort(note, *, movement=False, postures=False, recovery=False):
    cue = plain(note)
    return (_ARRIVE.search(cue) or _RISE.search(cue) or _LOCAL["winded"].search(cue)
            or (recovery and _STAIR_ARRIVAL.search(cue))
            or (movement and any(p.search(cue) for p in _MOVES.values()))
            or (postures and any(p.search(cue) for p in (_STAND_UP, _SIT_DOWN, _BRISK))))


def is_restraint(note):
    return bool(_RESTRAIN.search(plain(note)))


def held_reading(beat):
    if beat.get("kind") == "holding_tears" and isinstance(beat.get("shape"), str):
        return _HELD.get(beat["shape"])
# "Nefes nefese gelen adama seslen" describes the person being addressed.
_OTHER = re.compile(
    r"\b(?:(?:nefes nefese|soluk soluga) (?:gelen|kalan|kosan|olan)|"
    r"(?:nefes nefese|soluk soluga|yeni uyanmis|mahmur|gozyaslarini tutan) "
    r"(?:adam|kadin|cocuk|arkadas|karsindak|kiz|oglan|birine|ona|biri|kisi|yolcu|genc)\w*|"
    r"anlat|anlatirken|aktar|hatirla|betimle|tasvir et)\b")
_VETO = re.compile(
    r"\b(?:degil\w*|olmadan|gibi yapma|taklit\w*|sesini degistir|nefes almadan|tek nefeste|"
    r"hic durmadan|soluksuz|duz oku|tonunu degistirme|tekduze|duygusuz|tutma|gizleme|"
    r"fisild\w*|haykir\w*|bagir\w*|hickir\w*|aglayarak|esneyerek|uyanik|toparlandin|"
    r"nefesin duzeldi|solugun duzeldi|sesin titremesin|nefes nefese olma|taklit etme)\b")


_STAND_UP = re.compile(
    r"\b(?:ayaga|yerinden|masadan|sofradan|sandalyeden|sandalyemden|sandalyesinden|"
    r"koltuktan|kanepeden|tabureden) (?:(?:usulca|yavasca|agir agir|hizla|birden|aceleyle) )?"
    r"(?:kalk(?:ip|arken|arak|ar)?|dogrul(?:up|urken|arak|ur)?)\b")
_SIT_DOWN = re.compile(
    r"\b(?:(?:sandalyeye|sandalyesine|koltuga|kanepeye|tabureye|yerine|yeniden|tekrar) )?"
    r"(?:(?:usulca|yavasca|agir agir|hafifce|geri) )?otur(?:up|urken|ur|arak|unca)?\b")
_BRISK = re.compile(
    r"\b(?:(?:hizla|aceleyle|hizli|hizli hizli) (?:\w+ ){0,3}(?:yuru(?:rken|yerek|yup|r)?|ilerle(?:rken|yerek|yip|r)?)"
    r"|(?:hizli|seri) adimlarla (?:\w+ ){0,3}(?:yuru(?:rken|yerek|yup|r)?|ilerle(?:rken|yerek|yip|r)?|yaklas|uzaklas|git))\b")
_NOT_NOW = re.compile(
    r"\b(?:dun|eskiden|yarin|karsi(?:ndaki)?|baskasi\w*|hayal\w*|gibi|sanki|farz|eger|degil\w*|"
    r"hatirla\w*|taklit\w*|diye|emret\w*|anlat\w*|izle\w*|dusun\w*|oyku\w*|seslenme|"
    r"yurume\w*|kalkma\w*|oturma\w*|ilerleme\w*|hareket etme|kipirdama|yerinde kal|nefesin normal|"
    r"konusma|sus|sessiz kal|rica et|iste|baskasina|onun|seyr\w*|seyret\w*|dinle\w*|gecmis\w*)\b")


def _posture(cue, line, others, last):
    """Only the current actor's instruction may drive this delivery."""
    if (line.get("movement") in ("still", "behind_door", "next_room", "leave_room")
            or (line.get("projection") or {}).get("kind") in ("call", "far")
            or any(line.get(k) for k in ("undertone", "subtext", "perception", "emotion_arc", "body_action",
                                         "sound_beat", "silent_beat"))
            or _NOT_NOW.search(cue)
            or any(re.search(rf"\b{re.escape(name)}\b(?! y?[ae]\b)", cue) for name in others if name)):
        return
    standing = bool(_STAND_UP.search(cue))
    sitting = bool(_SIT_DOWN.search(cue))
    brisk = bool(_BRISK.search(cue))
    if sitting and (standing or brisk):
        return
    if sitting and last != "sit":
        return "sit"
    if standing and last not in ("rise", "rise_brisk", "brisk"):
        return "rise_brisk" if brisk else "rise"
    if brisk and last not in ("brisk", "rise_brisk"):
        return "brisk"
    if sitting or standing or brisk:
        return "repeat"


def posture(beat):
    return (isinstance(beat, dict) and beat.get("kind") == "posture" and isinstance(beat.get("shape"), str)
            and beat["shape"] in _EFFORT["posture"]
            and beat.get("stage") == "onset")


def prepare(script):
    """Freeze physical direction per actor and scene, before recording."""
    if script.get("physical_style") != STYLE:
        return
    frames = radio_context.frames(script)
    modern = script.get("tears_style") == TEARS_STYLE
    effort = script.get("effort_style") == EFFORT_STYLE
    motion = effort and script.get("movement_voice_style") == MOVEMENT_VOICE_STYLE
    postures = motion and script.get("posture_style") == POSTURE_STYLE
    recovery = motion and script.get("recovery_style") == RECOVERY_STYLE
    combined = recovery and script.get("effort_emotion_style") == EMOTION_STYLE
    cast_names = {plain(a["name"]) for a in (script.get("cast") or {}).values()
                  if motion and isinstance(a, dict) and a.get("name")}
    number = 0
    for scene in script["scenes"]:
        actors = cast_names | {plain(l["character"]) for l in scene["lines"] if motion and l.get("character")}
        pending = {}
        settled = set()
        completed = {}
        positions = {}
        breathing = {}
        elapsed_ms = 0
        words = 0
        for i, line in enumerate(scene["lines"]):
            number += 1
            line.pop("physical_beat", None)
            if effort:
                line.pop("effort_repeat", None)
            prior_pause = (scene["lines"][i-1].get("pause_ms") or 0) if i else 0
            now = elapsed_ms + max(0, prior_pause)
            if recovery:
                elapsed_ms = now + _speech_ms(line["text"])
            if prior_pause > 700:
                pending.clear()
                settled.clear()
                completed.clear()
            slot = line.get("speaker")
            frame = next(frames)
            cut = radio_emotion._time_cut(line)
            if postures and cut:
                positions.clear()
            if (slot in (None, "N") or line.get("perspective", "scene") != "scene"
                    or frame == "reported" or scene.get("space") == "telephone"
                    or line.get("space") == "telephone" or cut
                    or radio_address._QUOTED.search(line["text"])
                    or radio_address._REPORT.search(plain(line["text"]))):
                breathing.clear()
                pending.clear()
                settled.clear()
                completed.clear()
                continue
            key = (slot, line.get("character")) if effort else slot
            previous = pending.pop(key, None)
            breath = breathing.pop(key, None)
            if breath and now-breath.since_ms >= _RESTED_MS:
                breath = None
            before = words
            words += len(line["text"].split())
            tag = line.get("physical_state")
            cue = plain(radio_emotion._parts(line, script)[1])
            if recovery and _RECOVERED.search(cue):
                completed.pop(key, None)
                continue
            if postures and (tag == "steady" or _STOPPED.search(cue)) and positions.get(key) in ("brisk", "rise_brisk"):
                positions[key] = "rise"
            held = modern and (tag == "holding_tears" or bool(_RESTRAIN.search(cue)))
            if not held:
                settled.discard(slot)
            moving = _movement(tag, cue, actors - {plain(line.get("character") or "")}) if motion else None
            release = line.get("emotion") == "relief" or radio_emotion.RELEASE.search(cue)
            # The danger can pass while this speaker is still catching their breath.
            has_effort = combined and (
                breath or tag == "winded" or moving in ("climbing", "lifting", "carrying")
                or _ARRIVE.search(cue) or _STAIR_ARRIVAL.search(cue) or _LOCAL["winded"].search(cue)
                or (postures and _BRISK.search(cue)))
            if (tag == "steady" or line.get("emotion") == "neutral"
                    or prior_pause < 0 or (line.get("pause_ms") or 0) < 0 or _VETO.search(cue)
                    or _OTHER.search(cue)
                    or radio_turns.CUT.search(cue) or (moving != "setting_down" and release and not has_effort
                                                      and not (postures and _SIT_DOWN.search(cue)))):
                completed.pop(key, None)
                continue
            hints = {kind for kind, pattern in _LOCAL.items() if pattern.search(cue)}
            arrival = recovery and tag in (None, "winded") and _STAIR_ARRIVAL.search(cue)
            if arrival:
                if (_NOT_NOW.search(cue) or _NO_MOVE.search(cue)
                        or radio_address._QUOTED.search(line.get("direction", "")) or "?" in line.get("direction", "")
                        or any(re.search(rf"\b{re.escape(name)}\b", cue)
                               for name in actors - {plain(line.get("character"))} if name)):
                    continue
                hints.add("winded")
            if moving and not _distant(line):
                hints.add(moving)
            if effort:
                if _ARRIVE.search(cue):
                    hints.add("winded")
                if tag == "rising_angry" or (_RISE.search(cue) and (
                        line.get("emotion") == "anger" or _ANGER.search(cue))):
                    hints.add("rising_angry")
            if modern and (held or (previous and previous[0] == "holding_tears")):
                if (_CONFLICT.search(cue) or radio_turns.FAST.search(cue)
                        or line.get("emotion") in ("anger", "resolve") or slot in settled):
                    continue
                if held:
                    hints.add("holding_tears")
            if isinstance(tag, str) and tag in READINGS:
                hints.add(tag)
            if (postures and tag in (None, "walking") and hints <= {"walking"}
                    and not held and not _ANGER.search(cue) and not radio_emotion.MASK.search(cue)
                    and "?" not in line.get("direction", "")
                    and not radio_address._QUOTED.search(line.get("direction", ""))):
                shape = _posture(cue, line, actors - {plain(line.get("character"))}, positions.get(key))
                if shape == "repeat":
                    line["effort_repeat"] = True
                    continue
                if shape:
                    positions[key] = shape
                    completed.pop(key, None)
                    line["physical_beat"] = dict(kind="posture", shape=shape, stage="onset", source=number)
                    continue
            if len(hints) > 1:
                continue
            kind = next(iter(hints), None)
            if effort:
                # The same physical action described again is not a second
                # sprint or a second rise from the chair.
                if completed.get(key) and completed[key] == kind:
                    line["effort_repeat"] = True
                    continue
                completed.pop(key, None)
                movement = kind or (breath and breath.kind) or (previous and previous[0])
                # "Çıkmaya devam et" is affirmative, unlike "çıkma".
                check = _STILL_CLIMBING.sub("", cue) if breath and movement == "climbing" else cue
                if movement in _EFFORT and (
                        (_NO_MOVE if movement in MOVING_STATES else _NO_EFFORT).search(check)
                        or radio_emotion.MASK.search(cue.replace("ofkeni bastir", ""))
                        or line.get("movement") in ("behind_door", "next_room", "leave_room")
                        or any(line.get(k) for k in ("perception", "undertone", "subtext", "emotion_arc"))
                        or (movement == "rising_angry" and line.get("emotion") not in (None, "anger"))):
                    continue
            if (breath and breath.kind == kind == "climbing" and breath.phase in ("easing", "settled")
                    and _MOVES["climbing"].search(cue)):
                # A new flight after a landing starts a new effort.
                breath = None
            if breath and kind in (None, breath.kind):
                following = _recover(breath, line, cue, now, repeat=kind == breath.kind, combined=combined)
                if following:
                    breathing[key] = following
                continue
            if previous:
                last, source, start_words, shape = previous
                if number-source <= 3 and before-start_words <= 28 and kind in (None, last):
                    if effort and last in _EFFORT:
                        if last in MOVING_STATES and kind == last:
                            line["effort_repeat"] = True
                            completed[key] = last
                            continue
                        if last in MOVING_STATES and last != "setting_down" and not _STOPPED.search(cue):
                            # No evidence the load was released or the walker stopped.
                            continue
                        completed[key] = last
                        if kind == last:
                            line["effort_repeat"] = True
                        # Recover from the movement, not necessarily the feeling.
                        if (not radio_turns.FAST.search(cue)
                                and (not line.get("emotion")
                                     or (last == "rising_angry" and line["emotion"] == "anger"))):
                            line["physical_beat"] = dict(kind=last, stage="recovery", source=source, shape=shape)
                        continue
                    if modern and last == "holding_tears":
                        # A repeated tag is still the same event. A grieving actor
                        # can steady their voice without ceasing to be sad.
                        settled.add(slot)
                        if (not line.get("perception") and not line.get("undertone")
                                and line.get("emotion") in (None, "sorrow", "shame", "worry")):
                            line["physical_beat"] = {"kind": last, "stage": "recovery", "source": source,
                                                     "shape": "phrase"}
                        continue
                    if (not line.get("perception") and not line.get("undertone")
                            and not line.get("emotion") and not radio_turns.FAST.search(cue)):
                        line["physical_beat"] = {"kind": last, "stage": "recovery", "source": source}
                    continue
            if not kind:
                continue
            line["physical_beat"] = {"kind": kind, "stage": "onset", "source": number}
            if effort and kind in _EFFORT:
                shape = "stairs" if arrival else _effort_shape(script, line, kind, cue)
                line["physical_beat"]["shape"] = shape
                if recovery and kind in ("winded", "climbing"):
                    breathing[key] = _Breath(number, kind, shape, now, kind)
                else:
                    pending[key] = kind, number, words, shape
            elif modern and kind == "holding_tears":
                line["physical_beat"]["shape"] = "brief" if words - before <= 2 else "phrase"
                # Only intervening speech counts. A long confession can still
                # be followed immediately by a quiet, more composed reply.
                pending[key] = kind, number, words, None
            else:
                pending[key] = kind, number, before, None


def reading(line, script):
    beat = line.get("physical_beat")
    if (script.get("physical_style") != STYLE or not isinstance(beat, dict)
            or line.get("speaker") == "N" or line.get("perspective", "scene") != "scene"
            or line.get("action_frame") == "reported" or beat.get("stage") not in ("onset", "sustain", "recovery")):
        return None
    kind = beat.get("kind")
    phase = beat.get("phase")
    if phase is not None or beat["stage"] == "sustain" or beat.get("shape") == "stairs":
        if (script.get("recovery_style") != RECOVERY_STYLE or script.get("effort_style") != EFFORT_STYLE
                or script.get("movement_voice_style") != MOVEMENT_VOICE_STYLE or _distant(line)
                or kind not in ("winded", "climbing") or not effort_reading(beat)):
            return None
        if beat["stage"] == "sustain":
            if phase != "continuing" or kind != "climbing":
                return None
        elif phase is not None and (phase not in ("easing", "settled") or beat["stage"] != "recovery"):
            return None
    if kind == "posture" and (script.get("posture_style") != POSTURE_STYLE or not posture(beat)
                              or script.get("movement_voice_style") != MOVEMENT_VOICE_STYLE
                              or (line.get("projection") or {}).get("kind") in ("call", "far")):
        return None
    # Projection can be decided after the physical cue, before actor direction.
    if kind in MOVING_STATES and (script.get("movement_voice_style") != MOVEMENT_VOICE_STYLE or _distant(line)):
        return None
    if script.get("effort_style") == EFFORT_STYLE:
        movement = effort_reading(beat)
        if movement:
            return movement
    if script.get("tears_style") == TEARS_STYLE and kind == "holding_tears":
        return held_reading(beat) or READINGS[kind]
    return READINGS.get(kind) if isinstance(kind, str) else None


def freeze(script, scenes):
    """Only list an actual acting cue in the listening guide, including on resume."""
    tears = script.get("tears_style") == TEARS_STYLE
    effort = script.get("effort_style") == EFFORT_STYLE
    if not (tears or effort):
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            beat = line.get("physical_beat") or {}
            if ((tears and held_reading(beat) and not turn.get("_held_tears"))
                    or (effort and effort_reading(beat) and not turn.get("_effort"))):
                line.pop("physical_beat", None)
            elif beat and script.get("effort_emotion_style") == EMOTION_STYLE:
                beat.pop("feeling", None)
                if turn.get("_effort") and turn.get("_effort_feeling") in _INFLECTION:
                    beat["feeling"] = turn["_effort_feeling"]


def mark(script, rows, lines):
    """Protect the real intake of breath and exclude marked takes from neutral references."""
    if script.get("physical_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        if reading(line, script):
            row["physical_beat"] = dict(line["physical_beat"])
            row["_keep_air"] = row["_intentional"] = True
            if row["physical_beat"]["kind"] in MOVING_STATES:
                # Count words exactly as the alignment clock does. Never time a
                # physical release from a comma inside an unbroken word group.
                row["_effort_cuts"] = [len(plain(line["text"][:m.start()]).split())
                                       for m in re.finditer(r"[.?!…;]+(?=\s+\S)", line["text"])]


def phase_label(mark):
    if mark.get("phase") in ("continuing", "easing", "settled"):
        return _PHASES[mark["phase"]][0]
    return "Toparlanma"


def feeling_label(mark):
    mood = mark.get("feeling")
    return " · " + radio_emotion.FEELING[mood][0] if isinstance(mood, str) and mood in _INFLECTION else ""


def label(mark):
    name = performance(mark).label
    return (name if mark["stage"] == "onset" else name + " · " + phase_label(mark)) + feeling_label(mark)
