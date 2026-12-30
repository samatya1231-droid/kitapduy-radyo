"""Let phrases within a line carry different intentions. Never synthesize air or retime speech."""
import re
from itertools import pairwise

from radio_address import performance
import radio_affection
from radio_knowledge import READINGS
import radio_line_arc
import radio_face
import radio_perception
import radio_personal
import radio_rethink
from radio_reaction import plain
import radio_subtext

# Explicit author instructions outrank inferred reactions.
_STILL = re.compile(r"\b(?:duygusuz|tekduze|duz oku|tonunu degistirme|"
                    r"nefes almadan|soluksuz|tek nefeste|fisilda\w*|haykir\w*|bagirarak)\b")
_AIR = re.compile(r"\b(?:soluklan\w*|soluk soluga|nefes nefese|nefesi\w* (?:toparla\w*|tut\w*|kesil\w*)|"
                  r"nefes al\w*|ic cek\w*|hickir\w*|aglayarak)\b")
LABELS = {
    "appeal": "Çağrıdan ricaya",
    "alarm": "Telaştan karara",
    "admission": "İtiraftan açıklamaya",
    "held": "Kaygıyı gizleme",
    "resolve": "Tereddüdü aşma",
    "recover": "İlk sözden sonra toparlanma",
    "surprised": "Şaşkınlıktan cevaba",
    "objection": "İtirazdan karara",
    "composure": "Öfkeyi kontrol etme",
    "flinch": "Çekinip toparlanma",
    "defend": "İtirazdan açıklamaya",
    "soothe": "Öfkeye yumuşak karşılık",
    "tension": "Tartışmanın ardından",
    "address": "Muhataba göre vurgu",
    "subtext": "Sözün altındaki duygu",
    "perception": "Sezilen duyguya karşılık",
    "personal": "Sözün uyandırdığı duygu",
    "affection": "Sevgi, özlem ve hayranlık",
    "rethink": "Sözünü değiştirirken",
    "insight": "Bilgiye göre vurgu",
}
CUES = {
    "appeal": "Cevap bekle. Son isteği daha kişisel, net söyle.",
    "alarm": "İlk söz keskin, son emir kararlı. Bağırma.",
    "admission": "İlk cümleyi sakince bitir. Açıklarken soluğun düzelsin.",
    "held": "Önce rahat konuş. Kaygın son sözde hafifçe duyulsun.",
    "resolve": "Sözü arayarak gir. Karar verince netleş.",
    "news": "Duyduğunu sindir. Sözlerin sonuna doğru toparlan.",
}


def intention(text, direction, beat, response):
    if _STILL.search(plain(direction)):
        return None
    emotion = (beat or {}).get("emotion")
    stage = (beat or {}).get("stage")
    if response == "absorb":
        return "news"
    if response == "admit":
        return "admission"
    if response in ("search", "decide") or (response == "offer" and emotion == "doubt"):
        return "resolve"
    if emotion not in ("worry", "fear", "urgency", "anger"):
        return None
    if stage == "peak" and text.rstrip().endswith("!"):
        return "alarm"
    if stage == "rise" and emotion in ("worry", "fear") and "!" in text and not text.rstrip().endswith("!"):
        return "appeal"
    if stage == "held" and emotion == "worry":
        return "held"
    return None


