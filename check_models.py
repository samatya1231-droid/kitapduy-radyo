"""Read model metadata using the same GitHub credentials that the pilot uses."""
import http.client
import json
import os
from urllib.parse import quote

from pilot_gemini import DEFAULT_TEXT_MODEL, DEFAULT_TTS_MODEL, speech_models
from pilot_writer import DEFAULT_SCRIPT_MODEL


def check(slot, host, path, header, expected):
    connection = http.client.HTTPSConnection(host, timeout=20)
    try:
        connection.request("GET", path, headers=header)
        response = connection.getresponse()
        if response.status != 200:
            print(f"{slot} → {expected}: HTTP {response.status}", flush=True)
            return False
        metadata = json.loads(response.read(65536))
        ok = isinstance(metadata, dict) and (
            metadata.get("id") == expected or metadata.get("name") == "models/" + expected)
        print(f"{slot} → {expected}: " + ("doğrulandı" if ok else "model yanıtı eşleşmedi"), flush=True)
        return ok
    except (OSError, http.client.HTTPException, ValueError):
        print(f"{slot} → {expected}: bağlantı veya yanıt hatası", flush=True)
        return False
    finally:
        connection.close()


def main():
    google = "generativelanguage.googleapis.com"
    text = os.environ.get("PILOT_TEXT_MODEL") or DEFAULT_TEXT_MODEL
    writer = os.environ.get("PILOT_SCRIPT_MODEL") or DEFAULT_SCRIPT_MODEL
    tts = os.environ.get("PILOT_TTS_MODEL") or DEFAULT_TTS_MODEL
    primary = os.environ.get("GEMINI_API_KEY", "").strip()
    secondary = os.environ.get("GEMINI_API_KEY_2", "").strip()
    groq = os.environ.get("GROQ_API_KEY", "").strip()
    if not (primary or secondary):
        raise SystemExit("Gemini anahtarı tanımlı değil.")
    if not groq:
        raise SystemExit("Senaryo için GROQ_API_KEY tanımlı değil.")
    ok = True
    for model in speech_models(tts):
        ok = check("Gemini ses", google, "/v1beta/models/" + quote(model, safe=""),
                   {"x-goog-api-key": primary or secondary}, model) and ok
    ok = check("Gemini döküm", google, "/v1beta/models/" + quote(text, safe=""),
               {"x-goog-api-key": secondary or primary}, text) and ok
    for slot, model in (("Groq senaryo", writer), ("Groq kelime kontrolü", "whisper-large-v3")):
        ok = check(slot, "api.groq.com", "/openai/v1/models/" + quote(model, safe="/"),
                   {"Authorization": "Bearer " + groq}, model) and ok
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
