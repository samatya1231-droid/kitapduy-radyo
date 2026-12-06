"""A returning speaker audition using three lines from Son Vapur."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from pilot import VOICES, recording_scenes
from pilot_gemini import DEFAULT_TEXT_MODEL, DEFAULT_TTS_MODEL, _prepare_performances, speak_dialogue
from pilot_mix import render
from pilot_qa import verify


def rehearse(output):
    # Kemal catches Derya's jar before it breaks on the pier.
    lines = [
        {"character": "Kemal", "text": "Ben olsam böyle havada maya taşımam.",
         "direction": "Kavanozu uzatırken Derya'ya hafifçe takıl.",
         "before": "none", "pause_ms": 150},
        {"character": "Derya", "text": "Annem de öyle diyor. Ama her hafta unutuyor.",
         "direction": "İlk cümlede ona hak ver. İkincisinde annenin alışkanlığına gülümse.",
         "before": "none", "pause_ms": 220},
        {"character": "Kemal", "text": "Belki de unutmuyordur.",
         "direction": "Derya'nın söylediğini düşün. Cevabı ikinizin arasında bırak.",
         "before": "none", "pause_ms": 650},
    ]
    cast = {"B": {"name": "Kemal", "delivery": "Tok, sıcak bir sesle, sözleri aceleye getirmeden konuş."},
            "A": {"name": "Derya", "delivery": "Açık ve canlı bir sesle, gündelik Türkçeyle konuş."}}
    script = _prepare_performances({"cast": cast, "scenes": [{"ambience": "harbor", "lines": lines}]})
    model = os.environ.get("PILOT_TTS_MODEL") or DEFAULT_TTS_MODEL
    text_model = os.environ.get("PILOT_TEXT_MODEL") or DEFAULT_TEXT_MODEL
    scenes = recording_scenes(script, model)
    if len(scenes[0]["lines"]) != 1:
        raise ValueError("Seçilen ses modeli bu üç repliği ortak kaydedemiyor.")
    take, = scenes[0]["lines"]
    pcm = speak_dialogue(take["turns"], VOICES, model)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp)
        (work / "01-01.pcm").write_bytes(pcm)
        verify(pcm, take["text"], text_model, transcribe=False)
        try:
            verify(pcm, take["text"], text_model, transcribe=True, second_opinion=True)
        except RuntimeError:
            render(scenes, work, work).replace(output / "kontrol-bekleyen-prova.mp3")
            raise
        return render(scenes, work, work).replace(output / "oyunculuk-provasi.mp3")


if __name__ == "__main__":
    print(rehearse(Path("output")))
