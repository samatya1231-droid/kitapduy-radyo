"""Book-scoped cast and production settings. No guessing identity from surnames."""

import json
import re
import unicodedata

THEMES = ("polisiye", "dram", "macera", "gerilim", "tarih", "kapali")
EVENTS = (
    "none",
    "clock",
    "keys",
    "drawer",
    "door_open",
    "door_close",
    "chair",
    "letter",
    "pages",
    "stairs",
    "running",
    "telephone",
    "glass",
    "fire",
    "thunder",
    "wind",
    "waves",
    "train",
    "steps",
    "chime",
    "tap",
)
_TITLES = re.compile(r"^(?:(?:dr|doktor|prof|profesör|bay|bayan|mr|mrs|ms|miss|sir)\.?\s+)+")


def name_key(text):
    text = unicodedata.normalize("NFC", text).translate(str.maketrans("Iİ", "ıi")).lower()
    return " ".join(text.split())


def plain(text):
    return _TITLES.sub("", name_key(text)) or name_key(text)


def actor_index(actors):
    lookup = {}
    for actor in actors:
        aliases = actor.get("aliases", [])
        if not isinstance(aliases, list) or len(aliases) > 12:
            raise ValueError("Oyuncunun diğer adlarını liste olarak yazın.")
        for name in (actor["name"], *aliases):
            if not isinstance(name, str) or not name.strip() or len(name) > 100:
                raise ValueError("Oyuncunun geçerli bir adı olmalı.")
            key = plain(name)
            if lookup.setdefault(key, actor) is not actor:
                raise ValueError(f"İki karakter aynı adla eşleşiyor ({name}). Kadroyu kontrol edin.")
    return lookup


def align_cast(script, roster):
    """Only rewrite speaker labels. Spoken text is never changed."""
    if not roster or not isinstance(script, dict) or not isinstance(script.get("cast"), dict):
        return
    index = actor_index(roster["actors"])
    for role in script["cast"].values():
        if not isinstance(role, dict) or not isinstance(role.get("name"), str):
            continue
        match = index.get(plain(role["name"]))
        if match:
            role["name"] = match["name"]
    for scene in script.get("scenes", []):
        for line in scene["lines"]:
            if isinstance(line.get("character"), str):
                match = index.get(plain(line["character"]))
                if match:
                    line["character"] = match["name"]


def settings(source):
    path = source.with_suffix(".yapim.json")
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    if not isinstance(data, dict) or type(data.get("complete", True)) is not bool:
        raise ValueError("Yapım ayarlarında complete bir mantıksal değer olmalı.")
    if data.get("theme", "dram") not in THEMES:
        raise ValueError("Geçersiz müzik teması.")
    return data


def continuity(script, number):
    """A concise story ledger for the next episode, without audio or credentials."""
    lines = [line for scene in script["scenes"] for line in scene["lines"]]
    return {
        "episode": number,
        "title": script["title"][:120],
        "ending": [f"{x['character']}: {x['text']}"[:240] for x in lines[-2:]],
        "notes": str(script.get("continuity") or "")[:460],
    }


def story_guide(roster, number):
    previous = (roster or {}).get("previous", {})
    if previous.get("episode") != number - 1:
        return ""
    return (
        "\nÖnceki oyunun sonu ve açık ipuçları aşağıda. Yeni olayı yalnız kaynaktan al. "
        "Aynı konuşmayı tekrar oynama. Kimin neyi bildiğini ve olay sırasını koru.\n"
        + json.dumps(previous, ensure_ascii=False)
    )
