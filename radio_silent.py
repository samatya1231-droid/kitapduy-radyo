"""Let a character move or let out a breath in a real pause, without inventing a line."""
from pathlib import Path
import wave

from radio_wordmarks import SR, checked_frames, words

STYLE = "silent-action-v1"
MS = SR // 1000
LABELS = {"release": "Soluğunu bırakıyor", "sleeve": "Hafifçe kıpırdanıyor"}
SCHEMA = {
    "type": "object", "required": ["actor", "kind"],
    "properties": {"actor": {"type": "string"}, "kind": {"type": "string", "enum": list(LABELS)}},
}
GUIDE = (
    "\nİki kişilik sahnede, kaynak bir replik BİTTİKTEN SONRA konuşanın soluğunu bıraktığını (release) "
    "veya karşısındakinin sessizce kıpırdandığını (sleeve) açıkça gösteriyorsa biten repliğe silent_beat ver. "
    "actor hareketi yapan kişinin tam adı, kind release veya sleeve. Dinleyen cevap vermek zorunda değil. "
    "Sahnede en fazla bir kez. Eylemi metne veya direction içine yazma, yeni replik ekleme. "
    "Olağan beklemede, geçmiş anlatımında, müzik ve başka efektle birlikte ya da emin değilsen null. "
    "Aynı araya listener_beat verme."
)
_COMPETING = ("listener_beat", "listening", "reply_preparation", "body_action", "physical_state",
              "physical_beat", "sound_beat", "sound_reply", "sound_reaction", "projection", "turn_return",
              "checked_anger", "resumption", "averted_gaze", "face_reaction", "trust_change", "intake")


def valid(note):
    return (isinstance(note, dict) and isinstance(note.get("actor"), str)
            and isinstance(note.get("kind"), str) and note["kind"] in LABELS)


def prepare(script):
    """Bind a gesture to a present actor, even when that actor never takes the next turn."""
    if script.get("silent_style") != STYLE:
        return
    import radio_context
    import radio_emotion
    import radio_hurt
    import radio_turns
    from radio_reaction import plain

    frames = radio_context.frames(script)
    for scene in script["scenes"]:
        lines = scene["lines"]
        live = [next(frames) for _ in lines]
        members = {t["speaker"] for t in lines if t.get("speaker") not in (None, "N")
                   and t.get("perspective", "scene") == "scene"}
        used = False
        for i, line in enumerate(lines):
            note = line.pop("silent_beat", None)
            if used or not valid(note) or len(members) != 2 or i+1 == len(lines):
                continue
            pair = radio_hurt.direct_pair(script, scene, line, members, live[i])
            if not pair:
                continue
            other = radio_hurt.direct_pair(script, scene, lines[i+1], members, live[i+1])
            if other not in (pair, pair[::-1]):
                continue
            actor = pair[0] if note["kind"] == "release" else pair[1]
            if script["cast"][actor]["name"] != note["actor"]:
                continue
            # Never put a reaction on an absent character. When the speaker
            # continues, the silent partner must have spoken immediately before.
            first = i
            if actor not in (pair[0], other[0]):
                if not i or radio_hurt.direct_pair(script, scene, lines[i-1], members, live[i-1]) != pair[::-1]:
                    continue
                first -= 1
            nearby = lines[first:i+2]
            room = line.get("space") or scene.get("space")
            if (room in (None, "none", "telephone") or line.get("pause_ms", 0) < 150
                    or line["text"].rstrip().endswith(("…", "...", "-", "—"))
                    or any((t.get("space") or scene.get("space")) != room or radio_emotion._time_cut(t)
                           or t.get("movement") not in (None, "still") or t.get("pause_ms", 0) < 0
                           or any(t.get(k) for k in _COMPETING)
                           or any(t.get(k, "none") != "none" for k in ("before", "after", "during", "music_cue"))
                           or any(p.search(plain(t.get("direction"))) for p in (radio_turns.CUT, radio_turns.FAST))
                           for t in nearby)):
                continue
            line["silent_beat"] = {"actor": note["actor"], "kind": note["kind"]}
            used = True


