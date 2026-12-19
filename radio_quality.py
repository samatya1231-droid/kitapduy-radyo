"""Short listening comparisons for the studio and the approved preview."""

from collections import defaultdict
from html import escape

from radio_listen import distance
from radio_voice import drift
from radio_timbre import expressive
from radio_emotion import label as acting_label
from radio_reaction import PLAYS
from radio_turns import LABELS
from radio_pause import LABELS as REST_LABELS
from radio_phrasing import LABELS as PHRASE_LABELS

MODE = {"scene": "Diyalog", "narration": "Anlatım", "inner": "İç ses"}


def audit(report, rows, references):
    """Compare the same role and perspective. Approximate cuts are listening aids only."""
    notes = {entry["line"]: entry for entry in report["listen"]}

    def warn(row, message):
        notes.setdefault(
            row["line"], {"line": row["line"], "start_ms": row["start_ms"], "notes": []}
        )["notes"].append(message)

    for hit in report["pronunciation"]:
        if hit["state"] == "listen":
            warn(
                rows[hit["line"] - 1],
                f"«{hit['word']}» sözcüğündeki ş sesini dinle. Olası s benzerliği.",
            )

    groups = defaultdict(list)
    for row in rows:
        if not row.get("_overlap") and row["end_ms"] - row["start_ms"] >= 850:
            groups[row["name"], row["mode"]].append(row)
    checks = []
    for key, group in groups.items():
        ref = references.get(key)
        reliable = [
            r
            for r in group
            if r["boundary"] != "tahmini"
            and not expressive(r)
            and "pitch" in (r.get("measure") or {})
            and r["measure"]["level"] > -39
            and r["measure"]["silence_s"] <= 1.9
            and r["words"] >= 3
        ]
        if ref and reliable:
            anchor = min(reliable, key=lambda r: distance(ref, r["measure"]))
        else:
            anchor = (reliable or group)[0]
        others = [r for r in group if r["group"] != anchor["group"]]
        if not others:
            continue
        # Report every strong departure, but only feature one comparison per role.
        flagged = []
        if ref:
            for row in reliable:
                if row is not anchor and row in others and drift(ref, row["measure"]):
                    flagged.append(row)
                    warn(
                        row,
                        f"Aynı rolün {anchor['line']}. repliğiyle karşılaştır. Perde ve tını birlikte değişti.",
                    )
        marked = [r for r in others if r["line"] in notes]
        choices = flagged or marked or [r for r in others if r["scene"] != anchor["scene"]] or others

        def priority(row, reliable=reliable, ref=ref, anchor=anchor):
            return (
                not expressive(row),
                row in reliable,
                distance(ref, row["measure"]) if ref and row in reliable else 0.0,
                abs(row["line"] - anchor["line"]),
            )

        candidate = max(choices, key=priority)
        checks.append(
            {
                "anchor": anchor["line"],
                "line": candidate["line"],
                "alert": bool(flagged),
                "estimated": any(
                    r["boundary"] == "tahmini" for r in (anchor, candidate)
                ),
            }
        )
    report["comparisons"] = checks
    report["listen"] = sorted(notes.values(), key=lambda n: n["line"])


def clip_end(row, start, target, pauses):
    """Stop in a real breath, or let the actor finish the line."""
    stop = row["radio_end_ms"]
    candidates = [row["radio_start_ms"] + t for t in pauses.get(row["line"], ())]
    choices = [t for t in candidates if 0.58 * target <= t - start <= 1.4 * target]
    if stop - start > target and choices:
        return min(choices, key=lambda t: abs(t - start - target))
    return stop


def performances(rows):
    """Each chain follows just one actor until a reset, a release or a cut."""
    chains, links = [], {}
    for row in rows:
        beat = row.get("acting")
        if not beat or row.get("mode") != "scene" or row.get("_overlap"):
            continue
        key = (row["name"], beat.get("from_line"))
        chain = links.get(key)
        if chain is None:
            chain = []
            chains.append(chain)
        chain.append(row)
        links[row["name"], row["line"]] = chain
    return [c for c in chains if len(c) > 1]


