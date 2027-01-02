"""Build a short Turkish radio play on a GitHub-hosted runner."""
import argparse
import hashlib
import io
import json
import math
import os
import re
import sys
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory

from pilot_gemini import (CAST_SLOTS, DEFAULT_TEXT_MODEL, DEFAULT_TTS_MODEL, FINAL_ENDING,
                          MUSIC_CUES, MUSIC_MODES, SERIAL_ENDING, SPACES, VOICES, adapt,
                          compose_direction, extract_local_direction, speak, speak_dialogue)
from pilot_mix import _apply_edge_fades, _dialogue_bounds, render
from pilot_qa import QualityMismatch, verify, _words
import pilot_qa
import radio_pickup
from pilot_writer import DEFAULT_SCRIPT_MODEL
from radio_cast import CastStore, RecordingConflict, bind_cast, cast_hint, persist_cast
from radio_profiles import CUE_SLOTS, EVENTS, THEMES, continuity, name_key, settings, story_guide, valid_cue
import radio_address
import radio_affection
import radio_disclosure
import radio_confessor
import radio_focus
import radio_line_arc
import radio_face
import radio_sentence
import radio_smile
import radio_rethink
import radio_hurt
import radio_dialogue
import radio_completion
import radio_delivery
import radio_articulation
import radio_breath_plan
import radio_memory
import radio_listener
import radio_rejoin
import radio_pacing
import radio_declick
import radio_deesser
import radio_deplosive
import radio_emotion
import radio_wordmarks
import radio_exchange
import radio_interplay
import radio_impulse
import radio_influence
import radio_outburst
import radio_tension
import radio_trust
import radio_privacy
import radio_rapport
import radio_knowledge
import radio_subtext
import radio_subtext_pairs
import radio_misread
import radio_lingering
import radio_smalltalk
import radio_preparation
import radio_silent
import radio_perception
import radio_genre
import radio_physical
import radio_prop_steps
import radio_distance
import radio_soundscape
import radio_startle
import radio_reassure
import radio_contact_reply
import radio_context
import radio_habits
import radio_reaction
import radio_attunement
import radio_turns
import radio_scene_flow
import radio_prosody
import radio_reply_detail
import radio_ensemble
from radio_episode import DURATIONS, ENDINGS, LONG_SCENES, long_script, select_episode, source_limit, source_sections

ROOT = Path(__file__).resolve().parent
AMBIENCES = {"none", "room", "rain", "station", "harbor"}
CUES = {"none", "bell", "knock", "footsteps", "paper"}


