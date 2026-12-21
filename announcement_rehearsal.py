"""A bounded, dialogue-free presenter audition for an existing episode."""
import argparse
import json
import os
from pathlib import Path
import wave

import pilot_gemini
import pilot_qa
import radio_announcer as ann


def rehearse(folder, env, *, live=False):
    title = ann.checked_line(env["ANNOUNCER_TITLE"], 100)
    episode = int(env["ANNOUNCER_EPISODE"])
    part = env.get("ANNOUNCER_PART", "ikisi")
    if not title or not 1 <= episode <= 9999 or part not in ("intro", "outro", "ikisi"):
        raise ValueError("Eser adını, bölüm numarasını ve anons seçimini kontrol edin.")
    info = ann.programme("", dict(title=title), episode, env.get("ANNOUNCER_END") != "true", {},
                         prelude=env.get("ANNOUNCER_PRELUDE", ""))
    kinds = ("intro", "outro") if part == "ikisi" else (part,)
    info["model"] = env.get("PILOT_TTS_MODEL") or pilot_gemini.DEFAULT_TTS_MODEL
    model = env.get("PILOT_TEXT_MODEL") or pilot_gemini.DEFAULT_TEXT_MODEL
    if not live:
        return [info[kind] for kind in kinds]

    folder.mkdir(parents=True, exist_ok=False)
    results = info["verified"] = {}
    for kind in kinds:
        pcm = ann.speak(info[kind], ann.direction(kind), info["voice"], info["model"])
        pilot_qa.verify(pcm, info[kind], model, transcribe=False)
        try:
            pilot_qa.verify(pcm, info[kind], model, second_opinion=True)
            results[kind] = True
        except RuntimeError as error:
            results[kind] = False
            print(f"{kind} kelime denetimi tamamlanamadı ({type(error).__name__}). Elle dinleyin.")
        suffix = "" if results[kind] else "-incele"
        with wave.open(str(folder / (kind + suffix + ".wav")), "wb") as stream:
            stream.setparams((1, 2, ann.SR, 0, "NONE", "not compressed"))
            stream.writeframes(pcm)
        (folder/"anons.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
    if not all(results.values()):
        raise RuntimeError("Kontrol bekleyen kayıtları dinlemeden kullanmayın.")
    return list(results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--live", action="store_true")
    print(rehearse(Path("anons"), os.environ, live=cli.parse_args().live))
