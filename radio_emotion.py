"""Acting continuity within scenes and across uninterrupted dialogue."""

import re

import radio_context
import radio_memory
import radio_rethink
from pilot_gemini import extract_local_direction
from radio_profiles import EMOTIONS, MASK_STYLE
from radio_reaction import EXCHANGE_STYLE, NO_DOUBT, plain

LEGACY_STYLE = "dialogue-v3"
STYLE = "dialogue-v4"


# Prefer an authored turn. For older scripts only interpret clear acting cues,
# never a feeling mentioned by a character in the dialogue itself.
CUES = (
    ("fear", r"urk|urkmus|dehsetle|korkuyla|korku(yu|nu)?|korkarak|korkmus|panikle"),
    ("anger", r"ofke(li|yle|len|ni)?|sinirlen|kizgin(la|likla)?|hiddetlen|huysuz"),
    ("sorrow", r"huzun(le|len|lu)?|keder(le|li)?|uzgun|kirgin|sesin kirilsin"),
    ("shame", r"mahcup|utanarak|utancla|pisman(sin)?|utan|ozur dile"),
    ("worry", r"endise(li|yle|len|ni)?|kaygi(li|yla|ni)?|tedirgin|telas(li|la|i)?|sabirsiz"),
    ("doubt", r"tereddut(le| et)?|kararsiz|karar veremeyip|emin olamayip|cekinerek|anlamaya calis"),
    ("urgency", r"acele et|telaslan|aceleyle|aciliyetle|acil bir emir"),
    ("surprise", r"saskin(likla)?|sasir(ip|arak)?|inanamayarak|inanmak iste"),
    ("joy", r"sevin(c|cle|erek)?|sevincini|neseyle|mutlulukla|gulerek|memnun ol"),
    ("resolve", r"kararlilikla|kararli|ciddiles|ciddi bir teklife gec|kesin karar|sakayi birak(ip)?"),
)
RELEASE = re.compile(r"\b(?:rahatla|rahatlayarak|rahatlayip|rahatlikla|sakinles|yat(is|istiktan sonra)|"
                     r"gerilimi birak|kendini toparla|kendini toparlarken|icine su serpilsin)\b")
MASK = re.compile(r"\b(?:sakla|saklamaya|belli etme|bastir|gizle|gizlemeye|belli etmeden)\b")
GROW = re.compile(r"\b(?:sabirsiz|giderek|arttir|daha da|sonunda urk|sabrin tuken|iyice|artik daha)\b")
PEAK = re.compile(r"\b(?:panikle|haykir|feryat et|patla|dehsetle|korkuyla hizlansin)\b")
ALARM = re.compile(r"^(?:cabuk|kos|hemen|yardim edin|acele et)\b")

# Compact, playable cues, rather than a number or another actor's spoken words.
FEELING = {
    "tension": ("Gerginlik", "Gerginliğini"),
    "worry": ("Kaygı", "Kaygını"), "fear": ("Korku", "Korkunu"),
    "anger": ("Öfke", "Öfkeni"), "sorrow": ("Hüzün", "Hüznünü"),
    "shame": ("Mahcubiyet", "Mahcubiyetini"), "joy": ("Sevinç", "Sevincini"),
    "surprise": ("Şaşkınlık", "Şaşkınlığını"), "urgency": ("Telaş", "Telaşını"),
    "resolve": ("Kararlılık", "Kararlılığını"), "doubt": ("Tereddüt", "Tereddüdünü"),
    "relief": ("Rahatlama", "Rahatlamanı"),
}
STAGE = {"held": "gizli", "begin": "başlıyor", "rise": "artıyor", "peak": "dorukta",
         "carry": "sürüyor", "release": "çözülüyor"}


def _hint(cue):
    if not MASK.search(cue) and re.search(r"\b(?:degil|konusma|yansitma|oynama|ekleme|olmadan)\b", cue):
        return None
    return next((kind for kind, pattern in CUES if re.search(rf"\b(?:{pattern})\b", cue)), None)


