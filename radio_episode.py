"""Select an episode and write long radio scripts one scene at a time."""
import json
import re
from bisect import bisect_right
from copy import deepcopy

from pilot_gemini import (PHYSICAL_GUIDE, _EDITOR, _SCENE_FIELDS, _SCENE_REQUIRED, _SCRIPT_SCHEMA, _check_direction_variety,
                          _prepare_performances, acting_guide, check_narrator, narrator_guide, normalize_draft_cast)
import radio_habits
import radio_memory
import radio_genre
import radio_soundscape
import radio_startle
import radio_tension
import radio_address
import radio_trust
import radio_privacy
import radio_confessor
import radio_rapport
import radio_hurt
import radio_knowledge
from radio_profiles import THEMES, active_rapport, align_cast, name_key
from radio_emotion import closing_moods
from pilot_writer import request_json, writing_session

LONG_SCENES = {10: 4, 15: 5, 20: 6}
DURATIONS = (2, 3, 5, *LONG_SCENES)
ENDINGS = ("Otomatik", "Devamı var", "Final")


# Source words, not spoken words. The adaptation condenses descriptions into sound.
SOURCE_WORDS_PER_MINUTE = 170
_DIVIDER = re.compile(r"(?m)^[ \t]*=== BÖLÜM ===[ \t]*\r?$")
_HEADING = re.compile(
    r"(?im)^[ \t]*(?P<title>#{1,6}[ \t]+.{1,90}|"
    r"(?:bölüm|kısım|fasıl|chapter|part|book)[ \t]+[^\n]{1,80}|"
    r"(?:\d+\.?|[ivxlcdm]+\.?|\w+nc[ıiuü])[ \t]+(?:bölüm|kısım|fasıl)\b[^\n]{0,70}|"
    r"[IVXLCDM]{1,8}\.?|\*([ \t]*\*){2,})[ \t]*$"
)
_STOP = re.compile(r"""[.!?…]["'”’»)]*$""")
_ABBREVIATION = re.compile(r"(?i)(?:[a-zçğıöşü]|dr|prof|av|sn|vb|vs|örn|sy|no|\d+)\.$")
_SCENE_DIVIDER = re.compile(r"^(?:\*(?:\s*\*){2,}|-(?:\s*-){2,}|=(?:\s*=){2,}|~(?:\s*~){2,}|•(?:\s*•){2,})$")
_SCENE_OPENING = re.compile(
    r"^(?:"
    r"ertesi\s+(?:sabah|gün|gece|akşam)\b|"
    r"o\s+(?:akşam|gece|sabah|gün)\b|"
    r"sonraki\s+(?:gün|sabah|akşam|gece)\b|"
    r"(?:(?:bir|iki|üç|dört|beş|birkaç|biraz|az|bir\s+süre|dakikalar|saatler|günler|haftalar|aylar|yıllar)\s+)?"
    r"(?:(?:dakika|saat|gün|hafta|ay|yıl)\s+)?sonra\b|"
    r"kapının\s+önünde\b|kapıda\b|kapıyı\s+(?:aç|çal|it)|"
    r"merdiven(?:leri|den|lerde|e)\b|"
    r"içeri\s+gir|dışarı\s+çık|"
    r"oda(?:ya|da|dan)\b|salon(?:a|da)\b|koridor(?:a|da)\b|ofis(?:e|te)\b|büro(?:ya|da)\b|"
    r"sokak(?:ta|tan)\b|sokağa\b|cadde(?:de|ye)\b|bahçe(?:de|ye)\b|iskele(?:de|ye)\b|liman(?:da|a)\b|istasyon(?:da|a)\b|"
    r"(?:sabah|akşam|gece)\s+(?:olduğunda|erken|üstü|yarısı|saat|geç)\b"
    r")"
)


def source_limit(minutes):
    if minutes not in DURATIONS:
        raise ValueError("Hedef süreyi kontrol edin.")
    return 64000 if minutes in LONG_SCENES else 16000


