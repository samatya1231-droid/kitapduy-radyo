"""Resting places and small contacts for objects in a single continuous location."""
import re
import wave

import numpy as np

import radio_floor
import radio_foley
import radio_motion
import radio_prop_dynamics as dynamics
from radio_score import SR, lay

MATERIALS = {"tahta": "wood", "ahsap": "wood", "cam": "glass", "tas": "stone",
             "mermer": "stone", "granit": "stone", "beton": "stone",
             "metal": "metal", "celik": "metal", "teneke": "metal",
             "deri": "leather", "kumas": "fabric", "kadife": "fabric", "hali": "carpet",
             "kilim": "carpet", "parke": "wood", "seramik": "stone"}
SURFACES = {"wood": "Ahşap", "glass": "Cam", "stone": "Taş", "metal": "Metal",
            "fabric": "Kumaş", "leather": "Deri", "carpet": "Halı"}
NAMES = {"lock": "Kapı kilidi", "table": "Masa", "counter": "Tezgâh", "side_table": "Sehpa",
         "shelf": "Raf", "floor": "Zemin", "pocket": "Cep", "armchair": "Koltuk",
         "sofa": "Kanepe", "tray": "Tepsi", "rug": "Zemin"}
_TOP = r"(?:ustune|uzerine|ustunden|uzerinden|ustunde|uzerinde)"
_PLACE = re.compile(
    r"\b(?:(?P<side>sag|sol)(?:daki|imdaki|indaki|umdaki|undaki) )?"
    r"(?:(?P<cover>(?:uzeri )?(?:ortulu|ortu serili)) )?"
    rf"(?:(?P<material>{'|'.join(MATERIALS)})(?: kapli| doseme(?:li)?)? )?"
    rf"(?:(?P<table>masa(?:ya|dan|da|nin {_TOP}))|"
    rf"(?P<tablecloth>masa(?:nin)? ortusu(?:ne|nden|nun {_TOP})|"
    rf"masanin (?:ustundeki|uzerindeki) ortu(?:ye|den|nun {_TOP}))|"
    rf"(?P<counter>tezgah(?:a|tan|ta|in {_TOP}))|(?P<side_table>sehpa(?:ya|dan|da|nin {_TOP}))|"
    rf"(?P<armchair>koltuga|koltuktan|koltugun {_TOP})|(?P<sofa>kanepe(?:ye|den|nin {_TOP}))|"
    rf"(?P<tray>tepsi(?:ye|den|de|nin {_TOP}))|(?P<rug>hali(?:ya|dan|da|nin {_TOP})|kilim(?:e|den|de|in {_TOP}))|"
    rf"(?P<shelf>rafa|raftan|rafin {_TOP})|"
    rf"(?P<floor>{radio_floor.LANDING}|{radio_floor.WALK}|yerde|yerden|zeminden|dosemeden|kaldirimdan|parkeden|mermerden)|"
    r"(?P<pocket>cebi(?:me|ne|mden|nden)))\b")


def is_place(text):
    return bool(_PLACE.fullmatch(text))


def target(prefix, bridge):
    """Interpret a location only when adjacent to the object or inside its verb phrase."""
    hits = [m for m in _PLACE.finditer(prefix.rstrip()) if m.end() == len(prefix.rstrip())]
    matches = list(_PLACE.finditer(bridge))
    if len(hits)+len(matches) != 1:
        return None, bridge
    match = (hits or matches)[0]
    if matches:
        bridge = " ".join((bridge[:match.start()] + " " + bridge[match.end():]).split())
    place, material = match.lastgroup, MATERIALS.get(match["material"])
    # The outer layer is what actually touches the object.
    if place == "tablecloth":
        place, material = "table", "fabric"
    elif match["cover"]:
        material = "fabric"
    elif place == "rug":
        material = "carpet"
    elif place == "floor":
        material = material or radio_floor.material(match[0])
    return (place, match["side"], material), bridge


