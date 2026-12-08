"""Read model metadata using the same GitHub credentials that the pilot uses."""
import http.client
import json
import os
from urllib.parse import quote

from pilot_gemini import DEFAULT_TEXT_MODEL, DEFAULT_TTS_MODEL, compatible_models
from pilot_writer import DEFAULT_SCRIPT_MODEL


def metadata(slot, host, path, header):
    connection = http.client.HTTPSConnection(host, timeout=20)
    try:
        connection.request("GET", path, headers={**header, "User-Agent": "KitapDuy-Radio/1.0"})
        response = connection.getresponse()
        if response.status != 200:
            print(f"{slot}: HTTP {response.status}", flush=True)
            return {}
        data = json.loads(response.read(1024 * 1024))
        return data if isinstance(data, dict) else {}
    except (OSError, http.client.HTTPException, ValueError):
        print(f"{slot}: bağlantı veya yanıt hatası", flush=True)
        return {}
    finally:
        connection.close()


def check_google(slot, key, model):
    label = f"{slot} → {model}"
    item = metadata(label, "generativelanguage.googleapis.com", "/v1beta/models/" + quote(model, safe=""),
                    {"x-goog-api-key": key})
    ok = item.get("name") == "models/" + model or item.get("id") == model
    print(label + (": doğrulandı" if ok else ": doğrulanamadı"), flush=True)
    return ok


def main():
    text = os.environ.get("PILOT_TEXT_MODEL") or DEFAULT_TEXT_MODEL
    writer = os.environ.get("PILOT_SCRIPT_MODEL") or DEFAULT_SCRIPT_MODEL
    tts = os.environ.get("PILOT_TTS_MODEL") or DEFAULT_TTS_MODEL
    primary = os.environ.get("GEMINI_API_KEY", "").strip()
    secondary = os.environ.get("GEMINI_API_KEY_2", "").strip()
    tertiary = os.environ.get("GEMINI_API_KEY_3", "").strip()
    groq = os.environ.get("GROQ_API_KEY", "").strip()
    openrouter = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not (primary or secondary or tertiary):
        raise SystemExit("Gemini anahtarı tanımlı değil.")
    if not groq:
        raise SystemExit("Senaryo için GROQ_API_KEY tanımlı değil.")
    ok = True
    speech_key = primary or secondary or tertiary
    text_key = secondary or primary or tertiary
    for model in compatible_models(tts):
        ok = check_google("Gemini ses", speech_key, model) and ok
    for model in compatible_models(text, transcription=True):
        ok = check_google("Gemini döküm", text_key, model) and ok
    if tertiary and tertiary not in (speech_key, text_key):
        for model in compatible_models(tts):
            ok = check_google("Gemini 3. anahtar ses", tertiary, model) and ok
        for model in compatible_models(text, transcription=True):
            ok = check_google("Gemini 3. anahtar döküm", tertiary, model) and ok
    catalog = metadata("Groq model listesi", "api.groq.com", "/openai/v1/models",
                       {"Authorization": "Bearer " + groq})
    active = {item.get("id") for item in catalog.get("data", []) if isinstance(item, dict) and item.get("active", True)}
    for slot, model in (("Groq senaryo", writer), ("Groq kelime kontrolü", "whisper-large-v3"),
                        ("Groq yedek döküm", "whisper-large-v3-turbo")):
        print(f"{slot} → {model}: " + ("doğrulandı" if model in active else "doğrulanamadı"), flush=True)
        ok = model in active and ok
    if openrouter:
        info = metadata("OpenRouter anahtarı", "openrouter.ai", "/api/v1/key",
                        {"Authorization": "Bearer " + openrouter})
        or_ok = isinstance(info.get("data"), dict)
        print("OpenRouter anahtarı: " + ("doğrulandı" if or_ok else "doğrulanamadı"), flush=True)
        ok = or_ok and ok
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
