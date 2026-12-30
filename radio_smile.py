"""Short, character-local changes in expression. The spoken words never select a smile."""

import re

from radio_reaction import plain

STYLE = "spoken-smile-v1"
EXCHANGE_STYLE = "shared-smile-v1"
EXPRESSIONS = {"share": "warm", "banter": "fleeting", "compose": "held"}
EXCHANGES = {"share": "Gülümsemeye karşılık", "banter": "Şakayı sürdürme", "compose": "Ciddiyetini koruma"}
REPLIES = {
    "share": "Gülümsemesini yakala. Cevabın ortası ısınsın, sonunu kendi tonunda söyle. Sesli gülme.",
    "banter": "Şakasını yakala. İlk sözü düz söyle, son vurguda ona takıl. Sesli gülme.",
    "compose": "İlk vurguda gülüşünü bastır. Heceleri net söyleyip hemen ciddileş. Sesli gülme.",
}
DRY_REPLIES = {
    "share": "Gülümsemesine küçük bir sıcaklıkla karşılık ver. Sakin bitir, sesli gülme.",
    "banter": "Şakayı kuru bir tonla geri ver. Son hecede belli belirsiz takıl. Sesli gülme.",
    "compose": "Bir an gülüşünü tut. Sesini kısmadan hemen resmî tonuna dön. Sesli gülme.",
}
LABELS = {"warm": "İçten gülümseme", "fleeting": "İstemsiz tebessüm", "held": "Gülüşü tutma"}
GUIDE = (
    "\nYalnız kaynakta konuşan kişinin o anda belli olan ifadesi için seyrek olarak smile_hint seç. "
    "İçten gülümsüyorsa warm, bir an istemeden tebessüm ediyorsa fleeting, gülmemek için kendini "
    "tutuyorsa held. Alayda, zoraki gülüşte, üzüntüyü saklarken, başkasını anlatırken veya emin değilsen null bırak. "
    "Aynı ifadeyi direction içinde tekrarlama. Metne kahkaha, ünlem veya yeni söz ekleme."
    "\nYalnız karşılıklı bir an kaynakta belirginse sahnede bir kez ilk kişiye smile_hint, "
    "hemen cevap verene sadece smile_exchange yaz. Gülümsemeye karşılık veriyorsa share, "
    "şakayı sevecen bir karşılıkla sürdürüyorsa banter, ciddi ortamda gülüşünü bastırıp toparlanıyorsa "
    "compose seç. Alay, acı haber, korku veya belirsiz muhatapta kullanma. Espri uydurma."
)
CUES = {
    "warm": "Söze doğal gir. Sonuna doğru sesin içten bir gülümsemeyle yumuşasın. Sesli gülme.",
    "fleeting": "İlk vurguda sesine bir an tebessüm kaçsın. Gülmeden kendi tonuna dön, net bitir.",
    "held": "İlk sözde gülüşünü zor tut. Sesli gülmeden toparlan, heceleri tam söyle.",
}
_RESERVED = {
    "warm": "Son sözde belli belirsiz gülümse. Ölçünü koru, sesli gülme.",
    "fleeting": "İlk sözde küçük bir tebessüm sezilsin. Hemen durul, sesli gülme.",
    "held": "Gülüşünü tutarken yalnız ilk vurgun esnesin. Gülmeden sakin ve net bitir.",
}
_CONFLICT = re.compile(
    r"\b(?:gulum\w*|gulme\w*|gulerek|gulus\w*|tebessum\w*|kahkaha\w*|kikirda\w*|zoraki|sahte\w*|"
    r"alay\w*|ironi\w*|igneley\w*|sarkastik\w*|kucumse\w*|buruk\w*|aci|aciyla|agla\w*|sert\w*|"
    r"yas tut\w*|matem\w*|uzul\w*|hickir\w*|gozyas\w*|gozlerin dol\w*|taziye\w*|"
    r"ciddi\w*|duz oku|ifadesiz|tekduze\w*|notr|resmi\w*|soguk\w*|mesafe\w*|saka yapma|"
    r"taklit\w*|gizle\w*|bastir\w*|sakla\w*|belli etme\w*|nefes\w*|soluk\w*|fisilda\w*)\b")
_OTHER = ("affection_hint", "affection", "hurt", "emotion_arc", "emotion_hold", "phrase_intent", "knowledge",
          "trust", "trust_change", "insight", "reply_intent", "notices", "subtext", "undertone", "perception",
          "physical_beat", "physical_state", "hesitation_after", "projection", "listening", "sound_beat",
          "sound_reply", "turn_return", "pace_turn", "rethink", "focus_word", "word_focus")