def enrich(spoken, staged):
    """Stage notes may fill gaps, but must not move an explicitly placed object."""
    if not spoken or not staged:
        return spoken or staged
    if any(a and b and a != b for a, b in zip(spoken, staged)):
        return spoken
    return tuple(a or b for a, b in zip(spoken, staged))


def route(state, spots, info, target, actor_pan):
    """Keep world coordinates even when the first actor walks away or the cue is muted."""
    action = info["action"]
    resting = state.get("spot")
    if action in ("pocket", "unpack"):
        info["place"] = "pocket"
        state.pop("spot", None)
        return
    place, side, material = target or (None, None, None)
    if action == "slide" and resting and not place:
        place, side, material = resting[:3]
    if place and side is None:
        others = [k for k in spots if k[0] == place]
        if len(others) == 1:
            side = others[0][1]
    key = (place, side)
    pos = {"sol": -.32, "sag": .32}.get(side, round(actor_pan*.6, 3))
    if place and key in spots:
        pos, saved = spots[key]
        material = material or saved
    if action in ("set", "slide", "drop", "spin"):
        if place:
            spots[key] = (pos, material)
        if action == "slide":
            info["from_pan"] = resting[3] if resting else actor_pan
            pos = round(float(np.clip(pos+(.13 if actor_pan >= 0 else -.13), -.45, .45)), 3)
        state["spot"] = (place, side, material, pos)
        info["rest_pan"] = pos
    else:
        if resting and (not place or (resting[0] == place and (not side or resting[1] == side))):
            place, side, previous, pos = resting
            material = material or previous
            info["from_pan"] = pos
        elif place and (side or key in spots):
            info["from_pan"] = pos
        if action == "take" and place and material:
            spots[place, side] = (pos, material)
        state.pop("spot", None)
    if place:
        info["place"] = place
    if material:
        info["material"] = material


_SOFT = {
    # contact sample, retained treble, settling time in seconds, surface level
    "fabric": ("cloth_drop", .52, .084, .32),
    "leather": ("leather", .51, .066, .34),
    "carpet": ("carpet", .35, .045, .20),
}


def _overlay(sound, tap, peak, level):
    """Line up both contacts. Crop the lead-in, never delay the prop itself."""
    offset = peak - int(np.argmax(abs(tap)))
    if offset < 0:
        tap, offset = tap[-offset:], 0
    blend = np.zeros(max(len(sound), offset+len(tap)), np.float32)
    blend[:len(sound)] = sound
    blend[offset:offset+len(tap)] += tap*level
    return blend


def _damp(sound, material, item, variant, peak, action):
    cue, treble, decay, level = _SOFT[material]
    # A cloth absorbs the bounce, not the rustle of the sheet or the keys
    # already moving in the hand. A lift has no new landing impact.
    paper = item in ("letter", "sheet", "newspaper")
    if paper:
        treble = .85
        level *= .22
    if action != "set":
        treble = (1.+treble)*.5
    low = np.convolve(sound, np.hanning(13)/6, mode="same")
    damped = (treble*sound + (1.-treble)*low).astype(np.float32)
    if action == "take":
        return damped
    if action == "set":
        t = np.maximum(np.arange(len(sound))-peak, 0)/SR
        residual = .76 if paper else .22 if item in ("glass", "cup") else .38
        damped *= residual + (1.-residual)*np.exp(-t/decay)
        if item in ("book", "notebook", "glass", "cup"):
            # A thin cloth leaves more of the recorded knock than upholstery.
            damped *= {"fabric": .73, "leather": .49, "carpet": .34}[material]
        elif item == "keys" and material == "fabric":
            knock = np.convolve(damped, np.hanning(41)/20, mode="same")
            damped -= .66*knock
            damped *= .58 + .32*np.exp(-t/.042)
        if material == "leather" and not paper:
            level *= .78
    elif material != "leather":
        return damped
    tap = radio_foley.read_sample(cue, variant % len(radio_foley.INDEX[cue]))
    return _overlay(damped, tap, peak, level)


