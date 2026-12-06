"""Select an episode and write long radio scripts one scene at a time."""
import json
import re

from pilot_gemini import _SCENE_FIELDS, _SCRIPT_SCHEMA, _prepare_performances, acting_guide
from pilot_writer import request_json

DURATIONS = (2, 3, 5, 15, 20)
ENDINGS = ("Otomatik", "Devamı var", "Final")


def select_episode(book, number, minutes, ending):
    sections = [section.strip() for section in re.split(r"(?m)^=== BÖLÜM ===[ \t]*\r?$", book)]
    if not 1 <= number <= len(sections) or not all(sections):
        raise ValueError(f"Bölüm numarasını ve ayraçları kontrol edin. Metinde {len(sections)} bölüm var.")
    limit = 64000 if minutes in (15, 20) else 16000
    text = sections[number - 1]
    if len(text) > limit or minutes not in DURATIONS or ending not in ENDINGS:
        raise ValueError(f"Seçilen bölüm en fazla {limit} karakter olmalı. Süre ve kapanış seçimini kontrol edin.")
    continues = ending == "Devamı var" or (ending == "Otomatik" and number < len(sections))
    if len(sections) > 1:
        text = json.dumps({
            "bölüm": number, "uyarlanacak_metin": text,
            "önceki_bölümün_sonu": sections[number - 2][-1800:] if number > 1 else "",
            "sonraki_bölümün_başı": sections[number][:1200] if number < len(sections) else "",
        }, ensure_ascii=False)
    return text, continues


def save_draft(path, plan, scenes):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"plan": plan, "scenes": scenes}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def long_script(source, minutes, model, ending, draft_path, validate):
    count = 5 if minutes == 15 else 6
    words = round(minutes * 110 / count)
    guide = acting_guide(minutes, f"Tam {count} sahne kur.", count * 32, ending)
    cast_schema = _SCRIPT_SCHEMA["properties"]["cast"]
    plan_schema = {"type": "object", "required": ["title", "cast", "beats"], "properties": {
        "title": {"type": "string"}, "cast": cast_schema,
        "beats": {"type": "array", "minItems": count, "maxItems": count, "items": {"type": "string"}},
    }}
    if draft_path.is_file():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        plan, scenes = draft["plan"], draft["scenes"]
        print(f"Senaryo taslağı geri yüklendi: {len(scenes)}/{count} sahne hazır.", flush=True)
    else:
        plan = request_json(model, guide + "\nŞimdi yalnız sahne planını ver. Her sahne için kaynakta "
                            "geçen olay, iki kişi arasındaki değişim ve duyulan son hareketi yaz. "
                            "Son sahnenin kesileceği anı belirt.", source, plan_schema)
        if (not isinstance(plan, dict) or not isinstance(plan.get("title"), str) or not plan["title"].strip()
                or not isinstance(plan.get("beats"), list) or len(plan["beats"]) != count
                or not all(isinstance(b, str) and b.strip() for b in plan["beats"])):
            raise ValueError("Senaryo planı istenen sahne sayısını veya başlığı içermiyor.")
        _prepare_performances({"cast": plan.get("cast"), "scenes": []})
        scenes = []
        save_draft(draft_path, plan, scenes)
    schema = {"type": "object", "properties": _SCENE_FIELDS, "required": list(_SCENE_FIELDS)}
    passage = source
    if source.startswith("{"):
        try:
            selected = json.loads(source)
            if isinstance(selected, dict) and "uyarlanacak_metin" in selected:
                passage = selected
        except ValueError:
            pass
    for index in range(len(scenes), count):
        scene_guide = acting_guide(minutes, "Yalnız istenen sahneyi üret.", 32,
                                   ending if index == count - 1 else "Sonraki sahneye alan bırak.",
                                   scene_words=words)
        brief = (f"Şimdi yalnız {index + 1}. sahneyi yaz. Bu sahne için yaklaşık {words} konuşulan "
                 "sözcük, en fazla 32 replik kullan. Örneğin 20–24 repliğe ortalama 15–17 sözcük dağıt. "
                 "Sayarken yalnız text alanını hesaba kat. Diğer sahnelerin olaylarına ilerleme. "
                 "Plana ve oyuncu adlarına bağlı kal. Önceki replikleri tekrar okuma.")
        context = {"kaynak": passage, "plan": plan, "önceki_sahnenin_son_sözleri":
                   [line["text"] for line in scenes[-1]["lines"][-3:]] if scenes else []}
        for attempt in range(3):
            print(f"{index + 1}/{count}. sahne yazılıyor (taslak {attempt + 1}).", flush=True)
            raw = request_json(model, scene_guide + "\n" + brief, json.dumps(context, ensure_ascii=False), schema)
            try:
                if not isinstance(raw, dict) or not isinstance(raw.get("lines"), list) or not 1 <= len(raw["lines"]) <= 32:
                    raise ValueError("Sahne 1–32 replik içermeli.")
                raw["id"] = f"scene-{index + 1:02d}"
                piece = _prepare_performances({"title": plan["title"], "cast": plan["cast"], "scenes": [raw]})
                validate(piece)
                actual = sum(len(line["text"].split()) for line in raw["lines"])
                within_target = .75 * words <= actual <= 1.25 * words
                if not within_target and index == count - 1 and .5 * words <= actual <= 1.5 * words:
                    episode_words = actual + sum(len(line["text"].split()) for s in scenes for line in s["lines"])
                    within_target = minutes * 99 <= episode_words <= minutes * 121
                    if within_target:
                        print(f"Kapanış {actual} sözcük; bölüm toplamı hedef aralıkta ({episode_words} sözcük).", flush=True)
                if not within_target:
                    raise ValueError(f"Sahnede {actual} sözcük var. Hedef yaklaşık {words}.")
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                print(f"{index + 1}. sahne düzeltme gerektiriyor ({type(exc).__name__}).", flush=True)
                if attempt == 2:
                    raise ValueError(f"{index + 1}. sahne senaryo kontrolünden geçmedi: {exc}") from exc
                if isinstance(raw, dict) and isinstance(raw.get("lines"), list):
                    context["düzeltilecek_replikler"] = [line.get("text", "") for line in raw["lines"][:32]
                                                         if isinstance(line, dict)]
                brief += f" Önceki taslağı düzelt. {exc}"
                continue
            scenes.append(raw)
            save_draft(draft_path, plan, scenes)
            print(f"{index + 1}/{count}. sahne hazır ({actual} sözcük).", flush=True)
            break
    return {"title": plan["title"], "cast": plan["cast"], "scenes": scenes, "recording_format": "dialogue-v2"}
