"""Object-specific transitions. A state can veto a cue, never invent an action."""
import re

from radio_wordmarks import words

STYLE = "handling-v1"
SOUNDS = {"insert": "key_insert", "twist": "key_turn", "remove": "key_remove", "envelope": "leaf",
          "unseal": "envelope_open", "extract": "letter_draw", "unfold": "letter_unfold"}
LABELS = {"insert": "Kilide sokma", "twist": "Kilitte çevirme", "remove": "Kilitten çekme",
          "envelope": "Zarfı eline alma",
          "unseal": "Zarfı açma", "extract": "Zarftan çıkarma", "unfold": "Katları açma"}
LOCK = {"insert", "twist", "remove"}
LOCK_CUES = {"lock_click", "lock", "unlock", "bolt", "key_insert", "key_turn", "key_remove"}
VERBS = (r"(?P<insert>sok(?:tum|tu|up|arken|uyorum|uyor)|tak(?:tim|ti|ip|arken|iyorum|iyor))|"
         r"(?P<pull>cek(?:tim|ti|ip|erken|iyorum|iyor))|"
         r"(?P<tear>yirt(?:tim|ti|ip|arken|iyorum|iyor))")
STAGE = {"sok": "soktum", "tak": "taktim", "cek": "cektim", "yirt": "yirttim"}
_KEY = r"anahtar(?:i|imi|ini|lari|larini|larimi)"
_IN = r"(?:kilide|(?:kapinin )?kilidine|anahtar deligine)"
_OUT = r"(?:kilitten|(?:kapinin )?kilidinden|anahtar deliginden)"
_LETTER = r"mektub(?:u|umu|unu)"
_ENV = r"zarf(?:i|imi|ini)"
_FROM = r"(?:zarftan|zarfin icinden)"
_NO = re.compile(r"\b(?:neredeyse|az kalsin|dun|gecen hafta|hayalimde|gibi|sanki|sozde|"
                 r"mecazen|ekran\w*|dijital|sanal|bilgisayar\w*|telefon\w*|demisti|"
                 r"diye|guya|anlatti\w*|anlatmis\w*|hatirla\w*|gordugum|duydum|ifadesinde)\b")
_JOIN = re.compile(r"^(?:(?:ve|sonra|ardindan|hemen|geri|onu|yavasca|tekrar) )+")


def _match(action, part, last, key, letter):
    """The omitted noun must be recoverable from one specific physical gesture."""
    if action == "insert":
        if re.fullmatch(rf"{_KEY} {_IN}|{_IN} {_KEY}", part) or (
                re.fullmatch(_IN, part) and (last == "keys" or key)):
            return "keys", "insert"
    if action == "turn":
        if re.fullmatch(rf"{_KEY}(?: kilitte)?|kilitte {_KEY}", part) or (
                part in ("", "kilitte") and key and last in (None, "keys")):
            return "keys", "twist"
    if action in ("unpack", "pull"):
        if re.fullmatch(rf"{_KEY} {_OUT}|{_OUT} {_KEY}", part) or (
                re.fullmatch(_OUT, part) and key):
            return "keys", "remove"
        if re.fullmatch(rf"{_LETTER} {_FROM}|{_FROM} {_LETTER}", part) or (
                part in ("icinden mektubu", "mektubu", "mektubu icinden", "icinden")
                and letter == "unseal" and last in (None, "letter")):
            return "letter", "extract"
    if action == "take" and re.fullmatch(rf"(?:masadan )?{_ENV}(?: elime| eline)?", part):
        return "letter", "envelope"
    if action in ("open", "tear") and (re.fullmatch(_ENV, part) or (
            not part and letter == "envelope" and last in (None, "letter"))):
        return "letter", "unseal"
    if action == "open" and (re.fullmatch(rf"(?:katli )?{_LETTER}|mektubun katlarini", part)
                             or part in ("", "katlarini") and letter == "extract" and last in (None, "letter")):
        return "letter", "unfold"
    if action == "fold" and part in ("", "okudum", "okudum sonra") and letter == "extract":
        return "letter", "fold"


def resolve(row, raw, verb, part, held, recent, subject, cast):
    # The plan-only CLI reads STYLE without installing the studio stack.
    from radio_prop_dynamics import modifiers

    action = verb.lastgroup
    if action not in ("turn", "open", "insert", "tear", "pull", "unpack", "take", "fold"):
        return
    if (row.get("reply_alignment") == "uncertain" or row.get("_overlap")
            or any(c in raw for c in '«»“”"') or _NO.search(words(raw))):
        return
    actor = row["name"] if verb[0].endswith(("m", "digimde", "tigimda")) else subject
    _, part, _, force = modifiers("keys", "", "", part.strip())
    part = _JOIN.sub("", part+" ").strip()
    if subject and cast.get(subject):
        part = part.removeprefix(cast[subject]+" ")
    fresh = part.startswith(("yeni bir ", "baska bir ", "diger ", "ikinci ", "obur "))
    part = re.sub(r"^(?:yeni bir|baska bir|diger|ikinci|obur|bir) ", "", part)
    keys, paper = held.get("keys", {}), held.get("letter", {})

    def current(state):
        return (state.get("holder") == actor and state.get("last_scene") == row["scene"]
                and row["line"] - state.get("last_line", -10) in (0, 1))

    if not actor and verb[0].endswith(("ip", "up", "ken", "inca")) and re.search(
            r"\b\w+(?:dim|dum|tim|tum|yorum)\b", verb.string[verb.end():verb.end()+65]):
        actor = row["name"]
    if not actor:
        return
    key = current(keys) and not keys.get("pocket")
    if action != "insert":
        key = key and keys.get("lock") in ("insert", "twist")
    letter = current(paper) and paper.get("envelope")
    match = _match(action, part, recent, key, letter)
    if match:
        return *match, actor, fresh, force


def advance(state, action):
    """Called only once ownership has been checked. Leave a rejected state untouched."""
    lock = state.get("lock")
    if action in LOCK:
        if state.get("pocket"):
            return "pocketed"
        if action == "insert" and lock in ("insert", "twist"):
            return "inserted"
        if action == "twist" and lock in ("twist", "remove"):
            return "turned" if lock == "twist" else "removed"
        if action == "remove" and lock == "remove":
            return "removed"
        state["lock"] = action
    elif lock in ("insert", "twist"):
        return "inserted"
    else:
        state.pop("lock", None)
    if action == "envelope":
        if state.get("holder"):
            return "held"
        state["envelope"] = "envelope"
    if action in ("unseal", "extract"):
        if state.get("envelope") in (action, "extract"):
            return "opened" if action == "unseal" else "extracted"
        state["envelope"] = action
        if action == "extract":
            state["open"] = False
    if action == "unfold":
        if state.get("open") is True:
            return "open"
        state.update(open=True, envelope="extract")
    return None
