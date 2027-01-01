"""Book-scoped cast and production settings. No guessing identity from surnames."""

import json
import re
import unicodedata

GENRES = ("polisiye", "dram", "macera", "gerilim", "tarih",
          "romantik", "korku", "fantastik", "komedi", "bilimkurgu")
THEMES = (*GENRES, "kapali")
KNOWLEDGE_EVENTS = ("ask", "suspect", "know", "reveal", "learn")
SUBTEXTS = ("fear", "sorrow", "jealousy", "deception", "worry", "anger", "shame")
DECEPTION_TONES = ("hesitant", "composed")
MASK_STYLE = "composure-v1"
PERCEPTION_STYLE = "perception-v1"
PRIVACY_STYLE = "private-conversation-v1"
DISCLOSURE_STYLE = "disclosure-v1"
NOTICES = ("probe", "comfort", "tact", "miss", "hidden_doubt")
EXPOSURES = ("relent", "resist")
WORD_REACTIONS = ("hurt", "moved", "support")
AFFECTIONS = ("love", "longing", "admiration", "reunion")
MOVING_STATES = ("lifting", "carrying", "setting_down", "climbing", "walking")
PHYSICAL_STATES = ("winded", "rising_angry", "waking", "holding_tears", "steady", *MOVING_STATES)
LISTENER_BEATS = {"breath": "Dinlerken hafif soluk", "shift": "Yerinde kıpırdanma",
                  "catch": "Bir an soluğu kesiliyor", "withhold": "Söze girmekten vazgeçiyor",
                  "prepare": "Cevaba hazırlanıyor", "impatient": "Sabırsızlığını tutuyor"}
BODY_ACTIONS = {"coat_on": "Dış giysisini giyiyor", "coat_off": "Dış giysisini çıkarıyor",
                "laces": "Bağcığını bağlayıp doğruluyor"}
EMOTIONS = ("worry", "fear", "anger", "sorrow", "shame", "joy", "surprise",
            "urgency", "resolve", "doubt", "relief", "neutral")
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
    "bell",
    "knock",
    "footsteps",
    "paper",
    "steps_wood",
    "steps_gravel",
    "steps_corridor",
    "keys_jingle",
    "lock_click",
    "handle_rattle",
    "door_creak_open",
    "elevator_ding",
    "elevator_ride",
    "light_switch",
    "drawer_wood",
    "desk_rummage",
    "chair_sit",
    "pages_rapid",
    "page_single",
    "glass_set",
    "glass_break",
    "outside_walk",
)
DURING_CONTINUOUS_EVENTS = (
    "steps_corridor",
    "steps_gravel",
    "steps_wood",
    "outside_walk",
    "elevator_ride",
    "desk_rummage",
    "steps",
    "footsteps",
    "running",
    "stairs",
    "fire",
    "wind",
    "waves",
    "train",
)
DURING_PUNCTUATED_EVENTS = tuple(
    name for name in EVENTS[1:] if name not in DURING_CONTINUOUS_EVENTS
)
MOVEMENTS = {
    "near": "Yakından konuş", "far": "Uzaktan seslen",
    "still": "Yerinde kal", "approach": "Yaklaş", "away": "Uzaklaş",
    "to_door": "Kapıya yürü", "face_door": "Kapıya dön", "turn": "Karşındakine dön",
    "to_window": "Pencereye yürü", "turn_away": "Arkanı dön", "bend": "Aşağı eğil",
    "behind_door": "Kapının ardından konuş",
    "next_room": "Yan odadan seslen", "enter_room": "Koridordan içeri gir",
    "leave_room": "Odadan koridora çık",
    "left": "Sola yürü", "right": "Sağa yürü",
    "lean_in": "Öne eğilip doğrul", "pass_by": "Önünden geç",
}
CUE_SLOTS = ("before", "during", "after", "movement")


def valid_cue(slot, value):
    return isinstance(value, str) and value in (MOVEMENTS if slot == "movement" else EVENTS)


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