def _spans(samples, sr):
    """A valley separates two thoughts only if both have sustained speech."""
    import numpy as np

    hop = sr // 100
    frames = samples[:len(samples)//hop*hop].reshape(-1, hop)
    if len(frames) < 65:
        return []
    db = 10*np.log10(np.mean(frames**2, axis=1)+1e-12)
    ref = float(np.percentile(db, 85))
    if not -36 < ref < 0:
        return []
    active = np.flatnonzero(db > max(-49., ref-16))
    if not len(active):
        return []
    groups = np.split(active, np.flatnonzero(np.diff(active) >= 17)+1)
    return [(int(g[0])*hop, (int(g[-1])+1)*hop) for g in groups if len(g) >= 13]


def _profile(kind, count, form=None):
    # Each pair is the change in dB over a voiced phrase, with unity in the gaps.
    edges = {"recover": (-1.25, .35), "surprised": (.80, -.35),
             "objection": (.55, -.55), "composure": (-.60, .45),
             "flinch": (-1.15, .35), "defend": (.9, -.35), "soothe": (-.6, -.15),
             "stand": (.40, .70)}
    if kind == "address":
        edges[kind] = performance(form).edges_db
    elif kind == "insight":
        edges[kind] = READINGS[form].edges_db
    elif kind == "subtext":
        edges[kind] = radio_subtext.READINGS[form].edges_db
    elif kind == "perception":
        edges[kind] = radio_perception.READINGS[form].edges_db
    elif kind == "personal":
        edges[kind] = radio_personal.READINGS[form].edges_db
    if kind in edges:
        first, last = edges[kind]
        if count == 1:
            return [(first, last)]
        return [(first, 0.)] + [(0., 0.)]*(count-2) + [(0., last)]
    if kind == "appeal":
        return [(0., .25)] + [(.65, 1.55)]*(count-2) + [(.35, -.85)]
    if kind == "alarm":
        return [(1.6, .85)] + [(.15, .55)]*(count-2) + [(.75, 1.7)]
    if kind == "held":
        return [(-.65, -.35)] + [(-.25, .20)]*(count-2) + [(.3, -.8)]
    if kind == "admission":
        return [(-1.05, -.25)] + [(.2, .55)]*(count-2) + [(.25, -.45)]
    if kind == "resolve" and count == 1:
        return [(-.65, .95)]
    return [(-.85, -.35)] + [(0., .2)]*(count-2) + [(.25, .85)]


def _rethink_edges(row, samples, sr):
    """Only the neighbouring voiced phrases can follow the measured change of mind."""
    info = row["rethink"]
    if info["status"] != "measured":
        return
    before = round(info["start_ms"]*sr/1000)
    after = before + round(info["duration_ms"]*sr/1000)
    spans = _spans(samples, sr)
    for (left, end), (start, right) in pairwise(spans):
        if not (-.012*sr <= before-end <= .10*sr and -.012*sr <= start-after <= .10*sr):
            continue
        end, start = min(end, before), max(start, after)
        if end <= left or start >= right:
            continue
        size = round(.48*sr)
        return [(max(left, end-size), end), (start, min(right, start+size))]


def _affection_edges(row, samples, sr):
    """Restrict the small level contour to two verified, voiced words."""
    clock = row.get("_clock") or ()
    if (len(clock) < 2 or row.get("boundary") not in ("tek", "ayrı")
            or any(row.get(k) for k in ("_intentional", "_projected", "response", "handoff", "impulse",
                                        "physical_beat", "listening", "word_focus"))):
        return
    spans = _spans(samples, sr)
    edges = []
    for _, _, start, end, source in (clock[0], clock[-1]):
        a, b = start-row["start_frame"], end-row["start_frame"]
        if source != "word" or not 0 <= a < b <= len(samples):
            return
        candidates = [(max(a, left), min(b, right)) for left, right in spans if left < b and right > a]
        if len(candidates) != 1:
            return
        left, right = candidates[0]
        if not .12*sr <= right-left <= .85*sr or right-left < .75*(b-a):
            return
        edges.append((left, right))
    if edges[0][1] <= edges[1][0]:
        return edges


def mark(rows, lines, voice, sr):
    for row, line in zip(rows, lines, strict=True):
        if row["mode"] != "scene" or row.get("_overlap") or row.get("smile_reading") or row.get("averted_gaze"):
            continue
        direction = line.get("direction", "")
        if row.get("affection"):
            edges = _affection_edges(row, voice[row["start_frame"]:row["end_frame"]], sr)
            if edges:
                row["_phrasing"] = "affection", edges
            continue
        if row.get("rethink"):
            edges = _rethink_edges(row, voice[row["start_frame"]:row["end_frame"]], sr)
            if edges:
                row["_phrasing"] = "rethink", edges
            continue
        if row.get("emotion_arc") or row.get("face_reaction"):
            # Keep the take intact unless the pauses and verified words agree.
            row["_keep_air"] = True
            spans = _spans(voice[row["start_frame"]:row["end_frame"]], sr)
            face = row.get("face_reaction")
            if radio_line_arc.aligned(row, line, spans, sr, minimum=2 if face else 3):
                row["_phrasing"] = "face_reaction" if face else "emotion_arc", spans
            continue
        response = row.get("response")
        if (_AIR.search(plain(direction)) or response in ("admit", "absorb", "search", "decide")
                or (row.get("acting") or {}).get("emotion") in ("shame", "doubt")):
            row["_keep_air"] = True
        kind = intention(line["text"], direction, row.get("acting"), response)
        if row.get("impulse") in ("flinch", "soothe", "defend"):
            kind = row["impulse"]
        elif row.get("impulse"):
            kind = {"loss": "recover", "surprise": "surprised", "restrained": "composure",
                    "halting": "composure"}.get(row["impulse"], "objection")
        elif ((row.get("acting") or {}).get("source") == "exchange"
              and not row.get("response") and not row.get("handoff")
              and row.get("action_frame") != "reported" and row.get("space") != "telephone"):
            kind = "tension"
            row["_keep_air"] = True
        elif row.get("subtext") in radio_subtext.READINGS and not _STILL.search(plain(direction)):
            kind = "subtext"
        elif row.get("perception", {}).get("kind") in radio_perception.READINGS and not _STILL.search(plain(direction)):
            kind = "perception"
        elif (not kind and (row.get("listening") or {}).get("kind") in radio_personal.READINGS
              and not _STILL.search(plain(direction)) and not row.get("response") and not row.get("_projected")):
            kind = "personal"
        elif not kind and row.get("insight", {}).get("active") and not _STILL.search(plain(direction)):
            kind = "insight"
        elif not kind and row.get("address") and not _STILL.search(plain(direction)):
            kind = "address"
        if (kind not in LABELS or row.get("_intentional")
                or (line.get("emotion") == "neutral" and kind != "address")):
            continue
        parts = re.findall(r"[^.!?…]+[.!?…]*", line["text"].strip())
        spans = _spans(voice[row["start_frame"]:row["end_frame"]], sr)
        if not spans or len(spans) > 6 or not parts:
            continue
        # A dramatic reading may group two thoughts in one breath. Do not guess which
        # word was emphasized when text and audio disagree about a call or command.
        if kind in ("appeal", "alarm", "held") and not (len(parts) == len(spans) >= 2):
            continue
        if kind == "admission" and not (2 <= len(spans) <= len(parts)):
            continue
        if kind == "resolve" and len(spans) > len(parts):
            continue
        row["_phrasing"] = kind, spans


def shape(samples, row, sr):
    """The whole-line gain and the response boost are replaced, never stacked."""
    import numpy as np

    kind, spans = row["_phrasing"]
    out = samples.copy()
    scale = .72 if row.get("boundary") == "tahmini" else 1.
    profile = kind
    if kind == "tension":
        beat = row["acting"]
        scale *= beat["strength"]
        profile = {"anger": "objection", "guarded": "composure"}.get(beat["role"], beat["role"])
        if beat.get("influence") == "stand":
            profile = "stand"
        if beat["phase"] in ("apology", "accepted", "heard_apology") or beat.get("influence") == "recover":
            profile = "soothe"
    margins = []
    form = row["insight"]["kind"] if profile == "insight" else row.get("address")
    if profile == "subtext":
        form = row["subtext"]
    elif profile == "perception":
        form = row["perception"]["kind"]
        if form in radio_perception.DOUBT_READINGS and (row.get("reply_alignment") == "uncertain"
                or (row.get("boundary") == "tahmini" and not row.get("_clock"))):
            return samples
    elif profile == "personal":
        form = row["listening"]["kind"]
    if profile in ("rethink", "affection"):
        info = row[profile]
        rms = [float(np.std(samples[a:b])) for a, b in spans]
        if not all(np.isfinite(rms)) or min(rms) < .005 or max(rms) > 1.25*min(rms):
            return samples
        if profile == "affection":
            first, last = radio_affection.entry(info).edges_db
            if info.get("reserved") or info.get("answer"):
                scale *= .6
            levels = [(first, 0.), (0., last)]
        else:
            left, right = radio_rethink.READINGS[info["kind"]].edges_db
            levels = [(0., left), (right, 0.)]
        info["status"] = "shaped"
    elif profile in ("emotion_arc", "face_reaction"):
        mark = row[profile]
        if profile == "face_reaction":
            levels = radio_face.levels(mark, spans, samples)
        else:
            levels = radio_line_arc.levels(mark["kind"], spans, samples)
        if levels is None:
            mark["status"] = "kept"
            return samples
        mark["status"] = "shaped"
    else:
        levels = _profile(profile, len(spans), form)
    if row.get("listening"):
        # Leave a caught breath or an already emphatic first thought alone.
        levels[0] = tuple(min(0., db) for db in levels[0])
    if profile == "subtext" and form == "deception" and row.get("subtext_manner") in radio_subtext.DECEPTIONS:
        # Never manufacture an extra emphasis on a denial. Only touch the
        # two voiced edges of a verified, short internal break below.
        if row["subtext_manner"] != "hesitant" or not row.get("hesitation"):
            return samples
        levels = [(0., 0.)] * len(spans)
    if profile == "subtext" and (note := radio_subtext.mixed(form, row.get("subtext_manner"))):
        # Preserve the actor's own contrast. Don't add a performance to
        # somebody else's words when a shared boundary is only an estimate.
        if row.get("boundary") == "tahmini" and not row.get("_clock"):
            return samples
        first, last = note.edges_db
        levels = [(0., 0.)] * len(spans)
        levels[0] = first, 0.
        levels[-1] = levels[-1][0], last
    elif profile == "subtext" and radio_subtext.restrained(form, row.get("subtext_manner")):
        # One brief shift, then back to the actor's natural level. A recorded
        # silence need not have been extended to place this contour.
        first, last = radio_subtext.performance(form, row["subtext_manner"]).edges_db
        levels = [(0., 0.)] * len(spans)
        if row["subtext_manner"] == "son vurgu":
            levels[-1] = first, last
        else:
            levels[0] = first, last
    elif profile == "subtext" and (pause := row.get("hesitation")):
        # Shape just the two voiced edges that enclose the verified break.
        # Replace the neutral endpoints of the usual contour, never stack boosts.
        before = pause["start_ms"]*sr/1000
        after = before + pause["duration_ms"]*sr/1000
        for i, ((_, end), (start, _)) in enumerate(zip(spans, spans[1:])):
            # Low-level consonants or a room tail can extend past the
            # voiced interval, but neither span may cross the actual edit.
            if not (-.015*sr <= before-end <= .28*sr and -.015*sr <= start-after <= .28*sr):
                continue
            left, right = radio_subtext.inflection(form, row.get("subtext_manner"))
            levels[i] = levels[i][0], left
            levels[i+1] = right, levels[i+1][1]
            if row.get("subtext_manner") == "teselli":
                # Let the first thought falter, then finish the reassurance
                # at the actor's natural level instead of fading a second time.
                levels[-1] = levels[-1][0], 0.
            break
    for (a,b),(first,last) in zip(spans, levels, strict=True):
        # Ramps stay inside the speech span. No gain is applied to breaths in the valleys.
        t = np.arange(b-a, dtype=np.float32)
        fade = min(sr*.047, (b-a)*.22)
        ramp = np.sin(.5*np.pi*np.clip(np.minimum(t, b-a-1-t)/fade, 0., 1.))**2
        gain = scale*(first+(last-first)*(.5-.5*np.cos(np.pi*t/(b-a))))*ramp
        limit = max(0., 20*np.log10(.92/max(.001,float(np.max(abs(samples[a:b]))))))
        gain = np.minimum(gain,limit)
        out[a:b] *= 10**(gain/20)
        margins.append([round(a*1000/sr),round(b*1000/sr),round(float(gain.min()),2),round(float(gain.max()),2)])
    row["phrasing"] = {"kind":kind, "parts":margins}
    return out
