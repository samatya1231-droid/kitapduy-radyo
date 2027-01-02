"""Remix an approved episode, without model calls or API keys."""

import argparse
import copy
import hashlib
import json
import math
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from radio_profiles import (
    DURING_CONTINUOUS_EVENTS,
    EVENTS,
    THEMES,
    apply_production_cues,
    validate_production_settings,
)
import radio_score as _rs
import radio_actions
import radio_alignment
import radio_joint
import radio_scene_flow
import radio_prosody
import radio_reply_detail
import radio_ensemble
import radio_dialogue_levels
import radio_perception
import radio_chamber
import radio_cinema
from radio_final import FinalCheck
import radio_repair
import radio_review
import radio_clarity
import radio_door
import radio_context
import radio_entry
import radio_dynamics
import radio_drama
import radio_diction
import radio_director
import radio_emotion
import radio_genre
import radio_physical
import radio_distance
from radio_distance import linked_stage as linked_stage  # Preserve the studio's public import.
import radio_tension
import radio_influence
import radio_subtext_pairs
import radio_misread
import radio_lingering
import radio_smalltalk
import radio_preparation
import radio_silent
import radio_breath
import radio_declick
import radio_deesser
import radio_deplosive
import radio_phrasing
import radio_smile
import radio_timbre
import radio_contacts
import radio_foley
import radio_environment
import radio_focus
import radio_line_arc
import radio_face
import radio_affection
import radio_outburst
import radio_props
import radio_prop_steps
import radio_cue_timing
import radio_prop_space
import radio_motion
import radio_pronunciation
import radio_quality
import radio_rhythm
import radio_rethink
import radio_confessor
import radio_listener
import radio_interplay
import radio_reply_mix
import radio_shared_room
import radio_soundscape
import radio_window
import radio_gesture
import radio_interaction
import radio_startle
import radio_shared_sound
import radio_reassure
import radio_contact_reply
import radio_delivery
import radio_space
import radio_staging
import radio_story_music
import radio_transitions
from radio_score import (
    SR,
    TARGET_RMS,
    apply_space_to_sfx,
    effect as effect,
    lay,
    load_music_stem,
    load_sfx_sample,
    motif,
    seed,
    vary_sfx,
)
from radio_listen import analyze, review, split_turns
from radio_tone import AMBIENCE_TO_SPACE, direct, local_references, resolve_space, share_overlap
from radio_voice import read_profiles
from radio_player import player

AUDIO_DIR = Path(__file__).resolve().parent / "audio"
AMBIENCE = {"room", "rain", "station", "harbor"}
CUE_TAIL = {"bell": 0.86, "knock": 0.18, "footsteps": 0.21, "paper": 0.18}
CONTINUOUS_EVENTS = {"clock", "fire", "wind", "waves", "train", "elevator_ride"}
DURING_CONTINUOUS = frozenset(DURING_CONTINUOUS_EVENTS)
MUSIC_MODES = ("none", "drone", "pulse", "theme", "tension")
MUSIC_CUES = ("none", "sting_bridge", "sting_reveal", "theme_enter", "cut_to_silence")


def write(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _demux_args(path):
    fmt = {".mp3": "mp3", ".flac": "flac", ".wav": "wav"}.get(Path(path).suffix.lower())
    return ["-f", fmt] if fmt else []


def audio(path):
    process = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            *_demux_args(path),
            "-i",
            str(path),
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-f",
            "f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    return np.frombuffer(process.stdout, "<f4").reshape(-1, 2).copy()


def mono_audio(path):
    process = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            *_demux_args(path),
            "-i",
            str(path),
            "-ar",
            str(SR),
            "-ac",
            "1",
            "-f",
            "f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    return np.frombuffer(process.stdout, "<f4").copy()


def export(path, stereo):
    """Keep dynamics intact with a two-pass loudness target and measure the encoded copy."""
    with TemporaryDirectory(dir=path.parent) as work:
        temp = Path(work) / "stereo.pcm"
        stereo.astype("<f4", copy=False).tofile(temp)
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-y",
            "-f",
            "f32le",
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-i",
            str(temp),
        ]
        target = "loudnorm=I=-16:TP=-2:LRA=11"

        def measure(args):
            log = subprocess.run(
                [*args, "-af", target + ":print_format=json", "-f", "null", "-"],
                check=True,
                capture_output=True,
            ).stderr.decode("utf8", "replace")
            return json.loads(log[log.rindex("{") : log.rindex("}") + 1])

        stats = measure(cmd)
        values = {
            "measured_I": "input_i",
            "measured_TP": "input_tp",
            "measured_LRA": "input_lra",
            "measured_thresh": "input_thresh",
            "offset": "target_offset",
        }
        if not all(math.isfinite(float(stats[v])) for v in values.values()):
            raise ValueError("Miks düzeyini ölçmek için temiz bir kayıt gerekli.")
        chain = target + ":linear=true" + "".join(f":{k}={float(stats[v])}" for k, v in values.items())
        subprocess.run(
            [
                *cmd,
                "-v",
                "error",
                "-af",
                chain,
                "-ar",
                "48000",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "224k",
                "-metadata",
                "artist=KitapDuy Radyo Tiyatrosu",
                str(path),
            ],
            check=True,
        )
        result = measure(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path)])
        return {"LUFS": float(result["input_i"]), "dBTP": float(result["input_tp"])}


def reviewed_turns(meta, signal):
    """Use listened handoffs only on their original dry take, never on a later recording."""
    notes = json.loads((Path(__file__).parent/"mixes"/"turns.json").read_text(encoding="utf8"))
    matched = []
    for note in notes.get(meta.get("script_sha256"), ()):
        if not 1 <= note["take"] <= len(meta["takes"]):
            continue
        take = meta["takes"][note["take"]-1]
        if take.get("bounds") or take.get("word_frames") or len(note["cuts_ms"]) != take["count"]-1:
            continue
        a,b = take["start"], take["end"]
        chunk = signal[a:b]
        if hashlib.sha256(np.rint(chunk*32768).astype("<i2").tobytes()).hexdigest() != note["pcm"]:
            continue
        cuts = [a, *(a+24*t for t in note["cuts_ms"]), b]
        if any(v-u < .25*SR for u,v in zip(cuts, cuts[1:])):
            continue
        if any(np.std(signal[c-480:c+480]) >= .004 for c in cuts[1:-1]):
            continue
        take["bounds"] = [[u,v] for u,v in zip(cuts, cuts[1:])]
        matched.append(note["take"])
    return matched


def timeline(script, meta, signal):
    """Map every spoken line to the base recording, preserving exact spans when available."""
    lines = [x for scene in script["scenes"] for x in scene["lines"]]
    rows, prev_start, prev_end = [], 0, 0
    max_overlap = round(0.25 * SR)
    if meta["sample_rate"] != SR:
        raise ValueError("Zaman çizelgesi 24 kHz olmalı.")
    for k, take in enumerate(meta["takes"], 1):
        count = take["count"]
        group = lines[len(rows) : len(rows) + count]
        min_start = 0 if k == 1 else max(prev_start, prev_end - max_overlap)
        if (
            not 1 <= count <= 6
            or count != len(group)
            or not min_start <= take["start"] < take["end"] <= len(signal)
        ):
            raise ValueError("Kayıt aralığı sesle eşleşmiyor.")
        prev_start, prev_end = take["start"], take["end"]
        scene_cfg = script["scenes"][take["scene"] - 1]
        scene_space = scene_cfg.get("space") or AMBIENCE_TO_SPACE.get(scene_cfg.get("ambience", "none"))
        scene_music_mode = scene_cfg.get("music_mode")
        if scene_music_mode is not None and scene_music_mode not in MUSIC_MODES:
            raise ValueError("Sahne müzik kipi geçersiz.")
        marks = radio_alignment.turn_frames(take, group)
        parts = split_turns(signal, take, group)
        seams = {}
        dialogue = None
        onsite = script.get("location_style") == radio_soundscape.LOCATION_STYLE
        if (script.get("reunion_style") == radio_affection.REUNION_STYLE and count > 1
                and not take.get("bounds") and "word_frames" not in take
                and any((line.get("affection") or {}).get("moment") == "recognition" for line in group)):
            start, end = take["start"], take["end"]
            cuts = radio_joint.name_pauses(signal[start:end], group)
            if cuts:
                if onsite:
                    dialogue = cuts
                edges = [start, *(start+cut for cut in cuts), end]
                parts = [(a, b, "tahmini") for a, b in zip(edges, edges[1:])]
        elif (count > 1
              and not take.get("bounds") and "word_frames" not in take
              and (onsite
                   or (script.get("dialogue_timing_style") == radio_rethink.TIMING_STYLE
                       and any((line.get("rethink") or {}).get("kind") in
                               (*radio_rethink.REMORSE, *radio_rethink.APOLOGY_REPLIES) for line in group)))):
            start, end = take["start"], take["end"]
            dialogue = radio_joint.dialogue_pauses(signal[start:end], group)
            restart = onsite and any((line.get("rethink") or {}).get("kind") in radio_perception.WITHDRAWALS
                                     for line in group)
            if dialogue and not restart:
                edges = [start, *(start+cut for cut in dialogue), end]
                parts = [(a, b, "tahmini") for a, b in zip(edges, edges[1:])]
        shared = (script.get("shared_sound_style") == radio_startle.SHARED_STYLE
                  and any((t.get("sound_reply") or {}).get("alongside") for t in group))
        if (count > 1 and not take.get("bounds") and all(marks)
                and (shared or (onsite and any(
                    not marks[i-1][-1][1] <= parts[i][0]-take["start"] <= marks[i][0][0]
                    for i in range(1, count))))):
            # An estimate inside a timed word would discard its actor's entire
            # clock. Move the analysis edges only, never split or edit the PCM.
            start, end = take["start"], take["end"]
            cuts = radio_joint.word_pauses(signal[start:end], group, marks)
            if cuts:
                # Even an accurate estimate needs a verified quiet handoff for
                # a listener to be audible during someone else's turn.
                if shared:
                    dialogue = cuts
                edges = [start, *(start+cut for cut in cuts), end]
                parts = [(a, b, "tahmini") for a, b in zip(edges, edges[1:])]
        if (script.get("attention_style") == radio_startle.ATTENTION_STYLE and count > 1
                and not take.get("bounds") and all(marks)):
            # A pause inside a sentence can attract the estimated change of speaker.
            # Repair only affected edges, using actual silence between approved words.
            for i in range(1, count):
                pair = group[i-1:i+1]
                # Check both sides of the speaking turn as well as the listener's
                # reply. A clause pause must not be mistaken for a change of actor.
                preparing = (script.get("preparation_style") == radio_preparation.STYLE and
                             any((t.get("reply_preparation") or {}).get("played") for t in group[i-1:i+2]))
                if not preparing and not any((t.get("sound_beat") or {}).get("cut")
                                             or (t.get("rethink") or {}).get("kind") in radio_confessor.INLINE
                                             for t in pair):
                    continue
                a, edge, quality = parts[i-1]
                _, b, _ = parts[i]
                left = take["start"]+marks[i-1][-1][1]
                right = take["start"]+marks[i][0][0]
                if left <= edge <= right and (not preparing or radio_rhythm.quiet_at(signal, a, b, edge)):
                    continue
                center = (left+right)//2
                if (a < left < right < b and radio_rhythm.quiet_at(signal, a, b, center)):
                    parts[i-1] = (a, center, quality)
                    parts[i] = (center, b, quality)
        if script.get("unsaid_style") == radio_perception.UNSAID_STYLE:
            for i in range(1, count):
                a, _, quality = parts[i-1]
                _, b, _ = parts[i]
                kind = (group[i-1].get("rethink") or {}).get("kind")
                if (quality != "tahmini" or kind not in radio_perception.WITHDRAWALS
                        or group[i-1].get("speaker") == group[i].get("speaker")):
                    continue
                # A silence before the second half of a line can easily be
                # mistaken for the next actor. Never use that gap as a reply.
                if "word_frames" in take and not marks[i]:
                    seams[i] = "uncertain"
                    continue
                seam = radio_joint.reply_seam(signal[a:b], group[i-1:i+1], marks[i-1:i+1], take["start"]-a)
                if not seam:
                    seams[i] = "uncertain"
                    continue
                pos, seams[i] = seam
                parts[i-1] = (a, a+pos, quality)
                parts[i] = (a+pos, b, quality)
        if not take.get("bounds") and not dialogue and "word_frames" not in take:
            for i in range(1, count):
                a, edge, quality = parts[i-1]
                _, b, _ = parts[i]
                if quality != "tahmini" or i in seams:
                    continue
                center = radio_joint.short_answer_edge(signal[a:b], group[i-1:i+1], edge-a)
                if center is not None:
                    parts[i-1] = a, a+center, quality
                    parts[i] = a+center, b, quality
                    seams[i] = "answer"
        for index, (line, (a, b, quality), timings) in enumerate(zip(group, parts, marks, strict=True)):
            n = len(line["text"].split())
            line_music_cue = line.get("music_cue") or "none"
            if line_music_cue not in MUSIC_CUES:
                raise ValueError("Replik müzik işareti geçersiz.")
            row = {
                "line": len(rows) + 1,
                "group": k,
                "scene": take["scene"],
                "name": line.get("character") or line.get("speaker", "N"),
                "mode": "narration" if line.get("speaker") == "N" else line.get("perspective", "scene"),
                "ambience": scene_cfg.get("ambience", "none"),
                "start_frame": a,
                "end_frame": b,
                "boundary": quality,
                "start_ms": round(1000 * a / SR),
                "end_ms": round(1000 * b / SR),
                "words": n,
                "measure": analyze(signal[a:b], n),
                "after": line.get("after", "none"),
                "before": line.get("before", "none"),
                "during": line.get("during", "none"),
                "music_cue": line_music_cue,
            }
            if index in seams:
                row["reply_alignment"] = seams[index]
            if dialogue and index and seams.get(index) != "uncertain":
                # A restart has its own resolver. Keep its timeline and
                # accept only edges in the same measured pause for staging.
                center = take["start"]+dialogue[index-1]
                low, high = sorted((a, center))
                if a == center or (high-low <= .35*SR and np.max(np.abs(signal[low:high+1])) < .007):
                    row["_dialogue_pause"] = True
            if scene_space:
                row["space"] = scene_space
            entry_kind = (take.get("quick_entry") or {}).get("kind")
            if line is group[0] and (
                    (script.get("spontaneous_style") == radio_interplay.SPONTANEOUS_STYLE
                     and entry_kind in radio_interplay.QUICK_MS)
                    or (script.get("overlap_style") == radio_interplay.OVERLAP_STYLE and entry_kind == "cut")):
                row["quick_entry"] = dict(take["quick_entry"])
                row["entrance"] = row["quick_entry"]["kind"]
            if timings:
                row["_word_frames"] = [[take["start"]+left-a, take["start"]+right-a] for left,right in timings]
            if scene_music_mode is not None:
                row["music_mode"] = scene_music_mode
            rows.append(row)
    if not rows or len(rows) != len(lines):
        raise ValueError("Kayıt ve replik sayısı uyuşmuyor.")
    return rows