def validate_production_settings(data):
    if not isinstance(data, dict) or type(data.get("complete", True)) is not bool:
        raise ValueError("Yapım ayarlarında complete bir mantıksal değer olmalı.")
    if data.get("theme", "dram") not in THEMES:
        raise ValueError("Geçersiz müzik teması.")
    if "announcement_prelude" in data:
        from radio_announcer import checked_line
        checked_line(data["announcement_prelude"])
    episodes = data.get("episodes")
    if episodes is not None:
        if not isinstance(episodes, dict):
            raise ValueError("Yapım ayarlarında episodes bir sözlük olmalı.")
        for ep_cfg in episodes.values():
            if not isinstance(ep_cfg, dict):
                raise ValueError("Bölüm yapım notları geçersiz.")
            events = ep_cfg.get("events", [])
            if not isinstance(events, list):
                raise ValueError("Yapım efekt listesi geçersiz.")
            for cue in events:
                if (
                    not isinstance(cue, dict)
                    or type(cue.get("scene")) is not int
                    or cue["scene"] < 1
                    or type(cue.get("line")) is not int
                    or cue["line"] < 1
                    or ("text" in cue and not isinstance(cue["text"], str))
                ):
                    raise ValueError("Yapım efekt satırı geçersiz.")
                slots = [slot for slot in CUE_SLOTS if slot in cue]
                if not slots or any(not valid_cue(slot, cue[slot]) for slot in slots):
                    raise ValueError("Geçersiz yapım efekti.")
    return data


def settings(source):
    source = source if hasattr(source, "with_suffix") else None
    if source is None:
        raise ValueError("Geçersiz yapım kaynağı.")
    path = source if source.name.endswith(".yapim.json") else source.with_suffix(".yapim.json")
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    return validate_production_settings(data)


def apply_production_cues(script, config, episode=None):
    """Apply optional before/during/after overrides from a *.yapim.json dictionary."""
    if not config:
        return script
    validate_production_settings(config)
    if "adaptation" in config and script.get("adaptation") != config["adaptation"]:
        raise ValueError("Yapım notları bu kayda ait değil.")
    if "theme" in config:
        script["theme"] = config["theme"]
    ep_num = episode if episode is not None else (script.get("episode") or {}).get("number", 1)
    notes = (config.get("episodes") or {}).get(str(ep_num), {})
    scenes = script.get("scenes") or []
    for cue in notes.get("events", []):
        sc_idx, ln_idx = cue["scene"] - 1, cue["line"] - 1
        if not (0 <= sc_idx < len(scenes)) or not (0 <= ln_idx < len(scenes[sc_idx].get("lines", ()))):
            raise ValueError("Hareket işareti sahne veya replik aralığı dışında.")
        line = scenes[sc_idx]["lines"][ln_idx]
        if "text" in cue and line.get("text") != cue["text"]:
            raise ValueError("Hareket işareti eşleşmiyor.")
        for slot in CUE_SLOTS:
            if slot in cue:
                line[slot] = cue[slot]
    return script


def continuity(script, number):
    """A concise story ledger for the next episode, without audio or credentials."""
    lines = [line for scene in script["scenes"] for line in scene["lines"]]
    return {
        "episode": number,
        "title": script["title"][:120],
        "ending": [f"{x['character']}: {x['text']}"[:240] for x in lines[-2:]],
        "notes": str(script.get("continuity") or "")[:460],
    }


def active_rapport(records, trust):
    """Keep past closeness out of writing prompts until this speaker is at ease again."""
    paused = {(t["speaker"], t["listener"]) for t in trust if isinstance(t, dict)
              and isinstance(t.get("speaker"), str) and isinstance(t.get("listener"), str)}
    return [r for r in records if isinstance(r, dict) and isinstance(r.get("speaker"), str)
            and isinstance(r.get("listener"), str) and (r["speaker"], r["listener"]) not in paused]


def story_guide(roster, number):
    previous = (roster or {}).get("previous", {})
    if previous.get("episode") != number - 1:
        return ""
    if isinstance(previous.get("rapport"), list) and isinstance(previous.get("trust"), list):
        previous = dict(previous, rapport=active_rapport(previous["rapport"], previous["trust"]))
    return (
        "\nÖnceki oyunun sonu ve açık ipuçları aşağıda. Yeni olayı yalnız kaynaktan al. "
        "Aynı konuşmayı tekrar oynama. Kimin neyi bildiğini ve olay sırasını koru.\n"
        + json.dumps(previous, ensure_ascii=False)
    )
