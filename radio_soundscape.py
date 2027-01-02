"""One audible environment per scene, with actor direction separate from the background."""
import re
import wave
from itertools import groupby

import radio_context
from radio_reaction import plain

STYLE = "soundscape-v1"
LOCATION_STYLE = "location-dialogue-v1"
WINDOW_STYLE = "window-v1"
ENVIRONMENT_STYLE = "environment-motion-v1"
INTERIORS = ("wood_room", "stone_corridor", "small_cabin")
OUTSIDE = ("rain", "street")
WINDOW = ("open", "ajar", "close")
STATES = ("normal", "quiet", "crowd", "downpour")
GUIDE = (
    "\nSahne başında gerçekten duyulan özel koşulu soundscape ile işaretle. Sessiz kütüphane gibi "
    "yerlerde quiet, kalabalık garda crowd ve ambience=station, açıkta sağanakta downpour ve "
    "ambience=rain kullan. Replikte sound_change yalnız ortam o anda değişirse kullanılır. "
    "Koşul bitince normal seç. Belirsizse null bırak. Anı, benzetme ve iç ses ortamı değiştirmez. "
    "Diyalogda aynı yerde iki insanın birbirine ne uzaklıkta olduğunu düşün. Oyuncuya karşısındakinin "
    "son sözünü ve bulunduğu yeri dikkate alan tek bir niyet ver. Ortamı replikle tarif ettirme. "
    "Açık peronda space=exterior_open, kapalı gar salonunda stone_corridor seç."
)
WINDOW_GUIDE = (
    "\nİçeride oyuncu pencereye yürürse movement=to_window, oradan uzaklaşırsa away yaz. "
    "Pencereye yürüyüşte veya pencere hareketinde sahnenin outside alanına kaynakta duyulan "
    "rain (yağmur) veya street (sokak uğultusu) yaz. Yalnız pencere gerçekten hareket ederse "
    "repliğe window=open (aç), ajar (arala) ya da close (kapat) yaz. Pencereye kapı efekti ekleme. "
    "Oyuncu bitişik mekândan konuşur veya oraya geçerse sahnede adjoining_space ile o yerin "
    "akustiğini belirt (wood_room ahşap oda, stone_corridor taş koridor, small_cabin dar kabin). "
    "Hareket şimdi sahnede oluyorsa action_frame=present yaz. Emir, anı, düşünce ve bakış için "
    "hareket ekleme. Belirsiz alanları atla. "
    "Kaynakta birlikte geçen gerçek hareketleri direction içinde sırayla yaz, örneğin "
    "«Sandalyeden kalkıp kapıya yürü. Dış kapıyı aç.» Aynı sesi tekrar işaretleme. "
    "Dış kapının ötesinde gerçekten duyuluyorsa sahnede outside=rain veya street seç."
)
LABELS = {"quiet": "Sessiz ortam", "crowd": "Kalabalık", "downpour": "Sağanak"}
CUES = {
    "quiet": "Sesini biraz indir, fısıldamadan net konuş.",
    "crowd": "Uğultuyu aşacak kadar güçlü konuş, bağırma.",
    "downpour": "Yağmurda sesini biraz yükselt, heceler net olsun.",
}
_LEVELS = {"quiet": -1.0, "crowd": 1.1, "downpour": 1.4}
_LOCATIONS = {
    "quiet": re.compile(r"\b(?:kutuphane(?:de|si|sinde)?|okuma salonu(?:nda)?|sessiz (?:oda|salon))\b"),
    "crowd": re.compile(r"\b(?:kalabalik|tiklim tiklim|yolcu kalabaligi|insan ugultusu)\b"),
    "downpour": re.compile(r"\b(?:saganak(?:ta)?|siddetli yagmur|bardaktan bosanircasina)\b"),
}
_VETO = re.compile(r"\b(?:degil|yok|disinda|onunde|karsisinda|gibi|sanki|anlat|taklit|hatirla|"
                   r"hayal|uzakta|cam(?:in)? ardinda|bahset|soz et|dun|gecmis\w*|hatira\w*)\b")
_STAGE = re.compile(r"\b(?:kutuphanede|okuma salonunda|kalabalik (?:garda|istasyonda|peronda|meydanda)|"
                    r"saganak(?:ta| altinda)|siddetli yagmur altinda)\b")
_FIXED = re.compile(r"\b(?:sesini (?:yukselt\w*|alcalt\w*|kis\w*)|yuksek sesle|bagir|bagirarak|"
                    r"ciglik\w*|kisik sesle|sessizce konus|sessizce soyle)\b")


