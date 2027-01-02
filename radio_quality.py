"""Short listening comparisons for the studio and the approved preview."""

from collections import defaultdict
from html import escape
from itertools import pairwise

from radio_listen import distance
from radio_voice import drift
from radio_timbre import expressive
from radio_emotion import label as acting_label
from radio_impulse import LABELS as IMPULSES
from radio_reaction import ADAPTIVE, PLAYS
from radio_turns import LABELS
import radio_interplay
import radio_habits
import radio_focus
import radio_line_arc
import radio_face
import radio_sentence
import radio_smile
import radio_reply_detail
import radio_ensemble
import radio_breath_plan
import radio_rethink
import radio_outburst
from radio_trust import EVENTS as TRUST_EVENTS
import radio_privacy
import radio_disclosure
import radio_confessor
from radio_knowledge import READINGS
import radio_subtext
import radio_perception
import radio_subtext_pairs
import radio_misread
import radio_genre
import radio_physical
import radio_distance
import radio_listener
import radio_hurt
import radio_affection
import radio_completion
import radio_rejoin
import radio_silent
import radio_pacing
import radio_review
import radio_soundscape
import radio_startle
import radio_reassure
from radio_pause import LABELS as REST_LABELS
from radio_phrasing import LABELS as PHRASE_LABELS
from radio_props import LABELS as PROP_LABELS, ACTIONS as PROP_ACTIONS
from radio_prop_space import NAMES as PROP_PLACES, SURFACES as PROP_MATERIALS
from radio_prop_dynamics import WEIGHTS as PROP_WEIGHTS, FORCES as PROP_FORCES
from radio_profiles import LISTENER_BEATS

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


def acting_context(chain):
    """Let the listener hear what prompted the response, on the final MP3 clock."""
    def span(pair):
        left, right = pair
        return right["radio_end_ms"] - left["radio_start_ms"]

    # For long discussions feature a short exchange around an actual change.
    pair = chain[0], chain[-1]
    if span(pair) > 45000:
        pairs = [(a,b) for a,b in zip(chain,chain[1:]) if span((a,b)) <= 45000]
        if not pairs:
            return ""
        pair = max(pairs, key=lambda p: (
            p[1]["acting"].get("source") in ("warning","comfort","previous_scene"),
            p[1]["acting"]["stage"] in ("rise","peak","release"), -span(p)))
    a, b = pair
    start, end = a["radio_start_ms"], b["radio_end_ms"]
    return (f'<button class="pair" data-start="{start}" data-end="{end}">'
            f'Sahne içinde dinle <time>{start//60000:02}:{start//1000%60:02} · '
            f'{round((end-start)/1000)} sn</time></button>')


def pace_clips(rows):
    """One continuous clip per conversation. Report the new pass separately from earlier timing."""
    runs = {}
    for row in rows:
        info = row.get("pace_turn")
        if info and info["kind"] in radio_pacing.LABELS:
            runs.setdefault(info["from_line"], []).append(row)
    for start, marked in runs.items():
        last = marked[-1]
        if not 1 <= start < last["line"] <= len(rows) or rows[start-1]["scene"] != last["scene"]:
            continue
        names = dict.fromkeys(escape(r["name"]) for r in rows[start-1:last["line"]])
        notes = []
        for row in marked:
            info = row["pace_turn"]
            title = radio_pacing.LABELS[info["kind"]]
            if info.get("grave"):
                title = "Ağır itirafın ardından"
                if info.get("played") and info.get("reaction") in radio_disclosure.REACTIONS:
                    title += " · " + radio_disclosure.REACTIONS[info["reaction"]][0]
            if info["status"] == "changed":
                detail = f'{info["ordinary_ms"]} ms → {info["final_ms"]} ms'
            elif info["status"] == "kept":
                detail = f'{info["final_ms"]} ms korundu'
            elif info["status"] == "uncertain":
                detail = "Güvenli bir aralık doğrulanamadı"
            else:
                detail = "Mevcut sahne zamanlaması korundu"
            if info.get("music_dip_db"):
                detail += " · Fon müziği geri çekildi"
            notes.append(f'<li>{row["line"]}. replik · {title} · {detail}</li>')
        a, b = rows[start-1]["radio_start_ms"], last["radio_end_ms"]
        yield (f'<article><b>{" ve ".join(names)}</b><ul>{"".join(notes)}</ul>'
               f'<button data-start="{a}" data-end="{b}">Konuşmayı baştan dinle</button></article>')


def returns(rows):
    """Include the lead-in and the short answer before the first speaker picks up again."""
    for i, row in enumerate(rows):
        resume = row.get("resumption") or {}
        if i >= 2 and resume.get("role") == "return" and resume.get("kind") in radio_rejoin.RESUMPTIONS:
            first, partner = rows[i-2:i]
            names = " → ".join(escape(r["name"]) for r in (first, partner, row))
            title = radio_rejoin.RESUMPTIONS[resume["kind"]][0]
            details = []
            handoff = partner.get("resumption") or {}
            shared = resume["kind"] == radio_rejoin.SHARED
            if shared and handoff.get("breath_ms"):
                details.append("Söze hazırlanırken kısa soluk")
            labels = ("Sözü devralma", "Dinledikten sonra yanıt") if shared else ("Araya giriş", "Dönüş")
            for label, info in zip(labels, (handoff, resume), strict=True):
                if info.get("status") == "adjusted":
                    details.append(f'{label} {info["recorded_ms"]} ms → {info["final_ms"]} ms')
                elif info.get("status") == "kept":
                    details.append(f'{label} {info["recorded_ms"]} ms')
                else:
                    details.append(f"{label} için kayıttaki ara korundu")
            yield (f'<article><b>{names}</b><p>{title} · {" · ".join(details)}</p>'
                   f'<button data-start="{first["radio_start_ms"]}" data-end="{row["radio_end_ms"]}">'
                   'Üç repliği birlikte dinle</button></article>')
            continue
        timing = row.get("turn_return")
        if i < 2 or not timing or timing["kind"] not in radio_rejoin.RETURNS:
            continue
        first, partner = rows[i-2:i]
        a, b = first["radio_start_ms"], row["radio_end_ms"]
        duration = timing["final_ms"]
        earlier = timing["previous_ms"]
        names = " → ".join(escape(r["name"]) for r in (first, partner, row))
        detail = f"İlk ara {earlier} ms. " if earlier is not None else ""
        if duration == timing["recorded_ms"]:
            detail += f"Yanıttan sonraki {duration} ms ara korundu."
        else:
            detail += f'Yanıttan sonraki ara {timing["recorded_ms"]} ms → {duration} ms.'
        title = radio_rejoin.RETURNS[timing["kind"]].label
        yield (f'<article><b>{names}</b><p>{title} · {detail}</p>'
               f'<button data-start="{a}" data-end="{b}">Üç repliği birlikte dinle</button></article>')


