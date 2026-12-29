"""Resting places and small contacts for objects in a single continuous location."""
import re
import wave

import numpy as np

import radio_foley
import radio_motion
import radio_prop_dynamics as dynamics
from radio_score import SR, lay

MATERIALS = {"tahta": "wood", "ahsap": "wood", "cam": "glass", "tas": "stone",
             "mermer": "stone", "granit": "stone", "beton": "stone"}
SURFACES = {"wood": "Ahşap", "glass": "Cam", "stone": "Taş"}
NAMES = {"table": "Masa", "counter": "Tezgâh", "side_table": "Sehpa",
         "shelf": "Raf", "floor": "Zemin", "pocket": "Cep"}
_PLACE = re.compile(
    r"\b(?:(?P<side>sag|sol)(?:daki|imdaki|indaki|umdaki|undaki) )?"
    r"(?:(?P<material>tahta|ahsap|cam|tas|mermer|granit|beton) )?"
    r"(?:(?P<table>masa(?:ya|dan|nin (?:ustune|uzerine|ustunden|uzerinden)))|"
    r"(?P<counter>tezgah(?:a|tan|in (?:ustune|uzerine|ustunden|uzerinden)))|"
    r"(?P<side_table>sehpa(?:ya|dan|nin (?:ustune|uzerine|ustunden|uzerinden)))|"
    r"(?P<shelf>raf(?:a|tan))|(?P<floor>yere|yerden|zemine|zeminden|dosemeye|dosemeden)|"
    r"(?P<pocket>cebi(?:me|ne|mden|nden)))\b")


def target(prefix, bridge):
    """Interpret a location only when adjacent to the object or inside its verb phrase."""
    hits = [m for m in _PLACE.finditer(prefix.rstrip()) if m.end() == len(prefix.rstrip())]
    matches = list(_PLACE.finditer(bridge))
    if len(hits)+len(matches) != 1:
        return None, bridge
    match = (hits or matches)[0]
    if matches:
        bridge = " ".join((bridge[:match.start()] + " " + bridge[match.end():]).split())
    return (match.lastgroup, match["side"], MATERIALS.get(match["material"])), bridge


def route(state, spots, info, target, actor_pan):
    """Keep world coordinates even when the first actor walks away or the cue is muted."""
    action = info["action"]
    resting = state.get("spot")
    if action in ("pocket", "unpack"):
        info["place"] = "pocket"
        state.pop("spot", None)
        return
    place, side, material = target or (None, None, None)
    if action in ("set", "slide"):
        if action == "slide" and resting and not place:
            place, side, material = resting[:3]
        key = (place, side)
        if place and side is None and key not in spots:
            others = [k for k in spots if k[0] == place]
            if len(others) == 1:
                key = others[0]
        pos = {"sol": -.32, "sag": .32}.get(side, round(actor_pan*.6, 3))
        if place and key in spots:
            pos, saved = spots[key]
            material = material or saved
        if place:
            spots[key] = (pos, material)
        if action == "slide":
            info["from_pan"] = resting[3] if resting else actor_pan
            pos = round(float(np.clip(pos+(.13 if actor_pan >= 0 else -.13), -.45, .45)), 3)
        state["spot"] = (place, side, material, pos)
        info["rest_pan"] = pos
    else:
        if resting and (not place or (resting[0] == place and (not side or resting[1] == side))):
            place, side, material, pos = resting
            info["from_pan"] = pos
        elif place and (place, side) in spots:
            pos, known = spots[place, side]
            material = material or known
            info["from_pan"] = pos
        elif side:
            info["from_pan"] = -.32 if side == "sol" else .32
        state.pop("spot", None)
    if place:
        info["place"] = place
    if material:
        info["material"] = material


def contact(sound, material, item, variant):
    """Blend the recorded object with a brief impact from the named surface."""
    cue = {"wood": "wood_tap", "glass": "glass", "stone": "stone"}[material]
    tap = radio_foley.read_sample(cue, variant % len(radio_foley.INDEX[cue]))
    light = item in ("letter", "sheet", "newspaper")
    # Let the surface respond to the actual impact. Paper and book leaves
    # damp high frequencies, while a hard rim keeps a short bright contact.
    body = sound[:round(.14*SR)]
    lag = max(0, int(np.argmax(abs(body)))-int(np.argmax(abs(tap))))
    if light or item in ("book", "notebook"):
        width = 11 if light else 5
        tap = np.convolve(tap, np.ones(width)/width, mode="same")
    if item == "keys":
        # The take already includes a real landing and the ring settling.
        # Colour that contact once, keeping the small secondary bounces intact.
        peak = int(np.argmax(abs(sound)))
        lag = max(0, peak-int(np.argmax(abs(tap))))
        if material != "wood":
            low = np.convolve(sound, np.ones(31)/31, mode="same")
            sound = sound - (.65 if material == "glass" else .35)*low
    blend = np.zeros(max(len(sound), lag+len(tap)), np.float32)
    blend[:len(sound)] = sound
    level = .10 if light else .34 if material == "glass" else .42
    if item == "keys":
        level = {"glass": .30, "wood": .22, "stone": .37}[material]
    blend[lag:lag+len(tap)] += tap*level
    return blend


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