def location(value):
    """Read a stage location, never dialogue or a book title."""
    if not isinstance(value, str) or _VETO.search(plain(value)):
        return None
    cue = plain(value)
    choices = [kind for kind, pattern in _LOCATIONS.items() if pattern.search(cue)]
    return choices[0] if len(choices) == 1 else None


def _compatible(kind, scene):
    space = scene.get("space")
    bed = scene.get("ambience")
    if space == "telephone":
        return False
    if kind == "downpour":
        # A rainy exterior heard through a window should not make indoor actors shout.
        return bed == "rain" and space in (None, "exterior_open", "harbor_open")
    if kind == "quiet":
        return bed in ("none", "room", "station") and space not in ("exterior_open", "harbor_open")
    return kind == "crowd"


def prepare(script):
    """Freeze the shared state for new productions. A cut normally resets the room."""
    if script.get("soundscape_style") != STYLE:
        return
    import radio_distance
    import radio_emotion

    state = "normal"
    linked = radio_distance.links(script)
    frames = radio_context.frames(script)
    for i, scene in enumerate(script["scenes"], 1):
        initial = scene.get("soundscape")
        if initial not in STATES:
            initial = location(scene.get("location"))
        if initial or not (i in linked and scene.get("continues") is True):
            state = initial or "normal"
        infer = not initial and state == "normal"
        for line in scene["lines"]:
            frame = next(frames)
            line.pop("ambient_state", None)
            change = line.get("sound_change")
            if frame == "present" and line.get("perspective") != "inner":
                if infer and change not in STATES and line.get("speaker") != "N":
                    local = radio_emotion._parts(line, script)[1]
                    if _STAGE.search(plain(local)):
                        change = location(local)
                if change == "normal" or _compatible(change, scene):
                    state = change
                    infer = False
            if _compatible(state, scene):
                line["ambient_state"] = state


def in_place(turn, original, scene):
    """Give a present speaker a listener, keeping the original acting and diction priorities."""
    space = original.get("space") or scene.get("space")
    bed = scene.get("ambience")
    if (original.get("speaker") == "N" or original.get("perspective", "scene") != "scene"
            or original.get("action_frame") == "reported" or original.get("projection")
            or original.get("movement") not in (None, "still", "none")
            or original.get("ambient_state") not in (None, "normal")
            or any(turn.get(k) for k in ("_ambient", "_interrupted", "_effort", "_wait"))
            or _FIXED.search(plain(original.get("direction", "")))):
        return turn
    if not space:
        space = {"room": "wood_room", "station": "stone_corridor", "rain": "exterior_open",
                 "harbor": "harbor_open"}.get(bed)
    cue = {"wood_room": "Odada karşındakine söyle.",
           "small_cabin": "Dar yerde hemen yanındakine söyle.",
           "stone_corridor": "Taş mekânda karşındakine söyle.",
           "exterior_open": "Açık havada karşındakine söyle.",
           "harbor_open": "Kıyıda karşındakine söyle."}.get(space)
    if space == "exterior_open" and bed == "station":
        cue = "Peronda karşındakine söyle."
    if cue and len(turn["direction"])+len(cue)+1 <= 250:
        return dict(turn, direction=turn["direction"]+" "+cue)
    return turn


def voice(line, original, script):
    """The normal timbre and the actor's primary dramatic intention take precedence."""
    kind = original.get("ambient_state")
    if (script.get("soundscape_style") != STYLE or kind not in STATES or kind == "normal"
            or original.get("action_frame") == "reported" or original.get("space") == "telephone"
            or original.get("projection") or line.get("_interrupted") or line.get("_wait")
            or _FIXED.search(plain(original.get("direction")))
            or line.get("_handoff") in ("pickup", "cut_in") or original.get("physical_beat")
            or original.get("emotion") in ("anger", "fear", "sorrow", "urgency")):
        return None
    return kind


def mark(script, rows, lines, takes):
    """Only process the actors actually coached in the approved take."""
    if script.get("soundscape_style") != STYLE:
        return
    offset = 0
    for take in takes:
        voices = take.get("ambient_voices")
        for j in range(take["count"]):
            row, line = rows[offset+j], lines[offset+j]
            kind = line.get("ambient_state")
            if kind not in STATES or kind == "normal":
                continue
            row["ambient_state"] = kind
            if (isinstance(voices, list) and len(voices) == take["count"] and voices[j] == kind
                    and row["mode"] == "scene" and row.get("space") != "telephone"
                    and not row.get("_overlap") and not row.get("_intentional")):
                row["ambient_voice"] = kind
                row["_projected"] = True
        offset += take["count"]