def _parts(line, script):
    role = (script.get("cast") or {}).get(line.get("speaker")) or {}
    override = (script.get("performance") or {}).get(line.get("character"))
    if override:
        role = dict(role, delivery=override)
    full = line.get("direction", "")
    if (not isinstance(role, dict) or not role.get("delivery")
            or not full.startswith(role["delivery"].strip().rstrip(".")+". ")):
        return "", full
    return role["delivery"], extract_local_direction(full, role)


def _step(line, previous, first, script):
    delivery, intention = _parts(line, script)
    cue = plain(intention)
    if script.get("turn_style") == EXCHANGE_STYLE:
        cue = NO_DOUBT.sub("", cue)
    authored = line.get("emotion") if line.get("emotion") in EMOTIONS else None
    if authored == "neutral":
        return None
    hint = _hint(cue)
    prior = previous and previous["emotion"]
    kind = authored or hint
    source = "script" if authored else "direction"
    held = MASK.search(cue)
    if not kind and first and MASK.search(plain(delivery)):
        kind = _hint(plain(delivery))
        held = bool(kind)
        source = "delivery"
    # Distinguish the urgent instruction from the underlying fear motivating it.
    alarm = bool(ALARM.match(plain(line.get("text"))) and "!" in line.get("text", ""))
    if not authored and not kind and alarm:
        kind = prior if prior in ("fear", "worry", "anger") else "urgency"
        source = "exclamation"
    release = authored == "relief" or (not authored and RELEASE.search(cue))
    if release:
        kind = (hint if authored == "relief" else kind) or prior or "relief"
        stage = "release"
    elif not kind and not prior:
        return None
    elif held:
        kind, stage = kind or prior, "held"
    elif (alarm or PEAK.search(cue)) and (kind or prior) in ("fear", "worry", "anger", "urgency"):
        kind, stage = kind or prior, "peak"
    elif prior and (GROW.search(cue) or (prior == "worry" and kind == "fear")):
        kind, stage = kind or prior, "rise"
    elif kind and kind != prior:
        stage = "begin"
    else:
        if not kind:
            source = "memory"
        kind = kind or prior
        stage = "held" if previous["stage"] == "held" and not authored and not hint else "carry"
    return dict(emotion=kind, stage=stage, source=source)


def plan(lines, script, *, memory=None):
    """Build each actor's arc before the scene is split into separate API takes."""
    memory = {} if memory is None else memory
    seen = set(memory)
    beats = []
    for line in lines:
        key = line.get("speaker") or line.get("character")
        if not key or key == "N" or line.get("perspective", "scene") != "scene":
            beats.append(None)
            continue
        returning = key in memory and key in seen and memory[key] and memory[key].get("_return")
        beat = _step(line, memory.get(key), key not in seen, script)
        if returning and beat and beat["source"] == "memory":
            beat["source"] = "previous_scene"
        seen.add(key)
        memory[key] = beat if beat and beat["stage"] != "release" else None
        beats.append(beat)
    return beats


TIME_JUMP = re.compile(r"\b(?:ertesi|yillar sonra|aradan|(?:bir|iki|uc|birkac|\d+) "
                       r"(?:saat|gun|hafta|yil) sonra|o geceyi hatirliyorum|o sabah|gecen gece)\b")


def linked(left, right):
    """A shared setting alone is not evidence of an uninterrupted exchange."""
    if not left or not left["lines"] or not right["lines"]:
        return False
    a, b = left["lines"][-1], right["lines"][0]
    if any(l.get("speaker") == "N" or l.get("perspective", "scene") != "scene"
           or l.get("action_frame") == "reported" for l in (a, b)):
        return False
    if TIME_JUMP.search(plain(b["text"])):
        return False
    if "continues" in right:
        return right["continues"] is True
    if _followup(right):
        return False
    return (left.get("space") and left["space"] == right.get("space")
            and left.get("ambience") == right.get("ambience")
            and a.get("speaker") != b.get("speaker") and a["text"].rstrip().endswith("?")
            and not b["text"].rstrip().endswith("?")
            and b.get("before", "none") == "none" and a.get("after", "none") == "none"
            and not any(l.get("speaker") == "N" or l.get("perspective", "scene") != "scene"
                        for l in left["lines"][-2:]))


