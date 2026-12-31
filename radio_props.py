"""Follow a physical prop within one uninterrupted scene, without changing dialogue."""
import re
import wave
from typing import NamedTuple

import numpy as np

import radio_actions
import radio_alignment
import radio_continuity
import radio_floor
import radio_foley
import radio_joint
import radio_motion
import radio_prop_steps as steps
from radio_space import DOOR_SIDE
import radio_prop_dynamics as dynamics
import radio_prop_space as space
import radio_settling as settling
from radio_actions import visible, words
from radio_director import entries
from radio_score import SR, seed

LABELS = {"coin": "Madeni para", "newspaper": "Gazete", "book": "Kitap", "notebook": "Defter", "letter": "Mektup",
          "sheet": "Kâğıt", "ticket": "Bilet", "keys": "Anahtar", "glass": "Bardak", "cup": "Fincan"}
ACTIONS = {"drop": "Düşme", "spin": "Dönme", "take": "Eline alma", "open": "Açma", "turn": "Sayfa çevirme", "fold": "Katlama",
           "close": "Kapatma", "pass": "Elden ele verme", "set": "Bırakma", "slide": "Kenara itme",
           "pocket": "Cebe koyma", "unpack": "Cepten çıkarma", "walk": "Adımla birlikte", "show": "Gösterme"}
ACTIONS.update(steps.LABELS)
PAPER = {"newspaper", "book", "notebook", "letter", "sheet", "ticket"}
PAGES = {"newspaper", "book", "notebook"}
_ITEM = re.compile(r"\b(?:"
    r"(?P<newspaper>gazete(?:yi|mi|sini|nin|sinin))|(?P<book>kitab(?:i|imi|ini|in|inin))|"
    r"(?P<notebook>defter(?:i|imi|ini|in|inin))|(?P<letter>mektub(?:u|umu|unu|un))|"
    r"(?P<sheet>kagid(?:i|imi|ini))|(?P<keys>anahtar(?:i|imi|ini|lari|larini|larimi|ligi| demetini| destesini))|"
    r"(?P<glass>bardag(?:i|imi|ini))|(?P<cup>fincan(?:i|imi|ini))|"
    r"(?P<page>sayfa(?:yi|sini|lari|larini)))\b")
_SPATIAL_ITEM = re.compile(_ITEM.pattern +
    r"|\b(?P<loose>anahtar(?:im|in|lar|larim| demeti| destesi)?)\b"
    r"|\b(?P<coin>(?:madeni|bozuk|gumus|altin) para(?:yi|si|sini|mi|m)?|sikke(?:yi|m|si|sini)?)\b")
_VERBS = (
    r"(?P<take>al(?:dim|di|ip|irken|digimda|diginda|iyorum|iyor))|"
    r"(?P<open>ac(?:tim|ti|ip|arken|tigimda|tiginda|iyorum|iyor))|"
    r"(?P<turn>cevir(?:dim|di|ip|irken|digimde|iyorum|iyor))|"
    r"(?P<close>kapat(?:tim|ti|ip|irken|iyorum|iyor)|kapadim|kapadi)|"
    r"(?P<fold>katla(?:dim|di|yip|rken)|katliyorum|katliyor)|"
    r"(?P<set>koy(?:dum|du|up|arken|uyorum|uyor)|birak(?:tim|ti|ip|irken|iyorum|iyor))|"
    r"(?P<slide>ittim|itti|itip|itiyorum|itiyor)|"
    r"(?P<pass>ver(?:dim|di|ip|irken|iyorum|iyor)|uzat(?:tim|ti|ip|irken|iyorum|iyor))")
_VERB = re.compile(rf"\b(?:{_VERBS})\b")
_MOVES = (r"(?P<throw>firlat(?:tim|ti|ip|irken|iyorum|iyor))|"
          r"(?P<drop>dusurdum|dusurdu|dusuruyorum|dusuruyor|dustu|dustuler|dusup|sekti)|"
          r"(?P<spin>dondurdum|dondurdu|donduruyorum|donduruyor|dondu|donuyor|donerek|donup|dondukten sonra durdu)")
_REMOVE = "dim|di|ip|irken|iyorum|iyor"
_SPATIAL_VERB = re.compile(rf"\b(?:{_VERBS}|(?P<unpack>cikar(?:{_REMOVE}))|{_MOVES})\b")
_STEP_VERB = re.compile(rf"\b(?:{_VERBS}|(?P<unpack>cikar(?:{_REMOVE}|inca))|{_MOVES}|{steps.VERBS})\b")
_SPIN_AFTER = re.compile(r" (?:ve )?(?:yerde )?(?:bir sure )?(?:dondu|donerek durdu|donup durdu)\b")
_BRIDGE = re.compile(r"(?:(?:elime|eline|elimden|elinden|masaya|masadan|masanin (?:uzerine|ustune)|"
                     r"sehpaya|sehpadan|tezgaha|rafa|raftan|yere|yerden|koltuga|cebime|cebine|cebimden|"
                     r"cebinden|onume|onune|bir kenara|kenara|yavasca|usulca|soyle|dikkatle|sessizce|"
                     r"uzerine|tekrar|ve|sonra|ardindan|onu|geri|hemen|yavas yavas|sana|ona)(?: |$))*")