def balance(base, takes, rows):
    # Gain changes occur across take boundaries, never mid-syllable.
    by_role = {}
    for r in rows:
        if r["measure"] and r["boundary"] != "tahmini" and r["words"] >= 4:
            by_role.setdefault(r["name"], []).append(r["measure"]["level"])
    centers = {k: float(np.median(v)) for k, v in by_role.items()}
    levels = []
    for a in takes:
        data = base[a["start"] : a["end"]].mean(axis=1)
        frames = max(1, min(len(data), SR // 10))
        power = (data[: len(data) // frames * frames].reshape(-1, frames) ** 2).mean(axis=1)
        active = power[power > max(1e-5, power.max() * 0.002)]
        levels.append(10 * math.log10(max(1e-9, active.mean())) if active.size else -90.0)
    center = float(np.median(levels))
    neutral = float(np.median(list(centers.values()))) if centers else 0.0
    cursor = 0
    for index, (t, level) in enumerate(zip(takes, levels)):
        name = rows[cursor]["name"]
        offset = (neutral - centers.get(name, neutral)) if t["count"] == 1 else 0.0
        change = np.clip(0.7 * (center - level) + 0.15 * offset, -3.0, 3.0)
        start, end = t["start"], t["end"]
        env = np.ones(end - start, dtype=np.float32)
        f = min(SR // 25, len(env) // 2)
        if f:
            env[:f] = np.linspace(0, 1, f)
            env[-f:] = env[:f][::-1]
        share_overlap(env, takes, index)
        base[start:end] *= (10 ** (env * change / 20))[:, None]
        cursor += t["count"]
    return {k: round(v, 2) for k, v in centers.items()}


def _load_before_cue(name):
    for cand in (
        AUDIO_DIR / "sfx" / f"{name}.flac",
        AUDIO_DIR / "sfx" / f"{name}.wav",
        AUDIO_DIR / f"{name}.wav",
    ):
        if cand.is_file():
            if cand.suffix.lower() == ".wav":
                with wave.open(str(cand), "rb") as wf:
                    if (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) == (SR, 1, 2):
                        return np.frombuffer(wf.readframes(wf.getnframes()), "<i2").astype(np.float32) / 32768.0
            return mono_audio(cand)
    if name in EVENTS and name != "none":
        return load_sfx_sample(name)
    raise ValueError(f"Bilinmeyen ses efekti: {name}")


def _render_ambience_mono(locations, changes=()):
    regions = []
    for name, frames in locations:
        if name not in AMBIENCE and name != "none":
            raise ValueError("Bilinmeyen ortam sesi.")
        if frames <= 0:
            continue
        if regions and regions[-1][0] == name:
            regions[-1][1] += frames
        else:
            regions.append([name, frames])
    total = sum(n for _, n in regions)
    if total <= 0 or (len(regions) == 1 and regions[0][0] == "none"):
        return np.zeros(max(0, total), dtype=np.float32)

    # The next clip begins at fade start and the previous ends at fade end.
    # Their overlap cancels exactly, even if the entire fade precedes the cut.
    planned = {c.cut: c for c in changes}
    early, late = [0], [0]
    cut = 0
    for a, b in zip(regions, regions[1:]):
        cut += a[1]
        if change := planned.get(cut):
            early.append(cut - change.start)
            late.append(change.end - cut)
        else:
            half = min(int(0.8 * SR), a[1] // 2, b[1] // 2)
            early.append(half)
            late.append(half)
    late.append(0)
    inputs, filters = [], []
    for i, (name, frames) in enumerate(regions):
        # The bundled nine-second recording contains an unrelated door slam
        # at 4.21 s. Join the quiet ends once and loop only the clean interval.
        clean = (name == "room" and digest(AUDIO_DIR/"room.flac") ==
                 "05f57e998d0f7c9f9249daf9b1cf8230b191d5ae04cfad6d574de64c4d956f4c")
        if name == "none":
            inputs.extend(["-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=mono"])
        elif clean:
            inputs.extend(["-i", str(AUDIO_DIR / "room.flac")])
        else:
            inputs.extend(["-stream_loop", "-1", "-i", str(AUDIO_DIR / (name + ".flac"))])
        size = frames + early[i] + late[i + 1]
        port = f"[{i}:a]"
        if clean:
            # 0.25–3.65 s and 5.35–8.75 s, with two 400 ms overlaps.
            filters.extend([f"{port}asplit=3[u{i}][v{i}][w{i}]",
                            f"[u{i}]atrim=start=0.65:end=3.65,asetpts=PTS-STARTPTS[x{i}]",
                            f"[v{i}]atrim=start=5.35:end=8.75,asetpts=PTS-STARTPTS[y{i}]",
                            f"[w{i}]atrim=start=0.25:end=0.65,asetpts=PTS-STARTPTS[z{i}]",
                            f"[x{i}][y{i}]acrossfade=d=0.4:c1=qsin:c2=qsin[xy{i}]",
                            f"[xy{i}][z{i}]acrossfade=d=0.4:c1=qsin:c2=qsin,aloop=loop=-1:size={6*SR}[clean{i}]"])
            port = f"[clean{i}]"
        filters.append(f"{port}atrim=end_sample={size},asetpts=N/SR/TB[b{i}]")
        if i == 0:
            bed = "[b0]"
        else:
            filters.append(f"{bed}[b{i}]acrossfade=ns={early[i]+late[i]}:c1=qsin:c2=qsin[blend{i}]")
            bed = f"[blend{i}]"
    fade = min(SR // 4, total // 2)
    filters.append(f"{bed}afade=t=in:ns={fade},afade=t=out:ss={total - fade}:ns={fade}[out]")
    proc = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-ac",
            "1",
            "-ar",
            str(SR),
            "-f",
            "f32le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    )
    mono = np.frombuffer(proc.stdout, "<f4").copy()
    if len(mono) < total:
        mono = np.pad(mono, (0, total - len(mono)))
    return mono[:total]


def _platform_air(base, locations, scenes, rows, gain):
    """Keep one stereo field through the whole platform conversation, including the pauses."""
    ranges = []
    start = 0
    for (bed, count), scene in zip(locations, scenes, strict=True):
        end = start+count
        if bed == "station" and scene.get("space") == "exterior_open" and count:
            if ranges and ranges[-1][1] == start:
                ranges[-1] = ranges[-1][0], end
            else:
                ranges.append((start, end))
        start = end
    if not ranges:
        return
    path = AUDIO_DIR / "platform.flac"
    if not path.is_file():
        return
    gain = gain.copy()
    radio_space.quieten(gain, rows)
    raw = audio(path)
    if len(raw) < 3*SR:
        return
    # Equal-power join away from the beginning. Render in bounded blocks.
    angle = np.linspace(0., np.pi/2, SR, dtype=np.float32)[:, None]
    raw[-SR:] = raw[-SR:]*np.cos(angle) + raw[:SR]*np.sin(angle)
    loop = raw[SR:]
    for start, end in ranges:
        for pos in range(start, end, SR):
            stop = min(pos+SR, end)
            at = np.arange(pos, stop)
            ramp = np.minimum(1., np.minimum(at-start, end-1-at)/(.35*SR))
            # A train remains outside the dialogue. Leave the centre clear
            # and use the same ducking and staged silences as the station bed.
            env = 1.13*np.sin(np.pi/2*ramp)**2*gain[pos:stop]
            base[pos:stop] += loop[(at-start) % len(loop)]*env[:, None]


def _mix_dry_scene_world(base, script, meta, rows, voice_mono, moments=(), changes=None, *, lines=None):
    """Mix ambience with the voices and stage opening cues for the separate effects bus."""
    total_frames = len(base)
    takes_by_group = {idx: t for idx, t in enumerate(meta["takes"], 1)}
    before_leads = {}

    # 1. Layer sample-aligned `before` cues (`audio/<before>.wav`).
    cues_cache = {}
    for r in rows:
        cue = r.get("before", "none")
        if not cue or cue == "none":
            continue
        if cue not in cues_cache:
            cues_cache[cue] = _load_before_cue(cue)
        sig = cues_cache[cue]
        take = takes_by_group.get(r["group"])
        span = (take["end"] - take["start"]) if take else (r["end_frame"] - r["start_frame"])
        tail = min(max(0, span), round(CUE_TAIL.get(cue, 0.2) * SR))
        lead_frames = max(0, len(sig) - tail)
        before_leads.setdefault((r["scene"], r["group"]), lead_frames)
        if r.get("_before"):
            continue
        start = r["start_frame"] - lead_frames
        src = sig
        if start < 0:
            src = sig[-start:]
            start = 0
        n = min(total_frames - start, len(src))
        if n >= SR and r.get("_pavement") and not r.get("_overlap"):
            try:
                steps = radio_foley.sidewalk(n, script.get("series_cast", script.get("title", "")), r["line"])
            except (OSError, KeyError, ValueError, wave.Error, EOFError):
                pass  # Keep the original take if an optional sample is unavailable.
            else:
                target = radio_motion.curve(r, np.array([0]))[0][0] if r.get("motion") else -.045
                pos = np.linspace(-.34, target, n)
                r["_pre_fx"] = (start, _rs.place_source(steps, pos))
                r["_entry"] = [float(pos[0]), float(pos[-1])]
                continue
        if n > 0:
            if cue in radio_door.FIXED:
                r["_pre_fx"] = (start, .85 * _rs.place_source(src[:n], radio_door.SIDE))
                continue
            if cue in radio_motion.WALK and r.get("motion"):
                steps = radio_motion.walking_sound(src[:n], r, _resolve_foley_space(r), start-r["start_frame"])
                r["_pre_fx"] = (start, .85 * steps[:n])
                continue
            r["_pre_fx"] = (start, src[:n, None] * np.array([.90, .80]))

    # 2. Compute exact per-scene frame spans across total_frames and render continuous CC0 ambience.
    scene_count = len(script["scenes"])
    if scene_count == 1:
        locations = [(script["scenes"][0].get("ambience", "none"), total_frames)]
    else:
        scene_bounds = {}
        for idx, t in enumerate(meta["takes"], 1):
            sc = t["scene"]
            lead_f = before_leads.get((sc, idx), 0)
            first_f = max(0, t["start"] - lead_f)
            if sc not in scene_bounds:
                scene_bounds[sc] = [first_f, t["end"]]
            else:
                scene_bounds[sc][1] = max(scene_bounds[sc][1], t["end"])
        locations = []
        cursor = 0
        for sc in range(1, scene_count + 1):
            amb = script["scenes"][sc - 1].get("ambience", "none")
            if sc == scene_count:
                frames = total_frames - cursor
            else:
                end_cur = scene_bounds.get(sc, [cursor, cursor])[1]
                next_start = scene_bounds.get(sc + 1, [end_cur, end_cur])[0]
                cut = max(end_cur, next_start - SR // 4)
                cut = min(total_frames, max(cursor, cut))
                frames = cut - cursor
                cursor = cut
            locations.append((amb, frames))

    if changes is not None and script.get("transition_style") == radio_genre.TRANSITION_STYLE:
        changes.extend(radio_transitions.plan(locations, script["scenes"], rows, voice_mono, moments))
    amb_mono = _render_ambience_mono(locations, changes) if changes else _render_ambience_mono(locations)
    radio_window.shape(amb_mono, script, rows, locations, _render_ambience_mono,
                       voice_mono, find_speech_valleys)
    onsite = script.get("location_style") == radio_soundscape.LOCATION_STYLE
    if lines is not None:
        radio_environment.ambience(amb_mono, rows, lines, voice_mono, script.get("series_cast", script["title"]),
                                   onsite=onsite)
    radio_soundscape.shape(amb_mono, rows)
    if onsite:
        start = 0
        for (bed, count), scene in zip(locations, script["scenes"], strict=True):
            if bed == "station" and scene.get("space") == "exterior_open" and count:
                # The stereo platform already establishes the location. Leave
                # the indoor low hum near unity if the outdoor track is present.
                boost = 1.08 if (AUDIO_DIR / "platform.flac").is_file() else 1.65
                ramp = min(SR//2, count//2)
                track = amb_mono[start:start+count]
                track *= boost
                if ramp:
                    fade = np.linspace(1./boost, 1., ramp)
                    track[:ramp] *= fade
                    track[-ramp:] *= fade[::-1]
            start += count
    if not np.any(amb_mono):
        return

    # 3. Smooth speech-driven ambience ducking, with deeper suppression during `inner` monologues.
    hop = SR // 50  # 20 ms
    n_hops = max(1, math.ceil(total_frames / hop))
    vp = np.pad(voice_mono, (0, n_hops * hop - len(voice_mono)))
    rms = np.sqrt(np.mean(vp.reshape(n_hops, hop) ** 2, axis=1) + 1e-12)
    active = rms > 0.012
    duck_target_db = np.zeros(n_hops, dtype=np.float32)
    for r in rows:
        h0 = max(0, r["start_frame"] // hop - 2)
        h1 = min(n_hops, math.ceil(r["end_frame"] // hop) + 8)
        mode = r.get("mode", "scene")
        depth = -8.5 if mode == "inner" else (-4.8 if mode == "narration" else -3.8)
        if (r.get("ambient_state") or r.get("_window_bed")
                or (onsite and r.get("ambience") == "station" and r.get("space") == "exterior_open")):
            a, b = r["start_frame"], r["end_frame"]
            depth = radio_soundscape.depth(r, amb_mono[a:b], rms[a//hop:math.ceil(b/hop)], depth)
        duck_target_db[h0:h1] = np.minimum(duck_target_db[h0:h1], depth)

    if script.get("room_style") == radio_distance.ROOM_STYLE:
        radio_shared_room.bridge(active, duck_target_db, rows, hop)
    env_db = np.zeros(n_hops, dtype=np.float32)
    cur = 0.0
    for i in range(n_hops):
        tgt = float(duck_target_db[i]) if (active[i] or duck_target_db[i] <= -8.0) else 0.0
        alpha = 0.35 if tgt < cur else 0.08
        cur += alpha * (tgt - cur)
        env_db[i] = cur
    amb_gain = (10.0 ** (np.interp(np.arange(total_frames), np.arange(n_hops) * hop, env_db) / 20.0)).astype(
        np.float32
    )
    if onsite:
        _platform_air(base, locations, script["scenes"], rows, amb_gain)
    ducked = amb_mono * amb_gain
    radio_cinema.shape(ducked, moments, duck=amb_gain)
    radio_space.quieten(ducked, rows)
    delay = round(0.008 * SR)  # 8 ms Haas stereo decorrelation matching pilot_mix
    right = np.pad(ducked, (delay, 0))[:total_frames]
    base[:, 0] += 0.85 * ducked
    base[:, 1] += right
    return ducked


def _attenuate_after_cue(sound, name, at_s, next_onset_s):
    """Fade down long `after` cues gracefully when approaching the next line's speech onset."""
    if next_onset_s is None:
        return sound
    dur_s = len(sound) / SR
    speech_rel_s = next_onset_s - at_s
    if speech_rel_s >= dur_s - 0.02:
        return sound

    out = sound.copy()
    t = np.arange(len(out), dtype=np.float32) / SR
    floor = 0.20 if name in CONTINUOUS_EVENTS else 0.12
    ramp_start = max(0.0, speech_rel_s - 0.08)
    ramp_end = max(ramp_start + 0.06, speech_rel_s + 0.14)
    tail_end = ramp_end + (0.85 if name in CONTINUOUS_EVENTS else 0.45)

    env = np.ones(len(out), dtype=np.float32)
    duck_mask = (t >= ramp_start) & (t < ramp_end)
    if np.any(duck_mask):
        phase = (t[duck_mask] - ramp_start) / (ramp_end - ramp_start)
        env[duck_mask] = 1.0 - (1.0 - floor) * (0.5 - 0.5 * np.cos(np.pi * phase))
    tail_mask = (t >= ramp_end) & (t < tail_end)
    if np.any(tail_mask):
        phase = (t[tail_mask] - ramp_end) / max(1e-4, tail_end - ramp_end)
        env[tail_mask] = floor * 0.5 * (1.0 + np.cos(np.pi * phase))
    env[t >= tail_end] = 0.0
    out *= env
    nonzero = np.flatnonzero(env > 1e-4)
    return out[: nonzero[-1] + 1] if nonzero.size else out[:0]


def speech_duck_envelope(voice_mono, rows=(), lead_s=0.0, sr=SR):
    """20 ms RMS lookahead (~120 ms) + pause-swell (+6..+8 dB on >=580 ms gaps) music gain envelope."""
    total = len(voice_mono)
    if total == 0:
        return np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float32)

    hop = sr // 50  # 20 ms
    n_hops = max(1, math.ceil(total / hop))
    padded_v = np.pad(voice_mono, (0, n_hops * hop - total))
    rms = np.sqrt(np.mean(padded_v.reshape(n_hops, hop) ** 2, axis=1) + 1e-12)
    rms_db = 20.0 * np.log10(rms)

    voiced = rms_db[rms_db > -55.0]
    thresh_db = max(-44.0, min(-30.0, float(np.percentile(voiced, 85)) - 22.0)) if voiced.size else -43.0
    active = (rms_db > thresh_db).astype(np.float32)

    # CRITICAL MATH CHECK:
    # np.pad(active, (22, 6)) with kernel_hold = np.ones(29) (mode="valid") looks 6 hops (120 ms) AHEAD
    # and holds 22 hops (440 ms) AFTER speech ends -> bridges all micro-gaps <= 28 hops (560 ms)
    # and opens False cores exclusively inside dramatic pauses >= 29 hops (580 ms).
    kernel_hold = np.ones(29, dtype=np.float32)
    held = np.convolve(np.pad(active, (22, 6)), kernel_hold, mode="valid") > 0

    pause_core = (~held).astype(np.float32)
    # Recover the body of confirmed >=580 ms pauses (+60 ms post-syllable hold) while strictly
    # enforcing the 6-hop (120 ms) pre-onset lookahead before the next spoken syllable.
    lookahead_guard = np.convolve(np.pad(active, (3, 6)), np.ones(10, dtype=np.float32), mode="valid") > 0
    swell_zone = (
        np.convolve(np.pad(pause_core, (0, 19)), np.ones(20, dtype=np.float32), mode="valid") > 0
    ) & (~lookahead_guard)
    speaking = ~swell_zone

    # Mode-dependent duck targets: -15.5 dB under narration, -16.5 dB under inner, -18.0 dB under scene.
    default_duck = -15.5 if (rows and all(r.get("mode") == "narration" for r in rows)) else -18.0
    duck_map = np.full(n_hops, default_duck, dtype=np.float32)
    for r in rows:
        mode = r.get("mode", "scene")
        d_db = -15.5 if mode == "narration" else (-16.5 if mode == "inner" else -18.0)
        h0 = max(0, int(math.floor((lead_s + r["start_ms"] / 1000.0 - 0.16) * sr / hop)))
        h1 = min(n_hops, int(math.ceil((lead_s + r["end_ms"] / 1000.0 + 0.60) * sr / hop)))
        if h1 > h0:
            duck_map[h0:h1] = d_db
    # Smooth local duck reference across pause neighborhoods so pause swell stays cleanly +7.4..+7.6 dB.
    smooth_duck = np.convolve(np.pad(duck_map, (15, 15), mode="edge"), np.ones(31) / 31.0, mode="valid")[
        :n_hops
    ]

    # Asymmetric 1-pole dB ballistics: ~90 ms 10-90% attack (tau=41 ms), ~420 ms 10-90% release (tau=191 ms).
    alpha_attack = 1.0 - math.exp(-0.020 / 0.041)
    alpha_release = 1.0 - math.exp(-0.020 / 0.191)
    swell_lift_db = 7.8
    env_db = np.empty(n_hops, dtype=np.float32)
    pocket_hop = np.empty(n_hops, dtype=np.float32)

    cur = float(smooth_duck[0] + swell_lift_db) if not speaking[0] else float(duck_map[0])
    cur_pocket = 1.0 if speaking[0] else 0.0
    for i in range(n_hops):
        if speaking[i]:
            tgt = float(duck_map[i])
            p_tgt = 1.0
        else:
            tgt = min(-7.5, float(smooth_duck[i]) + swell_lift_db)
            p_tgt = 0.0
        alpha = alpha_attack if tgt < cur else alpha_release
        cur += alpha * (tgt - cur)
        cur_pocket += (alpha_attack if p_tgt > cur_pocket else alpha_release) * (p_tgt - cur_pocket)
        env_db[i] = cur
        pocket_hop[i] = cur_pocket

    centers = np.minimum(total - 1, np.arange(n_hops, dtype=np.float64) * hop + hop * 0.5)
    sample_idx = np.arange(total, dtype=np.float64)
    gain_lin = (10.0 ** (np.interp(sample_idx, centers, env_db) / 20.0)).astype(np.float32)
    pocket = np.interp(sample_idx, centers, pocket_hop).astype(np.float32)
    return gain_lin, pocket


def _apply_voice_pocket(music_bus, pocket_weight, dip_db=-3.5):
    """Dynamic 300-3200 Hz (-3.5 dB) mid-band attenuation on music while speech is active."""
    total = len(music_bus)
    if total == 0 or not np.any(pocket_weight > 1e-3):
        return music_bus

    block = 16384
    step = block // 2
    window = np.hanning(block).astype(np.float32)[:, None]
    freqs = np.fft.rfftfreq(block, 1.0 / SR)
    # Smooth zero-phase bandpass mask isolating 300-3200 Hz voice consonant/formant pocket.
    mask = np.zeros_like(freqs, dtype=np.float32)
    low_tr = (freqs > 200.0) & (freqs < 300.0)
    mask[low_tr] = 0.5 - 0.5 * np.cos(np.pi * (freqs[low_tr] - 200.0) / 100.0)
    mask[(freqs >= 300.0) & (freqs <= 3200.0)] = 1.0
    high_tr = (freqs > 3200.0) & (freqs < 4400.0)
    mask[high_tr] = 0.5 * (1.0 + np.cos(np.pi * (freqs[high_tr] - 3200.0) / 1200.0))

    padded = np.pad(music_bus, ((step, step + block), (0, 0)))
    mid_band = np.zeros_like(padded)
    norm = np.zeros((len(padded), 1), dtype=np.float32)
    for pos in range(0, len(padded) - block + 1, step):
        seg = padded[pos : pos + block] * window
        spec = np.fft.rfft(seg, axis=0) * mask[:, None]
        filt = np.fft.irfft(spec, n=block, axis=0).astype(np.float32)
        mid_band[pos : pos + block] += filt * window
        norm[pos : pos + block] += window * window

    mid_band /= np.maximum(1e-6, norm)
    mid = mid_band[step : step + total]
    attenuation = 1.0 - 10.0 ** (dip_db / 20.0)  # ~0.3317 for -3.5 dB
    return music_bus - (attenuation * pocket_weight[:, None]) * mid


def _extract_voice_guide(stereo, rows):
    """Isolate spoken regions from a wet fallback mix so ambient noise in pauses never blocks swells."""
    mono = stereo.mean(axis=1, dtype=np.float32)
    if not rows:
        return mono
    guide = np.zeros_like(mono)
    for r in rows:
        a = max(0, int(r["start_frame"]) if "start_frame" in r else round(r["start_ms"] * SR / 1000.0))
        b = min(
            len(mono),
            int(r["end_frame"]) if "end_frame" in r else round(r["end_ms"] * SR / 1000.0),
        )
        if b > a:
            guide[a:b] = mono[a:b]
    return guide


def underscoring(windows, series):
    """Overlap music edges without accumulating a long full-resolution music stem."""
    variation = seed(series, "bed") % 8
    for (a, d, _), (b, length, _) in zip(windows, windows[1:]):
        if b - (a + d) < 0.8:
            continue
        left = a + d - min(3.6, d * 0.42)
        right = b + min(3.3, length * 0.4)
        overlap = 3.3
        count = max(1, math.ceil((right - left - overlap) / 12))
        step = (right - left - overlap) / count
        for i in range(count):
            yield left + step * i, step + overlap, "underscore", variation
            variation += 1


def _resolve_foley_space(row):
    explicit = row.get("space")
    if explicit:
        return explicit
    amb = row.get("ambience")
    if amb in AMBIENCE_TO_SPACE:
        return AMBIENCE_TO_SPACE[amb]
    return "wood_room"


def _loop_foley_mono(mono, target_frames):
    """Loop or trim a continuous foley clip smoothly with an 80 ms raised-cosine fade-in/out."""
    if target_frames <= 0 or len(mono) == 0:
        return np.zeros(max(0, target_frames), dtype=np.float32)
    n = len(mono)
    if n >= target_frames:
        out = mono[:target_frames].astype(np.float32, copy=True)
    else:
        xf = min(round(0.10 * SR), n // 4)
        if xf < 16:
            reps = math.ceil(target_frames / n)
            out = np.tile(mono, reps)[:target_frames].astype(np.float32, copy=True)
        else:
            step = n - xf
            buf = np.zeros(target_frames + n, dtype=np.float32)
            fade_in = np.sin(np.linspace(0.0, math.pi / 2.0, xf, dtype=np.float32))
            fade_out = np.cos(np.linspace(0.0, math.pi / 2.0, xf, dtype=np.float32))
            pos = 0
            first = True
            while pos < target_frames:
                chunk = mono.astype(np.float32, copy=True)
                if not first:
                    chunk[:xf] *= fade_in
                    buf[pos : pos + xf] *= fade_out
                buf[pos : pos + n] += chunk
                pos += step
                first = False
            out = buf[:target_frames].copy()

    fade = min(round(0.080 * SR), len(out) // 2)
    if fade > 1:
        ramp = np.linspace(0.0, math.pi, fade, dtype=np.float32)
        out[:fade] *= 0.5 - 0.5 * np.cos(ramp)
        out[-fade:] *= 0.5 * (1.0 + np.cos(ramp))
    return out


def find_speech_valleys(voice_seg, sr=SR, min_ms=160, thresh_db=-44.0):
    """Find intra-line low-energy clause pauses (20 ms sliding RMS < -44 dBFS for >= 160 ms)."""
    win = max(1, round(0.020 * sr))
    min_frames = max(1, round(min_ms * sr / 1000.0))
    seg = np.asarray(voice_seg, dtype=np.float64)
    if len(seg) < win + min_frames:
        return []
    csum = np.empty(len(seg) + 1, dtype=np.float64)
    csum[0] = 0.0
    np.cumsum(seg * seg, out=csum[1:])
    mean_sq = (csum[win:] - csum[:-win]) / win
    quiet = mean_sq < (10.0 ** (thresh_db / 10.0))
    voiced = np.flatnonzero(~quiet)
    if voiced.size == 0:
        return []
    first_voiced = int(voiced[0])
    last_voiced = int(voiced[-1])

    padded = np.concatenate(([False], quiet, [False]))
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    valleys = []
    for r_start, r_end in edges.reshape(-1, 2):
        r_start, r_end = int(r_start), int(r_end)
        if r_start <= first_voiced or r_end > last_voiced:
            continue
        v_start = r_start
        v_end = (r_end - 1) + win
        if v_end - v_start >= min_frames:
            valleys.append((v_start, v_end))
    return valleys


def _trim_leading_dead_air(mono, thresh=0.0035):
    active = np.flatnonzero(np.abs(mono) > thresh)
    if active.size == 0:
        return mono
    keep_pre = min(int(active[0]), round(0.006 * SR))
    start = max(0, int(active[0]) - keep_pre)
    trimmed = mono[start:].copy()
    fade = min(round(0.005 * SR), len(trimmed) // 3)
    if fade > 1:
        trimmed[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
    return trimmed


def _lowpass_music(stereo, cutoff_hz=820.0):
    """Smooth zero-phase dark lowpass rolloff for brooding drone beds."""
    n = len(stereo)
    if n < 16:
        return stereo.astype(np.float32, copy=True)
    n_fft = 1 << n.bit_length()
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    knots = [15.0, 60.0, cutoff_hz * 0.65, cutoff_hz, cutoff_hz * 2.2, 6000.0, 12000.0]
    gains_db = [-12.0, 0.0, 0.0, -3.0, -15.0, -28.0, -36.0]
    eq_db = np.interp(np.log(np.maximum(15.0, freqs)), np.log(knots), gains_db)
    resp = (10.0 ** (eq_db / 20.0)).astype(np.float64)
    resp[0] = 0.0
    out = np.empty_like(stereo, dtype=np.float32)
    for ch in (0, 1):
        out[:, ch] = np.fft.irfft(np.fft.rfft(stereo[:, ch].astype(np.float64), n_fft) * resp, n_fft)[:n]
    return out


def _pulse_accent_bed(theme, series, target_frames):
    """Tight rhythmic low-mid pulse layer aligned to the theme palette tempo."""
    if target_frames <= 0 or theme not in _rs.PALETTES:
        return np.zeros((max(0, target_frames), 2), dtype=np.float32)
    root, _, _, pulse_s = _rs.PALETTES[theme]
    transpose = int(np.random.default_rng(seed(series, theme)).integers(-2, 3))
    low_note = root[0] + transpose
    while low_note > 41:
        low_note -= 12
    while low_note < 29:
        low_note += 12
    f0 = _rs.hz(low_note)
    step_s = max(0.38, min(0.75, pulse_s))
    beat_n = max(16, round(min(0.45, step_s * 0.85) * SR))
    t = np.arange(beat_n, dtype=np.float32) / SR
    env = (1.0 - np.exp(-110.0 * t)) * np.exp(-6.2 * t / max(0.25, beat_n / SR))
    thump = (
        np.sin(math.tau * f0 * t)
        + 0.45 * np.sin(math.tau * 2.0 * f0 * t)
        + 0.18 * np.sin(math.tau * 3.0 * f0 * t)
    ) * env
    out = np.zeros((target_frames, 2), dtype=np.float32)
    pos_s = 0.06
    idx = 0
    dur_s = target_frames / SR
    while pos_s < dur_s - 0.10:
        accent = 1.0 if idx % 2 == 0 else 0.62
        lay(out, pos_s, thump, 0.055 * accent, -0.06 if idx % 2 == 0 else 0.06)
        pos_s += step_s
        idx += 1
    return out


def _render_mode_bed_chunk(theme, series, mode, duration_s, variation=0):
    target_frames = round(duration_s * SR)
    if target_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    pad = load_music_stem(theme, "pad")
    pulse = load_music_stem(theme, "pulse")
    lead_theme = load_music_stem(theme, "theme")
    rng = np.random.default_rng(seed(series, theme, mode, variation % 8))
    offset = float(rng.uniform(0.0, 0.7))

    if mode == "drone":
        if pad is not None:
            clip = _rs._finalize_cue(_rs._loop_stem(pad, target_frames, offset), target_frames)
        else:
            raw = motif(theme, series, "underscore", duration_s, variation)
            dark = _lowpass_music(raw, cutoff_hz=820.0)
            rms = float(np.sqrt(np.mean(dark * dark)))
            clip = dark * (TARGET_RMS / rms) if rms > 1e-8 else dark
        return clip * (10.0 ** (-4.5 / 20.0))

    if mode == "theme":
        if lead_theme is not None:
            buf = 0.92 * _rs._loop_stem(lead_theme, target_frames, 0.0)
            if pad is not None:
                buf += 0.45 * _rs._loop_stem(pad, target_frames, offset)
            clip = _rs._finalize_cue(buf, target_frames)
        else:
            clip = motif(theme, series, "intro", duration_s, 0)
        return clip * (10.0 ** (1.2 / 20.0))

    if mode == "pulse":
        if pulse is not None:
            buf = 0.95 * _rs._loop_stem(pulse, target_frames, offset)
            if pad is not None:
                buf += 0.42 * _rs._loop_stem(pad, target_frames, (offset + 0.25) % 1.0)
            clip = _rs._finalize_cue(buf, target_frames)
            return clip * (10.0 ** (1.8 / 20.0))
        base = motif(theme, series, "underscore", duration_s, variation)
        accent = _pulse_accent_bed(theme, series, target_frames)
        return base * (10.0 ** (1.8 / 20.0)) + accent * 0.42

    # mode == "tension"
    if pulse is not None or pad is not None:
        buf = np.zeros((target_frames, 2), dtype=np.float32)
        if pad is not None:
            buf += 0.78 * _rs._loop_stem(pad, target_frames, offset)
        if pulse is not None:
            buf += 0.85 * _rs._loop_stem(pulse, target_frames, (offset + 0.35) % 1.0)
        clip = _rs._finalize_cue(buf, target_frames)
        return clip * (10.0 ** (1.5 / 20.0))
    tense_var = 3 if variation % 2 == 0 else 7
    base = motif(theme, series, "underscore", duration_s, tense_var)
    accent = _pulse_accent_bed(theme, series, target_frames)
    return base * (10.0 ** (1.6 / 20.0)) + accent * 0.32


def _render_mode_bed(theme, series, mode, duration_s, variation=0):
    """Render a scene-length music_mode bed, smoothly crossfading chunks for long scenes."""
    target_frames = round(duration_s * SR)
    if target_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    if duration_s <= 14.0:
        clip = _render_mode_bed_chunk(theme, series, mode, max(0.5, duration_s), variation)
        return clip[:target_frames].copy()
    overlap_s = 2.4
    count = max(2, math.ceil((duration_s - overlap_s) / 11.5))
    step_s = (duration_s - overlap_s) / count
    out = np.zeros((target_frames, 2), dtype=np.float32)
    for idx in range(count):
        seg_start = step_s * idx
        seg_dur = step_s + overlap_s
        chunk = _render_mode_bed_chunk(theme, series, mode, seg_dur, variation + idx)
        lay(out, seg_start, chunk, 1.0)
    return out


def _render_music_cue(theme, series, cue, duration_s):
    """Render a line-triggered music cue (sting_bridge, sting_reveal, or theme_enter)."""
    target_frames = round(duration_s * SR)
    if target_frames <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    if cue == "sting_bridge":
        stem = load_music_stem(theme, "sting_bridge")
        if stem is not None:
            clip = _rs._finalize_cue(_rs._one_shot_stem(stem, target_frames), target_frames)
        else:
            clip = motif(theme, series, "bridge", duration_s, 0)
        return clip * (10.0 ** (3.0 / 20.0))

    if cue == "sting_reveal":
        stem = load_music_stem(theme, "sting_reveal")
        if stem is not None:
            clip = _rs._finalize_cue(_rs._one_shot_stem(stem, target_frames), target_frames)
        else:
            base_t = int(np.random.default_rng(seed(series, theme)).integers(-2, 3))
            bucket = max(0.5, math.ceil(duration_s * 2.0) / 2.0)
            raw = _rs._synthesize_procedural_motif(theme, "bridge", bucket, base_t + 5, 0)
            clip = _rs._finalize_cue(raw, target_frames)
        return clip * (10.0 ** (3.5 / 20.0))

    # cue == "theme_enter"
    lead_theme = load_music_stem(theme, "theme")
    pad = load_music_stem(theme, "pad")
    if lead_theme is not None:
        buf = 0.92 * _rs._loop_stem(lead_theme, target_frames, 0.0)
        if pad is not None:
            buf += 0.40 * _rs._loop_stem(pad, target_frames, 0.0)
        clip = _rs._finalize_cue(buf, target_frames)
    else:
        clip = motif(theme, series, "intro", duration_s, 0)
    fade_in = min(round(0.35 * SR), len(clip) // 3)
    if fade_in > 1:
        ramp = np.linspace(0.0, math.pi, fade_in, dtype=np.float32)
        clip[:fade_in] *= (0.5 - 0.5 * np.cos(ramp))[:, None]
    return clip * (10.0 ** (1.2 / 20.0))


def _apply_cosine_gate(env, start_s, end_s, fade_out_s=0.12, fade_in_s=0.20):
    """Apply a click-free raised-cosine mute gate [start_s .. end_s] onto a 1D envelope."""
    total_frames = len(env)
    if total_frames == 0:
        return
    total_s = total_frames / SR
    i0 = max(0, min(total_frames, round(start_s * SR)))
    i1 = max(i0, min(total_frames, round((start_s + fade_out_s) * SR)))
    j0 = max(i1, min(total_frames, round(end_s * SR)))
    j1 = max(j0, min(total_frames, round((end_s + fade_in_s) * SR)))
    if i1 > i0:
        phase = np.linspace(0.0, math.pi, i1 - i0, dtype=np.float32)
        env[i0:i1] *= 0.5 * (1.0 + np.cos(phase))
    if j0 > i1:
        env[i1:j0] = 0.0
    if end_s < total_s - 1e-4 and j1 > j0:
        phase = np.linspace(0.0, math.pi, j1 - j0, dtype=np.float32)
        env[j0:j1] *= 0.5 - 0.5 * np.cos(phase)


def _after_position(rows, idx, lead):
    end = rows[idx]["end_ms"] / 1000.0 + lead
    next_onset = (rows[idx + 1]["start_ms"] / 1000.0 + lead) if idx + 1 < len(rows) else None
    gap = next_onset - end if next_onset is not None else 9.0
    pad_s = 0.08 if gap >= 0.24 else max(0.02, 0.33 * max(0.0, gap))
    return end + pad_s, next_onset


def score(stereo, rows, theme, series, level, voice_mono=None, ambience_bed=None, moments=(), final_check=None,
          presenter=None, programme_title=None, ident=None, continues=False, role_motifs=False, story_music=False,
          changes=(), automatic_score=True, environment=None):
    if voice_mono is None:
        moments = ()
    elif theme == "kapali":
        moments = [m for m in moments if isinstance(m, radio_cinema.Reaction)]
    lead, tail = (1.35, 3.25) if theme != "kapali" else (0.0, 0.0)
    lead_frames, tail_frames = round(lead * SR), round(tail * SR)
    if presenter:
        opening, closing = presenter
        from radio_announcer import bookend_music, IDENT_TIMING
        if theme == "kapali" and ident in IDENT_TIMING:
            # Remove only the extra music margins when muting an existing master.
            before, after = IDENT_TIMING[ident]
            opening = opening[before-SR:]
            closing = closing[:len(closing)-(after-SR)]
        lead_frames = len(opening)
        tail_frames = len(closing)
        lead, tail = lead_frames / SR, tail_frames / SR
    # Build all effects together before adding the voices, ambience or music.
    # Reuse the output buffer instead of allocating another episode-sized bus.
    mix = np.zeros((len(stereo) + lead_frames + tail_frames, 2), dtype=stereo.dtype)
    n = len(mix) / SR
    raw_voice = voice_mono if voice_mono is not None else _extract_voice_guide(stereo, rows)
    events = []

    for idx, r in enumerate(rows):
        if "_pre_fx" in r:
            start, sound = r["_pre_fx"]
            at = lead_frames + start
            mix[at:at+len(sound)] += sound
            events.append(dict(line=r["line"], when="before", cue=r["before"],
                               start_ms=round(at*1000/SR), end_ms=round((at+len(sound))*1000/SR)))
            if "_entry" in r:
                events[-1].update(surface="stone", pan=r["_entry"])
        if "_holds" in r:
            kind, a, b = r["_holds"]
            events.append(dict(line=r["line"], when="quiet", beat=kind,
                               start_ms=round((lead_frames+a)*1000/SR), end_ms=round((lead_frames+b)*1000/SR)))
        if r.get("motion"):
            events.append(radio_motion.event(r, lead_frames))
        radio_actions.mix_actions(mix, raw_voice, r, _resolve_foley_space(r), lead_frames, events)
        radio_foley.mix_details(mix, raw_voice, r, _resolve_foley_space(r), lead_frames, events)
        if r.get("_retimed") and r.get("_contact") and events and events[-1].get("source") == "contact":
            events[-1]["retimed_from_ms"] = round(_after_position(rows, idx, lead)[0]*1000)
        radio_staging.render(mix, r, raw_voice, lead_frames, events)
        during_name = r.get("during", "none")
        if during_name and during_name != "none" and r.get("attention_skipped") != during_name and not r.get("_omit_steps"):
            if during_name not in EVENTS:
                raise ValueError("Bilinmeyen efekt.")
            scene_no = r.get("scene", 1)
            line_no = r["line"]
            a = max(0, int(r["start_frame"]) if "start_frame" in r else round(r["start_ms"] * SR / 1000.0))
            b = min(
                len(raw_voice),
                int(r["end_frame"]) if "end_frame" in r else round(r["end_ms"] * SR / 1000.0),
            )
            span_frames = b - a
            if span_frames >= round(0.12 * SR):
                pan = -0.22 if (seed(series, scene_no, line_no, during_name) % 2 == 0) else 0.22
                if during_name in radio_door.FIXED:
                    pan = radio_door.SIDE
                elif r.get("reaction", {}).get("slot") == "during":
                    pan = radio_startle.source_pan(r["reaction"])
                foley_space = _resolve_foley_space(r)
                walk = radio_foley.measured_walk(r, series, a, b) if during_name in DURING_CONTINUOUS else None
                if walk:
                    step_start, steps, count, surface = walk
                    if (r.get("motion") or {}).get("pace"):
                        placed = radio_motion.walking_sound(steps, r, foley_space, step_start-a)
                    else:
                        placed = apply_space_to_sfx(steps, space=foley_space, pan=pan)
                    lay(mix, lead+step_start/SR, placed, .74 if r.get("_counted") else .52)
                    events.append(dict(line=line_no, when="during", cue=during_name,
                                       aligned="continuous", source="recorded_walk",
                                       steps=count, surface=surface,
                                       start_ms=round(1000*(lead+step_start/SR)),
                                       end_ms=round(1000*(lead+(step_start+len(steps))/SR))))
                elif during_name in DURING_CONTINUOUS and not r.get("reaction", {}).get("refocus"):
                    offset_frames, stop = radio_foley.bed_span(r, span_frames)
                    motion = r.get("motion")
                    stop_frame = a + stop
                    start_frame = a + offset_frames
                    target_frames = max(1, stop_frame - start_frame)
                    surface = None
                    if r.get("_stride"):
                        sample, surface = r.get("_shoe_take") or radio_foley.actor_steps(r, series, target_frames)
                    elif r.get("_walk"):
                        sample, surface = radio_foley.actor_steps(r, series)
                    else:
                        sample = load_sfx_sample(during_name)
                    varied = sample if r.get("_stride") else vary_sfx(
                        sample,
                        series,
                        scene_no,
                        line_no,
                        during_name,
                        max_jitter_ms=10.0,
                    )
                    bed_mono = _loop_foley_mono(varied, target_frames)
                    if r.get("motion") and during_name in radio_motion.WALK:
                        stereo_sfx = radio_motion.walking_sound(bed_mono, r, foley_space, offset_frames)
                    else:
                        stereo_sfx = apply_space_to_sfx(bed_mono, space=foley_space, pan=pan)
                    at_s = lead + start_frame / SR
                    gain_db = -7.5 if r.get("_stride") else (-11.5 if r.get("_walk") else -8.5)
                    if motion and motion.get("stride") and surface == "wood":
                        # Preserve audible sole detail on a projected line, but
                        # pull it back for a low voice. Never lift the dialogue.
                        spoken = raw_voice[start_frame:stop_frame]
                        rms = np.sqrt(np.mean(spoken**2)) if len(spoken) else 0.
                        gain_db += float(np.clip(20*np.log10(max(.001, rms)/.085), -5., 3.))
                    gain = 10.0 ** (gain_db / 20.0)
                    lay(mix, at_s, stereo_sfx, gain)
                    events.append(
                        {
                            "line": line_no,
                            "when": "during",
                            "cue": during_name,
                            "aligned": "continuous",
                            "start_ms": round(at_s * 1000),
                            "end_ms": round((at_s + target_frames / SR) * 1000),
                        }
                    )
                    if surface:
                        events[-1].update(surface=surface, source="movement")
                    if r.get("_pocket_keys") and during_name in radio_motion.WALK:
                        radio_prop_space.on_step(mix, r, bed_mono, foley_space, offset_frames, lead_frames, events)
                else:
                    valleys = find_speech_valleys(raw_voice[a:b], sr=SR, min_ms=160, thresh_db=-44.0)
                    returning = r.get("reaction", {}).get("side") in radio_startle.SIDES
                    sample = load_sfx_sample(during_name, interruption=returning)
                    base_sfx = _trim_leading_dead_air(sample)
                    if r.get("_retimed") and r.get("_contact"):
                        contact = radio_contacts.sound(r["_contact"])
                        if contact is not None:
                            base_sfx = contact
                    spoken = r.get("_during_frame")
                    if during_name == "door_close" and spoken is not None and not r.get("reaction"):
                        base_sfx = radio_foley.read_sample("shut", 3)
                        # Put the latch in the first nearby breath, never a pause many words later.
                        nearby = [lo for lo, hi in valleys if -.045*SR <= a+lo-spoken <= .28*SR]
                        if nearby:
                            spoken = a+nearby[0]+round(.018*SR)
                    if valleys or spoken is not None:
                        if spoken is not None:
                            hit_frame = spoken
                            v_end = next((hi for lo,hi in valleys if lo <= spoken-a < hi), spoken-a)
                            if r.get("reaction", {}).get("slot") == "during":
                                v_end = r["_attention"][1]-a
                        else:
                            v_start, v_end = max(valleys, key=lambda v: v[1] - v[0])
                            nudge = min(round(0.015 * SR), max(0, (v_end - v_start) // 6))
                            hit_frame = a + (r.get("motion") or {}).get("door_frame", v_start+nudge)
                        max_dur = max(0.14, (b + round(0.10 * SR) - hit_frame) / SR)
                        cue_mono = vary_sfx(
                            base_sfx,
                            series,
                            scene_no,
                            line_no,
                            during_name,
                            duration=max_dur,
                            max_jitter_ms=5.0,
                        )
                        # Full clarity inside the silent speech valley; smoothly tuck tail under resumed speech.
                        valley_rel_end = max(0, (a + v_end) - hit_frame)
                        peak_db = 0. if r.get("reaction", {}).get("slot") == "during" else -2.5
                        refocus = r.get("reaction", {}).get("refocus")
                        if refocus or returning:
                            # Make room *before* the first consonant, even if
                            # a ring or the passing train outlasts the glance.
                            valley_rel_end = max(0, valley_rel_end-round(.115*SR))
                            if refocus:
                                peak_db = 0. if during_name == "train" else -5.
                        env = np.full(len(cue_mono), 10.0 ** (peak_db / 20.0), dtype=np.float32)
                        if valley_rel_end < len(cue_mono):
                            under_gain = 10.0 ** ((-16. if refocus or returning else -9.5) / 20.0)
                            ramp_n = min(round((.095 if refocus or returning else .045)*SR),
                                         len(cue_mono)-valley_rel_end) if valley_rel_end else 0
                            if ramp_n > 1:
                                ph = np.linspace(0.0, math.pi, ramp_n, dtype=np.float32)
                                env[valley_rel_end : valley_rel_end + ramp_n] = env[0] - (
                                    env[0] - under_gain
                                ) * (0.5 - 0.5 * np.cos(ph))
                            env[valley_rel_end + ramp_n :] = under_gain
                        shaped_mono = cue_mono * env
                        stereo_sfx = apply_space_to_sfx(shaped_mono, space=foley_space, pan=pan)
                        at_s = lead + hit_frame / SR
                        lay(mix, at_s, stereo_sfx, 1.0)
                        events.append(
                            {
                                "line": line_no,
                                "when": "during",
                                "cue": during_name,
                                "aligned": "action" if spoken is not None else "valley",
                                "start_ms": round(at_s * 1000),
                                "end_ms": round((at_s + len(cue_mono) / SR) * 1000),
                            }
                        )
                        if spoken is not None:
                            if returning:
                                events[-1]["pan"] = pan
                            radio_alignment.mark(events[-1], r, hit_frame, lead_frames)
                            if r.get("_retimed"):
                                original, _ = _after_position(rows, idx, lead)
                                events[-1]["retimed_from_ms"] = round(original * 1000)
                    else:
                        rng_fb = np.random.default_rng(seed(series, scene_no, line_no, during_name, "fallback"))
                        cue_mono = vary_sfx(
                            base_sfx,
                            series,
                            scene_no,
                            line_no,
                            during_name,
                            duration=max(0.14, span_frames * 0.72 / SR),
                            max_jitter_ms=8.0,
                        )
                        rel = float(rng_fb.uniform(0.28, 0.42))
                        door_frame = (r.get("motion") or {}).get("door_frame")
                        hit_frame = a + (round(rel * span_frames) if door_frame is None else door_frame)
                        if door_frame is None and hit_frame + len(cue_mono) > b:
                            hit_frame = max(a + min(round(0.06 * SR), span_frames // 5), b - len(cue_mono))
                        if hit_frame + len(cue_mono) > b and b > hit_frame:
                            cue_mono = cue_mono[: b - hit_frame].copy()
                        fade_fb = min(round(0.050 * SR), len(cue_mono) // 3)
                        if fade_fb > 1:
                            ramp = np.linspace(0.0, math.pi, fade_fb, dtype=np.float32)
                            cue_mono[:fade_fb] *= 0.5 - 0.5 * np.cos(ramp)
                            cue_mono[-fade_fb:] *= 0.5 * (1.0 + np.cos(ramp))
                        if len(cue_mono) >= round(0.06 * SR):
                            stereo_sfx = apply_space_to_sfx(cue_mono, space=foley_space, pan=pan)
                            at_s = lead + hit_frame / SR
                            lay(mix, at_s, stereo_sfx, 10.0 ** (-9.5 / 20.0))
                            events.append(
                                {
                                    "line": line_no,
                                    "when": "during",
                                    "cue": during_name,
                                    "aligned": "fallback",
                                    "start_ms": round(at_s * 1000),
                                    "end_ms": round((at_s + len(cue_mono) / SR) * 1000),
                                }
                            )

        name = r.get("after", "none")
        if name == "none" or r.get("_after"):
            continue
        if name not in EVENTS:
            raise ValueError("Bilinmeyen efekt.")
        at, next_onset = _after_position(rows, idx, lead)
        available = n - at - 0.05
        if available < 0.12:
            continue
        scene_no = r.get("scene", 1)
        variant = seed(series, scene_no, r["line"], name) % 3
        contact = radio_contacts.sound(r["_contact"]) if r.get("_contact") else None
        sound = vary_sfx(contact if contact is not None else load_sfx_sample(name),
                         series, scene_no, r["line"], name, duration=available)
        pavement = False
        if name == "steps_gravel" and r.get("_exit_pavement") and len(sound) >= SR:
            try:
                steps = radio_foley.sidewalk(min(len(sound), round(1.35*SR)), series, r["line"])
            except (OSError, KeyError, ValueError, wave.Error, EOFError):
                pass
            else:
                sound = steps * np.linspace(.82, .18, len(steps))
                pavement = True
        if len(sound) < round(0.06 * SR):
            continue
        pan = -0.19 if variant == 0 else 0.16
        if name in radio_door.FIXED:
            pan = radio_door.SIDE
        elif idx+1 < len(rows) and rows[idx+1].get("reaction", {}).get("slot") == "after":
            pan = .22
        if name in radio_motion.WALK and r.get("motion"):
            stereo_sfx = radio_motion.walking_sound(sound, r, _resolve_foley_space(r),
                                                     r["end_frame"] - r["start_frame"])
        else:
            stereo_sfx = apply_space_to_sfx(sound, _resolve_foley_space(r), pan=pan)
        if next_onset is not None and (next_onset - at) < len(stereo_sfx) / SR:
            att_l = _attenuate_after_cue(stereo_sfx[:, 0], name, at, next_onset)
            att_r = _attenuate_after_cue(stereo_sfx[:, 1], name, at, next_onset)
            m_len = min(len(att_l), len(att_r))
            stereo_sfx = np.stack([att_l[:m_len], att_r[:m_len]], axis=1) if m_len else stereo_sfx[:0]
        if len(stereo_sfx) < round(0.06 * SR):
            continue
        lay(mix, at, stereo_sfx, 1.0)
        events.append(
            {"line": r["line"], "after": name, "variant": variant + 1, "start_ms": round(at * 1000),
             "end_ms": round((at + len(stereo_sfx)/SR)*1000)}
        )
        if contact is not None:
            events[-1].update(source="contact", sample=r["_contact"])
        if pavement:
            events[-1].update(surface="stone", sample="pavement")

    if voice_mono is not None:
        if environment is not None:
            radio_environment.mix(mix, raw_voice, rows, lead_frames, events, environment, series)
        radio_foley.street_tail(mix, rows, lead_frames, events)
        radio_window.mix(mix, rows, events, lead_frames)
        radio_cinema.bridge(mix, rows, moments, lead_frames, events)
        radio_reply_mix.mix_listeners(mix, rows, lead_frames, events)
        radio_silent.mix(mix, rows, lead_frames, events)
        radio_interaction.mix(mix, raw_voice, rows, lead_frames, events, series)
        radio_shared_sound.mix(mix, rows, raw_voice, lead_frames, events)
        radio_clarity.protect(mix, raw_voice, lead_frames, events)
        if final_check is not None:
            effects = mix[lead_frames:lead_frames+len(stereo)]
            final_check.protect_edges(effects, "effects")
            final_check.effects(effects, rows)
    mix[lead_frames:lead_frames+len(stereo)] += stereo
    if presenter:
        close_at = lead_frames + len(stereo)
        mix[:lead_frames] += opening[:, None]
        mix[close_at:close_at+len(closing)] += closing[:, None]
        events.extend([dict(when="announcement", kind=kind, start_ms=start//24, end_ms=end//24)
                       for kind, start, end in (("intro", 0, lead_frames),
                                                ("outro", close_at, close_at+len(closing)))])
    radio_door.expose(mix, ambience_bed, rows, events, lead_frames, _render_ambience_mono)
    radio_entry.mix_rooms(mix, rows, lead_frames, raw_voice, events)
    # A single-theme detective score owns its whole bus. Mixed scenes use the
    # per-scene arranger so a detective cue cannot run over a different mood.
    mixed = any(r.get("score_theme", theme) != theme for r in rows)
    chamber = theme == "polisiye" and not mixed and radio_chamber.has_direction(rows)
    dips = {}
    scored_changes = {}
    piano = {}
    if changes and automatic_score and not chamber and theme != "kapali":
        colours = {theme, *(r.get("score_theme", theme) for r in rows)}
        if not _rs.has_music_stems(colours):
            scored_changes = {c.scene: c for c in changes if c.music}
    if chamber:
        bed_bus = np.zeros_like(mix)
        radio_chamber.arrange(bed_bus, rows, lead, events)
        bed_gate = np.ones(len(mix), dtype=np.float32)
        cue_bus = None
    elif theme != "kapali":
        # Compute per-scene spans and explicit music_mode settings.
        scene_order = []
        scene_rows = {}
        for r in rows:
            sc = r.get("scene", 1)
            if sc not in scene_rows:
                scene_order.append(sc)
                scene_rows[sc] = []
            scene_rows[sc].append(r)

        scene_info = {}
        for sc in scene_order:
            s_rows = scene_rows[sc]
            first_s = lead + min(r["start_ms"] for r in s_rows) / 1000.0
            last_s = lead + max(r["end_ms"] for r in s_rows) / 1000.0
            mode = next((r["music_mode"] for r in s_rows if r.get("music_mode") is not None), None)
            if mode is not None and mode not in MUSIC_MODES:
                raise ValueError("Sahne müzik kipi geçersiz.")
            colour = s_rows[0].get("score_theme", theme)
            if colour != theme and mode is None:
                mode = radio_genre.DIRECTIONS[colour].mode
            scene_info[sc] = {"first_s": first_s, "last_s": last_s, "mode": mode, "theme": colour}

        scene_spans = {}
        for idx_sc, sc in enumerate(scene_order):
            if idx_sc == 0:
                span_start = 0.0
            else:
                prev_sc = scene_order[idx_sc - 1]
                span_start = max(scene_info[prev_sc]["last_s"], scene_info[sc]["first_s"] - 0.25)
                span_start = min(n, max(0.0, span_start))
            scene_spans[sc] = [span_start, n]
            if idx_sc > 0:
                scene_spans[scene_order[idx_sc - 1]][1] = span_start

        if automatic_score and story_music and voice_mono is not None:
            piano = radio_story_music.piano_scenes(
                scene_info, scene_spans, series, theme,
                lead_frames if presenter else 0, len(mix)-tail_frames if presenter else len(mix))

        # Main motifs lead; transitions trigger on scene boundaries for both narration and dialogue scenes.
        windows = [(0, min(n * 0.44, 21), "intro"), (max(n * 0.52, n - 17), min(n * 0.48, 17), "outro")]
        last = windows[0][1]
        for idx_r, r in enumerate(rows):
            t = lead + r["start_ms"] / 1000.0
            sc = r.get("scene", 1)
            sc_mode = scene_info.get(sc, {}).get("mode")
            line_cue = r.get("music_cue") or "none"
            scene_changed = idx_r >= 1 and rows[idx_r - 1].get("scene", 1) != sc
            if scene_changed:
                if sc_mode == "none" or line_cue != "none":
                    continue
                bridge_start = max(0.0, t - 2.0)
                if t < last + 2.5 or bridge_start + 4.0 > windows[1][0]:
                    continue
                bridge_dur = min(9.5, max(4.2, windows[1][0] - bridge_start + 1.5))
                windows.append((bridge_start, bridge_dur, "bridge"))
                last = bridge_start + bridge_dur
            elif (
                sc_mode != "none"
                and r.get("mode") in ("narration", "inner")
                and t > last + 38.0
                and t + 12.0 < windows[1][0]
            ):
                windows.append((max(0.0, t - 2.0), 9.5, "bridge"))
                last = t + 7.5
        windows.sort()
        arrangement = [(a, d, k, 0) for a, d, k in windows] + list(underscoring(windows, series))

        def _covered_by_explicit_mode(t_start, t_end, modes):
            return any(
                scene_info[sc]["mode"] in modes and scene_spans[sc][0] <= t_start + 0.05 and t_end <= scene_spans[sc][1] + 0.05
                for sc in scene_order
            )

        bed_bus = np.zeros_like(mix)
        for t, d, kind, variation in sorted(arrangement):
            if d < 4:
                continue
            if _covered_by_explicit_mode(t, t + d, ("none",)):
                continue
            if piano:
                # A stock bridge can otherwise peek through at the exact
                # point where both directed scenes have faded to silence.
                touched = [sc for sc, (a, b) in scene_spans.items() if t < b and a < t+d]
                if any(sc in piano for sc in touched) and all(scene_info[sc]["mode"] for sc in touched):
                    continue
            clip = motif(theme, series, kind, d, variation)
            start = max(0, round(t * SR))
            size = min(len(clip), len(bed_bus) - start)
            if size <= 0:
                continue
            cue_trim = 0.0 if kind == "underscore" else 0.6
            bed_bus[start : start + size] += clip[:size] * (10.0 ** (cue_trim / 20.0))
            events.append({"music": kind, "start_ms": round(t * 1000), "end_ms": round((t + d) * 1000)})

        # Apply explicit scene music_mode styling & suppression ("none", "drone", "pulse", "theme", "tension").
        none_mode_gate = np.ones(len(mix), dtype=np.float32)
        mode_var = seed(series, "scene-mode") % 8
        # Adjacent scored moods blend directly, without revealing the book's
        # underlying motif in between. Never extend music into a silent scene.
        overlaps = [0] * (len(scene_order) + 1)
        for i, (left, right) in enumerate(zip(scene_order, scene_order[1:]), 1):
            a, b = scene_info[left], scene_info[right]
            if ((right in scored_changes or a["theme"] != b["theme"]) and a["mode"] not in (None, "none")
                    and b["mode"] not in (None, "none")):
                half = min(.4, *((scene_spans[k][1]-scene_spans[k][0])/4 for k in (left, right)))
                overlaps[i] = max(0, round(half*SR))
        for idx_sc, sc in enumerate(scene_order):
            sc_mode = scene_info[sc]["mode"]
            colour = scene_info[sc]["theme"]
            if sc_mode is None:
                continue
            span_start, span_end = scene_spans[sc]
            if sc_mode == "none":
                if span_start <= 1e-4:
                    _apply_cosine_gate(none_mode_gate, 0.0, span_end, fade_out_s=0.0, fade_in_s=0.20)
                else:
                    fade_start = max(0.0, span_start - 0.15)
                    _apply_cosine_gate(none_mode_gate, fade_start, span_end, fade_out_s=span_start - fade_start, fade_in_s=0.20)
                continue
            span_dur = span_end - span_start
            if span_dur <= 0.10:
                continue
            incoming, outgoing = overlaps[idx_sc:idx_sc+2]
            i0 = max(0, min(len(bed_bus), round(span_start * SR) - incoming))
            i1 = max(i0, min(len(bed_bus), round(span_end * SR) + outgoing))
            span_frames = i1 - i0
            if span_frames <= 0:
                continue
            if sc in piano:
                mode_clip = np.zeros((span_frames, 2), dtype=bed_bus.dtype)
            else:
                mode_clip = _render_mode_bed(colour, series, sc_mode, span_frames / SR, variation=mode_var + idx_sc)
            mode_clip = mode_clip[:span_frames]
            blend = np.ones(span_frames, dtype=np.float32)
            xf = min(round((.55 if mixed else .20) * SR), span_frames // 3)
            fade_in = 2*incoming or xf
            if idx_sc > 0 and fade_in > 1:
                blend[:fade_in] = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fade_in, dtype=np.float32))
            if not outgoing and idx_sc < len(scene_order) - 1 and xf > 1:
                blend[-xf:] = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, xf, dtype=np.float32)))
            bed_bus[i0:i1] = bed_bus[i0:i1] * (1.0 - blend[:, None]) + mode_clip * blend[:, None]

        # Render explicit line music_cue triggers (`sting_bridge`, `sting_reveal`, `theme_enter`, `cut_to_silence`).
        cue_bus = np.zeros_like(mix)
        cut_gate = np.ones(len(mix), dtype=np.float32)
        cue_post_gate = none_mode_gate.copy()
        cue_limits = {}
        for sc, nxt in reversed(list(zip(scene_order, scene_order[1:]))):
            if scene_info[nxt]["mode"] == "none" or scene_info[nxt]["theme"] != scene_info[sc]["theme"]:
                cue_limits[sc] = scene_spans[nxt][0]
            else:
                cue_limits[sc] = cue_limits.get(nxt, n)
        for idx_r, r in enumerate(rows):
            cue = r.get("music_cue") or "none"
            if cue == "none":
                continue
            if cue not in MUSIC_CUES:
                raise ValueError("Replik müzik işareti geçersiz.")
            line_no = r["line"]
            sc = r.get("scene", 1)
            line_start_s = lead + r["start_ms"] / 1000.0
            if cue == "cut_to_silence":
                cut_s = max(0.0, min(n, line_start_s))
                fade_s = 0.12
                resume_s = n
                for r_next in rows[idx_r + 1 :]:
                    next_cue = r_next.get("music_cue") or "none"
                    next_sc = r_next.get("scene", 1)
                    if next_cue == "theme_enter":
                        resume_s = max(cut_s + fade_s, lead + r_next["start_ms"] / 1000.0 - 0.15)
                        break
                    if next_sc != sc:
                        resume_s = max(cut_s + fade_s, scene_spans[next_sc][0])
                        break
                _apply_cosine_gate(cut_gate, cut_s, resume_s, fade_out_s=fade_s, fade_in_s=0.20)
                tmp_gate = np.ones(len(mix), dtype=np.float32)
                _apply_cosine_gate(tmp_gate, cut_s, resume_s, fade_out_s=fade_s, fade_in_s=0.20)
                cue_bus *= tmp_gate[:, None]
                cue_post_gate *= tmp_gate
                events.append(
                    {
                        "line": line_no,
                        "when": "music",
                        "cue": "cut_to_silence",
                        "start_ms": round(cut_s * 1000),
                        "end_ms": round(min(n, cut_s + fade_s) * 1000),
                    }
                )
                continue

            cue_limit = cue_limits.get(sc, n)
            if cue == "sting_bridge":
                at_s = max(0.0, line_start_s - 0.25)
                if idx_r == len(rows)-1:
                    at_s = radio_listener.bridge_start(r, lead, cue_limit, at_s)
                    if at_s > line_start_s:
                        radio_chamber.dip(bed_bus, line_start_s-.25, at_s, .10, attack=.55, release=.52)
                dur_s = min(4.2, max(0.0, cue_limit - at_s))
            elif cue == "sting_reveal":
                at_s = max(0.0, line_start_s - 0.12)
                dur_s = min(3.8, max(0.0, cue_limit - at_s))
            else:  # theme_enter
                at_s = max(0.0, line_start_s - 0.15)
                sc_end = scene_spans.get(sc, [0.0, n])[1]
                dur_s = min(10.0, max(4.5, sc_end - at_s + 0.6))
                dur_s = min(dur_s, max(0.0, cue_limit - at_s))
            solo = cue == "theme_enter" and sc in piano
            if solo:
                last_word = scene_info[sc]["last_s"]
                ending = (sc == scene_order[-1] and 0 <= last_word-line_start_s <= 13
                          and all(t.get("music_cue") in (None, "none") for t in rows[idx_r+1:]))
                if ending and not presenter and n-last_word >= 2.75:
                    at_s = last_word+.08
                dur_s = min(6.5, piano[sc][1]/SR-at_s, cue_limit-at_s)
            if dur_s <= (1.95 if solo else .15):
                continue
            if solo:
                cadence = ("unresolved" if continues else "final") if ending else "return"
                clip = radio_story_music.piano_return(series, theme, round(dur_s*SR), cadence)
            else:
                clip = _render_music_cue(scene_info[sc]["theme"], series, cue, dur_s)
            start = max(0, round(at_s * SR))
            size = min(len(clip), len(cue_bus) - start)
            if size <= 0:
                continue
            cue_bus[start : start + size] += clip[:size]
            cue_post_gate[start : start + size] = 1.0
            events.append(
                {
                    "line": line_no,
                    "when": "music",
                    "cue": cue,
                    "start_ms": round(at_s * 1000),
                    "end_ms": round((at_s + size / SR) * 1000),
                    **({"instrument": "piano", "variation": cadence} if solo else {}),
                }
            )

        bed_gate = none_mode_gate * cut_gate

    if theme != "kapali":
        padded_voice = np.pad(raw_voice, (lead_frames, tail_frames))
        if presenter:
            padded_voice[:lead_frames] = opening
            padded_voice[close_at:close_at+len(closing)] = closing
        if len(padded_voice) < len(mix):
            padded_voice = np.pad(padded_voice, (0, len(mix) - len(padded_voice)))
        else:
            padded_voice = padded_voice[: len(mix)]

        # Calibrate 0 dB music reference against active speech RMS so -15.5/-18.0 dB ducking is exact.
        voiced_samples = np.abs(padded_voice)
        active_mask = voiced_samples > 0.008
        voice_ref_rms = (
            float(np.clip(np.sqrt(np.mean(padded_voice[active_mask] ** 2)), 0.035, 0.16))
            if np.any(active_mask)
            else TARGET_RMS
        )
        ref_scale = (voice_ref_rms / TARGET_RMS) * (10.0 ** (level / 20.0))

        duck_env, pocket_weight = speech_duck_envelope(padded_voice, rows, lead_s=lead, sr=SR)
        if voice_mono is not None:
            if story_music:
                radio_story_music.arrange(bed_bus, rows, series, theme, lead_frames, bed_gate, events, moments,
                                          continues=continues, presenter=bool(presenter), piano=piano)
            # Motion, hesitation and admissions must shape the chosen notes too.
            radio_dynamics.shape(bed_bus, rows, lead_frames, events, chamber=chamber)
            if role_motifs:
                radio_dynamics.role_music(bed_bus, rows, series, theme, lead_frames, bed_gate, events, moments)
        bed_bus *= bed_gate[:, None]
        music_moments = [m for m in moments if not isinstance(m, radio_cinema.Reaction)
                         or not radio_dynamics.reserved(events, lead_frames+m.start, lead_frames+m.end)]
        radio_cinema.shape(bed_bus, music_moments, lead=lead_frames, music=True, duck=duck_env)
        shaped_bed = _apply_voice_pocket(bed_bus, pocket_weight, dip_db=-3.5)
        shaped_bed *= bed_gate[:, None]
        radio_space.quieten(shaped_bed, rows, lead_frames)
        radio_dynamics.after_admission(shaped_bed, rows, lead_frames, duck_env, events, moments)
        radio_dynamics.leave_room_for_listener(shaped_bed, events)
        if automatic_score and story_music and voice_mono is not None:
            radio_dynamics.dialogue_rest(shaped_bed, rows, lead_frames, events, moments)
        if scored_changes:
            dips = radio_transitions.release(shaped_bed, scored_changes.values(), lead_frames, events, moments)
        if cue_bus is not None and np.any(cue_bus):
            shaped_cues = _apply_voice_pocket(cue_bus, pocket_weight, dip_db=-3.5)
            shaped_cues *= cue_post_gate[:, None]
            shaped_music = shaped_bed + shaped_cues
        else:
            shaped_music = shaped_bed
        if presenter and ident not in IDENT_TIMING:
            bookend_music(shaped_music, theme, programme_title or series, lead_frames, close_at)
        scored = shaped_music * (duck_env[:, None] * ref_scale)
        if presenter and ident in IDENT_TIMING:
            bookend_music(scored, theme, programme_title or series, lead_frames, close_at,
                          ident=ident, duck=duck_env, scale=ref_scale, continues=continues)
        if final_check is not None and voice_mono is not None:
            music = scored[lead_frames:lead_frames+len(stereo)]
            final_check.protect_edges(music, "music")
            final_check.music(music)
        mix += scored

    events.extend(radio_cinema.markers(moments, lead_frames))
    events.extend(radio_transitions.markers(changes, lead_frames, dips))
    return mix, round(1000 * lead), events


def listening_pauses(rows, voice, offset):
    """The dry stem already includes all bridges and cuts but not the music lead."""
    pauses = {}
    for row in rows:
        a = round((row["radio_start_ms"]-offset)*SR/1000)
        b = round((row["radio_end_ms"]-offset)*SR/1000)
        if b-a > SR:
            pauses[row["line"]] = [round(500*(u+v)/SR) for u, v in
                                   find_speech_valleys(voice[a:b], min_ms=175, thresh_db=-40)]
    return pauses


def _stage_dialogue(base, rows, lines, meta, script, plan, theme):
    """Only extend a rest when the object actually landed in this mix."""
    active = script.get("contact_reply_style") == radio_contact_reply.STYLE
    continuous = radio_distance.links(script)
    series = script.get("series_cast", script["title"])
    era = plan.get("period") or radio_staging.period(script)

    def stage(turns, extra=()):
        track, timing, gaps = radio_rhythm.arrange(base, turns, lines, meta, script=script, contact_gaps=extra)
        for row in turns:
            if row.get("attention_skipped") and "during" in row.get("_directed_cues", ()):
                row.pop("attention_skipped")
        if theme == "polisiye":
            radio_chamber.mark(turns, lines)
        mono = track.mean(axis=1)
        confirmed = radio_joint.confirm_pauses(turns, lines, track, timing["takes"])
        radio_alignment.prepare(turns, lines, mono)
        radio_actions.plan(turns, lines, mono, find_speech_valleys)
        for row in turns:
            row["_period"] = era
        radio_foley.apply(turns, lines, plan, mono, find_speech_valleys, series)
        radio_interaction.prepare(script, turns, lines, plan, continuous)
        radio_breath.plan_posture(turns, lines, mono)
        radio_distance.stage(script, turns, mono, find_speech_valleys, continuous)
        props = radio_props.plan(turns, lines, mono, find_speech_valleys, series, plan, continuous=continuous,
                                 spatial=script.get("prop_space_style") == radio_physical.PROP_STYLE,
                                 phases=script.get("prop_steps_style") == radio_prop_steps.STYLE)
        moved = radio_cue_timing.place(turns, track)
        radio_contacts.stage(turns, lines, mono, find_speech_valleys, plan)
        radio_foley.retime_after(turns, lines, mono, find_speech_valleys)
        notes = dict(confirmed_pauses=confirmed, props=props, cue_shifts=moved)
        return track, turns, timing, gaps, mono, continuous, notes

    # Redo only local scheduling, never speech generation. No time edits
    # after scheduling: all word marks, room movement and cues share one clock.
    dry_rows = copy.deepcopy(rows) if active and any(map(radio_contact_reply.incident, lines)) else None
    result = stage(rows)
    if dry_rows is not None:
        extra = radio_contact_reply.direct(script, rows, lines, result[0], result[3],
                                           find_speech_valleys, propose=True)
        if extra:
            trial = stage(dry_rows, extra)
            radio_contact_reply.direct(script, dry_rows, lines, trial[0], trial[3], find_speech_valleys)
            accepted = {g.line for g in trial[3] if g.response == "contact_pause"}
            if all(g.line in accepted and dry_rows[g.line-1].get("contact_response", {}).get("role") == "speaker"
                   for g in extra):
                return trial
        radio_contact_reply.direct(script, rows, lines, result[0], result[3], find_speech_valleys)
    return result


def render_studio(folder, theme="otomatik", level=0, archive=None, dry_stem=None, *, refresh_rooms=False):
    folder = Path(folder)
    if not -12 <= level <= 3:
        raise ValueError("Müzik düzeyi -12 ile +3 dB arasındadır.")
    timing = folder / "kayitlar.json"
    legacy = not timing.exists()
    if legacy:
        if not archive or not str(archive).isdecimal():
            raise ValueError("Eski kaydın doğrulanmış zaman çizelgesi yok.")
        timing = Path(__file__).parent / "mixes" / f"{archive}.json"
        if not timing.is_file():
            raise ValueError("Bu eski çalışma için zaman çizelgesi bulunamadı.")
    meta = json.loads(timing.read_text(encoding="utf8"))
    source = folder / "pilot.mp3"
    path = folder / "senaryo.json"
    if meta["sha256"] != digest(source) or meta.get("script_sha256") != digest(path):
        raise ValueError("Miksin sesi, senaryosu veya zaman çizelgesi değişmiş.")

    dry_path = Path(dry_stem) if dry_stem is not None else (folder / "dry_voices.flac")
    use_dry = dry_path.is_file()
    if use_dry and dry_stem is None and meta.get("dry_voices_sha256"):
        if meta["dry_voices_sha256"] != digest(dry_path):
            raise ValueError("Kuru ses kanalı (dry_voices.flac) değişmiş.")

    script = json.loads(path.read_text(encoding="utf8"))
    config = {}
    if legacy:
        config = json.loads((Path(__file__).parent / "stories" / meta["settings"]).read_text(encoding="utf-8-sig"))
        apply_production_cues(script, config)
    else:
        local_yapim = folder / "yapim.json"
        if not local_yapim.is_file():
            matches = sorted(folder.glob("*.yapim.json"))
            local_yapim = matches[0] if matches else None
        if local_yapim is not None and local_yapim.is_file():
            config = validate_production_settings(json.loads(local_yapim.read_text(encoding="utf-8-sig")))
            apply_production_cues(script, config)
        elif meta.get("settings"):
            cfg_path = Path(__file__).parent / "stories" / meta["settings"]
            if cfg_path.is_file():
                config = validate_production_settings(json.loads(cfg_path.read_text(encoding="utf-8-sig")))
                apply_production_cues(script, config)
    if refresh_rooms and use_dry:
        # After validating the original files, upgrade only this in-memory mix.
        script.setdefault("room_tracking_style", radio_distance.TRACKING_STYLE)
    automatic = theme == "otomatik"
    theme = script.get("theme", "dram") if automatic else theme
    if theme not in THEMES:
        raise ValueError("Geçersiz tema.")

    presenter = None
    if meta.get("announcements") and not use_dry:
        raise ValueError("Anonslu yapımı yeniden mikslemek için dry_voices.flac gerekli.")
    if use_dry:
        from radio_announcer import join_signoff, separate
        meta, dry_mono, presenter = separate(meta, mono_audio(dry_path))
        checked_turns = reviewed_turns(meta, dry_mono)
        if presenter:
            closing, brand = join_signoff(*presenter, meta["announcements"])
            presenter = presenter[0], closing
        rows = timeline(script, meta, dry_mono)
        radio_timbre.reviewed_register(rows, dry_mono, meta.get("script_sha256"))
        base = np.stack([dry_mono, dry_mono], axis=1)
    else:
        base = audio(source)
        rows = timeline(script, meta, base.mean(axis=1))

    # The dry take already carries its own room tone and end rest. With no
    # music or cues, a single dialogue scene needs no extra ident margins.
    if automatic and use_dry and not presenter and _unscored_dialogue(rows):
        theme = "kapali"
    radio_genre.mark(script, rows, theme, automatic=automatic)
    locked = read_profiles(script, script.get("voice_profiles") or meta.get("voice_profiles"))
    lines = [line for scene in script["scenes"] for line in scene["lines"]]
    radio_line_arc.mark(script, rows, lines)
    radio_face.mark(script, rows, lines)
    if not use_dry:
        radio_face.mark_gaze(script, rows, lines)
    radio_outburst.mark(script, rows, lines)
    radio_physical.mark(script, rows, lines)
    for left, right in zip(rows, rows[1:]):
        if left["end_frame"] > right["start_frame"]:
            left["_overlap"] = right["_overlap"] = True
    if use_dry:
        radio_emotion.mark(rows, script, planner=radio_tension.plan)
        radio_influence.mark(script, rows)
        radio_subtext_pairs.mark(script, rows)
        radio_misread.mark(script, rows)
        radio_lingering.mark(script, rows)
        radio_smalltalk.mark(script, rows)
        radio_smile.mark(script, rows, lines)
        radio_reply_detail.mark(script, rows)
        radio_ensemble.mark(script, rows)
        for row, line in zip(rows, lines, strict=True):
            if script.get("identity_style") == radio_delivery.IDENTITY_STYLE:
                intent = radio_delivery.voice_intent(line, row.get("acting"))
                if intent:
                    row["voice_intent"] = intent
            if (script.get("distance_style") == radio_distance.STYLE
                    and (line.get("projection") or {}).get("kind") in ("room", "far", "call", "away", "approach")):
                row["_projected"] = True
            if radio_delivery.intentional(line.get("direction")):
                row["_intentional"] = True
                if not radio_delivery.intentional(line.get("direction"), include_disguise=False):
                    row["_disguise"] = True
        radio_affection.mark(script, rows, lines)
        radio_soundscape.mark(script, rows, lines, meta["takes"])
    radio_startle.mark(script, rows, lines, dry=use_dry)
    references = {**local_references(rows), **locked}
    manners = radio_prosody.mark(script, rows) if use_dry else None
    report = review(rows, references)
    if use_dry and checked_turns:
        report["reviewed_turns"] = checked_turns
    if presenter and brand:
        report["signoff"] = brand
    report["adaptation"] = radio_drama.adaptation(script)
    if use_dry:
        import radio_identity
        import radio_register
        import radio_scene_voice
        from radio_tone import shift_pitch
        check = radio_identity.audit(dry_mono, rows, lines)
        answers = [r["line"] for r in rows if r.get("reply_alignment") == "answer"]
        if answers:
            check["answer_edges"] = answers
            print("Kısa yanıtın başladığı durak · replik " + ", ".join(map(str, answers)))
        report["turn_alerts"] = list(radio_joint.suspect_seams(rows, lines, dry_mono))
        report["identity"] = check
        report["register_matches"] = radio_register.apply(
            base, dry_mono, rows, script, references, check, shift_pitch, alerts=report["turn_alerts"])
        if len(script["scenes"]) > 1:
            scene_voice = radio_scene_voice.apply(
                base, dry_mono, rows, lines, script, locked, check, shift_pitch, alerts=report["turn_alerts"])
            report["scene_voice"] = scene_voice
            print(f"Sahneler arası ses denetimi · {scene_voice['roles']} rol, "
                  f"{scene_voice['compared']} karşılaştırma, {len(scene_voice['adjusted'])} düzeltme.")
        print(f"Karakter sesi · {check['measured']} replik, {check['references']} referans, "
              f"{len(check['findings'])} dinleme önerisi.")
    report["source_stem"] = dry_path.name if use_dry else "pilot.mp3"
    reviewed = radio_diction.reviewed_onsets(base, rows, lines) if use_dry else []
    report["solo_levels"] = balance(base, meta["takes"], rows)
    gaps = []
    edits = []
    if use_dry:
        flagged = radio_pronunciation.check(base[:, 0], rows, lines)
        edits = reviewed + radio_diction.apply(base, rows, lines)
        remaining = radio_pronunciation.check(base[:, 0], rows, lines) if edits else flagged
        report["pronunciation"] = radio_pronunciation.summarize(flagged, remaining, edits)
        radio_quality.audit(report, rows, references)
        print(f"Söyleyiş · {len(flagged)} şüpheli ses, işlemden sonra {len(remaining)} dinleme önerisi.")
        print(f"Diksiyon · {len(edits)} kayıt doğrulanarak düzeltildi.")
        radio_context.apply(script, rows, config)
        plan = radio_director.load(script, folder)
        base, rows, meta, gaps, clean_voice_mono, continuous, stage_report = _stage_dialogue(
            base, rows, lines, meta, script, plan, theme)
        report.update(stage_report)
        # Older masters lack room_tracking_style. Always bound the audible return.
        for row in rows:
            if row["mode"] == "scene":
                row["_limit_room"] = True
        if check["enabled"] and not check["references"]:
            check["dialogue_pairs"] = radio_identity.short_dialogue(clean_voice_mono, rows, lines)
        import radio_cast_guard
        cast_targets = radio_cast_guard.plan(clean_voice_mono, rows, lines, check, report["turn_alerts"])
        levels = radio_dialogue_levels.apply(base, rows, lines)
        report["dialogue_balance"] = levels
        if levels["adjusted"]:
            clean_voice_mono = base.mean(axis=1)
            print(f"Diyalog dengesi · {levels['measured']} replik ölçüldü, "
                  f"{levels['adjusted']} repliğin düzeyi ayarlandı.")
    else:
        clean_voice_mono = None
        if theme == "polisiye":
            radio_chamber.mark(rows, lines)
    for row in rows:
        if row.get("attention_skipped"):
            print(f"Replik {row['line']} · Güvenli durak doğrulanamadı. "
                  f"{radio_startle.SOURCES[row['attention_skipped']]} eklenmedi.")
    delivery = []
    clicks = []
    pops = []
    ambience_bed = None
    moments = []
    if use_dry:
        report["stage_continuity"] = [dict(scene=r["scene"], line=r["line"], **item)
                                      for r in rows for item in r.get("stage_notes", ())]
        radio_phrasing.mark(rows, lines, clean_voice_mono, SR)
        if script.get("declick_style") == radio_declick.STYLE:
            clicks = radio_declick.apply(base, rows, lines)
            total = sum(event["count"] for event in clicks)
            report["declick"] = {"intervals": len(clicks), "ticks": total}
            if clicks:
                print(f"Konuşma araları · {len(clicks)} aralıkta {total} kısa tık hafifletildi.")
        if script.get("deplosive_style") == radio_deplosive.STYLE:
            pops = radio_deplosive.apply(base, rows, lines)
            report["deplosive"] = {"intervals": len(pops),
                                   "max_cut_db": max((e["cut_db"] for e in pops), default=0.)}
            if pops:
                print(f"Bas dengesi · {len(pops)} kısa hava darbesi hafifletildi.")
        delivery = radio_breath.apply(base, rows)
        if script.get("room_style") == radio_distance.ROOM_STYLE:
            report["shared_rooms"] = radio_shared_room.plan(base, rows, resolve_space, continuous)
        if script.get("location_style") == radio_soundscape.LOCATION_STYLE:
            radio_shared_room.position(rows, resolve_space)
        radio_gesture.synchronize(script, rows, lines, clean_voice_mono, find_speech_valleys)
        radio_foley.sync_walks(rows, script.get("series_cast", script["title"]))
        radio_reassure.confirm(script, rows, lines)
    deesser = (radio_deesser.DeEsser(lines)
               if use_dry and script.get("deesser_style") == radio_deesser.STYLE else None)
    checks = report.get("identity", {}).get("findings", ())
    report["voice_profiles"] = direct(base, rows, locked, dry=use_dry, deesser=deesser, identity_checks=checks,
                                      cast_targets=cast_targets if use_dry else None)
    if use_dry and check.get("continuity"):
        info = check["continuity"]
        info["adjusted"] = [row["line"] for row in rows if row.get("cast_eq_db")]
        print(f"Bağımsız kayıt karşılaştırması · {info['roles']} rol, {info['compared']} karşılaştırma, "
              f"{len(info['adjusted'])} tını düzeltmesi, {len(check['findings'])} dinleme önerisi.")
    returns = [r["room_return"] for r in rows if r.get("room_return")]
    if returns:
        report["room_returns"] = {"ceiling_db": returns[0]["ceiling_db"], "checked": len(returns),
                                  "limited": sum(r["limited"] for r in returns)}
    matches = [item["mic_balance"] for item in checks if "mic_balance" in item]
    if matches:
        print(f"Mikrofon dengesi · {len(matches)} geçişte parlaklık farkı azaltıldı.")
    contrast = [r["line"] for r in rows if r.get("dialogue_contrast")]
    if contrast:
        report["dialogue_contrast"] = contrast
        print(f"Diyalog ayrımı · {len(contrast)} replikte oyuncu konumu ve ses rengi dengelendi.")
    if deesser is not None:
        edits_db = [e["cut_db"] for e in deesser.edits]
        report["deesser"] = {"intervals": len(edits_db), "max_cut_db": max(edits_db, default=0.)}
        if edits_db:
            print(f"Tiz dengesi · {len(edits_db)} aralıkta keskin ünsüzler yumuşatıldı.")
    if use_dry and script.get("listening_style") in radio_listener.STYLES:
        radio_reply_mix.balance(base, rows, lines)
        report["dialogue"] = {"listening": sum("listening" in r for r in rows),
                              "balanced": sum("reply_balance" in r for r in rows)}
    final_check = FinalCheck(lines)
    changes = []
    report["transitions"] = radio_quality.transitions(rows)
    if use_dry:
        report["direction"] = radio_staging.interpret(script, rows, lines, plan, clean_voice_mono, find_speech_valleys)
        radio_staging.stage_period(rows, lines)
        radio_space.holds(rows, gaps)
        if theme != "kapali":
            moments = radio_cinema.plan(rows, lines, clean_voice_mono, find_speech_valleys)
        if script.get("reaction_bed_style") == radio_listener.REACTION_STYLE:
            radio_cinema.reactions(rows, base, moments, music=theme != "kapali")
        final_check.dialogue(base, rows, clean_voice_mono, edits)
        if script.get("intake_style") == radio_listener.INTAKE_STYLE:
            radio_reply_mix.mix_intakes(base, rows, clean_voice_mono, radio_rhythm.quiet_at)
            radio_reply_mix.listeners(rows, lines, base, clean_voice_mono, radio_rhythm.shared_quiet,
                                      find_speech_valleys,
                                      preparation=script.get("preparation_style") == radio_preparation.STYLE)
        if script.get("silent_style") == radio_silent.STYLE:
            radio_silent.stage(rows, lines, base, clean_voice_mono)
        ambience_bed = _mix_dry_scene_world(base, script, meta, rows, clean_voice_mono, moments, changes, lines=lines)
        radio_gesture.plan(script, rows, lines, clean_voice_mono, find_speech_valleys, plan, continuous)

    mix, offset, events = score(
        base,
        rows,
        theme,
        script.get("series_cast", script["title"]),
        level,
        voice_mono=clean_voice_mono,
        ambience_bed=ambience_bed,
        moments=moments,
        final_check=final_check,
        presenter=presenter,
        programme_title=(meta.get("announcements") or {}).get("title"),
        ident=(meta.get("announcements") or {}).get("ident"),
        continues=(meta.get("announcements") or {}).get("continues", script.get("story_continues", False)),
        role_motifs=automatic and script.get("role_motif_style") == radio_genre.MOTIF_STYLE,
        story_music=automatic and use_dry and script.get("story_music_style") == radio_genre.STORY_STYLE,
        changes=changes,
        automatic_score=automatic,
        environment=radio_environment.plan(rows, lines, plan, clean_voice_mono) if use_dry else None,
    )
    if use_dry:
        report["environment"] = dict(
            beds=sum("scene_air" in r for r in rows),
            details=sum(e.get("source") == "environment" for e in events),
            balanced=sum("detail_gain_db" in e for e in events),
        )
    final_check.scene_changes = [e for e in events if e.get("when") == "scene_change"]
    events.extend(radio_diction.events(edits, rows, offset))
    events.extend(radio_declick.events(clicks + pops, offset))
    if deesser is not None:
        events.extend(deesser.events(offset))
    events.extend(radio_reply_mix.events(rows, offset))
    events.extend(radio_shared_room.events(rows, offset))
    report["music_dynamics"] = [e for e in events if e.get("dynamic")]
    report["effect_timing"] = {method: sum(e.get("timing") == method for e in events)
                               for method in ("word","speech")}
    report["retimed_effects"] = [
        {"line": e["line"], "cue": e["cue"], "from_ms": e["retimed_from_ms"],
         "to_ms": e["start_ms"], "timing": e["timing"]}
        for e in events if "retimed_from_ms" in e
    ]
    if use_dry:
        phrases = [dict(when="phrasing", line=r["line"], kind=r["phrasing"]["kind"],
                        parts=len(r["phrasing"]["parts"]), start_ms=r["start_ms"]+offset,
                        end_ms=r["end_ms"]+offset) for r in rows if r.get("phrasing")]
        events.extend(phrases)
        report["phrasing"] = len(phrases)
        matched = list(radio_timbre.events(rows, offset))
        events.extend(matched)
        shifted = sum(event["pitch_adjusted"] for event in matched)
        report["voice_matching"] = {"accepted": len(matched), "pitch": shifted}
        if script.get("identity_style") == radio_delivery.IDENTITY_STYLE:
            comparisons = [{"line": r["line"], "anchor_line": r["correction"]["anchor_line"]}
                           for r in rows if (r.get("correction") or {}).get("reference") == "sahne"]
            report["voice_matching"]["scene_pairs"] = comparisons
            if comparisons:
                print(f"Aynı sahnede tını dengesi · {len(comparisons)} replik. Ses perdesi korundu.")
            if report.get("register_matches"):
                print(f"Önceki iki replikle ses denetimi · {len(report['register_matches'])} düzeltme.")
        print(f"Ses tutarlılığı · {len(matched)} replikte doğrulandı. {shifted} replikte perde ayarlandı.")
    for move in delivery:
        events.append(dict(move, start_ms=move["start_ms"]+offset, end_ms=move["end_ms"]+offset))
    if delivery:
        breaths = sum(e["when"] == "breath" for e in delivery)
        moves = sum(e["when"] == "movement_voice" for e in delivery)
        responses = len(delivery)-breaths-moves
        report["delivery"] = {"breaths": breaths, "responses": responses}
        if moves:
            report["delivery"]["movement_voice"] = moves
            print(f"Hareket ve konuşma · {moves} replikte oyuncunun kendi soluğu korundu.")
        print(f"Diyalog · {responses} tepki ve {breaths} belirgin nefes dengelendi.")
    if gaps:
        events.extend(radio_rhythm.events(gaps, offset))
        short = [g for g in gaps if g.trim > 0]
        rests = sum("rest" in r for r in rows) + sum(g.response == "pace_grave_admission" for g in gaps)
        spaces = sum(g.response == "breath_space" for g in gaps)
        bridges = len(gaps)-len(short)-rests-spaces
        report["replies"] = {"count": len(short), "trimmed_ms": round(sum(g.trim for g in short)*1000/SR),
                             "bridges": bridges, "rests": rests}
        print(f"Diyalog ritmi · {len(short)} cevap arası, {bridges} geçiş ve {rests} dramatik durak düzenlendi.")
        if spaces:
            report["replies"]["breath_spaces"] = spaces
            print(f"Uzun cümleler · {spaces} doğal duraklamaya nefes payı eklendi.")
    events.extend(radio_rhythm.interruptions(rows, offset))
    radio_startle.stamp(rows, offset)
    radio_face.stamp(rows, offset)
    radio_reply_detail.stamp(rows, offset)
    acting = list(radio_emotion.events(rows, offset))
    if acting:
        events.extend(acting)
        report["acting"] = {"marked": len(acting), "shaped": sum("gain_db" in e for e in acting)}
        print(f"Oyunculuk · {len(acting)} replikte duygu takibi, {report['acting']['shaped']} ses eğrisi.")
    report["duration_s"] = round(len(mix) / SR, 3)
    if meta.get("announcements"):
        report["announcements"] = meta["announcements"]
    del base
    report["master"], inspection = radio_repair.master(
        folder / "radyo.mp3", mix, final_check, rows, offset, clean_voice_mono, export, audio)
    del mix, final_check
    report["final_check"] = inspection
    if manners:
        report["prosody"] = radio_prosody.report(
            manners, rows, inspection.get("speech", {}).get("measurements", []), locked)
    if speech := inspection.get("speech"):
        print(f'Konuşma hızı ve hece netliği · {len(speech["measurements"])} ölçüm, '
              f'{speech["flagged"]} dinleme önerisi.')
    if joint := inspection.get("joint_turns"):
        print(f'Ortak kayıtlar · {joint["checked"]}/{joint["eligible"]} replik ölçüldü, '
              f'{len(joint["transitions"])} konuşmacı geçişi dinlemeye hazır.')
    onsets = inspection.get("onsets", [])
    if onsets:
        matched = sum(item["status"] == "present" for item in onsets)
        print(f"İlk hece · {len(onsets)} başlangıç incelendi, {matched} başlangıç MP3 ile eşleşti.")
    endings = inspection.get("endings", [])
    if endings:
        matched = sum(item["status"] == "present" for item in endings)
        print(f"Son hece · {len(endings)} bitiş incelendi, {matched} bitiş MP3 ile eşleşti.")
    print(f"Otomatik düzeltme · {len(inspection['adjustments'])} doğrulanmış ayar.")
    print(f"Son dinleme · {len(inspection['findings'])} işaret, "
          f"{inspection['edges_checked']} replikte uç kontrolü, "
          f"{inspection['compared_lines']} replikte ses karşılaştırması.")
    report["music"] = theme
    report["music_gain_db"] = level
    radio_focus.timeline(script, rows, lines, offset)
    if use_dry:
        report["scene_flow"] = radio_scene_flow.review(rows, script)
        if script.get("ensemble_style") == radio_ensemble.STYLE:
            report["ensemble"] = radio_ensemble.audit(rows)
    for r in rows:
        if r.pop("_before", False):
            r["before_replaced"] = True
        r.pop("_after", None)
        r.pop("_disguise", None)
        r.pop("_actions", None)
        r.pop("_details", None)
        r.pop("_gesture", None)
        r.pop("_pocket_keys", None)
        r.pop("_pre_fx", None)
        r.pop("_attention", None)
        r.pop("_knock_at", None)
        for key in ("_limit_room", "_overlap", "_intentional", "_projected", "_period", "_tone", "_turns", "_setting", "_book_floor", "_run_floor",
                    "_previous_floor", "_book_count", "_run_pan", "_seat", "_entry", "_pavement", "_holds",
                    "_clock", "_effort_cuts", "_posture_rest", "_hits", "_cue_shifts", "_word_frames", "_during_frame", "_retimed", "_contact", "_window", "_window_bed", "_window_distance",
                    "_walk", "_stride", "_shoe_take", "_interaction", "_exit_pavement", "_directed_motion", "_directed_cues", "_door_id", "_props", "_hearing", "_reply_window",
                    "_route", "_route_stand", "_route_begin", "_route_arrive", "_counted", "_omit_steps", "_review_shift",
                    "_phrasing", "_keep_air", "_onset_db", "_cadence", "_admission_window", "_dialogue_pause"):
            r.pop(key, None)
        r.pop("_mood", None)
        r.pop("_review_voice", None)
        r["radio_start_ms"] = r["start_ms"] + offset
        r["radio_end_ms"] = r["end_ms"] + offset
        if gaps:
            for edge in ("start", "end"):
                key = edge + "_frame"
                r[key] = r.pop("base_" + key)
                r[edge + "_ms"] = round(r[key]*1000/SR)
    pilot_lead = len(presenter[0]) if presenter else 0
    if pilot_lead:
        for r in rows:
            for edge in ("start", "end"):
                r[edge+"_frame"] += pilot_lead
                r[edge+"_ms"] = round(r[edge+"_frame"]*1000/SR)
    write(folder / "zamanlama.json", {"lines": rows, "events": events, "offset_ms": offset-pilot_lead//24})
    pauses = listening_pauses(rows, clean_voice_mono, offset) if use_dry else {}
    radio_review.prepare(folder, inspection, rows, pauses)
    write(folder / "kontrol.json", report)
    radio_quality.page(folder / "ses-kontrol.html", rows, report, pauses, events=events)
    player(folder, script, rows, report, offset-pilot_lead//24)
    print(f"Radyo kurgusu · {theme} · {len(rows)} replik · {len(report['listen'])} dinleme notu.")
    return report


def _unscored_dialogue(rows):
    return bool(rows) and all(
        row["scene"] == rows[0]["scene"] and row.get("mode") == "scene"
        and row.get("music_mode") == "none"
        and all(row.get(k, "none") == "none" for k in ("before", "during", "after", "music_cue"))
        for row in rows
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--folder", type=Path, default=Path("output"))
    cli.add_argument("--theme", choices=("otomatik", *THEMES), default="otomatik")
    cli.add_argument("--gain", type=float, default=0)
    cli.add_argument("--archive")
    cli.add_argument("--dry-stem", type=Path)
    cli.add_argument("--refresh-rooms", action="store_true", help="Eski mikslerde güncel oda takibini kullan")
    args = cli.parse_args()
    render_studio(args.folder, args.theme, args.gain, args.archive, dry_stem=args.dry_stem,
                  refresh_rooms=args.refresh_rooms)
