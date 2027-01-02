"""Studio perspective shaping, room reflections, and conservative voice corrections."""

import numpy as np

import radio_motion
import radio_contrast
import radio_phrasing
import radio_space
import radio_shared_room
import radio_shared_sound
import radio_reassure
import radio_soundscape
import radio_startle
import radio_contact_reply
import radio_timbre
import radio_mic_balance
from radio_listen import analyze, distance
from radio_score import SR, place_source
from radio_voice import profile, difference

AMBIENCE_TO_SPACE = {
    "room": "wood_room",
    "station": "stone_corridor",
    "rain": "exterior_open",
    "harbor": "harbor_open",
}

# Distinct stereo early-reflection tap profiles: (delay_seconds, left_gain, right_gain)
SPACE_TAPS = {
    "hearing_room": (
        (0.015, 0.075, 0.044),
        (0.026, 0.043, 0.085),
        (0.043, -0.050, 0.034),
        (0.062, 0.034, -0.040),
    ),
    "wood_room": (
        (0.009, 0.075, 0.038),
        (0.016, 0.034, 0.072),
        (0.024, -0.042, 0.026),
        (0.033, 0.022, -0.035),
    ),
    "stone_corridor": (
        (0.016, 0.105, 0.062),
        (0.029, 0.058, 0.098),
        (0.047, -0.064, 0.052),
        (0.068, 0.042, -0.054),
        (0.092, -0.028, 0.031),
    ),
    "exterior_open": (
        (0.034, 0.052, 0.042),
        (0.058, -0.020, 0.024),
    ),
    "harbor_open": (
        (0.054, 0.044, 0.050),
        (0.086, 0.025, -0.022),
    ),
    "small_cabin": (
        (0.004, 0.068, 0.048),
        (0.008, 0.042, 0.065),
        (0.013, -0.034, -0.028),
    ),
    "telephone": (
        (0.005, 0.024, 0.024),
    ),
}

SPACE_LPF_HZ = {
    "wood_room": 4200.0,
    "stone_corridor": 6200.0,
    "exterior_open": 3600.0,
    "harbor_open": 3200.0,
    "small_cabin": 3000.0,
    "telephone": 3100.0,
}

_PARSELMOUTH_WARNED = False


def resolve_space(row):
    """Map explicit scene.space or infer physical acoustic space from ambience."""
    if row.get("mode", "scene") in ("narration", "inner"):
        return "none"
    if row.get("_hearing"):
        return "hearing_room"
    explicit = row.get("space")
    if explicit in SPACE_TAPS or explicit == "none":
        return explicit
    return AMBIENCE_TO_SPACE.get(row.get("ambience"), "wood_room")


def local_references(rows):
    """A median avoids picking the most expressive or unusually quiet opening line."""
    groups = {}
    for r in rows:
        m = r["measure"]
        if (
            r["boundary"] != "tahmini" and not r.get("_overlap")
            and not radio_timbre.expressive(r)
            and m
            and "pitch" in m
            and m["level"] > -39
            and m["silence_s"] <= 1.9
            and r["words"] >= 3
        ):
            groups.setdefault((r["name"], r["mode"]), []).append(m)
    return {key: ref for key, v in groups.items() if (ref := profile(v))}


def shift_pitch(w, step):
    # Pitch-synchronous overlap-add keeps the original duration and formants.
    global _PARSELMOUTH_WARNED
    try:
        import parselmouth as pm
        from parselmouth.praat import call
    except ImportError:
        if not _PARSELMOUTH_WARNED:
            print("Uyarı: praat-parselmouth bulunamadı; perde düzeltmesi atlanıyor.", flush=True)
            _PARSELMOUTH_WARNED = True
        return None

    pad = SR // 10
    snd = pm.Sound(np.pad(w, pad), SR)
    try:
        obj = call(snd, "To Manipulation", 0.01, 70.0, 350.0)
        tier = call(obj, "Extract pitch tier")
        call(tier, "Multiply frequencies", 0, snd.duration, 2 ** (step / 12))
        call([tier, obj], "Replace pitch tier")
        result = call(obj, "Get resynthesis (overlap-add)").values[0][pad : pad + len(w)]
    except pm.PraatError:
        return None
    if result.shape != w.shape or not np.isfinite(result).all() or np.max(abs(result)) < 1e-5:
        return None
    return result