_UNSURE = re.compile(r"\b(?:sanki|keske|farz|ruyamda|hayalimde|diyelim|anlattigina gore|dun|gecen hafta)\b")
_SHOW = re.compile(r"(?:(?:elindeki|iki) )?(?:(?P<ticket>bilet(?:i|ini|leri|lerini))|"
                   r"(?P<letter>mektub(?:u|unu))|(?P<sheet>kagid(?:i|ini))) (?:usulca )?goster")
_SCREEN = re.compile(r"\b(?:telefon\w*|ekran\w*|dijital|sanal|elektronik|qr|karekod\w*|e bilet\w*)\b")
_PAST = {"dusur": "dusurdum", "dondur": "dondurdum", "al": "aldim", "koy": "koydum", "birak": "biraktim", "ver": "verdim",
         "uzat": "uzattim", "cikar": "cikardim", "firlat": "firlattim", "ac": "actim",
         "kapat": "kapattim", "katla": "katladim", "cevir": "cevirdim"}
_STAGE = re.compile(r"(?P<part>.+) (?P<verb>" + "|".join(_PAST) + ")")
_STEP_STAGE = re.compile(r"(?P<part>.+) (?P<verb>" + "|".join(_PAST | steps.STAGE) + ")")
_FAMILIES = {"paper": {"paper", "pages", "pages_rapid", "page_single", "newsprint", "page_turn",
                        "book_set", "book_close", "book_open", "leaf", "sheet", "letter"},
             "keys": {"keys", "keys_jingle", "keyring", "keys_set", "pocket_keys", "keys_drop"},
             "coin": {"change", "coins", "coin_spin", "coin_drop", "chip", "chips"},
             "glass": {"glass", "glass_put", "glass_set", "glass_hit", "saucer"}}


def _family(item, action=None):
    if action in steps.LOCK:
        return _FAMILIES["keys"] | steps.LOCK_CUES
    return _FAMILIES["paper" if item in PAPER else item if item in ("keys", "coin") else "glass"]


def _participant(part, cast, *, recipient=False):
    suffix = r" ?y?[ae]" if recipient else ""
    hits = [actor for actor, name in cast.items() if name and
            re.search(r"\b" + re.escape(name) + suffix + r"\b", part)]
    return hits[0] if len(hits) == 1 else None


class _Move(NamedTuple):
    item: str
    action: str
    actor: str
    recipient: str | None
    fresh: bool
    anchor: int
    verb: re.Match
    target: tuple | None
    weight: str | None
    force: str | None
    staged: bool = False


