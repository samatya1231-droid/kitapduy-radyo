"""Short, character-local changes in expression. The spoken words never select a smile."""

import re

from radio_reaction import plain

STYLE = "spoken-smile-v1"
LABELS = {"warm": "İçten gülümseme", "fleeting": "İstemsiz tebessüm", "held": "Gülüşü tutma"}
GUIDE = (
    "\nYalnız kaynakta konuşan kişinin o anda belli olan ifadesi için seyrek olarak smile_hint seç. "
    "İçten gülümsüyorsa warm, bir an istemeden tebessüm ediyorsa fleeting, gülmemek için kendini "
    "tutuyorsa held. Alayda, zoraki gülüşte, üzüntüyü saklarken, başkasını anlatırken veya emin değilsen null bırak. "
    "Aynı ifadeyi direction içinde tekrarlama. Metne kahkaha, ünlem veya yeni söz ekleme."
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


def normalize(line, space):
    # Only the director can commit the marker used in the studio.
    line.pop("_smile", None)
    line.pop("smile_reading", None)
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


def reading(script, original, turn, local, beat, previous, heard, actor, address):
    import radio_address
    import radio_emotion
    import radio_habits
    import radio_turns

    kind = original.get("smile_hint")
    text = original["text"]
    if (not isinstance(kind, str) or kind not in LABELS or original.get("speaker") == "N"
            or original.get("perspective", "scene") != "scene" or original.get("space") == "telephone"
            or original.get("action_frame") == "reported" or original.get("pause_ms", 0) < 0
            or original.get("emotion") not in (None, "joy") or original.get("ambient_state") not in (None, "normal")
            or any(original.get(k) for k in _OTHER) or any(turn.get(k) for k in _BUSY)
            or (address and address.get("form") not in ("samimi", "şefkatli", "doğal"))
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
    if (radio_emotion._hint(cue) not in (None, "joy")
            or any(p.search(cue) for p in (_CONFLICT, radio_emotion.MASK, radio_address._SPECIFIC,
                                           radio_address._CAUTION, radio_turns.WAIT, radio_turns.FAST, radio_turns.CUT))):
        return
    speech = radio_habits.clean(actor.get("speech"))
    humor = plain(speech.get("humor"))
    restrained = (speech.get("pace") == "ölçülü" or
                  (re.search(r"\b(?:kuru|ince|olculu)\b", humor)
                   and not re.search(r"\b(?:yok\w*|degil\w*|sevmez|kacin\w*)\b", humor)))
    return (_RESERVED if restrained else CUES)[kind]


def freeze(script, scenes):
    if script.get("smile_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("smile_reading", None)
            kind = turn.get("_smile")
            if (isinstance(kind, str) and kind == line.get("smile_hint") and kind in LABELS
                    and any(notes[kind] in turn["direction"] for notes in (CUES, _RESERVED))):
                line["smile_reading"] = kind


def mark(script, rows, lines):
    if script.get("smile_style") != STYLE:
        return
    for row, line in zip(rows, lines, strict=True):
        kind = line.get("smile_reading")
        if (isinstance(kind, str) and kind in LABELS and kind == line.get("smile_hint")
                and row["mode"] == "scene" and row.get("space") != "telephone"
                and row.get("action_frame") != "reported" and not row.get("_overlap")
                and row.get("reply_alignment") != "uncertain"):
            row["smile_reading"] = kind
            if kind == "held":
                row["_keep_air"] = True