def story_beats(script):
    """The previous recording format. Its prompts are part of signed take receipts."""
    previous, memory, actors = None, {}, {}
    for scene in script["scenes"]:
        current = {l["speaker"]: l.get("character") for l in scene["lines"]
                   if l.get("speaker") and l.get("perspective", "scene") == "scene"}
        if linked(previous, scene):
            memory = {k: dict(v, _return=True) if v else None for k, v in memory.items()
                      if k in current and k in actors and current[k] == actors[k]}
        else:
            memory = {}
        yield plan(scene["lines"], script, memory=memory)
        previous, actors = scene, current


_DISTRESS = {"fear", "sorrow", "worry", "shame", "anger"}
_FORCED_SMILE = re.compile(
    r"\b(?:zoraki|gulerek gecistir|gulumsemeye calis|gulmeye calis|saka(?:ya vur|yla gizle)|"
    r"neseli gorun|gulumseyerek gizle)\b")
_LOSS = re.compile(
    r"(?:(?:basin(?:iz)? sag olsun|cok uzgunum|ne yazik ki|maalesef) )?"
    r"(?:(?:annen|baban|esin|oglun|kizin|kardesin|anneniz|babaniz|esiniz|oglunuz|kiziniz|kardesiniz) "
    r"(?:oldu|vefat etti|hayatini kaybetti)|"
    r"(?:anneni|babani|esini|oglunu|kizini|kardesini|annenizi|babanizi|esinizi|oglunuzu|kizinizi|kardesinizi) "
    r"(?:kaybettik|kurtaramadik))")
_AFTERMATH = re.compile(r"\b(?:kotu haberi (?:sindir|kabulleneme)|gozyaslarini tut|acini gizle|yikilarak)\b")


def _direct_loss(previous, line, pair):
    """A strictly addressed, present-tense exchange. Talking about a loss isn't sufficient."""
    if (not pair or not previous or previous.get("speaker") == line.get("speaker")
            or previous.get("action_frame") == "reported" or line.get("action_frame") == "reported"):
        return False
    text = previous.get("text", "").strip()
    if any(c in text for c in '?“”"«»') or (previous.get("pause_ms") or 0) < 0:
        return False
    # Turkish folding makes "öldü" and "oldu" identical. Require the real verb.
    if plain(text).endswith(" oldu") and not re.search(r"\böldü\b", text, re.I):
        return False
    return bool(_LOSS.fullmatch(plain(text)))


def _progress(line, previous, first, script, news, *, sustain=False):
    beat = _step(line, previous, first, script)
    authored = line.get("emotion")
    cue = plain(_parts(line, script)[1])
    prior = previous and previous["emotion"]
    if not authored and (news or _AFTERMATH.search(cue)):
        if not beat or beat["source"] == "memory" or beat["emotion"] == "joy":
            beat = dict(emotion="sorrow", stage="begin", source="news" if news else "direction")
    if (not authored and prior in _DISTRESS and beat and beat["stage"] != "release"
            and (_FORCED_SMILE.search(cue) or (beat["emotion"] == "joy" and MASK.search(cue)))):
        beat = dict(emotion=prior, stage="held", source="mask")
    if not beat:
        return None
    if previous:
        # A character's own replies advance the curve. Interruptions by others don't.
        if beat["source"] == "memory":
            count = previous.get("replies", 0) + 1
            span = {"surprise": 1, "urgency": 2, "doubt": 2, "sorrow": 5}.get(prior, 3)
            if count > span and not sustain:
                return None
            strength = 1-.74*count/(span+1)
            beat.update(replies=count, strength=round(max(.60, strength) if sustain else strength, 2))
            if previous.get("_return"):
                beat["source"] = "previous_scene"
        beat["from_line"] = previous["_line"]
        if prior != beat["emotion"]:
            beat["from_emotion"] = prior
        if previous["stage"] in ("peak", "rise", "held") or prior != beat["emotion"]:
            beat["from_stage"] = previous["stage"]
    return beat