def direct(script, scene, turns):
    """Give the performer the first chance to play the breath in the original take."""
    if script.get("silent_style") != STYLE:
        return
    for src, turn in zip(scene["lines"], turns, strict=True):
        note = src.get("silent_beat")
        if not valid(note):
            continue
        if note["kind"] == "release" and note["actor"] == turn["character"]:
            cue = "Son heceden sonra hafifçe soluk ver."
        else:
            cue = "Son sözden sonra bir an bekle."
        direction = turn["direction"]+" "+cue
        if len(direction) <= 250:
            turn["direction"] = direction


def _edges(a, b, left, right):
    """Use the last and first verified words, not a guessed split in a dialogue take."""
    def clock(row, line):
        return checked_frames(row.get("_word_frames"), len(words(line["text"]).split()),
                              row["end_frame"]-row["start_frame"])

    fst, snd = clock(a, left), clock(b, right)
    if fst and snd:
        start = a["start_frame"]+fst[-1][1]
        end = b["start_frame"]+snd[0][0]
        if start < end and end-start <= 5*SR:
            return start, end


def _air(samples):
    """Find an isolated soft unvoiced sound. It may be a breath. Never boost or copy it."""
    import numpy as np
    from radio_breath import FRAME, _diffuse, runs

    n = len(samples)//FRAME
    if n < 10:
        return False
    frames = samples[:n*FRAME].reshape(n, FRAME, 2)
    power = np.mean(frames**2, axis=1)
    for i, j in runs(power.max(axis=1) > 1e-6):
        if i >= 2 and j <= n-2 and 5 <= j-i <= 40 and power[i:j].max() < .035**2:
            if all(_diffuse(frames[i:j, :, k]).mean() >= .7 for k in (0, 1)):
                return True
    return False


