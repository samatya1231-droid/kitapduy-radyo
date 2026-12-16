"""Surface evidence in normalized Turkish text. Room acoustics are handled separately."""
import re

STONE = r"(?:tas|mermer|beton|granit|seramik)"
WOOD = r"(?:tahta|ahsap|parke)"
SOFT = r"(?:hali|kilim)"
MATERIAL = rf"(?:{STONE}|{WOOD}|{SOFT})"
LANDING = (rf"(?:(?:{MATERIAL} )?(?:yere|kaldirima|zemine|dosemeye|basamaklara)|"
           r"(?:kaldirim |arnavut kaldiriminin )?taslarina|taslara|tasa|mermere|betona|asfalta|tahtaya|parkeye|haliya|kilime|"
           r"(?:halinin|kilimin|taslarin|kaldirimin|parkenin|tahtanin) (?:uzerine|ustune))")
WALK = (rf"(?:(?:{MATERIAL} )?(?:kaldirimda|zeminde|dosemede|basamaklarda)|"
        r"halida|kilimde|parkede|mermerde|asfaltta|"
        r"(?:halinin|kilimin|kaldirimin|parkenin) (?:uzerinde|ustunde))")
STAIRS = rf"(?:(?:{MATERIAL}|hali kapli|kilim kapli) )?(?:merdiven(?:i|leri|lerden|den)?|basamaklar(?:i|dan)?|basamagi)"
STEPS = {"stone": "stone", "wood": "board", "carpet": "carpet"}
ROOMS = {"wood_room": "wood", "stone_corridor": "stone"}

# Only a location, not a passing reference such as "bir taş gördüm".
LOCATION = re.compile(rf"\b(?:{WALK}|{MATERIAL} (?:koridorda|koridordan|merdivende|merdivenlerde|"
                      r"merdivenlerden|merdiveni|merdivenleri)|kaldirima ciktim|"
                      r"(?:zemin|yerler) (?:tasti|mermerdi|ahsapti|tahtaydi|parkeydi|hali kapliydi))\b")
BREAK = re.compile(r"\b(?:diyelim|sanki|keske|eger|belki|hayal|olsaydi|degil\w*|yoktu|"
                   r"gird\w*|cikt\w*|indik|gecti\w*|dondu\w*|olmay\w*|iceri|disari)\b")


def material(phrase):
    # Require a full target or a bounded location phrase supplied by the caller.
    if re.search(r"\b(?:hali|kilim)", phrase):
        return "carpet"
    if re.search(r"\b(?:tahta|ahsap|parke)", phrase):
        return "wood"
    if re.search(r"\b(?:tas|mermer|beton|granit|seramik|kaldirim|asfalt)", phrase):
        return "stone"
    return None


def recent(plain, is_visible=None):
    """One adjacent location may carry over unless the speaker moves or speculates."""
    if not plain:
        return None
    matches = list(LOCATION.finditer(plain))
    if not matches:
        return None
    last = matches[-1]
    if is_visible and not is_visible(*last.span()):
        return None
    if BREAK.search(plain[:last.start()]) or BREAK.search(plain[last.end():]):
        return None
    return material(last[0])


def resolve(target, prefix="", previous=None, space=None):
    direct = material(target)
    if direct:
        return direct
    inherited = recent(prefix) or (previous if not BREAK.search(prefix) else None)
    return inherited or ROOMS.get(space)


def step_cue(phrase, fallback, space=None, previous=None):
    # For model suggestions the quote might cover a full sentence. Restrict
    # the correction to an actual walking surface or staircase.
    match = re.search(rf"\b(?:{WALK}|{STAIRS})\b", phrase)
    if not match:
        return fallback
    floor = resolve(match[0], previous=previous, space=space)
    if floor == "stone" and ("kaldirim" in match[0] or "asfalt" in match[0]):
        return "pavement"
    return STEPS.get(floor, fallback)