def _actions(row, line, cast, held, spatial=False, phases=False):
    """Parse only short, grounded Turkish actions. A mention alone has no effect."""
    raw = line["text"]
    text = words(raw)
    # Prefixes may describe the last sentence, even when punctuation was
    # stripped for word alignment. Keep those adjectives with their sentence.
    heads = [0]
    if spatial:
        for sentence in re.split(r"[.!?;…]+", raw):
            if plain := words(sentence):
                heads.append(heads[-1]+len(plain)+1)
    cursor = 0
    recent, subject = None, None
    verbs = _STEP_VERB if phases else _SPATIAL_VERB if spatial else _VERB
    for verb in verbs.finditer(text):
        start, cursor = cursor, verb.end()
        if phases:
            sentence = max(h for h in heads if h <= verb.start())
            if sentence > start:
                recent, subject, start = None, None, sentence
        part = text[start:verb.start()]
        targets = list((_SPATIAL_ITEM if spatial else _ITEM).finditer(part))
        action = verb.lastgroup
        who = row["name"]
        if phases:
            named = _participant(part, cast)
            step = steps.resolve(row, raw, verb, part, held, recent, named or subject, cast)
            if step:
                item, step_action, actor, fresh, force = step
                anchor = start + len(part)-len(part.lstrip())
                if visible(raw, anchor, verb.end()) and not re.match(r" (?:mi|mu)\b", text[cursor:]):
                    yield _Move(item, step_action, actor, None, fresh, anchor, verb, None, None, force)
                    recent, subject = item, actor
                continue
            if action in ("insert", "tear", "pull") or (
                    action == "open" and targets and targets[-1].lastgroup == "letter"):
                recent, subject = None, None
                continue
        if targets:
            obj = targets[-1]
            item = obj.lastgroup
            if item == "loose":
                if action != "drop":
                    continue
                item = "keys"
            if item == "coin" and action == "turn":
                action = "spin"
            bridge = part[obj.end():].strip()
            anchor = start + obj.start()
            sentence_start = max(h for h in heads if h <= anchor)
            prefix = text[max(start, sentence_start):anchor]
            subject = _participant(prefix, cast) or (subject if phases and recent else None)
            if item == "page":
                if action != "turn":
                    continue
                if len(targets) > 1 and targets[-2].lastgroup in PAGES:
                    item = targets[-2].lastgroup
                else:
                    possible = [k for k,v in held.items() if v.get("holder") == (subject or who) and k in PAGES]
                    if not possible:
                        possible = [k for k in held if k in PAGES]
                    item = possible[0] if len(possible) == 1 else None
                if not item:
                    continue  # The ordinary page-turn cue still works for an unnamed object.
            elif action == "turn":
                continue
        else:
            # "Sayfasını çevirip bir kenara koydum." Keep the unspoken
            # object only within the same action or when one holder is certain.
            linked = (recent and ((action == "drop" and verb[0] == "dusurdum") or
                                  (recent == "coin" and verb[0] in ("dondurdum", "cevirdim"))))
            if action not in ("set", "slide", "pass", "fold", "close") and not linked:
                continue
            if linked and action == "turn":
                action = "spin"
            possible = [k for k,v in held.items() if v.get("holder") == who]
            item = recent or (possible[0] if len(possible) == 1 else None)
            prefix, bridge, anchor = "", part.strip(), start
            if not item or (not recent and not re.search(r"\b(?:onu|masaya|kenara|sehpaya|rafa)\b", bridge)
                            and not (spatial and item == "keys" and bridge == "cebime")):
                continue
        if (not visible(raw, anchor, verb.end()) or _UNSURE.search(part)
                or re.match(r" (?:mi|mu)\b", text[cursor:])):
            continue
        if action in ("drop", "spin"):
            if item != "coin" and not (item == "keys" and action == "drop"):
                continue
            if re.search(r"\b(?:az kalsin|neredeyse|kil payi|gibi|dusmek uzere)\b", part):
                continue
            if verb[0] in ("dusup", "donup", "donerek") and not (
                    re.match(r" (?:sekti|durdu|yavasladi|yere dustu)\b", text[cursor:]) or
                    (item == "coin" and _SPIN_AFTER.match(text, cursor))):
                continue
            bridge = re.sub(r"\b(?:bir sure|biraz|bir kac kez|birkac kez|iki kez|"
                            r"elimden kayip|elimden kaydi|elinden kayip|cebi(?:m|n)den)\b", "", bridge)
            bridge = " ".join(bridge.split())
        if action in ("open","close","fold") and item not in PAPER:
            continue
        if action == "fold" and item in ("book","notebook"):
            continue
        if action == "slide" and "kenara" not in bridge:
            continue
        weight = force = target = None
        if spatial:
            head, bridge, weight, force = dynamics.modifiers(
                item, targets[-1][0] if targets else "", prefix, bridge)
            prefix = head+" " if head else ""
            if action == "throw":
                # A thrown object only lands here if the destination is explicit.
                action, force = "set", "firm"
        if spatial and action in ("set", "take", "unpack", "slide", "drop", "spin"):
            target, bridge = space.target(prefix, bridge)
            if verb.lastgroup == "throw" and (not target or target[0] == "pocket"):
                continue
            if verb.lastgroup == "throw" and item in ("keys", "coin"):
                action = "drop"
            if action == "spin" and not target and verb.lastgroup == "turn":
                continue  # In-hand turning is not a coin spinning on a surface.
            if action == "drop" and not target:
                target = ("floor", None, None)
            spin = _SPIN_AFTER.match(text, cursor) if action == "drop" and item == "coin" else None
            if spin and visible(raw, anchor, spin.end()):
                action = "spin"
            if target and target[0] == "pocket":
                if item != "keys" or action not in ("set", "take", "unpack"):
                    continue
                action = "pocket" if action == "set" else "unpack"
            elif action == "unpack":
                continue
        first = verb[0].endswith(("m", "digimda", "tigimda", "digimde"))
        actor = who if first else subject
        if action in ("drop", "spin") and not actor and verb[0] in (
                "dustu", "dustuler", "dusup", "sekti", "dondu", "donuyor", "donerek", "donup",
                "dondukten sonra durdu"):
            actor = held.get(item, {}).get("holder") or who
        if not actor and verb[0].endswith(("ip","up","ken")) and re.search(r"\b[a-z]+(?:dim|dum|tim|tum)\b",text[cursor:cursor+50]):
            actor = who
        recipient = None
        if action == "pass":
            recipient = _participant(part, cast, recipient=True)
            if recipient:
                bridge = re.sub(r"\b" + re.escape(cast[recipient]) + r" ?y?[ae]\b", "", bridge).strip()
            if not actor or not recipient or actor == recipient:
                continue
        if not _BRIDGE.fullmatch(bridge):
            continue
        if not actor:
            continue
        fresh = bool(re.search(r"\b(?:yeni bir|baska bir|diger|ikinci|obur) $", prefix))
        yield _Move(item, action, actor, recipient, fresh, anchor, verb, target, weight, force)
        recent = item
        if phases:
            subject = actor


