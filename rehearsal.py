"""A short, fixed two-actor audition from the original Son Vapur story."""
from pathlib import Path
from tempfile import TemporaryDirectory

from pilot import VOICES, recording_scenes
from pilot_gemini import DEFAULT_TEXT_MODEL, speak_dialogue
from pilot_mix import render
from pilot_qa import QualityMismatch, verify


def rehearse(output):
    # Derya has just noticed that Kemal could board the ferry himself.
    lines = [
        {"speaker": "B", "text": "Eve giden vapurda.", "direction": "Mektubu cebinde tut. Bunu kendine de hatırlatır gibi, alçak sesle söyle.",
         "before": "none", "pause_ms": 150},
        {"speaker": "A", "text": "O vapur bu değil mi?", "direction": "Kemal'e dön. Türkiye Türkçesiyle, sesini kısmadan, ufak bir şaşkınlıkla sor.",
         "before": "none", "pause_ms": 650},
    ]
    script = {"recording_format": "dialogue-v1", "scenes": [{"ambience": "harbor", "lines": lines}]}
    model = "gemini-3.8-flash-lite-tts"
    scenes = recording_scenes(script, model)
    take = scenes[0]["lines"][0]
    pcm = speak_dialogue(take["turns"], VOICES, model)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp)
        (work / "01-01.pcm").write_bytes(pcm)
        verify(pcm, take["text"], DEFAULT_TEXT_MODEL, transcribe=False)
        try:
            verify(pcm, take["text"], DEFAULT_TEXT_MODEL, transcribe=True, second_opinion=True)
        except QualityMismatch:
            render(scenes, work, work).replace(output / "kontrol-bekleyen-prova.mp3")
            raise
        return render(scenes, work, work).replace(output / "oyunculuk-provasi.mp3")


if __name__ == "__main__":
    print(rehearse(Path("output")))