_TIME_CUT = re.compile(r"\b(?:(?:saatler|gunler|haftalar|aylar|bir sure|yillar) sonra|"
                       r"(?:yillar|aylar|gunler) (?:once|gecti)|(?:bir )?sonraki (?:gun|sabah)|"
                       r"(?:o|ertesi) aksam|sabah olunca|(?:bir|iki|uc|birkac|\d+) ay sonra)\b")
_WARNINGS = {"tehlike gecmedi", "pesimizdeler", "bizi takip ediyorlar", "kapiyi zorluyorlar",
             "hala pesimizdeler", "bizi izliyorlar"}
_COMFORT = {"sakin ol", "sakin olun", "korkma", "korkmayin", "yanindayim", "yaninizdayim",
            "merak etme", "merak etmeyin", "ben buradayim"}


def _time_cut(line):
    text = plain(line.get("text"))
    return TIME_JUMP.search(text) or _TIME_CUT.search(text)


def _followup(scene):
    """A new encounter moments later, with no shared dialogue or room implied."""
    return scene.get("immediate_followup") is True and "continues" not in scene


def _linked_feeling(left, right, *, immediate=False):
    """A brief narrator insert can split a conversation without ending it."""
    if not left or not left["lines"] or not right["lines"]:
        return False
    if _time_cut(right["lines"][0]):
        return False
    if linked(left, right):
        return True
    if not immediate and right.get("continues") is not True:
        return False
    # Keep this separate from location and foley continuity. Require an
    # explicit link and live dialogue on each side of the narration.
    words = 0
    for lines in (reversed(left["lines"]), right["lines"]):
        for line in lines:
            if line.get("action_frame") == "reported" or _time_cut(line):
                return False
            if line.get("speaker") != "N" and line.get("perspective", "scene") != "narration":
                if line.get("perspective", "scene") != "scene":
                    return False
                break
            words += len(line["text"].split())
        else:
            return False
    return (immediate or words > 0) and words <= 20


def _heard(before, line, pair):
    """React only to an unambiguous direct address, never to quoted information."""
    if (not pair or not before or before.get("speaker") in ("N", line.get("speaker"))
            or before.get("perspective", "scene") != "scene" or (before.get("pause_ms") or 0) < 0
            or any(l.get("action_frame") == "reported" for l in (line, before))):
        return ""
    text = before["text"].strip()
    if re.search(r'[?…“”"«»‘’\x27]|\.\.\.', text):
        return ""
    words = plain(text)
    if words in _WARNINGS:
        return "warning"
    if words in _COMFORT:
        return "comfort"
    return ""


def _follow(line, prior, first, script, news, heard):
    """Track the actor's unresolved situation, separately from the latest impulse."""
    if line.get("action_frame") == "reported":
        return _progress(line, None, False, script, news)
    old = (prior or {}).get("emotion")
    pending = bool((prior or {}).get("unresolved"))
    explicit = line.get("emotion_hold") is True
    reaction = heard if old in ("worry", "fear") and not line.get("emotion") else ""
    beat = _progress(line, prior, first, script, news,
                     sustain=pending or explicit or reaction == "warning")
    if not beat or beat["stage"] == "release":
        return beat
    if reaction and beat["source"] in ("memory", "previous_scene") and beat["stage"] != "held":
        if reaction == "warning":
            beat.update(source="warning", stage="rise", strength=1., replies=0)
            pending = True
        else:
            # Hearing reassurance is not evidence that the danger has passed.
            beat.update(source="comfort", strength=min(.82, beat["strength"]))
    same_concern = old == beat["emotion"] or {old, beat["emotion"]} <= {"fear", "worry"}
    if beat["emotion"] in _DISTRESS and (explicit or (pending and same_concern)):
        beat["unresolved"] = True
    return beat