def _staged(row, line, cast, held, separated, phases=False):
    """Accept one explicit instruction to this actor, never an order in the dialogue."""
    if (row["mode"] != "scene" or line.get("speaker") == "N" or row.get("reply_alignment") == "uncertain"
            or row.get("_directed_cues") or row.get("_attention") or row.get("_walk")
            or (row.get("boundary") == "tahmini" and not row.get("_clock") and not separated)
            or row["end_frame"]-row["start_frame"] < .95*SR):
        return
    raw = line.get("direction", "")
    if any(c in raw for c in '«»“”"?!') or _UNSURE.search(words(raw)):
        return
    candidates = []
    for part in re.split(r"[.;…]", raw):
        # Buying or mentioning a ticket makes no sound. Only a physical reveal
        # in the actor's own blocking warrants a short paper rustle.
        show = _SHOW.fullmatch(words(part))
        if (show and not _SCREEN.search(words(raw+" "+line["text"]))
                and line.get("action_frame") != "reported"
                and not row.get("_actions") and not row.get("_details")
                and all(row.get(k, "none") == "none" for k in ("before", "during", "after"))):
            candidates.append(_Move(show.lastgroup, "show", row["name"], None, False, 0,
                                    show, None, "light", "normal"))
            continue
        match = (_STEP_STAGE if phases else _STAGE).fullmatch(words(part))
        if not match:
            continue
        if match["verb"] == "dusur":
            stack = radio_actions.STACK.fullmatch(match["part"]+" dusurdum")
            if stack:
                candidates.append(_Move("stack", "drop", row["name"], None, False, 0,
                                        stack, None, None, None))
                continue
        obj = _SPATIAL_ITEM.search(match["part"])
        if not obj and not (phases and re.fullmatch("zarfi", match["part"])):
            continue
        head = dynamics.modifiers(obj.lastgroup, obj[0], match["part"][:obj.start()], "")[0] if obj else ""
        if head and not space.is_place(head):
            continue
        subject = re.sub(r"\bcebine\b", "cebime", match["part"])
        subject = re.sub(r"\bcebinden\b", "cebimden", subject)
        action = subject+" "+(_PAST.get(match["verb"]) or steps.STAGE[match["verb"]])
        candidates.extend(_actions(row, {"text": action}, cast, held, True, phases))
    if len(candidates) == 1:
        yield candidates[0]._replace(staged=True)


def _movements(row, line, names, held, spatial, separated, phases=False):
    # Keep this iterator lazy. A later action such as turning a page needs
    # the owner established by picking up the book earlier in this sentence.
    spoken = _actions(row, line, names, held, spatial, phases)
    if not spatial or not line.get("direction"):
        yield from spoken
        return
    move = next(_staged(row, line, names, held, separated, phases), None)
    text = words(line["text"])
    if move and move.action == "show":
        moves = list(spoken)
        if moves:
            yield from moves
        else:
            yield move
        return
    verbs = _STEP_VERB if phases else _SPATIAL_VERB
    if move is None or len(verbs.findall(text)) > 1:
        yield from spoken
        return
    if (not _SPATIAL_ITEM.search(text) and not verbs.search(text)
            and not re.search(r"\bkitaplar\w*\b", text)):
        yield move
        return
    # If the same action is already spoken, keep its time and its own
    # qualifiers. Only fill missing detail from an unambiguous stage note.
    for s in spoken:
        if (s.item == move.item and s.action == move.action and s.actor == move.actor
                and s.recipient == move.recipient
                and (not s.target or not move.target or s.target[0] == move.target[0])):
            s = s._replace(weight=s.weight or move.weight, force=s.force or move.force,
                           target=space.enrich(s.target, move.target))
        yield s