def conversations(rows):
    """Listen through both sides of the exchange, including the actual intervening silence."""
    spans = []
    for i in range(1, len(rows)):
        prev, row = rows[i-1], rows[i]
        if (prev.get("mode") != "scene" or row.get("mode") != "scene"
                or prev.get("scene") != row.get("scene") or prev["name"] == row["name"]):
            continue
        if (row.get("quick_entry") or {}).get("kind") in radio_interplay.ENTRY_KINDS:
            label = radio_interplay.quick_label(row["quick_entry"])
        elif row["radio_start_ms"] < prev["radio_end_ms"]:
            label = "Söz kesme"
        elif row.get("entrance") in radio_interplay.LABELS:
            label = radio_interplay.LABELS[row["entrance"]]
        elif (row.get("completion") or {}).get("tone") in radio_completion.READINGS:
            detail = row["completion"]
            label = "Cümleyi tamamlama · " + radio_completion.READINGS[detail["tone"]].label
            if detail.get("status") == "adjusted":
                label += f' · {detail["recorded_ms"]} ms → {detail["final_ms"]} ms'
            else:
                label += " · Kayıttaki ara korundu"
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
    from radio_story_music import NAMES

    titles = {"admission": "Sorudan itirafa", "suspicion": "Şüphenin artışı",
              "after_admission": "İtirafın ardından müziğin geri çekilmesi",
              "hesitation": "Cevaptan önceki tereddüt", "distance": "Uzaklaşan ses"}
    latest = rows[-1]["radio_end_ms"] if rows else 0
    used = set()
    for event in changes:
        key = event["cue"]
        if key == "story_motif":
            kind = event["variation"]
            if kind in used or kind not in NAMES:
                continue
            used.add(kind)
            at, stop = event["start_ms"], event["end_ms"]
            name = f' · {escape(event["actor"])}' if event.get("actor") else ""
            label = NAMES[kind]
            if kind == "opening":
                label += " · " + NAMES[event["colour"]]
            yield (f'<article><b>{label}{name}</b><p>{event["line"]}. replik · '
                   f'{at//60000:02}:{at//1000%60:02}</p>'
                   f'<button data-start="{max(0,at-700)}" data-end="{stop+800}">Temayı dinle</button></article>')
            continue
        if key not in titles or key in used:
            continue
        used.add(key)
        start = max(0, event["start_ms"]-1000)
        end = min(latest, event["end_ms"]+1800)
        minute, second = divmod((event.get("quiet_ms") or event["start_ms"])//1000,60)
        focus = "Müziğin sustuğu an" if key == "admission" else "Müzik geçişi"
        yield (f'<article><b>{titles[key]}</b><p>{focus} · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">Sahneyi dinle</button></article>')


def _timing(e):
    shift = e.get("shift_ms")
    adjustment = ""
    if isinstance(shift, int) and shift:
        way = "öne" if shift < 0 else "geriye"
        adjustment = f"<small>Konuşma boşluğu için {abs(shift)} ms {way} alındı.</small>"
    source = {"word": "Döküm zamanı", "speech": "Konuşma ritminden tahmin"}.get(e.get("timing"))
    if not source:
        return adjustment
    moved = ""
    if "retimed_from_ms" in e:
        seconds = (e["retimed_from_ms"] - e["start_ms"]) / 1000
        moved = f" · {seconds:.2f} sn öne alındı".replace(".", ",")
    return f'<small>{source} · {int(e["word_index"])}. kelime{moved}</small>' + adjustment


def timed_clips(events):
    labels = {"drawer": "Çekmece", "drawer_wood": "Çekmece", "drawer_open": "Çekmece açılışı",
              "drawer_shut": "Çekmece kapanışı", "open": "Kapı açılışı", "shut": "Kapı kapanışı",
              "door_open": "Kapı açılışı", "door_creak_open": "Kapı gıcırtısı", "door_close": "Kapı kapanışı",
              "door_soft": "Kapı vuruşu", "knock": "Kapı vuruşu", "bump": "Çarpışma",
              "volumes": "Düşen kitaplar", "keyring": "Anahtar", "pencil": "Kalem",
              "keys": "Anahtar", "keys_jingle": "Anahtar", "light_switch": "Işık düğmesi",
              "glass_set": "Bardak", "glass": "Bardak", "handle_rattle": "Kapı kolu",
              "paper": "Gazete veya sayfa", "page_single": "Sayfa", "pages": "Sayfalar", "pages_rapid": "Sayfalar"}
    seen = set()
    for e in sorted(events, key=lambda e: "retimed_from_ms" not in e):
        cue = e.get("cue")
        if e.get("prop") or e.get("gesture") or not cue or cue in seen or not _timing(e):
            continue
        seen.add(cue)
        start = max(0, min(e["start_ms"],e.get("word_start_ms",e["start_ms"]))-1450)
        end = max(e["end_ms"],e.get("word_end_ms",e["end_ms"]))+900
        yield (f'<article><b>{labels.get(cue,"Sahne sesi")} · {int(e["line"])}. replik</b>'
               f'{_timing(e)}<button data-start="{start}" data-end="{end}">Sözü ve efekti dinle</button></article>')
        if len(seen) == 5:
            break


def performance_clips(events):
    seen = set()
    for event in events:
        kind = event.get("listener_beat")
        label = LISTENER_BEATS.get(kind)
        if event.get("when") == "silent_action":
            label = radio_silent.LABELS.get(event.get("silent_action"))
        if event.get("placement") == "shared_start":
            label = "Birlikte söze hazırlanma"
        if event.get("cue") == "role_motif":
            label = "Karakterin müzik motifi"
        key = (label, event.get("actor"))
        if not label or key in seen:
            continue
        seen.add(key)
        begin, end = max(0, event["start_ms"]-1400), event["end_ms"]+1500
        yield (f'<article><b>{escape(event["actor"])} · {label}</b>'
               f'<button data-start="{begin}" data-end="{end}">Sahneyi dinle</button></article>')
        if len(seen) >= 6:
            break


def sequence_clips(events):
    """Review the actual performed gestures together, without filling missing steps."""
    tracks = {}
    for e in sorted(events, key=lambda event: event.get("start_ms", 0)):
        item = e.get("prop")
        if item not in PROP_LABELS or e.get("action") not in PROP_ACTIONS or not e.get("sequence"):
            continue
        key = item, e["sequence"]
        runs = tracks.setdefault(key, [])
        if (not runs or e["start_ms"]-runs[-1][-1]["end_ms"] > 6000
                or e["end_ms"]-runs[-1][0]["start_ms"] > 18000):
            runs.append([])
        runs[-1].append(e)
    shown = set()
    for (item, _), runs in tracks.items():
        if item in shown:
            continue
        best = max(runs, key=lambda run: len({e["action"] for e in run}))
        if len({e["action"] for e in best}) < 2:
            continue
        shown.add(item)
        actions = " → ".join(PROP_ACTIONS[e["action"]] for e in best)
        start, end = max(0, best[0]["start_ms"]-420), best[-1]["end_ms"]+550
        yield (f'<article><b>{PROP_LABELS[item]} · {escape(best[0]["actor"])}</b>'
               f'<p>{actions}</p><button data-start="{start}" data-end="{end}">'
               'Hareketleri birlikte dinle</button></article>')


def prop_clips(events):
    """Give priority to distinct gestures, including the receiver of a handoff."""
    shown = set()
    for e in sorted(events, key=lambda e: e.get("start_ms", 0)):
        item, action = e.get("prop"), e.get("action")
        kind = (item, action, e.get("material"), e.get("place"), e.get("weight"), e.get("force"))
        if item not in PROP_LABELS or action not in PROP_ACTIONS or kind in shown:
            continue
        shown.add(kind)
        actor = escape(e["actor"])
        if e.get("recipient"):
            actor += " → " + escape(e["recipient"])
        if e.get("place") in PROP_PLACES:
            actor += " · " + PROP_PLACES[e["place"]]
        if e.get("material") in PROP_MATERIALS:
            actor += " · " + PROP_MATERIALS[e["material"]]
        if e.get("weight") in PROP_WEIGHTS:
            actor += " · " + PROP_WEIGHTS[e["weight"]]
        if e.get("force") in PROP_FORCES:
            actor += " · " + PROP_FORCES[e["force"]]
        if e.get("settling") == "bounce":
            actor += f' · {len(e["contact_offsets_ms"])} sekme'
        elif e.get("settling") == "wobble":
            actor += " · Dönerek durma"
        start, end = max(0, e["start_ms"]-1400), e["end_ms"]+1100
        minute, second = divmod(e["start_ms"]//1000, 60)
        yield (f'<article><b>{PROP_LABELS[item]} · {PROP_ACTIONS[action]}</b>'
               f'<p>{actor} · {minute:02}:{second:02}</p>{_timing(e)}'
               f'<button data-start="{start}" data-end="{end}">Hareketi dinle</button></article>')
        if len(shown) == 6:
            break


def stage_clips(rows, notes):
    """Link continuity decisions to the final MP3, including the preceding cue."""
    labels = {
        "already_open": "Kapı açık olduğu için ikinci açılma sesi çıkarıldı.",
        "already_closed": "Kapı kapalı olduğu için ikinci kapanma sesi çıkarıldı.",
        "still_outside": "İçeri dönüş belirtilmediği için ses dışarıda kaldı.",
        "already_inside": "Oyuncu zaten içerideydi. İkinci giriş hareketi uygulanmadı.",
        "narrated_exit": "Anlatıcının belirttiği çıkıştan sonra oyuncu dışarıda.",
        "narrated_entry": "Anlatıcının belirttiği dönüşten sonra oyuncu içeride.",
    }
    by_number = {r["line"]: r for r in rows}

    def listen(row, text):
        start = max(0, row["radio_start_ms"] - 1450)
        end = row["radio_end_ms"] + 1350
        return f'<button data-start="{start}" data-end="{end}">{text}</button>'

    for item in sorted(notes, key=lambda n: n["kind"].startswith("narrated"))[:6]:
        row = by_number[item["line"]]
        actor = escape(item["actor"]) if "actor" in item else "Kapı"
        prev = by_number.get(item.get("previous"))
        buttons = listen(prev, "Önceki sesi dinle") if prev and prev is not row else ""
        buttons += listen(row, "Bu anı dinle")
        if item["kind"].startswith("narrated"):
            following = next((r for r in rows if r["line"] > row["line"] and r["scene"] == row["scene"]
                              and r["mode"] == "scene" and r["name"] == item["actor"]), None)
            if following:
                buttons += listen(following, "Sonraki repliği dinle")
        yield (f'<article><b>{actor} · {row["scene"]}. sahne · {row["line"]}. replik</b>'
               f'<p>{labels[item["kind"]]}</p><div>{buttons}</div></article>')


def room_clips(rows):
    """Audition distinct voices and rooms, including the short rest after a phrase."""
    seen = set()
    rooms = {"wood_room": "Oda", "stone_corridor": "Koridor", "small_cabin": "Kabin",
             "hearing_room": "Duruşma salonu"}
    for row in rows:
        info = row.get("room_return")
        if not info or not info["limited"]:
            continue
        pos = row.get("room_position") or {}
        label = pos.get("place") or {"next_room": "Yan oda", "behind_door": "Kapı arkası"}.get(
            pos.get("position"), rooms.get(row.get("space"), "İç mekân"))
        key = row["name"], label
        if key in seen:
            continue
        seen.add(key)
        start, end = max(0, row["radio_start_ms"]-220), row["radio_end_ms"]+450
        yield (f'<article><b>{escape(row["name"])} · {escape(label)}</b>'
               f'<p>{row["scene"]}. sahne · {row["line"]}. replik</p>'
               f'<button data-start="{start}" data-end="{end}">Odayı dinle</button></article>')
        if len(seen) >= 4:
            break


def movement_clips(rows, events):
    """Audition a few distinct actions on the final MP3 clock, including nearby foley."""
    labels = {"near": "Yakından konuşuyor", "far": "Uzaktan sesleniyor",
              "face_door": "Kapıya sesleniyor", "turn": "Başını çeviriyor",
              "to_door": "Kapının yanında", "approach": "Yaklaşıyor", "away": "Uzaklaşıyor",
              "to_window": "Pencereye yürüyor", "turn_away": "Yönünü değiştiriyor",
              "bend": "Aşağı eğiliyor",
              "enter_room": "İçeri giriyor", "leave_room": "Odadan çıkıyor",
              "left": "Sola ilerliyor", "right": "Sağa ilerliyor",
              "behind_door": "Kapının arkasında", "next_room": "Yan odada",
              "lean_in": "Öne eğilip doğruluyor", "pass_by": "Önünden geçiyor"}
    rooms = {"stone_corridor": "Taş koridor", "wood_room": "Ahşap oda", "small_cabin": "Dar kabin"}
    by_line = defaultdict(list)
    for event in events:
        if event.get("when") == "movement" or event.get("cue") in ("hurry", "door_soft", "door_urgent", "latch"):
            by_line[event["line"]].append(event)
    used = set()
    for i, row in enumerate(rows):
        group = by_line[row["line"]]
        move = next((e for e in group if e.get("when") == "movement"), None)
        if not move or (move["movement"] not in labels and not move.get("head_from")):
            continue
        kind = move["movement"]
        facing = move.get("facing")
        adjacent = move.get("adjoining_space")
        sample = (kind, facing["toward"] if facing and facing.get("object") else bool(facing),
                  adjacent, "rest" in move, "head_from" in move)
        if sample in used:
            continue
        used.add(sample)
        start = max(0, move["start_ms"]-3600, min(row["radio_start_ms"], *(e["start_ms"] for e in group))-180)
        end = min(move["end_ms"]+3000, row["radio_end_ms"]+180)
        # Someone can call after the departing actor while the steps recede.
        if kind in ("away", "leave_room") and i+1 < len(rows) and rows[i+1]["scene"] == row["scene"]:
            group = group + by_line[rows[i+1]["line"]]
        for step in group:
            if step.get("cue") == "hurry" and move["end_ms"] <= step["end_ms"] <= move["end_ms"]+6000:
                end = max(end, step["end_ms"]+120)
        minute, second = divmod(move["start_ms"]//1000, 60)
        toward = f' · Hedef kişi {escape(move["toward"])}' if move.get("toward") else ""
        if adjacent in rooms:
            toward += f' · Bitişik mekân · {rooms[adjacent]}'
        if steps := move.get("footfalls_ms"):
            toward += f' · Sesle eşleşen {len(steps)} adım'
        if rest := move.get("rest"):
            toward += f' · Yolda {rest["end_ms"]-rest["start_ms"]} ms duruyor'
        if held := move.get("head_from"):
            toward += f' · {held["line"]}. replikten süren dönüş · {escape(held["toward"])}'
            start = next((max(0, prev["radio_end_ms"]-1700) for prev in rows[max(0, i-2):i]
                          if prev["line"] == held["line"]), start)
        if facing:
            end = max(end, min(row["radio_end_ms"]+180, facing.get("return_end_ms", facing["end_ms"])+1400))
            turn_minute, turn_second = divmod(facing["start_ms"]//1000, 60)
            toward += f' · {turn_minute:02}:{turn_second:02} baş dönüşü · {escape(facing["toward"])}'
        label = labels.get(kind, "Yerini koruyor")
        yield (f'<article><b>{escape(row["name"])} · {label}{toward}</b>'
               f'<p>{row["line"]}. replik · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">Hareketi dinle</button></article>')
        if len(used) == 8:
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
              "open_question": "Cevapsız soru", "sound_bridge": "Yeni mekâna geçiş",
              "reaction_space": "Cevaba yer açan sessizlik"}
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
        if key == "reaction_space":
            start = max(0, event["start_ms"]-2800)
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
        if kind in seen or not 2 <= n <= len(rows) or rows[n-1].get("impulse"):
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


def tension_clips(rows):
    """Hear the inciting line and both voices together, on the final MP3 clock."""
    groups = defaultdict(list)
    for row in rows:
        beat = row.get("acting") or {}
        if beat.get("source") == "exchange":
            groups[beat["origin"]].append(row)
    for number, turns in list(groups.items())[:4]:
        first, second = rows[number-1:number+1]
        start, end = first["radio_start_ms"], turns[-1]["radio_end_ms"]
        changes = [r for r in turns if r["acting"]["phase"] in ("apology", "accepted")]
        if end-start > 45000:
            # Prefer a complete exchange around the apology over a mid-word cut.
            focus = (changes or turns)[0]["line"]
            start = rows[max(number-1, focus-3)]["radio_start_ms"]
            end = rows[min(turns[-1]["line"], focus+2)-1]["radio_end_ms"]
        stages = " · ".join(dict.fromkeys(
            (t["name"] + " — " if t["acting"].get("influence") or t["acting"].get("smalltalk") else "")
            + acting_label(t["acting"])
            for t in turns))
        yield (f'<article><b>{escape(first["name"])} ve {escape(second["name"])}</b>'
               f'<p>{escape(stages)}</p><button data-start="{max(0,start-80)}" data-end="{end}">'
               f'Konuşmayı dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')


def subtext_clips(rows, pauses):
    """Keep a short lead-in to hear the contrast with the line being answered."""
    seen = set()
    for i, row in sorted(enumerate(rows), key=lambda item: (not item[1].get("subtext_from"),
                                                           not item[1].get("hesitation"))):
        kind = row.get("subtext")
        manner = row.get("subtext_manner")
        distinct = kind == "deception" or radio_subtext.mixed(kind, manner)
        key = row["name"], kind, manner if distinct else None
        if kind not in radio_subtext.READINGS or key in seen:
            continue
        seen.add(key)
        start = row["radio_start_ms"]
        if i and rows[i-1]["scene"] == row["scene"] and start - rows[i-1]["radio_start_ms"] <= 8500:
            start = rows[i-1]["radio_start_ms"]
        if i >= 2 and row.get("subtext_from") == i-1:
            # Include the remark and the injured actor's first response when
            # both are still close enough to hear this as one exchange.
            for prior in reversed(rows[max(0, i-3):i-1]):
                if prior["scene"] != row["scene"] or row["radio_start_ms"] - prior["radio_start_ms"] > 8500:
                    break
                start = prior["radio_start_ms"]
        reading = radio_subtext.performance(kind, manner)
        cue = radio_subtext.inner_cue(kind, manner) if row.get("hesitation_after") else reading.cue
        focus = row["radio_start_ms"]
        if pause := row.get("hesitation"):
            at = focus + pause["start_ms"]
            if at-start > 8500:
                start = max(focus, at-2800)
            focus = at + pause["duration_ms"]
            cue += (f' Durak {pause["added_ms"]} ms uzatıldı. '
                    f'Toplam süre {pause["duration_ms"]} ms.')
        end = clip_end(row, focus, 5500 if pause else 8500, pauses)
        yield (f'<article><b>{escape(row["name"])} · {reading.label}</b><p>{cue}</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">'
               f'Dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')
        if len(seen) >= 6:
            return


def startle_clips(rows, pauses):
    for i, row in enumerate(rows):
        beat = row.get("reaction") or {}
        kind, cue = beat.get("kind"), beat.get("cue")
        at, resume = beat.get("sound_ms"), beat.get("resume_ms")
        if (kind not in radio_startle.LABELS or cue not in radio_startle.SOURCES
                or not isinstance(at, int) or not isinstance(resume, int)):
            continue
        end = clip_end(row, resume, 4500, pauses)
        partner = rows[i+1] if i+1 < len(rows) else {}
        reply = partner.get("sound_reply") or {}
        detail = radio_startle.label(beat)
        if beat.get("side") in radio_startle.SIDES and resume > at:
            detail += f" · Sesten {resume-at} ms sonra devam"
        if reply.get("source_line") == row["line"] and reply.get("manner") in radio_startle.REPLIES:
            end = clip_end(partner, partner["radio_start_ms"], 3800, pauses)
            detail += f' → {escape(partner["name"])} · {radio_startle.reply_label(reply)}'
            for j, response in enumerate(rows[i+1:i+3], i+1):
                support = response.get("sound_support") or {}
                if support.get("source_line") == row["line"] and support.get("tone") in radio_reassure.LABELS:
                    end = clip_end(response, response["radio_start_ms"], 4500, pauses)
                    if response is not partner:
                        detail += f' → {escape(response["name"])}'
                    detail += f' · {radio_reassure.LABELS[support["tone"]]}'
                    answer = rows[j+1] if j+1 < len(rows) else {}
                    after = answer.get("sound_settle") or {}
                    if (after.get("source_line") == row["line"] and after.get("from_line") == response["line"]
                            and after.get("state") in radio_reassure.AFTER_LABELS):
                        end = clip_end(answer, answer["radio_start_ms"], 4500, pauses)
                        detail += f' → {escape(answer["name"])} · {radio_reassure.AFTER_LABELS[after["state"]]}'
                    break
        compare = ""
        back = beat.get("repeat", {}).get("back")
        if type(back) is int and 0 < back <= i:
            prior = rows[i-back]
            earlier = prior.get("reaction") or {}
            stamp = earlier.get("sound_ms")
            if (prior.get("scene") == row.get("scene") and prior["name"] == row["name"]
                    and earlier.get("cue") == cue and type(stamp) is int and 0 < at-stamp <= 15000):
                compare = (f'<button data-start="{max(0, stamp-1200)}" data-end="{end}">'
                           'Önceki sesle dinle</button>')
        yield (f'<article><b>{escape(row["name"])} · {radio_startle.SOURCES[cue]}</b>'
               f'<div><button data-start="{max(0, at-1800)}" data-end="{end}">'
               f'{detail} <time>{at//60000:02}:{at//1000%60:02}</time>'
               f'</button>{compare}</div></article>')


def gesture_clips(events):
    from radio_profiles import BODY_ACTIONS
    labels = {"sit": "Oturma", "rise": "Oturduğu yerden doğrulma", "adjust": "Giysi hareketi",
              "rustle": "Yürürken giysi hışırtısı", "open": "Kapıyı açma", "shut": "Kapıyı kapatma",
              **BODY_ACTIONS}
    replies = {e["resumes_from"]: e for e in events if e.get("resumes_from") and e.get("body_action")}
    seen = set()
    for event in sorted(events, key=lambda e: e.get("start_ms", 0)):
        kind = event.get("gesture")
        reply = replies.get(event.get("line"))
        example = (kind, bool(reply))
        if kind not in labels or example in seen:
            continue
        seen.add(example)
        minute, second = divmod(event["start_ms"]//1000, 60)
        actor = " · " + escape(event["actor"]) if event.get("actor") else ""
        start, end = max(0, event["start_ms"]-1900), event["end_ms"]+1700
        turns = str(event["line"])
        if reply:
            turns += f' → {reply["line"]}'
            end = reply["end_ms"]+1000
        yield (f'<article><b>{labels[kind]}{actor}</b>'
               f'<p>{turns}. replik · {minute:02}:{second:02}</p>{_timing(event)}'
               f'<button data-start="{start}" data-end="{end}">Hareketi dinle</button></article>')


def window_clips(events):
    labels = {"open": "Pencere açılıyor", "ajar": "Pencere aralanıyor", "close": "Pencere kapanıyor",
              "near": "Pencereye yaklaşırken", "away": "Pencereden uzaklaşırken",
              "reset": "Dış ses eski düzeyine dönüyor"}
    sounds = {"rain": "Yağmur", "street": "Sokak", "rain_street": "Yağmur ve sokak"}
    seen = set()
    for event in events:
        if event.get("when") not in ("window", "window_distance"):
            continue
        kind = event["state"], event["outside"]
        if kind in seen:
            continue
        seen.add(kind)
        minute, second = divmod(event["start_ms"]//1000, 60)
        start, end = max(0, event["start_ms"]-2200), event["end_ms"]+2800
        yield (f'<article><b>{labels[kind[0]]} · {sounds[kind[1]]}</b>'
               f'<p>{event["line"]}. replik · {minute:02}:{second:02}</p>'
               f'<button data-start="{start}" data-end="{end}">Dış sesi dinle</button></article>')


def ambient_clips(rows, pauses):
    """Pair an actor with their own ordinary voice, if one is available."""
    seen = set()
    for row in rows:
        kind = row.get("ambient_voice")
        if kind not in radio_soundscape.LABELS or kind in seen:
            continue
        seen.add(kind)
        same = (r for r in rows if r["name"] == row["name"] and r.get("mode") == "scene"
                and not r.get("ambient_state") and not r.get("projection") and not r.get("physical_beat")
                and not r.get("_overlap") and not r.get("_intentional") and r.get("space") != "telephone")
        other = min(same, key=lambda r: abs(r["line"]-row["line"]), default=None)
        buttons = []
        for item, label in ((other, "Olağan konuşma"), (row, radio_soundscape.LABELS[kind])):
            if item is None:
                continue
            start = item["radio_start_ms"]
            end = clip_end(item, start, 8000, pauses)
            buttons.append(f'<button data-start="{max(0, start-350)}" data-end="{end}">'
                           f'{label} <time>{start//60000:02}:{start//1000%60:02}</time></button>')
        pair = '<button class="pair">İkisini sırayla dinle</button>' if other else ""
        yield (f'<article><b>{escape(row["name"])} · {radio_soundscape.LABELS[kind]}</b>'
               f'<div>{"".join(buttons)}</div>{pair}</article>')


def distance_clips(rows, pauses):
    """Audition a voice from the listener's position, then the reply or arrival."""
    seen = set()
    for i, row in enumerate(rows):
        reach = row.get("projection") or {}
        kind = reach.get("kind")
        if kind not in radio_distance.LABELS or kind in seen:
            continue
        seen.add(kind)
        partner = reach.get("listener")
        title = escape(row["name"]) + (" → " + escape(partner) if partner else "")
        buttons = []
        for other in rows[i:i+4]:
            if other["scene"] != row["scene"] or other["mode"] != "scene":
                break
            if other is not row and other["name"] not in (partner, row["name"]):
                continue
            start = other["radio_start_ms"]
            end = clip_end(other, start, 9000, pauses)
            buttons.append(f'<button data-start="{max(0,start-100)}" data-end="{end}">'
                           f'{escape(other["name"])} <time>{start//60000:02}:{start//1000%60:02}</time></button>')
            if len(buttons) == 2:
                break
        pair = '<button class="pair">İkisini sırayla dinle</button>' if len(buttons) > 1 else ""
        yield (f'<article><b>{title} · {radio_distance.LABELS[kind]}</b>'
               f'<div>{"".join(buttons)}</div>{pair}</article>')


def physical_clips(rows, pauses):
    """Compare the onset and the same actor's recovery without playing an entire scene."""
    replies = {}
    for other in rows:
        mark = other.get("physical_beat") or {}
        if mark.get("stage") in ("sustain", "recovery"):
            key = other["scene"], other["name"], mark["kind"], mark.get("source")
            replies.setdefault(key, []).append(other)
    seen = set()
    for row in rows:
        beat = row.get("physical_beat")
        if not beat or beat["stage"] != "onset":
            continue
        key = (row["name"], beat["kind"], beat.get("shape") if radio_physical.effort_reading(beat) else None,
               radio_physical.feeling_label(beat))
        if key in seen:
            continue
        seen.add(key)
        buttons = []
        key = row["scene"], row["name"], beat["kind"], row["line"]
        for other in [row, *replies.get(key, ())]:
            mark = other["physical_beat"]
            start = other["radio_start_ms"]
            end = clip_end(other, start, 8500, pauses)
            title = ("İlk replik" if other is row else radio_physical.phase_label(mark))
            title += radio_physical.feeling_label(mark)
            buttons.append(f'<button data-start="{max(0,start-180)}" data-end="{end}">'
                           f'{title} <time>{start//60000:02}:{start//1000%60:02}</time></button>')
        play = "İkisini sırayla dinle" if len(buttons) == 2 else "Tüm aşamaları sırayla dinle"
        pair = (f'<button class="pair" aria-pressed="false">{play}</button>'
                if len(buttons) > 1 else "")
        reading = radio_physical.performance(beat)
        movement = row.get("movement_voice")
        note = (f' Miks, ilk söz grubundan sonraki {movement["rest_ms"]} ms aralığı korudu.'
                if movement else "")
        hint = ("Nefes açılırken duygunun nasıl değiştiğini ve son hecelerin netliğini dinle."
                if radio_physical.feeling_label(beat) else reading.onset)
        yield (f'<article><b>{escape(row["name"])} · {radio_physical.label(beat)}</b>'
               f'<p>{hint}{note}</p><div>{"".join(buttons)}</div>{pair}</article>')
        if len(seen) >= 12:
            return


def genre_clips(rows, pauses):
    """Play the tail of the last turn and the first reply across a scene boundary."""
    seen = set()
    for i, row in enumerate(rows):
        tone = row.get("scene_tone")
        if tone not in radio_genre.DIRECTIONS or row["scene"] in seen:
            continue
        seen.add(row["scene"])
        start = row["radio_start_ms"]
        if i and start - rows[i-1]["radio_start_ms"] <= 7000:
            start = rows[i-1]["radio_start_ms"]
        last = row
        if i+1 < len(rows) and rows[i+1]["scene"] == row["scene"] and row["radio_end_ms"] - start < 9000:
            last = rows[i+1]
        end = clip_end(last, last["radio_start_ms"], 7500, pauses)
        music = radio_genre.DIRECTIONS.get(row.get("score_theme"))
        score = music.label if music else "Kapalı"
        if music and row.get("music_mode") == "none":
            score = "Sessiz giriş"
        yield (f'<article><b>Sahne {int(row["scene"])} · {radio_genre.DIRECTIONS[tone].label}</b>'
               f'<p>Müzik · {score}</p><button data-start="{max(0,start-180)}" data-end="{end}">'
               f'Dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')


def partner_clips(rows, inspection=None):
    """Audition the cue and its reply, never inferred timing on uncertain seams."""
    inspection = inspection or {}
    waits = {e["line"]: e["reply_gap_ms"] for e in inspection.get("endings", ())
             if e.get("status") == "present" and e.get("reply_gap_ms") is not None}
    rates = {m["first_line"]: m["syllables_per_second"] for m in inspection.get("speech", {}).get("measurements", ())
             if m.get("method") != "group" and m["first_line"] == m["last_line"]}
    shown = 0
    for prev, row in pairwise(rows):
        note = row.get("partner_reply") or {}
        adjustment = ADAPTIVE.get(note.get("kind"))
        if not adjustment or note.get("from_line") != prev["line"] or prev["scene"] != row["scene"]:
            continue
        start, end = prev["radio_start_ms"], row["radio_end_ms"]
        # The MP3 includes soft attacks and tails outside the spliceable
        # silence. Show what listeners hear, never the editing target.
        details = [f'{prev["line"]}. ve {row["line"]}. replik']
        if prev["line"] in waits:
            details.append(f'{waits[prev["line"]]} ms ara')
        if row["line"] in rates:
            details.append(f'{rates[row["line"]]:.1f} hece/sn'.replace(".", ","))
        if (balance := row.get("reply_balance")) and balance.get("from_line") == prev["line"]:
            details.append(f'Giriş {balance["gain_db"]:+.1f} dB'.replace(".", ","))
        yield (f'<article><b>{escape(row["name"])} · {adjustment.label}</b>'
               f'<p>{escape(" · ".join(details))}</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">'
               f'İkisini dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')
        shown += 1
        if shown == 6:
            break


def everyday_clips(rows):
    """Compare the source with both of the same actor's ordinary turns."""
    by_line = {row["line"]: row for row in rows if "line" in row}
    clips = {}
    for row in rows:
        note = row.get("lingering") or {}
        source = by_line.get(note.get("origin"))
        if (not source or source.get("scene") != row.get("scene") or source.get("name") != row.get("name")
                or row.get("_overlap") or not row.get("acting")):
            continue
        clips[source["line"]] = row
    for origin, last in list(clips.items())[:6]:
        start, end = by_line[origin]["radio_start_ms"], last["radio_end_ms"]
        yield (f'<article><b>{escape(last["name"])} · {escape(acting_label(last["acting"]))}</b>'
               f'<p>{origin}. replikten {last["line"]}. repliğe</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">'
               f'Geçişi dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')


def repair_clips(rows):
    """Hear the wrong guess and its resolution without revealing the script."""
    by_line = {row["line"]: row for row in rows if "line" in row}
    for answer in rows:
        repair = answer.get("tone_repair") or {}
        origin = by_line.get(repair.get("origin"))
        if (repair.get("kind") not in radio_misread.READINGS or not origin
                or origin.get("scene") != answer.get("scene")):
            continue
        start, end = origin["radio_start_ms"], answer["radio_end_ms"]
        reading = radio_misread.READINGS[repair["kind"]]
        yield (f'<article><b>{escape(answer["name"])} · {reading.label}</b>'
               f'<p>{repair["mistake"]}. replikteki ilk tepkiyi son yanıtla karşılaştır.</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">'
               f'Konuşmayı dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')


def perception_clips(rows, pauses):
    """Audition each reaction together with the actual line that prompted it."""
    seen = set()
    by_line = {row["line"]: row for row in rows if "line" in row}
    for before, answer in zip(rows, rows[1:]):
        if before.get("scene") is None or before.get("scene") != answer.get("scene"):
            continue
        heard = answer.get("heard_request") or {}
        if heard.get("kind") in radio_subtext_pairs.READINGS and heard.get("from_line") == before["line"]:
            kind = heard["kind"]
            reading = radio_subtext_pairs.READINGS[kind]
            cue = reading.reply
        else:
            mark = answer.get("perception") or {}
            kind = mark.get("kind")
            if kind not in radio_perception.READINGS or mark.get("source") != before["line"]:
                continue
            reading = radio_perception.READINGS[kind]
            cue = reading.cue
        key = before["name"], answer["name"], kind
        if key in seen:
            continue
        seen.add(key)
        start = before["radio_start_ms"]
        end = clip_end(answer, answer["radio_start_ms"], 8500, pauses)
        button = "İkisini dinle"
        if kind in radio_perception.CHALLENGES:
            claim = by_line.get(answer["perception"].get("claim"))
            if claim and claim["scene"] == answer["scene"]:
                start = claim["radio_start_ms"]
                end = answer["radio_end_ms"]
                button = "İlk sözden yüzleşmeye kadar dinle"
        yield (f'<article><b>{escape(before["name"])} → {escape(answer["name"])}</b>'
               f'<p>{reading.label} · {cue}</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">'
               f'{button} <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')
        if len(seen) >= 6:
            return


def rethink_clips(rows):
    """Audition the whole line, with the actual pause on the final programme clock."""
    seen = set()
    by_line = {row["line"]: row for row in rows}
    for row in rows:
        info = row.get("rethink") or {}
        kind = info.get("kind")
        if kind not in radio_rethink.READINGS or (row["name"], kind) in seen:
            continue
        seen.add((row["name"], kind))
        detail = "Oyuncuya yönerge verildi. Kaydın doğal ritmi korundu."
        if "duration_ms" in info:
            detail = (f'Ara {info["recorded_ms"]} ms → {info["duration_ms"]} ms.'
                      if info["added_ms"] or info.get("removed_ms")
                      else f'Kayıttaki {info["duration_ms"]} ms ara korundu.')
            if info["status"] == "shaped":
                detail += " Aranın iki yanındaki vurgu dengelendi."
        if pause := row.get("emotional_pause"):
            detail += f' Yanıttan önceki sessizlik {pause["recorded_ms"]} ms → {pause["duration_ms"]} ms.'
        start, end = max(0, row["radio_start_ms"]-120), row["radio_end_ms"]
        earlier = by_line.get(info.get("from_line"))
        context = ""
        if (kind in radio_confessor.KINDS and earlier and earlier["scene"] == row["scene"]
                and earlier["name"] == row["name"] and earlier["radio_start_ms"] < row["radio_start_ms"]):
            context = (f'<button data-start="{max(0, earlier["radio_start_ms"]-120)}" data-end="{end}">'
                       'İtiraftan itibaren dinle</button>')
        if kind in radio_rethink.RESTARTS:
            detail += " Yarım kalan düşüncenin son hecesini ve yeni sözün ilk vurgusunu dinle."
            if "start_ms" in info and "duration_ms" in info:
                pause_start = row["radio_start_ms"]+info["start_ms"]
                left = max(start, pause_start-880)
                right = min(end, pause_start+info["duration_ms"]+1250)
                if left < pause_start < right:
                    context = (f'<button data-start="{left}" data-end="{right}">'
                               'Sözü değiştirdiği anı dinle</button>')
        if kind in (*radio_rethink.FAREWELLS, *radio_rethink.APOLOGIES):
            apology = kind in radio_rethink.APOLOGIES
            if apology:
                detail += " Özrün son hecesini ve cevap gelene kadar süren gerginliği dinle."
            else:
                detail += (" Yarım kalan sözün vedaya nasıl bağlandığını dinle." if kind == "farewell"
                           else " Son hece net kalırken oyuncunun kendini tuttuğu anı dinle.")
            reply = by_line.get(row["line"]+1)
            if (reply and reply["scene"] == row["scene"] and reply["name"] != row["name"]
                    and (not apology or (reply["name"] == info.get("listener")
                                         and reply.get("action_frame") != "reported"
                                         and reply.get("space") != "telephone"))
                    and reply.get("mode") == "scene" and end <= reply["radio_start_ms"] <= end+2000
                    and end < reply["radio_end_ms"] <= end+9000):
                label = "Özrü ve cevabı dinle" if apology else "Veda ve cevabı dinle"
                context = (f'<button data-start="{start}" data-end="{reply["radio_end_ms"]}">'
                           f'{label}</button>')
        if (earlier and earlier["scene"] == row["scene"] and earlier["name"] != row["name"]
                and earlier["radio_start_ms"] < row["radio_start_ms"]):
            if kind in radio_rethink.APOLOGY_REPLIES:
                detail += " Sesi yumuşarken kırgınlığın hangi vurguda geri geldiğini dinle."
            elif kind in radio_rethink.CONCESSIONS:
                detail += f' {earlier["line"]}. replikte {escape(earlier["name"])} konuşuyor. '
                detail += ("İtirazın nasıl yumuşadığını dinle." if kind == "concede" else
                           "Karşısındakine hak vermeye ne kadar yaklaştığını dinle.")
            else:
                detail += f' {earlier["line"]}. replikte {escape(earlier["name"])} konuşurken duyduğu ayrıntıyı hatırlıyor.'
            context = (f'<button data-start="{max(0, earlier["radio_start_ms"]-120)}" data-end="{end}">'
                       'Önceki sözle birlikte dinle</button>')
        yield (f'<article><b>{escape(row["name"])} · {radio_rethink.READINGS[kind].label}</b>'
               f'<p>{row["line"]}. replik · {detail}</p>'
               f'<button data-start="{start}" data-end="{end}">Repliği dinle</button>{context}</article>')
        if len(seen) >= 10:
            break


def reply_detail_clips(rows):
    """Audition the partner's cue, the first response and the recovery in one pass."""
    for before, row in pairwise(rows):
        detail = row.get("reply_detail")
        if not detail or before["scene"] != row["scene"] or before["name"] == row["name"]:
            continue
        start = max(0, before["radio_start_ms"]-80, before["radio_end_ms"]-4200)
        end = row["radio_end_ms"]
        resume = detail.get("resume_word_ms")
        button = ""
        if resume and row["radio_start_ms"] < resume < end:
            button = (f'<button data-start="{max(row["radio_start_ms"],resume-550)}" '
                      f'data-end="{end}">Geçişi tekrar dinle</button>')
        yield (f'<article><b>{escape(row["name"])} · {radio_reply_detail.LABELS[detail["kind"]]}</b>'
               f'<p>{row["line"]}. replik · {escape(detail["cue"])}</p>'
               f'<button data-start="{start}" data-end="{end}">Önceki sözle dinle</button>{button}</article>')


def smile_clips(rows):
    """Play the lead-in with the expression when the preceding line belongs to the partner."""
    seen = set()
    for i, row in enumerate(rows):
        kind = row.get("smile_reading")
        link = row.get("smile_exchange")
        if kind not in radio_smile.LABELS or (row["name"], kind, link) in seen:
            continue
        seen.add((row["name"], kind, link))
        start, end = row["radio_start_ms"], row["radio_end_ms"]
        previous = rows[i-1] if i else None
        context = ""
        if (previous and previous.get("mode") == "scene" and previous.get("scene") == row.get("scene")
                and previous["name"] != row["name"] and 0 <= start-previous["radio_end_ms"] <= 1500
                and start-previous["radio_start_ms"] <= 10000):
            context = (f'<button data-start="{max(0,previous["radio_start_ms"]-80)}" data-end="{end}">'
                       'Önceki sözle dinle</button>')
        label = radio_smile.EXCHANGES.get(link, radio_smile.LABELS[kind])
        timing = row.get("smile_timing") or {}
        if timing.get("status") == "adjusted":
            label += f' · Ara {int(timing["recorded_ms"])} ms → {int(timing["final_ms"])} ms'
        yield (f'<article><b>{escape(row["name"])} · {label}</b>'
               f'<p>{row["line"]}. replik · Oyunculuk yönergesi</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">Repliği dinle</button>{context}</article>')
        if len(seen) >= 9:
            break


def breath_clips(rows):
    """These are acting instructions, not a claim to have detected an inhale."""
    seen = set()
    for row in rows:
        kind = row.get("breath_reading")
        if kind not in radio_breath_plan.LABELS or (row["name"], kind) in seen:
            continue
        seen.add((row["name"], kind))
        start, end = row["radio_start_ms"], row["radio_end_ms"]
        yield (f'<article><b>{escape(row["name"])} · {radio_breath_plan.LABELS[kind]}</b>'
               f'<p>{row["line"]}. replik · Oyunculuk yönergesi</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">Repliği dinle</button></article>')
        if len(seen) >= 9:
            break


def sentence_clips(rows):
    seen = set()
    for row in rows:
        note = row.get("sentence_rhythm") or {}
        kind = note.get("kind")
        if kind not in radio_sentence.LABELS or (row["name"], kind) in seen:
            continue
        seen.add((row["name"], kind))
        start, end = row["radio_start_ms"], row["radio_end_ms"]
        change = note.get("change_ms")
        detail = f"Cümle içindeki ara {change:+d} ms" if change else "Oyuncunun kendi ritmi korundu"
        yield (f'<article><b>{escape(row["name"])} · {radio_sentence.LABELS[kind]}</b>'
               f'<p>{row["line"]}. replik · {detail}</p>'
               f'<button data-start="{max(0,start-80)}" data-end="{end}">Cümleyi dinle</button></article>')
        if len(seen) == 9:
            break


def gaze_clips(rows):
    """Include the listener's preceding line when it belongs to the same exchange."""
    seen = set()
    for i, row in enumerate(rows):
        gaze = row.get("averted_gaze") or {}
        reason = gaze.get("reason")
        if reason not in radio_face.GAZES or (row["name"], reason) in seen:
            continue
        seen.add((row["name"], reason))
        start = row["radio_start_ms"]
        if i and rows[i-1]["scene"] == row["scene"] and rows[i-1]["name"] == gaze["listener"]:
            start = max(start-6500, rows[i-1]["radio_start_ms"])
        rest = row.get("emotional_pause") or {}
        note = (f'Yanıt öncesi ara {rest["recorded_ms"]} ms → {rest["duration_ms"]} ms.'
                if rest.get("kind") == "emotion_gaze_"+reason else "Bakış için ek ara verilmedi.")
        yield (f'<article><b>{escape(row["name"])} → {escape(gaze["listener"])} · {radio_face.GAZES[reason].label}</b>'
               f'<p>{row["line"]}. replik · {note}</p>'
               f'<button data-start="{max(0, start-120)}" data-end="{row["radio_end_ms"]}">Sahneyi dinle</button></article>')
        if len(seen) >= 9:
            break


def line_arc_clips(rows):
    """Keep the full performance together, including the quiet ending."""
    seen = set()
    for row in rows:
        face = row.get("face_reaction")
        mark = face or row.get("emotion_arc") or {}
        kind = mark.get("expression" if face else "kind")
        choices = radio_face.READINGS if face else radio_line_arc.ARCS
        turn = radio_face.TURNS.get(face.get("opening")) if face else None
        example = row["name"], kind, turn
        if kind not in choices or example in seen:
            continue
        label = choices[kind].label
        transition = ""
        if face:
            label = f'{escape(face["listener"])} · {label} · «{escape(face["after_word"])}» sonrasında'
            if turn:
                label = f'{turn.label} · {label}'
                if rest := (face.get("remorse") or {}).get("duration_ms"):
                    label += f' · {rest} ms durak'
                at = face.get("change_ms")
                if at and row["radio_start_ms"] < at < row["radio_end_ms"]:
                    left = max(row["radio_start_ms"], at-1600)
                    right = min(row["radio_end_ms"], at+2100)
                    transition = (f'<button data-start="{left}" data-end="{right}">'
                                  'Ton değişimini dinle</button>')
        seen.add(example)
        start, end = max(0, row["radio_start_ms"]-120), row["radio_end_ms"]
        detail = {"shaped": "Vurgu, ölçülen duraklara göre düzenlendi.",
                  "kept": "Kayıttaki ses düzeyi farkları korundu."}.get(
                      mark.get("status"), "Oyuncuya yönerge verildi. Ek vurgu uygulanmadı.")
        yield (f'<article><b>{escape(row["name"])} · {label}</b>'
               f'<p>{row["line"]}. replik · {detail}</p>'
               f'<button data-start="{start}" data-end="{end}">Repliği baştan sona dinle</button>{transition}</article>')
        if len(seen) >= 10:
            break


def focus_clips(rows):
    """Hear the question and answer, with a second short replay for verified word times."""
    seen = set()
    for i, row in enumerate(rows):
        mark = row.get("word_focus") or {}
        kind = mark.get("kind")
        if kind not in radio_focus.LABELS or (row["name"], kind) in seen:
            continue
        seen.add((row["name"], kind))
        a, b = row["radio_start_ms"], row["radio_end_ms"]
        if (i and rows[i-1]["scene"] == row["scene"] and rows[i-1]["mode"] == "scene"
                and rows[i-1]["name"] != row["name"] and a - rows[i-1]["radio_start_ms"] <= 9500):
            a = rows[i-1]["radio_start_ms"]
        short = ""
        if "radio_start_ms" in mark and "radio_end_ms" in mark:
            start = max(row["radio_start_ms"], mark["radio_start_ms"]-550)
            end = min(b, mark["radio_end_ms"]+550)
            short = f'<button data-start="{start}" data-end="{end}">Sözcüğü çevresiyle dinle</button>'
        yield (f'<article><b>{escape(row["name"])} · {escape(mark["word"])}</b>'
               f'<p>{row["line"]}. replik · {radio_focus.LABELS[kind]}</p>'
               f'<button data-start="{max(0,a-80)}" data-end="{b}">Bağlamıyla dinle</button>{short}</article>')
        if len(seen) >= 10:
            return


def knowledge_clips(rows, pauses):
    """Group the same clue in story order. Listen to an answer with its disclosure."""
    groups = defaultdict(list)
    for row in rows:
        mark = row.get("insight") or {}
        if mark.get("kind") in READINGS and not mark.get("private"):
            groups[mark["topic"]].append(row)
    for topic, turns in sorted(groups.items(), key=lambda pair: len(pair[1]) < 2)[:3]:
        yield f'<h3>{escape(topic)}</h3>'
        for row in turns[:6]:
            mark = row["insight"]
            name = escape(row["name"])
            if mark.get("listener"):
                name += " → " + escape(mark["listener"])
            start = row["radio_start_ms"]
            if mark.get("source") == row["line"] - 1 and row["line"] > 1:
                prev = rows[row["line"] - 2]
                if prev["scene"] == row["scene"] and start - prev["radio_start_ms"] <= 9500:
                    start = prev["radio_start_ms"]
            end = clip_end(row, row["radio_start_ms"], 8500, pauses)
            yield (f'<article><b>{name}</b><p>{READINGS[mark["kind"]].label}</p>'
                   f'<button data-start="{max(0,start-80)}" data-end="{end}">'
                   f'Dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')


def affection_clips(rows):
    """Include the exchange when the listener explicitly returns the feeling."""
    seen = set()
    for i, row in enumerate(rows):
        note = row.get("affection") or {}
        kind = note.get("kind")
        if kind not in radio_affection.READINGS:
            continue
        key = row["name"], note["name"], note.get("moment", kind)
        if key in seen:
            continue
        seen.add(key)
        start, end = row["radio_start_ms"], row["radio_end_ms"]
        if note.get("answer") and i and rows[i-1]["scene"] == row["scene"] and rows[i-1]["name"] == note["name"]:
            start = rows[i-1]["radio_start_ms"]
        detail = ("İlk ve son sözcüğün vurgusu dengelendi." if note.get("status") == "shaped"
                  else "Oyuncunun kayıttaki vurgusu korundu.")
        exchange = ""
        if note.get("moment") == "recognition" and note.get("encounter"):
            pair = {row["name"], note["name"]}
            stop = end
            for other in rows[i+1:i+radio_affection.ENCOUNTER_LIMIT]:
                if (other["scene"] != row["scene"] or other["name"] not in pair
                        or other["radio_end_ms"] - start > 28000):
                    break
                if (other.get("affection") or {}).get("encounter") == note["encounter"]:
                    stop = other["radio_end_ms"]
            if stop > end:
                exchange = (f'<button data-start="{max(0,start-120)}" data-end="{stop}">'
                            'Karşılaşmayı dinle</button>')
        yield (f'<article><b>{escape(row["name"])} → {escape(note["name"])}</b>'
               f'<p>{row["scene"]}. sahne · {radio_affection.entry(note).label} · {detail}</p>'
               f'<button data-start="{max(0,start-120)}" data-end="{end}">Dinle</button>{exchange}</article>')
        if len(seen) >= 12:
            return


def hurt_clips(rows, pauses):
    """Hear the source and later replies on the final mix clock, in story order."""
    seen = set()
    for i, row in enumerate(rows):
        if i >= 2 and (check := row.get("checked_anger")):
            pause = row.get("emotional_pause") or {}
            rest = (f' · Ara {pause["recorded_ms"]} → {pause["duration_ms"]} ms'
                    if pause.get("kind") == "emotion_checked_anger" else "")
            yield (f'<article><b>{escape(row["name"])} → {escape(check["name"])}</b>'
                   f'<p>{row["scene"]}. sahne · {radio_hurt.check_label(check)}{rest}</p>'
                   f'<button data-start="{max(0, rows[i-2]["radio_start_ms"]-120)}" '
                   f'data-end="{row["radio_end_ms"]}">Üç repliği dinle</button></article>')
        mark = row.get("hurt") or {}
        phase = mark.get("phase")
        if phase not in radio_hurt.LABELS or (not mark.get("played") and phase not in ("onset", "declined", "accepted")):
            continue
        key = mark["origin"], phase
        if key in seen:
            continue
        seen.add(key)
        start = row["radio_start_ms"]
        if i and phase in ("onset", "accepted", "declined"):
            prev = rows[i-1]
            if prev["scene"] == row["scene"] and prev["name"] == mark["name"] and start-prev["radio_start_ms"] <= 6500:
                start = prev["radio_start_ms"]
        end = clip_end(row, row["radio_start_ms"], 9000, pauses)
        yield (f'<article><b>{escape(row["name"])} → {escape(mark["name"])}</b>'
               f'<p>{row["scene"]}. sahne · {radio_hurt.LABELS[phase]}</p>'
               f'<button data-start="{max(0, start-120)}" data-end="{end}">Repliği dinle</button></article>')
        if len(seen) >= 12:
            return


def privacy_clips(rows, pauses):
    """Listen to the two spoken lines without exposing the writer's subject tag."""
    held = {}
    count = 0
    for row in rows:
        note = row.get("private_exchange") or {}
        if note.get("kind") == "hold":
            held[row["line"]] = row
            continue
        before = held.get(note.get("from_line"))
        if not before or (before["name"], before["private_exchange"]["name"]) != (row["name"], note["name"]):
            continue
        buttons = []
        for part in (before, row):
            start = part["radio_start_ms"]
            end = clip_end(part, start, 10000, pauses)
            label = radio_privacy.LABELS[part["private_exchange"]["kind"]]
            buttons.append(f'<button data-start="{max(0,start-80)}" data-end="{end}">'
                           f'{label} <time>{start//60000:02}:{start//1000%60:02}</time></button>')
        yield (f'<article><b>{escape(row["name"])} → {escape(note["name"])}</b>'
               f'<p>{" ".join(buttons)}</p></article>')
        count += 1
        if count >= 6:
            return


def trust_clips(rows, pauses):
    """Compare turning points and the subsequent delivery in story order."""
    seen = {}
    count = 0
    for row in rows:
        event = row.get("trust_change") or {}
        address = row.get("address") or {}
        if event.get("event") in TRUST_EVENTS:
            label = TRUST_EVENTS[event["event"]]
            listener = event["name"]
        elif address.get("trust"):
            label = (radio_habits.address_label(address) if address.get("rebuild")
                     else address["form"].capitalize() + " cevap")
            listener = address["name"]
        elif address.get("rapport") in radio_habits.RAPPORT_LABELS:
            label = radio_habits.RAPPORT_LABELS[address["rapport"]]
            listener = address["name"]
        else:
            continue
        pair = row["name"], listener
        if seen.get(pair) == label:
            continue
        seen[pair] = label
        start = row["radio_start_ms"]
        end = clip_end(row, start, 9000, pauses)
        yield (f'<article><b>{escape(row["name"])} → {escape(listener)}</b>'
               f'<p>{escape(label)}</p><button data-start="{max(0,start-120)}" data-end="{end}">'
               f'Dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')
        count += 1
        if count >= 12:
            return


def address_clips(rows, pauses):
    """Keep examples of one actor together. Favour actors with contrasting listeners."""
    groups = defaultdict(dict)
    for prev, row in pairwise(rows):
        address = row.get("address")
        if address and not address.get("trust") and not address.get("hurt") and not address.get("rapport"):
            groups[row["name"]].setdefault(radio_habits.address_label(address), (prev, row))
    shown = 0
    for name, forms in sorted(groups.items(), key=lambda item: -len(item[1])):
        for form, (prev, row) in forms.items():
            address = row["address"]
            start = row["radio_start_ms"]
            if address["reply"] and start - prev["radio_start_ms"] <= 6500:
                start = prev["radio_start_ms"]
            end = clip_end(row, row["radio_start_ms"], 8500, pauses)
            change = address.get("gap_change_ms")
            details = [form]
            if change:
                details.append(f"Cevap öncesi {change:+d} ms")
            if row.get("phrasing", {}).get("kind") == "address":
                details.append("Vurgu ayarlandı")
            yield (f'<article><b>{escape(name)} → {escape(address["name"])}</b>'
                   f'<p>{escape(" · ".join(details))}</p>'
                   f'<button data-start="{max(0,start-80)}" data-end="{end}">'
                   f'Hitabı dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')
            shown += 1
            if shown == 8:
                return


def cleanup_clips(rows, events, kind):
    names = {r["line"]: r["name"] for r in rows}
    changes = [e for e in events if e.get("when") == kind]
    examples = []
    for event in sorted(changes, key=lambda e: -e["cut_db"]):
        # Adjacent consonants often fit into one listening window.
        if kind in ("deesser", "deplosive") and any(
                e["line"] == event["line"] and abs(e["at_ms"]-event["at_ms"]) < 1400 for e in examples):
            continue
        examples.append(event)
        if len(examples) == 6:
            break
    for event in sorted(examples, key=lambda e: e["at_ms"]):
        at = event["at_ms"]
        minutes, ms = divmod(at, 60000)
        time = f"{minutes:02d}:{ms//1000:02d},{ms%1000:03d}"
        name = escape(names[event["line"]])
        if kind in ("deesser", "deplosive"):
            amount = f'{event["cut_db"]:.1f}'.replace(".", ",")
            if kind == "deplosive":
                details = f'Baslar bu aralıkta en fazla {amount} dB azaltıldı.'
                action = "Bas düzeltmesini dinle"
            else:
                details = f'Tizler en fazla {amount} dB azaltıldı.'
                action = "Ünsüzü dinle"
        else:
            details = f'{event["count"]} kısa tık · Konuşma kanalında en fazla {event["cut_db"]:.1f} dB azaltıldı.'
            action = "Aralığı dinle"
        yield (f'<article><b>{name} · {time}</b>'
               f'<p>{details}</p>'
               f'<button data-start="{max(0, at-1500)}" data-end="{at+1700}">{action}</button></article>')


def declick_clips(rows, events):
    return cleanup_clips(rows, events, "declick")


def listening_clips(rows, pauses):
    """Report the acting intention separately from what the mixer measured."""
    rooms = {"wood_room": "Ahşap oda", "stone_corridor": "Taş koridor",
             "hearing_room": "Duruşma salonu", "small_cabin": "Küçük kabin"}
    seen = set()
    for prev, row in pairwise(rows):
        note = row.get("listening", {})
        preparation = row.get("reply_preparation") or {}
        balance = row.get("reply_balance")
        room = row.get("shared_room") or {}
        shared = (room.get("space") in rooms and room["first_line"] == (prev.get("shared_room") or {}).get("first_line")
                  and row["group"] != prev["group"] and row["name"] != prev["name"])
        key = note.get("kind")
        sample = preparation.get("kind") or key or ("balance" if balance else room.get("space"))
        if key in radio_listener.BEATS:
            sample = key, row["name"]
        if not (balance or key or shared or preparation) or sample in seen:
            continue
        seen.add(sample)
        details = []
        if preparation:
            details.append("Oyunculuk notu · " + LISTENER_BEATS[preparation["kind"]])
            if preparation.get("status") == "mixed":
                where = "Konuşanın duraklamasına" if preparation["placement"] == "inside" else "İki replik arasına"
                details.append(f'{where} {preparation["end_ms"]-preparation["start_ms"]} ms soluk eklendi')
            else:
                details.append("Ek soluk kullanılmadı")
        if key in radio_listener.LABELS:
            details.append("Oyunculuk notu · "+radio_listener.LABELS[key])
        detail = row.get("reply_detail")
        if note.get("intake") in radio_listener.INTAKES:
            details.append("Reji · "+escape(detail["cue"] if detail else radio_listener.INTAKES[note["intake"]]))
            if note.get("foley_ms"):
                details.append(f'Boşluğa {note["foley_ms"]} ms soluk efekti eklendi')
            elif not note.get("recorded_air_ms"):
                details.append("Ayrı bir nefes ölçülemedi")
        elif detail:
            details.append("Reji · "+escape(detail["cue"]))
        elif key in radio_listener.PERSONAL or key in radio_listener.REACTIONS:
            details.append(radio_listener.CUES[key])
        if note.get("recorded_gap_ms"):
            details.append(f'Cevap öncesi kayıtta {note["recorded_gap_ms"]} ms ara')
        if note.get("target_ms"):
            details.append(f'Oyunculuk için hedef {note["target_ms"]} ms')
        if note.get("recorded_rest_ms"):
            details.append(f'Kayıttaki {note["recorded_rest_ms"]} ms durak korundu')
        if note.get("recorded_air_ms"):
            details.append(f'Cevap öncesi {note["recorded_air_ms"]} ms olası nefes korundu')
        if note.get("added_ms"):
            details.append(f'Cevaptan önce {note["added_ms"]} ms eklendi')
        if balance:
            details.append(f'Cevap girişi {balance["gain_db"]:+.1f} dB')
        if shared:
            details.append("Ortak yankı · "+rooms[room["space"]])
            if room.get("bridge_ms"):
                details.append(f'{room["bridge_ms"]} ms boyunca ortam sesi dengelendi')
        start = max(prev["radio_start_ms"], prev["radio_end_ms"]-3400)
        end = clip_end(row, row["radio_start_ms"], 5200, pauses or {})
        yield (f'<article><b>{escape(prev["name"])} → {escape(row["name"])}</b>'
               f'<p>{" · ".join(details)}</p>'
               f'<button data-start="{start}" data-end="{end}">Geçişi dinle</button></article>')


def impulse_clips(rows, pauses):
    """Use the master clock. Distinguish an inferred cue from a measured edit."""
    heard = set()
    for prev, row in pairwise(rows):
        key = row.get("impulse")
        reply = radio_outburst.REPLIES.get(row.get("outburst_reply"))
        if reply:
            key = reply.impulse
        sample = (reply.label, row["name"]) if reply else key
        if key not in IMPULSES or sample in heard:
            continue
        heard.add(sample)
        start = prev["radio_start_ms"]
        stop = row["radio_end_ms"]
        if stop-start > 15500:
            start = max((start+t for t in pauses.get(prev["line"], ())
                         if start+t <= prev["radio_end_ms"]-2600), default=start)
            stop = clip_end(row, row["radio_start_ms"], 7500, pauses)
        details = [f'{label} {row[field]:+d} ms' for field, label in (
            ("reply_change_ms", "Cevap öncesi"), ("clause_change_ms", "Cümle arası")) if field in row]
        info = " · ".join(details) or "Kayıttaki aralar korundu"
        who = escape(row["name"])
        if key in ("flinch", "defend", "soothe"):
            who = escape(prev["name"]) + " → " + who
        label = reply.label if reply else IMPULSES[key]
        yield (f'<article><b>{who} · {label}</b>'
               f'<p>{info}</p><button data-start="{max(0,start-80)}" data-end="{stop}">'
               f'Sözü ve tepkiyi dinle <time>{start//60000:02}:{start//1000%60:02}</time></button></article>')


def scene_clips(check):
    changes = check.get("scene_changes", ())
    if not changes:
        return
    names = {"room": "Oda", "rain": "Yağmur", "station": "İstasyon", "harbor": "Liman"}
    reasons = {"short": "Geçişin tamamı ölçülemedi.",
               "mono": "Tek hoparlörde ses kaybı olabilir.",
               "swell": "Arada belirgin bir ses yükselmesi var."}
    yield "<h2>Sahne geçişleri</h2>"
    for change in changes:
        a, b = change["start_ms"], change["end_ms"]
        source = names[change["previous"]]
        target = names[change["arrival"]]
        notes = [f'{b-a} ms']
        if db := change["music_dip_db"]:
            notes.append(f'Müzik en çok {db:g} dB geri çekildi')
        if (loss := change.get("mono_loss_db")) is not None:
            notes.append(f'Monoda en fazla {loss:g} dB kayıp')
        notes.extend(reasons[key] for key in change["warnings"])
        yield (f'<article><b>{change["scene"]}. sahne · {source} → {target}</b>'
               f'<p>{" · ".join(notes)}</p>'
               f'<button data-start="{max(0,a-2800)}" data-end="{min(check["duration_ms"],b+2800)}">'
               f'Geçişi dinle <time>{a//60000:02}:{a//1000%60:02}</time></button></article>')


def final_clips(rows, report, pauses):
    check = report.get("final_check")
    if not check:
        return ""
    total = check["duration_ms"]
    findings = check["findings"]
    master = report["master"]
    out = ["<h2>Son dinleme</h2>",
           f'<p>MP3 · {master["LUFS"]:.1f} LUFS · {master["dBTP"]:.1f} dBTP</p>']
    if check["isolated"]:
        compared = check["compared_lines"]
        scored = check.get("music_checked", 0)
        voice_note = (f"{compared} replikte aynı oyuncunun sesi karşılaştırıldı." if compared else
                      "Oyuncu karşılaştırması için yeterli bağımsız ve ölçülebilir kayıt bulunamadı.")
        music_note = (f"{scored} replikte müzik dengesi incelendi." if scored else
                      "Ayrı müzik kanalı veya ölçülebilir replik bulunmadığı için müzik dengesi taranmadı.")
        out.append(f'<p>{check["edges_checked"]} repliğin başı ve sonu incelendi. '
                   f'{music_note} Uzun sessizlikler konuşma kanalı ve son MP3 üzerinden tarandı.</p>'
                   f'<p>{voice_note}</p>')
    else:
        out.append("<p>Ayrı konuşma kanalı yok. Yalnızca MP3’teki ses yükselmeleri incelendi.</p>")

    def button(at, label, clip=None):
        start, stop = ((clip["start_ms"], clip["end_ms"]) if clip else
                       (max(0, at-2250), min(total, at+3000)))
        minute, second = divmod(at//1000, 60)
        return (f'<button data-start="{start}" data-end="{stop}">{label}'
                f'<time>{minute:02}:{second:02}</time></button>')

    speech = check.get("speech")
    if speech:
        measures = speech["measurements"]
        grouped = sum(item["method"] == "group" for item in measures)
        out.append("<h3>Konuşma hızı ve hece netliği</h3>")
        if measures:
            out.append(f'<p>{len(measures)-grouped} replik ve {grouped} ortak kayıt ölçüldü. '
                       f'{speech["flagged"]} kesit dinleme için işaretlendi.</p>'
                       '<small>Hız, metindeki tahmini hece sayısı ve duraklamalar çıkarıldıktan sonra '
                       'kalan konuşma süresinden hesaplanır. Ses vurguları ve kelime süreleri '
                       'dinlenecek yerleri bulmaya yardım eder. Ölçüm tek başına hece kaybını kanıtlamaz.</small>')
            by_line = {r["line"]: r for r in rows}
            out.append('<details><summary>Replik hızlarını karşılaştır</summary>'
                       '<small>Bir satıra dokunarak dinle. Oyuncu ortancası aynı karakterin aynı anlatım '
                       'biçimindeki en az üç başka kaydından hesaplanır.</small><div class="handoffs">')
            for item in measures:
                first, last = item["first_line"], item["last_line"]
                if first == last:
                    actor = escape(str(by_line[first].get("name", "")))
                    label = f"{first}. replik · {actor}"
                    if item["method"] == "speech":
                        label += " (yaklaşık sınır)"
                else:
                    label = f"Ortak kayıt · {first}–{last}"
                label += f' · {item["syllables_per_second"]:.1f} hece/sn'.replace(".", ",")
                if "reference_rate" in item:
                    label += f' · Oyuncu ortancası {item["reference_rate"]:.1f}'.replace(".", ",")
                if "flag" in item:
                    label += " · Dinle"
                start = max(0, item["start_ms"]-120)
                stop = min(total, item["end_ms"]+160)
                if start < stop:
                    out.append(button(item["start_ms"], label, {"start_ms": start, "end_ms": stop}))
            out.append('</div></details>')
        else:
            out.append("<p>Güvenilir hız ölçümü için yeterli konuşma bulunamadı.</p>")
    joint = check.get("joint_turns")
    if joint:
        out.append('<h3>Ortak kayıtlardaki konuşmacı geçişleri</h3>'
                   f'<p>Ortak kayıtlarda {joint["eligible"]} replik var. '
                   f'{joint["checked"]} repliğin başlangıcı ve bitişi ölçüldü. '
                   f'{joint["matched"]} repliğin başı ve sonu MP3 ile eşleşti. '
                   f'{joint["skipped"]} replikte ölçüm tamamlanamadı.</p>'
                   '<small>İsimler senaryodan gelir. Ölçüm oyuncunun kimliğini doğrulamaz. '
                   'Bu aralıklar yalnızca dinleme kontrolünde kullanılır.</small>')
        if joint["transitions"]:
            names = {r["line"]: escape(r["name"]) for r in rows}
            out.append('<details><summary>Konuşmacı geçişlerini dinle</summary>')
            if len(joint["transitions"]) > 1:
                out.append('<button class="pair" aria-pressed="false">Geçişleri sırayla dinle</button>')
            out.append('<div class="handoffs">')
            for item in joint["transitions"]:
                i, j = item["line"], item["reply"]
                a, b = item["end_ms"], item["onset_ms"]
                method = "Sözcük zamanları" if item["method"] == "word" else "Konuşma arası ve metin"
                label = f'{i}. {names[i]} → {j}. {names[j]} · {b-a} ms · {method}'
                if item.get("review"):
                    label += " · Tekrar dinle"
                out.append(button((a+b)//2, label, {"start_ms": max(0, a-1800), "end_ms": min(total, b+1800)}))
            out.append('</div></details>')
    openings = check.get("onsets", ())
    if openings:
        present = sum(o["status"] == "present" for o in openings)
        unsure = sum(o["status"] == "uncertain" for o in openings)
        skipped = len(rows) - len(openings)
        out.append(f'<h3>İlk hece kontrolü</h3><p>{len(openings)} replik başlangıcı incelendi. '
                   f'{present} başlangıç MP3 ile eşleşti. {unsure} sonuç belirsiz. '
                   f'{skipped} replikte güvenilir ölçüm yapılamadı.</p>'
                   '<small>Eşleşme, kayıttaki sesin mikste korunduğunu gösterir. '
                   'Kaynakta eksik bir harfi veya heceyi doğrulamaz.</small>')
        changes = {}
        for change in check.get("onset_protection", ()):
            layer = "Müzik" if change["layer"] == "music" else "Efekt"
            gain = f'{change["cut_db"]:.1f}'.replace(".", ",")
            changes.setdefault(change["line"], []).append(f"{layer} −{gain} dB")
        clips = [o for o in openings if o["immediate"] or o["line"] in changes or o["status"] != "present"]
        if clips:
            out.append("<details><summary>İlk sözcükleri dinle</summary><div>")
            labels = {"present": "MP3 ile eşleşti", "uncertain": "Ölçüm belirsiz",
                      "mix_loss": "Son mikste zayıf", "studio_loss": "Konuşma kanalında zayıf",
                      "competition": "Karışan ses olabilir"}
            for item in clips:
                line = item["line"]
                label = " · ".join([f"{int(line)}. replik", labels[item["status"]], *changes.get(line, ())])
                at = item["at_ms"]
                out.append(button(at, label, {"start_ms": max(0, at-450), "end_ms": min(total, at+1800)}))
            out.append("</div></details>")
    endings = check.get("endings", ())
    if endings:
        present = sum(o["status"] == "present" for o in endings)
        timed = sum(bool(o.get("word_timing")) for o in endings)
        replies = sorted((o for o in endings if "reply_gap_ms" in o), key=lambda o: o["reply_gap_ms"])
        out.append(f'<h3>Son sözcük ve cevap arası</h3><p>{len(endings)} bitiş incelendi. '
                   f'{present} bitiş MP3 ile eşleşti. {len(replies)} konuşmacı geçişinde ara ölçüldü.</p>'
                   '<small>Replik sınırı belirsizse veya oyuncular birlikte konuşuyorsa bu kontrolü atlıyoruz. ')
        if timed:
            out.append(f'{timed} replikte doğrulanmış kelime zamanı var. Hız kontrolü için aynı replikte '
                       'karşılaştırmaya uygun en az üç sözcük daha gerekiyor.</small>')
        else:
            out.append('Doğrulanmış kelime zamanı bulunmadığı için son sözcüklerin hızı ölçülmedi.</small>')
        changes = {}
        for change in check.get("ending_protection", ()):
            layer = "Müzik" if change["layer"] == "music" else "Efekt"
            gain = f'{change["cut_db"]:.1f}'.replace(".", ",")
            changes.setdefault(change["line"], []).append(f"{layer} −{gain} dB")
        highlights = [o for o in endings if o["abrupt"] or o["status"] != "present" or o.get("rushed_ms")
                      or o.get("added_ms") or o["line"] in changes or o.get("reply_gap_ms", 120) < 120]
        highlights.extend(o for o in replies[:3] if o not in highlights)
        if highlights:
            out.append("<details><summary>Son sözü ve karşılığını dinle</summary><div>")
            statuses = {"present": "MP3 ile eşleşti", "uncertain": "Ölçüm belirsiz",
                        "mix_loss": "Son mikste zayıf", "studio_loss": "Konuşma kanalında zayıf",
                        "competition": "Karışan ses olabilir"}
            for item in highlights:
                line = item["line"]
                tips = [f"{int(line)}. replik", statuses[item["status"]], *changes.get(line, ())]
                if "reply_gap_ms" in item:
                    tips.append(f'Cevap arası {int(item["reply_gap_ms"])} ms')
                if item.get("directed"):
                    tips.append("Zamanlama korundu")
                if "added_ms" in item:
                    tips.append(f'{int(item["added_ms"])} ms eklendi')
                if "rushed_ms" in item:
                    tips.append(f'Son sözcük {int(item["rushed_ms"])} ms')
                at = item["at_ms"]
                out.append(button(at, " · ".join(tips), {"start_ms": max(0, at-2150), "end_ms": min(total, at+1900)}))
            out.append("</div></details>")
    if check.get("repair_status") == "verified":
        edits = check["adjustments"]
        out.append(f'<details><summary>Otomatik düzeltme · {len(edits)} ayar doğrulandı</summary>'
                   '<p>MP3 yeniden tarandı. Düzeltilen yerleri aşağıdan dinleyebilirsin.</p><div>')
        for edit in edits:
            label = {"mask":"Efekt", "end_competition":"Son hecede müzik"}.get(edit["kind"], "Ani yükseliş")
            amount = f'{edit["cut_db"]:.1f}'.replace(".", ",")
            out.append(button(edit["at_ms"], f"{label} · −{amount} dB"))
        out.append("</div></details>")
    elif check.get("repair_status") == "retained":
        out.append("<p>Düzeltme doğrulanamadı. İlk miks ve dinleme işaretleri korundu.</p>")
    elif check.get("repair_status") == "unchanged":
        out.append("<p>Otomatik düzeltme uygulanmadı. İlk miks korundu.</p>")
    if findings:
        review = check.get("review") or radio_review.plan(check, rows, pauses)
        clips = review["clips"]
        minutes, seconds = divmod((review["duration_ms"]+999)//1000, 60)
        out.append(f'<aside><strong>{len(findings)} işaret · {len(clips)} kesit · '
                   f'{minutes:02}:{seconds:02}</strong>'
                   '<p>İşaretler dinleme önerisidir. Vurgu veya duraklama sahnenin gereği olabilir.</p>')
        if len(clips) > 1:
            out.append('<button class="pair" aria-pressed="false">İşaretleri sırayla dinle</button>')
        if review.get("file"):
            out.append('<a class="reel" href="son-dinleme.mp3" target="_blank" rel="noopener">'
                       'Kısa MP3’ü ayrı sekmede aç ↗</a>')
        labels = {"head": ("Replik başlangıcı", "Kaynak kayıt doğrudan konuşmayla başlıyor. İlk sözcük tam mı?"),
                  "studio_loss": ("İlk hece", "Konuşma işlenirken başlangıç zayıflamış olabilir."),
                  "mix_loss": ("İlk hece", "Son MP3’te başlangıç konuşma kanalına göre zayıf."),
                  "competition": ("İlk hece", "Başlangıçtaki ses başka bir sesle karışıyor olabilir."),
                  "tail": ("Replik sonu", "Son sözcük yarıda kesiliyor mu?"),
                  "end_studio_loss": ("Son hece", "Konuşma işlenirken bitiş zayıflamış olabilir."),
                  "end_mix_loss": ("Son hece", "Son MP3’te bitiş konuşma kanalına göre zayıf."),
                  "end_competition": ("Son hece", "Başka bir ses son sözcüğü örtüyor olabilir."),
                  "early_reply": ("Erken cevap", "Karşı oyuncu son sözcüğe çok yakın giriyor."),
                  "rushed_word": ("Son sözcüğün hızı", "Son sözcük aynı repliğin diğer sözcüklerinden çok daha hızlı."),
                  "speech_rate": ("Konuşma hızı", "Tempo yüksek. Kısa sözcükler ve ekler duyuluyor mu?"),
                  "syllable_clarity": ("Hece netliği", "Hızlı konuşmada vurgular birbirine karışıyor olabilir."),
                  "rapid_cluster": ("Kısa hızlanma", "Bu noktada art arda gelen sesleri ayırt edebiliyor musun?"),
                  "weak_word": ("Zayıf sözcük", "Çok heceli bir sözcük çevresindekilere göre kısa ve zayıf duyuluyor."),
                  "voice": ("Oyuncu sesi", "Perde ve tını birlikte değişti. İki repliği karşılaştır."),
                  "voice_level": ("Oyuncunun ses düzeyi", "Aynı roldeki diğer kayıtlarla karşılaştır."),
                  "music": ("Müzik ve konuşma", "Müzik sözcükleri bastırıyor mu?"),
                  "silence": ("Uzun sessizlik", "Bu bekleme sahnenin akışına uyuyor mu?"),
                  "dropout": ("Ses kesintisi", "Konuşma sürerken MP3’te ses çok azaldı."),
                  "truncated": ("Erken bitiş", "Konuşma kaydı MP3’ten daha uzun."),
                  "mask": ("Efekt ve konuşma", "Efekt konuşmayı örtüyor mu?"),
                  "jump": ("Ani yükseliş", "Ses düzeyi rahatsız edici biçimde artıyor mu?")}
        actions = {"reference": "Örnek replik", "comparison": "Karşılaştır",
                   "gap_start": "Duraklama başı", "gap_end": "Duraklama sonu", "issue": "İşareti dinle"}
        for clip in clips:
            role = clip["role"]
            if role not in ("comparison", "gap_end"):
                out.append("<article>")
                for index in clip["indices"]:
                    hit = findings[index]
                    title, note = labels[hit["kind"]]
                    if hit["line"]:
                        title += f' · {hit["line"]}. replik'
                    elif "first_line" in hit:
                        title += f' · Ortak kayıt ({hit["first_line"]}–{hit["last_line"]})'
                    if "syllables_per_second" in hit:
                        speed = f'{hit["syllables_per_second"]:.1f}'.replace(".", ",")
                        note += f' Ölçülen ortalama yaklaşık {speed} hece/sn.'
                    if "length_ms" in hit:
                        note += f' ({hit["length_ms"]/1000:.2f} sn)'.replace(".", ",")
                    for field in ("rise_db", "delta_db"):
                        if field in hit:
                            note += f' ({hit[field]:+.1f} dB)'.replace(".", ",")
                    minute, sec = divmod(hit["at_ms"]//1000, 60)
                    out.append(f'<b>{title}</b><time>{minute:02}:{sec:02}</time><p>{note}</p>')
                if review.get("file"):
                    m, s = divmod(clip["review_ms"]//1000, 60)
                    out.append(f'<small>Kısa MP3 · {m:02}:{s:02}</small>')
                out.append("<div>")
            out.append(button(clip["at_ms"], actions[role], clip))
            if role not in ("reference", "gap_start"):
                out.append("</div></article>")
        out.append('</aside>')
    else:
        out.append("<p>Bu taramada dinleme gerektiren bir nokta işaretlenmedi.</p>")
    if "loudest_ms" in check:
        out.append('<div>' + button(check["loudest_ms"], "En yüksek 100 ms’yi çevresiyle dinle") + '</div>')
    out.append('<small>Süreler MP3’teki işareti gösterir. Oynatma biraz önce başlar. '
               'Bu tarama eksik kelimeleri veya konuşmacı kimliğini kesin olarak belirleyemez.</small>')
    return ''.join(out)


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

    identity = []
    explanations = {
        "boundary": "Konuşmacı değişimi cümlenin içine denk gelmiş olabilir. İki repliğin birleşimini dinle.",
        "pair": "Arka arkaya gelen cevaplarda iki ses birbirine yaklaşıyor. Konuşmacılar ayırt ediliyor mu?",
        "role": "Bu replik başka bir oyuncuya daha yakın duyulabilir. Aynı karakterin iki kaydını dinle.",
        "drift": "Ses, aynı rolün baştaki iki uyumlu kaydından da uzaklaşıyor. İlk okumayla karşılaştır.",
        "continuity": "Ses, aynı karakterin bağımsız kayıtlarından uzaklaştı. Duygu mu değişti, tını mı? İki kaydı dinle.",
        "color": "Aynı oyuncunun iki kaydında sesin parlaklığı değişiyor. Mikrofon değiştirilmiş gibi geliyor mu?",
        "mask": "Kılık değiştiren karakter aynı sesi sürdürüyor mu? Oyunculuğu dinle.",
    }
    check = report.get("identity", {})
    pairs = check.get("dialogue_pairs", ())
    summary = ""
    if "enabled" in check:
        if check["enabled"]:
            status = (f'Ses kimliği modeli etkin. {check["measured"]} replik ölçüldü. '
                      f'Karakter referansı sayısı {check["references"]}.')
            if pairs:
                status += f" Kısa ortak kayıtlarda {len(pairs)} oyuncu çifti karşılaştırıldı."
            if info := check.get("continuity"):
                status += (f" {info['roles']} rol için bağımsız kayıtlarla {info['compared']} karşılaştırma yapıldı."
                           f" {len(info['adjusted'])} repliğin tınısı dengelendi.")
            if not check["references"]:
                status += " Kalıcı karşılaştırma için yeterli bağımsız örnek yok."
        else:
            status = "Ses kimliği modeli devre dışı. Perde ve tını denetimi kullanıldı."
        if answers := check.get("answer_edges"):
            status += (" Kısa cevapların ölçüm sınırı konuşma arasına taşındı. "
                       + "İlgili replikler " + ", ".join(str(int(n)) for n in answers) + ".")
        summary = f"<h2>Ses denetimi</h2><p>{status}</p>"
    levels = report.get("dialogue_balance", {})
    if levels.get("measured"):
        summary += (f'<p>Ortak kayıtlarda {levels["measured"]} replik ölçüldü. '
                    f'{levels["adjusted"]} repliğin ses seviyesi dengelendi.</p>')
    extra = [dict(p, kind="pair", estimated=True) for p in pairs if p["review"] and not any(
        h["kind"] == "pair" and h["anchor"] == p["anchor"] for h in check.get("findings", ()))]
    for hit in (*report.get("turn_alerts", ()), *check.get("findings", ()), *extra):
        a, b = hit["anchor"], hit["line"]
        title = " · ".join(dict.fromkeys(escape(str(rows[i-1]["name"])) for i in (a,b)))
        note = explanations[hit["kind"]]
        if "mic_balance" in hit:
            balance = hit["mic_balance"]
            before = f"{balance['before_db']:.1f}".replace(".", ",")
            after = f"{balance['after_db']:.1f}".replace(".", ",")
            note = (f"Mikrofon dengesi uygulandı. Konuşma kaydındaki parlaklık farkı {before} dB iken "
                    f"düzeltmeden sonra {after} dB oldu. İki kayıt aynı ortamda yapılmış gibi duyuluyor mu?")
        if hit["estimated"]:
            note += " Ortak kayıttaki sınırlar yaklaşık."
        identity.append(f"<article><b>{title}</b><p>{note}</p><div>"
                        + jump(a, f"{a}. replik") + jump(b, f"{b}. replik")
                        + '</div><button class="pair" aria-pressed="false">İkisini art arda dinle</button></article>')
    across = report.get("scene_voice") or {}
    if across.get("compared"):
        states = {
            "review": "Ses kimliğini dinleyerek kontrol et. Bu karşılaştırmada düzeltme yapılmadı.",
            "adjusted": "Sahneler arasında ses dengelendi. Vurgu ve duygu korunmuş mu?",
            "compare": "Perde ve tını değişiyor. Bu fark sahnenin duygusundan mı geliyor?",
            "expression": "Duygusal yorum korundu. Ses aynı karaktere ait gibi geliyor mu?",
            "stable": "Bu iki sahnede karakterin ses rengini karşılaştır.",
        }
        summary += (f'<h2>Sahneler arası ses tutarlılığı</h2><p>{across["roles"]} rol için '
                    f'{across["compared"]} karşılaştırma yapıldı. '
                    f'{len(across["adjusted"])} replikte düzeltme doğrulandı.</p>')
        for pair in sorted(across["pairs"], key=lambda p: list(states).index(p["status"])):
            a, b = pair["anchor"], pair["line"]
            left, right = rows[a-1], rows[b-1]
            mode = "anlatım" if left["mode"] == "narration" else "diyalog"
            summary += (f'<article><b>{escape(left["name"])} · {mode}</b><p>{states[pair["status"]]}</p><div>'
                        + jump(a, f'{left["scene"]}. sahne') + jump(b, f'{right["scene"]}. sahne')
                        + '</div><button class="pair" aria-pressed="false">Sahneleri art arda dinle</button></article>')
    manner_cards = []
    for name, card in report.get("prosody", {}).items():
        labels = {"pace": "Tempo", "breath": "Nefes", "emphasis": "Vurgu"}
        traits = " · ".join(f"{label} {escape(card['traits'][key])}"
                             for key, label in labels.items() if key in card["traits"])
        examples = {}
        for key, number in card["examples"].items():
            examples.setdefault(number, []).append(labels[key])
        clips = "".join(jump(n, " ve ".join(parts)) for n, parts in examples.items())
        extra = []
        if "series_rate" in card:
            extra.append(f'Seri ortancası {card["series_rate"]:.1f} hece/sn')
        if "episode_rate" in card:
            extra.append(f'Bu bölümde {card["measured"]} replikte ortanca hız {card["episode_rate"]:.1f} hece/sn')
        if card.get("compare_line"):
            clips += jump(card["compare_line"], "Hız farkını dinle")
        speed = '<p>' + ' · '.join(extra).replace('.', ',') + '</p>' if extra else ''
        manner_cards.append(f'<article><b>{escape(name)}</b><p>{traits}</p>{speed}<div>{clips}</div></article>')
    flow = report.get("scene_flow", {})
    passages = []
    kinds = {"pivot": "Duygu değişimi", "carry": "Süren duygu", "listen": "Dinleyip karşılık verme",
             "ground": "Ses kimliğini koruma", "answer": "Soruyu yanıtlama"}
    for item in sorted(flow.get("examples", ()), key=lambda x: (
            (rows[x["line"]-1].get("correction") or {}).get("reference") != "diyalog",
            x["kind"] != "pivot", not x["across"], -abs(x["dry_shift"] or 0)))[:8]:
        a, b = item["anchor"], item["line"]
        title = escape(str(rows[b-1]["name"])) + " · " + kinds.get(item["kind"], "Perde değişimi")
        note = "İki ayrı kayıt." if item["across"] else "Aynı kayıt."
        adjustment = rows[b-1].get("correction") or {}
        if adjustment.get("reference") == "diyalog":
            a1, a2 = adjustment["anchors"]
            note += f" Tını, aynı oyuncunun {a1}. ve {a2}. repliklerine göre dengelendi."
            if adjustment["semitones"]:
                shift = f'{adjustment["semitones"]:+.2f}'.replace(".", ",")
                note += f" Perde değişimi {shift} yarım ton."
        if item["estimated"]:
            note += " Konuşmacı sınırı yaklaşık."
        elif item["dry_shift"] is not None:
            amount = f'{abs(item["dry_shift"]):.1f}'.replace(".", ",")
            note += f" Ham sesler arasındaki perde farkı {amount} yarım ses."
        passages.append(f"<article><b>{title}</b><p>{note}</p><div>"
                        + jump(a, "İlk söz") + jump(b, "Dönüş")
                        + '</div><button class="pair" aria-pressed="false">İki sözü art arda dinle</button></article>')
    inserts = []
    for a, aside, b in zip(rows, rows[1:], rows[2:]):
        if not aside.get("pickup"):
            continue
        start, end = a["radio_start_ms"], b["radio_end_ms"]
        first = aside["radio_start_ms"] - a["radio_end_ms"]
        last = b["radio_start_ms"] - aside["radio_end_ms"]
        inserts.append(f'<article><b>{escape(a["name"])} → {escape(b["name"])}</b>'
                       f'<p>Anlatımdan önce {first} ms, cevaptan önce {last} ms.</p>'
                       f'<button data-start="{start}" data-end="{end}">Sorudan cevaba dinle</button></article>')
    exchanges = "".join(conversations(rows))
    reentries = "".join(returns(rows))
    tempo = "".join(pace_clips(rows))
    music = "".join(music_clips(rows, report.get("music_dynamics", ())))
    movements = "".join(movement_clips(rows, events))
    listening = "".join(listening_clips(rows, pauses))
    cleaned = "".join(declick_clips(rows, events))
    deessed = "".join(cleanup_clips(rows, events, "deesser"))
    plosives = "".join(cleanup_clips(rows, events, "deplosive"))
    stage = "".join(stage_clips(rows, report.get("stage_continuity", ())))
    echoes = report.get("room_returns")
    acoustics = ""
    if echoes:
        acoustics = (f'<h2>Oda ve yankı</h2><p>{echoes["checked"]} replik ölçüldü. '
                     f'{echoes["limited"]} replikte yankı azaltıldı. Yansımalar konuşmadan '
                     f'en az {abs(echoes["ceiling_db"]):g} dB aşağıda tutuldu.</p>' + "".join(room_clips(rows)))
    props = "".join(sequence_clips(events)) + "".join(prop_clips(events))
    performance_examples = "".join(performance_clips(events))
    suggestions = {"audible_action": "Ses efekti bu hareketi tek başına anlatıyor mu?",
                   "long_narration": "Bu bölümün bir kısmını karakterler konuşarak aktarabilir mi?",
                   "same_words": "Anlatıcı ve oyuncunun aynı sözleri tekrarlaması gerekli mi?"}
    notes = [note for scene in report.get("adaptation", ()) for note in scene["checks"]]
    adaptation = "".join(f'<article><p>{suggestions[n["reason"]]}</p>'
                         + jump(n["line"], f'{n["line"]}. repliği dinle') + '</article>' for n in notes[:6])
    timed = "".join(timed_clips(events))
    clarity = "".join(clarity_clips(rows, events, pauses or {}))
    reactions = "".join(reaction_clips(rows, events, pauses or {}))
    impulses = "".join(impulse_clips(rows, pauses or {}))
    tension = "".join(tension_clips(rows))
    addresses = "".join(address_clips(rows, pauses or {}))
    trust = "".join(trust_clips(rows, pauses or {}))
    privacy = "".join(privacy_clips(rows, pauses or {}))
    hurts = "".join(hurt_clips(rows, pauses or {}))
    affections = "".join(affection_clips(rows))
    knowledge = "".join(knowledge_clips(rows, pauses or {}))
    focus = "".join(focus_clips(rows))
    line_arcs = "".join(line_arc_clips(rows))
    gazes = "".join(gaze_clips(rows))
    sentences = "".join(sentence_clips(rows))
    breathing = "".join(breath_clips(rows))
    smiles = "".join(smile_clips(rows))
    reply_details = "".join(reply_detail_clips(rows))
    ensemble = "".join(radio_ensemble.clips(rows, report.get("ensemble")))
    rethinks = "".join(rethink_clips(rows))
    subtext = "".join(subtext_clips(rows, pauses or {}))
    perception = "".join(perception_clips(rows, pauses or {}))
    repairs = "".join(repair_clips(rows))
    everyday = "".join(everyday_clips(rows))
    partners = "".join(partner_clips(rows, report.get("final_check")))
    genres = "".join(genre_clips(rows, pauses or {}))
    physical = "".join(physical_clips(rows, pauses or {}))
    distances = "".join(distance_clips(rows, pauses or {}))
    environments = "".join(ambient_clips(rows, pauses or {}))
    windows = "".join(window_clips(events))
    gestures = "".join(gesture_clips(events))
    surprises = "".join(startle_clips(rows, pauses or {}))
    cinema = "".join(cinema_clips(rows, events, pauses or {}))
    phrasing = []
    heard = set()
    for i,row in enumerate(rows):
        kind = row.get("phrasing", {}).get("kind")
        if kind not in PHRASE_LABELS or kind in heard or kind in (
                "address", "insight", "subtext", "perception", "personal", "rethink", "affection"):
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
    breaths = []
    for row in rows:
        if space := row.get("breath_space"):
            at = row["radio_start_ms"] + space["start_ms"]
            start = max(row["radio_start_ms"], at-3500)
            end = min(row["radio_end_ms"], at+space["duration_ms"]+3500)
            minute, second = divmod(at//1000, 60)
            breaths.append(
                f'<article><b>{escape(row["name"])} · {row["line"]}. replik</b>'
                f'<p>Duraklama {space["duration_ms"]-space["added_ms"]} ms → {space["duration_ms"]} ms</p>'
                f'<button data-start="{start}" data-end="{end}">Cümle içinde dinle '
                f'<time>{minute:02}:{second:02}</time></button></article>')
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
        returning = any((r["acting"].get("emotional_memory") or {}).get("phase") == "return" for r in chain)
        items = [jump(r["line"], escape(acting_label(r["acting"]))) for r in chain]
        acting.append(
            f'<article><b>{name}</b> · {len(items)} replik'
            + ('<p>Karakterin ilk duygusu, kısa tepkiden sonra nasıl geri geliyor?</p>' if returning else '')
            + ('<small>Ortak kayıttaki başlangıç yaklaşık.</small>' if approximate else '')
            + '<div>' + ''.join(items)
            + '<button class="pair" aria-pressed="false">Geçişi sırayla dinle</button></div>'
            + acting_context(chain) + '</article>'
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
    for e in report.get("comparisons", ()):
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
    for hit in report.get("pronunciation", ()):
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
.handoffs button{flex-basis:100%;text-align:left;overflow-wrap:anywhere}.handoffs time{float:right}
aside{border-top:1px solid #335252;padding-top:16px;margin-top:16px}
aside strong{color:#9ee5ca}.reel{display:block;color:#9ee5ca;text-align:center;padding:12px}
aside .pair{background:#98e1c5;color:#102929;font-weight:650}aside .pair[aria-pressed=true]{background:#ffdb96}
summary{cursor:pointer;color:#ffdb96;font-weight:600;padding:16px 0}
</style><body><header>KİTAPDUY RADYO</header><h1>Dinleme kontrolü</h1>
<section><audio src="radyo.mp3" controls preload="metadata"></audio>
<small id="playing" role="status">Bir işaret seçince kısa bir kesit çalar.</small></section>
"""
        + final_clips(rows, report, pauses or {})
        + "".join(scene_clips(report.get("final_check") or {}))
        + summary
        + ("<h2>Karakterlerin konuşma alışkanlıkları</h2><p>Kartlarda oyuncunun konuşma biçimi, "
           "düğmelerde bu özelliklerin istendiği replikler yer alır. "
           "Hız karşılaştırması için en az üç uygun replik gerekir.</p>" + "".join(manner_cards) if manner_cards else "")
        + ("<h2>Anlatıcı arası</h2><p>Oyuncu kısa anlatımın ardından karşısındakinin sorusuna "
           "aynı konuşmanın içinden yanıt veriyor mu?</p>" + "".join(inserts) if inserts else "")
        + ("<h2>Sahne boyunca oyunculuk</h2><p>Karakter yeniden söze girdiğinde ses rengini koruyor mu? "
           "İşaretler dinleme içindir. Heyecan da sesi yükseltebilir.</p>"
           + "".join(passages) if passages else "")
        + ("<h2>Karakter sesleri</h2><p>Ham kayıtta işaretlenen geçişleri son miks üzerinde dinle. "
           "Bunlar olası farklardır. Oyunculuk ve konuşma biçimi de sesi etkiler.</p>"
           + "".join(identity) if identity else "")
        + ('<details><summary>Diğer stüdyo kontrolleri ve oyunculuk örnekleri</summary>'
           if report.get("final_check") else "")
        + ("<h2>Ani seslere tepki</h2><p>Oyuncunun söze nasıl döndüğünü dinle. İki isim varsa "
           "aynı sesi duyan diğer karakterin cevabı da kesitte yer alır.</p>" + surprises if surprises else "")
        + ("<h2>Ortama göre konuşma</h2><p>Ortam değişince aynı karakteri tanıyabiliyor musun? "
           "Arka planda ses varken sözcük sonları anlaşılıyor mu?</p>" + environments if environments else "")
        + ("<h2>Küçük hareketler</h2><p>Kumaş ve oturma sesi doğru kişiden, doğru anda mı geliyor? "
           "Sözcükleri rahat duyabiliyor musun?</p>" + gestures if gestures else "")
        + ("<h2>Pencereden gelen sesler</h2><p>Hareket öncesi ve sonrasında dış sesi karşılaştır. "
           "Konuşma net kalıyor mu?</p>" + windows if windows else "")
        + acoustics
        + ("<h2>Konuşma mesafesi</h2><p>Kişinin nerede durduğunu ve kime seslendiğini dinle. "
           "Yaklaşırken ses netleşiyor mu? Uzaktan da her sözü anlayabiliyor musun?</p>" + distances
           if distances else "")
        + ("<h2>Fiziksel durum ve toparlanma</h2><p>İlk replikle sonraki cevapları karşılaştır. "
           "Oyuncunun ses rengi korunuyor mu? Kelimeler açıkça duyuluyor mu?</p>" + physical if physical else "")
        + ("<h2>Sahne havası ve müzik</h2><p>Sahne değişirken karakterin sesini, "
           "cevabın ritmini ve müziğin girişini karşılaştır.</p>" + genres if genres else "")
        + ("<h2>Sinematik atmosfer</h2><p>Müziğin geri çekildiği anları ve mekân değişimlerini dinle.</p>"
           + cinema if cinema else "")
        + ("<h2>Duygusal tepkiler</h2><p>Karakter duyduğuna nasıl karşılık veriyor? "
           "Tepki adları oyunculuk hedefini gösterir. "
           "Süreler, kurgu sırasında aralara eklenen veya aralardan çıkarılan zamanı gösterir.</p>"
           + impulses if impulses else "")
        + ("<h2>Tartışmanın ardından</h2><p>İki oyuncunun sonraki cevaplarında gerilimin nasıl değiştiğini dinle.</p>"
           + tension if tension else "")
        + ("<h2>Muhataba göre hitap</h2><p>Ok, konuşandan dinleyene doğru gider. "
           "Ses kimliğini, cevabın ritmini ve son vurguyu karşılaştır.</p>"
           + addresses if addresses else "")
        + ("<h2>Baş başa kalınca</h2><p>Aynı kişinin sözünü nasıl sakındığını ve daha sonra nasıl açıldığını dinle.</p>"
           + privacy if privacy else "")
        + ("<h2>Güvenin değişimi</h2><p>Güvenin değiştiği sözü ve ardından gelen cevapları sırayla dinle.</p>"
           + trust if trust else "")
        + ("<h2>Kırgınlık ve barışma</h2><p>Kırıcı sözün ardından aynı kişiye nasıl seslendiğini "
           "sonraki sahnelerle karşılaştır.</p>" + hurts if hurts else "")
        + ("<h2>Sevgi, özlem ve hayranlık</h2><p>İlk sözdeki duyguyu ve cümlenin sonuna doğru sesin "
           "nasıl değiştiğini dinle.</p>" + affections if affections else "")
        + ("<h2>Kim neyi biliyor?</h2><p>Soruyu, açıklamayı ve öğrenen kişinin cevabını konuya göre dinle.</p>"
           + knowledge if knowledge else "")
        + ("<h2>Cümle içindeki ritim</h2><p>İlk düşünceden ikinciye geçerken hız ve vurgu nasıl değişiyor? "
           "Sözcüklerin sonları net mi?</p>" + sentences if sentences else "")
        + ("<h2>Gözlerini kaçırdığı an</h2><p>İlk vurguyu, duraklamayı ve oyuncunun kendi ritmine dönüşünü dinle.</p>"
           + gazes if gazes else "")
        + ("<h2>Replik içinde duygu değişimi</h2><p>İlk sözden son söze kadar oyuncunun ses kimliğini "
           "ve duygu geçişini dinle.</p>" + line_arcs if line_arcs else "")
        + ("<h2>Duraksamalar ve söz değişiklikleri</h2><p>Oyuncunun duraksamasını ve sonraki söze nasıl girdiğini dinle.</p>"
           + rethinks if rethinks else "")
        + ("<h2>Sözcük vurgusu</h2><p>Oyuncuya verilen vurgu hedefini konuşmanın içinde dinle. "
           "Sözcük zamanı doğrulandıysa kısa kesiti de dinleyebilirsin.</p>" + focus if focus else "")
        + ("<h2>Sözün altındaki duygu</h2><p>Oyunculuk notunu dinlediğin cevapla karşılaştır. "
           "Karakterin sakladığı duygu, ses kimliği değişmeden seziliyor mu?</p>"
           + subtext if subtext else "")
        + ("<h2>Karşısındaki ne sezdi?</h2><p>Önce gizlenen duyguyu, ardından verilen cevabı dinle. "
           "İkinci oyuncu ilkini gerçekten dinlemiş gibi geliyor mu?</p>" + perception if perception else "")
        + ("<h2>Yanlış anladığını ne zaman fark etti?</h2><p>Aynı kişinin sesi, gerçeği öğrendiği anda "
           "doğal biçimde değişiyor mu?</p>" + repairs if repairs else "")
        + ("<h2>Konu değişince</h2><p>İlk duyguyu ve gündelik konuşmaya dönüşü karşılaştır. "
           "Birkaç söz içinde doğal biçimde hafifliyor mu?</p>" + everyday if everyday else "")
        + ("<h2>Karşısındakine nasıl uyum sağlıyor?</h2><p>Önce diğer oyuncuyu dinle. "
           "Cevabın hızı, ses gücü ve aradaki bekleyiş sahneye uyuyor mu?</p>" + partners if partners else "")
        + ("<h2>Mikrofon patlamaları · De-Plosive</h2><p>P ve B seslerinin çevresini dinle. "
           "Bas darbesi hafiflerken sesin doğal dolgunluğu ve kelime başları korundu mu?</p>"
           + plosives if plosives else "")
        + ("<h2>Keskin ünsüzler · De-esser</h2><p>Seçilen örneklerde S, Ş ve Z seslerini dinle. "
           "Tizler yumuşarken sözcükler anlaşılır kalıyor mu?</p>" + deessed if deessed else "")
        + ("<h2>Konuşma aralarındaki kısa tıklar</h2><p>Sesi azaltılan aralıklardan örnekler. "
           "Duraklama ve iki yanındaki kelimeler doğal duyuluyor mu?</p>" + cleaned if cleaned else "")
        + ("<h2>Dinleyenin tepkisi ve cevap seviyesi</h2><p>Oyunculuk notu hedeflenen tepkiyi gösterir. "
           "İki sesi birlikte dinle. Konuşmacı değiştiğinde mekânın hissi korunuyor mu?</p>" + listening if listening else "")
        + ("<h2>Uzun diyaloglarda tempo</h2><p>Oklar, her repliğin önündeki sessizliğin standart kurgudan "
           "son kurguya nasıl değiştiğini gösterir. Sesin çalma hızı sabittir.</p>" + tempo if tempo else "")
        + ("<h2>Sözü geri alma</h2><p>Aralar, konuşma kanalında ölçülen sessizliklerdir. "
           "Ortak kayıtlarda replik sınırları yaklaşık olabilir.</p>" + reentries if reentries else "")
        + ("<h2>Tepki zamanlaması</h2><p>Birinin son sözünden diğerinin cevabına kadar geçen arayı dinle. "
           "Konuşmanın hızına uyuyor mu?</p>" + reactions if reactions else "")
        + ("<h2>Konuşma ve efekt dengesi</h2><p>Efektin geri çekildiği anlarda kelimeler net mi? "
           "Hareketin sesini hâlâ duyabiliyor musun?</p>" + clarity if clarity else "")
        + ("<h2>Efekt zamanlaması</h2><p>Hareketin sesi ilgili sözle örtüşüyor mu?</p>" + timed if timed else "")
        + ("<h2>Uyarlama kontrolü</h2><p>Bu öneriler senaryoyu değiştirmez.</p>" + adaptation if adaptation else "")
        + ("<h2>Dinleyen oyuncu ve karakter müziği</h2>" + performance_examples if performance_examples else "")
        + ("<h2>Nesne hareketleri</h2><p>Nesneyi kimin tuttuğunu ve hareketin zamanlamasını dinle.</p>"
           + props if props else "")
        + ("<h2>Sahne sürekliliği</h2><p>Kapı seslerini ve oyuncu konumlarını kontrol et. "
           "Burada en fazla altı örnek görebilirsin.</p>" + stage if stage else "")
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
        + ("<h2>Duygu geçişleri</h2><p>İşaretler oyunculuk hedefini gösterir. "
           "Aynı karakterin sözlerini sırayla veya araya giren seslerle birlikte dinle.</p>"
           + "".join(acting) if acting else "")
        + ("<h2>Karşılıklı konuşmalar</h2><p>İki oyuncuyu aradaki duraklamalarla birlikte dinle. "
           "Yanıtın zamanında gelip gelmediğini ve sözcük sonlarının duyulduğunu kontrol et.</p>"
           + exchanges if exchanges else "")
        + ("<h2>Oyuncuların niyeti ve karşılığı</h2><p>Etiketler oyunculuk planını gösterir. "
           "Karakterin amacı duyuluyor mu? Aldığı yanıt söyleyişini nasıl değiştiriyor?</p>" + ensemble
           if ensemble else "")
        + ("<h2>İlk tepki ve toparlanma</h2><p>Reji notlarını dinleyerek kontrol et. "
           "Oyuncu ilk tepkiden sonra kendi tonuna dönüyor mu?</p>" + reply_details if reply_details else "")
        + ("<h2>Gülümseme ve tutulan gülüş</h2><p>Tebessüm hangi kelimede duyuluyor? "
           "Oyuncu kendi tonuna dönerken sözcükler net kalıyor mu?</p>" + smiles if smiles else "")
        + ("<h2>Duygu ve nefes</h2><p>Solukları değişirken oyuncunun sesi tanıdık kalıyor mu? "
           "Son heceler anlaşılır mı?</p>" + breathing if breathing else "")
        + ("<h2>Cümle içinde nefes</h2><p>Oyuncunun kendi duraklamasına kısa bir pay eklendi. "
           "Cümlenin iki kısmı doğal bağlanıyor mu?</p>" + "".join(breaths) if breaths else "")
        + ("<h2>Dramatik duraklamalar</h2>" + "".join(rests) if rests else "")
        + (
            "<h2>Dinleme notları</h2><p>Bu işaretler otomatik ölçümlerden gelir. "
            "Bir ton değişimi veya duraklama sahnenin gereği olabilir.</p>"
            + "".join(notices) if notices else ""
        )
        + """<h2>Türkçe söyleyiş</h2><p>Bu tarama, tek konuşmacının net ayrıldığı kayıtlarda ş sesinin s gibi duyulabileceği yerleri arar.
Diğer harfleri değerlendirmez. Dinleyerek doğrula.</p>"""
        + ("".join(pronunciation) or ("<p>Şüpheli bir kesit işaretlenmedi.</p>" if "pronunciation" in report
                                      else "<p>Ayrı konuşma kanalı olmadığı için tarama yapılmadı.</p>"))
        + "<h2>Oyuncu karşılaştırması</h2>"
        + ("".join(clips) or "<p>Karşılaştırma için ikinci kayıt yok.</p>")
        + ("</details>" if report.get("final_check") else "")
        + """<script>
const audio=document.querySelector('audio'),buttons=document.querySelectorAll('button');
const statusLine=document.getElementById('playing');
const reel=document.querySelector('.reel');
if(reel)reel.onclick=()=>{reset();audio.pause()};
let timer=null, active=null, version=0, advance=null;
function reset(){
 clearInterval(timer);active=null;advance=null;version++;
 statusLine.textContent='Bir işaret seçince kısa bir kesit çalar.';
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
  if(!clip){reset();return}
  button.setAttribute('aria-pressed','true');
  clip.setAttribute('aria-pressed','true');
  statusLine.textContent=(i+1)+' / '+clips.length+' · '+clip.textContent;
  audio.currentTime=Number(clip.dataset.start)/1000;
  audio.play().catch(()=>{if(run===version)reset()});
  advance=()=>{
   if(run!==version)return;
   clearInterval(timer);
   clip.setAttribute('aria-pressed','false');
   if(i+1<clips.length)play(i+1);
   else{reset();audio.pause()}
  };
  timer=setInterval(()=>{
   if(run===version&&!audio.seeking&&audio.currentTime>=Number(clip.dataset.end)/1000)advance();
  },25);
 }
 play(0);
});
audio.onpause=()=>{if(audio.paused&&!audio.ended)reset()};
audio.onended=()=>{if(audio.ended&&advance)advance()};
</script></body></html>""",
        encoding="utf8",
    )