def match(w, measured, target, *, protect_delivery=False):
    # Preserve inflection. Do not try to move an octave error or recast a different speaker.
    p, c = difference(target, measured)
    step = 0.0
    corrected = w
    if not protect_delivery and 1.1 < abs(p) <= 5.5 and c < 5:
        shift = -np.sign(p) * min(1.35, 0.43 * (abs(p) - 0.9))
        candidate = shift_pitch(w, shift)
        if candidate is not None:
            corrected, step = candidate, float(shift)
    limit = .85 if protect_delivery else 1.85
    gains = np.clip(0.48 * np.subtract(target["color"], measured["color"]), -limit, limit)
    result = radio_timbre.equalize(corrected, w, gains)
    return result, {"semitones": round(step, 2), "eq_db": gains.round(2).tolist()}


def _fft_eq(signal, knots_hz, gains_db):
    n = len(signal)
    if n < 8:
        return signal.copy()
    pad = min(512, n)
    padded = np.pad(signal, (pad, pad), mode="constant")
    n_fft = 1 << len(padded).bit_length()
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    eq_db = np.interp(np.log(np.maximum(12.0, freqs)), np.log(knots_hz), gains_db)
    response = 10.0 ** (eq_db / 20.0)
    response[0] = 0.0
    filtered = np.fft.irfft(np.fft.rfft(padded, n_fft) * response, n_fft)[pad : pad + n]
    return filtered


def shape_perspective(w, mode, space="wood_room"):
    """Apply close-mic 1st-person EQ (75 Hz HPF + warmth) vs physical scene EQ (120 Hz HPF + presence)."""
    if mode in ("narration", "inner"):
        # 75 Hz HPF (zero boost <75 Hz), +1.8 dB @ 150 Hz proximity, -0.9 dB @ 2.9 kHz, +1.1 dB @ 9.5 kHz air.
        knots = [18.0, 42.0, 75.0, 96.0, 150.0, 230.0, 420.0, 1400.0, 2900.0, 5200.0, 9500.0, 11600.0]
        gains = [-26.0, -13.0, -3.0, 0.0, 1.8, 1.35, 0.0, 0.0, -0.9, 0.0, 1.1, 0.4]
        return _fft_eq(w, knots, gains)
    if space == "telephone":
        # 320-3300 Hz handset bandpass + mild transducer saturation.
        knots = [40.0, 160.0, 320.0, 550.0, 1200.0, 2200.0, 3300.0, 4800.0, 8000.0, 11500.0]
        gains = [-36.0, -18.0, -3.0, 0.4, 1.8, 2.2, -3.0, -18.0, -34.0, -40.0]
        band = _fft_eq(w, knots, gains)
        return np.tanh(1.35 * band) / 1.18
    # Scene dialogue: 120 Hz HPF pulls speaker off close-mic into room/street, +1.4 dB @ 2.8 kHz presence.
    knots = [20.0, 60.0, 120.0, 195.0, 900.0, 2800.0, 5400.0, 9500.0, 11600.0]
    gains = [-28.0, -14.5, -3.0, 0.0, 0.15, 1.4, 0.35, -1.1, -2.5]
    return _fft_eq(w, knots, gains)


def _damp_reflections(w, cutoff_hz):
    knots = [25.0, 110.0, cutoff_hz * 0.65, cutoff_hz, min(11500.0, cutoff_hz * 1.85), 11800.0]
    gains = [-12.0, 0.0, 0.0, -3.0, -14.0, -24.0]
    return _fft_eq(w, knots, gains)