_BUSY = ("_wait", "_entrance", "_handoff", "_interrupted", "_response", "_yield_floor", "_offer_sentence",
         "_finish_sentence", "_ambient", "_identity_protected")
_BAD_NEWS = re.compile(r"\b(?:basin(?:iz)? sag olsun|vefat etti\w*|hayatini kaybetti\w*|"
                       r"cenaze\w*|(?:annemi|babami|kardesimi|esimi|oglumu|kizimi) kaybettim)\b")


def normalize(line, space):
    # Only the director can commit the marker used in the studio.
    line.pop("_smile", None)
    line.pop("smile_reading", None)
    line.pop("smile_exchange_reading", None)
    line.pop("_shared_smile", None)
    link = line.get("smile_exchange")
    if (not isinstance(link, str) or link not in EXCHANGES or line.get("speaker") == "N"
            or line.get("perspective") != "scene" or line.get("action_frame") == "reported"
            or space in ("telephone", "none")):
        line.pop("smile_exchange", None)
    else:
        # A reply is conditional. Never let it fall back to an independent laugh.
        line.pop("smile_hint", None)
    kind = line.get("smile_hint")
    if (not isinstance(kind, str) or kind not in LABELS or line.get("speaker") == "N"
            or line.get("perspective") != "scene" or line.get("action_frame") == "reported"
            or space == "telephone"):
        line.pop("smile_hint", None)


def repeated(directed, original):
    """Leave a plain turn between gestures, and use each once per actor per scene."""
    kind = original.get("smile_hint")
    return bool(kind and directed and (directed[-1].get("_smile") or any(
        t.get("_smile") == kind and t["speaker"] == original["speaker"] for t in directed)))


def for_actor(script, original, previous, directed, members, space):
    """A second consecutive smile requires an actual first performance and a known listener."""
    import radio_address
    import radio_emotion
    import radio_habits
    import radio_turns

    link = original.get("smile_exchange")
    if script.get("smile_exchange_style") != EXCHANGE_STYLE or not isinstance(link, str) or link not in EXCHANGES:
        return dict(original, smile_hint=None) if repeated(directed, original) else original
    plain_turn = dict(original, smile_hint=None)
    if not previous or not directed or space in ("telephone", "none"):
        return plain_turn
    cast = script.get("cast") or {}
    lead = directed[-1].get("_smile")
    speaker, source = original["speaker"], previous["speaker"]
    if (lead not in LABELS or previous.get("smile_hint") != lead or (lead == "held" and link != "compose")
            or _BAD_NEWS.search(plain(previous["text"]))
            or speaker == source or radio_turns.protected(previous, original)
            or radio_emotion._time_cut(original) or previous.get("space") != original.get("space")
            or any(t.get("_shared_smile") or (t["speaker"] == speaker and t.get("_smile") == EXPRESSIONS[link])
                   for t in directed)
            or any(t.get("action_frame") == "reported" or t.get("perspective", "scene") != "scene"
                   or t.get("listener_beat") or t.get("body_action") or t.get("tone_repair")
                   or t.get("lingering") or t.get("influence") for t in (previous, original))
            or radio_address.listener(previous, cast, members) != speaker
            or radio_address.listener(original, cast, members) != source):
        return plain_turn
    for slot, other in ((speaker, source), (source, speaker)):
        speech = radio_habits.clean((cast.get(slot) or {}).get("speech"))
        if link == "banter" and re.search(r"\b(?:yok\w*|sevmez|kacin\w*|yapmaz|kullanmaz)\b",
                                           plain(speech.get("humor"))):
            return plain_turn
        partner = cast.get(other) or {}
        names = {radio_address.name_key(n) for n in [partner.get("name", ""), *partner.get("aliases", [])]}
        for contact in speech.get("address", []):
            if (radio_address.name_key(contact["name"]) in names
                    and (contact["form"] == "mesafeli" or contact["form"] == "resmi" and link != "compose")):
                return plain_turn
    return dict(original, smile_hint=EXPRESSIONS[link], _shared_smile=link)