def identity(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def save(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def valid_script(script, minutes=3):
    if not isinstance(script, dict) or not isinstance(script.get("title"), str) or not script["title"].strip():
        raise ValueError("Senaryoda oyun adı eksik.")
    scenes = script.get("scenes")
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 6:
        raise ValueError("Pilot bir ila altı sahne içermeli.")
    count = 0
    ids = set()
    cast = script.get("cast")
    if cast is not None and (not isinstance(cast, dict) or not set(cast) <= set(CAST_SLOTS)):
        raise ValueError("Senaryoda geçersiz oyuncu yuvası var.")
    speakers = set(VOICES) | (set(cast) if isinstance(cast, dict) else set())
    for scene in scenes:
        if not isinstance(scene, dict) or scene.get("ambience") not in AMBIENCES:
            raise ValueError("Sahne veya ortam seçimi geçersiz.")
        space = scene.get("space")
        if space is not None and space not in SPACES:
            raise ValueError("Sahne akustik mekânı geçersiz.")
        music_mode = scene.get("music_mode")
        if music_mode is not None and music_mode not in MUSIC_MODES:
            raise ValueError("Sahne müzik kipi geçersiz.")
        scene_id = scene.get("id")
        if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in ids:
            raise ValueError("Her sahnenin ayrı bir kimliği olmalı.")
        ids.add(scene_id)
        lines = scene.get("lines")
        if not isinstance(lines, list) or not lines:
            raise ValueError("Sahnede replik bulunamadı.")
        for line in lines:
            count += 1
            during = line.get("during") if isinstance(line, dict) else None
            music_cue = line.get("music_cue") if isinstance(line, dict) else None
            if (not isinstance(line, dict) or line.get("speaker") not in speakers
                    or line.get("before") not in CUES
                    or (during is not None and (not isinstance(during, str) or during not in EVENTS))
                    or (music_cue is not None and music_cue not in MUSIC_CUES)
                    or ("movement" in line and not valid_cue("movement", line["movement"]))
                    or type(line.get("pause_ms")) is not int or not -250 <= line["pause_ms"] <= 1500
                    or not isinstance(line.get("text"), str) or not 1 <= len(line["text"].strip()) <= 450
                    or len(line["text"]) > 450 or not isinstance(line.get("direction"), str)
                    or len(line["direction"]) > 250):
                raise ValueError(f"{count}. repliğin senaryo alanları geçersiz.")
    limit = 32 * LONG_SCENES[minutes] if minutes in LONG_SCENES else 48
    if count > limit:
        raise ValueError(f"Seçilen sürede en fazla {limit} replik kullanılabilir.")
    return script


def render_preview(scenes, state, output, script=None):
    if not scenes:
        raise ValueError("Oyunun başlangıcında önizlenebilecek onaylı replik bulunamadı.")
    with TemporaryDirectory(dir=output) as temp:
        if script is not None:
            import radio_director
            # A take can contain several turns. Exclude everything past the first gap.
            clipped = []
            for source, scene in zip(script["scenes"], scenes, strict=False):
                size = sum(len(t.get("turns", [t])) for t in scene["lines"])
                clipped.append({**source, "lines": source["lines"][:size]})
            preview_script = {**script, "scenes": clipped}
            save(Path(temp) / "senaryo.json", json.dumps(preview_script, ensure_ascii=False).encode())
            radio_director.prepare(preview_script, Path(temp))
        mp3 = render(scenes, state, Path(temp))
        if script is not None:
            from radio_studio import render_studio
            render_studio(Path(temp), "otomatik", 0)
            plan = Path(temp) / radio_director.PLAN
            if plan.exists():
                plan.replace(output / radio_director.PLAN)
            (Path(temp) / "radyo.mp3").replace(output / "onizleme-studyo.mp3")
            checks = Path(temp) / "ses-kontrol.html"
            short = Path(temp) / "son-dinleme.mp3"
            target = output / "onizleme-son-dinleme.mp3"
            if short.is_file():
                short.replace(target)
            else:
                target.unlink(missing_ok=True)
            if checks.is_file():
                save(output / "onizleme-kontrol.html", checks.read_bytes().replace(
                    b'src="radyo.mp3"', b'src="onizleme-studyo.mp3"').replace(
                    b'href="son-dinleme.mp3"', b'href="onizleme-son-dinleme.mp3"'))
            timing = Path(temp) / "zamanlama.json"
            if timing.exists():
                # Export cues only, without dry stems, voice measurements or transcript.
                events = json.loads(timing.read_text(encoding="utf8"))["events"]
                events.sort(key=lambda event: event["start_ms"])
                save(output / "onizleme-efektler.json", json.dumps(events, ensure_ascii=False, indent=2).encode())
        path = mp3.replace(output / "onizleme.mp3")
    count = sum(len(line.get("turns", [line])) for scene in scenes for line in scene["lines"])
    print(f"Önizleme hazır. Başlangıçtan itibaren {count} onaylı replik kullanıldı.", flush=True)
    return path


_PERSPECTIVES = {
    "narration": "Dinleyiciye yakından, hatırlayarak anlat.",
    "inner": "İçinden düşün, alçak ve net söyle.",
    "scene": "Karşındaki kişiye anlık tepki ver.",
}
TAKE_POLICY = "scene-v5"


def apply_studio_notes(script, source, episode):
    """Apply direction once to a new recording. Keep the locked script and roster intact."""
    if not script.get("adaptation"):
        return
    path = ROOT / source.with_suffix(".yorum.json").name
    if not path.is_file():
        return
    notes = json.loads(path.read_text(encoding="utf-8-sig"))
    if notes.get("adaptation") != script["adaptation"]:
        raise ValueError("Oyunculuk notları güncel uyarlamayla eşleşmiyor.")
    parts = notes["episodes"].get(str(episode))
    lines = [line for scene in script["scenes"] for line in scene["lines"]]
    if parts is not None and len(parts) != len(lines):
        raise ValueError("Oyunculuk notları replik sırasıyla eşleşmiyor.")
    for index, line in enumerate(lines):
        slot = line["speaker"]
        if slot == "N":
            continue
        role_cfg = script["cast"][slot]
        baseline = role_cfg["delivery"].strip().rstrip(".") + ". "
        if not line["direction"].startswith(baseline):
            raise ValueError("Oyuncu temel söyleyişi bulunamadı.")
        delivery = notes["actors"].get(line["character"], baseline.strip())
        intention = parts[index] if parts is not None else extract_local_direction(line["direction"], role_cfg)
        if not (isinstance(delivery, str) and 0 < len(delivery.strip()) <= 65
                and isinstance(intention, str) and 0 < len(intention.strip()) <= 175):
            raise ValueError("Oyunculuk notu boş veya fazla uzun.")
        line["direction"] = compose_direction(delivery, intention, role_cfg.get("vocal_persona", ""))
    script["performance"] = {k: v for k, v in notes["actors"].items()
                             if any(line["character"] == k for line in lines)}


def _performance_note(line, previous, *, projected=False, reactions=False):
    """Give a playable response cue without putting any dialogue in the style field."""
    mode = "narration" if line["speaker"] == "N" else line.get("perspective", "scene")
    prior = (previous or {}).get("perspective", "scene")
    if previous and previous["speaker"] == "N":
        prior = "narration"
    if projected and mode == "narration":
        # Keep a fully voiced delivery even when an old script asks for secrecy.
        action = "Ses rengini koru. Mikrofona yakın, dinleyiciye sıcak, dolgun ve normal konuşma gücünde anlat."
        clauses = re.split(r"(?<=[.!?])\s+", line["direction"])
        quiet = r"fısıld|fısılt|sesini kıs|sesini alçalt|alçak ses|sır ver|sır paylaş|kulağına|nefesli ses"
        for part in clauses:
            if not re.search(quiet, part, re.I) and len(action) + len(part) < 250:
                action += " " + part
        tail = " Cümle aralarında doğal nefes ve olaya göre şekillenen duygu kırılımı bırak."
        if len(action) + len(tail) <= 250:
            action += tail
        return action
    if projected and mode == "inner":
        action = "Kendine cevap verir gibi düşün. Sesin net ve dolu kalsın."
    elif mode == "narration":
        action = ("Az önceki anı tek bir dinleyiciyle paylaş." if previous and prior != mode
                  else "Tek bir dinleyiciye anını anlat. Cümleleri birbirine bağla.")
    elif mode == "inner":
        action = "Düşünceyi kendine saklar gibi hafif ve net söyle."
    elif previous and prior != "scene":
        action = "Anıdan o ana dön. Şimdi karşındaki kişiye seslen."
    elif previous and previous["speaker"] != line["speaker"]:
        last = previous["text"].rstrip().rstrip('”»"')
        if line.get("_response") in radio_reaction.PLAYS:
            action = radio_reaction.PLAYS[line["_response"]].cue
        elif line.get("_handoff") in radio_turns.NOTES:
            action = radio_turns.NOTES[line["_handoff"]]
        elif reactions:
            kind = radio_reaction.classify(previous, line)
            action = radio_reaction.RESPONSES[kind][1]
        elif last.endswith("?"):
            action = "Soruyu az önce duydun. Cevabı o anda buluyormuş gibi konuş."
        elif last.endswith(("…", "...")):
            action = "Karşındakinin yarım bıraktığı düşünceye karşılık ver."
        else:
            action = "Son duyduğun sözün etkisiyle karşılık ver."
    elif previous:
        action = "Önceki düşüncenin ritmini koruyarak devam et."
    else:
        action = "Karşındaki kişiye doğal bir konuşma tonuyla seslen."
    # The stored delivery and the scene-specific intention must stay intact.
    direction = line["direction"]
    if line.get("_interrupted"):
        landing = "Son heceyi net söyle, düşüncen yarım kalsın."
        if len(direction) + len(landing) < 250:
            direction = direction + " " + landing
    short = action.partition(". ")[0] + "." if line.get("_handoff") or line.get("_response") else "Ses rengini koru."
    for note in (f"Ses rengini koru. {action} Yalnız temiz, yankısız konuşma.", action, short):
        if len(direction) + len(note) < 250:
            return direction + " " + note
    return direction


def narration_direction(line):
    # Preserve the intention attached to this line, even if the boilerplate has to go.
    clauses = re.split(r"(?<=[.!?])\s+", line["direction"])
    quiet = r"fısıld|fısılt|sesini kıs|sesini alçalt|alçak ses|sır ver|sır paylaş|kulağına|nefesli ses"
    instruction = " ".join(s for s in clauses if not re.search(quiet, s, re.I))
    for cue in (
        "Mikrofona yakın, dinleyiciye sıcak, dolgun, telaşsız ve normal konuşma gücünde anlat; "
        "cümle aralarında doğal nefes ve olaya göre şekillenen duygu kırılımı bırak.",
        "Mikrofona yakın, dinleyiciye sıcak, dolgun, normal konuşma gücünde anlat; doğal nefes bırak.",
        "Mikrofona yakın, dinleyiciye sıcak, dolgun, normal konuşma gücünde anlat.",
        "Sıcak, dinleyiciye normal konuşma gücünde anlat.",
        "normal konuşma gücünde",
    ):
        if len(instruction) + len(cue) < 250:
            return (cue + " " + instruction).strip()
    # Long actor baselines can be shortened, but never cut a scene direction in half.
    return "Mikrofona yakın, sıcak ve dolgun anlat. " + instruction[-208:].split(" ", 1)[-1]


def directed_lines(lines, *, responsive=False, projected=False, studio=False, reactions=False):
    """Keep the actor's baseline while changing addressee and distance."""
    result = []
    for source in lines:
        line = dict(source)
        # The script keeps the writer's intent and the review marker. A take
        # must be rebuilt from its actual direction on every resume.
        line.pop("smile_hint", None)
        line.pop("smile_reading", None)
        line.pop("smile_exchange", None)
        line.pop("smile_exchange_reading", None)
        line.pop("_shared_smile", None)
        line.pop("_smile", None)
        line.pop("_reply_detail", None)
        line.pop("resumption", None)
        mode = line.get("perspective")
        if studio and (mode == "narration" or line["speaker"] == "N"):
            line["direction"] = narration_direction(line)
        elif responsive:
            line["direction"] = _performance_note(line, result[-1] if result else None, projected=projected,
                                                  reactions=reactions)
        elif mode in _PERSPECTIVES and line["speaker"] != "N":
            note = _PERSPECTIVES[mode] + " " + line["direction"]
            line["direction"] = note if len(note) <= 250 else note[:249].rsplit(" ", 1)[0] + "."
        if result:
            previous = result[-1]
            if (previous.get("perspective") or "scene") != (mode or "scene"):
                previous["pause_ms"] = max(320, previous["pause_ms"])
        result.append(line)
    return result


def _joint_take(turns):
    return {"speaker": "AB", "turns": turns, "before": turns[0]["before"],
            "text": " ".join(t["text"] for t in turns), "pause_ms": turns[-1]["pause_ms"]}


def _keep_completions_together(takes, max_turns, gap_limit, *, smiles=False):
    """Move an opening to the next take only when the existing two requests still fit."""
    for i in range(1, len(takes)):
        left = takes[i-1].get("turns", [])
        right = takes[i].get("turns", [takes[i]])
        if len(left) < 3 or len(right) >= max_turns:
            continue
        offer, answer = left[-1], right[0]
        tone = offer.get("_offer_sentence")
        completion = tone and tone == answer.get("_finish_sentence")
        exchange = (smiles and offer.get("_smile") in radio_smile.LABELS
                    and answer.get("_shared_smile") in radio_smile.EXCHANGES)
        if (not (completion or exchange) or not 0 <= offer["pause_ms"] <= gap_limit
                or offer.get("after", "none") != "none" or answer["before"] != "none"
                or offer.get("_handoff") or offer.get("_response") or left[-2].get("_yield_floor")
                or not {offer["speaker"], answer["speaker"]} <= set(CAST_SLOTS)
                or offer["speaker"] == answer["speaker"]
                or (len(right) > 1 and offer["speaker"] != right[1]["speaker"])):
            continue
        joined = _joint_take([offer, *right])
        if len(joined["text"]) <= 450:
            takes[i-1], takes[i] = _joint_take(left[:-1]), joined


def recording_scenes(script, model):
    format_id = script.get("recording_format")
    grouped = format_id in ("dialogue-v1", "dialogue-v2") and model.startswith("gemini-3.8-")
    # Never re-index the recordings of a previously approved production.
    policy = script.get("take_policy")
    studio = policy in ("scene-v4", TAKE_POLICY)
    max_turns = (6 if policy == TAKE_POLICY else 4) if format_id == "dialogue-v2" else 2
    if not grouped:
        max_turns = 1
    modern = policy in ("scene-v1", "scene-v2", "scene-v3") or studio
    gap_limit = 400 if modern else 250
    privacy_played = set()
    scenes = []
    continuity = None
    if modern and script.get("tension_style") == radio_tension.STYLE:
        continuity = radio_tension.plan(script)
    elif modern and script.get("emotion_style") in (radio_emotion.STYLE, radio_emotion.LEGACY_STYLE):
        continuity = radio_emotion.arc(script, follow=script["emotion_style"] == radio_emotion.STYLE)
    elif modern and script.get("emotion_style") == "dialogue-v2":
        continuity = radio_emotion.story_beats(script)
    for scene in script["scenes"]:
        source = scene["lines"]
        beats = [None] * len(source)
        if continuity is not None:
            beats = next(continuity)
            source = radio_emotion.coach(source, script, beats)
        elif modern and script.get("emotion_style") == "scene-v1":
            source = radio_emotion.coach(source, script)
        if modern and script.get("turn_style") == "dialogue-v1":
            source = radio_turns.prepare(source, scene["lines"])
        elif modern and script.get("turn_style") == radio_dialogue.STYLE:
            source = radio_dialogue.direct(source, scene["lines"], beats)
        elif modern and script.get("turn_style") == radio_exchange.STYLE:
            source = radio_exchange.direct(source, scene["lines"], beats, script, space=scene.get("space"))
        if modern and script.get("response_style") == "responsive-v2":
            source = [dict(line) for line in source]
            for i, (before, answer) in enumerate(zip(scene["lines"], scene["lines"][1:]), 1):
                if (not source[i].get("_wait") and not source[i].get("_response")
                        and source[i].get("_handoff") not in ("cut_in", "pickup")):
                    if "_local_cue" in source[i]:
                        answer = dict(answer, direction=source[i]["_local_cue"])
                    intent = radio_exchange.reaction(script, before, answer, beats[i-1], beats[i])
                    if intent:
                        source[i]["_response"] = intent
        lines = (directed_lines(source, responsive=policy != "scene-v1",
                                projected=policy == "scene-v3" or studio, studio=studio,
                                reactions=script.get("response_style") in ("responsive-v1", "responsive-v2"))
                 if modern else scene["lines"])
        if modern and script.get("voice_style") in (radio_delivery.LEGACY_STYLE, radio_delivery.STYLE):
            members = {t["speaker"] for t in scene["lines"] if t["speaker"] != "N"
                       and t.get("perspective", "scene") == "scene"}
            originals = scene["lines"]
            if (script.get("impulse_style") in (radio_impulse.LEGACY_STYLE, radio_impulse.STYLE)
                    or script.get("address_style") == radio_address.STYLE):
                # Match the studio's reading of reported dialogue without changing the saved script.
                frames = radio_context.frames({"scenes": [scene]})
                originals = [dict(t, action_frame=f) for t, f in zip(originals, frames, strict=True)]
            tone = radio_genre.tone(script, scene)
            recalls = radio_rethink.recalls(script, scene)
            influences = radio_influence.choices(script, scene, beats)
            pairs = radio_subtext_pairs.choices(script, scene, originals, members)
            repairs = radio_misread.choices(script, scene, originals, members, pairs)
            cues = {}
            for repair in repairs:
                cues.update(repair.cues())
            for start, key in pairs.items():
                reading = radio_subtext_pairs.READINGS[key]
                cues[start], cues[start+1] = reading.hint, reading.reply
            enacted = set()
            directed = []
            for i, line in enumerate(lines):
                original = originals[i]
                # A higher-priority direction on the preceding turn may have
                # displaced the hesitation. The listener cannot react to it then.
                perception = (original.get("perception") or {}).get("kind")
                preceding = directed[-1] if directed else {}
                disclosure = original.get("private_exchange")
                if disclosure and disclosure.get("from_line") and disclosure["from_line"] not in privacy_played:
                    original = dict(original, private_exchange=None)
                if ((perception == radio_perception.HEARD_DENIAL and not preceding.get("_concealed"))
                        or (perception in radio_perception.CHALLENGES
                            and not radio_perception.doubt_played(original["perception"], directed))
                        or (perception in radio_perception.EXPOSED
                            and not radio_perception.enacted(original["perception"], directed))
                        or (perception and i and radio_subtext.mixed(originals[i-1].get("undertone"),
                            originals[i-1].get("undertone_manner")) and not preceding.get("_mixed"))
                        or (perception in radio_perception.UNSAID
                            and (preceding.get("_rethink") or {}).get("kind") not in radio_perception.WITHDRAWALS)
                        or (perception in radio_perception.GUARDED and not preceding.get("_heard_denial"))):
                    original = dict(original, perception=None)
                # A deliberate interruption can override the onset. In that case
                # don't ask the actor to recover from an action they never played.
                movement = original.get("physical_beat") or {}
                if (script.get("effort_style") == radio_physical.EFFORT_STYLE
                        and movement.get("stage") in ("sustain", "recovery") and radio_physical.effort_reading(movement)
                        and movement["source"] not in enacted):
                    original = dict(original, physical_beat=None)
                if script.get("smile_style") == radio_smile.STYLE:
                    original = radio_smile.for_actor(script, original, originals[i-1] if i else None,
                                                     directed, members, scene.get("space"))
                recall = recalls.get(i)
                if (recall and recall.kind in radio_confessor.ANSWER
                        and preceding.get("_reception") != recall.kind.removeprefix("after_")):
                    recall = None
                turn = radio_delivery.stable(line, original, script, beats[i],
                                             originals[i-1] if i else None, pair=len(members) == 2, members=members,
                                             heard=beats[i-1] if i else None, tone=tone, space=scene.get("space"),
                                             recall=recall,
                                             reassurance=radio_reassure.choose(script, originals, directed, members,
                                                                              scene.get("space")),
                                             settling=radio_reassure.response(script, originals, directed, members,
                                                                              scene.get("space"), beats[i]),
                                             pair_cue=cues.get(i),
                                             influence=influences[i][0] if i in influences else None)
                if turn.get("_effort"):
                    enacted.add(movement["source"])
                if turn.get("_privacy") == "hold":
                    privacy_played.add(disclosure["line"])
                directed.append(turn)
            lines = directed
            lines = radio_focus.direct(script, scene, lines, beats, members)
            radio_subtext_pairs.direct(lines, pairs)
            radio_misread.direct(lines, repairs)
            radio_lingering.direct(script, scene, originals, lines, beats, members)
            radio_smalltalk.direct(script, scene, originals, lines, beats, members)
            radio_delivery.resume_turns(script, scene, lines, members, joint=grouped and max_turns >= 3)
            if script.get("location_style") == radio_soundscape.LOCATION_STYLE and len(members) >= 2:
                lines = [radio_soundscape.in_place(t, o, scene) for t, o in zip(lines, originals, strict=True)]
            radio_silent.direct(script, scene, lines)
        elif script.get("diction_style") == "tr-v1":
            lines = [articulate(line) for line in lines]
        takes = []
        i = 0
        while i < len(lines):
            first = lines[i]
            turns = [first]
            length = len(first["text"])
            # Avoid a 6+1 split while still allowing 6+6 on longer exchanges.
            lookahead = 2 if policy == TAKE_POLICY and max_turns == 6 else 0
            for following in lines[i + 1:i + max_turns + lookahead]:
                previous = turns[-1]
                length += 1 + len(following["text"])
                if (previous["speaker"] == following["speaker"]
                        or not {previous["speaker"], following["speaker"]} <= set(CAST_SLOTS)
                        or (len(turns) >= 2 and following["speaker"] != turns[-2]["speaker"])
                        or previous.get("perspective") in ("inner", "narration")
                        or following.get("perspective") in ("inner", "narration")
                        or previous.get("after", "none") != "none"
                        or previous["pause_ms"] < 0
                        or previous["pause_ms"] > gap_limit or following["before"] != "none" or length > 450):
                    break
                turns.append(following)
            if len(turns) > max_turns:
                turns = turns[:max_turns - 1 if len(turns) == max_turns + 1 else max_turns]
            if len(turns) > 1:
                takes.append(_joint_take(turns))
            else:
                takes.append(first)
            i += len(turns)
        if grouped and script.get("completion_style") == radio_completion.FAMILIAR:
            _keep_completions_together(takes, max_turns, gap_limit,
                                       smiles=script.get("smile_exchange_style") == radio_smile.EXCHANGE_STYLE)
        if (policy == TAKE_POLICY and script.get("scene_flow_style") == radio_scene_flow.STYLE
                and script.get("voice_style") == radio_delivery.STYLE):
            if grouped and max_turns == 6:
                takes = radio_scene_flow.regroup(takes, set(CAST_SLOTS), _joint_take)
            radio_scene_flow.direct(takes, scene, script, originals, beats)
            radio_ensemble.direct(takes, scene, script, originals, beats)
            radio_scene_flow.keep_voice(takes, scene, script, originals, beats)
            radio_prosody.direct(takes, scene, script, originals, beats)
            radio_reply_detail.direct(takes, scene, script, originals)
            radio_pickup.direct(takes, scene, script)
        scenes.append({**scene, "lines": takes})
    radio_scene_flow.carry_voices(script, scenes)
    return scenes


def articulate(line):
    # Keep the text and cached performances intact. Cue only a risky word.
    if not any("ş" in w and ("s" in w or "şt" in w) for w in line["text"].lower().split()):
        return line
    cue = "Türkçe ş sesini s'ye çevirmeden doğal ve net söyle."
    return {**line, "direction": clear_delivery(line["direction"], cue)}


def clear_delivery(direction, cue="Bu kez sözcükleri birbirine bağlamadan, doğal ve net söyle."):
    # Keep the actor's baseline, then give the replacement take a specific diction cue.
    if len(direction) + 1 + len(cue) > 250:
        prefix = direction[:249 - len(cue)]
        end = max(prefix.rfind(mark) for mark in ".!?")
        direction = prefix[:end+1] if end >= 0 else prefix[:-1].rsplit(" ", 1)[0].rstrip(".,") + "."
    return direction + " " + cue


def _mismatch_target(mismatch):
    """Extract a clean single word (or short 2-3 word span) from QualityMismatch metadata."""
    raw = getattr(mismatch, "expected_span", "") or getattr(mismatch, "expected_word", "")
    if not isinstance(raw, str):
        return ""
    want = " ".join(raw.split()).strip("«»\"' ")
    if not want or want == "∅":
        return ""
    tokens = want.split()
    if 1 <= len(tokens) <= 3 and len(want) <= 35:
        return want
    return ""


def _in_context(hint, text, words, offset):
    """Keep an omitted particle attached to its neighbour within one turn."""
    if offset and hint in {"da", "de", "ki", "mı", "mi", "mu", "mü"}:
        pair = " ".join(words[offset-1:offset+1])
        if len(pair) <= 35 and pair in name_key(text):
            return pair
    return hint


def retake_text(text, mismatch):
    """Separate fused vowels at a failed opening only. QA always reads the original."""
    if not mismatch or len(text) >= 450 or not getattr(mismatch, "heard_word", ""):
        return text
    match = re.match(r"^([^\W\d_]{4,}[aeıioöuü]) +([aeıioöuüAEIİOÖUÜ])", text)
    if not match or getattr(mismatch, "expected_index", None) != 0:
        return text
    if _words(match[1]) != [mismatch.expected_word] or mismatch.expected_word == mismatch.heard_word:
        return text
    candidate = text[:match.end(1)] + "," + text[match.end(1):]
    return candidate if _words(candidate) == _words(text) else text


def retake_direction(direction, mismatch=None, *, expected_word="", text=""):
    """Prefer a targeted articulation nudge when QA identifies the missed word."""
    want = expected_word.strip() if isinstance(expected_word, str) else ""
    if not want:
        want = _mismatch_target(mismatch)
        offset = getattr(mismatch, "expected_index", None)
        if text and offset is not None and not mismatch.heard_word:
            want = _in_context(want, text, _words(text), offset)
    if want and want != "∅":
        tokens = want.split()
        if len(tokens) == 2 and (note := radio_articulation.cue(want, retry=True)):
            first = radio_articulation.cue(want)
            if first in direction:
                direction = direction.replace(first, "").replace("  ", " ").strip()
            return clear_delivery(direction, note)
        if len(tokens) == 1 and len(tokens[0]) <= 35:
            heard = getattr(mismatch, "heard_word", "")
            if isinstance(heard, str) and len(heard) == len(want):
                diff = [(x, y) for x, y in zip(want, heard) if x != y]
                if (len(diff) == 1 and want[0] != heard[0] and
                        "".join(sorted(diff[0])) in {"dt", "bp", "gk", "fv", "sz", "cç"}):
                    return clear_delivery(direction, f"«{want}» başındaki «{want[0]}» sesini belirgin başlat. "
                                          "Duyguyu koru, ilk heceyi aceleye getirme.")
                if len(diff) == 1 and "".join(sorted(diff[0])) in {"sş", "cç", "iı", "gğ", "uü", "oö"}:
                    return clear_delivery(direction, f"«{want}» sözcüğündeki «{diff[0][0]}» sesini aynı duyguyla net söyle.")
            if "ş" in want:
                return clear_delivery(direction, f"«{want}» sözcüğündeki ş sesini yutmadan, aynı duyguyla söyle.")
            return clear_delivery(direction, f"«{tokens[0]}» sözcüğünü yutmadan, aynı duyguyla söyle.")
        if 2 <= len(tokens) <= 3 and len(want) <= 35:
            if text and any(w[0].isupper() and _words(w) == [tokens[-1]] for w in text.split() if w):
                return clear_delivery(direction, f"«{want}» derken son sözcükten önce küçücük dur. "
                                      "İlk sesleri ayır, cümleyi bölme.")
            return clear_delivery(direction, f"«{want}» sözlerini yutmadan, aynı duyguyla söyle.")
    return clear_delivery(direction)


def _contains_target(text, hint):
    words = re.findall(r"[^\W_]+", name_key(text))
    target = re.findall(r"[^\W_]+", name_key(hint))
    if not target:
        return False
    width = len(target)
    return any(words[i:i + width] == target for i in range(len(words) - width + 1))


def _joint_hint(turns, mismatch):
    """Save the turn, not just the phrase. Several actors can say the same thing."""
    hint = _mismatch_target(mismatch)
    offset = getattr(mismatch, "expected_index", None)
    if not hint or offset is None:
        return hint
    for index, turn in enumerate(turns):
        words = _words(turn["text"])
        if offset < len(words):
            target = hint.split()
            if words[offset:offset + len(target)] != target:
                return ""  # Never quote a span straddling two actors.
            if not mismatch.heard_word:
                hint = _in_context(hint, turn["text"], words, offset)
            return f"{index}:{hint}"
        offset -= len(words)
    return ""


def _joint_retake_turns(turns, hint=""):
    # Older .joint markers have only the words. Use them if unambiguous.
    slot, sep, phrase = hint.partition(":")
    if not sep:
        phrase = slot
    if phrase:
        matches = [i for i, t in enumerate(turns) if (not sep or str(i) == slot)
                   and _contains_target(t["text"], phrase)]
        if len(matches) == 1:
            return [{**t, "direction": retake_direction(t["direction"], expected_word=phrase)}
                    if i == matches[0] else t for i, t in enumerate(turns)]
    return [{**t, "direction": clear_delivery(t["direction"])} for t in turns]


def solo_direction(turns, index, retry, mismatch=None):
    """Keep the reference of a short echo question when the actors record separately."""
    turn = turns[index]
    direction = turn["direction"]
    if retry and _mismatch_target(mismatch) and (getattr(mismatch, "heard_word", "")
                                               or getattr(mismatch, "expected_index", None) is not None):
        return retake_direction(direction, mismatch, text=turn["text"])
    if not retry and turn.get("listening") in radio_listener.BEATS:
        return direction
    if index and turn["text"].rstrip().endswith("?"):
        words = re.findall(r"[^\W\d_]+", turn["text"])
        if 1 <= len(words) <= 5:
            previous = turns[index - 1]["text"]
            for word in reversed(words):
                if not 4 <= len(word) <= 25 or not re.search(rf"\b{word}\b", previous, re.I):
                    continue
                cue = f"Karşındakinin «{word}» sözünü yakalayıp ona geri sor."
                vowel = re.search("[aeıioöuü]", word.translate(str.maketrans("Iİ", "ıi")).lower())
                if vowel and retry:
                    cue += f" İlk hecedeki «{vowel.group()}» sesini acele etmeden net söyle."
                elif retry:
                    cue += " Yavaş ve net söyle."
                return clear_delivery(direction, cue)
    return retake_direction(direction, mismatch) if retry else direction


def _take_id(line, format_id, voices, model, word_check, text_model):
    qa = text_model if word_check else ""
    if line.get("turns"):
        cast = [(t["text"], t["direction"], t["speaker"], voices[t["speaker"]]) for t in line["turns"]]
        return identity(format_id, cast, model, word_check, qa)
    return identity("speech-v1", line["text"], line["direction"], voices[line["speaker"]],
                    model, word_check, qa)


def _capture_pickup(state, sn, ln, left, aside, right, voices, model, text_model, coach):
    """Try one verified performance. Leave existing approvals and solo retries alone."""
    turns = radio_pickup.pair(left, aside, right)
    if not turns or not model.startswith("gemini-3.8-"):
        return False
    shots = (left, right)
    slots = [f"{sn:02d}-{n:02d}" for n in (ln, ln+2)]
    keys = [_take_id(t, "dialogue-v2", voices, model, True, text_model) for t in shots]
    for slot, key in zip(slots, keys):
        if (any((state / (slot + ext)).exists() for ext in (".pcm", ".ok"))
                or any(state.glob(slot + "-" + key + ".*"))):
            return False
    prefix = slots[0] + "-insert-" + identity(radio_pickup.STYLE, keys)
    pending = state / (prefix + ".pending")
    separate = state / (prefix + ".separate")
    if separate.exists() or not (pending.is_file() or pilot_qa.timed_transcription_available()):
        return False
    print(f"{slots[0]} ve {slots[1]} anlatıcı arası için birlikte oynanıyor.", flush=True)
    pcm = pending.read_bytes() if pending.is_file() else speak_dialogue(turns, voices, model)
    parts = None
    try:
        marks = verify_take(pcm, left["text"]+" "+right["text"], text_model, True, pending)
        parts = radio_pickup.split(pcm, marks, left, right)
        if parts:
            for (audio, _), line in zip(parts, shots):
                verify(audio, line["text"], text_model, transcribe=False)
    except QualityMismatch:
        parts = None
    if not parts:
        save(separate, b"")
        print("Ortak kayıt güvenle ayrılamadı. Normal kayıt planı korunuyor.", flush=True)
        return False
    # Keep the normal per-slot voice checks, word clocks and resumable IDs.
    # The ordinary cache path learns each approved voice in playback order.
    for slot, line, key, (audio, frames) in zip(slots, shots, keys, parts, strict=True):
        path = state / (slot + ".pcm")
        if coach:
            timing = {hashlib.sha256(audio).digest(): frames}
            audio = choose_take(coach, slot, audio, line.get("turns", [line]), voices,
                                model, text_model, True, timing=timing)
            frames = timing.get(hashlib.sha256(audio).digest())
        save(path, audio)
        radio_wordmarks.store(path, audio, line["text"], frames, save)
        save(path.with_suffix(".ok"), (key + hashlib.sha256(audio).hexdigest()).encode("ascii"))
    return True


def verify_take(pcm, text, text_model, word_check, pending):
    """Retain the unapproved take only if transcription itself is unavailable."""
    try:
        marks = verify(pcm, text, text_model, transcribe=word_check, second_opinion=True)
    except QualityMismatch:
        pending.unlink(missing_ok=True)
        raise
    except RuntimeError:
        save(pending, pcm)
        print("Döküm servisi kullanılamıyor. Kayıt tekrar doğrulanmak üzere saklandı.", flush=True)
        raise
    pending.unlink(missing_ok=True)
    return marks


def choose_take(coach, slot, pcm, lines, voices, voice_model, text_model, word_check, *, timing=None):
    if not coach:
        return pcm
    from radio_voice import role

    def record_verified(suspect):
        retry = []
        for line in lines:
            note = line["direction"]
            if role(line) in suspect:
                cue = "Doğal konuşma perdende kal. Duyguyu ritim ve vurguyla ver."
                if len(lines) > 1:
                    cue = "Kendi tınını ve konuşma perdeni koru. Karşındakinin tonuna geçme. Vurguyla karşılık ver."
                note = clear_delivery(note, cue)
            retry.append({**line, "direction": note})
        if len(lines) == 1:
            candidate = speak(retry[0]["text"], retry[0]["direction"], voices[retry[0]["speaker"]], voice_model)
        else:
            candidate = speak_dialogue(retry, voices, voice_model)
        frames = verify(candidate, " ".join(t["text"] for t in lines), text_model,
                        transcribe=word_check, second_opinion=True)
        if timing is not None:
            timing[hashlib.sha256(candidate).digest()] = frames
        return candidate

    return coach.select(slot, pcm, lines, record_verified, timing=timing)


def tighten_dialogue_pauses(pcm: bytes, turns: list, *, sample_rate: int = 24_000, marks=None) -> bytes:
    """Conservative pass for a fast two-speaker take with just one clear gap."""
    if not turns or len(turns) != 2 or not pcm or len(pcm) % 2:
        return pcm
    # Let the studio measure the original silence when an actor needs thinking time.
    if (turns[1].get("_reply_shape") or turns[1].get("_wait") or turns[1].get("undertone") or turns[1].get("perception")
            or turns[1].get("listening") in radio_listener.BEATS or turns[1].get("turn_return")
            or turns[1].get("pace_turn") or turns[1].get("_anticipation")
            or any(t.get("_rethink") or t.get("_affection") or t.get("_held_tears") or t.get("_effort")
                   or t.get("_response") in radio_reaction.SHORT_REPLIES
                   for t in turns)):
        return pcm
    if (turns[1].get("_response") in radio_reaction.PLAYS
            and radio_reaction.PLAYS[turns[1]["_response"]].wait_ms > 250):
        return pcm
    if any(not t.get("text") for t in turns) or turns[0].get("speaker") == turns[1].get("speaker") or any(
            t.get("perspective", "scene") != "scene" or radio_reaction.may_pause(t) for t in turns):
        return pcm
    if turns[0].get("after", "none") != "none" or turns[1].get("before", "none") != "none":
        return pcm
    if any(t.get("pause_ms", 0) > 250 for t in turns[:-1]):
        return pcm
    win = sample_rate // 50  # 20 ms (480 frames at 24 kHz)
    min_valley_wins = math.ceil(420 / 20)  # 21 windows = 420 ms
    n_wins = (len(pcm) // 2) // win
    if n_wins < min_valley_wins + 2:
        return pcm
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    threshold_sq = (32768.0 * (10.0 ** (-55.0 / 20.0))) ** 2
    quiet = []
    for w in range(n_wins):
        off = w * win
        window = samples[off:off + win]
        quiet.append((sum(x * x for x in window) / win) < threshold_sq and max(map(abs, window)) < 196)
    valleys = []
    idx = 0
    while idx < n_wins:
        if not quiet[idx]:
            idx += 1
            continue
        end_idx = idx
        while end_idx < n_wins and quiet[end_idx]:
            end_idx += 1
        if idx > 0 and end_idx < n_wins and (end_idx - idx) >= min_valley_wins:
            valleys.append((idx * win, end_idx * win))
        idx = end_idx
    # Leave ambiguous takes and expressive pauses intact for the boundary-aware
    # studio pass. Never shorten all the gaps inside one actor's speech.
    if len(valleys) != 1:
        return pcm
    if radio_reaction.classify(*turns) in ("hesitant", "reluctant"):
        return pcm
    weights = [max(3, len(t["text"].replace(" ", ""))) for t in turns]
    expected = len(samples) * weights[0] / sum(weights)
    if not valleys[0][0] <= expected <= valleys[0][1]:
        return pcm
    target_frames = round(0.200 * sample_rate)
    xfade_frames = round(0.015 * sample_rate)
    left_pure = (target_frames - xfade_frames) // 2
    right_pure = target_frames - xfade_frames - left_pure
    out = array("h")
    pos = 0
    for v_start, v_end in valleys:
        out.extend(samples[pos:v_start + left_pure])
        left_fade = v_start + left_pure
        right_fade = v_end - right_pure - xfade_frames
        for k in range(xfade_frames):
            w_in = 0.5 * (1.0 - math.cos(math.pi * (k + 0.5) / xfade_frames))
            blended = round(samples[left_fade + k] * (1.0 - w_in) + samples[right_fade + k] * w_in)
            out.append(max(-32768, min(32767, blended)))
        pos = v_end - right_pure
        if isinstance(marks, list):
            removed = v_end-v_start-target_frames
            for pair in marks:
                if pair[0] >= v_end:
                    pair[0] -= removed
                    pair[1] -= removed
                elif pair[1] > v_start:
                    # A word overlaps the edit. Defer the entire take to the speech clock.
                    marks.clear()
                    break
    out.extend(samples[pos:])
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def recover_exchange(turns, slot, signature, state, voice_model, text_model, word_check, voices, coach=None):
    """Keep each verified turn if the rest of the exchange needs a retake."""
    parts, spans, marks = [], [], []
    cursor = 0
    for index, turn in enumerate(turns):
        key = identity("solo-recovery", signature, index)
        path = state / (slot + "-" + key + ".pcm")
        receipt = path.with_suffix(".ok")
        pcm = path.read_bytes() if path.is_file() and receipt.is_file() else b""
        if not pcm or receipt.read_text(encoding="ascii") != hashlib.sha256(pcm).hexdigest():
            pending = path.with_suffix(".pending")
            mismatch = None
            for attempt in range(2):
                print(f"{slot} ayrı replik {index + 1}/{len(turns)} (deneme {attempt + 1}).", flush=True)
                direction = solo_direction(turns, index, retry=bool(attempt), mismatch=mismatch)
                pcm = (pending.read_bytes() if pending.is_file() else
                       speak(retake_text(turn["text"], mismatch), direction, voices[turn["speaker"]], voice_model))
                try:
                    checked = pcm
                    frames = verify_take(pcm, turn["text"], text_model, word_check, pending)
                    break
                except QualityMismatch as exc:
                    if attempt:
                        raise
                    mismatch = exc
                    print("Ses kontrolü başarısız. Yalnızca bu replik yeniden kaydedilecek.", flush=True)
            timing = {hashlib.sha256(checked).digest(): frames}
            pcm = choose_take(coach, slot + f"-{index}", pcm, [turn], voices, voice_model, text_model, word_check,
                              timing=timing)
            save(path, pcm)
            radio_wordmarks.store(path, pcm, turn["text"], timing.get(hashlib.sha256(pcm).digest()), save)
            save(receipt, hashlib.sha256(pcm).hexdigest().encode("ascii"))
        if coach:
            coach.learn(pcm, [turn])
        lead_tight = index > 0 and turns[index - 1]["pause_ms"] <= 60
        tail_tight = index + 1 < len(turns) and turns[index]["pause_ms"] <= 60
        start, end = _dialogue_bounds(io.BytesIO(pcm), len(pcm), lead_tight=lead_tight, tail_tight=tail_tight)
        chunk = pcm[start:end]
        if (lead_tight and start > 0) or (tail_tight and end < len(pcm)):
            chunk_samples = array("h", chunk)
            if sys.byteorder != "little":
                chunk_samples.byteswap()
            _apply_edge_fades(chunk_samples, fade_in=lead_tight and start > 0,
                              fade_out=tail_tight and end < len(pcm))
            if sys.byteorder != "little":
                chunk_samples.byteswap()
            chunk = chunk_samples.tobytes()
        if index:
            parts.append(bytes(48 * max(0, turns[index - 1]["pause_ms"])))
            cursor += len(parts[-1]) // 2
        end_frame = cursor + len(chunk) // 2
        frames = radio_wordmarks.read(path, pcm, turn["text"], start//2, len(chunk)//2)
        if frames:
            marks.extend([[a+cursor, b+cursor] for a,b in frames])
        spans.append([cursor, end_frame])
        cursor = end_frame
        parts.append(chunk)
    audio = b"".join(parts)
    radio_wordmarks.store(state / (slot + ".pcm"), audio, " ".join(t["text"] for t in turns), marks, save)
    save(state / (slot + ".spans"), json.dumps({
        "sha256": hashlib.sha256(audio).hexdigest(), "frames": spans}).encode())
    return audio


def story_path(story_file):
    stories = (ROOT / "stories").resolve()
    source = (stories / story_file).resolve()
    if not source.is_relative_to(stories) or source.suffix.lower() != ".txt" or not source.is_file():
        raise ValueError("stories klasöründe bir .txt öyküsü seçilmeli.")
    return source


def show_plan(story_file, minutes, auto_split):
    config = settings(story_path(story_file))
    book = story_path(story_file).read_text(encoding="utf-8-sig")
    sections = source_sections(book, minutes, auto_split=auto_split)
    rows = [f"## {len(sections)} bölüm · hedef {minutes} dakika",
            "Bu plan senaryo veya ses üretmez. Her üretimde bir bölüm seçin.", "",
            "| Bölüm | Kaynak sözcük | Karakter | Otomatik kapanış |",
            "|---:|---:|---:|---|"]
    limit = source_limit(minutes)
    for number, section in enumerate(sections, 1):
        ending = "Final" if number == len(sections) and config.get("complete", True) else "Devamı var"
        if len(section) > limit:
            ending = f"Kaynağı bölün (en çok {limit} karakter)"
        rows.append(f"| {number} | {len(section.split())} | {len(section)} | {ending} |")
    summary = "\n".join(rows) + "\n"
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(summary)


def revise_narration(script, source, minutes, episode, state, model):
    """A versioned editorial change may only affect an unrecorded solo narration."""
    path = ROOT / source.with_suffix(".duzeltme.json").name
    if not path.is_file():
        return
    note = json.loads(path.read_text(encoding="utf-8-sig"))
    if note["episode"] != episode:
        return
    if not note["adaptation"] or note["adaptation"] != script.get("adaptation"):
        raise ValueError("Anlatım düzeltmesi bu uyarlamaya ait değil.")
    sn, ln = note["scene"], note["line"]
    if min(sn, ln) < 1:
        raise ValueError("Düzeltme için sahne ve replik birden başlar.")
    line = script["scenes"][sn-1]["lines"][ln-1]
    if (line.get("perspective") != "narration" or line.get("character") != note["character"]
            or line["text"] not in (note["original"], note["replacement"])):
        raise ValueError("Anlatım düzeltmesinin repliği eşleşmiyor.")
    if line["text"] == note["replacement"]:
        return
    import copy
    changed = copy.deepcopy(script)
    changed["scenes"][sn-1]["lines"][ln-1]["text"] = note["replacement"]
    valid_script(changed, minutes)
    original = recording_scenes(copy.deepcopy(script), model)
    revised = recording_scenes(copy.deepcopy(changed), model)
    old, new = original[sn-1]["lines"], revised[sn-1]["lines"]
    indices = [i for i, take in enumerate(old) if not take.get("turns") and take["text"] == line["text"]]
    if len(indices) != 1 or len(old) != len(new):
        raise ValueError("Anlatım düzeltmesi kayıt gruplarını değiştiremez.")
    index, = indices
    if (new[index].get("turns") or new[index]["text"] != note["replacement"]
            or any(a["text"] != b["text"] for i, (a, b) in enumerate(zip(old, new)) if i != index)
            or any(state.glob(f"{sn:02d}-{index+1:02d}.*"))):
        raise ValueError("Anlatım düzeltmesi mevcut kaydın üzerine yazamaz.")
    line["text"] = note["replacement"]
    print(f"Anlatım düzeltmesi uygulandı · sahne {sn}, replik {ln}.", flush=True)


def saved_options(state):
    """Resolve the same episode boundaries and narrator for matching and rendering."""
    split_mode = state / "source-mode.txt"
    saved_name = state / "narrator.txt"
    return (split_mode.is_file() and split_mode.read_text(encoding="ascii") == "auto-v1",
            saved_name.read_text(encoding="utf-8").strip() if saved_name.is_file() else "")


def run(story_file, minutes, word_check, state, output, resume=False, preview=False,
        episode=1, ending="Otomatik", series="", auto_split=False, narrator="", prepared=None,
        isolated=False, full_preview=False):
    preview = preview or full_preview
    stories = (ROOT / "stories").resolve()
    source = story_path(story_file)
    book = source.read_text(encoding="utf-8-sig")
    # Restored jobs must use the original boundaries, even if the UI default changes.
    # Caches predating automatic splitting always used explicit dividers.
    restoring = (resume or preview) and any(state.glob("*.json"))
    if restoring:
        auto_split, narrator = saved_options(state)
    narrator = narrator.strip()
    if len(narrator) > 75 or (narrator and not narrator.isprintable()):
        raise ValueError("Anlatıcı için tek satırda yalnız karakterin adını girin.")
    story, continues = select_episode(book, episode, minutes, ending, auto_split=auto_split)
    config = settings(source)
    if ending == "Otomatik" and not config.get("complete", True):
        continues = True
    text_model = os.environ.get("PILOT_TEXT_MODEL") or DEFAULT_TEXT_MODEL
    writer_model = os.environ.get("PILOT_SCRIPT_MODEL") or DEFAULT_SCRIPT_MODEL
    if prepared is not None:
        writer_model = "prepared-v1-" + identity(prepared)
    voice_model = os.environ.get("PILOT_TTS_MODEL") or DEFAULT_TTS_MODEL
    state.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    store = CastStore(ROOT, series.strip() or source.relative_to(stories).with_suffix("").as_posix())
    ending_key = ["serial-ending-v1"] if continues else []
    if narrator:
        ending_key.extend(["narrator-v1", narrator])
    script_path = state / (identity("series-script-v1", store.file, story, minutes, writer_model, *ending_key) + ".json")
    for old_key, old_model in (("groq-script-v1", writer_model), ("script-v1", text_model)):
        if prepared is not None:
            break
        if script_path.exists() or script_path.with_suffix(".draft.json").exists():
            break
        legacy = state / (identity(old_key, story, minutes, old_model, *ending_key) + ".json")
        if legacy.exists() or legacy.with_suffix(".draft.json").exists():
            script_path = legacy
    draft_path = script_path.with_suffix(".draft.json")
    loaded = script_path.is_file()
    if loaded:
        script = valid_script(json.loads(script_path.read_text(encoding="utf-8")), minutes)
        if script.get("series_cast", store.file) != store.file:
            raise ValueError("Kayıt başka bir seriye ait. Önceki üretimin seri adını kullanın.")
        if preview and script.get("series_cast_pending"):
            raise ValueError("Bu bölümün kadrosu henüz kaydedilmedi, önizlenecek ses yok.")
    elif preview or (resume and not draft_path.is_file()):
        raise ValueError("Önceki çalıştırmada bu öykü, süre ve model için senaryo bulunamadı.")
    else:
        if not restoring:
            save(state / "source-mode.txt", b"auto-v1" if auto_split else b"manual")
            save(state / "selected-story.txt", source.relative_to(stories).as_posix().encode())
            save(state / "narrator.txt", narrator.encode())
        snapshot = store.load()
        trust_start = radio_trust.opening(snapshot[0], episode)
        rapport_start = radio_rapport.opening(snapshot[0], episode)
        knowledge_start = radio_knowledge.opening(snapshot[0], episode)
        context = cast_hint(snapshot[0]) + story_guide(snapshot[0], episode)
        if (snapshot[0] or {}).get("theme"):
            context += "\nBu eserin ana müzik teması " + snapshot[0]["theme"]
        ending_guide = SERIAL_ENDING if continues else FINAL_ENDING
        if prepared is not None:
            script = prepared
        elif minutes in LONG_SCENES:
            script = long_script(story, minutes, writer_model, ending_guide, draft_path, valid_script, context, narrator,
                                 roster=snapshot[0], trust_start=trust_start, knowledge_start=knowledge_start,
                                 rapport_start=rapport_start)
            trust_start = script.pop("trust_start", trust_start)
            rapport_start = script.pop("rapport_start", rapport_start)
            knowledge_start = script.pop("knowledge_start", knowledge_start)
        else:
            script = adapt(story, minutes, writer_model, ending_guide, context,
                           validate=lambda item: valid_script(item, minutes), narrator=narrator, roster=snapshot[0])
        if config.get("theme") or script.get("theme") or (snapshot[0] or {}).get("theme"):
            script["theme"] = config.get("theme") or (snapshot[0] or {}).get("theme") or script.get("theme")
            if script["theme"] not in THEMES:
                raise ValueError("Senaryo müzik teması geçersiz.")
        notes = config.get("episodes", {}).get(str(episode), {})
        if prepared and config.get("adaptation") == script.get("adaptation"):
            for event in notes.get("events", []):
                line = script["scenes"][event["scene"] - 1]["lines"][event["line"] - 1]
                slots = [slot for slot in CUE_SLOTS if slot in event]
                if (not slots
                        or ("text" in event and line["text"] != event["text"])
                        or ("before" in event and event["before"] not in CUES)
                        or any(not valid_cue(slot, event[slot]) for slot in slots if slot != "before")):
                    raise ValueError("Efekt işareti güncel replikle eşleşmiyor.")
                for slot in slots:
                    line[slot] = event[slot]
            if notes.get("continuity"):
                script["continuity"] = notes["continuity"]
        valid_script(script, minutes)
        if minutes in LONG_SCENES or continues or episode > 1:
            script["episode"] = {"number": episode, "target_minutes": minutes,
                                 "ending": "Devamı var" if continues else "Final"}
        if script.get("recording_format") == "dialogue-v2":
            script["take_policy"] = TAKE_POLICY
            script["scene_flow_style"] = radio_scene_flow.STYLE
            script["register_style"] = radio_scene_flow.REGISTER
            script["scene_voice_style"] = radio_scene_flow.SCENE_VOICE
            script["prosody_style"] = radio_prosody.STYLE
            script["reply_detail_style"] = radio_reply_detail.STYLE
            script["ensemble_style"] = radio_ensemble.STYLE
            script["response_style"] = "responsive-v2"
            script["emotion_style"] = radio_emotion.STYLE
            script["turn_style"] = radio_exchange.STYLE
            script["completion_style"] = radio_completion.FAMILIAR
            script["floor_style"] = radio_interplay.FLOOR_STYLE
            script["shared_start_style"] = radio_interplay.SHARED_START_STYLE
            script["interplay_style"] = radio_interplay.STYLE
            script["conversation_style"] = radio_interplay.CONVERSATION_STYLE
            script["reply_style"] = radio_reaction.REPLY_STYLE
            script["attunement_style"] = radio_attunement.DYNAMIC
            script["interruption_style"] = radio_interplay.INTERRUPTION_STYLE
            script["spontaneous_style"] = radio_interplay.SPONTANEOUS_STYLE
            script["anticipation_style"] = radio_interplay.ANTICIPATION_STYLE
            script["overlap_style"] = radio_interplay.OVERLAP_STYLE
            script["impulse_style"] = radio_impulse.STYLE
            script["outburst_style"] = radio_outburst.STYLE
            script["tension_style"] = radio_tension.STYLE
            script["influence_style"] = radio_influence.STYLE
            script["voice_style"] = radio_delivery.STYLE
            script["identity_style"] = radio_delivery.IDENTITY_STYLE
            script["speech_style"] = radio_habits.STYLE
            script["rhythm_style"] = radio_habits.RHYTHM_STYLE
            script["address_style"] = radio_address.STYLE
            script["address_priority"] = radio_address.PRIORITY
            script["relationship_style"] = radio_habits.RELATION_STYLE
            script["trust_style"] = radio_address.TRUST_STYLE
            script["rebuild_style"] = radio_address.REBUILD_STYLE
            script["privacy_style"] = radio_privacy.STYLE
            script["trust_start"] = trust_start
            script["rapport_style"] = radio_address.RAPPORT_STYLE
            script["rapport_start"] = rapport_start
            script["knowledge_style"] = radio_knowledge.STYLE
            script["conceal_style"] = radio_knowledge.CONCEAL_STYLE
            script["deception_style"] = radio_subtext.DECEPTION_STYLE
            script["subtext_style"] = radio_subtext.STYLE
            script["mask_style"] = radio_subtext.MASK_STYLE
            script["restraint_style"] = radio_subtext.RESTRAINT_STYLE
            script["mixed_style"] = radio_subtext.MIXED_STYLE
            script["hesitation_style"] = radio_subtext.HESITATION_STYLE
            script["perception_style"] = radio_perception.STYLE
            script["hidden_doubt_style"] = radio_perception.DOUBT_STYLE
            script["challenge_style"] = radio_perception.CHALLENGE_STYLE
            script["guard_style"] = radio_perception.GUARD_STYLE
            script["exposure_style"] = radio_perception.EXPOSURE_STYLE
            script["unsaid_style"] = radio_perception.UNSAID_STYLE
            script["genre_style"] = radio_genre.STYLE
            script["physical_style"] = radio_physical.STYLE
            script["effort_style"] = radio_physical.EFFORT_STYLE
            script["movement_voice_style"] = radio_physical.MOVEMENT_VOICE_STYLE
            script["posture_style"] = radio_physical.POSTURE_STYLE
            script["recovery_style"] = radio_physical.RECOVERY_STYLE
            script["effort_emotion_style"] = radio_physical.EMOTION_STYLE
            script["tears_style"] = radio_physical.TEARS_STYLE
            script["gesture_style"] = radio_physical.GESTURE_STYLE
            script["interaction_style"] = radio_physical.INTERACTION_STYLE
            script["prop_space_style"] = radio_physical.PROP_STYLE
            script["prop_steps_style"] = radio_prop_steps.STYLE
            script["contact_reply_style"] = radio_contact_reply.STYLE
            script["role_motif_style"] = radio_genre.MOTIF_STYLE
            script["story_music_style"] = radio_genre.STORY_STYLE
            script["transition_style"] = radio_genre.TRANSITION_STYLE
            script["story_continues"] = continues
            script["gesture_sync_style"] = radio_physical.SYNC_STYLE
            script["distance_style"] = radio_distance.STYLE
            script["facing_style"] = radio_distance.FACING_STYLE
            script["movement_style"] = radio_distance.MOVEMENT_STYLE
            script["spatial_style"] = radio_distance.SPATIAL_STYLE
            script["blocking_style"] = radio_distance.BLOCKING_STYLE
            script["walking_style"] = radio_distance.WALKING_STYLE
            script["room_style"] = radio_distance.ROOM_STYLE
            script["room_tracking_style"] = radio_distance.TRACKING_STYLE
            script["declick_style"] = radio_declick.STYLE
            script["deesser_style"] = radio_deesser.STYLE
            script["deplosive_style"] = radio_deplosive.STYLE
            script["listening_style"] = radio_listener.STYLE
            script["listener_style"] = radio_listener.LISTENER_STYLE
            script["news_reaction_style"] = radio_listener.NEWS_STYLE
            script["intake_style"] = radio_listener.INTAKE_STYLE
            script["personal_style"] = radio_listener.PERSONAL_STYLE
            script["hurt_style"] = radio_hurt.STYLE
            script["checked_anger_style"] = radio_hurt.CHECK_STYLE
            script["remorse_style"] = radio_hurt.REMORSE_STYLE
            script["affection_style"] = radio_affection.STYLE
            script["reunion_style"] = radio_affection.REUNION_STYLE
            script["reaction_bed_style"] = radio_listener.REACTION_STYLE
            script["return_style"] = radio_rejoin.STYLE
            script["resume_style"] = radio_rejoin.RESUME_STYLE
            script["pace_style"] = radio_pacing.STYLE
            script["disclosure_style"] = radio_disclosure.STYLE
            script["admission_pause_style"] = radio_disclosure.PAUSE_STYLE
            script["reception_style"] = radio_disclosure.RECEPTION_STYLE
            script["confessor_style"] = radio_confessor.STYLE
            script["focus_style"] = radio_focus.STYLE
            script["arc_style"] = radio_line_arc.STYLE
            script["face_style"] = radio_face.STYLE
            script["face_turn_style"] = radio_face.TURN_STYLE
            script["gaze_style"] = radio_face.GAZE_STYLE
            script["sentence_style"] = radio_sentence.STYLE
            script["smile_style"] = radio_smile.STYLE
            script["smile_exchange_style"] = radio_smile.EXCHANGE_STYLE
            script["rethink_style"] = radio_rethink.STYLE
            script["redirect_style"] = radio_rethink.REDIRECT_STYLE
            script["restart_style"] = radio_rethink.RESTART_STYLE
            script["farewell_style"] = radio_rethink.FAREWELL_STYLE
            script["apology_style"] = radio_rethink.APOLOGY_STYLE
            script["apology_reply_style"] = radio_rethink.REPLY_STYLE
            script["subtext_pair_style"] = radio_subtext_pairs.STYLE
            script["tone_repair_style"] = radio_misread.STYLE
            script["lingering_style"] = radio_lingering.STYLE
            script["smalltalk_style"] = radio_smalltalk.STYLE
            script["preparation_style"] = radio_preparation.STYLE
            script["silent_style"] = radio_silent.STYLE
            script["pickup_style"] = radio_pickup.STYLE
            script["dialogue_timing_style"] = radio_rethink.TIMING_STYLE
            script["recall_style"] = radio_rethink.RECALL_STYLE
            script["concession_style"] = radio_rethink.CONCESSION_STYLE
            script["soundscape_style"] = radio_soundscape.STYLE
            script["location_style"] = radio_soundscape.LOCATION_STYLE
            script["window_style"] = radio_soundscape.WINDOW_STYLE
            script["environment_style"] = radio_soundscape.ENVIRONMENT_STYLE
            script["reaction_style"] = radio_startle.STYLE
            script["attention_style"] = radio_startle.ATTENTION_STYLE
            script["refocus_style"] = radio_startle.REFOCUS_STYLE
            script["sound_return_style"] = radio_startle.RETURN_STYLE
            script["shared_sound_style"] = radio_startle.SHARED_STYLE
            script["reassure_style"] = radio_reassure.STYLE
            script["settle_style"] = radio_reassure.SETTLE_STYLE
            script["sound_memory_style"] = radio_startle.memory.STYLE
            script["knowledge_start"] = knowledge_start
            script["diction_style"] = "tr-v1"
            script["articulation_style"] = radio_articulation.STYLE
            script["breath_style"] = radio_breath_plan.DYNAMIC
            script["memory_style"] = radio_memory.STYLE
            script["scene_emotion_style"] = radio_memory.SCENE_STYLE
            if word_check and os.getenv("PILOT_REHEARSAL") == "auto":
                # Never add probes to a cached production, even after a quota pause.
                script["rehearsal_style"] = "cast-v1"
            if narrator:
                script["narrated_by"] = narrator
            script["series_cast"] = store.file
            script["series_cast_pending"] = True
            save(script_path, json.dumps(script, ensure_ascii=False).encode())
    if not preview and script.get("recording_format") == "dialogue-v2":
        if loaded:
            snapshot = store.load()
        pending = script.pop("series_cast_pending", False)
        if isolated:
            try:
                bound, _ = bind_cast(script, snapshot[0], voice_model, recorded=not pending)
                script = {**bound, "series_cast": store.file}
            except RecordingConflict:
                if "series_cast" in script:
                    raise
                print("Bu eski bölüm kendi kayıtlı oyuncularıyla sürdürülüyor. Sonraki bölümler seri kadrosunu kullanacak.",
                      flush=True)
        else:
            script = persist_cast(store, script, voice_model, snapshot, recorded=not pending)
        if pending and script.get("take_policy") in ("scene-v3", "scene-v4", TAKE_POLICY):
            apply_studio_notes(script, source, episode)
        if pending and script.get("subtext_style") == radio_subtext.STYLE:
            radio_subtext.prepare(script, planner=radio_tension.plan)
        initial_trust = script.get("trust_start", [])
        if pending and script.get("trust_style") == radio_address.TRUST_STYLE:
            radio_trust.prepare(script)
        if pending and script.get("knowledge_style") == radio_knowledge.STYLE:
            radio_knowledge.prepare(script)
        if pending and script.get("perception_style") == radio_perception.STYLE:
            radio_perception.prepare(script, planner=radio_tension.plan)
        if pending:
            radio_physical.prepare(script)
            radio_distance.prepare(script)
            radio_soundscape.prepare(script)
            radio_startle.prepare(script)
            radio_subtext.prepare_hesitations(script)
            radio_listener.prepare(script)
            radio_rejoin.prepare(script)
            radio_pacing.prepare(script)
            radio_listener.prepare_news(script)
            radio_hurt.prepare_for_recording(script)
            radio_affection.prepare(script)
            radio_listener.prepare_reactions(script)
            radio_listener.prepare_intakes(script)
            radio_rapport.prepare(script, initial_trust)
            radio_privacy.prepare(script)
            radio_preparation.prepare(script)
            radio_face.prepare(script)
            radio_silent.prepare(script)
        if pending and script.get("take_policy") == TAKE_POLICY and (snapshot[0] or {}).get("voice_profiles"):
            script["voice_profiles"] = snapshot[0]["voice_profiles"]
    voices = VOICES
    if script.get("recording_format") == "dialogue-v2":
        recording = script.get("recording", {})
        voices = recording.get("voices")
        voice_model = recording.get("model")
        slots = {"A", "B", "N"} | set(script.get("cast", {}))
        if (not isinstance(voice_model, str) or not voice_model.strip() or not isinstance(voices, dict)
                or set(voices) != slots or not all(isinstance(v, str) and v.strip() for v in voices.values())
                or len(set(voices.values())) != len(slots)):
            raise ValueError("Senaryoda kayıtlı oyuncu sesleri veya ses modeli eksik.")
    prefix = []
    preview_frames = 0
    if prepared is not None and not preview:
        revise_narration(script, source, minutes, episode, state, voice_model)
    scenes = recording_scenes(script, voice_model)
    if not preview:
        radio_reaction.freeze_replies(script, scenes)
        radio_focus.freeze(script, scenes)
        radio_line_arc.freeze(script, scenes)
        radio_face.freeze(script, scenes)
        radio_rejoin.freeze(script, scenes)
        radio_sentence.freeze(script, scenes)
        radio_smile.freeze(script, scenes)
        radio_breath_plan.freeze(script, scenes)
        radio_rethink.freeze(script, scenes)
        radio_hurt.freeze(script, scenes)
        radio_rapport.freeze(script, scenes)
        radio_trust.freeze(script, scenes)
        radio_privacy.freeze(script, scenes)
        radio_disclosure.freeze(script, scenes)
        radio_knowledge.freeze(script, scenes)
        radio_listener.freeze_intakes(script, scenes)
        radio_subtext.freeze_readings(script, scenes)
        radio_perception.freeze(script, scenes)
        radio_affection.freeze(script, scenes)
        radio_physical.freeze(script, scenes)
        radio_startle.freeze(script, scenes)
        radio_reassure.freeze(script, scenes)
        radio_outburst.freeze(script, scenes)
        radio_influence.freeze(script, scenes)
        radio_subtext_pairs.freeze(script, scenes)
        radio_misread.freeze(script, scenes)
        radio_lingering.freeze(script, scenes)
        radio_smalltalk.freeze(script, scenes)
        radio_preparation.freeze(script, scenes)
        radio_scene_flow.freeze(script, scenes)
        radio_pickup.freeze(script, scenes)
        radio_prosody.freeze(script, scenes)
        radio_reply_detail.freeze(script, scenes)
        radio_ensemble.freeze(script, scenes)
        save(script_path, json.dumps(script, ensure_ascii=False).encode())
        save(output / "senaryo.json", json.dumps(script, ensure_ascii=False, indent=2).encode())
    announce = not preview and os.getenv("PILOT_ANNOUNCEMENTS") == "1"
    coach = None
    if not preview and script.get("take_policy") == TAKE_POLICY and script.get("recording"):
        from radio_voice import VoiceCoach
        coach = VoiceCoach(script, state)
        if not word_check:
            coach.cast_check = None
    if not preview:
        total = sum(len(scene["lines"]) for scene in scenes)
        if announce:
            total += 2
            print("Açılış ve kapanış anonsları tahmine dahildir.", flush=True)
        words = sum(len(line["text"].split()) for scene in scenes for line in scene["lines"])
        print(f"Plan: {words} sözcük, yaklaşık {words/125:.1f}–{words/95:.1f} dk. "
              f"İlk geçişte {total} ses ve {total if word_check else 0} döküm isteği öngörülüyor.", flush=True)
        print(f"Senaryo için {total} ses kaydı planlandı. Onaylı kayıtlar yeniden kullanılır. "
              "Tekrarlar ek istek gerektirebilir.", flush=True)
    takes = [(sn, ln, line) for sn, scene in enumerate(scenes, 1)
             for ln, line in enumerate(scene["lines"], 1)]
    batches = [takes]
    if coach and script.get("rehearsal_style") == "cast-v1":
        import radio_rehearsal as rehearsal
        if not word_check:
            raise ValueError("Karakter provası olan kayıt için kelime denetimiyle devam edin.")
        folder = state / ("prova-" + script_path.stem)
        if script.get("rehearsed"):
            rehearsal.restore_cast(script, coach, folder)
            if (folder / rehearsal.PAGE).is_file():
                save(output / rehearsal.PAGE, (folder / rehearsal.PAGE).read_bytes())
        else:
            roles, early, remaining = rehearsal.plan(takes, coach.refs)
            batches = [early, remaining]
            missing = {name for name, mode in roles if (name, mode) not in coach.refs}
            print(f"Karakter provası · Önce bölümün {len(early)} bağımsız kaydı okunacak. "
                  f"Eksik sesler için en fazla {2*len(missing)} ek kısa kayıt gerekebilir.", flush=True)
    for batch_index, batch in enumerate(batches):
        if batch_index:
            rehearsal.rehearse(script, coach, roles, folder, text_model, speak, verify, save)
            save(script_path, json.dumps(script, ensure_ascii=False).encode())
            save(output / "senaryo.json", json.dumps(script, ensure_ascii=False, indent=2).encode())
            save(output / rehearsal.PAGE, (folder / rehearsal.PAGE).read_bytes())
        positions = {(sn, ln) for sn, ln, _ in batch}
        for sn, ln, line in batch:
            scene = scenes[sn-1]
            slot = f"{sn:02d}-{ln:02d}"
            pcm_file, receipt = state / (slot + ".pcm"), state / (slot + ".ok")
            turns = line.get("turns")
            signature = _take_id(line, script.get("recording_format"), voices, voice_model, word_check, text_model)
            if not turns:
                voice = voices[line["speaker"]]
            if (not preview and word_check and script.get("pickup_style") == radio_pickup.STYLE
                    and script.get("recording_format") == "dialogue-v2" and (sn, ln+2) in positions
                    and scene["lines"][ln].get("_pickup")):
                _capture_pickup(state, sn, ln, line, scene["lines"][ln], scene["lines"][ln+1],
                                voices, voice_model, text_model, coach)
            if pcm_file.is_file() and receipt.is_file():
                digest = hashlib.sha256(pcm_file.read_bytes()).hexdigest()
                saved = receipt.read_text(encoding="ascii")
                if saved == signature + digest:
                    print(f"{slot} onaylı kayıt kullanılıyor.", flush=True)
                    if coach:
                        coach.restore(pcm_file, turns or [line])
                    if preview:
                        if ln == 1:
                            prefix.append({**scene, "lines": []})
                        prefix[-1]["lines"].append(line)
                        preview_frames += pcm_file.stat().st_size // 2
                        if not full_preview and preview_frames >= 90 * 24000:
                            return render_preview(prefix, state, output)
                    continue
                if (resume or preview) and saved.endswith(digest):
                    raise ValueError("Onaylı kaydın ayarları farklı. Önceki model ve denetim seçimiyle devam edin.")
            if preview:
                return render_preview(prefix, state, output, script if full_preview else None)
            split_marker = state / (slot + "-" + signature + ".separate")
            pending = split_marker.with_suffix(".pending")
            joint_retry = split_marker.with_suffix(".joint")
            last_mismatch = None
            for attempt in range(3 if turns and coach else 2):
                print(f"{slot} seslendiriliyor (deneme {attempt + 1}).", flush=True)
                if turns and split_marker.is_file():
                    pcm = recover_exchange(turns, slot, signature, state, voice_model, text_model, word_check,
                                           voices, coach)
                    save(pcm_file, pcm)
                    save(receipt, (signature + hashlib.sha256(pcm).hexdigest()).encode("ascii"))
                    break
                if pending.is_file():
                    print(f"{slot} önceki ses kaydı tekrar kontrol ediliyor.", flush=True)
                    pcm = pending.read_bytes()
                elif turns:
                    directed = turns
                    if joint_retry.is_file():
                        hint = joint_retry.read_text(encoding="utf-8").strip()
                        directed = _joint_retake_turns(turns, hint)
                    pcm = speak_dialogue(directed, voices, voice_model)
                else:
                    direction = (retake_direction(line["direction"], last_mismatch, text=line["text"])
                                 if attempt else line["direction"])
                    pcm = speak(retake_text(line["text"], last_mismatch), direction, voice, voice_model)
                try:
                    checked = pcm
                    frames = verify_take(pcm, line["text"], text_model, word_check, pending)
                except QualityMismatch as exc:
                    last_mismatch = exc
                    if turns:
                        if coach and not joint_retry.exists():
                            save(joint_retry, _joint_hint(turns, exc).encode("utf-8"))
                            print("Sözler uyuşmadı. Aynı iki oyuncu birlikte bir kez daha deneyecek.", flush=True)
                            continue
                        save(split_marker, b"")
                        print("Ortak kayıt kelime kontrolünden geçmedi. İki oyuncu ayrı doğrulanacak.", flush=True)
                    elif attempt:
                        raise
                    continue
                if coach:
                    # A successful diction retake can still have a different voice.
                    # VoiceCoach owns the per-take and per-episode retry limits.
                    timing = {hashlib.sha256(checked).digest(): frames}
                    pcm = choose_take(coach, slot, pcm, turns or [line], voices, voice_model, text_model,
                                      word_check, timing=timing)
                    frames = timing.get(hashlib.sha256(pcm).digest())
                if turns:
                    pcm = tighten_dialogue_pauses(pcm, turns, marks=frames)
                if coach:
                    coach.learn(pcm, turns or [line], marks=frames)
                save(pcm_file, pcm)
                radio_wordmarks.store(pcm_file, pcm, line["text"], frames, save)
                save(receipt, (signature + hashlib.sha256(pcm).hexdigest()).encode("ascii"))
                break
    if preview:
        return render_preview(prefix, state, output, script if full_preview else None)
    extra = {}
    if announce:
        import radio_announcer
        info = radio_announcer.programme(book, script, episode, continues, voices,
                                         prelude=config.get("announcement_prelude", ""))
        extra["announcements"] = radio_announcer.record(info, state, voice_model, text_model, word_check,
                                                        save, verify_take)
    result = render(scenes, state, output, **extra)
    if (output / "pilot.mp3").is_file():
        from radio_director import prepare as prepare_sound_plan
        prepare_sound_plan(script, output)
    if not isolated and coach and word_check and (output / "pilot.mp3").is_file():
        try:
            coach.persist(store)
        except (OSError, RuntimeError):
            print("Ses profilleri kaydedilemedi. Tamamlanan MP3 korundu.", flush=True)
    has_history = (script.get("continuity") or "trust_end" in script or "rapport_end" in script
                   or script.get("knowledge_end"))
    if not isolated and has_history and (output / "pilot.mp3").is_file():
        for _ in range(3):
            roster, version = store.load()
            if not roster or roster.get("previous", {}).get("episode", 0) > episode:
                break
            note = continuity(script, episode)
            if script.get("trust_end"):
                note["trust"] = script["trust_end"]
            if script.get("rapport_end"):
                note["rapport"] = script["rapport_end"]
            if script.get("knowledge_end"):
                note["knowledge"] = script["knowledge_end"]
            if roster.get("previous") == note:
                break
            try:
                if store.commit({**roster, "previous": note}, version):
                    break
            except (OSError, RuntimeError):
                print("Bölüm notu güncellenemedi. Tamamlanan MP3 korundu.", flush=True)
                break
        else:
            print("Önceki bölüm notu kadroya yazılamadı. Ses dosyası korundu.", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", default="son-vapur.txt")
    parser.add_argument("--minutes", type=int, choices=DURATIONS, default=3)
    parser.add_argument("--episode", type=int, default=1)
    parser.add_argument("--ending", choices=ENDINGS, default="Otomatik")
    parser.add_argument("--series", default="", help="Ayrı dosyalardaki bölümler için ortak seri adı")
    parser.add_argument("--narrator", default=os.getenv("PILOT_NARRATOR", ""), help="Olayları anlatan karakter")
    parser.add_argument("--qa", choices=("kelime", "teknik"), default="kelime")
    parser.add_argument("--state", type=Path, default=Path("pilot-state"))
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--full-preview", action="store_true", help="İlk eksik kayda kadar stüdyo önizlemesi hazırla")
    parser.add_argument("--auto-split", action="store_true", default=os.getenv("PILOT_AUTO_SPLIT") == "true",
                        help="Ayraçsız kitabı hedef süreye göre böl")
    parser.add_argument("--plan-only", action="store_true", help="API çağırmadan bölüm planını göster")
    parser.add_argument("--isolated", action="store_true", help="Paylaşılan seri dosyalarını değiştirmeden çalıştır")
    args = parser.parse_args()
    from sync_stories import resolve_choice
    restoring = args.resume or args.preview or args.full_preview or os.getenv("GITHUB_RUN_ATTEMPT", "1") != "1"
    args.story = resolve_choice(args.story, "radyo.yml", ROOT,
                                restored=args.state if restoring and not args.plan_only else None)
    if args.plan_only:
        show_plan(args.story, args.minutes, args.auto_split)
    else:
        from daily import match_pilot
        if restoring and any(args.state.glob("*.json")):
            args.resume = True
        prepared = match_pilot(args.story, args.minutes, args.auto_split, args.episode,
                               args.narrator, args.series, args.ending, args.state)
        if prepared:
            print("Onaylı hazır senaryo kullanılacak.", flush=True)
        print(run(args.story, args.minutes, args.qa == "kelime", args.state, args.output,
                  resume=args.resume, preview=args.preview, episode=args.episode, ending=args.ending,
                  series=args.series, auto_split=args.auto_split, narrator=args.narrator, prepared=prepared,
                  isolated=args.isolated, full_preview=args.full_preview))