def phrase_dynamics(shaped, row):
    """Follow the actor across a phrase, without time or pitch processing."""
    if row.get("_phrasing") and row.get("mode") == "scene" and not row.get("_overlap"):
        return radio_phrasing.shape(shaped, row, SR)
    if (row.get("emotion_arc") or row.get("face_reaction") or row.get("averted_gaze")
            or row.get("rethink") or row.get("affection")):
        return shaped
    beat = row.get("acting")
    if not beat or beat.get("source") == "exchange" or row.get("mode") != "scene" or row.get("_overlap"):
        return shaped
    # Only the dry channel is marked for this pass. Estimate a single spoken
    # span, never gate individual syllables or turn up the space between them.
    frame = SR // 50
    n = len(shaped) // frame
    if n < 10:
        return shaped
    power = np.mean(shaped[:n*frame].reshape(n, frame)**2, axis=1)
    active = np.flatnonzero(power > max(1e-5, float(power.max()) * .007))
    if len(active) < 6:
        return shaped
    a = int(active[0]) * frame
    b = (int(active[-1]) + 1) * frame
    kind, stage = beat["emotion"], beat["stage"]
    soft = kind in ("shame", "sorrow", "doubt")
    start, end = {
        "held": (-1.20, -.55),
        "begin": ((-.85, -.20) if soft else (-.25, .55)),
        "carry": ((-.40, -.20) if soft else (.30, .15)),
        "rise": ((-.20, .65) if kind == "worry" else (.20, 1.35)),
        "peak": (1.65, 1.00),
        "release": ((-.95, .20) if soft else (.45, -.65)),
    }[stage]
    # Ease out of this character's previous delivery, not the other actor's.
    if stage not in ("peak", "release", "held"):
        origin = beat.get("from_emotion")
        previous = beat.get("from_stage")
        if previous == "peak":
            start = 1.0
        elif previous == "held":
            start = -.55
        elif previous == "rise":
            start = .65 if (origin or kind) == "worry" else 1.15
        elif origin:
            start = -.65 if origin in ("shame", "sorrow", "doubt") else .45
    strength = beat.get("strength", 1.)
    start, end = start*strength, end*strength
    memory = beat.get("emotional_memory")
    if row.get("_intentional") and (memory or beat.get("source") in ("comfort", "warning")
                                    or beat.get("unresolved") or beat.get("scene_feeling")):
        return shaped
    if beat.get("scene_feeling"):
        # Return to neutral within the utterance, preserving the actor's pitch.
        start, end = (-.55 if soft else .65)*strength, 0.
    elif beat.get("source") == "comfort":
        # Acknowledge the reassurance, but do not resolve the scene.
        start, end = .55*strength, -.25*strength
    elif beat.get("source") == "warning":
        start, end = .15, 1.05
    elif memory and memory["phase"] == "return" and stage == "carry":
        # Let the feeling return gently. Never stack another envelope or change pitch.
        start, end = ((-.55, -.12) if soft else (.40, .10))
        start, end = start*strength, end*strength
    elif beat.get("unresolved") and stage == "carry":
        end = (-.40 if soft else .50)*strength
    if start * row.get("_onset_db", 0) > 0:
        start = 0.  # The response pass already expressed this onset.
    # Leave extra margin for an uncertain joint-take boundary and strong peaks.
    scale = .72 if row.get("boundary") == "tahmini" else 1.
    headroom = max(0., 20*np.log10(.93 / max(.001, float(np.max(np.abs(shaped))))))
    start, end = (float(min(scale*x, headroom)) for x in (start, end))
    beat["gain_db"] = [round(start, 2), round(end, 2)]
    # One slow curve across the line. Enter and leave the curve at unity.
    pad = SR // 12
    lo, hi = max(0, a-pad), min(len(shaped), b+pad)
    t = np.arange(lo, hi)
    position = .5 - .5*np.cos(np.pi*np.clip((t-a)/(b-a), 0, 1))
    ramp = np.sin(.5*np.pi*np.clip(np.minimum(t-lo, hi-1-t)/pad, 0, 1))**2
    out = shaped.copy()
    out[lo:hi] *= 10**((start+(end-start)*position)*ramp/20)
    return out