def _split_book(text, target, limit):
    """Return contiguous slices. Prefer a chapter near the target over a sentence."""
    starts = [m.start() for m in re.finditer(r"\S+", text)]
    headings = {m.start("title") for m in _HEADING.finditer(text)}
    parts = []
    start = 0
    while start < len(starts):
        first = starts[start]
        stop = bisect_right(starts, first + limit, lo=start + 1)
        remaining = len(starts) - start
        if remaining <= target * 1.35 and len(text) - first <= limit:
            parts.append(text[first:])
            break
        # Balance the final two episodes so the last one isn't a few lines long.
        ideal = remaining // 2 if remaining < target * 1.65 else target
        best = None
        for i in range(start + 1, stop):
            pos, previous = starts[i], starts[i - 1]
            token = text[previous:pos].rstrip()
            gap = text[previous + len(token):pos]
            if pos in headings:
                rank = 0
            elif _STOP.search(token) and not _ABBREVIATION.fullmatch(token):
                rank = 1 if gap.count("\n") >= 2 else 2 if "\n" in gap else 3
            else:
                continue
            distance = abs(i - start - ideal)
            outside = distance > ideal * .35 or len(starts) - i < target * .40
            score = (4 if outside else rank, distance, i)
            if best is None or score < best:
                best = score
            if i - start > ideal * 1.35:
                break
        if best is None:
            if len(text) - first <= limit:
                parts.append(text[first:])
                break
            raise ValueError("Güvenli bölüm sınırı bulunamadı. Metne === BÖLÜM === ayracı ekleyin.")
        end = best[-1]
        parts.append(text[first:starts[end]].rstrip())
        start = end
    return parts


def source_sections(book, minutes, *, auto_split=False):
    limit = source_limit(minutes)
    text = book.replace("\r\n", "\n").replace("\r", "\n").strip()
    sections = [section.strip() for section in _DIVIDER.split(text)]
    if not all(sections):
        raise ValueError("Metinde boş bölüm var. Dosyayı ve bölüm ayraçlarını kontrol edin.")
    if auto_split and len(sections) == 1:
        sections = _split_book(text, minutes * SOURCE_WORDS_PER_MINUTE, limit)
    return sections


def select_episode(book, number, minutes, ending, *, auto_split=False):
    sections = source_sections(book, minutes, auto_split=auto_split)
    if not 1 <= number <= len(sections):
        raise ValueError(f"Bölüm numarasını ve ayraçları kontrol edin. Metinde {len(sections)} bölüm var.")
    limit = source_limit(minutes)
    text = sections[number - 1]
    if len(text) > limit or ending not in ENDINGS:
        raise ValueError(f"Seçilen bölüm en fazla {limit} karakter olmalı. Süre ve kapanış seçimini kontrol edin.")
    continues = ending == "Devamı var" or (ending == "Otomatik" and number < len(sections))
    if len(sections) > 1:
        text = json.dumps({
            "bölüm": number, "uyarlanacak_metin": text,
            "önceki_bölümün_sonu": sections[number - 2][-1800:] if number > 1 else "",
            "sonraki_bölümün_başı": sections[number][:1200] if number < len(sections) else "",
        }, ensure_ascii=False)
    return text, continues