def _advance(state, action, actor, recipient):
    owner = state.get("holder")
    if action == "pocket" and state.get("pocket") == actor:
        return "pocketed"
    if action == "take" and owner == actor:
        return "held"
    if owner and owner != actor:
        return "other_holder"
    if action in ("set", "slide", "drop", "spin") and state.get("rest") == action:
        return "placed"
    if action == "open" and state.get("open") is True:
        return "open"
    if action in ("close","fold") and state.get("open") is False:
        return "closed"
    if action == "turn" and state.get("open") is False:
        return "closed"
    if action in steps.SOUNDS or state.get("lock"):
        if reason := steps.advance(state, action):
            return reason
    if action in ("set", "slide", "drop", "spin"):
        state.update(holder=None, rest=action)
    else:
        state.update(holder=recipient or actor, rest=None)
    state["pocket"] = actor if action == "pocket" else None
    if action in ("open", "turn", "fold", "close"):
        state["open"] = action in ("open", "turn")
    return None


def _key_bank(action, force, material=None):
    if action == "drop":
        return "key_hand" if material in ("leather", "fabric", "carpet") else "key_set"
    if action == "set":
        if material == "carpet":
            return "key_pocket"  # fabric brushing against loose keys
        if material == "leather":
            # No hard tabletop hit beneath a cushion. Keep the keys themselves.
            return "key_hand"
        return {"gentle":"key_hand", "normal":"key_set", "firm":"key_firm"}[force]
    return {"pass":"key_hand", "slide":"key_hand", "pocket":"key_pocket",
            "unpack":"key_hand"}.get(action, "keyring")


def _sound(item, action, variant, material=None, *, spatial=False, force="normal", handling=False):
    """A short real recording plus the contact appropriate to the weight of the prop."""
    def sample(name):
        return radio_foley.read_sample(name, variant % len(radio_foley.INDEX[name]))

    def layer(base, other, lag, level):
        at = round(lag*SR)
        sound = np.zeros(max(len(base), at+len(other)), np.float32)
        sound[:len(base)] = base
        sound[at:at+len(other)] += level*other
        return sound

    if action in steps.SOUNDS:
        cue = steps.SOUNDS[action]
        if action == "envelope":
            return "envelope_lift", radio_foley.read_sample("leaf", variant % 2)*.48
        mono = sample(cue)
        if action == "twist":
            # A low bolt follows the metallic turn, as part of the same motion.
            mono = layer(mono*.72, sample("lock")[round(.145*SR):], .112, .28)
        if action == "unseal":
            mono = mono*.72
        if action == "extract":
            # Keep the soft paper friction audible without lifting the finger tap.
            mono = .15*np.tanh(mono*13)
        return cue, mono
    if handling and item == "letter" and action == "fold":
        return "paper_fold", layer(sample("letter_unfold")[round(.38*SR):]*.64,
                                   radio_foley.read_sample("leaf", variant % 2), .16, .24)
    if action in ("pocket", "unpack"):
        ring = space.pocket_sound(action, variant)
        if handling and action == "unpack":
            ring = layer(sample("leather")*.16, ring, .10, 1.)
        return "pocket_keys", ring
    if action == "show":
        # Keep just the lift of the page. The later impact belongs to a
        # book landing on a table, not a slip of paper held in the air.
        def flutter(bank, index, seconds):
            x = radio_foley.read_sample(bank, index)[:round(seconds*SR)]
            x = x - np.convolve(x, np.hanning(81)/40, mode="same")
            return x * np.minimum(1, np.hanning(len(x))*2)

        if item == "ticket":
            x = layer(flutter("leaf", 3+variant%3, .215),
                      flutter("leaf", variant%2, .16), .076, .42)
        else:
            x = flutter("sheet", 2+variant%2, .30).astype(np.float32)
        x *= min(2., .135/max(.001, float(np.max(abs(x)))))
        return "paper_show", x
    if item == "coin":
        if action == "take" or action == "pass":
            return "change", sample("change")[:round(.25*SR)]*.37
        return "coin_"+action, settling.coin_contact(variant)
    if item in ("cup", "glass"):
        if spatial:
            if material and action == "set":
                # Use the short clink of actual glassware above the base
                # contact. Do not let a long pitched note ring on upholstery.
                rim = radio_foley.read_sample("glass", 7)
                if item == "cup":
                    rim = np.interp(np.arange(0, len(rim), .79), np.arange(len(rim)), rim).astype(np.float32)
                return "glass_set", layer(sample("saucer")*.48, rim, 0, .31 if item == "glass" else .21)
            ring = sample("glass_put")
            if item == "cup":
                ring = np.interp(np.arange(0, len(ring), .79), np.arange(len(ring)), ring).astype(np.float32)
            if action == "set":
                return "glass_set", ring*.71
            # A soft finger movement followed by one short rim contact.
            brush = sample("leather")*.11
            return "glass_lift", layer(brush, ring, .116, .36)
        ring = sample("saucer" if item == "cup" else "glass_put")
        if action == "set":
            return "glass_set", ring if material else layer(ring, sample("wood_tap"), .012, .42)
        return "glass_lift", layer(sample("cloth")*.39, ring, .04, .49)
    if item == "keys":
        if action == "drop":
            if _key_bank(action, force, material) == "key_hand":
                return "keys_drop", sample("key_hand")*.58
            return "keys_drop", settling.key_drop(variant)
        if action == "set":
            bank = _key_bank(action, force, material)
            ring = sample(bank)
            if bank != "key_set":
                # Equalise the energy of different field takes before shaping
                # the gesture. A hotter recording must not decide the force.
                ref = sample("key_set")
                ring = ring * min(1.2, float(np.linalg.norm(ref))/max(.001, float(np.linalg.norm(ring))))
            return "keys_set", ring*.69
        if action in ("pass", "slide"):
            return "keyring", sample("key_hand")*.57
        return "keyring", sample("keyring")*.67
    if action == "turn":
        if item == "newspaper":
            return "page_turn", radio_actions._sample("page_turn")
        return "leaf", sample("leaf")
    if item in ("book","notebook"):
        if action == "set":
            leaves = sample("leaf")
            if spatial:
                # A cover landing shakes the pages once. Longer takes include
                # a separate page turn, very audible after a muted landing.
                leaves = leaves[:round(.26*SR)].copy()
                fade = min(len(leaves), round(.10*SR))
                leaves[-fade:] *= np.linspace(1., 0., fade)
            return "book_set", layer(sample("book_set"), leaves, .024, .16 if spatial else .29)
        if action in ("open","close"):
            return "book_"+action, layer(sample("book_"+action), sample("sheet"), .04, .42)
        return "book_lift", layer(sample("leather")*.76, sample("sheet"), .08, .54)
    if action == "set":
        # The first paper takes crumple. Use the tail of a sheet landing flat.
        sheet = radio_foley.read_sample("sheet", 4)[round(.33*SR):]
        soft = np.convolve(sheet, [.15, .7, .15], mode="same").astype(np.float32)
        if handling and item == "letter":
            return "paper_set", layer(soft*.33, sample("cloth_drop"), .13, .15)
        return "paper_set", layer(soft*.49, sample("cloth_drop"), .13, .34)
    if action == "slide":
        return "paper_slide", sample("sheet")*.74
    if action in ("close","fold"):
        return "paper_fold", layer(sample("sheet")*.7, sample("leaf"), .13, .47)
    if action == "pass":
        return "paper_pass", layer(sample("sheet")*.7, sample("cloth"), .19, .45)
    if item == "newspaper":
        return "newsprint", radio_actions._sample("newsprint")
    return "sheet", sample("sheet")


