"""Generate structured Turkish radio scripts using the project's Groq account."""
import http.client
import json
import math
import os
import re
import time
from email.utils import parsedate_to_datetime

DEFAULT_SCRIPT_MODEL = "openai/gpt-oss-120b"


class QuotaPause(RuntimeError):
    """The daily runner can safely wait until its next slot without skipping the episode."""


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
    """Groq's strict decoder requires closed objects and explicit nullable fields."""
    kind = schema["type"]
    if kind == "array":
        return {"type": kind, "items": _strict_schema(schema["items"])}
    if kind != "object":
        return {k: schema[k] for k in ("type", "enum") if k in schema}
    required = schema.get("required", [])
    fields = {}
    for name, field in schema.get("properties", {}).items():
        value = _strict_schema(field)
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
    if code in ("model_not_found", "model_decommissioned", "invalid_api_key", "organization_restricted"):
        return code
    if any(s in message for s in ("denied", "not allowed", "restricted", "decommission", "not permitted",
                                  "api key", "safety", "policy", "blocked", "unauthorized", "not have access")):
        return "access_restricted"
    if "reasoning_effort" in message:
        return "reasoning_effort"
    if code == "json_validate_failed" or any(s in message for s in ("schema", "response_format", "json mode")):
        return "json_validate_failed"
    if not code or code == "invalid_request_error":
        return "invalid_request_error"
    return "unknown"


def request_json(model, guide, source, schema):
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable():
        raise RuntimeError("Senaryo yazımı için GitHub Actions'ta geçerli bir GROQ_API_KEY gerekli.")
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": guide}, {"role": "user", "content": source}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "radio_script", "strict": True, "schema": _strict_schema(schema)}},
        "max_completion_tokens": 2500 if "beats" in schema.get("properties", {}) else min(5500, 4500 + len(source) // 12),
    }
    if model.removeprefix("openai/").startswith("gpt-oss-"):
        payload["reasoning_effort"] = "low"
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    print(f"Senaryo yazarı: Groq ({model}).", flush=True)
    waits = (15, 45, 90)
    for attempt in range(len(waits) + 1):
        conn = http.client.HTTPSConnection("api.groq.com", timeout=240)
        delay = 0
        try:
            conn.request("POST", "/openai/v1/chat/completions",
                         body=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers)
            res = conn.getresponse()
            if res.status == 200:
                raw = res.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise RuntimeError("Groq senaryo yanıtı beklenen boyutu aşıyor.")
                try:
                    choice = json.loads(raw)["choices"][0]
                    finish = choice["finish_reason"]
                except (ValueError, KeyError, IndexError, TypeError):
                    raise RuntimeError("Groq senaryo yanıt biçimi geçersiz.") from None
                if finish == "stop":
                    break
                if finish != "length":
                    raise RuntimeError("Groq senaryo çıktısını tamamlamadı.")
                reason = "yanıt uzunluk sınırı"
                payload["max_completion_tokens"] = max(payload["max_completion_tokens"], 5500)
                payload["messages"][0]["content"] += "\nSözcük hedefini koru. Yönergeleri kısa tut, JSON dışında metin yazma."
            elif res.status == 413 and payload["max_completion_tokens"] > 4500:
                reason = "HTTP 413"
                payload["max_completion_tokens"] = 4500
            elif res.status in (408, 429, 498, 500, 502, 503, 504):
                reason = f"HTTP {res.status}"
            else:
                code = _request_issue(res.read(256_000))
                reason = f"HTTP {res.status}, {code}"
                retry_400 = res.status == 400 and attempt < len(waits)
                if retry_400 and code == "reasoning_effort" and "reasoning_effort" in payload:
                    del payload["reasoning_effort"]
                elif (retry_400 and code in ("json_validate_failed", "invalid_request_error")
                      and "response_format" in payload):
                    del payload["response_format"]
                    if code == "invalid_request_error":
                        payload.pop("reasoning_effort", None)
                    payload["messages"][0]["content"] = (guide + "\nYalnız bu şemaya uyan JSON döndür.\n"
                        + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
                    print("Groq şemalı yanıtı tamamlayamadı. Aynı modelin normal metin yanıtı "
                          "yerel senaryo denetiminden geçirilecek.", flush=True)
                else:
                    raise RuntimeError(f"Groq senaryo isteği reddedildi ({reason}).")
            for name in ("Retry-After", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
                seconds = _reset_seconds(res.getheader(name))
                if seconds is not None:
                    delay = seconds
                    break
            if not math.isfinite(delay) or delay > 900:
                error = QuotaPause if reason == "HTTP 429" else RuntimeError
                raise error(f"Groq senaryo hizmeti daha sonra yeniden deneme istiyor ({reason}).")
        except (OSError, http.client.HTTPException):
            reason = "bağlantı veya yanıt zaman aşımı"
        finally:
            conn.close()
        if attempt == len(waits):
            error = QuotaPause if reason == "HTTP 429" else RuntimeError
            raise error(f"Groq senaryo isteği tamamlanamadı ({reason}).")
        delay = max(waits[attempt], delay)
        print(f"Groq senaryo isteği: {reason}. {delay:g} saniye sonra yeniden denenecek.", flush=True)
        time.sleep(delay)
    try:
        content = choice["message"]["content"].strip()
        if content.startswith(("```json\n", "```\n")) and content.endswith("```"):
            content = content.split("\n", 1)[1][:-3]
        result = json.loads(content)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise RuntimeError("Groq senaryo yanıtı geçerli JSON içermiyor.") from None
    if not isinstance(result, dict):
        raise RuntimeError("Groq senaryo yanıtı bir JSON nesnesi olmalı.")
    cast = result.get("cast")
    if isinstance(cast, dict):
        for slot in ("B", "C"):
            if cast.get(slot) is None:
                cast.pop(slot, None)
    return result