def share_overlap(env, spans, index, *, suffix=""):
    """Weight the two treatments of a shared mono region once in total."""
    start, end = "start"+suffix, "end"+suffix
    item = spans[index]
    if index:
        n = min(len(env), spans[index-1][end] - item[start])
        if n > 0:
            env[:n] *= .5 - .5*np.cos(np.linspace(0, np.pi, n))
    if index + 1 < len(spans):
        n = min(len(env), item[end] - spans[index+1][start])
        if n > 0:
            env[-n:] *= .5 + .5*np.cos(np.linspace(0, np.pi, n))


def _room_sends(source, space, motion, frames):
    """Split only the reflection send, so the old room can decay over the new one."""
    adjacent = motion.get("adjoining_space")
    if not adjacent:
        yield space, source
    elif motion["kind"] == "next_room":
        yield adjacent, source
    else:
        share = radio_motion.room_fraction(motion, frames)
        yield space, source * (1.-share)
        yield adjacent, source * share


def _moving_voice(shaped, depth, off, wall):
    """Keep the power sent into the room steadier than the sound aimed at the listener."""
    # A turn softens consonants gently on the direct path. The room still
    # receives sound from the mouth, including when it points away.
    softer = _fft_eq(shaped, [20., 850., 2200., 4500., 8600., 11500.],
                     [0., 0., -.85, -2.5, -4.6, -4.9])
    far = np.maximum(0., depth)
    shade = np.clip((.88*off + .43*far)*(1.-.52*wall), 0., 1.)
    direct = shaped + (softer-shaped)*shade
    # A step close to the listener matters more than the same step far away.
    # Limit the combined loss at the back of the room, especially behind a door.
    radius = np.maximum(.76, 1.+.84*depth)
    gain = np.maximum(.39, 10**((-2.45*off - 2.7*wall)/20.) / radius)
    send = (1.+.56*far+.14*off)*(1.-.23*wall)*(1.-.46*np.maximum(0., -depth))
    return direct, gain, send


def floor_gain(voice, frames, turn):
    """Let the accent pass to the other actor without erasing a weak final syllable."""
    leaving = turn["role"] == "leave"
    level = np.abs(voice)
    audible = np.flatnonzero(level > max(.012, float(level.max(initial=0))*.055))
    if not len(audible) or audible[-1]-audible[0] < .32*SR:
        return 1.
    edge = audible[-1] if leaving else audible[0]
    distance = edge-frames if leaving else frames-edge
    # Don't make an already quiet ending quieter or accent an emphatic onset twice.
    segment = level[(distance >= 0) & (distance < .105*SR)]
    ratio = np.mean(segment**2)/max(1e-8, np.mean(level[audible[0]:audible[-1]]**2))
    if (leaving and ratio < .30) or (not leaving and ratio > 1.5):
        return 1.
    depth = {"take_floor": (-1.25, .25), "eager": (-.8, .55), "finish": (-.4, .30)}[turn["kind"]]
    width = min(.26*SR, .40*(audible[-1]-audible[0]))
    window = np.cos(np.clip(distance/width, 0., 1.)*np.pi/2)**2
    return 10**(depth[0 if leaving else 1]*window/20)


