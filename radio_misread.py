"""Link a mistaken reading to its correction in the same audible conversation."""
import re
from typing import NamedTuple

import radio_reaction
from radio_reaction import plain

STYLE = "tone-repair-v1"
TAG = "misread"
GUIDE = """Kaynakta tonu yanlış anlayan kişi önce yanılgısıyla cevap versin. Gerçeği duyunca
ilk yanıtına reply_intent=misread koy. Fark ettiğini sözle açıklamadan sesi yumuşasın.
Kısa direction kullan. Özür veya barışma uydurma."""


class Reading(NamedTuple):
    label: str
    first: str
    mistaken: str
    disclosure: str
    reply: str
    rest_ms: int


READINGS = {
    "hurt_anger": Reading(
        "Kırgınlığı öfke sandı", "Kırgınlığını tut. Son sözün biraz sert kaçsın.",
        "Sana kızdığını san.", "Sertliği bırak. Asıl incindiğin yerde yavaşla.",
        "Kırıldığını şimdi duy. İlk hecede duraksayıp sertliği bırak.", 670),
    "fear_anger": Reading(
        "Korkuyu öfke sandı", "Korkunu saklarken ilk vurgun sertleşsin.",
        "Sana kızdığını san.", "Korkunun sesine geçmesine izin ver.",
        "Korktuğunu yeni anla. İlk sözde çözül, sonunda güven ver.", 555),
    "worry_blame": Reading(
        "Kaygıyı suçlama sandı", "Kaygın sorar gibi keskin bir tını versin.",
        "Seni suçladığını san.", "Onu incitmeden asıl kaygını aç.",
        "Kaygısını duy. Kendini açıklama telaşın söz içinde dinsin.", 505),
    "fear_distance": Reading(
        "Çekinmeyi ilgisizlik sandı", "Kaygını kısa, mesafeli bir söyleyişle ört.",
        "Senden uzaklaştığını san.", "Mesafeyi korurken korkun duyulsun.",
        "Çekindiğini fark et. İlk vurguyu gevşet, ona alan bırak.", 620),
}
_GUARD = {
    "çekinir": "İlk söze çekinerek gir.",
    "yatıştırır": "Onu yatıştırmaya çalış.",
    "kendini savunur": "İlk vurguyla kendini savun.",
}
_ANGER = re.compile(r"\b(?:(?:niye|neden|neye|ne diye) (?:bana )?(?:bu kadar )?"
                    r"(?:kiziyorsun(?:uz)?|(?:kizdin|kizginsin|ofkelisin|ofkelendin)(?:iz)?)|"
                    r"(?:kizdin(?:iz)? mi|kizgin misin(?:iz)?|kizma(?:yin)?|bagirma(?:yin)?))\b")
_DEFENCE = re.compile(r"\b(?:elimden geleni yaptim|baska ne yapabilirdim|ne yapaydim|ne yapmami bekliyordun|"
                      r"ben ne yaptim|mecburdum|baska carem yoktu)\b")
_BLAME = re.compile(r"\b(?:sucluyorsun(?:uz)?|benim sucum (?:ne|degil)|beni suclama(?:yin)?)\b")
_DISTANCE = re.compile(r"\b(?:soguksun|uzaksin|umursamiyorsun|vazgectin|umrunda degil)\b")
_NO_ANGER = re.compile(r"\b(?:kizmadim|kizmiyorum|kizgin degilim|ofkeli degilim|ofkelenmedim)\b")
_HURT = re.compile(r"\b(?:kirildim|kirginim|incindim|uzuldum|zoruma gitti|canim yandi)\b")
_FEAR = re.compile(r"\b(?:korktum|korkuyorum|endiselendim|endiseliyim|merak ettim|"
                   r"kaygilandim|cekiniyorum|cekindim|bir sey oldu sandim)\b")
_REALISE = re.compile(r"\b(?:(?:seni |sizi )?yanlis (?:anladim|anlamisim)|"
                      r"(?:kizdin|kizgin|kizdigini|kizdiniz|ofkeli|vazgectin|sucluyorsun) "
                      r"(?:sandim|sanmistim)|(?:kirildigini|korktugunu|uzuldugunu) "
                      r"(?:anlamadim|bilmiyordum|fark etmedim)|keske (?:seni )?arasaydim)\b")
_DENIAL = re.compile(r"\b(?:inanmiyorum|yalan|numara|degilsin|hic de|hala (?:bana )?kizginsin|"
                     r"yanlis anlamadim|yanlis anladigimi|sanma|umurumda degil|bana ne|"
                     r"yalanci|ama|fakat|inanmam|git buradan|hala oyle dusunuyorum|sus|umursamiyorum)\b")


def _kind(mistake, correction, reply, tagged):
    """The author may identify a subtle realisation, never invent the earlier mistake."""
    if not reply or _DENIAL.search(reply) or not (tagged or _REALISE.search(reply)):
        return
    if re.search(r"\b(?:kizginim|kizdim|ofkeliyim|sucluyorum|saka yaptim|diye sordu|sanma|"
                 r"denmez|diyemem|demedim|sadece sana degil)\b", correction):
        return
    scared = _FEAR.search(correction)
    hurt = _HURT.search(correction)
    if hurt and scared:
        return
    # A defensive answer alone cannot identify the perceived emotion. Require
    # both the writer's signal and an explicit correction by the other speaker.
    defensive = tagged and _DEFENCE.search(mistake)
    if ((_ANGER.search(mistake) or defensive) and _NO_ANGER.search(correction)
            or _ANGER.search(mistake) and correction.startswith("hayir ")):
        if hurt:
            return "hurt_anger"
        if scared:
            return "fear_anger"
    if scared and (_BLAME.search(mistake) or defensive) and re.search(
            r"\b(?:suclamiyorum|suclamadim|sucun yok)\b", correction):
        return "worry_blame"
    if scared and _DISTANCE.search(mistake) and re.search(
            r"\b(?:vazgecmedim|umursuyorum|umurumda|soguk degilim|uzaklasmadim)\b", correction):
        return "fear_distance"


