"""Local PCM checks and optional independent Turkish speech transcription."""

import array
import base64
import difflib
import http.client
import io
import json
import os
import re
import sys
import time
import unicodedata
import uuid
import wave
from contextvars import ContextVar

from pilot_gemini import DEFAULT_TEXT_MODEL, TRANSCRIPT_MODELS, generate_content


class QualityMismatch(RuntimeError):
    """The recording should be regenerated."""


class _GroqUnavailable(RuntimeError):
    def __init__(self, reason, cooldown=60):
        super().__init__(reason)
        self.cooldown = cooldown


_groq_retry_at = 0.0
gemini_only = ContextVar("gemini_only", default=False)


def _groq_transcript(wav, key, model="whisper-large-v3"):
    if not key.isascii() or not key.isprintable():
        raise _GroqUnavailable("geçersiz kimlik bilgisi", float("inf"))

    boundary = uuid.uuid4().hex
    body = bytearray()
    for name, value in (("model", model), ("language", "tr"), ("response_format", "json")):
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="replik.wav"\r\n'
                'Content-Type: audio/wav\r\n\r\n'.encode())
    body.extend(wav)
    body.extend(f'\r\n--{boundary}--\r\n'.encode())
    # HTTPSConnection sends exactly one request and never follows a redirect.
    connection = http.client.HTTPSConnection("api.groq.com", timeout=45)
    try:
        connection.request("POST", "/openai/v1/audio/transcriptions", body=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}",
        })
        response = connection.getresponse()
        status = response.status
        if status in (401, 403, 404):
            raise _GroqUnavailable(f"HTTP {status}", float("inf"))
        if status in (400, 408, 413, 429, 498) or 500 <= status <= 599:
            raise _GroqUnavailable(f"HTTP {status}")
        if status != 200:
            raise RuntimeError(f"Groq ses dökümü isteği reddedildi (HTTP {status}).")
        raw = response.read(65537)
    except (OSError, http.client.HTTPException):
        raise _GroqUnavailable("bağlantı hatası") from None
    finally:
        connection.close()
    if len(raw) > 65536:
        raise _GroqUnavailable("beklenmeyen yanıt boyutu")
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError):
        raise _GroqUnavailable("geçersiz servis yanıtı") from None
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise _GroqUnavailable("eksik servis yanıtı")
    return result["text"].strip()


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


