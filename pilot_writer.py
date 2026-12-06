"""Generate structured Turkish radio scripts using the project's Groq account."""
import http.client
import json
import math
import os
import time

DEFAULT_SCRIPT_MODEL = "openai/gpt-oss-120b"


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


def request_json(model, guide, source, schema):
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable():
        raise RuntimeError("Senaryo yazımı için GitHub Actions'ta geçerli bir GROQ_API_KEY gerekli.")
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": guide}, {"role": "user", "content": source}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "radio_script", "strict": True, "schema": _strict_schema(schema)}},
        "max_completion_tokens": 4096 if "beats" not in schema.get("properties", {}) else 1500,
    }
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
                break
            reason = f"HTTP {res.status}"
            if res.status == 413 and payload["max_completion_tokens"] > 2048 and attempt < len(waits):
                payload["max_completion_tokens"] = 2048
                print("Groq istek boyutu sınırı bildirdi. Yanıt bütçesi küçültüldü.", flush=True)
                continue
            if res.status not in (408, 429, 498, 500, 502, 503, 504):
                try:
                    code = json.loads(res.read(256_000)).get("error", {}).get("code")
                except (ValueError, AttributeError):
                    code = None
                if code in ("json_validate_failed", "invalid_request_error", "model_not_found", "model_decommissioned"):
                    reason += f", {code}"
                if (res.status == 400 and code == "json_validate_failed" and "response_format" in payload
                        and attempt < len(waits)):
                    del payload["response_format"]
                    payload["messages"][0]["content"] = (guide + "\nYalnız bu şemaya uyan JSON döndür.\n"
                        + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
                    print("Groq şemalı yanıtı tamamlayamadı. Aynı modelin normal metin yanıtı "
                          "yerel senaryo denetiminden geçirilecek.", flush=True)
                    continue
                raise RuntimeError(f"Groq senaryo isteği reddedildi ({reason}).")
            hint = res.getheader("Retry-After")
            if hint is not None:
                try:
                    delay = float(hint)
                except ValueError:
                    delay = float("inf")
                if not math.isfinite(delay) or delay > 180:
                    raise RuntimeError(f"Groq senaryo hizmeti daha sonra yeniden deneme istiyor ({reason}).")
        except (OSError, http.client.HTTPException):
            reason = "bağlantı veya yanıt zaman aşımı"
        finally:
            conn.close()
        if attempt == len(waits):
            raise RuntimeError(f"Groq senaryo isteği tamamlanamadı ({reason}).")
        delay = max(waits[attempt], delay)
        print(f"Groq senaryo isteği: {reason}. {delay:g} saniye sonra yeniden denenecek.", flush=True)
        time.sleep(delay)
    if len(raw) > 2_000_000:
        raise RuntimeError("Groq senaryo yanıtı beklenen boyutu aşıyor.")
    try:
        choice = json.loads(raw)["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise RuntimeError("Groq senaryo çıktısını tamamlamadı.")
        content = choice["message"]["content"].strip()
        if content.startswith(("```json\n", "```\n")) and content.endswith("```"):
            content = content.split("\n", 1)[1][:-3]
        result = json.loads(content)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise RuntimeError("Groq senaryo yanıtı geçerli JSON içermiyor.") from None
    if not isinstance(result, dict):
        raise RuntimeError("Groq senaryo yanıtı bir JSON nesnesi olmalı.")
    cast = result.get("cast")
    if isinstance(cast, dict) and cast.get("B") is None:
        cast.pop("B", None)
    return result
