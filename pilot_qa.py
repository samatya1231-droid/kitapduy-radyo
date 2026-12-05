"""Local PCM checks and optional independent Turkish speech transcription."""

import array
import base64
import difflib
import io
import re
import sys
import unicodedata
import wave

from pilot_gemini import generate_content


class QualityMismatch(RuntimeError):
    """The recording should be regenerated."""


def _check_pcm(pcm, text):
    if not pcm or len(pcm) % 2:
        raise QualityMismatch("Ses boş veya 16 bit PCM örnekleri eksik.")
    if pcm.startswith((b"RIFF", b"RF64", b"OggS", b"fLaC", b"ID3")):
        raise QualityMismatch("Ham PCM yerine kapsayıcılı ses verisi geldi.")

    # The interface supplies signed little-endian 24 kHz mono PCM.
    # Its sample rate and channel count are not encoded in the bytes.
    duration = len(pcm) / 48000
    min_duration = max(0.15, sum(c.isalnum() for c in text) / 40)
    if duration < min_duration:
        raise QualityMismatch(f"Ses replik için fazla kısa ({duration:.2f} saniye).")

    # Check 20 ms windows. DC offset and isolated clicks must not make a
    # silent recording pass. Process a window at a time to bound memory.
    active_samples = 0
    clipped_samples = 0
    for offset in range(0, len(pcm), 960):
        samples = array.array("h", pcm[offset:offset + 960])
        if sys.byteorder != "little":
            samples.byteswap()
        if max(samples) - min(samples) >= 128:
            active_samples += len(samples)
            clipped_samples += sum(value >= 32760 or value <= -32760 for value in samples)
    if active_samples < 24000 * min_duration * 0.45:
        raise QualityMismatch("Kayıtta repliği karşılayacak kadar duyulabilir ses yok.")
    if clipped_samples > 0.5 * active_samples:
        raise QualityMismatch("Ses örneklerinin çoğu kayıt aralığının sınırında kesilmiş.")


def _words(text):
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({"I": "ı", "İ": "i", "’": "'", "ʼ": "'"})).lower()
    text = text.translate(str.maketrans({"â": "a", "î": "i", "û": "u", "'": ""}))
    # Preserve numeric signs and percentages, which change the spoken text.
    text = re.sub(r"(?<!\w)[−-](?=\d)", " eksi ", text)
    text = re.sub(r"\+(?=\d)", " artı ", text).replace("%", " yüzde ")
    return re.findall(r"[^\W_]+", text)


def verify(pcm: bytes, text: str, model: str, *, transcribe: bool = True) -> None:
    """Raise QualityMismatch for bad audio or RuntimeError for unavailable STT."""
    if not isinstance(text, str) or not 1 <= len(text) <= 450 or not _words(text):
        raise ValueError("Replik 1–450 karakter olmalı ve okunabilir bir sözcük içermeli.")
    _check_pcm(pcm, text)
    if not transcribe:
        return
    if not model or not model.strip():
        raise ValueError("Kelime kontrolü için bir döküm modeli gerekli.")

    wav = io.BytesIO()
    with wave.open(wav, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(24000)
        stream.writeframes(pcm)
    response = generate_content(model, {
        "contents": [{"role": "user", "parts": [
            {"text": "Yalnızca kayıtta duyulan Türkçe sözleri aynen yaz. Sözcükleri "
                     "tamamlama veya düzeltme. Tekrarları koru. Giriş, yorum veya "
                     "konuşmacı etiketi ekleme. Hiç konuşma duyulmuyorsa [SES YOK] yaz."},
            {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav.getvalue()).decode("ascii")}},
        ]}],
        "generationConfig": {"temperature": 0},
    })
    try:
        parts = response["candidates"][0]["content"]["parts"]
        transcript = "".join(part["text"] for part in parts
                             if isinstance(part.get("text"), str) and not part.get("thought")).strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RuntimeError("Ses kontrol servisi kullanılabilir döküm döndürmedi.") from exc
    if not transcript:
        raise RuntimeError("Ses kontrol servisi boş döküm döndürdü.")
    if transcript.upper() == "[SES YOK]":
        raise QualityMismatch("Ses kontrolü kayıtta konuşma duymadı.")

    expected, heard = _words(text), _words(transcript)
    # Allow punctuation, normal Turkish spelling accents and compounds written
    # with different spacing. An omitted or added word still changes the text.
    if "".join(expected) != "".join(heard):
        for op, a, b, c, d in difflib.SequenceMatcher(None, expected, heard, autojunk=False).get_opcodes():
            if op != "equal":
                want = " ".join(expected[a:min(b, a + 5)]) or "∅"
                got = " ".join(heard[c:min(d, c + 5)]) or "∅"
                raise QualityMismatch(f"Replik ile döküm uyuşmuyor. Beklenen «{want}», duyulan «{got}».")
