"""Read model metadata using the same GitHub credentials that the pilot uses."""
import http.client
import json
import os
from urllib.parse import quote

from pilot_gemini import DEFAULT_TEXT_MODEL, DEFAULT_TTS_MODEL, compatible_models, configured_keys
from pilot_writer import DEFAULT_SCRIPT_MODEL, _request_issue, openrouter_keys, openrouter_model, script_provider


def metadata(slot, host, path, header):
    connection = http.client.HTTPSConnection(host, timeout=20)
    try:
        connection.request("GET", path, headers={**header, "User-Agent": "KitapDuy-Radio/1.0"})
        response = connection.getresponse()
        if response.status != 200:
            # Only fixed diagnostic labels may appear in public Actions logs.
            hint = ""
            if host == "api.groq.com":
                issue = _request_issue(response.read(16384))
                hint = {"organization_restricted": " · kuruluş erişimi kısıtlı",
                        "access_restricted": " · erişim kısıtlı",
                        "invalid_api_key": " · anahtar reddedildi"}.get(issue, "")
            print(f"{slot}: HTTP {response.status}{hint}", flush=True)
            return {}
        data = json.loads(response.read(8 * 1024 * 1024))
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


def check_openrouter_model(key, model):
    label = f"OpenRouter senaryo → {model}"
    catalog = metadata("OpenRouter model listesi", "openrouter.ai", "/api/v1/models",
                       {"Authorization": "Bearer " + key})
    items = catalog.get("data")
    active = ({item.get("id") for item in items if isinstance(item, dict) and item.get("id")}
              if isinstance(items, list) else set())
    base = model.split(":", 1)[0] if model.endswith((":nitro", ":floor", ":online")) else model
    ok = model in active or base in active
    print(label + (": doğrulandı" if ok else ": doğrulanamadı"), flush=True)
    return ok


def main():
    try:
        provider = script_provider()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    text = os.environ.get("PILOT_TEXT_MODEL") or DEFAULT_TEXT_MODEL
    writer = os.environ.get("PILOT_SCRIPT_MODEL") or DEFAULT_SCRIPT_MODEL
    tts = os.environ.get("PILOT_TTS_MODEL") or DEFAULT_TTS_MODEL
    keys = configured_keys()
    groq = os.environ.get("GROQ_API_KEY", "").strip()
    openrouter = openrouter_keys()
    or_model = openrouter_model(writer, provider=provider)
    explicit_or_model = bool(os.environ.get("PILOT_OPENROUTER_MODEL", "").strip())
    if not keys:
        raise SystemExit("Gemini anahtarı tanımlı değil.")
    if provider == "openrouter" and not openrouter:
        raise SystemExit("Senaryo için OPENROUTER_API_KEY tanımlı değil.")
    if provider == "groq" and not groq:
        raise SystemExit("Senaryo için GROQ_API_KEY tanımlı değil.")
    if not groq and not openrouter:
        raise SystemExit("Senaryo için GROQ_API_KEY veya OPENROUTER_API_KEY tanımlı değil.")
    ok = True
    for slot, key in keys:
        for kind, models in (("ses", compatible_models(tts)),
                             ("döküm", compatible_models(text, transcription=True))):
            access = [check_google(f"Gemini #{slot} {kind}", key, name) for name in models]
            ok = any(access) and ok
    groq_writer_ok = False
    if groq:
        catalog = metadata("Groq model listesi", "api.groq.com", "/openai/v1/models",
                           {"Authorization": "Bearer " + groq})
        active = {item.get("id") for item in catalog.get("data", []) if isinstance(item, dict) and item.get("active", True)}
        groq_writer_ok = writer in active
        checks = [("Groq kelime kontrolü", "whisper-large-v3"), ("Groq yedek döküm", "whisper-large-v3-turbo")]
        if provider != "openrouter":
            checks.insert(0, ("Groq senaryo", writer))
        for slot, model in checks:
            found = model in active
            print(f"{slot} → {model}: " + ("doğrulandı" if found else "doğrulanamadı"), flush=True)
            if slot == "Groq senaryo" and provider != "groq" and openrouter and not found:
                continue
            if provider == "openrouter" and not found:
                continue
            ok = found and ok
    if openrouter:
        working = []
        for index, key in enumerate(openrouter, 1):
            label = f"OpenRouter anahtarı #{index}"
            info = metadata(label, "openrouter.ai", "/api/v1/key",
                            {"Authorization": "Bearer " + key})
            valid = isinstance(info.get("data"), dict)
            print(label + (": doğrulandı" if valid else ": doğrulanamadı"), flush=True)
            if valid:
                working.append(key)
        ok = bool(working) and ok
        verify_or_model = (provider == "openrouter" or not groq or explicit_or_model
                           or (provider != "groq" and not groq_writer_ok))
        if verify_or_model and working:
            ok = check_openrouter_model(working[0], or_model) and ok
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
