"""Short Turkish word boundaries worth coaching without rewriting the script."""

import re

from radio_profiles import name_key

STYLE = "tr-boundaries-v1"

# A reduced final vowel can turn the object + particle into a different word
# ("bunu da" -> "bunda"). Prefer this risk over a less specific reminder.
_ENDINGS = {"bunu": "nu", "şunu": "nu", "onu": "nu", "beni": "ni",
            "seni": "ni", "bizi": "zi", "sizi": "zi"}
_PAIRS = re.compile(
    r"\b(?:(?:bunu|şunu|onu) (?:da|mu)|(?:beni|seni|bizi|sizi) (?:de|mi)"
    r"|(?:ben|sen|biz|siz|belki) de|(?:o|bu|şu) da)\b"
)


def cue(text, *, retry=False):
    """At most one instruction, never a pause inside the phrase."""
    matches = _PAIRS.findall(name_key(text))
    if not matches:
        return ""
    phrase = next((m for m in matches if m.split()[0] in _ENDINGS), matches[0])
    ending = _ENDINGS.get(phrase.split()[0])
    if ending:
        if retry:
            return f"«{phrase}» derken «{ending}» hecesini tamamla, akışı koru."
        return f"«{phrase}» derken «{ending}» hecesi net duyulsun."
    if retry:
        return f"«{phrase}» sözlerini duraksamadan iki ayrı kelime olarak söyle."
    return f"«{phrase}» iki kelime olarak duyulsun."
