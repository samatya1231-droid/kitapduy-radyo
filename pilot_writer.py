"""Generate structured Turkish radio scripts using Groq or OpenRouter."""
import http.client
import json
import math
import os
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from email.utils import parsedate_to_datetime

DEFAULT_SCRIPT_MODEL = "openai/gpt-oss-120b"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-oss-120b"
DEFAULT_REASONING_EFFORT = "medium"
_REASONING_LEVELS = ("low", "medium", "high")
_OPENROUTER_REFERER = "https://github.com/samatya1231-droid/kitapduy-radyo"
_OPENROUTER_TITLE = "KitapDuy Radyo"
_FALLBACK_CODES = frozenset({
    "organization_restricted",
    "access_restricted",
    "invalid_api_key",
    "model_not_found",
    "model_decommissioned",
})


class QuotaPause(RuntimeError):
    """The daily runner can safely wait until its next slot without skipping the episode."""


class _FallbackableError(RuntimeError):
    """Provider failure eligible for automatic fallback to OpenRouter when configured."""


class _KeyError(_FallbackableError):
    """The credential was rejected or has no remaining credit."""


_groq_restricted = ContextVar("groq_restricted", default=None)


@contextmanager
def writing_session():
    """Forget provider failures at the end of this script, including after exceptions."""
    token = _groq_restricted.set(False)
    try:
        yield
    finally:
        _groq_restricted.reset(token)


def _valid_key(name):
    key = os.environ.get(name, "").strip()
    return key if key and key.isascii() and key.isprintable() else ""


def openrouter_keys():
    keys = (_valid_key(name) for name in ("OPENROUTER_API_KEY", "OPENROUTER_API_KEY_2"))
    return list(dict.fromkeys(key for key in keys if key))


def script_provider():
    provider = os.environ.get("PILOT_SCRIPT_PROVIDER", "").strip().lower() or "auto"
    if provider not in ("auto", "groq", "openrouter"):
        raise ValueError("Geçersiz PILOT_SCRIPT_PROVIDER seçimi. auto, groq veya openrouter kullanın.")
    return provider


def openrouter_model(model="", *, provider="auto"):
    explicit = os.environ.get("PILOT_OPENROUTER_MODEL", "").strip()
    if explicit:
        return explicit
    if provider == "openrouter":
        env_model = os.environ.get("PILOT_SCRIPT_MODEL", "").strip()
        candidate = (model or "").strip()
        if env_model and "/" in env_model and (not candidate or candidate == DEFAULT_SCRIPT_MODEL):
            return env_model
        if "/" in candidate:
            return candidate
    return DEFAULT_OPENROUTER_MODEL


def _reasoning_effort(model):
    base = (model or "").strip().split(":", 1)[0].removeprefix("openai/")
    if not base.startswith("gpt-oss-"):
        return None
    configured = os.environ.get("PILOT_REASONING_EFFORT", "").strip().lower()
    if not configured:
        return DEFAULT_REASONING_EFFORT
    if configured in ("none", "off", "false", "0"):
        return None
    if configured in _REASONING_LEVELS:
        return configured
    raise ValueError("Geçersiz PILOT_REASONING_EFFORT seçimi. low, medium, high veya off kullanın.")


def _reset_seconds(value):
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    match = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?"
                         r"(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?", value, re.I)
    if match:
        return sum(float(part or 0) * scale for part, scale in zip(match.groups(), (3600, 60, 1, .001)))
    try:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return None


def _strict_schema(schema):
    """Strict structured decoders require closed objects and explicit nullable fields."""
    definitions = {}
    closed = _close(schema, definitions)
    if definitions:
        closed["$defs"] = definitions
    return closed


def _close(schema, definitions):
    kind = schema["type"]
    if kind == "array":
        return {"type": kind, "items": _close(schema["items"], definitions),
                **{k: schema[k] for k in ("minItems", "maxItems") if k in schema}}
    if kind != "object":
        return {k: schema[k] for k in ("type", "enum", "maxLength") if k in schema}
    required = schema.get("required", [])
    fields = {}
    for name, field in schema.get("properties", {}).items():
        value = _close(field, definitions)
        # Share the same optional profile across the six cast slots. Leave the
        # plain-JSON fallback self-contained for providers without schema support.
        if name == "speech" and field["type"] == "object":
            definitions["speech"] = value
            value = {"$ref": "#/$defs/speech"}
        fields[name] = value if name in required else {"anyOf": [value, {"type": "null"}]}
    return {"type": kind, "properties": fields, "required": list(fields), "additionalProperties": False}