def arc(script, *, follow=True):
    """Plan a new performance or a fresh mix. Do not mutate the script or cached prompts."""
    previous_scene, memory, number, last_actors = None, {}, 0, set()
    layered = follow and script.get("memory_style") == radio_memory.STYLE
    fade = layered and script.get("scene_emotion_style") == radio_memory.SCENE_STYLE
    frames = radio_context.frames(script) if layered else None
    aside = 0
    for scene in script["scenes"]:
        if layered:
            scene = dict(scene, lines=[dict(t, action_frame=next(frames)) for t in scene["lines"]])
        actors = {(line.get("speaker"), line.get("character")) for line in scene["lines"]
                  if line.get("speaker") != "N" and line.get("perspective", "scene") == "scene"}
        followup = fade and _followup(scene)
        if (layered and previous_scene and (scene.get("continues") is True or followup) and not actors
                and scene["lines"] and all(t.get("speaker") == "N" or t.get("perspective") == "narration"
                                           for t in scene["lines"])
                and not any(_time_cut(t) or t.get("action_frame") == "reported" for t in scene["lines"])):
            # An explicitly connected narrator-only interlude is not an actor's reply.
            aside += sum(len(t["text"].split()) for t in scene["lines"])
            if aside <= 20:
                previous_scene = dict(previous_scene, lines=previous_scene["lines"] + scene["lines"])
                number += len(scene["lines"])
                yield [None]*len(scene["lines"])
                continue
        connected = (_linked_feeling(previous_scene, scene, immediate=followup) if follow
                     else linked(previous_scene, scene))
        # Don't pass a warning, question or loss to a new conversation.
        continues = connected and not followup
        if connected:
            memory = {key: dict(value, _return=True) if value else None
                      for key, value in memory.items() if key in actors
                      and (not followup or (key[1] and radio_memory.carries(value)))}
        else:
            memory = {}
            aside = 0
        beats = []
        before = previous_scene["lines"][-1] if continues and len(actors | last_actors) == 2 else None
        if follow and before and (before.get("speaker") == "N" or before.get("perspective", "scene") != "scene"):
            before = None
        changes = None
        for line in scene["lines"]:
            number += 1
            slot = line.get("speaker") or line.get("character")
            key = (slot, line.get("character"))
            mode = line.get("perspective", "scene")
            if slot == "N" or mode == "narration":
                cut = _time_cut(line) if follow else TIME_JUMP.search(plain(line.get("text")))
                if layered:
                    aside += len(line["text"].split())
                if cut or aside > 20:
                    memory.clear()
            if not slot or slot == "N" or mode != "scene":
                before = None
                beats.append(None)
                continue
            aside = 0
            pair = len(actors) == 2 if beats else continues and len(actors | last_actors) == 2
            news = _direct_loss(before, line, pair if layered else len(actors) == 2 or (not beats and continues))
            if follow:
                prior = memory.get(key)
                if layered:
                    prior = radio_memory.underlying(prior)
                beat = _follow(line, prior, key not in memory, script, news, _heard(before, line, pair))
                if layered:
                    affected = news or _AFTERMATH.search(plain(_parts(line, script)[1]))
                    beat = radio_memory.track(beat, prior, line, number, affected)
                    if fade and key[1]:
                        radio_memory.across_scene(beat, prior)
            else:
                beat = _progress(line, memory.get(key), key not in memory, script, news)
            # An angry opening is not necessarily an angry ending. Preserve
            # sustained distress and the existing rules for outbursts.
            if (follow and script.get("concession_style") == radio_rethink.CONCESSION_STYLE
                    and beat and beat["emotion"] == "anger" and beat["source"] in ("script", "direction")
                    and beat["stage"] in ("begin", "rise", "carry")
                    and not beat.get("unresolved") and not beat.get("emotional_memory")):
                if changes is None:
                    changes = radio_rethink.recalls(script, scene)
                change = changes.get(len(beats))
                if change and change.kind in radio_rethink.CONCESSIONS:
                    beat = None
            if not follow or line.get("action_frame") != "reported":
                # The initial sting belongs to this particular listener. An
                # explicit sustained concern or separate loss still carries.
                personal = (script.get("hurt_style") == radio_memory.HURT_STYLE
                            and (line.get("hurt") or {}).get("phase") == "onset"
                            and beat and beat["emotion"] == "sorrow"
                            and beat["source"] in ("script", "direction")
                            and not (beat.get("unresolved") or beat.get("emotional_memory")))
                memory[key] = dict(beat, _line=number) if beat and beat["stage"] != "release" and not personal else None
            # Only this performance is masked. Don't turn private anger into an
            # audible outburst or require every subsequent reply to hide it.
            if (beat and script.get("mask_style") == MASK_STYLE and line.get("undertone") == beat["emotion"]
                    and beat["stage"] not in ("peak", "release")):
                beat = dict(beat, stage="held")
                beat.pop("scene_feeling", None)
            beats.append(beat)
            before = line
        yield beats
        previous_scene, last_actors = scene, actors


