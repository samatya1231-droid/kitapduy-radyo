"""Book identity, scene colour and low-priority direction for ordinary dialogue."""

import re
from typing import NamedTuple

from radio_profiles import GENRES
from radio_reaction import plain

STYLE = "scene-tone-v1"
MOTIF_STYLE = "role-motif-v1"
STORY_STYLE = "story-score-v1"
TRANSITION_STYLE = "scene-change-v1"
BOOK_GUIDE = (
    "\nKitabın genel türüne göre theme seç. Her sahnenin o andaki havasını ayrı değerlendir. "
    "Kişiler arasındaki değişime ve eyleme bak. "
    "Bir polisiye içinde dostlar şakalaşabilir, ardından tehlike hissedebilir. "
    "Kişilerin ses kimliği, yaşı ve konuşma alışkanlıkları aynı kalsın. "
    "Sırf türü göstermek için olay, espri, efekt, şive veya replik uydurma. "
)
SCENE_GUIDE = (
    "\nSahnede scene_tone için o anda baskın olan türü seç. "
    "Seçenekler " + ", ".join(GENRES) + ". Ayrı bir hava yoksa null bırak. "
    "Komik anda espriyi önceden ele verme. Korkuda gerilimi fısıldamadan, "
    "romantik anda yakınlığı doğal konuşarak ver. Fantastik ve bilimkurgu sahnelerinde "
    "kişileri kendi dünyalarında gündelik konuştur. Sessizlik gerekiyorsa music_mode=none seç. "
    "Aynı eserin teması sahneler arasında korunur. Gerçek bir duygu değişiminde scene_tone seç. "
    "Bir sırrı önceden müzikle ele verme. Tür adını ve müzik talimatını oyuncuya okutma."
)


class Direction(NamedTuple):
    label: str
    statement: str
    question: str
    pause_ms: int
    mode: str


DIRECTIONS = {
    "polisiye": Direction("Polisiye", "Tek bir ayrıntının üstünde dur.",
                          "Sakince sor, yanıtı tart.", 20, "drone"),
    "dram": Direction("Dram", "Düşüncenin ağırlığını son söze bırak.",
                      "Soruyu kişiye yönelt, cevap için yer bırak.", 35, "theme"),
    "macera": Direction("Macera", "Hareketi sürdür, her heceyi net söyle.",
                        "Canlı sor, son sözü net bitir.", -35, "pulse"),
    "gerilim": Direction("Gerilim", "Sözünü ölç, gerilimi içinde tut.",
                         "Cevabı beklerken tetikte kal.", 65, "tension"),
    "tarih": Direction("Tarihî", "Hitabı tane tane, doğal söyle.",
                       "Hitabı koru, ölçülü sor.", 25, "theme"),
    "romantik": Direction("Romantik", "Sıcak konuş, son vurguyu yumuşat.",
                          "İçten sor, cevabı sabırla bekle.", 65, "theme"),
    "korku": Direction("Korku", "Tetikte kal. Normal sesle kısa ve net konuş.",
                       "Dikkat kesil. Normal sesle temkinli sor.", 115, "drone"),
    "fantastik": Direction("Fantastik", "Gördüğün ayrıntıyı canlı, yalın anlat.",
                           "Merakla sor, hayretini ölçülü tut.", 40, "theme"),
    "komedi": Direction("Komedi", "Ciddi kal. Son vurguyu hafif bırak.",
                        "Soruyu ciddiyetle, çevikçe sor.", -50, "theme"),
    "bilimkurgu": Direction("Bilim kurgu", "Terimleri gündelik bir dille, net söyle.",
                            "Merakla sor, terimleri açık söyle.", 15, "pulse"),
}

# Intensity and explicit timing always come from the individual performance.
_OVERRIDE = re.compile(
    r"\b(?:bekle|hemen|durak\w*|acele\w*|hiz\w*|yavas\w*|duygusuz|tekduze|"
    r"tonunu degistirme|duz oku|tek nefeste|tereddut\w*|soluk\w*|nefes\w*|"
    r"sesini|bagir\w*|fisil\w*|artik sus|sert\w*|yumusak\w*|agla\w*|"
    r"vurgula\w*|taklit\w*|alay\w*|saka\w*|es ver|es birak|sozunu kes)\b")


def tone(script, scene):
    if script.get("genre_style") != STYLE:
        return None
    local = scene.get("scene_tone")
    if local in GENRES:
        return local
    book = script.get("theme")
    return book if book in GENRES else None


def ordinary(line, beat, direction):
    return (not beat and not line.get("emotion") and not line.get("undertone")
            and not line.get("perception") and not line.get("insight") and not line.get("trust")
            and line.get("speaker") != "N" and line.get("perspective", "scene") == "scene"
            and line.get("action_frame") != "reported" and line.get("space") != "telephone"
            and not line["text"].strip().endswith(("!", "…", "...", "—", "–"))
            and not _OVERRIDE.search(plain(direction)))


def cue(tone, line, beat, local):
    style = DIRECTIONS.get(tone)
    if not style or not ordinary(line, beat, local):
        return None
    return style.question if line["text"].rstrip().endswith("?") else style.statement


def mark(script, rows, theme, *, automatic):
    """Keep the scene's playable intention even if the operator overrides the score."""
    if script.get("genre_style") != STYLE:
        return
    for row in rows:
        scene = script["scenes"][row["scene"]-1]
        local = tone(script, scene)
        if local:
            row["scene_tone"] = local
            row["score_theme"] = local if automatic and theme != "kapali" else theme