def direct(stereo, rows, locked, *, dry=False, deesser=None, identity_checks=(), cast_targets=None):
    """Shape perspective and acoustic space onto a fresh stereo buffer without inter-line reflection bleed."""
    refs = {**local_references(rows), **locked}
    levels = radio_timbre.levels(stereo, rows) if dry else {}
    guides = radio_timbre.scene_guides(rows, refs) if dry else {}
    if dry:
        radio_contrast.plan(stereo, rows, refs)
    positions = {}
    casts = {}
    previous = {}
    if dry:
        for item in rows:
            casts.setdefault(item["group"], set()).add((item["name"], item["mode"]))
    out = stereo.astype(np.float64, copy=True)
    cast_targets = cast_targets or {}
    paired = {h[k] for h in identity_checks if h["kind"] == "color" for k in ("anchor", "line")}

    def prepare(index):
        row = rows[index]
        key = row["name"], row["mode"]
        a, b = max(0, row["start_frame"]), min(len(stereo), row["end_frame"])
        mono = stereo[a:b].mean(axis=1, dtype=np.float64)
        if (row.get("_review_voice") or (row.get("correction") or {}).get("reference") in ("diyalog", "sahneler arası")
                or (index in cast_targets and cast_targets[index] is None)):
            return mono
        targets = refs
        if row["boundary"] == "tahmini":
            cast = casts[row["group"]]
            targets = {k: refs[k] for k in cast} if cast <= refs.keys() else {}
        guide = guides.get(row.get("line"))
        spoken, changes = radio_timbre.align(mono, row, targets, shift_pitch, guide=guide)
        spoken, changes = radio_timbre.follow(spoken, row, targets.get(key), levels.get(key), changes, shift_pitch)
        if changes:
            row["correction"] = {**changes, "reference": "seri" if key in locked else "bölüm"}
            if guide is not None:
                row["correction"].update(reference="sahne", anchor_line=guide["line"])
        if (cast_targets.get(index) is not None and row["line"] not in paired
                and not (changes or {}).get("semitones")
                and not (changes or {}).get("sections")
                and max(map(abs, (changes or {}).get("eq_db", ())), default=0.) <= 1.0):
            import radio_cast_guard
            spoken, db = radio_cast_guard.refine(spoken, cast_targets[index], _fft_eq)
            if db:
                row["cast_eq_db"] = db
        return spoken

    # Prepare only flagged neighbours ahead of time. Keep the rest of the episode streaming.
    prepared = radio_mic_balance.match(rows, identity_checks, prepare, _fft_eq) if dry else {}
    for index, row in enumerate(rows):
        mode = row.get("mode", "scene")
        name = row["name"]
        key = (name, mode)
        if mode == "scene":
            positions.setdefault(name, radio_motion.SEATS[len(positions) % len(radio_motion.SEATS)])

        a = max(0, int(row.get("start_frame", 0)))
        b = min(len(stereo), int(row.get("end_frame", len(stereo))))
        if b - a < 8:
            continue

        # Always read from the untouched input stereo so earlier reflections never feed PSOLA or EQ.
        m = row.get("measure")
        if dry:
            spoken = prepared.pop(index) if index in prepared else prepare(index)
        else:
            spoken = stereo[a:b].mean(axis=1, dtype=np.float64)
        if dry:
            # Compare consecutive performances of this actor after treatment, before
            # a room, a change of distance or music can colour the measurement.
            if (row["boundary"] in ("tek", "ayrı") and not row.get("_overlap")
                    and not row.get("_intentional") and row.get("words", 0) >= 4 and "line" in row):
                check = analyze(spoken, row["words"])
                if check and "pitch" in check and check["level"] > -39 and check["silence_s"] < 1.9:
                    row["_final_voice"] = check
                    if key in previous:
                        other, first = previous[key]
                        if other["group"] != row["group"]:
                            jump = distance(first, check) + .35*abs(first["level"]-check["level"])
                            row["_join"] = (other["line"], float(jump))
                    previous[key] = row, check
        elif (not row.get("_overlap") and row.get("boundary") != "tahmini"
                and key in refs and m and "pitch" in m and m["level"] > -39):
            expressive = (bool(row.get("physical_beat"))
                          or (row.get("acting") or {}).get("stage") in ("peak", "rise", "release"))
            spoken, changes = match(spoken, m, refs[key], protect_delivery=expressive)
            row["correction"] = {**changes, "reference": "seri" if key in locked else "bölüm"}

        space = resolve_space(row)
        shaped = shape_perspective(spoken, mode, space)
        contrast = row.get("dialogue_contrast") if dry else None
        if contrast:
            shaped = radio_contrast.shape(shaped, row)
        if dry and deesser is not None and space != "telephone":
            shaped = deesser.process(shaped, row)
        shaped = phrase_dynamics(shaped, row)
        if dry and row.get("ambient_voice"):
            shaped = shaped * radio_soundscape.voice_gain(row)

        t = np.arange(len(spoken), dtype=np.float64)
        ramp = max(1.0, min(0.035 * SR, len(spoken) / 4.0))
        env = np.sin(np.clip(np.minimum(t, (len(spoken) - 1) - t) / ramp, 0.0, 1.0) * (np.pi / 2.0)) ** 2
        if row.get("_overlap"):
            share_overlap(env, rows, index, suffix="_frame")

        wet_gain = dry_gain = 1.
        reflected = None
        located = (mode == "scene" and space not in ("none", "telephone") and
                   "_seat" in row and not row.get("_overlap"))
        pan = 0.
        room = row.get("shared_room") if dry else None
        location = row.get("location_mic") if dry and located else None
        # A short gesture lives on top of the stationary microphone balance.
        # Keep the same room and azimuth before it begins and after it ends.
        gesture = (row.get("motion") or {}).get("body_action")
        if (mode == "scene" and ((row.get("motion") and not gesture) or room)
                and space not in ("none", "telephone") and not row.get("_overlap")):
            if row.get("motion") and not gesture:
                pan, depth, off = radio_motion.voice_curve(row, t)
            else:
                pan, depth, off = row.get("_seat", positions.get(name, 0.)), 0., 0.
            if room:
                depth = radio_shared_room.microphone(row, depth)
            # Short proximity boost in the lower mids. Keep the consonant band,
            # fundamental frequency and duration independent of the movement.
            if np.min(depth) < -.12:
                close = _fft_eq(shaped, [20., 90., 175., 300., 600., 1600., 11800.],
                                [0., .5, 1.55, 1.0, .3, 0., 0.])
                shaped += (close-shaped) * np.clip((-depth-.12)/.38, 0., 1.)
            wall = 0.
            if row.get("motion") and (row["motion"]["kind"] in radio_motion.ROOM_MOVES or row["motion"].get("from_room")):
                barrier = _fft_eq(shaped, [30., 320., 950., 2300., 4700., 11800.], [0., .8, 0., -2.4, -7., -11.])
                obstruction = radio_motion.obstruction(row, t)
                shaped += obstruction * (barrier-shaped)
                if row.get("projection") or row["motion"].get("spatial"):
                    wall = obstruction
            if (row.get("motion") or {}).get("spatial") and not gesture:
                reflected = shaped
                shaped, dry_gain, wet_gain = _moving_voice(shaped, depth, off, wall)
            else:
                # Earlier episodes retain their original off-axis and room balance.
                softer = _fft_eq(shaped, [20., 850., 2600., 5300., 11500.], [0., 0., -.7, -2.3, -3.6])
                shaped += (softer-shaped) * np.clip(.58*off + .55*depth, 0., 1.)
                dry_gain = 10 ** ((-4.05*depth - .65*off)/20)
                wet_gain = 1. + .48*depth + .12*off
                if (row.get("motion") or {}).get("kind") in radio_motion.GESTURES:
                    dry_gain *= 10**(-1.45*off/20.)
                if located and space in radio_space.ROOMS:
                    wet_gain += .32*np.maximum(depth, 0.) + .10*off
                if row.get("projection"):
                    dry_gain *= 10**(-2.7*wall/20.)
                    wet_gain *= (1.-.23*wall)*(1.-.44*np.maximum(-depth, 0.))
        elif location:
            pan = row["_seat"]
        elif mode == "scene":
            pan = row.get("_seat", positions.get(name, 0.0)) * (0.65 if row.get("boundary") == "tahmini" else 1.0)
        if location or gesture:
            # Actors face each other slightly off the microphone axis. Leave
            # the room send bright and keep the existing distance on shared rooms.
            reflected = shaped
            if gesture:
                pan, depth, off = radio_motion.voice_curve(row, t)
            else:
                depth, off = (0. if room else location["depth"]), .34
            shaped, gain, send = _moving_voice(shaped, depth, off, 0.)
            dry_gain *= gain
            wet_gain *= send
        if (dry and "_attention" in row and not row.get("_overlap") and not row.get("_directed_motion")
                and (row.get("motion") or {}).get("kind") in (None, "still")
                and (row["boundary"] != "tahmini" or row["reaction"].get("cut"))):
            pan, facing = radio_startle.turn(row, t, pan)
            dry_gain = dry_gain*facing
        if dry and row.get("sound_support"):
            dry_gain = dry_gain*radio_reassure.gain(row, t, spoken)
        elif (dry and row.get("sound_reply") and not row.get("_overlap")
              and (radio_shared_sound.clear_turn(rows, index) if row["sound_reply"].get("alongside")
                   else row["boundary"] in ("tek", "ayrı"))):
            dry_gain = dry_gain*radio_startle.reply_gain(row, t)
        if contrast and (row.get("motion") or {}).get("kind") not in radio_motion.GESTURES:
            pan = contrast["pan"]
        if dry and row.get("contact_response") and not contrast and not row.get("_overlap"):
            pan, facing = radio_contact_reply.facing(row, t, pan)
            dry_gain = dry_gain*facing
        elif dry and row.get("floor_turn") and not contrast and not row.get("_overlap"):
            dry_gain = dry_gain*floor_gain(spoken, t, row["floor_turn"])
        placed = place_source(shaped * dry_gain, pan, directional=located)
        out[a:b] += env[:, None] * (placed - stereo[a:b])

        if mode != "scene" or space == "none":
            continue

        limit = b + round(.45*SR)
        for following in rows[index+1:]:
            if following["start_frame"] >= limit:
                break
            if room:
                if (following.get("shared_room") or {}).get("first_line") != room["first_line"]:
                    limit = max(b, following["start_frame"])
                    break
                continue
            if (following.get("mode") != "scene" or following.get("scene") != row.get("scene")
                    or resolve_space(following) != space):
                limit = min(limit, max(b, following["start_frame"]) + round(.08*SR))
                break
        motion = (row.get("motion") or {}) if dry and located else {}
        room_voice = shaped if reflected is None else reflected
        bounded = (row.get("_limit_room") and space in radio_space.ROOMS) or location is not None
        if bounded:
            # One temporary stereo return per line. Keep earlier tails, music,
            # effects and the direct voice out of the limiter.
            bus = np.zeros((min(len(out), limit)-a, 2), dtype=np.float64)
            start, stop = 0, len(bus)
        else:
            bus, start, stop = out, a, limit
        for acoustic, send in _room_sends(room_voice * env * wet_gain, space, motion, t):
            wet_source = _damp_reflections(send, SPACE_LPF_HZ.get(acoustic, 4200.0))
            radio_space.reflect(bus, start, wet_source, acoustic, stop=stop, shared_scale=room and room["return_scale"])
            taps = SPACE_TAPS.get(acoustic, SPACE_TAPS["wood_room"])
            if location and acoustic in ("exterior_open", "harbor_open"):
                # Short ground path, then a faint lateral arrival from the
                # platform canopy. No long, enclosed-room tail outdoors.
                taps = ((.005, .052, .048), (.012, -.013, .017))
                if row.get("ambience") == "station":
                    taps += ((.019, .019, .031), (.024, .017, -.009))
            for index_tap, (delay_s, left_g, right_g) in enumerate(taps):
                at = start + round(delay_s * SR)
                if at >= len(bus):
                    continue
                n = min(len(bus) - at, stop - at, len(wet_source))
                if n > 0:
                    bus[at : at + n] += wet_source[:n, None] * np.array([left_g, right_g], dtype=np.float64)
                    if located and acoustic in radio_space.ROOMS and index_tap < 2:
                        # Near wall first, opposite wall second. Use the position
                        # when the sound was emitted, even while crossing centre.
                        bias = (.032 if index_tap == 0 else -.024)
                        side = (wet_source * pan)[:n] * bias
                        bus[at:at+n, 0] -= side
                        bus[at:at+n, 1] += side
        if bounded:
            row["room_return"] = radio_space.limit_voice_return(bus, placed * env[:, None])
            out[a:a+len(bus)] += bus

    stereo[:] = out.astype(stereo.dtype, copy=False)
    return [
        {"name": key[0], "mode": key[1], "source": "seri" if key in locked else "bölüm", **ref}
        for key, ref in refs.items()
    ]
