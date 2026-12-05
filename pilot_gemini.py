"""Gemini REST adapter for the Turkish radio pilot. Uses only the Python standard library."""

import base64
import binascii
import io
import json
import os
import re
import time
import wave
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_TEXT_MODEL = "gemini-3.8-flash"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"

_KEY_NAMES = ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3")
_unusable_keys = set()

_LINE_FIELDS = {
    "speaker": {"type": "string", "enum": ["A", "B", "N"]},
    "text": {"type": "string"},
    "direction": {"type": "string"},
    "before": {"type": "string", "enum": ["none", "bell", "knock", "footsteps", "paper"]},
    "pause_ms": {"type": "integer", "minimum": 0, "maximum": 1500},
}
_SCENE_FIELDS = {
    "id": {"type": "string"},
    "ambience": {"type": "string", "enum": ["none", "room", "rain", "station"]},
    "lines": {"type": "array", "items": {
        "type": "object", "properties": _LINE_FIELDS, "required": list(_LINE_FIELDS),
    }},
}
_SCRIPT_SCHEMA = {
    "type": "object",
    "required": ["title", "scenes"],
    "properties": {
        "title": {"type": "string"},
        "scenes": {"type": "array", "items": {
            "type": "object", "properties": _SCENE_FIELDS, "required": list(_SCENE_FIELDS),
        }},
    },
}


class _InvalidKey(Exception):
    """An expired or invalid credential may be replaced by a configured backup."""


def _error_details(error):
    # Inspect structured reasons and retry hints only. Provider text can contain input.
    try:
        data = json.loads(error.read(65536))
    except (ValueError, UnicodeError):
        return []
    body = data.get("error") if isinstance(data, dict) else None
    details = body.get("details") if isinstance(body, dict) else None
    return [item for item in details if isinstance(item, dict)] if isinstance(details, list) else []


def _provider_delay(header, details):
    """Return the longest requested wait, or infinity for an unreadable wait."""
    waits = []
    if header:
        try:
            delay = int(header) if header.isascii() and header.isdigit() else (
                parsedate_to_datetime(header).timestamp() - time.time())
            waits.append(max(0, delay))
        except (TypeError, ValueError, OverflowError, OSError):
            return float("inf")
    for item in details:
        if item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
            duration = item.get("retryDelay")
            if not isinstance(duration, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?s", duration):
                return float("inf")
            waits.append(float(duration[:-1]))
    return max(waits, default=None)


def _request(model, data, key):
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    request.add_unredirected_header("x-goog-api-key", key)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=120) as response:
                return json.load(response)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise RuntimeError(f"{model}: Gemini yanıtı geçerli JSON içermiyor.") from None
        except HTTPError as error:
            with error:
                status = error.code
                retry_header = error.headers.get("Retry-After") if error.headers else None
                details = _error_details(error)
            if status == 401 or (status in (400, 403) and any(
                item.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo"
                and item.get("reason") in ("API_KEY_INVALID", "API_KEY_EXPIRED")
                for item in details
            )):
                raise _InvalidKey from None
            wait = _provider_delay(retry_header, details)
            if status == 429:
                ids = [str(v.get("quotaId", "")).lower() for item in details
                       if item.get("@type") == "type.googleapis.com/google.rpc.QuotaFailure"
                       for v in (item.get("violations") or []) if isinstance(v, dict)]
                if any("perday" in identifier or "daily" in identifier for identifier in ids):
                    raise RuntimeError(f"{model}: HTTP 429. Google günlük kota sınırı bildirdi.") from None
                kind = "dakikalık sınır" if any("perminute" in i for i in ids) else "istek sınırı, dönemi belirtilmedi"
                if attempt == 2 or (wait is not None and wait > 120):
                    raise RuntimeError(f"{model}: HTTP 429 ({kind}). Ara kayıtlarla daha sonra sürdürülebilir.") from None
                pause = max(2 ** (attempt + 1), wait if wait is not None else 60)
                print(f"{model}: HTTP 429 ({kind}). Aynı istek {pause:g} saniye sonra yeniden denenecek.", flush=True)
                time.sleep(pause)
                continue
            if status not in (429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"{model}: Gemini isteği tamamlanamadı (HTTP {status}).") from None
            if wait is not None and wait > 20:
                raise RuntimeError(f"{model}: Gemini daha sonra yeniden deneme istiyor (HTTP {status}).") from None
            time.sleep(max(2 ** (attempt + 1), wait or 0))
        except (URLError, TimeoutError):
            if attempt == 2:
                raise RuntimeError(f"{model}: Gemini bağlantısı zamanında yanıt vermedi.") from None
            time.sleep(2 ** (attempt + 1))


