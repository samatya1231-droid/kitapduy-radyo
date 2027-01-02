"""Resolve physical contradictions on the studio timeline, never on the source script."""
import re

from radio_actions import visible, words
from radio_score import SR

OPEN = {"door_open", "door_creak_open", "open", "swing", "creak_open"}
CLOSE = {"door_close", "shut", "slam", "creak_close"}
HINGES = OPEN | CLOSE
_NAMED = re.compile(r"\b(sokak|dis|ic|giris|arka|on|bahce|mutfak|salon|oda|yatak odasi|calisma odasi|"
                    r"banyo|apartman|balkon|koridor|garaj|ikinci|birinci|sag(?:daki)?|sol(?:daki)?) kapi\w*")
_OTHER = re.compile(r"\b(?:baska bir|diger|obur|yeni bir|siradaki) kapi\w*")
_CUT = re.compile(r"^(?:ertesi (?:gun|sabah|aksam|gece)|yillar sonra|(?:bir|iki|uc|birkac|\d+) "
                  r"(?:saat|gun|hafta|ay|yil) sonra)\b")
_CROSS = re.compile(r"^(.+?) (?:sessizce |hemen |yeniden )?"
                    r"(?:(?P<out>odadan (?:disari |koridora )?cikti|koridora cikti)|"
                    r"(?:odaya|iceri) (?:geri )?(?:girdi|dondu)|kapidan iceri girdi)$")


def note(row, kind, **values):
    row.setdefault("stage_notes", []).append(dict(kind=kind, **values))


def present(row):
    return (row.get("action_frame") != "reported" and not row.get("_overlap")
            and row["mode"] in ("scene", "narration") and row.get("space") != "telephone")


def time_cut(row, line):
    return (row["mode"] == "narration" and present(row)
            and _CUT.search(words(line.get("text", ""))) and "?" not in line.get("text", ""))


def narrated_move(row, line, cast):
    """Only an unambiguous, completed action by a named member of this cast."""
    if row["mode"] != "narration" or not present(row):
        return None
    text = line.get("text", "")
    if any(c in text for c in '«»“”"'):
        return None
    simple = words(text)
    action = _CROSS.fullmatch(simple)
    if not action or not visible(text, 0, len(simple)):
        return None
    names = [actor for actor in cast if words(actor) == action[1]]
    if len(names) == 1:
        return names[0], bool(action["out"])


class Doors:
    """A first close is legitimate. Only suppress repeats after an observed transition."""
    def __init__(self):
        self.known = {}
        self.current = ""

    def _select(self, line):
        text = words(line.get("text", "")) + " " + words(line.get("direction", ""))
        names = set(_NAMED.findall(text))
        if len(names) > 1 or _OTHER.search(text):
            # No reliable way to assign the individual effects to these doors.
            self.known.clear()
            self.current = ""
            return False
        if names:
            self.current = names.pop()
        return True

    def apply(self, row, line):
        """Resolve before, spoken-time and after sounds in that order, including foley."""
        prior = self.known.get(self.current, (None, None))[0]
        if not present(row):
            return prior, None
        details = row.get("_details", ())
        pending = row.get("_interaction", {})
        if not (pending.get("door") or any(row.get(k) in HINGES for k in ("before", "during", "after"))
                or any(d[0] in HINGES for d in details)):
            return prior, None
        if not self._select(line):
            pending.pop("door", None)
            return None, None
        key = self.current
        row["_door_id"] = key

        def keep(slot, cue):
            if cue not in HINGES:
                return True
            opened = cue in OPEN
            state, source = self.known.get(key, (None, None))
            if state == opened and slot not in row.get("_directed_cues", ()):
                note(row, "already_open" if opened else "already_closed", slot=slot,
                     cue=cue, previous=source)
                return False
            self.known[key] = (opened, row["line"])
            return True

        if not keep("before", row.get("before")):
            row["before"] = "none"
        at_start = self.known.get(key, (None, None))[0]
        hinge = None
        if row.get("during") in HINGES and ("end_frame" not in row
                                            or row["end_frame"]-row["start_frame"] >= round(.12*SR)):
            if not keep("during", row["during"]):
                row["during"] = "none"
        if details:
            kept = []
            for detail in sorted(details, key=lambda d: d[1]):
                if not keep("detail", detail[0]):
                    continue
                kept.append(detail)
                if detail[0] in HINGES:
                    hinge = (detail[0] in OPEN, max(0, int(detail[1]-row["start_frame"])))
            row["_details"] = kept
        if not keep("after", row.get("after")):
            row["after"] = "none"
        if pending.get("door") and not keep("arrival", pending["door"]):
            pending.pop("door")
        return at_start, hinge