def closing_moods(scenes, cast, *, planner=arc, memory_style=None, scene_emotion_style=None):
    """Small context for the next writer call, also reconstructed on draft resume."""
    if not scenes:
        return {}
    script = {"cast": cast, "scenes": scenes, "memory_style": memory_style,
              "scene_emotion_style": scene_emotion_style}
    if memory_style == radio_memory.STYLE:
        frames = radio_context.frames(script)
        scenes = [dict(scene, lines=[dict(t, action_frame=next(frames)) for t in scene["lines"]])
                  for scene in scenes]
    planned = list(planner(script))
    index = len(scenes)-1
    trailing = 0
    if memory_style == radio_memory.STYLE:
        while index > 0 and (scenes[index].get("continues") is True or
                             (scene_emotion_style == radio_memory.SCENE_STYLE and _followup(scenes[index]))):
            bridge = scenes[index]["lines"]
            if not all(t.get("speaker") == "N" or t.get("perspective") == "narration" for t in bridge):
                break
            trailing += sum(len(t["text"].split()) for t in bridge)
            if trailing > 20 or any(_time_cut(t) or t.get("action_frame") == "reported" for t in bridge):
                return {}
            index -= 1
    moods = {}
    aside = 0
    for line, beat in zip(scenes[index]["lines"], planned[index], strict=True):
        if line.get("speaker") == "N" or line.get("perspective", "scene") != "scene":
            if memory_style == radio_memory.STYLE:
                aside += len(line["text"].split())
            if _time_cut(line):
                moods.clear()
            continue
        if aside > 20:
            moods.clear()
        aside = 0
        if line.get("action_frame") == "reported":
            continue
        for actor in (beat or {}).get("reconciled", ()):
            moods.pop(actor, None)
        name = line.get("character")
        if name and beat and beat["stage"] != "release":
            moods[name] = label(beat)
            if beat.get("unresolved"):
                moods[name] += " (nedeni hâlâ sürüyor)"
        else:
            moods.pop(name, None)
    return {} if aside+trailing > 20 else moods


def label(beat):
    if beat.get("lingering"):
        name = "Kırgınlık" if beat["lingering"] == "hurt" else FEELING[beat["emotion"]][0]
        return name + (" · gündelik söze taşınıyor" if beat["replies"] == 1 else " · hafifliyor")
    if beat.get("source") == "exchange":
        return beat["description"]
    name = FEELING[beat["emotion"]][0]
    if extra := radio_memory.label(beat):
        return name + " · " + extra
    if beat.get("from_emotion"):
        name = FEELING[beat["from_emotion"]][0] + " → " + name
    if beat.get("source") == "comfort":
        return name + " · teselliye yanıt"
    if beat.get("source") == "warning":
        return name + " · uyarıyla artıyor"
    if beat.get("unresolved"):
        return name + " " + STAGE[beat["stage"]]
    if beat.get("replies", 0) >= 2:
        return name + " hafifliyor"
    return name + " " + STAGE[beat["stage"]]