class Exchange(NamedTuple):
    start: int
    end: int
    kind: str
    guard: str

    def cues(self):
        reading = READINGS[self.kind]
        cues = {self.start: reading.first,
                self.start+1: reading.mistaken + " " + _GUARD.get(self.guard, "Hafifçe geril, sesini yükseltme."),
                self.end-1: reading.disclosure, self.end: reading.reply}
        if self.end == self.start+5:
            cues[self.end-2] = "Hâlâ ilk izlenimindesin. Gerilimi büyütme."
        return cues

    def stamp(self, lines):
        return {"kind": self.kind, "span": self.end-self.start+1, "actor": lines[self.end]["speaker"],
                "partner": lines[self.start]["speaker"], "guard": self.guard}


def choices(script, scene, lines, members, pairs=()):
    """A-B-A-B, optionally with one intervening exchange by the same two people."""
    if script.get("tone_repair_style") != STYLE or scene.get("space") in ("telephone", "none"):
        return []
    import radio_address
    import radio_habits
    import radio_subtext_pairs
    import radio_turns

    cast = script.get("cast") or {}
    locked = script.get("tone_repairs_locked")
    busy = {index for start in pairs for index in (start, start+1)}
    result = []
    for end in range(3, len(lines)):
        last = lines[end]
        if locked and not last.get("tone_repair"):
            continue
        tag = last.get("reply_intent")
        if tag not in (None, TAG):
            continue
        reply, correction = plain(last["text"]), plain(lines[end-1]["text"])
        for start in (end-3, end-5):
            if start < 0 or not busy.isdisjoint(range(start, end+1)):
                continue
            segment = lines[start:end+1]
            kind = _kind(plain(segment[1]["text"]), correction, reply, tag == TAG)
            if not kind:
                continue
            if len(segment) == 6 and any(_REALISE.search(plain(t["text"])) or _NO_ANGER.search(plain(t["text"]))
                                         for t in segment[2:4]):
                continue
            a, b = segment[0]["speaker"], last["speaker"]
            if a == b or not {a, b} <= members or not all(cast.get(slot) for slot in (a, b)):
                continue
            if any(t["speaker"] != (a, b)[i % 2] or not radio_subtext_pairs.available(t, script)
                   or radio_address.listener(t, cast, members) != (b, a)[i % 2] for i, t in enumerate(segment)):
                continue
            if (any(radio_turns.protected(x, y) for x, y in zip(segment, segment[1:]))
                    or radio_habits.in_disguise(script, *segment)
                    or any(t.get("reply_intent") for t in segment[:-1])):
                continue
            guard = radio_habits.clean(cast[b].get("speech")).get("conflict")
            item = Exchange(start, end, kind, guard or "")
            if not locked or last["tone_repair"] == item.stamp(lines):
                busy.update(range(start, end+1))
                result.append(item)
            break
    return result


def direct(lines, exchanges):
    """Do not play the discovery if a more specific note displaced the misunderstanding."""
    for item in exchanges:
        staged = {}
        for i, cue in item.cues().items():
            turn = lines[i]
            staged[i] = turn.pop("_pair_option", None)
            # A mistaken question can also match the generic "ask for a detail".
            # Exchange just that final note, keeping the local instruction and diction.
            if turn.get("_reply_shape") == "detail":
                old = " " + radio_reaction.READINGS["detail"].cue
                new = turn["direction"].removesuffix(old) + " " + cue
                if turn["direction"].endswith(old) and len(new) <= 250:
                    staged[i] = new
        if not all(staged.values()) or any(t.get("word_focus") or t.get("_interrupted")
                                          for t in lines[item.start:item.end+1]):
            continue
        for i, direction in staged.items():
            lines[i].pop("_reply_shape", None)
            lines[i].update(direction=direction, _expressive=True)
        lines[item.end]["_tone_repair"] = item.stamp(lines)


def freeze(script, scenes):
    if script.get("tone_repair_style") != STYLE:
        return
    for scene, takes in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in takes["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("tone_repair", None)
            if turn.get("_tone_repair"):
                line["tone_repair"] = dict(turn["_tone_repair"])
    script["tone_repairs_locked"] = True


def mark(script, rows):
    """The studio can audition a recorded decision, not manufacture one during a remix."""
    if script.get("tone_repair_style") != STYLE or not script.get("tone_repairs_locked"):
        return
    import radio_context

    offset = 0
    for scene in script["scenes"]:
        frames = radio_context.frames({"scenes": [scene]})
        lines = [dict(t, action_frame=f) for t, f in zip(scene["lines"], frames, strict=True)]
        members = {t["speaker"] for t in lines if t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
        for item in choices(script, scene, lines, members):
            group = rows[offset+item.start:offset+item.end+1]
            if any(row.get("mode") != "scene" or row.get("_overlap") or row.get("action_frame") == "reported"
                   or row.get("reply_alignment") == "uncertain" for row in group):
                continue
            group[-1]["tone_repair"] = {"kind": item.kind, "origin": group[0]["line"],
                                        "mistake": group[1]["line"], "from_line": group[-2]["line"]}
        offset += len(lines)
