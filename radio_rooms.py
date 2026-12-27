"""Follow completed indoor moves in live narration, without moving a listener on a guess."""

import re

import radio_context
from radio_actions import visible, words
from radio_continuity import present


_PLACES = {
    "odaya": "oda", "salona": "salon", "mutfaga": "mutfak", "koridora": "koridor",
    "hole": "hol", "kutuphaneye": "kütüphane", "kabine": "kabin", "calisma odasina": "çalışma odası",
    "yatak odasina": "yatak odası", "yemek odasina": "yemek odası", "yan odaya": "yan oda",
    "iceri": "içeri", "disari": "dışarı",
}
_MOVE = re.compile(
    r"(?:(?P<who>.+?) )??(?:(?:birlikte|sessizce|hemen|ardindan|sonra|yeniden|geri|"
    r"kapidan|odadan|koridordan|dar|bos|genis|buyuk|kucuk|karanlik|aydinlik|bir) )*"
    r"(?P<dest>" + "|".join(_PLACES) + r") (?:geri |yeniden )?"
    r"(?P<verb>girdi|dondu|gecti|cikti)(?P<ending>m|k|lar|ler)?")
_MEMORY = re.compile(r"\b(?:dun|evvelsi gun|daha once|eskiden|hatirla\w*|ruya\w*|sanirim|rivayete gore|"
                     r"anlattigina gore|anlatiyordu|hayal\w*|belki|ifadesinde|yillar once)\b")
_GENERIC = {"oda", "içeri"}


def _space(place):
    if place in ("koridor", "hol"):
        return "stone_corridor"
    if place == "kabin":
        return "small_cabin"
    if place not in ("içeri", "dışarı", "yan oda", None):
        return "wood_room"


def _subjects(subject, ending, narrator, cast, aliases):
    """First-person plural is unambiguous only with one known companion."""
    def lookup(name):
        matches = [actor for actor in cast if name in aliases.get(actor, {words(actor)})]
        return matches[0] if len(matches) == 1 else None

    if ending == "m":
        return [narrator] if narrator in cast and subject in ("", "ben") else []
    if ending == "k":
        if narrator not in cast:
            return []
        if subject in ("", "biz", "ikimiz", "ikimiz de", "hepimiz"):
            return list(cast) if len(cast) == 2 else []
        companion = re.fullmatch(r"(.+?)(?: ile| ?y?l[ae])", subject)
        other = lookup(companion[1]) if companion else None
        return [narrator, other] if other and other != narrator else []
    if subject in ("ikisi", "ikisi de") and len(cast) == 2:
        return list(cast)
    pair = re.fullmatch(r"(.+?) (?:ve|ile) (.+)", subject)
    if pair:
        a, b = lookup(pair[1]), lookup(pair[2])
        return [a, b] if a and b and a != b else []
    actor = lookup(subject)
    return [actor] if actor and not ending else []


def moves(row, line, cast, aliases):
    if row["mode"] != "narration" or not present(row) or line.get("action_frame") == "reported":
        return
    text = line.get("text", "")
    plain = words(text)
    if (any(c in text for c in '«»“”"') or _MEMORY.search(plain)
            or radio_context.INDIRECT.search(plain)):
        return
    narrator = row["name"] if line.get("speaker") != "N" else None
    for sentence in re.findall(r"[^.!?;…]+[.!?;…]*", text):
        phrase = words(sentence)
        if radio_context.REPORT.search(phrase) or not visible(sentence, 0, len(phrase)):
            continue
        phrase = re.sub(r"^(?:sonra|ardindan|birlikte|sessizce|hemen) ", "", phrase)
        # A bare exit has no stated destination.
        phrase = re.sub(r"\bodadan cikti(m|k|lar)?$", r"disari cikti\1", phrase)
        action = _MOVE.fullmatch(phrase)
        if not action:
            continue
        who = _subjects(action["who"] or "", action["ending"], narrator, cast, aliases)
        if who:
            yield who, _PLACES[action["dest"]]


class Rooms:
    """Named places supplement the studio's existing inside/outside positions."""
    def __init__(self, cast):
        self.aliases = {r["name"]: {words(n) for n in (r["name"], *(r.get("aliases") or [])) if n}
                        for r in cast.values() if r.get("name")}
        self.here = None
        self.away = {}

    def narrate(self, row, line, cast):
        for people, place in moves(row, line, cast, self.aliases):
            # Follow the pair through a shared doorway. An isolated move to
            # another named room leaves the listening position where it was.
            together = len(people) > 1 and len(people) == len(cast)
            left = (place == "dışarı" or (not together and place not in _GENERIC and place != self.here))
            if not left and place != "içeri" and (together or self.here is None):
                self.here = place
            for name in people:
                if left:
                    self.away[name] = place
                else:
                    self.away.pop(name, None)
                yield name, left

    def locate(self, row, line, actor):
        space = _space(self.here)
        if space and not row.get("_hearing") and not line.get("space"):
            row["space"] = space
        adjacent = _space(self.away.get(actor))
        if adjacent:
            line["_adjoining"] = adjacent

    def record(self, row, actor, outside):
        if actor not in outside:
            self.away.pop(actor, None)
        position = outside.get(actor, "inside")
        place = self.away.get(actor) if actor in outside else self.here
        adjacent = (row.get("motion") or {}).get("adjoining_space")
        acoustic = (_space(place) or adjacent) if actor in outside else row.get("space")
        row["room_position"] = {"position": position, "place": place, "space": acoustic}
