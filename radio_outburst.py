"""Play the listener's first answer to a raised or deliberately restrained voice."""

import re
from typing import NamedTuple

import radio_emotion
import radio_habits
from radio_reaction import plain

STYLE = "outburst-v1"


class Reply(NamedTuple):
    impulse: str
    label: str
    cue: str
    offset_ms: int


# Only the intention changes. Keep the listener's own voice, words and
# existing conflict role for later turns. Offsets adjust one measured gap.
REPLIES = {
    "startled": Reply("flinch", "Yükselen ses → irkilme",
                      "Sesi yükselince bir an irkil. İlk sözü eksiltmeden söyle, sonra toparlan.", 85),
    "quiet": Reply("flinch", "Yükselen ses → geri çekilme",
                   "Sesi yükselince bir an dur. Fısıldamadan daha alçak ve net cevap ver.", 40),
    "steady": Reply("flinch", "Yükselen ses → soğukkanlılık",
                    "Sesi yükselse de soluğunu bozma. İlk sözü ölçülü söyle, sonra açıl.", -85),
    "firm": Reply("defend", "Yükselen ses → sert itiraz",
                  "Son sözünü bekle. İlk vurgun sert olsun, bağırmadan kendini savun.", -35),
    "deescalate": Reply("soothe", "Yükselen ses → yatıştırma",
                        "Sesin sakin kalsın. Bir an bekle, güven vererek karşılık ver.", 85),
    "cautious": Reply("flinch", "Dizginlenen öfke → temkin",
                      "Gerilimi sez. İlk sözü tartarak söyle, geri kalanını netleştir.", -55),
    "measured": Reply("defend", "Dizginlenen öfke → ölçülü itiraz",
                      "Öfkesini tuttuğunu sez. Kısa bir an düşün, sonra sakin ve kesin itiraz et.", 115),
    "reassure": Reply("soothe", "Dizginlenen öfke → güven verme",
                      "Gerilimi duy. İlk sözden itibaren sıcak ve güven veren bir sesle cevap ver.", -40),
}

# Match a local instruction to the first actor, never a word in the
# dialogue, the actor's permanent voice profile or an exclamation mark.
_RAISED = re.compile(r"(?:(?:birden|ofkeyle|kizginlikla|ofkelenip|ona) )?"
                     r"(?:sesini (?:birden |biraz )?yukselt|bagir|haykir|"
                     r"(?:bagirarak|yuksek sesle) (?:sor|soyle|cikis|konus))")
_RESTRAINED = re.compile(r"(?:ofkeni (?:dizginle|kontrol et|tut)|"
                         r"(?:sesini yukseltmeden|ofkeni tutarak) (?:sor|soyle|cikis|konus))")
_VETO = re.compile(r"\b(?:alay\w*|saka\w*|taklit\w*|rol yap\w*|gizle\w*|belli etme\w*|"
                   r"fisild\w*|sanki|gibi|degil\w*|bagirma|haykirma|sesini yukseltme|"
                   r"irkilme\w*|urkme\w*|tepkisiz\w*|tereddutsuz|durmadan)\b")


def mode(script, before):
    """A deliberate contrast requires a single, unambiguous acting instruction."""
    direction = radio_emotion._parts(before, script)[1]
    if _VETO.search(plain(direction)):
        return None
    clauses = [plain(p) for p in re.split(r"[.!?;]", direction)]
    loud = any(_RAISED.fullmatch(p) for p in clauses)
    restrained = any(_RESTRAINED.fullmatch(p) for p in clauses)
    if loud != restrained:
        return "raised" if loud else "restrained"


def reading(script, before, line, kind, *, space=None):
    """Refine only a direct reaction already approved by the exchange planner."""
    if (script.get("outburst_style") != STYLE or kind not in radio_habits.CONFLICT.values()
            or not before or space == "telephone" or line.get("pause_ms", 0) < 0
            or any(t.get("space") == "telephone" or t.get("projection") or t.get("physical_beat")
                   or t.get("sound_reply") or t.get("sound_beat") for t in (before, line))
            or any(line.get(k) for k in ("listening", "subtext", "undertone", "emotion_arc", "knowledge",
                                         "perception", "pace_turn", "turn_return", "trust_change", "physical_state"))
            or radio_habits.in_disguise(script, before, line)):
        return None
    cue = plain(radio_emotion._parts(line, script)[1])
    if _VETO.search(cue) or re.search(r"\b(?:irkil\w*|cekinerek|urker\w*|sinerek|sert\w*|yumusak\w*)\b", cue):
        return None
    level = mode(script, before)
    if level == "restrained":
        return {"flinch": "cautious", "defend": "measured", "soothe": "reassure"}[kind]
    if level == "raised":
        if kind == "flinch":
            actor = (script.get("cast") or {}).get(line["speaker"]) or {}
            trait = radio_habits.surprise(actor)
            if line.get("emotion") in ("fear", "worry", "doubt") and trait == "soğukkanlı":
                return None
            return {"kolay irkilir": "startled", "soğukkanlı": "steady"}.get(trait, "quiet")
        return "firm" if kind == "defend" else "deescalate"


def freeze(script, scenes):
    """Persist only instructions that actually fitted the actor's delivery."""
    if script.get("outburst_style") != STYLE:
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("outburst_reply", None)
            if key := turn.get("_outburst_reply"):
                line["outburst_reply"] = key


def mark(script, rows, lines):
    if script.get("outburst_style") != STYLE:
        return
    for i, (row, line) in enumerate(zip(rows, lines, strict=True)):
        key = line.get("outburst_reply")
        if (i and isinstance(key, str) and key in REPLIES and rows[i-1]["scene"] == row["scene"]
                and rows[i-1]["mode"] == row["mode"] == "scene" and rows[i-1]["name"] != row["name"]):
            row["outburst_reply"] = key
