"""A bounded, dialogue-free presenter audition for an existing episode."""
import argparse
import json
import os
import subprocess
from pathlib import Path
import wave

import pilot_gemini
import pilot_qa
import radio_announcer as ann
from radio_profiles import THEMES


def read_previous(folder, info, kind):
    data = json.loads((folder/"anons.json").read_text(encoding="utf8"))
    if any(info[k] != data.get(k) for k in ("episode", "title", "voice", kind)):
        raise ValueError("Önceki anons, istenen eser veya bölümle eşleşmiyor.")
    info["model"] = data["model"]
    name = kind if data["verified"][kind] else kind + "-incele"
    with wave.open(str(folder/(name+".wav")), "rb") as wav:
        if (wav.getparams()[:3] != (1, 2, ann.SR) or wav.getnframes() > 45*ann.SR):
            raise ValueError("Prova ses biçimi veya süresi geçersiz.")
        return wav.readframes(wav.getnframes()), data["verified"][kind] is True


def rehearse(folder, env, *, live=False):
    title = ann.checked_line(env["ANNOUNCER_TITLE"], 100)
    episode = int(env["ANNOUNCER_EPISODE"])
    part = env.get("ANNOUNCER_PART", "ikisi")
    if not title or not 1 <= episode <= 9999 or part not in ("intro", "outro", "ikisi"):
        raise ValueError("Eser adını, bölüm numarasını ve anons seçimini kontrol edin.")
    theme = env.get("ANNOUNCER_THEME") or "dram"
    if theme not in THEMES:
        raise ValueError("Anons müziği seçimini kontrol edin.")
    info = ann.programme("", dict(title=title, theme=theme), episode, env.get("ANNOUNCER_END") != "true", {},
                         prelude=env.get("ANNOUNCER_PRELUDE", ""))
    kinds = ("intro", "outro") if part == "ikisi" else (part,)
    info["model"] = env.get("PILOT_TTS_MODEL") or pilot_gemini.DEFAULT_TTS_MODEL
    model = env.get("PILOT_TEXT_MODEL") or pilot_gemini.DEFAULT_TEXT_MODEL
    if not live:
        return [info[kind] for kind in kinds]

    folder.mkdir(parents=True, exist_ok=False)
    results = info["verified"] = {}
    for kind in kinds:
        verified = False
        if env.get("ANNOUNCER_SOURCE"):
            pcm, verified = read_previous(folder.parent/"previous", info, kind)
        else:
            pcm = ann.speak(ann.speech_text(info[kind]), ann.direction(kind), info["voice"], info["model"])
        pilot_qa.verify(pcm, info[kind], model, transcribe=False)
        try:
            if not verified:
                pilot_qa.verify(pcm, info[kind], model, second_opinion=True)
            results[kind] = True
        except RuntimeError as error:
            results[kind] = False
            detail = str(error) if isinstance(error, pilot_qa.QualityMismatch) else type(error).__name__
            print(f"{kind} kelime denetimi tamamlanamadı ({detail}). Elle dinleyin.")
        suffix = "" if results[kind] else "-incele"
        with wave.open(str(folder / (kind + suffix + ".wav")), "wb") as stream:
            stream.setparams((1, 2, ann.SR, 0, "NONE", "not compressed"))
            stream.writeframes(pcm)
        (folder/"anons.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
    if not all(results.values()):
        raise RuntimeError("Kontrol bekleyen kayıtları dinlemeden kullanmayın.")
    return list(results)


def mix(folder):
    """A music-only remix needs neither credentials nor fresh synthesis."""
    import numpy as np
    info = json.loads((folder/"anons.json").read_text(encoding="utf8"))
    for kind in ("intro", "outro"):
        if info["verified"].get(kind) is not True:
            continue
        pcm, _ = read_previous(folder, info, kind)
        voice, bed = ann.programme_audio((info, {kind: pcm}), kind)
        stereo = np.ascontiguousarray(bed + voice[:, None], dtype="<f4")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ac", "2",
                        "-ar", str(ann.SR), "-i", "pipe:0", "-af", "loudnorm=I=-16:TP=-2:LRA=11",
                        "-ar", "48000", "-b:a", "192k", str(folder / (kind + ".mp3"))],
                       input=stereo.tobytes(), check=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--mix", action="store_true")
    args = cli.parse_args()
    if args.mix:
        mix(Path("anons"))
    else:
        print(rehearse(Path("anons"), os.environ, live=args.live))