def contact(sound, material, item, variant, action="set"):
    """Blend the recorded object with a brief response from the named surface."""
    body = sound if item == "keys" else sound[:round(.14*SR)]
    peak = int(np.argmax(abs(body)))
    if material in _SOFT:
        return _damp(sound, material, item, variant, peak, action)
    if action != "set":
        return sound
    if material == "metal":
        # The tray flexes once. Avoid long clangs, bell and tool recordings.
        tap = radio_foley.read_sample("metal_hit", (5, 17)[variant % 2])
    else:
        cue = {"wood": "wood_tap", "glass": "glass", "stone": "stone"}[material]
        tap = radio_foley.read_sample(cue, variant % len(radio_foley.INDEX[cue]))
    light = item in ("letter", "sheet", "newspaper")
    # Let the surface respond to the actual impact. Paper and book leaves
    # damp high frequencies, while a hard rim keeps a short bright contact.
    if light or item in ("book", "notebook"):
        width = 11 if light else 5
        tap = np.convolve(tap, np.ones(width)/width, mode="same")
    if item == "keys":
        # The take already includes a real landing and the ring settling.
        # Colour that contact once, keeping the small secondary bounces intact.
        if material != "wood":
            low = np.convolve(sound, np.ones(31)/31, mode="same")
            sound = sound - (.65 if material == "glass" else .35)*low
    level = .10 if light else .34 if material == "glass" else .42
    if item == "keys":
        level = {"glass": .30, "wood": .22, "stone": .37, "metal": .34}[material]
    return _overlay(sound, tap, peak, level)


def pocket_sound(action, variant=0):
    # Fabric dampens the ring as it disappears into the pocket. Use an actual
    # pocket or hand movement instead of playing a pickup backwards.
    cue = "key_hand" if action == "unpack" else "key_pocket"
    ring = radio_foley.read_sample(cue, variant % len(radio_foley.INDEX[cue]))
    window = np.hanning(13)
    muffled = np.convolve(ring, window/window.sum(), mode="same")
    if action == "walk":
        at = max(0, int(np.argmax(abs(ring)))-round(.046*SR))
        part = (.74*muffled+.26*ring)[at:at+round(.135*SR)].copy()
        part *= np.minimum(1., np.minimum(np.arange(len(part)), np.arange(len(part))[::-1])/(.018*SR))
        return part.astype(np.float32)*.24
    fade = np.linspace(1., 0., len(ring))
    if action == "unpack":
        fade = 1.-fade
    return (.54*(fade*ring+(1.-fade)*muffled)).astype(np.float32)


def on_step(mix, row, steps, space, offset, lead, events):
    """One quiet answer to an actual footfall, never an independent loop."""
    note = row.get("_pocket_keys")
    if not note or len(steps) < .65*SR or not row.get("_walk"):
        return
    try:
        clip = dynamics.shape(pocket_sound("walk", row["line"]), "keys", "walk", note["weight"], "normal")
    except (OSError, ValueError, KeyError, IndexError, wave.Error, EOFError):
        note["status"] = "unavailable"
        return
    lo, hi = round(.14*SR), len(steps)-len(clip)-round(.08*SR)
    if hi <= lo or np.max(np.abs(steps[lo:hi])) < .014:
        return
    # Pick a strong step after the actor has started moving.
    at = lo+int(np.argmax(np.abs(steps[lo:hi])))+round(.035*SR)
    start = offset+at
    frames = np.array([start, start+len(clip)])
    pan = radio_motion.curve(row, frames)[0].round(3).tolist()
    placed = radio_motion.walking_sound(clip, row, space, start)[:len(clip)]
    frame = lead+row["start_frame"]+start
    lay(mix, frame/SR, placed, 1.)
    note.update(status="mixed", pan=pan, cue="pocket_keys")
    events.append(dict(line=row["line"], when="during", cue="pocket_keys", prop="keys",
                       action="walk", place="pocket", source="prop", actor=row["name"], pan=pan,
                       weight=note["weight"], force="normal",
                       start_ms=round(frame*1000/SR), end_ms=round((frame+len(clip))*1000/SR)))