def _floor(samples):
    """Accept a low codec noise floor, never a transient or a sustained quiet sound."""
    import numpy as np
    if not len(samples) or np.max(abs(samples)) > .002:
        return False
    step = 10*MS
    frames = samples[:len(samples)//step*step].reshape(-1, step, 2)
    return bool(len(frames) and np.max(np.mean(frames**2, axis=1)) < .0008**2)


def _tail(samples):
    """A word clock can end before the syllable. Only follow a continuous, fading tail."""
    import numpy as np
    step = 40*MS
    if len(samples) < 8*step or np.max(abs(samples[:20*MS])) < .012:
        return 0
    peaks = np.max(abs(samples[:8*step]).reshape(8, step, 2), axis=(1, 2))
    for j in range(1, len(peaks)):
        if peaks[j] < .002:
            return j*step
        if peaks[j] > 1.25*peaks[j-1]:
            break
    return 0


def protect(script, rows, lines, base, gaps):
    """Keep the actor's own space. No padding and no extra recording request."""
    if not script or script.get("silent_style") != STYLE:
        return
    for i, (a, b) in enumerate(zip(rows, rows[1:])):
        if (a["scene"] != b["scene"] or a.get("space") != b.get("space")
                or a.get("space") in (None, "telephone", "none") or a["end_frame"] > b["start_frame"]
                or any(r["mode"] != "scene" or r.get("action_frame") == "reported"
                       or r.get("reply_alignment") == "uncertain" or r.get("_overlap") for r in (a, b))):
            continue
        note = lines[i].get("silent_beat")
        edges = _edges(a, b, lines[i], lines[i+1])
        if not edges:
            continue
        start, end = edges
        if end-start < 240*MS:
            continue
        # A breath can be outside either actor's nominal row. Preserve
        # the complete interval even if a normal reply edit found silence.
        edits = [g for g in gaps if g.line == b["line"] and g.left < end and g.right > start
                 and g.response != "contact_pause"]
        if not valid(note) and not edits:
            continue
        air = _air(base[start:end])
        if not air and not valid(note):
            continue
        if edits:
            gaps[:] = [g for g in gaps if g not in edits]
        a["_keep_air"] = b["_keep_air"] = True
        if valid(note):
            tail = _tail(base[start:end])
            occupied = not _floor(base[start+max(50*MS, tail):end-50*MS])
            status = "recorded" if air else "occupied" if occupied else "reserved"
            a["silent_action"] = dict(note, status=status, tail_ms=tail//MS,
                                      gap_ms=round((end-start)/MS))
        elif air:
            a["natural_pause_ms"] = round((end-start)/MS)


def _sample(kind):
    import numpy as np
    with wave.open(str(Path(__file__).parent / "audio" / "intakes" / (kind+".wav")), "rb") as f:
        if (f.getnchannels(), f.getframerate(), f.getsampwidth()) != (1, SR, 2):
            return
        raw = f.readframes(f.getnframes())
        if len(raw) != f.getnframes()*2 or not 250*MS <= f.getnframes() <= 700*MS:
            return
        return np.frombuffer(raw, dtype="<i2").astype(float)/32768


def stage(rows, lines, stereo, dry):
    """Reserve a genuinely empty window before room tone and music are added."""
    import numpy as np
    from radio_reply_mix import _with_word_frames
    for i, (a, b) in enumerate(zip(rows, rows[1:])):
        mark = a.get("silent_action")
        if not mark or mark["status"] != "reserved":
            continue
        mark["status"] = "kept"
        edges = _edges(_with_word_frames(a), _with_word_frames(b), lines[i], lines[i+1])
        if not edges or not valid(mark):
            continue
        actor = next((r for r in (a, b, rows[i-1] if i else a)
                      if r["name"] == mark["actor"] and r["scene"] == a["scene"]), None)
        if (not actor or "_seat" not in actor or actor.get("space") != a["space"]
                or (mark["kind"] == "release") != (actor is a)
                or any(r.get("reply_alignment") == "uncertain" or r.get("action_frame") == "reported"
                       or r.get("mode") != "scene" or r.get("music_cue", "none") != "none"
                       or any(r.get(k) for k in ("motion", "projection", "_walk", "entrance", "_overlap",
                                                  "_projected", "_silent_reply", "_intake_start", "_holds",
                                                  "sound_beat", "_actions", "_details", "_directed_cues"))
                       for r in (a, b, actor))):
            continue
        left, right = edges
        left += mark["tail_ms"]*MS
        if not 500*MS <= right-left <= 2500*MS:
            continue
        # Both raw channels were checked before the room pass. A short
        # artificial room tail outside the insertion must not veto the rest.
        if np.max(abs(dry[left+50*MS:right-50*MS])) > .002:
            mark["status"] = "occupied"
            continue
        kind = mark["kind"]
        try:
            clip = _sample(kind)
        except (OSError, ValueError, EOFError, wave.Error):
            continue
        if clip is None or right-left < len(clip)+180*MS or np.std(clip) < .001:
            continue
        at = left+min(260*MS, (right-left-len(clip))//2)
        if np.max(abs(stereo[at:at+len(clip)])) > .002:
            mark["status"] = "occupied"
            continue
        level = np.std(stereo[actor["start_frame"]:actor["end_frame"]])
        if not .008 <= level <= .35:
            continue
        target = min(.11, level)*10**((-21 if kind == "release" else -26)/20)
        gain = min(target/np.std(clip), .052/np.max(abs(clip)))
        a["_silent_clip"] = at, clip*gain, float(np.clip(actor["_seat"], -.75, .75))


def mix(track, rows, lead, events):
    """Commit only after props, ambience transitions and other breaths are known."""
    import numpy as np
    used = set()
    last = -20*SR
    for row in rows:
        pending = row.pop("_silent_clip", None)
        if pending is None:
            continue
        at, clip, pan = pending
        start, stop = lead+at, lead+at+len(clip)
        if (start-last < 16*SR or row["scene"] in used or not 0 <= start < stop <= len(track)
                or any(e.get("when") != "ambience" and e.get("start_ms", 0)*MS < stop+180*MS
                       and e.get("end_ms", 0)*MS > start-180*MS for e in events)):
            continue
        track[start:stop] += clip[:, None]*np.sqrt([1.-pan, 1.+pan])
        mark = row["silent_action"]
        mark.update(status="mixed", start_ms=round(start/MS), end_ms=round(stop/MS))
        events.append(dict(line=row["line"], when="silent_action", actor=mark["actor"],
                           silent_action=mark["kind"], start_ms=mark["start_ms"], end_ms=mark["end_ms"], pan=pan))
        used.add(row["scene"])
        last = stop
