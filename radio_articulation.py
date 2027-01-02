"""Short Turkish word boundaries worth coaching without rewriting the script."""

import re

from radio_profiles import name_key

LEGACY_STYLE = "tr-boundaries-v1"
STYLE = "tr-boundaries-v2"

# A reduced final vowel can turn the object + particle into a different word
# ("bunu da" -> "bunda"). Prefer this risk over a less specific reminder.
_ENDINGS = {"bunu": "nu", "şunu": "nu", "onu": "nu", "beni": "ni",
            "seni": "ni", "bizi": "zi", "sizi": "zi"}
_PAIRS = re.compile(
    r"\b(?:(?:bunu|şunu|onu) (?:da|mu)|(?:beni|seni|bizi|sizi) (?:de|mi)"
    r"|(?:ben|sen|biz|siz|belki) de|(?:o|bu|şu) da)\b"
)


_COMPRESSED = re.compile(r"\b(?:mendireğ[a-zçğıöşü]{1,10}|[a-zçğıöşü]{2,14}unun|anahtarı)\b")
_DAY = re.compile(r"\b(?:yarın da|bugün de|dün de)\b")


def _complete_word(text):
    """One short delivery hint. Never turn a spelling hint into spoken syllables."""
    match = _COMPRESSED.search(text)
    if match:
        word = match[0]
        if word == "anahtarı":
            return "«anahtarı» derken son «ı» duyulsun."
        if word.startswith("mendireğ"):
            return f"«{word}» içinde «di» hecesini net söyle."
        return f"«{word}» sonundaki iki heceyi tamamla."
    if match := _DAY.search(text):
        return f"«{match[0]}» iki kelime olarak duyulsun."
    return ""


def cue(text, *, retry=False, style=STYLE):
    """At most one instruction, never a pause inside the phrase."""
    plain = name_key(text)
    matches = _PAIRS.findall(plain)
    if not matches:
        return _complete_word(plain) if style == STYLE else ""
    phrase = next((m for m in matches if m.split()[0] in _ENDINGS), matches[0])
    ending = _ENDINGS.get(phrase.split()[0])
    if ending:
        if retry:
            return f"«{phrase}» derken «{ending}» hecesini tamamla, akışı koru."
        return f"«{phrase}» derken «{ending}» hecesi net duyulsun."
    if retry:
        return f"«{phrase}» sözlerini duraksamadan iki ayrı kelime olarak söyle."
    return f"«{phrase}» iki kelime olarak duyulsun."