def generate_content(model: str, payload: dict) -> dict:
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
        raise ValueError("Geçersiz Gemini model kimliği.")
    keys = [os.environ.get(name, "").strip() for name in _KEY_NAMES]
    if "AUDIO" not in payload.get("generationConfig", {}).get("responseModalities", ()):
        # Prefer the second credential for adaptation and Gemini transcription.
        keys[0], keys[1] = keys[1], keys[0]
    if not any(keys):
        raise RuntimeError("GitHub Actions secret GEMINI_API_KEY bulunamadı.")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    for key in dict.fromkeys(keys):
        if key in _unusable_keys or not re.fullmatch(r"[!-~]+", key):
            continue
        try:
            result = _request(model, data, key)
            break
        except _InvalidKey:
            _unusable_keys.add(key)
    else:
        raise RuntimeError(f"{model}: Yapılandırılan Gemini anahtarlarıyla kimlik doğrulanamadı.")
    if not isinstance(result, dict):
        raise RuntimeError(f"{model}: Gemini yanıt biçimi geçersiz.")
    if result.get("promptFeedback", {}).get("blockReason"):
        raise RuntimeError(f"{model}: Gemini isteği engelledi.")
    candidates = result.get("candidates") or []
    if not candidates or candidates[0].get("finishReason") != "STOP":
        reason = str(candidates[0].get("finishReason", "")) if candidates else ""
        reason = reason if re.fullmatch(r"[A-Z_]{1,45}", reason) else "EMPTY"
        raise RuntimeError(f"{model}: Gemini tamamlanmış bir çıktı vermedi ({reason}).")
    return result


def adapt(story: str, target_minutes: int, model: str = DEFAULT_TEXT_MODEL) -> dict:
    guide = f"""Kısa, sahnelenebilir bir Türkçe radyo oyunu yaz. Kullanıcı iletisi kaynak öyküdür.
Olay sırasını, karakterlerin kimliğini, sürprizlerin zamanını ve sonucu koru.
Hedef {target_minutes} dakika. Dakikada yaklaşık 95–115 sözcükle başla; gerilime ve sessizliğe yer bırak.
İki ila dört sahne kur. Sahne kimlikleri sırasıyla scene-01, scene-02 gibi benzersiz olsun.
A ve B her sahnede aynı iki kişiyi canlandırsın. İsimler hitaplarda ve olay içinde kendiliğinden anlaşılsın.
N, dinleyicinin başka türlü kavrayamayacağı geçişlerde kısa anlatım için kullanılabilir.
Metinde yalnızca söylenecek replik yer alsın. Oyun toplamda en çok 48 replik içersin. Her replikte
bir nefeste söylenebilecek bir veya iki cümle kullan, en çok 450 karakter yaz.
direction alanına oyuncuya en çok 250 karakterde kısa bir niyet ve söyleyiş ver, önceki sahnelerdeki duyguyu gözet.
ambience alanında sahnenin gerçekten gerektirdiği ortamı seç. before alanındaki efekt tam o replikten önce duyulur.
Çan, kapı vuruşu, ayak sesi veya kâğıt sesi yalnız olay bunu gerektiriyorsa kullanılsın.
Oyuncu veya anlatıcı, dinleyicinin zaten duyduğu bir efekti ayrıca tarif etmesin.
pause_ms replikten sonraki sessizliktir; sözü devralma ritmine göre 0–1500 arasında seç."""
    result = generate_content(model, {
        "systemInstruction": {"parts": [{"text": guide}]},
        "contents": [{"role": "user", "parts": [{"text": story}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": _SCRIPT_SCHEMA,
        },
    })
    parts = result["candidates"][0].get("content", {}).get("parts", [])
    raw = "".join(p["text"] for p in parts if "text" in p and not p.get("thought"))
    try:
        script = json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError("Gemini senaryo yanıtı geçerli JSON içermiyor.") from None
    if not isinstance(script, dict) or not script.get("scenes"):
        raise RuntimeError("Gemini kullanılabilir bir sahne listesi vermedi.")
    return script


def speak(text: str, direction: str, voice: str, model: str = DEFAULT_TTS_MODEL) -> bytes:
    if not text.strip() or len(text) > 450 or len(direction) > 250:
        raise ValueError("Replik 1–450, oyunculuk yönergesi en çok 250 karakter olmalı.")
    result = generate_content(model, {
        "contents": [{"role": "user", "parts": [
            {"text": text, "speechMetadata": {"style": direction}}
        ]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    })
    parts = result["candidates"][0].get("content", {}).get("parts", [])
    pcm = bytearray()
    for part in parts:
        blob = part.get("inlineData")
        if not blob:
            continue
        mime = blob.get("mimeType", "").lower().replace(" ", "")
        try:
            data = base64.b64decode(blob["data"], validate=True)
            if mime.split(";")[0] in ("audio/wav", "audio/x-wav"):
                with wave.open(io.BytesIO(data), "rb") as audio:
                    if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 24000):
                        raise ValueError("unexpected WAV format")
                    frames = audio.getnframes()
                    data = audio.readframes(frames)
                    if len(data) != frames * 2:
                        raise ValueError("incomplete WAV")
            else:
                media_type, *params = mime.split(";")
                fields = dict(param.split("=", 1) for param in params if "=" in param)
                if (media_type, fields.get("rate", "24000"), fields.get("channels", "1")) != ("audio/l16", "24000", "1"):
                    raise ValueError("unexpected PCM format")
        except (KeyError, binascii.Error, wave.Error, EOFError, ValueError):
            raise RuntimeError("Gemini geçerli 24 kHz mono PCM ses döndürmedi.") from None
        if not data or len(data) % 2:
            raise RuntimeError("Gemini boş veya yarım ses örneği döndürdü.")
        pcm.extend(data)
    if not pcm:
        raise RuntimeError("Gemini bu replik için ses döndürmedi.")
    return bytes(pcm)
