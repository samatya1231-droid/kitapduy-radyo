"""Build a short Turkish radio play on a GitHub-hosted runner."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from pilot_gemini import DEFAULT_TEXT_MODEL, DEFAULT_TTS_MODEL, adapt, speak, speak_dialogue
from pilot_mix import _dialogue_bounds, render
from pilot_qa import QualityMismatch, verify

ROOT = Path(__file__).resolve().parent
VOICES = {"A": "Kore", "B": "Charon", "N": "Aoede"}
AMBIENCES = {"none", "room", "rain", "station", "harbor"}
CUES = {"none", "bell", "knock", "footsteps", "paper"}


def identity(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def save(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def valid_script(script):
    if not isinstance(script, dict) or not isinstance(script.get("title"), str) or not script["title"].strip():
        raise ValueError("Senaryoda oyun adı eksik.")
    scenes = script.get("scenes")
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 6:
        raise ValueError("Pilot bir ila altı sahne içermeli.")
    count = 0
    ids = set()
    for scene in scenes:
        if not isinstance(scene, dict) or scene.get("ambience") not in AMBIENCES:
            raise ValueError("Sahne veya ortam seçimi geçersiz.")
        scene_id = scene.get("id")
        if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in ids:
            raise ValueError("Her sahnenin ayrı bir kimliği olmalı.")
        ids.add(scene_id)
        lines = scene.get("lines")
        if not isinstance(lines, list) or not lines:
            raise ValueError("Sahnede replik bulunamadı.")
        for line in lines:
            count += 1
            if (not isinstance(line, dict) or line.get("speaker") not in VOICES
                    or line.get("before") not in CUES
                    or type(line.get("pause_ms")) is not int or not 0 <= line["pause_ms"] <= 1500
                    or not isinstance(line.get("text"), str) or not 1 <= len(line["text"].strip()) <= 450
                    or len(line["text"]) > 450 or not isinstance(line.get("direction"), str)
                    or len(line["direction"]) > 250):
                raise ValueError(f"{count}. repliğin senaryo alanları geçersiz.")
    if count > 48:
        raise ValueError("Pilot başına en fazla 48 replik kullanılabilir.")
    return script


def render_preview(scenes, state, output):
    if not scenes:
        raise ValueError("Oyunun başlangıcında önizlenebilecek onaylı replik bulunamadı.")
    with TemporaryDirectory(dir=output) as temp:
        mp3 = render(scenes, state, Path(temp))
        path = mp3.replace(output / "onizleme.mp3")
    count = sum(len(line.get("turns", [line])) for scene in scenes for line in scene["lines"])
    print(f"Önizleme hazır. Başlangıçtan itibaren {count} onaylı replik kullanıldı.", flush=True)
    return path


def recording_scenes(script, model):
    if script.get("recording_format") != "dialogue-v1" or not model.startswith("gemini-3.8-"):
        return script["scenes"]
    scenes = []
    for scene in script["scenes"]:
        lines = scene["lines"]
        takes = []
        i = 0
        while i < len(lines):
            first = lines[i]
            second = lines[i + 1] if i + 1 < len(lines) else None
            if (second and {first["speaker"], second["speaker"]} == {"A", "B"}
                    and first["pause_ms"] <= 250 and second["before"] == "none"
                    and len(first["text"]) + len(second["text"]) + 1 <= 450):
                takes.append({"speaker": "AB", "turns": [first, second], "before": first["before"],
                              "text": first["text"] + " " + second["text"], "pause_ms": second["pause_ms"]})
                i += 2
            else:
                takes.append(first)
                i += 1
        scenes.append({**scene, "lines": takes})
    return scenes


def recover_exchange(turns, slot, signature, state, voice_model, text_model, word_check):
    """Keep the verified half of an exchange if the other actor needs a retake."""
    parts = []
    for index, turn in enumerate(turns):
        key = identity("solo-recovery", signature, index)
        path = state / (slot + "-" + key + ".pcm")
        receipt = path.with_suffix(".ok")
        pcm = path.read_bytes() if path.is_file() and receipt.is_file() else b""
        if not pcm or receipt.read_text(encoding="ascii") != hashlib.sha256(pcm).hexdigest():
            pcm = speak(turn["text"], turn["direction"], VOICES[turn["speaker"]], voice_model)
            verify(pcm, turn["text"], text_model, transcribe=word_check)
            save(path, pcm)
            save(receipt, hashlib.sha256(pcm).hexdigest().encode("ascii"))
        start, end = _dialogue_bounds(io.BytesIO(pcm), len(pcm))
        parts.append(pcm[start:end])
    return parts[0] + bytes(48 * turns[0]["pause_ms"]) + parts[1]


def run(story_file, minutes, word_check, state, output, resume=False, preview=False):
    stories = (ROOT / "stories").resolve()
    source = (stories / story_file).resolve()
    if not source.is_relative_to(stories) or source.suffix.lower() != ".txt" or not source.is_file():
        raise ValueError("stories klasöründe bir .txt öyküsü seçilmeli.")
    story = source.read_text(encoding="utf-8-sig").strip()
    if not 1 <= len(story) <= 16000 or minutes not in (2, 3, 5):
        raise ValueError("Pilot için en fazla 16.000 karakter ve 2, 3 veya 5 dakika seçilebilir.")
    text_model = os.environ.get("PILOT_TEXT_MODEL") or DEFAULT_TEXT_MODEL
    voice_model = os.environ.get("PILOT_TTS_MODEL") or DEFAULT_TTS_MODEL
    state.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    script_path = state / (identity("script-v1", story, minutes, text_model) + ".json")
    if script_path.exists():
        script = valid_script(json.loads(script_path.read_text(encoding="utf-8")))
    elif resume or preview:
        raise ValueError("Önceki çalıştırmada bu öykü, süre ve model için senaryo bulunamadı.")
    else:
        script = valid_script(adapt(story, minutes, text_model))
        save(script_path, json.dumps(script, ensure_ascii=False).encode())
    if not preview:
        save(output / "senaryo.json", json.dumps(script, ensure_ascii=False, indent=2).encode())
    prefix = []
    preview_frames = 0
    scenes = recording_scenes(script, voice_model)
    for sn, scene in enumerate(scenes, 1):
        for ln, line in enumerate(scene["lines"], 1):
            slot = f"{sn:02d}-{ln:02d}"
            pcm_file, receipt = state / (slot + ".pcm"), state / (slot + ".ok")
            turns = line.get("turns")
            if turns:
                signature = identity("dialogue-v1", [(t["text"], t["direction"], t["speaker"], VOICES[t["speaker"]])
                                                     for t in turns], voice_model, word_check, text_model if word_check else "")
            else:
                voice = VOICES[line["speaker"]]
                signature = identity("speech-v1", line["text"], line["direction"], voice, voice_model,
                                     word_check, text_model if word_check else "")
            if pcm_file.is_file() and receipt.is_file():
                digest = hashlib.sha256(pcm_file.read_bytes()).hexdigest()
                saved = receipt.read_text(encoding="ascii")
                if saved == signature + digest:
                    print(f"{slot} onaylı kayıt kullanılıyor.", flush=True)
                    if preview:
                        if ln == 1:
                            prefix.append({**scene, "lines": []})
                        prefix[-1]["lines"].append(line)
                        preview_frames += pcm_file.stat().st_size // 2
                        if preview_frames >= 90 * 24000:
                            return render_preview(prefix, state, output)
                    continue
                if (resume or preview) and saved.endswith(digest):
                    raise ValueError("Onaylı kaydın ayarları farklı. Önceki model ve denetim seçimiyle devam edin.")
            if preview:
                return render_preview(prefix, state, output)
            split_marker = state / (slot + "-" + signature + ".separate")
            for attempt in range(2):
                print(f"{slot} seslendiriliyor (deneme {attempt + 1}).", flush=True)
                if turns and split_marker.is_file():
                    pcm = recover_exchange(turns, slot, signature, state, voice_model, text_model, word_check)
                    save(pcm_file, pcm)
                    save(receipt, (signature + hashlib.sha256(pcm).hexdigest()).encode("ascii"))
                    break
                pcm = (speak_dialogue(turns, VOICES, voice_model) if turns else
                       speak(line["text"], line["direction"], voice, voice_model))
                try:
                    verify(pcm, line["text"], text_model, transcribe=word_check)
                except QualityMismatch:
                    if attempt:
                        raise
                    if turns:
                        save(split_marker, b"")
                        print("Ortak kayıt kelime kontrolünden geçmedi. İki oyuncu ayrı doğrulanacak.", flush=True)
                    continue
                save(pcm_file, pcm)
                save(receipt, (signature + hashlib.sha256(pcm).hexdigest()).encode("ascii"))
                break
    if preview:
        return render_preview(prefix, state, output)
    return render(scenes, state, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", default="son-vapur.txt")
    parser.add_argument("--minutes", type=int, choices=(2, 3, 5), default=3)
    parser.add_argument("--qa", choices=("kelime", "teknik"), default="kelime")
    parser.add_argument("--state", type=Path, default=Path("pilot-state"))
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    print(run(args.story, args.minutes, args.qa == "kelime", args.state, args.output,
              resume=args.resume, preview=args.preview))