_ONES = ("", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")
_TENS = ("", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan")
_SCALES = ("", "bin", "milyon", "milyar", "trilyon")
_ORDINAL = dict(zip(
    ("sıfır", *_ONES[1:], *_TENS[1:], "yüz", *_SCALES[1:]),
    ("sıfırıncı birinci ikinci üçüncü dördüncü beşinci altıncı yedinci sekizinci dokuzuncu "
     "onuncu yirminci otuzuncu kırkıncı ellinci altmışıncı yetmişinci sekseninci doksanıncı "
     "yüzüncü bininci milyonuncu milyarıncı trilyonuncu").split()))


def _spoken_integer(match):
    number = int(match["number"])
    words = []
    for index in range(len(_SCALES) - 1, -1, -1):
        group, number = divmod(number, 1000 ** index)
        if not group:
            continue
        hundreds, rest = divmod(group, 100)
        tens, ones = divmod(rest, 10)
        if hundreds:
            if hundreds > 1:
                words.append(_ONES[hundreds])
            words.append("yüz")
        if tens:
            words.append(_TENS[tens])
        if ones and not (index == 1 and group == 1):
            words.append(_ONES[ones])
        if index:
            words.append(_SCALES[index])
    if not words:
        words.append("sıfır")
    if match["ordinal"]:
        words[-1] = _ORDINAL[words[-1]]
    suffix = match["suffix"]
    if suffix:
        if words[-1] == "dört" and suffix[0] in "aeıioöuü":
            words[-1] = "dörd"
        words[-1] += suffix
    return " ".join(words)


# Keep dates, times, decimal fractions, identifiers and leading zeroes intact.
_INTEGER = re.compile(
    r"(?<!\w)(?<!\d[.,:/-])(?P<number>0|[1-9][0-9]{0,14})"
    r"(?:'?(?P<suffix>n?[ıiuü]n|[dt][ae]n?|y?[aeıiuü]|yl[ae]))?(?!\w|[.,:/-]\d)"
    r"(?P<ordinal>\.(?=\s+(?:bölüm|zil|kat|sıra|sayfa|cilt|gün|yıl|kez|sınıf|yüzyıl)\w*\b))?")


def _words(text):
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({"I": "ı", "İ": "i", "’": "'", "ʼ": "'"})).lower()
    text = text.translate(str.maketrans({"â": "a", "î": "i", "û": "u"}))
    # Preserve numeric signs and percentages, which change the spoken text.
    text = re.sub(r"(?<!\w)[−-](?=\d)", " eksi ", text)
    text = re.sub(r"\+(?=\d)", " artı ", text).replace("%", " yüzde ")
    text = _INTEGER.sub(_spoken_integer, text).replace("'", "")
    return re.findall(r"[^\W_]+", text)


def _transcript(wav, model):
    global _groq_retry_at
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not gemini_only.get() and key and time.monotonic() >= _groq_retry_at:
        try:
            return _groq_transcript(wav, key), "groq"
        except _GroqUnavailable as error:
            _groq_retry_at = time.monotonic() + error.cooldown
            print(f"Groq ses dökümü kullanılamıyor ({error}). Kelime kontrolü Gemini ile sürüyor.", flush=True)
    # Start with the faster transcriber on prepared shows. Keep the configured
    # default as a blind second opinion and respect explicit custom models.
    if gemini_only.get() and model == DEFAULT_TEXT_MODEL:
        model = TRANSCRIPT_MODELS[1]
    return _gemini_transcript(wav, model), "gemini"


def _gemini_transcript(wav, model, *, review=False):
    instruction = ("Yalnızca kayıtta duyulan Türkçe sözleri aynen yaz. Sözcükleri "
                   "tamamlama veya düzeltme. Tekrarları koru. Giriş, yorum veya "
                   "konuşmacı etiketi ekleme. Hiç konuşma duyulmuyorsa [SES YOK] yaz.")
    if review:
        instruction = ("Türkçe konuşmayı kelimesi kelimesine yazıya geçir. Kişi ve olumsuzluk "
                       "eklerini dikkatle dinle. Söylenmeyen hiçbir şeyi ekleme, hataları "
                       "düzeltme. Konuşmacı adı veya açıklama ekleme. Duraklamalara etiket koyma. "
                       "Yalnız kaydın tamamında konuşma yoksa [SES YOK] yaz.")
    response = generate_content(model, {
        "contents": [{"role": "user", "parts": [
            {"text": instruction},
            {"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode("ascii")}},
        ]}],
        "generationConfig": {"temperature": 0},
    }, transcription=True)
    try:
        parts = response["candidates"][0]["content"]["parts"]
        transcript = "".join(part["text"] for part in parts
                             if isinstance(part.get("text"), str) and not part.get("thought")).strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RuntimeError("Ses kontrol servisi kullanılabilir döküm döndürmedi.") from exc
    if not transcript:
        raise RuntimeError("Ses kontrol servisi boş döküm döndürdü.")
    # The requested bracketed silence marker sometimes surrounds spoken lines.
    # Keep literal spoken words ("ses yok") and reject a wholly silent recording.
    spoken = re.sub(r"\[SES YOK\]", " ", transcript, flags=re.IGNORECASE).strip()
    return spoken or "[SES YOK]"


def verify(pcm: bytes, text: str, model: str, *, transcribe: bool = True, second_opinion=False) -> None:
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
    audio = wav.getvalue()
    transcript, provider = _transcript(audio, model)
    try:
        _compare_transcript(text, transcript)
    except QualityMismatch as mismatch:
        if not second_opinion:
            raise
        if provider == "gemini" and gemini_only.get():
            print("Döküm farklı. Aynı ses, metin paylaşılmadan tekrar denetleniyor.", flush=True)
            # If transcription is unavailable, propagate the provider error so
            # verify_take preserves pending PCM instead of synthesizing again.
            second = _gemini_transcript(audio, model, review=True)
            return _compare_transcript(text, second)
        if provider != "groq":
            raise
        print("Döküm farklı. Aynı kayıt ikinci hizmetle kontrol ediliyor.", flush=True)
        try:
            second = _gemini_transcript(audio, model)
        except RuntimeError:
            print("Gemini dökümü alınamadı. Aynı kayıt Groq Whisper Turbo ile kontrol ediliyor.", flush=True)
            try:
                second = _groq_transcript(audio, os.environ.get("GROQ_API_KEY", "").strip(),
                                          model="whisper-large-v3-turbo")
            except RuntimeError:
                print("Yedek döküm alınamadı. İlk kontrolün ret kararı geçerli.", flush=True)
                raise mismatch from None
        _compare_transcript(text, second)


def _join_conditional(words):
    """Match a separate 'ise' to its vowel-final, vowel-harmonized form only."""
    result = []
    for word in words:
        if (word == "ise" and result and result[-1].isalpha()
                and result[-1][-1] in "aeıioöuü"):
            result[-1] += "ysa" if result[-1][-1] in "aıou" else "yse"
        else:
            result.append(word)
    return result


def _spoken_form(words):
    # Narrow, reviewable orthographic variants. Do not collapse arbitrary word boundaries.
    text = " ".join(words)
    text = re.sub(r"\b(?:bişey|bi şey|birşey)\b", "bir şey", text)
    text = re.sub(r"\bnapacaksın\b", "ne yapacaksın", text)
    for joined, separate in (("herşey", "her şey"), ("birçok", "bir çok"),
                             ("birkaç", "bir kaç"), ("hiçbir", "hiç bir")):
        text = re.sub(rf"\b{joined}\b", separate, text)
    return _join_conditional(text.split())


def _compare_transcript(text, transcript):
    if not transcript.strip() or transcript.upper() == "[SES YOK]":
        raise QualityMismatch("Ses kontrolü kayıtta konuşma duymadı.")

    expected, heard = _words(text), _words(transcript)
    if _spoken_form(expected) != _spoken_form(heard):
        for op, a, b, c, d in difflib.SequenceMatcher(None, expected, heard, autojunk=False).get_opcodes():
            if op != "equal":
                want = " ".join(expected[a:min(b, a + 5)]) or "∅"
                got = " ".join(heard[c:min(d, c + 5)]) or "∅"
                raise QualityMismatch(f"Replik ile döküm uyuşmuyor. Beklenen «{want}», duyulan «{got}».")