def reading(script, original, turn, local, beat, previous, heard, actor, address):
    import radio_address
    import radio_emotion
    import radio_habits
    import radio_turns

    kind = original.get("smile_hint")
    link = original.get("_shared_smile")
    text = original["text"]
    if script.get("smile_exchange_style") == EXCHANGE_STYLE and _BAD_NEWS.search(plain(text)):
        return
    if (not isinstance(kind, str) or kind not in LABELS or original.get("speaker") == "N"
            or original.get("perspective", "scene") != "scene" or original.get("space") == "telephone"
            or original.get("action_frame") == "reported" or original.get("pause_ms", 0) < 0
            or original.get("emotion") not in (None, "joy") or original.get("ambient_state") not in (None, "normal")
            or any(original.get(k) for k in _OTHER) or any(turn.get(k) for k in _BUSY)
            or (address and address.get("form") not in ("samimi", "şefkatli", "doğal")
                and not (link == "compose" and address.get("form") == "resmi"))
            or (original.get("rapport") or {}).get("stage") in ("reserved", "opening")
            or text.rstrip().endswith(("…", "...", "—", "–"))
            or len(plain(text).split()) < (3 if kind == "held" else 2)
            or radio_address._QUOTED.search(text) or radio_address._REPORT.search(plain(text))
            or radio_habits.in_disguise(script, previous, original)):
        return
    # Never brighten an unresolved emotion, a concealed reaction or a partner's serious news.
    if beat and not (beat.get("emotion") == "joy" and beat.get("stage") in ("begin", "rise")
                     and beat.get("source") in ("script", "direction") and not beat.get("from_emotion")):
        return
    if previous and previous.get("listening") == "smile_reply":
        return
    if previous and previous.get("speaker") != original["speaker"]:
        if ((heard and heard.get("emotion") not in (None, "joy"))
                or previous.get("emotion") not in (None, "neutral", "joy") or previous.get("pause_ms", 0) < 0
                or any(previous.get(k) for k in ("hurt", "trust", "subtext", "undertone", "physical_beat"))):
            return
    cue = plain(local)
    if link == "compose":
        cue = re.sub(r"\b(?:ciddiyetini koru|ciddi kal|resmi tonu koru)\b", "", cue)
    if (radio_emotion._hint(cue) not in (None, "joy")
            or any(p.search(cue) for p in (_CONFLICT, radio_emotion.MASK, radio_address._SPECIFIC,
                                           radio_address._CAUTION, radio_turns.WAIT, radio_turns.FAST, radio_turns.CUT))):
        return
    speech = radio_habits.clean(actor.get("speech"))
    humor = plain(speech.get("humor"))
    restrained = (speech.get("pace") == "ölçülü" or
                  (re.search(r"\b(?:kuru|ince|olculu)\b", humor)
                   and not re.search(r"\b(?:yok\w*|degil\w*|sevmez|kacin\w*)\b", humor)))
    if link in EXCHANGES:
        return (DRY_REPLIES if restrained else REPLIES)[link]
    return (_RESERVED if restrained else CUES)[kind]


def target(link, actor, pulse):
    """A playful comeback can arrive sooner than a shared moment of warmth."""
    pace = ((actor or {}).get("speech") or {}).get("pace")
    shift = {"atik": -15, "ölçülü": 25}.get(pace, 0)
    if pulse is not None:
        shift += max(-20, min(20, round((pulse-200)*.25)))
    return (210 if link == "banter" else 305) + shift


def freeze(script, scenes):
    if script.get("smile_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        previous = None
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("smile_reading", None)
            line.pop("smile_exchange_reading", None)
            kind = turn.get("_smile")
            link = turn.get("_shared_smile")
            if (script.get("smile_exchange_style") == EXCHANGE_STYLE and link in EXCHANGES
                    and link == line.get("smile_exchange") and kind == EXPRESSIONS[link]
                    and previous and previous.get("smile_reading") and previous["speaker"] != line["speaker"]
                    and any(notes[link] in turn["direction"] for notes in (REPLIES, DRY_REPLIES))):
                line.update(smile_reading=kind, smile_exchange_reading=link)
            elif (isinstance(kind, str) and kind == line.get("smile_hint") and kind in LABELS
                    and any(notes[kind] in turn["direction"] for notes in (CUES, _RESERVED))):
                line["smile_reading"] = kind
            previous = line


def mark(script, rows, lines):
    if script.get("smile_style") != STYLE:
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        kind = line.get("smile_reading")
        link = line.get("smile_exchange_reading")
        linked = (script.get("smile_exchange_style") == EXCHANGE_STYLE and i and isinstance(link, str)
                  and link in EXCHANGES and line.get("smile_exchange") == link and kind == EXPRESSIONS[link]
                  and rows[i-1].get("smile_reading") and rows[i-1]["scene"] == row["scene"]
                  and rows[i-1].get("space") == row.get("space") and rows[i-1]["name"] != row["name"])
        if (isinstance(kind, str) and kind in LABELS and (linked or kind == line.get("smile_hint"))
                and row["mode"] == "scene" and row.get("space") != "telephone"
                and row.get("action_frame") != "reported" and not row.get("_overlap")
                and row.get("reply_alignment") != "uncertain"):
            row["smile_reading"] = kind
            if linked:
                row["smile_exchange"] = link
            if kind == "held":
                row["_keep_air"] = True