def _request_issue(raw):
    """Only return fixed labels. Provider messages can echo the source or credentials."""
    try:
        error = json.loads(raw)["error"]
    except (ValueError, KeyError, TypeError):
        return "unknown"
    if not isinstance(error, dict):
        return "unknown"
    code = error.get("code")
    message = str(error.get("message", "")).lower()
    meta = error.get("metadata")
    meta_raw = str(meta.get("raw", "")).lower() if isinstance(meta, dict) else ""
    detail = f"{message} {meta_raw}"
    if code in ("model_not_found", "model_decommissioned", "invalid_api_key", "organization_restricted"):
        return code
    if any(s in detail for s in ("denied", "not allowed", "restricted", "decommission", "not permitted",
                                 "api key", "safety", "policy", "blocked", "unauthorized", "not have access",
                                 "insufficient credits", "moderation")):
        return "access_restricted"
    if "reasoning_effort" in detail:
        return "reasoning_effort"
    if code == "json_validate_failed" or any(s in detail for s in (
            "schema", "response_format", "json mode", "json_object",
            "structured output", "structured_output", "requested parameters")):
        return "json_validate_failed"
    if not code or code in ("invalid_request_error", 400, 422):
        return "invalid_request_error"
    return "unknown"


def _extract_json(content):
    if not isinstance(content, str):
        raise ValueError("content must be text")
    text = content.strip()
    if text.startswith("```") and text.endswith("```"):
        stripped = re.sub(r"^```(?:json)?[ \t]*\r?\n", "", text, count=1, flags=re.I)
        if stripped != text:
            text = stripped[:-3].strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    fenced = re.search(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n?```", text, re.S | re.I)
    if fenced:
        try:
            return json.loads(fenced.group(1).strip())
        except ValueError:
            pass
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            obj, _ = decoder.raw_decode(text, start)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
        start = text.find("{", start + 1)
    raise ValueError("no JSON object found")


def _downgrade_format(provider_name, label, payload, guide, schema, code):
    schema_prompt = (guide + "\nYalnız bu şemaya uyan JSON döndür.\n"
                     + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    if provider_name == "openrouter" and payload["response_format"].get("type") == "json_schema":
        payload["response_format"] = {"type": "json_object"}
        if code == "invalid_request_error":
            payload.pop("reasoning_effort", None)
        payload["messages"][0]["content"] = schema_prompt
        print("OpenRouter sıkı şemalı yanıtı reddetti. Düz JSON kipinde yeniden denenecek.", flush=True)
        return
    del payload["response_format"]
    if code == "invalid_request_error":
        payload.pop("reasoning_effort", None)
    payload["messages"][0]["content"] = schema_prompt
    print(f"{label} şemalı yanıtı tamamlayamadı. Aynı modelin normal metin yanıtı "
          "yerel senaryo denetiminden geçirilecek.", flush=True)


def _scene_format(schema):
    """Keep the full vocabulary without serializing 36 nulls on every turn."""
    closed = _strict_schema(schema)
    lines = closed["properties"].get("lines", {})
    line = lines.get("items", {})
    props = line.get("properties", {})
    if not {"character", "direction", "text", "pause_ms"} <= props.keys():
        return closed, set()
    # A closed, nullable property in the old wire format becomes one possible
    # single-key object in notes. All enums and nested constraints remain.
    notes = {}
    for name, value in props.items():
        choices = value.get("anyOf", [])
        if len(choices) == 2 and choices[1] == {"type": "null"}:
            notes[name] = choices[0]
    if len(notes) < 12 or "notes" in props:
        return closed, set()
    options = [{"type": "object", "additionalProperties": False, "required": [name],
                "properties": {name: value}} for name, value in notes.items()]
    line["properties"] = {k: v for k, v in props.items() if k not in notes}
    line["properties"]["notes"] = {"type": "array", "items": {"anyOf": options}}
    line["required"] = list(line["properties"])
    return closed, set(notes)


def _restore_scene(result, allowed):
    """Normalize the wire representation before checking the scene or caching it."""
    if not isinstance(result.get("lines"), list):
        return
    for line in result["lines"]:
        if not isinstance(line, dict) or "notes" not in line:
            continue
        entries = line.pop("notes")
        if not isinstance(entries, list):
            raise ValueError("Replik işaret listesi geçersiz.")
        for entry in entries:
            if not isinstance(entry, dict) or len(entry) != 1:
                raise ValueError("Her işarette tek bir replik özelliği gerekli.")
            key, value = next(iter(entry.items()))
            if key not in allowed or key in line:
                raise ValueError("Bilinmeyen veya yinelenen replik işareti.")
            line[key] = value


def _request_provider(provider_name, model, key, guide, source, schema):
    if provider_name == "openrouter":
        label = "OpenRouter"
        host = "openrouter.ai"
        path = "/api/v1/chat/completions"
        headers = {
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "HTTP-Referer": _OPENROUTER_REFERER,
            "X-Title": _OPENROUTER_TITLE,
        }
    else:
        label = "Groq"
        host = "api.groq.com"
        path = "/openai/v1/chat/completions"
        headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}

    closed, notes = _scene_format(schema)
    instruction = guide
    if notes:
        instruction += ('\nReplikte zorunlu alanlar dışında yalnız gerekli oyunculuk ve ses işaretlerini '
                        'notes dizisine tek anahtarlı nesneler olarak yaz. Örnek: '
                        '"notes":[{"action_frame":"reported"}]. Her işaret en çok bir kez. '
                        'Gerekmiyorsa "notes":[] yaz. Konuşulan sözcük hedefini koru.')
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": source}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "radio_script", "strict": True, "schema": closed}},
        "max_completion_tokens": 2500 if "beats" in schema.get("properties", {}) else min(5500, 4500 + len(source) // 12),
    }
    effort = _reasoning_effort(model)
    # Full scenes carry dialogue, direction, foley and music for every line.
    # Leave more of the existing completion budget for the JSON on the fallback path.
    if (provider_name == "openrouter" and effort == "medium"
            and not os.environ.get("PILOT_REASONING_EFFORT", "").strip()
            and ("lines" in schema.get("properties", {}) or
                 ("cast" in schema.get("properties", {}) and "scenes" in schema["properties"]))):
        effort = "low"
    if effort:
        payload["reasoning_effort"] = effort
    print(f"Senaryo yazarı: {label} ({model}).", flush=True)
    waits = (15, 45, 90)
    choice = None
    for attempt in range(len(waits) + 1):
        conn = http.client.HTTPSConnection(host, timeout=240)
        delay = 0
        try:
            conn.request("POST", path,
                         body=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers)
            res = conn.getresponse()
            if res.status == 200:
                raw = res.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise RuntimeError(f"{label} senaryo yanıtı beklenen boyutu aşıyor.")
                try:
                    body = json.loads(raw)
                except ValueError:
                    raise RuntimeError(f"{label} senaryo yanıt biçimi geçersiz.") from None
                if isinstance(body, dict) and "error" in body and "choices" not in body:
                    code = _request_issue(raw)
                    reason = f"HTTP 200, {code}"
                    if attempt < len(waits) and code == "reasoning_effort" and "reasoning_effort" in payload:
                        del payload["reasoning_effort"]
                    elif (attempt < len(waits) and code in ("json_validate_failed", "invalid_request_error")
                          and "response_format" in payload):
                        _downgrade_format(provider_name, label, payload, guide, schema, code)
                    elif code == "invalid_api_key":
                        raise _KeyError(f"{label} senaryo isteği reddedildi ({reason}).")
                    elif code in _FALLBACK_CODES:
                        raise _FallbackableError(f"{label} senaryo isteği reddedildi ({reason}).")
                else:
                    try:
                        choice = body["choices"][0]
                        finish = choice["finish_reason"]
                    except (KeyError, IndexError, TypeError):
                        raise RuntimeError(f"{label} senaryo yanıt biçimi geçersiz.") from None
                    if finish == "stop":
                        break
                    if finish != "length":
                        raise RuntimeError(f"{label} senaryo çıktısını tamamlamadı.")
                    reason = "yanıt uzunluk sınırı"
                    if payload.get("reasoning_effort") == "high":
                        payload["reasoning_effort"] = "medium"
                    elif payload.get("reasoning_effort") == "medium":
                        payload["reasoning_effort"] = "low"
                    elif not notes and "reasoning_effort" in payload:
                        del payload["reasoning_effort"]
                    payload["max_completion_tokens"] = min(8000, max(payload["max_completion_tokens"] + 1000, 5500))
                    note = "\nSözcük hedefini koru. Yönergeleri kısa tut, JSON dışında metin yazma."
                    if note not in payload["messages"][0]["content"]:
                        payload["messages"][0]["content"] += note
            elif res.status == 413 and payload["max_completion_tokens"] > 4500:
                reason = "HTTP 413"
                payload["max_completion_tokens"] = 4500
            elif res.status in (408, 429, 498, 500, 502, 503, 504):
                reason = f"HTTP {res.status}"
            else:
                code = _request_issue(res.read(256_000))
                reason = f"HTTP {res.status}, {code}"
                if (provider_name == "groq" and code == "organization_restricted"
                        and _groq_restricted.get() is not None):
                    _groq_restricted.set(True)
                retry_bad_request = res.status in (400, 422) and attempt < len(waits)
                retry_or_schema = (provider_name == "openrouter" and res.status == 404
                                   and code == "json_validate_failed" and attempt < len(waits))
                if retry_bad_request and code == "reasoning_effort" and "reasoning_effort" in payload:
                    del payload["reasoning_effort"]
                elif ((retry_bad_request or retry_or_schema)
                      and code in ("json_validate_failed", "invalid_request_error")
                      and "response_format" in payload):
                    _downgrade_format(provider_name, label, payload, guide, schema, code)
                else:
                    if res.status in (401, 402) or code == "invalid_api_key":
                        error = _KeyError
                    elif res.status == 403 or code in _FALLBACK_CODES:
                        error = _FallbackableError
                    else:
                        error = RuntimeError
                    raise error(f"{label} senaryo isteği reddedildi ({reason}).")
            for name in ("Retry-After", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
                seconds = _reset_seconds(res.getheader(name))
                if seconds is not None:
                    delay = seconds
                    break
            if not math.isfinite(delay) or delay > 900:
                error = QuotaPause if reason == "HTTP 429" else _FallbackableError
                raise error(f"{label} senaryo hizmeti daha sonra yeniden deneme istiyor ({reason}).")
        except (OSError, http.client.HTTPException):
            reason = "bağlantı veya yanıt zaman aşımı"
        finally:
            conn.close()
        if attempt == len(waits):
            error = QuotaPause if reason == "HTTP 429" else _FallbackableError
            raise error(f"{label} senaryo isteği tamamlanamadı ({reason}).")
        delay = max(waits[attempt], delay)
        print(f"{label} senaryo isteği: {reason}. {delay:g} saniye sonra yeniden denenecek.", flush=True)
        time.sleep(delay)
    try:
        result = _extract_json(choice["message"]["content"])
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise RuntimeError(f"{label} senaryo yanıtı geçerli JSON içermiyor.") from None
    if not isinstance(result, dict):
        raise RuntimeError(f"{label} senaryo yanıtı bir JSON nesnesi olmalı.")
    if notes:
        _restore_scene(result, notes)
    cast = result.get("cast")
    if isinstance(cast, dict):
        for slot in ("B", "C", "D", "E", "F"):
            if cast.get(slot) is None:
                cast.pop(slot, None)
    return result


def _request_openrouter(model, keys, guide, source, schema):
    for index, key in enumerate(keys):
        try:
            return _request_provider("openrouter", model, key, guide, source, schema)
        except (_KeyError, QuotaPause):
            if index + 1 == len(keys):
                raise
            print("OpenRouter anahtarı veya kotası kullanılamıyor. Yedek anahtar deneniyor.", flush=True)


def request_json(model, guide, source, schema):
    provider = script_provider()
    groq_key = _valid_key("GROQ_API_KEY")
    keys = openrouter_keys()

    if provider == "openrouter":
        if not keys:
            raise RuntimeError("Senaryo yazımı için GitHub Actions'ta geçerli bir OPENROUTER_API_KEY gerekli.")
        return _request_openrouter(openrouter_model(model, provider=provider), keys, guide, source, schema)

    if provider == "groq":
        if not groq_key:
            raise RuntimeError("Senaryo yazımı için GitHub Actions'ta geçerli bir GROQ_API_KEY gerekli.")
        return _request_provider("groq", model, groq_key, guide, source, schema)

    if not groq_key or (keys and _groq_restricted.get()):
        if keys:
            return _request_openrouter(openrouter_model(model), keys, guide, source, schema)
        raise RuntimeError("Senaryo yazımı için GitHub Actions'ta geçerli bir GROQ_API_KEY veya OPENROUTER_API_KEY gerekli.")

    try:
        return _request_provider("groq", model, groq_key, guide, source, schema)
    except (QuotaPause, _FallbackableError) as exc:
        if not keys:
            raise
        print(f"Groq kullanılamıyor ({exc}). OpenRouter yedeğine geçiliyor.", flush=True)
        return _request_openrouter(openrouter_model(model), keys, guide, source, schema)