def save_draft(path, plan, scenes, trust_start=None, knowledge_start=None, rapport_start=None):
    if isinstance(plan, dict) and "theme" in plan and plan.get("theme") not in THEMES:
        raise ValueError("Senaryo müzik teması geçersiz.")
    tmp = path.with_suffix(".tmp")
    draft = {"plan": plan, "scenes": scenes, "trust_start": trust_start or []}
    if knowledge_start:
        draft["knowledge_start"] = knowledge_start
    if rapport_start:
        draft["rapport_start"] = rapport_start
    tmp.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _boundary_bonus(text, match):
    """Score natural scene/time/location transitions above ordinary paragraph or sentence cuts."""
    pos = match.end()
    raw = match.group()
    token = raw.rstrip()
    gap = raw[len(token):]
    is_newline = "\n" in gap
    is_blank = gap.count("\n") >= 2

    line_start = text.rfind("\n", 0, match.start()) + 1
    prev_line = text[line_start : match.start() + len(token)].strip()
    next_end = text.find("\n", pos)
    next_line = (text[pos:] if next_end == -1 else text[pos:next_end]).strip()

    # Never split right BEFORE an ornamental divider (***, ---, ===); prefer right AFTER it.
    if is_newline and _SCENE_DIVIDER.fullmatch(next_line):
        return -50.0

    next_head = name_key(text[pos : pos + 80])
    has_opening = is_newline and bool(_SCENE_OPENING.match(next_head))
    is_heading = is_newline and bool(_HEADING.fullmatch(next_line))

    if is_newline and _SCENE_DIVIDER.fullmatch(prev_line):
        return 115.0 if has_opening else 100.0
    if is_heading:
        return 100.0
    if is_blank and has_opening:
        return 85.0
    if is_blank:
        return 65.0
    if has_opening:
        return 55.0
    if is_newline:
        return 30.0 if _STOP.search(token) and not _ABBREVIATION.fullmatch(token) else 20.0
    return 0.0


def scene_sources(source, count):
    """Order contiguous source passages before outlining, preferring natural Turkish scene breaks."""
    data = {"uyarlanacak_metin": source}
    if source.startswith("{"):
        try:
            obj = json.loads(source)
            if isinstance(obj, dict) and isinstance(obj.get("uyarlanacak_metin"), str):
                data = obj
        except ValueError:
            pass
    text = data["uyarlanacak_metin"]
    # A short fragment may have fewer safe boundaries than scenes.
    matches = [m for m in re.finditer(r"\S+\s+", text)
               if ("\n" in m.group() or (_STOP.search(m.group().rstrip())
                                       and not _ABBREVIATION.fullmatch(m.group().rstrip())))]
    if len(matches) < count - 1 and len(text) > 2400:
        matches = list(re.finditer(r"\s+", text))
        bonuses = [0.0] * len(matches)
    else:
        bonuses = [_boundary_bonus(text, m) for m in matches]
    ends = [m.end() for m in matches]
    if len(ends) < count - 1:
        return [data.copy() for _ in range(count)]
    seg = len(text) / count
    radius = 0.25 * seg
    bounds, start = [0], 0
    for i in range(1, count):
        target = len(text) * i / count
        max_idx = len(ends) - (count - 1 - i)
        prev_bound = bounds[-1]
        remaining_scenes = count - i
        window = [
            x for x in range(start, max_idx)
            if abs(ends[x] - target) <= radius
            and 0.55 * seg <= (ends[x] - prev_bound) <= 1.45 * seg
            and (len(text) - ends[x]) >= 0.55 * seg * remaining_scenes
        ]
        if window:
            j = max(
                window,
                key=lambda x: (
                    bonuses[x] - 12.0 * abs(ends[x] - target) / max(1.0, radius),
                    -abs(ends[x] - target),
                ),
            )
        else:
            j = min(range(start, max_idx), key=lambda x: abs(ends[x] - target))
        bounds.append(ends[j])
        start = j + 1
    bounds.append(len(text))
    chunks = [{"uyarlanacak_metin": text[a:b], "aralık": [a, b]} for a, b in zip(bounds, bounds[1:])]
    for i, key in [(0, "önceki_bölümün_sonu"), (-1, "sonraki_bölümün_başı")]:
        if data.get(key):
            chunks[i][key] = data[key]
    return chunks