def conversations(rows):
    """Listen through both sides of the exchange, including the actual intervening silence."""
    spans = []
    for i in range(1, len(rows)):
        prev, row = rows[i-1], rows[i]
        if (prev.get("mode") != "scene" or row.get("mode") != "scene"
                or prev.get("scene") != row.get("scene") or prev["name"] == row["name"]):
            continue
        if row["radio_start_ms"] < prev["radio_end_ms"]:
            label = "Söz kesme"
        elif row.get("response") in PLAYS:
            label = PLAYS[row["response"]].label
        else:
            label = LABELS.get(row.get("handoff"))
        if not label:
            continue
        start = row.get("exchange_from", prev["line"]) - 1
        pair = {prev["name"], row["name"]}
        if (spans and spans[-1][1] >= start and spans[-1][2] == pair
                and row["radio_end_ms"] - rows[spans[-1][0]]["radio_start_ms"] <= 35000):
            a, _, _, labels = spans.pop()
            start = min(start, a)
            if labels[-1] != label:
                labels.append(label)
        else:
            labels = [label]
        spans.append((start, i, pair, labels))
    for start, end, _, labels in spans:
        first, last = rows[start], rows[end]
        at = max(0, first["radio_start_ms"] - 80)
        until = last["radio_end_ms"]
        minute, second = divmod(at // 1000, 60)
        approx = any(r.get("boundary") == "tahmini" for r in rows[start:end+1])
        names = escape(first["name"]) + " ve " + escape(rows[start+1]["name"])
        yield (
            f'<article><b>{names}</b><p>{" → ".join(labels)}</p>'
            f'<button data-start="{at}" data-end="{until}">Konuşmayı dinle '
            f'<time>{minute:02}:{second:02} · {round((until-at)/1000)} sn</time></button>'
            + ('<small>Ortak kayıtta replik sınırları yaklaşık.</small>' if approx else '')
            + '</article>'
        )


def transitions(rows):
    """Save listening locations only, never the measurements for these excerpts."""
    selected = {}
    for row in rows:
        join = row.pop("_join", None)
        if join:
            key = row["name"], row["mode"]
            if key not in selected or join[1] > selected[key][0]:
                selected[key] = join[1], join[0], row["line"]
    return [(first, last) for _, first, last in selected.values()]


def music_clips(rows, changes):
    """Keep the listening list short and use the rendered track's clock."""
    titles = {"admission": "Sorudan itirafa", "suspicion": "Şüphenin artışı",
              "hesitation": "Cevaptan önceki tereddüt", "distance": "Uzaklaşan ses"}
    latest = rows[-1]["radio_end_ms"] if rows else 0
    used = set()
    for event in changes:
        key = event["cue"]
        if key not in titles or key in used:
            continue
        used.add(key)
        start = max(0, event["start_ms"]-1000)
        end = min(latest, event["end_ms"]+1800)
        minute, second = divmod((event.get("quiet_ms") or event["start_ms"])//1000,60)
        focus = "Müziğin sustuğu an" if key == "admission" else "Müzik geçişi"
        yield (f'<article><b>{titles[key]}</b><p>{focus} · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">Sahneyi dinle</button></article>')


def movement_clips(rows, events):
    """Audition a few distinct actions on the final MP3 clock, including nearby foley."""
    labels = {"face_door": "Kapıya sesleniyor", "turn": "Başını çeviriyor",
              "to_door": "Kapının yanında", "approach": "Yaklaşıyor", "away": "Uzaklaşıyor",
              "enter_room": "İçeri giriyor", "leave_room": "Odadan çıkıyor",
              "left": "Sola ilerliyor", "right": "Sağa ilerliyor",
              "behind_door": "Kapının arkasında", "next_room": "Yan odada"}
    by_line = defaultdict(list)
    for event in events:
        if event.get("when") == "movement" or event.get("cue") in ("hurry", "door_soft", "door_urgent", "latch"):
            by_line[event["line"]].append(event)
    used = set()
    for i, row in enumerate(rows):
        group = by_line[row["line"]]
        move = next((e for e in group if e.get("when") == "movement"), None)
        if not move or move["movement"] not in labels or move["movement"] in used:
            continue
        kind = move["movement"]
        used.add(kind)
        start = max(0, move["start_ms"]-3600, min(row["radio_start_ms"], *(e["start_ms"] for e in group))-180)
        end = min(move["end_ms"]+3000, row["radio_end_ms"]+180)
        # Someone can call after the departing actor while the steps recede.
        if kind in ("away", "leave_room") and i+1 < len(rows) and rows[i+1]["scene"] == row["scene"]:
            group = group + by_line[rows[i+1]["line"]]
        for step in group:
            if step.get("cue") == "hurry" and move["end_ms"] <= step["end_ms"] <= move["end_ms"]+6000:
                end = max(end, step["end_ms"]+120)
        minute, second = divmod(move["start_ms"]//1000, 60)
        yield (f'<article><b>{escape(row["name"])} · {labels[kind]}</b>'
               f'<p>{row["line"]}. replik · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">Hareketi dinle</button></article>')
        if len(used) == 5:
            break


def clarity_clips(rows, events, pauses):
    """Pick representative points of overlap on the master clock, with context."""
    labels = {"newsprint": "Gazete", "page_turn": "Sayfa çevirme", "paper": "Kâğıt",
              "door_soft": "Kapı vuruşu", "door_urgent": "Kapı vuruşu", "latch": "Kapı kolu",
              "lock_click": "Kilit", "footsteps": "Adımlar", "hurry": "Koşu",
              "bump": "Çarpışma", "volumes": "Düşen kitaplar", "pencil": "Kalem",
              "underline": "Altını çizme", "crowd": "Kalabalık", "carriage": "At arabası"}
    marked = sorted((e for e in events if e.get("clarity")), key=lambda e: -e["clarity"]["cut_db"])
    chosen = []
    for e in marked:
        at = e["clarity"]["at_ms"]
        # A trailing effect can cover the next speaker's first syllable.
        row = next((r for r in rows if r["radio_start_ms"] <= at <= r["radio_end_ms"]), None)
        if row is None or any(abs(at-t) < 4500 for t in chosen):
            continue
        chosen.append(at)
        start = max(0, row["radio_start_ms"]-180, at-3400)
        for pause in pauses.get(row["line"], ()):
            point = row["radio_start_ms"] + pause
            if start <= point < at-1250:
                start = point
        end = clip_end(row, start, max(4800, 2*(at-start)), pauses)
        minute, second = divmod(at//1000, 60)
        label = labels.get(e.get("cue") or e.get("after"), "Sahne sesi")
        yield (f'<article><b>{escape(row["name"])} · {label}</b>'
               f'<p>{row["line"]}. replik · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">Konuşma ve efekti dinle</button></article>')
        if len(chosen) == 4:
            break


def cinema_clips(rows, events, pauses):
    """Audition a cue with its lead-in. Prefer a layered example of each kind."""
    labels = {"anticipation": "Gerilim yükselirken", "clue_focus": "İpucunu duyarken",
              "open_question": "Cevapsız soru", "sound_bridge": "Yeni mekâna geçiş"}
    clips = {}
    for event in events:
        if event.get("when") != "cinema" or event.get("cue") not in labels:
            continue
        key = event["cue"]
        if key not in clips or len(event["layers"]) > len(clips[key]["layers"]):
            clips[key] = event
    for event in sorted(clips.values(), key=lambda e: e["focus_ms"]):
        at = event["focus_ms"]
        key = event["cue"]
        start = max(0, event["start_ms"]-800)
        end = min(rows[-1]["radio_end_ms"], event["end_ms"]+1600)
        if key == "sound_bridge":
            start = max(0, event["start_ms"]-3200)
            end = min(rows[-1]["radio_end_ms"], event["end_ms"]+3200)
        # Move excerpt edges to nearby pauses without changing the mix.
        for row in rows:
            a, b = row["radio_start_ms"], row["radio_end_ms"]
            if a <= start <= b or a <= end <= b:
                points = [a, b] + [a+t for t in pauses.get(row["line"], ())]
                if a < start < b:
                    start = max((t for t in points if t <= start), default=start)
                if a < end < b:
                    end = min((t for t in points if t >= end), default=end)
        minute, second = divmod(at//1000, 60)
        layers = " ve ".join({"ambience": "ortam", "music": "müzik"}[x] for x in event["layers"])
        yield (f'<article><b>{labels[key]}</b><p>{minute:02}:{second:02} · {layers}</p>'
               f'<button data-start="{start}" data-end="{end}">Sahneyi dinle</button></article>')


def reaction_clips(rows, events, pauses):
    """Play the end of one thought and the next actor's reply in one piece."""
    labels = {"certain": "Kesin cevap", "urgent": "Acil karşılık", "hesitant": "Tereddüt",
              "reluctant": "İsteksiz cevap", "cut_in": "Hızlı giriş"}
    seen = set()
    for event in events:
        if not event.get("cadence"):
            continue
        n, kind = event["line"], event["response"]
        if kind in seen or not 2 <= n <= len(rows):
            continue
        seen.add(kind)
        left, right = rows[n-2:n]
        at, until = event["start_ms"], event["end_ms"]
        start = max(0, left["radio_start_ms"]-90, at-4600)
        for pause in pauses.get(left["line"], ()):
            point = left["radio_start_ms"]+pause
            if start < point <= at-1450:
                start = point
        end = clip_end(right, until, 3500, pauses)
        if end <= until:
            continue
        title = PLAYS[kind].label if kind in PLAYS else labels.get(kind, LABELS.get(kind, "Karşılık"))
        minute, second = divmod(at//1000, 60)
        yield (f'<article><b>{escape(left["name"])} → {escape(right["name"])}</b>'
               f'<p>{title} · {until-at} ms ara · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">İki repliği birlikte dinle</button></article>')
        if len(seen) >= 5:
            break


def page(path, rows, report, pauses=None, *, events=()):
    """No raw voices, transcripts, acoustic fingerprints or external resources."""

    def jump(number, label, relative=None):
        row = rows[number - 1]
        at = row["radio_start_ms"]
        if relative is not None:
            at = max(at - 150, at + relative - 780)
        start = max(0, at - 80)
        end = clip_end(row, start, 5400 if relative is None else 3600, pauses or {})
        minute, second = divmod(start // 1000, 60)
        return (
            f'<button data-start="{start}" data-end="{end}">{label} '
            f"<time>{minute:02}:{second:02}</time></button>"
        )

    exchanges = "".join(conversations(rows))
    music = "".join(music_clips(rows, report.get("music_dynamics", ())))
    movements = "".join(movement_clips(rows, events))
    clarity = "".join(clarity_clips(rows, events, pauses or {}))
    reactions = "".join(reaction_clips(rows, events, pauses or {}))
    cinema = "".join(cinema_clips(rows, events, pauses or {}))
    phrasing = []
    heard = set()
    for i,row in enumerate(rows):
        kind = row.get("phrasing", {}).get("kind")
        if kind not in PHRASE_LABELS or kind in heard:
            continue
        heard.add(kind)
        start = max(0, row["radio_start_ms"]-150)
        # Let a short preceding question play with its answer.
        if (i and row.get("response") and rows[i-1]["scene"] == row["scene"]
                and rows[i-1]["mode"] == "scene" and row["radio_start_ms"]-rows[i-1]["radio_start_ms"] <= 5200):
            start = max(0, rows[i-1]["radio_start_ms"]-80)
        end = row["radio_end_ms"]
        minute, second = divmod(start//1000,60)
        phrasing.append(
            f'<article><b>{escape(row["name"])} · {PHRASE_LABELS[kind]}</b>'
            f'<p>{row["line"]}. replik</p><button data-start="{start}" data-end="{end}">'
            f'Vurguyu dinle <time>{minute:02}:{second:02}</time></button></article>'
        )
    entrances = []
    for i, row in enumerate(rows):
        if not i or not row.get("scene_entry"):
            continue
        prev = rows[i-1]
        at = prev["radio_end_ms"]
        left = [prev["radio_start_ms"]+v for v in (pauses or {}).get(prev["line"], ())]
        start = max([v for v in left if v <= at-3000] or [prev["radio_start_ms"]])
        end = row["radio_end_ms"]
        when = row["radio_start_ms"]
        minute, second = divmod(when // 1000, 60)
        entrances.append(
            f'<article><b>{escape(prev["name"])} → {escape(row["name"])}</b>'
            f'<p>{when-at} ms ara</p><button data-start="{start}" data-end="{end}">'
            f'Geçişi dinle <time>{minute:02}:{second:02}</time></button></article>'
        )
    continuity = []
    for first, last in report.get("transitions", ()):
        a, b = rows[first-1], rows[last-1]
        title = escape(a["name"]) + " · " + MODE.get(a["mode"], "Ses")
        if last == first+1 and b["radio_start_ms"]-a["radio_end_ms"] <= 2300:
            left = [a["radio_start_ms"]+v for v in (pauses or {}).get(first, ())]
            right = [b["radio_start_ms"]+v for v in (pauses or {}).get(last, ())]
            start = max([v for v in left if v <= a["radio_end_ms"]-3700] or [a["radio_start_ms"]])
            end = min([v for v in right if v >= b["radio_start_ms"]+3700] or [b["radio_end_ms"]])
            button = f'<button data-start="{start}" data-end="{end}">Geçişi dinle</button>'
        else:
            button = ('<div>' + jump(first, f"{first}. replik") + jump(last, f"{last}. replik")
                      + '</div><button class="pair">Arka arkaya dinle</button>')
        continuity.append(f'<article><b>{title}</b><p>{first}. ve {last}. replikler</p>{button}</article>')
    rests = []
    for row in rows:
        rest = row.get("rest")
        if rest:
            at = row["radio_start_ms"] + rest["start_ms"]
            start = max(row["radio_start_ms"], at-3200)
            end = min(row["radio_end_ms"], at+rest["duration_ms"]+3500)
            minute, second = divmod(at//1000, 60)
            rests.append(
                f'<article><b>{escape(row["name"])}</b> · {REST_LABELS[rest["kind"]]}'
                f'<p>{rest["duration_ms"]} ms duraklama</p>'
                f'<button data-start="{start}" data-end="{end}">Öncesi ve sonrasıyla dinle '
                f'<time>{minute:02}:{second:02}</time></button></article>'
            )
    acting = []
    for chain in performances(rows):
        name = escape(str(chain[0]["name"]))
        approximate = any(r.get("boundary") == "tahmini" for r in chain)
        items = [jump(r["line"], escape(acting_label(r["acting"]))) for r in chain]
        acting.append(
            f'<article><b>{name}</b> · {len(items)} replik'
            + ('<small>Ortak kayıttaki başlangıç yaklaşık.</small>' if approximate else '')
            + '<div>' + ''.join(items) + '</div>'
            + '<button class="pair" aria-pressed="false">Geçişi sırayla dinle</button></article>'
        )
    # Some audit messages quote the script. Only show fixed listening prompts.
    prompts = {
        "Ölçüm için": "Otomatik ölçüm için çok kısa. Repliği dinle.",
        "Replik içinde": "Repliğin içindeki uzun duraklamayı dinle.",
        "Hızlı konuşma": "Konuşma hızlı. Sözcük sonları anlaşılır mı?",
        "Konuşma düzeyi": "Ses seviyesi düşük. Replik duyuluyor mu?",
        "Tını başka": "Ses başka bir role yaklaştı. Konuşan kişiyi kontrol et.",
        "Tını veya": "Tını veya perde değişti. Oyunculuğu kontrol et.",
        "«": "Ş sesini kontrol et.",
    }
    notices = []
    for entry in report.get("listen", ()):
        number = entry["line"]
        row = rows[number - 1]
        reasons = [
            next((label for prefix, label in prompts.items() if note.startswith(prefix)),
                 "Oyuncunun sesini diğer replikleriyle karşılaştır.")
            for note in entry["notes"]
        ]
        if row.get("boundary") == "tahmini":
            reasons.append("Ortak kayıttaki başlangıç yaklaşık.")
        notices.append(
            f"<article><b>{escape(str(row['name']))}</b><p>{' '.join(dict.fromkeys(reasons))}</p><div>"
            + jump(number, f"{number}. replik")
            + "</div></article>"
        )
    clips = []
    for e in report["comparisons"]:
        a, b = e["anchor"], e["line"]
        row = rows[a - 1]
        title = escape(str(row["name"])) + " · " + MODE.get(row["mode"], "Ses")
        note = (
            "Perde ve tını değişti. İki kaydı karşılaştır."
            if e["alert"]
            else "Aynı karakteri iki ayrı kayıttan dinle."
        )
        if e["estimated"]:
            note += " Ortak kayıttaki başlangıç yaklaşık."
        corrected = [str(n) for n in (a, b) if (rows[n-1].get("correction") or {}).get("verified")]
        if corrected:
            note += " " + ". ve ".join(corrected) + ". replikte ses rengi dengelendi."
        clips.append(
            f"<article><b>{title}</b><p>{note}</p><div>"
            + jump(a, f"{a}. replik")
            + jump(b, f"{b}. replik")
            + '</div><button class="pair" aria-pressed="false">İkisini art arda dinle</button></article>'
        )
    pronunciation = []
    for hit in report["pronunciation"]:
        title = (
            "Ş sesi yeniden kontrol edildi"
            if hit["state"] == "rechecked"
            else "Ş sesini dinle"
        )
        pronunciation.append(
            f"<article><b>{title}</b><div>"
            + jump(hit["line"], f"{hit['line']}. replik", hit["start_ms"])
            + "</div></article>"
        )
    path.write_text(
        """<!doctype html><html lang="tr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KitapDuy Radyo · Dinleme kontrolü</title>
<style>
*{box-sizing:border-box}body{margin:auto;padding:20px;max-width:700px;background:#081b1c;color:#f8f4ea;font:16px/1.5 system-ui}
header,time{color:#f6c777}header{letter-spacing:.14em;font-size:.75rem;font-weight:700}
h1{font:2.1rem Georgia;margin:.6em 0}h2{font-size:1.16rem;margin:1.5em 0 .55em}p{font-size:.9rem;color:#bad2ca;margin:.3em 0 .8em}
section{position:sticky;top:0;background:#081b1c;padding:12px 0}audio{width:100%;display:block}
article{padding:16px;background:#112e30;border:1px solid #335252;border-radius:14px;margin:10px 0}
div{display:flex;flex-wrap:wrap;gap:8px;margin-top:.5em}button{cursor:pointer;background:#0a2123;border:1px solid #557570;
color:inherit;border-radius:10px;padding:12px;font:inherit;font-size:.88rem;flex:1 1 145px}button:hover,button[aria-pressed=true]{background:#225455}
time{padding-left:8px;font-variant-numeric:tabular-nums}small{display:block;color:#b4d2ca;margin-top:10px}
.pair{width:100%;margin-top:8px;color:#ffdb96;background:#1c3938}
</style><body><header>KİTAPDUY RADYO</header><h1>Dinleme kontrolü</h1>
<section><audio src="radyo.mp3" controls preload="metadata"></audio>
<small>Bir replik seçince kısa bir kesit çalar. Oynatıcıdan devam edebilirsin.</small></section>
"""
        + ("<h2>Sinematik atmosfer</h2><p>Müziğin geri çekildiği anları ve mekân değişimlerini dinle.</p>"
           + cinema if cinema else "")
        + ("<h2>Tepki zamanlaması</h2><p>Birinin son sözünden diğerinin cevabına kadar geçen arayı dinle. "
           "Konuşmanın hızına uyuyor mu?</p>" + reactions if reactions else "")
        + ("<h2>Konuşma ve efekt dengesi</h2><p>Efektin geri çekildiği anlarda kelimeler net mi? "
           "Hareketin sesini hâlâ duyabiliyor musun?</p>" + clarity if clarity else "")
        + ("<h2>Sahne hareketleri</h2><p>Sesin yönünü ve uzaklığını dinle. Adımlar oyuncuyu takip ediyor mu?</p>"
           + movements if movements else "")
        + ("<h2>Replik içinde vurgu</h2><p>Oyuncunun çağrısını, cevabını veya karar anını kendi nefesiyle dinle.</p>"
           + "".join(phrasing) if phrasing else "")
        + ("<h2>Müzik ve oyunculuk</h2>" + music if music else "")
        + ("<h2>Anlatımdan sahneye</h2><p>Yeni konuşmacıyı ayırt etmek kolay mı?</p>"
           + "".join(entrances) if entrances else "")
        + ("<h2>Ses sürekliliği</h2><p>Miks sonrası aynı oyuncunun sesinde en çok fark ölçülen "
           "iki ardışık kaydı dinle. Duygu değişirken konuşan kişi hâlâ aynı geliyor mu?</p>"
           + "".join(continuity) if continuity else "")
        + ("<h2>Duygu geçişleri</h2><p>İşaretler senaryodaki oyunculuk hedefini gösterir. "
           "Aynı karakterin sözlerini sırayla dinleyip değişimin doğal gelip gelmediğini kontrol et.</p>"
           + "".join(acting) if acting else "")
        + ("<h2>Karşılıklı konuşmalar</h2><p>İki oyuncuyu aradaki duraklamalarla birlikte dinle. "
           "Yanıtın zamanında gelip gelmediğini ve sözcük sonlarının duyulduğunu kontrol et.</p>"
           + exchanges if exchanges else "")
        + ("<h2>Dramatik duraklamalar</h2>" + "".join(rests) if rests else "")
        + (
            "<h2>Dinleme notları</h2><p>Bu işaretler otomatik ölçümlerden gelir. "
            "Bir ton değişimi veya duraklama sahnenin gereği olabilir.</p>"
            + "".join(notices) if notices else ""
        )
        + """<h2>Türkçe söyleyiş</h2><p>Bu tarama, tek konuşmacının net ayrıldığı kayıtlarda ş sesinin s gibi duyulabileceği yerleri arar.
Diğer harfleri değerlendirmez. Dinleyerek doğrula.</p>"""
        + ("".join(pronunciation) or "<p>Şüpheli bir kesit işaretlenmedi.</p>")
        + "<h2>Oyuncu karşılaştırması</h2>"
        + ("".join(clips) or "<p>Karşılaştırma için ikinci kayıt yok.</p>")
        + """<script>
const audio=document.querySelector('audio'),buttons=document.querySelectorAll('button');
let timer=null, active=null, version=0;
function reset(){
 clearInterval(timer);active=null;version++;
 buttons.forEach(b=>b.setAttribute('aria-pressed','false'));
}
buttons.forEach(button=>button.onclick=()=>{
 const stop=button===active&&!audio.paused;
 reset();
 if(stop){audio.pause();return}
 active=button;
 const clips=button.dataset.start?[button]:Array.from(button.parentElement.querySelectorAll('[data-start]'));
 const run=version;
 function play(i){
  const clip=clips[i];
  button.setAttribute('aria-pressed','true');
  clip.setAttribute('aria-pressed','true');
  audio.currentTime=Number(clip.dataset.start)/1000;
  audio.play().catch(()=>{if(run===version)reset()});
  timer=setInterval(()=>{
   if(run!==version||audio.seeking||audio.currentTime<Number(clip.dataset.end)/1000)return;
   clearInterval(timer);
   clip.setAttribute('aria-pressed','false');
   if(i+1<clips.length)play(i+1);
   else{reset();audio.pause()}
  },25);
 }
 play(0);
});
audio.onpause=audio.onended=reset;
</script></body></html>""",
        encoding="utf8",
    )