def voice_gain(row):
    """Leave weak speech, strong peaks and uncertain actor boundaries alone."""
    kind = row.get("ambient_voice")
    if kind not in _LEVELS or row["boundary"] == "tahmini" or row.get("_overlap"):
        return 1.
    level = (row.get("measure") or {}).get("level")
    if level is None:
        return 1.
    gain = _LEVELS[kind]
    gain = min(gain, max(0., -14.-level)) if gain > 0 else max(gain, min(0., -29.-level))
    row["ambient_voice_db"] = round(float(gain), 2)
    return 10**(gain/20)


def depth(row, bed, rms, default):
    """Keep a soft line clear. One target per line avoids syllable-by-syllable pumping."""
    import numpy as np

    platform = (row.get("location_mic") and row.get("ambience") == "station"
                and row.get("space") == "exterior_open")
    if not platform and not row.get("_window_bed") and row.get("ambient_state") not in ("crowd", "downpour"):
        return default
    active = rms[rms > .006]
    if not len(active) or not len(bed):
        return default
    reference = float(np.percentile(active, 60))
    noise = max(1e-6, float(np.sqrt(np.mean(bed**2))))
    if platform:
        noise = (noise**2 + .010**2)**.5
    target = max(-15., 20*np.log10(reference/noise) - 17.)
    return min(default, float(target))


def _crowd(exterior):
    """Loop the bundled walla with a smooth seam away from the initial impacts."""
    import numpy as np

    from radio_foley import read_sample
    from radio_score import SR

    raw = read_sample("crowd" if exterior else "crowd_room", 0)[4*SR:10*SR]
    if len(raw) < 2*SR:
        raise ValueError("Kalabalık kaydı çok kısa.")
    fade = SR//2
    blend = np.linspace(0, np.pi/2, fade, dtype=np.float32)
    loop = raw[fade:].copy()
    loop[-fade:] *= np.cos(blend)
    loop[-fade:] += raw[:fade]*np.sin(blend)
    loop *= .013 / max(1e-5, float(np.sqrt(np.mean(loop**2))))
    return loop


def _region(row):
    """The same background can span consecutive scenes, but not a second crowd effect."""
    kind = row.get("ambient_state")
    if kind == "crowd" and (row.get("_hearing") or any(
            d[0] in ("crowd", "crowd_room") for d in row.get("_details", ()))):
        kind = None
    return row.get("ambience"), row.get("space"), kind


def street_blocks(loop, start, end):
    """Vary the bundled walla without a hard splice, in bounded one-second blocks."""
    import numpy as np
    from radio_score import SR

    rng = np.random.default_rng(start)
    offset = 0
    for pos in range(start, end, SR):
        at = np.arange(pos, min(end, pos+SR))
        if pos > start and (pos-start) % (3*SR) == 0:
            old = offset
            offset += int(rng.integers(len(loop)//4, 3*len(loop)//4))
            angle = (at-pos)*(np.pi/2/SR)
            yield (loop[(at-start+old) % len(loop)]*np.cos(angle)
                   + loop[(at-start+offset) % len(loop)]*np.sin(angle))
        else:
            yield loop[(at-start+offset) % len(loop)]


def shape(bed, rows):
    """Swell or settle the room before speech ducking, independent of music and effects."""
    import numpy as np

    from radio_score import SR

    if not any(r.get("ambient_state") for r in rows):
        return
    loops = {}
    groups = [(key, list(group)) for key, group in groupby(rows, key=_region)]
    for i, ((_, space, kind), group) in enumerate(groups):
        if not kind:
            continue
        first = group[0]
        start = max(0, first["start_frame"] - SR//2)
        if i:
            start = max(start, groups[i-1][1][-1]["end_frame"])
        end = min(len(bed), group[-1]["end_frame"] + SR//2)
        if i+1 < len(groups):
            end = min(end, groups[i+1][1][0]["start_frame"])
        if end <= start:
            continue
        if kind == "crowd":
            outside = space in ("exterior_open", "harbor_open")
            if outside not in loops:
                try:
                    loops[outside] = _crowd(outside)
                except (OSError, ValueError, KeyError, IndexError, EOFError, wave.Error):
                    loops[outside] = None
            loop = loops[outside]
            if loop is None:
                continue
            layers = street_blocks(loop, start, end)
        # Process one second at a time, even for a scene lasting several minutes.
        for pos in range(start, end, SR):
            part = bed[pos:min(end, pos+SR)]
            at = np.arange(pos, pos+len(part))
            fade = np.clip(np.minimum(at-start, end-1-at)/(.46*SR), 0, 1)
            gain = np.sin(fade*np.pi/2)**2
            if kind == "crowd":
                part += next(layers)*gain
            else:
                part *= 1 + gain*(.68 if kind == "downpour" else -.30)