@writing_session()
def long_script(source, minutes, model, ending, draft_path, validate, cast_context="", narrator="", roster=None,
                trust_start=None, knowledge_start=None, rapport_start=None):
    count = LONG_SCENES[minutes]
    words = round(minutes * 110 / count)
    guide = (acting_guide(minutes, f"Tam {count} sahne kur.", count * 32, ending, narrator=narrator)
             + radio_habits.PLAN + radio_genre.BOOK_GUIDE + cast_context + narrator_guide(narrator))
    cast_schema = _SCRIPT_SCHEMA["properties"]["cast"]
    passages = scene_sources(source, count)
    plan_schema = {"type": "object", "required": ["title", "cast", "beats", *_EDITOR], "properties": {
        **_EDITOR,
        "title": {"type": "string"}, "cast": cast_schema,
        "beats": {"type": "array", "minItems": count, "maxItems": count, "items": {"type": "string"}},
    }}
    if draft_path.is_file():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        plan, scenes = draft["plan"], draft["scenes"]
        trust_start = draft.get("trust_start", [])
        rapport_start = draft.get("rapport_start", [])
        knowledge_start = draft.get("knowledge_start", [])
        if isinstance(plan, dict) and "theme" in plan and plan.get("theme") not in THEMES:
            raise ValueError("Senaryo müzik teması geçersiz.")
        radio_habits.prepare(plan["cast"], roster)
        print(f"Senaryo taslağı geri yüklendi: {len(scenes)}/{count} sahne hazır.", flush=True)
    else:
        outline = json.dumps({"sıralı_sahneler": passages}, ensure_ascii=False) if "aralık" in passages[0] else source
        plan = request_json(model, guide + "\nŞimdi yalnız sahne planını ver. Numaralı kaynak dilimi varsa her "
                            "sahneye sırasıyla tam bir dilim ata. Her sahne için kaynakta "
                            "geçen olay, iki kişi arasındaki değişim ve duyulan son hareketi yaz. "
                            "Son sahnenin kesileceği anı belirt.", outline, plan_schema)
        if (not isinstance(plan, dict) or not isinstance(plan.get("title"), str) or not plan["title"].strip()
                or not isinstance(plan.get("beats"), list) or len(plan["beats"]) != count
                or not all(isinstance(b, str) and b.strip() for b in plan["beats"])):
            raise ValueError("Senaryo planı istenen sahne sayısını veya başlığı içermiyor.")
        if "theme" in plan and plan.get("theme") not in THEMES:
            raise ValueError("Senaryo müzik teması geçersiz.")
        normalize_draft_cast(plan, roster)
        _prepare_performances({"cast": plan.get("cast"), "scenes": []})
        radio_habits.prepare(plan["cast"], roster)
        if narrator and name_key(narrator) not in {name_key(r["name"]) for r in plan["cast"].values()}:
            raise ValueError("Seçilen anlatıcı sahne planının oyuncu kadrosunda yok.")
        scenes = []
        save_draft(draft_path, plan, scenes, trust_start, knowledge_start, rapport_start)
    schema = {"type": "object", "properties": deepcopy(_SCENE_FIELDS), "required": _SCENE_REQUIRED}
    if narrator:
        names = [role["name"] for role in plan["cast"].values()]
        narrator = next((name for name in names if name_key(name) == name_key(narrator)), None)
        if narrator is None:
            raise ValueError("Seçilen anlatıcı kayıtlı sahne planında yok.")
        fields = schema["properties"]["lines"]["items"]["properties"]
        fields["character"]["enum"] = names
    for index in range(len(scenes), count):
        passage = passages[index]
        # Keep the closing scene within reach even if earlier scenes were short.
        prior_words = sum(len(line["text"].split()) for s in scenes for line in s["lines"])
        target = round((minutes * 110 - prior_words) / (count - index))
        target = max(round(words * .85), min(round(words * 1.35), target))
        minimum = minutes * 95 - prior_words if index == count - 1 else round(words * .75)
        maximum = minutes * 125 - prior_words if index == count - 1 else round(words * 1.25)
        target = max(minimum, min(maximum, target))
        example_lines = min(28, round(target / 14))
        scene_schema = deepcopy(schema)
        scene_schema["properties"]["lines"].update(minItems=example_lines, maxItems=32)
        scene_guide = acting_guide(minutes, "Yalnız istenen sahneyi üret.", 32,
                                   ending if index == count - 1 else "Sonraki sahneye alan bırak.",
                                   scene_words=target, narrator=narrator)
        scene_guide += radio_habits.WRITE + radio_genre.SCENE_GUIDE + PHYSICAL_GUIDE + radio_soundscape.GUIDE
        scene_guide += radio_soundscape.WINDOW_GUIDE + radio_startle.GUIDE
        if narrator:
            scene_guide += (narrator_guide(narrator) if index == 0 else
                            f"\nAnlatım gerekirse yalnız {narrator} kendi adıyla narration kipinde konuşur.")
        brief = (f"Şimdi yalnız {index + 1}. sahneyi yaz. Bu sahne için yaklaşık {target} konuşulan "
                 f"sözcük kullan. {example_lines}–32 replik yaz. Toplam en az {minimum}, en çok {maximum} sözcük gerekli. "
                 "Kısa tepkileri karakterin isteği ve engeliyle ilişkilendir. Kaynağın izin verdiği "
                 "yerlerde birinin sözü diğerinin kararını değiştirsin. Süreyi doldurmak için anlatıcının "
                 "sözlerini veya duyulan hareketi tekrarlama. Replik başına ortalama 14 sözcük hedefle. "
                 "Sayarken yalnız text alanını hesaba kat. Diğer sahnelerin olaylarına ilerleme. "
                 "Plana ve oyuncu adlarına bağlı kal. Önceki replikleri tekrar okuma.")
        context = {"kaynak": passage, "plan": plan, "bu_sahne": plan["beats"][index], "önceki_sahnenin_son_sözleri":
                   [line["text"] for line in scenes[-1]["lines"][-3:]] if scenes else []}
        moods = closing_moods(scenes, plan["cast"], planner=radio_tension.plan, memory_style=radio_memory.STYLE,
                              scene_emotion_style=radio_memory.SCENE_STYLE)
        history = {"cast": plan["cast"], "scenes": scenes, "trust_style": radio_address.TRUST_STYLE,
                   "rebuild_style": radio_address.REBUILD_STYLE, "privacy_style": radio_privacy.STYLE,
                   "confessor_style": radio_confessor.STYLE,
                   "soundscape_style": radio_soundscape.STYLE}
        _, known = radio_knowledge.track(history, knowledge_start)
        if known:
            context["kişilerin_bilgisi"] = known
            brief += (" Önceki bilgileri kişi ve konu bazında koru. asked soru, suspects şüphe, known kesin bilgi. "
                      "Bir kişi zaten bildiği şeye ikinci kez şaşırmasın. Bilgi eksikse kaynağa bağlı kal.")
        history["trust_start"] = trust_start or []
        history["scenes"] = [dict(s, lines=[dict(t) for t in s["lines"]]) for s in scenes]
        radio_trust.prepare(history)
        current = history.get("trust_end", [])
        hurts = radio_hurt.writer_context(history)
        rapport = radio_rapport.track(history, rapport_start or [], trust_start or [])
        rapport = active_rapport(rapport, current)
        radio_soundscape.prepare(history)
        held = radio_privacy.prepare(history)
        if held:
            context["ertelenen_konular"] = held[-6:]
            brief += (" Konuyu yalnız kaynakta aynı iki kişi baş başa kalıp gerçekten açarsa aynı topic ile sürdür. "
                      "Ertelemenin kendisi dinleyene yeni bilgi vermez.")
        if rapport:
            context["yakınlık"] = radio_rapport.writer_notes(rapport)
            brief += (" Yakınlığı yalnız belirtilen yönde, olağan cevapların tonunda hissettir. "
                      "Duygu ve olaylar öncelikli. Yeni bir itiraf veya hitap ekleme.")
        if hurts:
            context["kırgınlıklar"] = hurts
            brief += (" Kırgınlık yalnız belirtilen kişiye yöneliktir. Kaynak destekliyorsa doğal hitabı "
                      "hafifçe mesafeli tut. Özür veya barışma uydurma, kırgınlığı sözle açıklatma.")
        if current:
            context["güven_durumu"] = current
            brief += (" Konuşanın dinleyene güvenindeki değişimi bu sahnede de gözet. "
                      "Yeni bir olay yazma. Kişinin kalıcı hitap tavrını değiştirme.")
        if moods:
            context["önceki_sahnenin_duyguları"] = moods
            brief += (" Yalnız konuşma kesintisiz sürüyorsa continues true seç ve her oyuncunun "
                      "önceki duygusunu kendi ilk cevabında hissettir. Kaygının nedeni hâlâ geçerliyse "
                      "teselliyi rahatlama sayma. Anlık şaşkınlık veya kararlılık önceki duyguyu "
                      "silmesin. Nedeni çözülünce relief kullan. Zaman atladıysa taşıma.")
        for attempt in range(3):
            print(f"{index + 1}/{count}. sahne yazılıyor (taslak {attempt + 1}).", flush=True)
            raw = None
            try:
                raw = request_json(model, scene_guide + "\n" + brief, json.dumps(context, ensure_ascii=False), scene_schema)
                if not isinstance(raw, dict) or not isinstance(raw.get("lines"), list) or not 1 <= len(raw["lines"]) <= 32:
                    raise ValueError("Sahne 1–32 replik içermeli.")
                raw["id"] = f"scene-{index + 1:02d}"
                if "aralık" in passage:
                    raw["source_range"] = passage["aralık"]
                align_cast({"cast": plan["cast"], "scenes": [raw]}, roster)
                # A generic narration label has no actor of its own in first-person mode.
                # Keep named dialogue untouched and retain the strict narrator check.
                if narrator:
                    for line in raw["lines"]:
                        if line.get("perspective") == "narration" and name_key(line["character"]) == name_key("Anlatıcı"):
                            line["character"] = narrator
                piece = _prepare_performances({"title": plan["title"], "cast": plan["cast"], "scenes": [raw]})
                if narrator and (index == 0 or any(line.get("perspective") == "narration" or line["speaker"] == "N"
                                                   for line in raw["lines"])):
                    check_narrator(piece, narrator)
                _check_direction_variety(piece)
                validate(piece)
                actual = sum(len(line["text"].split()) for line in raw["lines"])
                if index == count - 1:
                    episode_words = actual + prior_words
                    within_target = minutes * 95 <= episode_words <= minutes * 125
                    if within_target:
                        print(f"Kapanış {actual} sözcük; bölüm toplamı hedef aralıkta ({episode_words} sözcük).", flush=True)
                else:
                    within_target = .75 * words <= actual <= 1.25 * words
                if not within_target:
                    if actual < minimum:
                        delta = min(32 - len(raw["lines"]), (target - actual + 13) // 14)
                        bounds = scene_schema["properties"]["lines"]
                        bounds["minItems"] = max(bounds["minItems"], len(raw["lines"]) + delta)
                        raise ValueError(f"Sahnede {actual} sözcük var. Olay sırasını koruyarak sahneye "
                                         f"yaklaşık {target - actual} sözcük daha ekle. Dolgu veya tekrar kullanma.")
                    raise ValueError(f"Sahnede {actual} sözcük var. Hedef yaklaşık {target}.")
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
            save_draft(draft_path, plan, scenes, trust_start, knowledge_start, rapport_start)
            print(f"{index + 1}/{count}. sahne hazır ({actual} sözcük).", flush=True)
            break
    return {**{key: plan[key] for key in _EDITOR if key in plan}, "title": plan["title"],
            "cast": plan["cast"], "scenes": scenes, "recording_format": "dialogue-v2",
            "trust_start": trust_start or [], "knowledge_start": knowledge_start or [],
            "rapport_start": rapport_start or []}
