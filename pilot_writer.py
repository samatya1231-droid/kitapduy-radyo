"""Generate structured Turkish radio scripts using the project's Groq account."""
import http.client
import json
import math
import os
import time

DEFAULT_SCRIPT_MODEL = "openai/gpt-oss-120b"


def request_json(model, guide, source, schema):
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable():
        raise RuntimeError("Senaryo yazımı için GitHub Actions'ta geçerli bir GROQ_API_KEY gerekli.")
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": guide + "\nYalnız aşağıdaki şemaya uyan bir JSON nesnesi "
                      "döndür. Alan adlarını ve enum değerlerini aynen kullan.\n"
                      + json.dumps(schema, ensure_ascii=False)}, {"role": "user", "content": source}],
        "response_format": {"type": "json_object"},
    }, ensure_ascii=False).encode("utf-8")
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    print(f"Senaryo yazarı: Groq ({model}).", flush=True)
    waits = (15, 45, 90)
    for attempt in range(len(waits) + 1):
        conn = http.client.HTTPSConnection("api.groq.com", timeout=240)
        delay = 0
        try:
            conn.request("POST", "/openai/v1/chat/completions", body=body, headers=headers)
            res = conn.getresponse()
            if res.status == 200:
                raw = res.read(2_000_001)
                break
            reason = f"HTTP {res.status}"
            if res.status not in (408, 429, 498, 500, 502, 503, 504):
                try:
                    code = json.loads(res.read(8192)).get("error", {}).get("code")
                except (ValueError, AttributeError):
                    code = None
                if code in ("json_validate_failed", "invalid_request_error", "model_not_found", "model_decommissioned"):
                    reason += f", {code}"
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
        result = json.loads(choice["message"]["content"])
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise RuntimeError("Groq senaryo yanıtı geçerli JSON içermiyor.") from None
    if not isinstance(result, dict):
        raise RuntimeError("Groq senaryo yanıtı bir JSON nesnesi olmalı.")
    return result