def _position(actor, row, seats, at):
    if actor == row["name"] and row.get("motion"):
        x = radio_motion.curve(row, np.array([at-row["start_frame"]]))[0][0]
        return round(float(x), 3)
    return seats.get(actor, 0.)


def _time(row, text, anchor, verb, action, valleys):
    a, b = row["start_frame"], row["end_frame"]
    if row.get("_clock"):
        return radio_alignment.locate(row, verb.start(), progress=.08,
                                      lead_ms=120 if action in ("take", "turn", "open") else 0,
                                      tail_ms=465 if action == "spin" else 285)
    if action in steps.SOUNDS:
        pos = verb.start()
    elif action in ("set", "slide", "pass", "close", "drop", "spin"):
        pos = verb.start() + .28 * len(verb[0])
    elif action == "turn":
        pos = anchor
    else:
        pos = anchor + .23*(verb.end()-anchor)
    guess = a + round((b-a)*pos/len(text))
    breaths = [a+u+min(round(.025*SR), (v-u)//4) for u,v in valleys]
    near = min(breaths, key=lambda t: abs(t-guess), default=guess)
    at = near if abs(near-guess) < .22*SR else guess
    return min(at, max(a, b-round((.52 if action == "spin" else .36)*SR)))


def _place(row, actions, seats, end, blocked):
    # Replace only the corresponding generic sounds. Leave unrelated details
    # and every explicit studio edit alone.
    managed = set().union(*(_family(d["item"], d["action"]) for d, _, _ in actions))
    row["_actions"] = [x for x in row.get("_actions", ()) if x[0] not in managed]
    row["_details"] = [x for x in row.get("_details", ()) if x[0] not in managed]
    fixed = row.get("_directed_cues", ())
    if "before" in fixed and row.get("before") in managed:
        row.pop("_before", None)
    occupied = [(at, at+len(clip)) for _,at,clip,*_ in row["_details"]]
    occupied.extend((at, at+len(radio_actions._sample(cue))) for cue,at,_ in row["_actions"])
    # A whole key sequence can precede a door already scheduled by the room.
    limit = 4 if any(d["action"] in steps.SOUNDS for d, _, _ in actions) else 3
    for index, (info, at, clip) in enumerate(actions):
        item, act, owner = info["item"], info["action"], info["actor"]
        family = _family(item, act)
        slots = [slot for slot in ("before","during","after") if row.get(slot) in family]
        if info["status"] != "ready":
            if len(actions) == 1:
                for slot in slots:
                    if slot not in fixed:
                        row[slot] = "none"
            continue
        if any(s in fixed for s in slots) or (slots and not (slots == ["before"] and row["before"] == "paper")):
            info["status"] = "script"
            continue
        if row.get("during","none") != "none" or family & blocked:
            info["status"] = "reserved"
            continue
        cue, sample, variant = clip
        stop = end
        next_at = next((pos for move, pos, _ in actions[index+1:] if move["status"] == "ready"), None)
        if next_at is not None:
            stop = min(stop, next_at-round(.12*SR))
        if any(l-.10*SR < at < r+.10*SR for l,r in occupied):
            info["status"] = "busy"
            continue
        for left,_ in occupied:
            if left > at:
                stop = min(stop, left-round(.08*SR))
        if min(len(sample), stop-at) < .105*SR or len(occupied) >= limit:
            info["status"] = "busy"
            continue
        if act in ("drop", "spin"):
            try:
                sample = settling.settle(sample, info, variant, stop-at)
            except (OSError, KeyError, ValueError, IndexError, wave.Error, EOFError):
                # The initial contact is still usable if a secondary take is missing.
                info["settling"] = "unavailable"
        duration = min(len(sample), stop-at)
        start_pan = _position(owner, row, seats, at)
        stop_pan = _position(info.get("recipient", owner), row, seats, at+duration)
        if act in steps.LOCK:
            start_pan = stop_pan = DOOR_SIDE
            info["place"] = "lock"
        start_pan = info.get("from_pan", start_pan)
        if "rest_pan" in info:
            stop_pan = info["rest_pan"]
            if act in ("set", "drop", "spin"):
                start_pan = stop_pan
        elif act == "set":
            stop_pan *= .6
        info.update(status="mixed", cue=cue, pan=[start_pan, round(stop_pan,3)])
        row.setdefault("_props", {})[at] = info
        bank = (_key_bank(act, info.get("force", "normal"), info.get("material"))
                if item == "keys" and act not in steps.LOCK else cue)
        variation = variant % len(radio_foley.INDEX[bank]) if bank in radio_foley.INDEX else 0
        row["_details"].append((cue, at, sample[:duration], variation, "near", "prop"))
        if slots:
            row["_before"] = True
        occupied.append((at, at+duration))
    row["_details"].sort(key=lambda x: x[1])
    if not row["_actions"]:
        row.pop("_actions")
    if not row["_details"]:
        row.pop("_details")


def plan(rows, lines, voice, pauses, series, direction, *, continuous=(), spatial=True, phases=True):
    """Run after actor placement, before the existing foley, clarity and master stages."""
    cast, homes, skipped = {}, {}, {}
    for row in rows:
        if row["mode"] == "scene" and row.get("space") != "telephone":
            cast.setdefault(row["scene"], {})[row["name"]] = words(row["name"])
            homes.setdefault(row["scene"], {}).setdefault(row["name"], row.get("_seat", 0.))
    for effect in entries(direction, "effects"):
        if effect.get("distance") == "skip" and isinstance(effect.get("cue"), str):
            skipped.setdefault(effect["line"], set()).add(effect["cue"])
    report, held, seats, spots = [], {}, {}, {}
    last_ring = -10*SR
    scene = None
    for index, (row, line) in enumerate(zip(rows, lines, strict=True)):
        if scene != row["scene"] or radio_continuity.time_cut(row, line):
            if scene == row["scene"] or row["scene"] not in continuous:
                held, seats, spots = {}, {}, {}
                last_ring = -10*SR
            scene = row["scene"]
            for name, home in homes.get(scene, {}).items():
                seats.setdefault(name, home)
        if not radio_continuity.present(row):
            continue
        a, b = row["start_frame"], row["end_frame"]
        if b <= a:
            continue
        actions, valleys = [], None
        names = cast.get(scene, {})
        moves = _movements(row, line, names, held, spatial, radio_joint.separated(rows, index), phases and spatial)
        for item, action, actor, recipient, fresh, anchor, verb, target, weight, force, staged in moves:
            if item == "stack":
                # The shared cascade also handles staged stacks. It needs a
                # clear slot and must not duplicate a narrated or authored hit.
                if (not row.get("_actions") and not row.get("_details") and b-a >= 1.25*SR
                        and all(row.get(k, "none") == "none" for k in ("before", "during", "after"))
                        and not (_family("book") | {"volumes"}) & skipped.get(row["line"], set())):
                    radio_actions.stack_info(row, verb.string, verb)
                    row["_actions"] = [("volumes", min(a+round(.34*(b-a)), b-round(1.14*SR)), 1.)]
                continue
            if fresh:
                held.pop(item, None)
            state = held.setdefault(item, {})
            reason = _advance(state, action, actor, recipient)
            info = dict(line=row["line"], scene=scene, actor=actor, item=item, action=action,
                        status=reason or "ready", holder=state.get("holder"))
            if spatial and not reason:
                state.update(last_scene=scene, last_line=row["line"])
                if phases and item in ("keys", "letter", "book", "notebook", "newspaper"):
                    info["sequence"] = state.setdefault("sequence", row["line"])
                if weight:
                    state["weight"] = weight
                info["weight"] = "light" if action == "turn" else state.get("weight", dynamics.default_weight(item))
                info["force"] = force or "normal"
            if recipient:
                info["recipient"] = recipient
            report.append(info)
            if valleys is None:
                valleys = pauses(voice[a:b], min_ms=92, thresh_db=-41)
            if staged:
                info["staged"] = True
                if action == "show":
                    at = a+round(.10*SR)
                    gaps = [a+u for u,v in valleys if u < .45*(b-a) and v-u >= .14*SR]
                else:
                    at = a+round(.40*(b-a))
                    gaps = [a+u for u,v in valleys if .23*(b-a) <= u <= .65*(b-a)]
                if gaps:
                    at = min(gaps, key=lambda pos: abs(pos-at))
            else:
                at = _time(row, words(line["text"]), anchor, verb, action, valleys)
            if spatial and not reason:
                if action in ("drop", "spin") and target and target[0] == "floor" and target[2] is None:
                    target = (*target[:2], radio_floor.resolve("", previous=row.get("_previous_floor"),
                                                               space=row.get("space")))
                space.route(state, spots, info, target, _position(actor, row, seats, at))
            variant = seed(series, scene, row["line"], item, action, len(actions)) % 15
            try:
                clip = None
                if not reason:
                    material = info.get("material") if action in ("set", "slide", "take", "drop", "spin") else None
                    cue, sample = _sound(item, action, variant, material, spatial=spatial,
                                         force=info.get("force", "normal"), handling=spatial and phases)
                    gesture = "set" if action in ("drop", "spin") else action
                    if material:
                        sample = space.contact(sample, material, item, variant, gesture)
                    if spatial:
                        sample = dynamics.shape(sample, item, gesture, info["weight"], info["force"])
                    clip = cue, sample, variant
            except (OSError, KeyError, ValueError, IndexError, wave.Error, EOFError):
                info["status"] = "unavailable"
                continue
            actions.append((info, at, clip))
        if actions:
            _place(row, actions, seats, b, skipped.get(row["line"], set()))
            # The bolt has already sounded. On a local door opening keep
            # the movement of the hinge, attenuating a second latch attack.
            twist = next((at for info, at, _ in actions
                          if info["action"] == "twist" and info["status"] == "mixed"), None)
            if twist is not None and not row.get("_directed_cues"):
                for j, (cue, at, sound, v, distance, source) in enumerate(row.get("_details", ())):
                    if cue == "open" and source == "local" and 0 < at-twist < 2*SR:
                        gain = np.interp(np.arange(len(sound))/SR, [0, .24, .41], [.42, .42, .75])
                        row["_details"][j] = (cue, at, (sound*gain).astype(np.float32), v, distance, source)
        elif (spatial and held.get("keys", {}).get("pocket") == row["name"] and row["mode"] == "scene"
              and row.get("_walk") and row.get("motion", {}).get("kind") in radio_motion.TRAVEL
              and row.get("during") in radio_motion.WALK and a-last_ring >= 5*SR
              and not (row.get("_details") or row.get("_actions") or row.get("_directed_cues")
                       or row.get("_attention") or row.get("_hearing") or row.get("reply_alignment") == "uncertain")
              and not (_family("keys") & (skipped.get(row["line"], set()) | {row.get("before"),row.get("after")}))):
            note = dict(line=row["line"], scene=scene, item="keys", actor=row["name"], holder=row["name"],
                        action="walk", place="pocket", status="quiet",
                        weight=held["keys"].get("weight", dynamics.default_weight("keys")), force="normal")
            row["_pocket_keys"] = note
            report.append(note)
            last_ring = a
        if row["mode"] == "scene":
            seats[row["name"]] = _position(row["name"], row, seats, b)
    return report