def note(beat):
    if beat.get("source") == "exchange":
        return beat["direction"]
    kind, stage = beat["emotion"], beat["stage"]
    noun, obj = FEELING[kind]
    if stage == "release":
        return "İlk sözü tut, sona doğru gevşe."
    if beat.get("source") == "warning":
        return f"Uyarıyla {noun.lower()} artsın, sözleri yutma."
    if beat.get("source") == "comfort":
        return f"Biraz yumuşa, {noun.lower()} hâlâ duyulsun."
    if beat.get("source") == "news":
        return "Haberi sindir. İlk sözü güçlükle çıkar, sonunu net getir."
    if beat.get("source") == "mask":
        return f"Gülüşün altında {noun.lower()} sezilsin."
    if cue := radio_memory.direction(beat):
        return cue
    if beat.get("from_emotion") and stage in ("begin", "rise"):
        return f"{FEELING[beat['from_emotion']][0]} ilk sözde kalsın. {noun} sonra gelsin."
    if beat.get("unresolved"):
        if stage == "held":
            return f"{obj} gizle, yalnız son hecede sezdir."
        if stage == "carry":
            return f"{obj} koru, ilk sözde hafifçe sezdir."
    if beat.get("replies", 0) >= 2:
        return f"{obj} yalnız hafif bir iz gibi taşı."
    if beat.get("from_stage") == "peak" and stage == "carry":
        return "İlk sözde gerilim kalsın, sonra nefesini toparla."
    if stage == "held":
        return f"{obj} yalnız son hecede hafifçe sezdir."
    if stage == "rise":
        return f"{noun} son söze doğru daha çok duyulsun."
    if stage == "peak":
        return f"{obj} ilk söze yükle. Bağırmadan net kal."
    if stage == "carry":
        if beat.get("source") == "previous_scene":
            return f"{noun} sürüyor. Son cümlendeki tınıyı koru."
        return f"{noun} hâlâ içinde. Aynı tınıyla sürdür."
    return f"{noun} sesine yeni giriyor."


def _with_cue(direction, delivery, beat, current):
    cue = note(beat)
    if not current:
        if len(direction) + len(cue) >= 250:
            cue = FEELING[beat["emotion"]][0] + " " + STAGE[beat["stage"]] + "."
        return direction + " " + cue if len(direction) + len(cue) < 250 else direction
    # Keep the actor's delivery and first local action together. On long
    # prompts put the new cue ahead of the optional tail so diction can fit.
    if len(direction) + len(cue) < 190:
        return direction + " " + cue
    base = delivery.strip().rstrip(".") + ". " if delivery else ""
    if not direction.startswith(base):
        base = ""
    local = direction[len(base):]
    if len(direction) + len(cue) >= 250:
        cue = label(beat).replace(" → ", " ardından ") + "."
    first, stop, rest = local.partition(". ")
    if stop and len(base) + len(first) + len(cue) < 185:
        base, local = base + first + stop, rest
    if len(base) + len(local) + len(cue) >= 250:
        local = local[:248-len(base)-len(cue)].rsplit(" ", 1)[0].rstrip(".,") + "."
    return base + cue + " " + local


def coach(lines, script, beats=None):
    result = []
    tracked = beats is not None
    for line, beat in zip(lines, beats if beats is not None else plan(lines, script), strict=True):
        direction = line["direction"]
        delivery, _ = _parts(line, script)
        # A legacy cast card can include a temporary instruction like
        # "hide your worry". Do not re-impose it after the reveal.
        if (line.get("speaker") != "N" and line.get("perspective", "scene") == "scene"
                and delivery and (not beat or beat["stage"] != "held")):
            prefix = delivery.strip().rstrip(".") + ". "
            if direction.startswith(prefix) and len(direction) > len(prefix):
                sentences = re.split(r"(?<=[.!?])\s+", prefix.strip())
                direction = " ".join([s for s in sentences if not (MASK.search(plain(s)) and _hint(plain(s)))]
                                     + [direction[len(prefix):]])
        if beat:
            direction = _with_cue(direction, delivery, beat, tracked and script.get("emotion_style") in (STYLE, LEGACY_STYLE))
        actor = dict(line, direction=direction)
        if tracked and beat and (beat["stage"] in ("peak", "rise", "release") or
                                 (script.get("emotion_style") in (STYLE, LEGACY_STYLE) and
                                  (beat["emotion"] in _DISTRESS or beat.get("from_emotion")
                                   or beat.get("emotional_memory")))):
            actor["_expressive"] = True
        result.append(actor)
    return result


def mark(rows, script, *, planner=arc):
    beats = [beat for scene in planner(script) for beat in scene]
    for row, beat in zip(rows, beats, strict=True):
        if beat:
            row["acting"] = beat


def events(rows, offset):
    for row in rows:
        if "acting" in row:
            yield dict(line=row["line"], when="acting", start_ms=row["start_ms"] + offset,
                       end_ms=row["end_ms"] + offset, **row["acting"])
