"""Play the gap between a character's words and their intention, one turn at a time."""

import re
from typing import NamedTuple

import radio_address
import radio_context
import radio_emotion
import radio_habits
import radio_turns
from radio_profiles import MASK_STYLE
from radio_reaction import plain

STYLE = "subtext-v1"
HESITATION_STYLE = "hidden-pause-v1"
RESTRAINT_STYLE = "restraint-v1"
CONCEAL_STYLE = "private-answer-v1"
DECEPTION_STYLE = "guarded-delivery-v1"
MIXED_STYLE = "mixed-feelings-v1"
CONCEALED = "bilmezden gelme"


class Reading(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    edges_db: tuple[float, float]


_PRIVATE_ANSWER = Reading("Bildiğini saklıyor",
                          "Söze girerken bir an tereddüt et. Hemen kendi tonuna dön. Fısıldama.",
                          65, (-.28, 0.))

DECEPTIONS = {
    "composed": Reading("Fazla ölçülü bir sakinlik",
                        "Rahat görün. İlk sözleri biraz fazla ölçülü söyle, sonra kendi ritmine dön.", 0, (.12, 0.)),
    "hesitant": Reading("Kısa bir tereddütle toparlanıyor",
                        "Söze girerken kısacık tereddüt et, kendi tonunda toparlan. Heceleri koru.", 60, (-.25, 0.)),
}


READINGS = {
    "fear": Reading("Korkuyu gizleme", "Rahat görün. İlk sözde hafifçe duraksayıp toparlan.", 110, (-.7, .25)),
    "sorrow": Reading("Üzüntüyü gizleme", "Dik dur. Son sözü hafifçe yumuşat, heceleri net tut.", 135, (.15, -.65)),
    "worry": Reading("Kaygıyı gizleme", "Güven ver. Son vurgudaki tereddüdü hemen toparla.", 80, (.15, -.50)),
    "anger": Reading("Öfkeyi tutma", "Sakin gir. Bir vurgun sertleşsin, hemen yumuşat.", 75, (.50, -.20)),
    "shame": Reading("Mahcubiyeti gizleme", "Rahat görün. İlk söze hafif çekinerek gir, net bitir.", 95, (-.55, .15)),
    "jealousy": Reading("Kıskançlığı gizleme", "Nazik başla. Son sözde gülümsemen bir an donsun.", 65, (.45, -.4)),
    "deception": Reading("İnandırmaya çalışma", "Gündelik konuş. Son sözü biraz fazla özenle bitir.", 80, (-.15, .55)),
}

# The words express one intention, the writer supplies the other feeling.
# Do not infer the latter from a farewell, a congratulation or a past scene.
_MIXED = {
    ("sorrow", "buruk sevinç"): Reading(
        "Sevincine ortak oluyor, içi buruk",
        "Onun için içtenlikle sevin. Son kelimede gülümsemen biraz sönsün, burukluğun sezilsin. Net bitir.",
        85, (.18, -.25)),
    ("sorrow", "buruk veda"): Reading(
        "Sıcak uğurluyor, ayrılık ağır geliyor",
        "Sıcak bir gülümsemeyle uğurla. Son vurguda ayrılık bir an ağır gelsin. Sesini kısmadan bitir.",
        95, (.12, -.28)),
    ("worry", "kaygılı destek"): Reading(
        "Kaygısına rağmen güven veriyor",
        "İlk vurguda sesine azıcık kaygı karışsın. Onu rahatlatırken sesin sağlamlaşsın.",
        65, (-.23, .12)),
    ("anger", "zoraki nezaket"): Reading(
        "Öfkesine rağmen nezaketini koruyor",
        "Kibar konuş. İlk vurgudaki gerginliği hemen bırak, alaya kaçmadan nazikçe bitir.",
        55, (.25, -.12)),
}
_SURFACE = {
    "buruk sevinç": re.compile(
        r"(?:(?:senin adina|sizin adiniza|senin icin|sizin icin) (?:gercekten )?(?:cok )?"
        r"(?:sevindim|mutluyum)|(?:seni |sizi )?(?:gonulden |yurekten )?(?:tebrik ederim|kutlarim)|"
        r"(?:bunu )?(?:cok )?hak etti(?:n|niz)|tebrikler|mutluluklar dilerim)"),
    "buruk veda": re.compile(
        r"(?:(?:yolun|yolunuz) acik olsun|(?:sana |size )?iyi yolculuklar|"
        r"gule gule(?: git| gidin)?|kendine iyi bak|kendinize iyi bakin)"),
    "kaygılı destek": re.compile(
        r"(?:(?:merak etme|merak etmeyin|korkma|korkmayin) )?"
        r"(?:her sey (?:yoluna girecek|guzel olacak|iyi olacak)|yanindayim|yaninizdayim|ustesinden gelecegiz)"),
    "zoraki nezaket": re.compile(
        r"(?:(?:size |sana )?(?:cok )?tesekkur ederim|rica ederim|nezaketiniz icin tesekkur ederim|"
        r"cok naziksiniz|ne kadar naziksiniz)"),
}
_GOOD_NEWS = re.compile(r"\bsevincine ortak ol\b")
_SINCERE = re.compile(r"\b(?:icten|ictenlikle|samimi|samimiyetle|gercekten)\b")
_INCOMPATIBLE = re.compile(
    r"\b(?:alay\w*|kinaye\w*|ignele\w*|iron\w*|sahte\w*|yapmacik\w*|hic uzul\w*|"
    r"burukluk yok|huzun yok|hicbir sey sezdirme|en ufak\w*|sadece sevin\w*|"
    r"burukluk olmasin|sadece neseli|neseyle|tanimazdan gel|soguk\w*|hic hissettirme|"
    r"yalnizca sevin\w*|zoraki\w*|yalan\w*|supheyle|coskulu\w*)\b")


def mixed(kind, manner):
    return _MIXED.get((kind, manner))


# Use the actor's established stress response, softened because they are trying to hide it.
_FEAR = {
    "tutuk": ("Rahat görün. İlk söze çekinerek gir, sonra açıl.", 130),
    "kontrollü": ("Sakin başla. Bir an tereddüt et, hemen toparlan.", 85),
    "keskin": ("İlk vurgun biraz sert kaçsın. Hemen yumuşat.", 65),
    "telaşlı": ("Rahat görün. İlk iki sözdeki aceleyi dizginle.", 75),
}
_ANGER = {
    "kontrollü": ("Ölçülü konuş. Bir sözü fazla özenle söyleyip gevşe.", 85),
    "tutuk": ("İlk sözü zor çıkar, sesini yükseltmeden devam et.", 105),
    "keskin": ("İlk vurgun sert kaçsın, hemen nazik tonuna dön.", 55),
    "telaşlı": ("İlk sözü aceleyle al. Heceleri koruyarak yavaşla.", 65),
}

# The actor gets a playable direction, never an instruction to say a filler.
# The editor shares the same boundary. Imitating a tremor would change timbre.
_INSIDE = {
    "fear": "Sakin başla. İlk düşünceden sonra kısacık dur, doğal sürdür.",
    "sorrow": "Güçlü görün. Son düşünceden önce bir an dur, sonunu net söyle.",
    "worry": "Güvenle başla. Arada bir an tereddüt et, güven vererek bitir.",
    "anger": "Sakin görün. İlk düşüncenin sonu sertleşsin, devamını yumuşat.",
    "shame": "Rahat görün. İlk düşünceden sonra bir an çekin, net devam et.",
    "jealousy": "Nazik konuş. Son düşünceden önce gülümsemen bir an donsun.",
    "deception": "Rahat konuş. Son ayrıntıdan önce bir an tart, sonra net bitir.",
}
_HIDDEN_ANGER = {
    "kontrollü": "Ölçülü başla. Arada öfkeni yut, sakin tonuna dön.",
    "tutuk": "İlk düşünceyi zor bitir. Bir an durup sesini toparla.",
    "keskin": "İlk düşüncenin sonunu keskin vur, devamını nazikçe getir.",
    "telaşlı": "İlk düşünceyi biraz hızlı söyle, sonra aceleyi dizginle.",
}
_REASSURE = {
    "sorrow": ("Güven ver. İlk sözde sesin bir an kırılsın, hemen toparla.",
               "İyi görün. İlk sözün sonu biraz kırılsın, ardından güven ver."),
    "fear": ("Güven ver. Nefesindeki bir anlık çekinmeyi toparla.",
             "Rahat görün. İlk sözden sonra nefesini toplayıp güven ver."),
}
# Keep sorrow as the underlying feeling. How the speaker covers a personal
# injury depends on their own way of handling conflict, not the other voice.
_HURT = {
    "incinme": Reading("Kırgınlığını gizliyor",
                       "İyi görünmek istiyorsun. Kırgınlığın ilk sözde sezilsin, sonra doğal tonuna dön.",
                       75, (-.42, .08)),
    "incinme-flinch": Reading("Kırgınlığını gizleyip toparlanıyor",
                              "İlk sözü hafifçe zorlanarak söyle. Sesini kısmadan toparlan, net bitir.",
                              90, (-.55, .08)),
    "incinme-defend": Reading("Kırgınlığını kararlılıkla örtüyor",
                              "Kırgınlığın ilk vurgudaki sertlikten sezilsin. Hemen ölçülü tonuna dön.",
                              55, (.42, -.15)),
    "incinme-soothe": Reading("Kırıldığı hâlde güven veriyor",
                              "Kırgınlığın ilk vurguda bir an sezilsin. Devamında ona sıcaklıkla güven ver.",
                              65, (-.34, .15)),
}
# “Merak etme, iyiyim” puts the denial last. Avoid breaking the initial
# reassurance or asking the actor to hesitate twice.
_LAST = {
    "sorrow": ("Güvenle başla. Son sözde üzüntün bir an sezilsin, net bitir.", -.47),
    "fear": ("Önce güven ver. Son sözde korkun bir an sezilsin, sesini kısmadan toparlan.", -.35),
    "worry": ("Onu rahatlat. Son sözde hafif bir tereddüt duyulsun, heceler açık kalsın.", -.30),
    "anger": ("Sakin gir. Son vurgun bir an sert kaçsın, bağırmadan bitir.", .40),
    "shame": ("Rahat başla. Son söze girerken biraz çekin, heceleri net tamamla.", -.32),
}
_HIDDEN_FEAR = {
    "kontrollü": "Sakin kal. İlk düşünceden sonra çok kısa durup akıcı sürdür.",
    "tutuk": "İlk düşünceden sonra bir an çekin, devamında sesini toparla.",
    "telaşlı": "İlk düşünceden sonra hızını bir an dizginle, net devam et.",
    "keskin": "Net başla. İlk düşünceden sonra kısacık dur, vurguyu yumuşat.",
}
_CLAUSE = re.compile(r"[.?,;]\s+(?=\S)")
_ABBREVIATION = re.compile(r"(?:^|\s)(?:[a-z]|[0-9]+|dr|prof|doc|sn|av|vb|vs|mr|mrs|no|sf|sok|mah)$")
_UNBROKEN = re.compile(r"\b(?:duraksama|durma|tereddut etme|beklemeden|hic durmadan|"
                       r"ara verme|ara vermeden|bir cirpida|kesintisiz|akisi bozma|hizlan\w*)\b")

_HIDE = r" (?:gizle|gizleyerek|gizlemeye calis|sakla|saklayarak|saklamaya calis|bastir|belli etme|belli etmeden)"
_DIRECTIONS = {
    "fear": re.compile(r"\b(?:korkunu|kaygini|telasini|tedirginligini|endiseni)" + _HIDE + r"\b"),
    "sorrow": re.compile(r"\b(?:uzuntunu|huznunu|kederini|kirginligini|acini)" + _HIDE + r"\b"),
    "jealousy": re.compile(r"\b(?:kiskancligini|hasetini)" + _HIDE + r"\b"),
    "deception": re.compile(r"\b(?:blof yap|blof yaparak|yalan soyle|yalan soyleyerek|bilerek yanilt)\b"),
}
_VETO = re.compile(r"\b(?:icten(?:likle)?|samimi(?:yetle)?|durustce|gercekten|acikca|"
                   r"gizleme|saklama|yalan soyleme|blof yapma|belli et|hic belli etme|"
                   r"sezdirme|duygusuz|tekduze|duz oku|tonunu degistirme|bir an bekle|"
                   r"tereddutsuz|duraksamadan|tek nefeste|soluksuz|nefes almadan|"
                   r"fisilda\w*|haykir\w*|bagir\w*|aglayarak|hickir\w*|taklit et)\b")
_DENIAL = re.compile(r"(?:(?:hayir|merak etme|merak etmeyin) )?(?:ben )?"
                     r"(?:(?:gayet |cok )?iyiyim|bir seyim yok|bana bir sey olmadi|her sey yolunda)")
_FEELINGS = {"fear": "fear", "worry": "fear", "sorrow": "sorrow"}
_WITHHELD = {
    "fear": r"korkunu",
    "worry": r"kaygini|telasini|tedirginligini|endiseni",
    "anger": r"ofkeni|sinirini|kizginligini|hiddetini",
    "shame": r"utancini|mahcubiyetini|mahcuplugunu",
}
_MASK_DIRECTIONS = {
    **_DIRECTIONS,
    **{kind: re.compile(r"\b(?:" + words + ")" + _HIDE + r"\b") for kind, words in _WITHHELD.items()},
}
_DISAVOW = {
    "fear": {"korkmuyorum", "hic korkmuyorum", "korkmadim"},
    "worry": {"endise etmiyorum", "merak etmiyorum", "kaygilanmiyorum"},
    "anger": {"kizmadim", "hic kizmadim", "kizgin degilim", "sinirli degilim"},
    "shame": {"utanmadim", "utanmiyorum", "mahcup olmadim"},
    "sorrow": {"uzulmedim", "hic uzulmedim", "kirilmadim", "kirgin degilim"},
}
_REASSURANCE = re.compile(r" (?:sen |siz )?(?:merak etme|merak etmeyin|endise etme|endise etmeyin)$")
_LEADING = re.compile(r"^(?:sen |siz )?(?:merak etme|merak etmeyin|endise etme|endise etmeyin) ")
_INJURY = re.compile(r"\b(?:kirginligini|incindigini|kirildigini|gucendigini)" + _HIDE + r"\b")
_OVERRIDE = re.compile(r"\b(?:sesini (?:yukselt|alcalt|kis|degistir)\w*|alay\w*|saka\w*|"
                       r"duygusuz\w*|hic (?:sezdirme|hissettirme)|bastirma|bastirmadan|"
                       r"sert\w*|haykir\w*|cilgin\w*|ictenlikle|kaskati|coskuyla)\b")
_COVER = re.compile(r"(?:hayir )?(?:ben )?(?:(?:(?:gayet|cok) )?iyiyim|bir seyim yok|yok bir sey|"
                    r"her sey yolunda|(?:hic )?(?:kirilmadim(?: ki)?|gucenmedim|uzulmedim|incinmedim))")
_PLAIN = re.compile(r"\b(?:rahatlamis|artik iyi|hic belli etmeden|itiraf et|itiraf ederken|"
                    r"belli olmasin|sezdirmeden|duygunu ac|saklamadan|gizlemeden)\b")


def deceptive(line, script):
    """Also used during incremental writing, before performance decisions are frozen."""
    if line.get("subtext") == "deception":
        return True
    cue = plain(radio_emotion._parts(line, script)[1])
    return bool(_DIRECTIONS["deception"].search(cue) and not _VETO.search(cue))


def _blocked(line, cue, beat, subtle):
    if (line.get("emotion") in ("neutral", "relief") or beat.get("stage") in ("release", "peak")
            or beat.get("source") in ("news", "warning") or _VETO.search(cue)
            or radio_emotion.RELEASE.search(cue) or radio_turns.CUT.search(cue)
            or radio_turns.WAIT.search(cue) or radio_turns.FAST.search(cue)):
        return True
    return subtle and bool(_PLAIN.search(cue)
                           or re.match(r"(?:itiraf ediyorum|benim sucum|bendim)\b", plain(line["text"])))


def _choose(line, cue, beat, recent, *, subtle=False, restraint=False):
    if _blocked(line, cue, beat, subtle) or (restraint and _OVERRIDE.search(cue)):
        return None
    if subtle and beat.get("source") == "exchange":
        # Only the person who just lost their temper can cover it up here.
        # A guarded listener or a reconciliation isn't evidence of anger.
        if not (beat.get("role") == "anger" and beat.get("phase") == "carry"
                and beat.get("replies") == 1 and recent):
            return None
        beat = dict(beat, source="memory", emotion="anger")
    directions = _MASK_DIRECTIONS if subtle else _DIRECTIONS
    kinds = {k for k, pattern in directions.items() if pattern.search(cue)}
    if restraint and _INJURY.search(cue):
        kinds.add("sorrow")
    tag = line.get("subtext")
    if isinstance(tag, str) and tag in READINGS:
        kinds.add(tag)
    if kinds:
        if len(kinds) != 1:
            return None
        kind = next(iter(kinds))
        if (subtle and kind in _DISAVOW and beat.get("source") == "script"
                and beat["emotion"] != kind and {kind, beat["emotion"]} != {"fear", "worry"}):
            return None
        return kind

    # Only the speaker's own fresh, unrelieved distress can qualify a reassurance.
    # Never infer a lie or jealousy from the spoken words.
    mood = beat.get("emotion")
    kind = mood if subtle and mood in _DISAVOW else _FEELINGS.get(mood)
    if not kind or "?" in line["text"]:
        return None
    if (beat.get("stage") == "held" and (recent or beat.get("source") == "script")
            and (beat.get("source") == "mask" or radio_emotion.MASK.search(cue))):
        return kind
    words = plain(line["text"])
    carry = recent and beat.get("source") in ("memory", "comfort") and beat.get("replies", 0) <= 1
    explicit = beat.get("source") == "script" and beat.get("unresolved")
    if subtle:
        # A scene link must already have been established by the actor's own
        # arc. A repeated denial or a fresh time cut cannot revive a feeling.
        carry = carry or (recent and beat.get("source") == "previous_scene" and beat.get("replies") == 1)
        statement = _REASSURANCE.sub("", words)
        if restraint:
            statement = _LEADING.sub("", statement)
        denial = _DENIAL.fullmatch(statement) or statement in _DISAVOW[kind]
        if restraint and kind == "sorrow" and _COVER.fullmatch(statement):
            denial = True
    else:
        denial = _DENIAL.fullmatch(words) or (kind == "fear" and words in ("korkmuyorum", "hic korkmuyorum"))
    if denial and (carry or explicit) and not beat.get("from_emotion"):
        return kind
    return None


def _mixed_manner(line, cue, beat, cast):
    """Reserve a single, source-backed double reading for an unambiguous spoken line."""
    kind = line.get("subtext")
    if (kind not in ("sorrow", "worry", "anger") or _INCOMPATIBLE.search(cue)
            or re.search(r"[?…—–]|\.{2,}|[.!]\s+\S", line["text"].strip())
            or any(line.get(k) for k in ("emotion_arc", "knowledge", "trust_change", "word_reaction",
                                         "physical_state", "affection_hint", "notices", "focus_word"))
            or any(line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or beat.get("source") == "exchange" or _UNBROKEN.search(cue)):
        return
    text = line["text"]
    # Preserve the wording of a named address but leave the name outside
    # the phrase match. Never remove an unrecognised qualification.
    parts = text.strip(".! ").split(",")
    if len(parts) == 2:
        for i, part in enumerate(parts):
            named = radio_address.named_roles([part], cast)
            if len(named) == 1 and line["speaker"] not in named:
                text = parts[1-i]
                break
    words = plain(text)
    manner = next((name for k, name in _MIXED if k == kind and _SURFACE[name].fullmatch(words)), None)
    # The source may express congratulations in different words. Require a
    # specific local direction as well as the independently supplied subtext.
    if (not manner and kind == "sorrow" and _GOOD_NEWS.search(cue)
            and re.fullmatch(r"(?:(?:sonunda |yine )?basardi(?:n|niz)|(?:seninle|sizinle) gurur duyuyorum|"
                             r"(?:buna )?(?:cok )?sevindim|(?:yeni )?\w+ kutlu olsun)", words)):
        manner = "buruk sevinç"
    if not manner:
        return
    happy = manner == "buruk sevinç"
    if line.get("emotion") not in (None, kind) and not (happy and line["emotion"] == "joy"):
        return
    # A sincere good wish can coexist with personal sadness. Keep the
    # original sincerity veto for denials, bluffs and every other reading.
    acting = _SINCERE.sub("", cue) if kind == "sorrow" else cue
    if (_blocked(line, acting, beat, True) or _OVERRIDE.search(acting)
            or any(k != kind and pattern.search(cue) for k, pattern in _MASK_DIRECTIONS.items())):
        return
    return manner


def _restrained_manner(kind, words, cue, actor, *, injured=False):
    tail = _LEADING.sub("", words)
    if kind in _LAST and tail != words and (_DENIAL.fullmatch(tail) or tail in _DISAVOW[kind]
                                            or (kind == "sorrow" and _COVER.fullmatch(tail))):
        return "son vurgu"
    if kind == "sorrow" and (injured or _INJURY.search(cue)):
        habit = radio_habits.CONFLICT.get(radio_habits.clean(actor.get("speech")).get("conflict"))
        return "incinme-" + habit if habit else "incinme"


def after_hurt(line, cue, actor, beat):
    """A newly verified wound can explain one unqualified reassurance."""
    words = plain(line["text"])
    denial = _REASSURANCE.sub("", _LEADING.sub("", words))
    if (line.get("emotion") not in (None, "sorrow") or line.get("subtext") not in (None, "sorrow")
            or line.get("undertone") not in (None, "sorrow") or not _COVER.fullmatch(denial)
            or any(c in line["text"] for c in "?!…") or "..." in line["text"]
            or _blocked(line, cue, beat, True) or _UNBROKEN.search(cue) or _OVERRIDE.search(cue)
            or any(k != "sorrow" and pattern.search(cue) for k, pattern in _MASK_DIRECTIONS.items())
            or beat.get("emotion") not in (None, "sorrow")):
        return False
    line["undertone"] = "sorrow"
    line["undertone_manner"] = _restrained_manner("sorrow", words, cue, actor, injured=True)
    return True


def prepare(script, *, planner=radio_emotion.arc):
    """Freeze per-line decisions. Only a linked, recent reply can cross a scene cut."""
    if script.get("subtext_style") != STYLE:
        return
    frames = radio_context.frames(script)
    number = 0
    subtle = script.get("mask_style") == MASK_STYLE
    restraint = subtle and script.get("restraint_style") == RESTRAINT_STYLE
    mixed_style = restraint and script.get("mixed_style") == MIXED_STYLE
    recent = set()
    # Don't let the previous pass's staging influence a new reading.
    for scene in script["scenes"]:
        for line in scene["lines"]:
            line.pop("undertone", None)
            line.pop("undertone_manner", None)
            line.pop("mixed_played", None)
            line.pop("deception_delivery", None)
            line.pop("_possible_denial", None)
    arc = planner if subtle else radio_emotion.arc
    for scene, beats in zip(script["scenes"], arc(script), strict=True):
        if not subtle:
            recent.clear()
        for line, beat in zip(scene["lines"], beats, strict=True):
            number += 1
            frame = next(frames)
            # A present denial can be followed by a past-tense alibi. Keep
            # the reported action offstage until knowledge verifies the reply.
            alibi = (frame == "reported" and line.get("action_frame") != "reported"
                     and script.get("conceal_style") == CONCEAL_STYLE and line.get("subtext") == "deception")
            if (line.get("speaker") in (None, "N") or line.get("perspective", "scene") != "scene"
                    or (frame == "reported" and not alibi) or scene.get("space") == "telephone"
                    or line.get("space") == "telephone" or (line.get("pause_ms") or 0) < 0
                    or radio_address._QUOTED.search(line["text"])
                    or radio_address._REPORT.search(plain(line["text"])) or radio_emotion._time_cut(line)):
                recent.clear()
                continue
            cue = plain(radio_emotion._parts(line, script)[1])
            prior = (beat or {}).get("from_line")
            kind = _choose(line, cue, beat or {}, prior in recent and number-prior <= 3,
                           subtle=subtle, restraint=restraint)
            if script.get("hesitation_style") == HESITATION_STYLE and _UNBROKEN.search(cue):
                kind = None
            if alibi:
                recent.clear()
                if kind == "deception":
                    line["_possible_denial"] = True
                continue
            special = _mixed_manner(line, cue, beat or {}, script.get("cast") or {}) if mixed_style else None
            if special:
                line["undertone"] = line["subtext"]
                line["undertone_manner"] = special
            elif kind:
                line["undertone"] = kind
                actor = (script.get("cast") or {}).get(line["speaker"]) or {}
                manner = (actor.get("speech") or {}).get(kind)
                choices = _FEAR if kind == "fear" else _ANGER if subtle and kind == "anger" else {}
                cover = restraint and _restrained_manner(kind, plain(line["text"]), cue, actor)
                if cover:
                    line["undertone_manner"] = cover
                elif isinstance(manner, str) and manner in choices:
                    line["undertone_manner"] = manner
                elif subtle and kind in _REASSURE and _REASSURANCE.search(plain(line["text"])):
                    line["undertone_manner"] = "teselli"
            if beat and beat["source"] in ("script", "direction", "news", "warning"):
                recent.add(number)


def performance(kind, manner):
    if note := mixed(kind, manner):
        return note
    if kind == "deception" and manner in DECEPTIONS:
        return DECEPTIONS[manner]
    if kind == "deception" and manner == CONCEALED:
        return _PRIVATE_ANSWER
    if kind == "sorrow" and manner in _HURT:
        return _HURT[manner]
    if kind in _LAST and manner == "son vurgu":
        cue, end = _LAST[kind]
        return READINGS[kind]._replace(cue=cue, wait_ms=60, edges_db=(0., end))
    if kind == "fear" and manner in _FEAR:
        cue, wait = _FEAR[manner]
        return READINGS[kind]._replace(cue=cue, wait_ms=wait)
    if kind == "anger" and manner in _ANGER:
        cue, wait = _ANGER[manner]
        return READINGS[kind]._replace(cue=cue, wait_ms=wait)
    if kind in _REASSURE and manner == "teselli":
        return READINGS[kind]._replace(cue=_REASSURE[kind][0], wait_ms=75)
    return READINGS.get(kind)


def boundaries(text):
    """Word indices after complete thoughts. Ordinals and abbreviations stay attached."""
    breaks = []
    text = text.strip()
    for match in _CLAUSE.finditer(text):
        prefix = plain(text[:match.start()])
        if match[0].startswith(".") and _ABBREVIATION.search(prefix):
            continue
        if prefix:
            breaks.append(len(prefix.split()))
    return breaks


_DENIES_KNOWLEDGE = re.compile(
    r"(?:(?:ben de |ben |hic |inan )?(?:bilmiyorum|bilmem|hatirlamiyorum|gormedim|duymadim|"
    r"haberim yok|(?:hicbir )?fikrim yok|ilk kez duyuyorum)|bu konuda (?:bir sey )?bilmiyorum)")


def denies_knowledge(text):
    return bool(_DENIES_KNOWLEDGE.fullmatch(plain(re.split(r"[.,;]\s+", text, 1)[0])))


def _direct_deception(line, before, script, members):
    """Stage only a writer-confirmed evasion to the person who just spoke."""
    tone = line.get("deception_tone")
    if (line.get("subtext") != "deception" or not isinstance(tone, str) or tone not in DECEPTIONS
            or not before or before.get("speaker") in (None, "N", line["speaker"])
            or before.get("action_frame") == "reported" or before.get("perspective", "scene") != "scene"
            or before.get("space") == "telephone" or line["text"].rstrip().endswith("?")
            or line.get("emotion") or line.get("exposure") or line.get("notices")
            or (not line.get("concealment") and (line.get("knowledge") or denies_knowledge(line["text"])))
            or radio_habits.in_disguise(script, before, line)
            or radio_address.listener(line, script.get("cast") or {}, members) != before["speaker"]):
        return None
    return tone


def prepare_hesitations(script):
    """One small hesitation per thought. Leave authored silences and stage business alone."""
    if script.get("hesitation_style") != HESITATION_STYLE or script.get("subtext_style") != STYLE:
        return
    for scene in script["scenes"]:
        last = {}
        members = {t.get("speaker") for t in scene["lines"]} - {None, "N"}
        last_tone = {}
        for i, line in enumerate(scene["lines"]):
            line.pop("hesitation_after", None)
            line.pop("deception_delivery", None)
            kind, actor = line.get("undertone"), line.get("speaker")
            if (kind not in _INSIDE or mixed(kind, line.get("undertone_manner")) or i-last.get(actor, -4) < 4
                    or any(line.get(k) for k in ("physical_beat", "projection", "sound_beat", "sound_reply"))
                    or any(line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
                    or (i and scene["lines"][i-1].get("pause_ms", 0) < 0)):
                continue
            text = line["text"]
            if re.search(r"…|\.{2,}|[!—–]|\w-\s", text):
                continue
            if kind == "deception" and script.get("deception_style") == DECEPTION_STYLE:
                before = scene["lines"][i-1] if i else None
                tone = _direct_deception(line, before, script, members)
                if tone and i-last_tone.get((actor, tone), -4) >= 4:
                    line["deception_delivery"] = {"tone": tone}
                    last_tone[actor, tone] = i
                    if tone == "composed":
                        # Over-careful enunciation is the whole cue. Don't add a telltale gap.
                        continue
            points = boundaries(text)
            if not points or len(points) > 3:
                continue
            # Fear can leak through after the initial reassurance. The other
            # readings let a final detail or show of politeness cost a little effort.
            cut = points[0] if kind == "fear" or line.get("concealment") or line.get("deception_delivery") else points[-1]
            remaining = len(plain(text).split()) - cut
            if remaining < 2 or (kind == "fear" and cut > 6) or (kind != "fear" and remaining > 9):
                continue
            line["hesitation_after"] = cut
            last[actor] = i


def inner_cue(kind, manner):
    if kind == "deception" and manner == "hesitant":
        return "İlk düşünceden sonra kısacık duraksayıp toparlan. Devamını kendi tonunda net söyle."
    if kind == "deception" and manner == CONCEALED:
        return "İlk cevaptan sonra bir an tereddüt et. Devamını olağan tonunla bağla. Fısıldama."
    if restrained(kind, manner):
        return performance(kind, manner).cue
    if kind == "fear" and manner in _HIDDEN_FEAR:
        return _HIDDEN_FEAR[manner]
    if kind == "anger" and manner in _HIDDEN_ANGER:
        return _HIDDEN_ANGER[manner]
    if kind in _REASSURE and manner == "teselli":
        return _REASSURE[kind][1]
    return _INSIDE[kind]


def inflection(kind, manner):
    """Approach and release in dB, inside the existing performance limits."""
    if kind == "deception" and manner == "hesitant":
        return -.25, .08
    if manner == "teselli":
        return (-.60, .12) if kind == "sorrow" else (-.38, .10)
    if kind == "anger":
        return {"tutuk": (-.35, .2), "kontrollü": (.28, -.15),
                "keskin": (.60, -.3), "telaşlı": (.4, -.25)}.get(manner, (.45, -.2))
    if kind == "worry":
        return -.35, .15
    if kind == "shame":
        return -.45, -.20
    if kind == "fear":
        return {"tutuk": (-.55, -.4), "kontrollü": (-.25, .15),
                "keskin": (.3, -.25), "telaşlı": (.25, -.45)}.get(manner, (-.4, -.15))
    return {"sorrow": (-.4, -.55), "jealousy": (-.35, .2), "deception": (-.2, .4)}[kind]


def restrained(kind, manner):
    return ((kind == "sorrow" and manner in _HURT) or (kind in _LAST and manner == "son vurgu")
            or (kind == "deception" and manner == CONCEALED))


def guarded_delivery(line, script):
    if script.get("deception_style") == DECEPTION_STYLE and line.get("undertone") == "deception":
        return line.get("deception_delivery")


def reading(line, script, beat, *, response=None, entry=None, studio=False):
    denial = (script.get("conceal_style") == CONCEAL_STYLE and line.get("concealment")
              and line.get("undertone_manner") == CONCEALED and line.get("undertone") == "deception")
    if (script.get("subtext_style") != STYLE or entry or response not in (None, "steady")
            or (line.get("action_frame") == "reported" and not denial) or (beat or {}).get("source") == "exchange"):
        return None
    kind, manner = line.get("undertone"), line.get("undertone_manner")
    if mixed(kind, manner) and (script.get("mixed_style") != MIXED_STYLE
                                or (studio and not line.get("mixed_played"))):
        return None
    if manner == CONCEALED and (not denial or (studio and not line["concealment"].get("played"))):
        return None
    if delivery := guarded_delivery(line, script):
        if studio and not delivery.get("played"):
            return None
        manner = delivery["tone"]
    note = performance(kind, manner)
    if note and script.get("hesitation_style") == HESITATION_STYLE and line.get("hesitation_after"):
        return note._replace(cue=inner_cue(kind, manner))
    return note


def freeze_readings(script, scenes):
    """The studio must not underscore a direction that didn't fit in the take."""
    mixed_style = script.get("mixed_style") == MIXED_STYLE
    guarded = script.get("deception_style") == DECEPTION_STYLE
    if not mixed_style and not guarded:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for group in directed["lines"] for t in group.get("turns", [group]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            if guarded and (delivery := line.get("deception_delivery")):
                delivery["played"] = turn.get("_deception") == delivery["tone"]
            if mixed_style and mixed(line.get("undertone"), line.get("undertone_manner")):
                line["mixed_played"] = bool(turn.get("_mixed"))


def mark(row, line, script):
    row["subtext"] = line["undertone"]
    if script.get("hesitation_style") == HESITATION_STYLE and type(line.get("hesitation_after")) is int:
        row["hesitation_after"] = line["hesitation_after"]
    if "undertone_manner" in line:
        row["subtext_manner"] = line["undertone_manner"]
    if delivery := guarded_delivery(line, script):
        if row.get("subtext_manner") == CONCEALED:
            row["verified_denial"] = True
        row["subtext_manner"] = delivery["tone"]
    wound = line.get("hurt") or {}
    if (script.get("restraint_style") == RESTRAINT_STYLE and wound.get("phase") == "held"
            and row["subtext"] == "sorrow" and restrained("sorrow", row.get("subtext_manner"))
            and wound.get("origin") == row["line"] - 2):
        row["subtext_from"] = wound["origin"]
    row["_keep_air"] = True
