"""Make the listening check work in a local, unzipped artifact."""

import base64
import html
import json

import radio_habits
import radio_affection
import radio_hurt
import radio_silent
import radio_prop_steps
import radio_line_arc
import radio_face
import radio_sentence
import radio_smile
import radio_breath_plan
import radio_rethink
import radio_listener
import radio_completion
import radio_outburst
import radio_interplay
import radio_rejoin
import radio_pacing

from radio_emotion import FEELING, STAGE, label as acting_label
from radio_turns import LABELS as HANDOFFS
from radio_trust import EVENTS as TRUST_EVENTS
import radio_privacy
import radio_disclosure
import radio_confessor
from radio_knowledge import READINGS
import radio_subtext
import radio_subtext_pairs
import radio_misread
import radio_perception
import radio_genre
import radio_physical
import radio_distance
import radio_soundscape
import radio_startle
import radio_reassure
from radio_reaction import PLAYS
from radio_profiles import BODY_ACTIONS, DURING_CONTINUOUS_EVENTS, EVENTS, LISTENER_BEATS, MOVEMENTS, THEMES

_PERSP_LABELS = {"narration": "anlatım", "scene": "sahne", "inner": "iç ses"}
_PERSP_KNOWN = frozenset(_PERSP_LABELS)
_BEFORE_FIRST = ("none", "knock", "bell", "footsteps", "paper")
_BEFORE_OPTIONS = _BEFORE_FIRST + tuple(e for e in EVENTS if e not in _BEFORE_FIRST)
_DURING_CONT = frozenset(DURING_CONTINUOUS_EVENTS)


def _safe_json(data):
    """Serialize JSON safely for inline <script> blocks without raw <, >, or & characters."""
    raw = json.dumps(data, ensure_ascii=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _fmt_clock(ms):
    sec = max(0, int(round(ms / 1000.0)))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def player(folder, script, rows, report, offset, timeline=None, events=None):
    def h(text):
        return html.escape(str(text), quote=True)

    def track(name):
        p = folder / name
        if report.get("duration_s", 0) > 240 or not p.is_file():
            return name
        return "data:audio/mpeg;base64," + base64.b64encode(p.read_bytes()).decode("ascii")

    if timeline is None:
        zpath = folder / "zamanlama.json"
        if zpath.is_file():
            try:
                timeline = json.loads(zpath.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                timeline = {}
        else:
            timeline = {}
    raw_events = list(events if events is not None else timeline.get("events", ()))

    notes = {m["line"]: " ".join(m["notes"]) for m in report.get("listen", ())}
    actors = list(dict.fromkeys(r["name"] for r in rows))
    scenes = script.get("scenes", [])
    flat_lines = [
        (s_idx, l_idx, scene, line)
        for s_idx, scene in enumerate(scenes, 1)
        for l_idx, line in enumerate(scene.get("lines", ()), 1)
    ]

    # Compute radio-mix coordinates for all rows and determine total timeline duration.
    enriched = []
    max_ms = round(float(report.get("duration_s", 0)) * 1000)
    prev_radio_end = offset
    for idx, r in enumerate(rows):
        if idx < len(flat_lines):
            s_idx, l_idx, scene_cfg, line = flat_lines[idx]
        else:
            s_idx, l_idx, scene_cfg, line = r.get("scene", 1), idx + 1, {}, {"text": ""}
        base_start = int(r.get("start_ms", 0))
        base_end = max(base_start + 40, int(r.get("end_ms", base_start + 800)))
        radio_start = int(r.get("radio_start_ms", base_start + offset))
        radio_end = max(radio_start + 40, int(r.get("radio_end_ms", base_end + offset)))
        max_ms = max(max_ms, radio_end)

        overlap_ms = max(0, prev_radio_end - radio_start) if idx > 0 else 0
        gap_ms = (radio_start - prev_radio_end) if idx > 0 else 0
        prev_gap_end_radio = prev_radio_end
        prev_radio_end = max(prev_radio_end, radio_end)

        raw_mode = (
            r.get("mode")
            or r.get("perspective")
            or ("narration" if line.get("speaker") == "N" else line.get("perspective", "scene"))
        )
        persp = raw_mode if raw_mode in _PERSP_KNOWN else "scene"
        enriched.append(
            {
                "row": r,
                "line_obj": line,
                "scene_cfg": scene_cfg,
                "scene_no": int(r.get("scene", s_idx)),
                "scene_line_no": l_idx,
                "line_no": int(r.get("line", idx + 1)),
                "base_start": base_start,
                "base_end": base_end,
                "radio_start": radio_start,
                "radio_end": radio_end,
                "overlap_ms": overlap_ms,
                "gap_ms": gap_ms,
                "gap_start_radio": prev_gap_end_radio,
                "persp": persp,
            }
        )

    for ev in raw_events:
        if isinstance(ev, dict):
            ev_end = int(ev.get("end_ms", int(ev.get("start_ms", 0)) + 450))
            max_ms = max(max_ms, ev_end)
    total_ms = max(1000, max_ms)

    def span_style(start_ms, end_ms, min_pct=0.55):
        left = max(0.0, min(99.5, 100.0 * start_ms / total_ms))
        width = max(min_pct, min(100.0 - left, 100.0 * max(0, end_ms - start_ms) / total_ms))
        return f"left:{left:.2f}%;width:{width:.2f}%"

    # Build Track 1 (Ses & Perspektif) + transcript cue buttons + draft metadata.
    cues = []
    voice_bars = []
    scene_pills = []
    swell_bars = []
    reaction_lines = set()
    draft_lines = []
    explicit_before_lines = set()
    explicit_music_keys = set()

    for ev in raw_events:
        if not isinstance(ev, dict):
            continue
        if ev.get("when") == "cinema" and ev.get("cue") == "reaction_space":
            start, end = ev["start_ms"], ev["end_ms"]
            layers = " ve ".join("müzik" if layer == "music" else "ortam" for layer in ev["layers"])
            tip = f"Cevaba yer açan sessizlik · {layers} ({_fmt_clock(ev['focus_ms'])})"
            reaction_lines.add(ev["line"])
            swell_bars.append(
                f'<button type="button" class="tl-item tl-dip" style="{span_style(start, end)}" '
                f'data-radio-ms="{start}" title="{h(tip)}" aria-label="{h(tip)}"></button>'
            )
        if ev.get("when") == "before" or (ev.get("before") and ev.get("before") != "none"):
            if "line" in ev:
                explicit_before_lines.add(int(ev["line"]))
        if ev.get("when") == "music":
            mc = ev.get("cue") or ev.get("music")
            if mc:
                explicit_music_keys.add((int(ev.get("line", 0)), str(mc)))

    prev_scene_no = None
    for item in enriched:
        r = item["row"]
        line = item["line_obj"]
        scene_cfg = item["scene_cfg"]
        line_no = item["line_no"]
        persp = item["persp"]
        radio_start = item["radio_start"]
        radio_end = item["radio_end"]
        is_overlap = item["overlap_ms"] > 0

        label = r["name"] + (" · anlatım" if r.get("mode") == "narration" else "")
        if (r.get("quick_entry") or {}).get("kind") in radio_interplay.ENTRY_KINDS:
            label += " · " + radio_interplay.quick_label(r["quick_entry"])
        elif is_overlap:
            label += f" · Söz kesme ({item['overlap_ms']} ms)"
        elif (r.get("resumption") or {}).get("kind") in radio_rejoin.RESUMPTIONS:
            step = r["resumption"]
            entry = {"cut": "Araya giriş", "enter": "Sözü devralıyor"}
            label += " · " + entry.get(step["role"], radio_rejoin.RESUMPTIONS[step["kind"]][0])
        elif (r.get("turn_return") or {}).get("kind") in radio_rejoin.RETURNS:
            label += " · " + radio_rejoin.RETURNS[r["turn_return"]["kind"]].label
        elif (r.get("pace_turn") or {}).get("grave") and "recorded_ms" in r["pace_turn"]:
            label += f' · İtiraf sonrası sessizlik {r["pace_turn"]["final_ms"]} ms'
        elif (r.get("pace_turn") or {}).get("status") == "changed":
            label += " · " + radio_pacing.LABELS[r["pace_turn"]["kind"]]
        elif r.get("entrance") in radio_interplay.LABELS:
            label += " · " + radio_interplay.LABELS[r["entrance"]]
        elif r.get("handoff") in HANDOFFS:
            label += " · " + HANDOFFS[r["handoff"]]
        reception = r.get("pace_turn") or {}
        if reception.get("played") and reception.get("reaction") in radio_disclosure.REACTIONS:
            label += " · " + radio_disclosure.REACTIONS[reception["reaction"]][0]
        if r.get("response") in PLAYS:
            label += " · " + PLAYS[r["response"]].label
        sentence = r.get("completion") or {}
        if sentence.get("tone") in radio_completion.READINGS:
            label += " · " + radio_completion.READINGS[sentence["tone"]].label
            if sentence.get("status") == "adjusted":
                label += f' · {sentence["final_ms"]} ms ara'
        motion = (r.get("motion") or {}).get("kind")
        if motion in MOVEMENTS and motion != "still":
            move = r["motion"]
            if "resumes_from" in move:
                label += " · " + ("Cevap verirken doğruluyor" if motion == "bend" else "Yeniden karşısına dönüyor")
            elif "continues_to" in move:
                action = "Bağcığına eğiliyor" if motion == "bend" else BODY_ACTIONS[move["body_action"]]
                label += f' · {action} · {move["continues_to"]}. replikte tamamlıyor'
            else:
                label += " · " + BODY_ACTIONS.get(move.get("body_action"), MOVEMENTS[motion])
        if (r.get("motion") or {}).get("rest"):
            label += " · Yolda durup devam ediyor"
        if (r.get("motion") or {}).get("head_from"):
            label += " · Önceki dönüşten devam ediyor"
        acting = r.get("acting") or {}
        if acting.get("emotion") in FEELING and acting.get("stage") in STAGE:
            label += " · " + acting_label(acting)
        if r.get("address"):
            label += f' → {r["address"]["name"]} · {radio_habits.address_label(r["address"])}'
        feeling = r.get("affection") or {}
        if feeling.get("kind") in radio_affection.READINGS:
            label += f' → {feeling["name"]} · {radio_affection.entry(feeling).label}'
        hurt = r.get("hurt") or {}
        if check := r.get("checked_anger"):
            label += f' → {check["name"]} · {radio_hurt.check_label(check)}'
        if hurt.get("phase") in ("onset", "declined", "accepted") and not (r.get("address") or {}).get("hurt"):
            label += f' → {hurt["name"]} · {radio_hurt.LABELS[hurt["phase"]]}'
        intention = (r.get("sentence_rhythm") or {}).get("kind")
        if intention in radio_sentence.LABELS:
            label += " · " + radio_sentence.LABELS[intention]
        if r.get("breath_reading") in radio_breath_plan.LABELS:
            label += " · " + radio_breath_plan.LABELS[r["breath_reading"]]
        if r.get("smile_exchange") in radio_smile.EXCHANGES:
            label += " · " + radio_smile.EXCHANGES[r["smile_exchange"]]
        elif r.get("smile_reading") in radio_smile.LABELS:
            label += " · " + radio_smile.LABELS[r["smile_reading"]]
        if r.get("word_focus"):
            label += f' · Vurgu hedefi “{r["word_focus"]["word"]}”'
        arc = (r.get("emotion_arc") or {}).get("kind")
        if (r.get("rethink") or {}).get("kind") in radio_rethink.READINGS:
            detail = r["rethink"]
            label += " · " + radio_rethink.READINGS[detail["kind"]].label
            if detail.get("from_line"):
                if detail["kind"] in radio_confessor.KINDS:
                    label += f' · İtiraf {detail["from_line"]}. replikte'
                elif detail["kind"] in (*radio_rethink.CONCESSIONS, *radio_rethink.APOLOGY_REPLIES):
                    label += f' · {detail["from_line"]}. repliğe yanıt'
                else:
                    label += f' · {detail["from_line"]}. repliği hatırlıyor'
            if "duration_ms" in detail:
                label += f' · {detail["duration_ms"]} ms ara'
        if arc in radio_line_arc.ARCS:
            label += " · " + radio_line_arc.ARCS[arc].label
        if face := r.get("face_reaction"):
            if opening := radio_face.TURNS.get(face.get("opening")):
                label += " · " + opening.label
            label += f' · {face["listener"]} · {radio_face.READINGS[face["expression"]].label} («{face["after_word"]}» sonrası)'
        if gaze := r.get("averted_gaze"):
            label += f' → {gaze["listener"]} · Gözlerini kaçırıyor · {radio_face.GAZES[gaze["reason"]].label}'
        if reply := radio_outburst.REPLIES.get(r.get("outburst_reply")):
            label += " · " + reply.label
        if r.get("trust_change"):
            change = r["trust_change"]
            label += f' → {change["name"]} · {TRUST_EVENTS[change["event"]]}'
        if moment := r.get("private_exchange"):
            label += f' → {moment["name"]} · {radio_privacy.LABELS[moment["kind"]]}'
        if r.get("insight", {}).get("kind") in READINGS:
            label += " · " + READINGS[r["insight"]["kind"]].label
        listening = r.get("listening") or {}
        if action := r.get("silent_action"):
            if action["status"] == "mixed":
                label += f' · {action["actor"]} · {radio_silent.LABELS[action["kind"]]}'
            elif action["status"] in ("recorded", "occupied"):
                label += " · Aradaki doğal ses korundu"
        if r.get("natural_pause_ms"):
            label += f' · Doğal ara korundu ({r["natural_pause_ms"]} ms)'
        if preparation := r.get("reply_preparation"):
            label += " · " + LISTENER_BEATS[preparation["kind"]]
        if (listening.get("kind") in radio_listener.NEWS or listening.get("kind") in radio_listener.PERSONAL
                or listening.get("kind") in radio_listener.REACTIONS):
            label += " · " + radio_listener.LABELS[listening["kind"]]
        if detail := r.get("reply_detail"):
            label += f' · Reji · {detail["cue"]}'
        elif listening.get("intake") in radio_listener.INTAKES:
            label += " · Cevap öncesi şaşkınlık nefesi istendi"
        if listening.get("foley_ms"):
            label += f' · Soluk efekti ({listening["foley_ms"]} ms)'
        if listening.get("recorded_air_ms"):
            label += f' · Olası nefes korundu ({listening["recorded_air_ms"]} ms)'
        if r.get("reply_space_ms"):
            label += f' · Cevaba {r["reply_space_ms"]} ms alan açıldı'
        if r.get("subtext") in radio_subtext.READINGS:
            label += " · " + radio_subtext.performance(r["subtext"], r.get("subtext_manner")).label
            if pause := r.get("hesitation"):
                label += f' · Kısa tereddüt ({pause["duration_ms"]} ms)'
        if r.get("reply_alignment") == "uncertain":
            label += " · Konuşmacı geçişi belirsiz. Cevap öncesindeki arayı dinle."
        if r.get("perception", {}).get("kind") in radio_perception.READINGS:
            label += " · " + radio_perception.READINGS[r["perception"]["kind"]].label
        heard = r.get("heard_request") or {}
        repair = r.get("tone_repair") or {}
        if repair.get("kind") in radio_misread.READINGS:
            label += " · " + radio_misread.READINGS[repair["kind"]].label + " · Yanıldığını fark etti"
        if heard.get("kind") in radio_subtext_pairs.READINGS:
            label += f' · {heard["from_line"]}. replik · ' + radio_subtext_pairs.READINGS[heard["kind"]].label
        if r.get("physical_beat"):
            label += " · " + radio_physical.label(r["physical_beat"])
        if r.get("ambient_voice") in radio_soundscape.LABELS:
            label += " · " + radio_soundscape.LABELS[r["ambient_voice"]]
        reaction = r.get("reaction") or {}
        if reaction.get("kind") in radio_startle.LABELS:
            label += " · " + radio_startle.label(reaction)
        elif r.get("attention_skipped") in radio_startle.SOURCES:
            label += " · Uygun durak bulunamadı · Efekt atlandı"
        if follow := radio_startle.reply_label(r.get("sound_reply") or {}):
            label += " · " + follow
        if support := radio_reassure.LABELS.get((r.get("sound_support") or {}).get("tone")):
            label += " · " + support
        if state := radio_reassure.AFTER_LABELS.get((r.get("sound_settle") or {}).get("state")):
            label += " · " + state
        if acting := r.get("ensemble"):
            label += " · " + acting["label"]
        reach = r.get("projection") or {}
        if reach.get("kind") in radio_distance.LABELS and not r.get("physical_beat"):
            if motion in (None, "still", "turn", "face_door") or reach["kind"] == "call":
                label += " · " + radio_distance.LABELS[reach["kind"]]
            if reach.get("listener"):
                label += " → " + reach["listener"]
        note = notes.get(line_no, "")
        approx = "≈ " if r.get("boundary") == "tahmini" else ""
        cues.append(
            f'<button class="line" data-line="{line_no}" data-actor="{actors.index(r["name"])}" '
            f'data-ms="{item["base_start"]}" data-note="{int(bool(note))}">'
            f"<span>{approx}<time></time></span><div><b>{h(label)}</b> {h(line.get('text', ''))}"
            f"<em>{h(note)}</em></div></button>"
        )

        persp_tr = _PERSP_LABELS.get(persp, persp)
        ov_note = f" · Söz kesme (-{item['overlap_ms']} ms)" if is_overlap else ""
        if is_overlap and "take_overlap_ms" in (r.get("quick_entry") or {}):
            ov_note = " · " + radio_interplay.quick_label(r["quick_entry"])
        snippet = str(line.get("text", ""))[:72]
        tip = f"#{line_no} {r['name']} ({persp_tr}) · {_fmt_clock(radio_start)}{ov_note} — {snippet}"
        ov_cls = " is-overlap" if is_overlap else ""
        ov_badge = '<i class="ov-mark" aria-hidden="true">⚡</i>' if is_overlap else ""
        voice_bars.append(
            f'<button type="button" class="tl-item tl-voice persp-{h(persp)}{ov_cls}" '
            f'style="{span_style(radio_start, radio_end, 0.65)}" '
            f'data-radio-ms="{radio_start}" data-base-ms="{item["base_start"]}" '
            f'data-line="{line_no}" data-speaker="{h(r["name"])}" '
            f'data-perspective="{h(persp)}" data-overlap="{int(is_overlap)}" '
            f'title="{h(tip)}" aria-label="{h(tip)}">{ov_badge}</button>'
        )

        # Pause-swell gaps (>= 580 ms between lines) on Track 3.
        if item["gap_ms"] >= 580 and line_no not in reaction_lines:
            g_start = item["gap_start_radio"]
            g_tip = f"Es & müzik yükselmesi · {item['gap_ms']} ms ({_fmt_clock(g_start)})"
            swell_bars.append(
                f'<button type="button" class="tl-item tl-swell" '
                f'style="{span_style(g_start, radio_start, 0.45)}" '
                f'data-radio-ms="{g_start}" data-gap-ms="{item["gap_ms"]}" '
                f'title="{h(g_tip)}" aria-label="{h(g_tip)}"></button>'
            )

        # Scene transition pills (space / music_mode) on Track 3.
        sc_no = item["scene_no"]
        if sc_no != prev_scene_no:
            prev_scene_no = sc_no
            space = str(r.get("space") or scene_cfg.get("space") or "")
            music_mode = str(r.get("music_mode") or scene_cfg.get("music_mode") or "")
            ambience = str(r.get("ambience") or scene_cfg.get("ambience") or "")
            parts = [f"S{sc_no}"]
            if r.get("scene_tone") in radio_genre.DIRECTIONS:
                parts.append(radio_genre.DIRECTIONS[r["scene_tone"]].label)
            if space:
                parts.append(space)
            elif ambience and ambience != "none":
                parts.append(ambience)
            if music_mode:
                parts.append(music_mode)
            left_pct = max(0.0, min(96.0, 100.0 * radio_start / total_ms))
            pill_text = " · ".join(parts)
            pill_tip = f"Sahne {sc_no} · {pill_text} ({_fmt_clock(radio_start)})"
            scene_pills.append(
                f'<button type="button" class="tl-pill scene-pill" style="left:{left_pct:.2f}%" '
                f'data-radio-ms="{radio_start}" data-scene="{sc_no}" '
                f'data-space="{h(space)}" data-music-mode="{h(music_mode)}" '
                f'title="{h(pill_tip)}" aria-label="{h(pill_tip)}">{h(pill_text)}</button>'
            )

        before_val = str(r.get("before") or line.get("before") or "none")
        during_val = str(r.get("during") or line.get("during") or "none")
        after_val = str(r.get("after") or line.get("after") or "none")
        draft_lines.append(
            {
                "idx": line_no,
                "scene": sc_no,
                "line": item["scene_line_no"],
                "speaker": str(r["name"]),
                "text": str(line.get("text", "")),
                "before": before_val,
                "during": during_val,
                "after": after_val,
                "can_move": r.get("mode") == "scene" and r.get("space") not in ("telephone", "none"),
            }
        )

    # Build Track 2 (Foley: before / during / after) and Track 3 (Müzik & Esler).
    foley_bars = []
    music_bars = []

    def add_foley(when, cue_name, start_ms, end_ms, line_ref=0, aligned="", timing=""):
        if not cue_name or cue_name == "none":
            return
        if when == "during":
            raw_align = aligned or ("continuous" if cue_name in _DURING_CONT else "valley")
            align_kind = raw_align if raw_align in ("action", "continuous", "valley", "fallback") else "valley"
            align_tr = (
                "hareket" if align_kind == "action" else "sürekli"
                if align_kind == "continuous"
                else ("boşluk hizalı" if align_kind == "valley" else "orta")
            )
            align_tr = {"word": "kelime zamanına göre", "speech": "konuşma ritmine göre"}.get(timing, align_tr)
            cls = f"tl-item tl-foley foley-during aligned-{align_kind}"
            extra = f' data-aligned="{h(raw_align)}"'
            min_w = 0.75 if align_kind == "continuous" else 0.60
            desc = f"Foley (sırasında · {align_tr}): {cue_name}"
        elif when == "before":
            cls = "tl-item tl-foley foley-before"
            extra = ""
            min_w = 0.60
            desc = f"Foley (önce): {cue_name}"
        else:
            cls = "tl-item tl-foley foley-after"
            extra = ""
            min_w = 0.60
            desc = f"Foley (sonra): {cue_name}"
        line_tag = f" · Replik #{line_ref}" if line_ref else ""
        tip = f"{desc}{line_tag} · {_fmt_clock(start_ms)}"
        foley_bars.append(
            f'<button type="button" class="{cls}" style="{span_style(start_ms, end_ms, min_w)}" '
            f'data-radio-ms="{start_ms}" data-when="{h(when)}" data-cue="{h(cue_name)}"{extra} '
            f'title="{h(tip)}" aria-label="{h(tip)}"></button>'
        )

    def add_music_cue(cue_name, start_ms, end_ms, line_ref=0):
        if not cue_name or cue_name == "none":
            return
        cue_token = cue_name if cue_name.replace("_", "").isalnum() else "custom"
        line_tag = f" · Replik #{line_ref}" if line_ref else ""
        tip = f"Müzik vurgusu: {cue_name}{line_tag} · {_fmt_clock(start_ms)}"
        music_bars.append(
            f'<button type="button" class="tl-item tl-music-cue cue-{cue_token}" '
            f'style="{span_style(start_ms, end_ms, 0.70)}" '
            f'data-radio-ms="{start_ms}" data-when="music" data-cue="{h(cue_name)}" '
            f'title="{h(tip)}" aria-label="{h(tip)}"></button>'
        )

    # Derive `before` foley and fallback `music_cue` from rows/lines when not explicitly in timeline["events"].
    for item in enriched:
        r = item["row"]
        line = item["line_obj"]
        lno = item["line_no"]
        r_start = item["radio_start"]
        b_cue = str(r.get("before") or line.get("before") or "none")
        if b_cue != "none" and lno not in explicit_before_lines and not r.get("before_replaced"):
            add_foley("before", b_cue, max(0, r_start - 420), r_start, line_ref=lno)
        m_cue = str(r.get("music_cue") or line.get("music_cue") or "none")
        if m_cue != "none" and (lno, m_cue) not in explicit_music_keys:
            m_dur = 220 if m_cue == "cut_to_silence" else 1400
            add_music_cue(m_cue, r_start, r_start + m_dur, line_ref=lno)

    for ev in raw_events:
        if not isinstance(ev, dict):
            continue
        when = ev.get("when")
        st = int(ev.get("start_ms", 0))
        lref = int(ev.get("line", 0)) if "line" in ev else 0
        if when in ("before", "during", "after"):
            cue_name = str(ev.get("cue") or ev.get(when) or "none")
            if ev.get("prop") and ev.get("action") in radio_prop_steps.LABELS:
                cue_name = radio_prop_steps.LABELS[ev["action"]]
            en = int(ev.get("end_ms", st + 480))
            add_foley(when, cue_name, st, max(st + 80, en), line_ref=lref, aligned=str(ev.get("aligned", "")),
                      timing=str(ev.get("timing", "")))
        elif "before" in ev and ev.get("before") != "none":
            en = int(ev.get("end_ms", st + 420))
            add_foley("before", str(ev["before"]), st, max(st + 80, en), line_ref=lref)
        elif "after" in ev and ev.get("after") != "none":
            en = int(ev.get("end_ms", st + 520))
            add_foley("after", str(ev["after"]), st, max(st + 80, en), line_ref=lref)
        elif when == "music":
            cue_name = str(ev.get("cue") or ev.get("music") or "none")
            default_len = 220 if cue_name == "cut_to_silence" else 1400
            en = int(ev.get("end_ms", st + default_len))
            add_music_cue(cue_name, st, max(st + 100, en), line_ref=lref)
        elif "music" in ev and ev.get("music") in ("intro", "bridge", "outro"):
            mkind = str(ev["music"])
            en = int(ev.get("end_ms", st + 2000))
            mtip = f"Müzik motifi ({mkind}) · {_fmt_clock(st)}"
            music_bars.append(
                f'<button type="button" class="tl-item tl-motif motif-{h(mkind)}" '
                f'style="{span_style(st, max(st + 200, en), 0.80)}" '
                f'data-radio-ms="{st}" data-motif="{h(mkind)}" '
                f'title="{h(mtip)}" aria-label="{h(mtip)}"></button>'
            )

    raw_theme = script.get("theme") or report.get("music") or "dram"
    draft_theme = raw_theme if raw_theme in THEMES and raw_theme != "kapali" else "dram"
    ep_num = str((script.get("episode") or {}).get("number", 1))
    draft_meta = {
        "complete": bool(script.get("complete", False)),
        "theme": draft_theme,
        "adaptation": str(script.get("adaptation") or ""),
        "episode": ep_num,
        "lines": draft_lines,
    }

    line_options = "".join(
        f'<option value="{d["idx"]}">'
        f'S{d["scene"]}·R{d["line"]} (#{d["idx"]}) {h(d["speaker"])}: {h(d["text"][:48])}</option>'
        for d in draft_lines
    )
    motion_opts = '<option value="">— Değiştirme —</option>' + "".join(
        f'<option value="{key}">{h(value)}</option>' for key, value in MOVEMENTS.items()
    )
    before_opts = '<option value="">— Değiştirme —</option>' + "".join(
        f'<option value="{h(e)}">{h(e)}</option>' for e in _BEFORE_OPTIONS
    )
    full_event_opts = '<option value="">— Değiştirme —</option>' + "".join(
        f'<option value="{h(e)}">{h(e)}</option>' for e in EVENTS
    )

    page = """<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>KitapDuy Radyo • Dinleme</title><style>
*{box-sizing:border-box}body{background:#0f2126;color:#fff2d9;margin:0 auto;max-width:860px;padding:38px 16px 70px;font:16px/1.6 system-ui}
h1{font:normal clamp(34px,6vw,54px) Georgia;margin:12px 0}
small,em{color:#efbe76}small{letter-spacing:.13em}p{color:#c9d6db}
header{position:sticky;top:0;background:#0f2126;padding:13px 0;z-index:20;border-bottom:1px solid #224045}
button{cursor:pointer;font:inherit;border:0;color:inherit;background:transparent}
nav button{padding:9px 18px;border:1px solid #56817e;border-radius:30px;font-size:15px}
[aria-pressed=true]{background:#b9e7d4;color:#14312f}audio{margin-top:12px;width:100%;height:43px}
.jump{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:14px;color:#c9d6db;margin-top:6px}
.jump button{background:#1e4146;border-radius:7px;padding:6px 10px}.jump button:hover{background:#2c5960}
.timeline{background:#13292f;border:1px solid #2b4d52;border-radius:12px;padding:12px 14px;margin:14px 0}
.tl-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;font-size:12px;color:#c9d6db;margin-bottom:10px}
.tl-legend{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.tl-key{display:inline-flex;align-items:center;gap:5px}
.tl-dot{width:10px;height:10px;border-radius:3px;display:inline-block}
.dot-narration{background:#d99438}.dot-scene{background:#2d9a90}.dot-inner{background:#875fd6}.dot-overlap{background:#ff6b4a}
.tl-clock{font-variant-numeric:tabular-nums;color:#efbe76;font-weight:600}
.tl-grid{display:grid;grid-template-columns:7.6rem 1fr;gap:8px;align-items:stretch}
.tl-labels{display:grid;grid-template-rows:repeat(3,30px);gap:6px;font-size:12px;color:#a7c4c9}
.tl-labels div{display:flex;align-items:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tl-stage{position:relative;display:grid;grid-template-rows:repeat(3,30px);gap:6px;user-select:none}
.tl-lane{position:relative;background:#0c1b1f;border:1px solid #213e43;border-radius:6px;overflow:hidden;cursor:pointer}
.tl-item,.tl-pill{position:absolute;padding:0;border-radius:4px;transition:filter .12s}
.tl-item:hover,.tl-pill:hover{filter:brightness(1.18);z-index:6}
.tl-voice{top:4px;height:20px;min-width:4px}
.persp-narration{background:#d99438;border:1px solid #f7ca7d}
.persp-scene{background:#2d9a90;border:1px solid #8ae8dc}
.persp-inner{background:#875fd6;border:1px solid #d5c2ff}
.tl-voice.is-overlap{top:9px;height:17px;box-shadow:-2px 0 0 #ff6b4a,inset 3px 0 0 #ff6b4a;z-index:4}
.tl-voice[aria-current=true]{outline:2px solid #fff2d9;outline-offset:1px;z-index:5}
.ov-mark{font-style:normal;font-size:10px;line-height:15px;color:#fff2d9;padding-left:2px;pointer-events:none}
.foley-before{top:3px;height:9px;min-width:5px;background:#cf8d4c;border:1px solid #f5c38e}
.foley-during.aligned-continuous{top:9px;height:11px;min-width:6px;background:repeating-linear-gradient(90deg,#3b7d8c 0 6px,#265763 6px 10px);border:1px solid #8ad7e8}
.foley-during.aligned-valley{top:5px;height:18px;min-width:6px;background:#4fd6b6;border:1px solid #d4fff3;z-index:3}
.foley-during.aligned-fallback{top:8px;height:12px;min-width:5px;background:#3a8985;border:1px dashed #9ee6e1}
.foley-after{top:17px;height:9px;min-width:5px;background:#c96567;border:1px solid #f5b0b2}
.scene-pill{top:2px;height:14px;padding:0 6px;font-size:10px;line-height:12px;border-radius:8px;background:#20454b;border:1px solid #66a3a9;color:#d8f5f0;white-space:nowrap;z-index:3}
.tl-swell{top:17px;height:10px;background:rgba(239,190,118,.22);border:1px dashed #efbe76}
.tl-dip{top:17px;height:10px;background:rgba(109,218,216,.3);border:1px solid #6ddad8}
.tl-motif{top:21px;height:6px;background:rgba(167,231,209,.22);border:1px solid rgba(167,231,209,.4)}
.tl-music-cue{top:10px;height:16px;min-width:6px;z-index:4}
.cue-sting_bridge{background:#e8a838;border:1px solid #ffe09e}
.cue-sting_reveal{background:#eb6aa4;border:1px solid #ffc4df}
.cue-theme_enter{background:#47cf91;border:1px solid #c2ffe2}
.cue-cut_to_silence{background:#ff5c5c;border:1px solid #ffd1d1}
.playhead{position:absolute;top:-2px;bottom:-2px;width:2px;background:#fff2d9;box-shadow:0 0 6px #efbe76;pointer-events:none;z-index:10}
.yapim-helper{background:#13292f;border:1px solid #2b4d52;border-radius:12px;padding:10px 14px;margin:10px 0 18px;font-size:14px}
.yapim-helper summary{cursor:pointer;color:#b9e7d4;font-weight:600}
.speech-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,275px),1fr));gap:12px;margin-top:12px}
.speech-cards section{background:#0f2126;border-radius:8px;padding:12px;overflow-wrap:anywhere}
.speech-cards strong{color:#efbe76;font-size:16px}.speech-cards ul{padding:0;list-style:none;color:#c9d6db;margin:6px 0}
.speech-cards li+li{border-top:1px solid #234047;padding-top:4px;margin-top:4px}
.yapim-helper code{color:#efbe76}
.yapim-body{margin-top:12px;display:grid;gap:10px}
.yapim-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px}
.yapim-body label{display:grid;gap:4px;color:#c9d6db;font-size:13px}
.yapim-body select,.yapim-body input,.yapim-body textarea{width:100%;background:#0c1b1f;color:#fff2d9;border:1px solid #355b60;border-radius:7px;padding:7px 9px;font:13px/1.45 system-ui}
.yapim-body textarea{font-family:ui-monospace,Consolas,monospace;resize:vertical}
.yapim-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.yapim-actions button{background:#1e4146;border:1px solid #4e7b7e;border-radius:7px;padding:6px 12px;font-size:13px}
.yapim-actions button:hover{background:#2c5960}
#draft-status{color:#efbe76;font-size:13px}
.line{display:grid;grid-template-columns:5.2rem 1fr;text-align:left;border-top:1px solid #305053;padding:16px 12px;width:100%;font:19px/1.6 Georgia;overflow-wrap:anywhere}
.line:hover,.line[aria-current=true]{background:#1c4245}.line[hidden]{display:none}
.line b,span,em{font:600 14px system-ui;color:#a7e7d1;display:block}span{color:#e2c48f;font-variant-numeric:tabular-nums}
em:not(:empty){color:#f2bc74;margin-top:8px}
@media(max-width:520px){.line{grid-template-columns:4.2rem 1fr;font-size:17px;padding:13px 6px}nav button{font-size:14px;padding:8px 12px}.tl-grid{grid-template-columns:5.6rem 1fr}.tl-labels{font-size:11px}}
</style><small>KİTAPDUY RADYO TİYATROSU</small>"""
    approximate = (
        " · Yaklaşık başlangıçlar ≈ ile işaretli."
        if any(r.get("boundary") == "tahmini" for r in rows)
        else ""
    )
    page += (
        f"<h1>{h(script['title'])}</h1>"
        f"<p>{len(rows)} replik · Temel kayıtta {len(notes)} dinleme notu{approximate}</p>"
    )
    final = report.get("final_check", {})
    if "review" in final:
        page += (f'<p>Son dinleme · {len(final["findings"])} işaret · '
                 '<a style="color:#b9e7d4" href="ses-kontrol.html">Kontrolü aç</a>')
        if final["review"].get("file"):
            page += (' · <a style="color:#efbe76" href="son-dinleme.mp3" target="_blank" '
                     'rel="noopener">Kısa MP3’ü aç ↗</a>')
        page += '</p>'
    cards = []
    for role in script.get("cast", {}).values():
        if not role or not (traits := radio_habits.describe(role.get("speech"))):
            continue
        items = "".join(f"<li><b>{h(label)}</b> · {h(value)}</li>" for label, value in traits)
        cards.append(f'<section><strong>{h(role["name"])}</strong><ul>{items}</ul></section>')
    if cards:
        page += ('<details class="yapim-helper"><summary>Karakterlerin konuşma alışkanlıkları</summary>'
                 '<div class="speech-cards">' + "".join(cards) + '</div></details>')
    page += """<header><nav><button id="mix" aria-pressed="true">Radyo kurgusu</button> <button id="base" aria-pressed="false">Temel kayıt</button></nav>
<audio controls preload="metadata"></audio><div class="jump">Sıradaki replik"""
    page += "".join(f'<button data-role="{i}">{h(name)}</button>' for i, name in enumerate(actors))
    if notes:
        page += '<button id="next-note">Dinleme notu</button>'
    page += "</div></header>"

    page += (
        '<section class="timeline" aria-label="Çok kanallı görsel zaman çizelgesi">'
        '<div class="tl-head"><div class="tl-legend">'
        '<strong>Zaman Çizelgesi</strong>'
        '<span class="tl-key"><i class="tl-dot dot-narration"></i>Anlatım</span>'
        '<span class="tl-key"><i class="tl-dot dot-scene"></i>Sahne</span>'
        '<span class="tl-key"><i class="tl-dot dot-inner"></i>İç ses</span>'
        '<span class="tl-key"><i class="tl-dot dot-overlap"></i>Söz kesme</span>'
        f'</div><span id="tl-clock" class="tl-clock">00:00 / {_fmt_clock(total_ms)}</span></div>'
        '<div class="tl-grid">'
        '<div class="tl-labels">'
        '<div>Ses &amp; Perspektif</div>'
        '<div>Foley</div>'
        '<div>Müzik &amp; Esler</div>'
        '</div>'
        '<div class="tl-stage" id="tl-stage">'
        f'<div class="tl-lane" data-track="voice">{"".join(voice_bars)}</div>'
        f'<div class="tl-lane" data-track="foley">{"".join(foley_bars)}</div>'
        f'<div class="tl-lane" data-track="music">{"".join(swell_bars)}{"".join(music_bars)}{"".join(scene_pills)}</div>'
        '<div id="playhead" class="playhead" style="left:0%"></div>'
        "</div></div></section>"
    )

    page += (
        '<details class="yapim-helper" id="yapim-helper">'
        "<summary>Stüdyo Notu / <code>.yapim.json</code> Taslağı</summary>"
        '<div class="yapim-body">'
        f'<label>Replik seçimi<select id="draft-line">{line_options}</select></label>'
        '<div class="yapim-grid">'
        f'<label>Önce (before)<select id="draft-before">{before_opts}</select></label>'
        f'<label>Sırasında (during)<select id="draft-during">{full_event_opts}</select></label>'
        f'<label>Sonra (after)<select id="draft-after">{full_event_opts}</select></label>'
        f'<label>Oyuncu hareketi<select id="draft-motion">{motion_opts}</select></label>'
        "</div>"
        '<label>Stüdyo notu (isteğe bağlı)'
        '<input id="draft-note" type="text" maxlength="240" placeholder="Geçiş, vurgu veya efekt notu...">'
        "</label>"
        '<div class="yapim-actions">'
        '<button type="button" id="draft-add">Taslağa ekle / güncelle</button>'
        '<button type="button" id="draft-copy">JSON Kopyala</button>'
        '<button type="button" id="draft-clear">Temizle</button>'
        '<span id="draft-status" role="status" aria-live="polite"></span>'
        "</div>"
        '<textarea id="draft-json" readonly rows="9" spellcheck="false" aria-label=".yapim.json taslağı"></textarea>'
        "</div></details>"
    )

    page += "".join(cues)
    files_json = _safe_json([track("pilot.mp3"), track("radyo.mp3")])
    draft_json = _safe_json(draft_meta)
    gaps = sorted([ev["base_start_ms"], ev["base_end_ms"], ev["start_ms"], ev["end_ms"]]
                  for ev in raw_events if isinstance(ev, dict) and ev.get("when") in ("reply", "bridge"))
    page += f"<script>const lead={int(offset)},totalMs={int(total_ms)},files={files_json},draftMeta={draft_json};"
    page += f"const replyGaps={_safe_json(gaps)};"
    page += """
const audio=document.querySelector('audio'),cues=[...document.querySelectorAll('.line')],voiceBars=[...document.querySelectorAll('.tl-voice')],buttons=['base','mix'].map(k=>document.getElementById(k));
const playhead=document.getElementById('playhead'),tlClock=document.getElementById('tl-clock'),tlStage=document.getElementById('tl-stage');
let mode=1,waiting=false,seek=0,resume=false,rafId=0;
function mapTime(ms,toRadio){
 const a=toRadio?0:2,b=2-a;
 let delta=toRadio?lead:-lead;
 for(const gap of replyGaps){
  if(ms<gap[a])break;
  if(ms<=gap[a+1])return gap[b]+(ms-gap[a])*(gap[b+1]-gap[b])/(gap[a+1]-gap[a]);
  delta=gap[b+1]-gap[a+1];
 }
 return Math.max(0, ms+delta);
}
const start=b=>(mode?mapTime(Number(b.dataset.ms),true):Number(b.dataset.ms))/1000;
const fmt=s=>[Math.floor(s/60),s%60].map(t=>String(Math.max(0,Math.floor(t))).padStart(2,'0')).join(':');
function syncPlayhead(){
 const curSec=waiting?seek:audio.currentTime;
 const radioMs=mode?curSec*1000:mapTime(curSec*1000,true);
 const pct=Math.max(0,Math.min(100,100*radioMs/totalMs));
 playhead.style.left=pct.toFixed(2)+'%';
 const durSec=Number.isFinite(audio.duration)&&audio.duration>0?audio.duration:(totalMs-(mode===1?0:lead))/1000;
 tlClock.textContent=fmt(curSec)+' / '+fmt(durSec);
}
function tick(){
 syncPlayhead();
 if(!audio.paused)rafId=requestAnimationFrame(tick);
}
function mark(){
 const current=cues.filter(b=>start(b)<=audio.currentTime+.005).pop();
 const activeLine=current?current.dataset.line:'';
 cues.forEach(b=>b.setAttribute('aria-current',String(b===current)));
 voiceBars.forEach(b=>b.setAttribute('aria-current',String(b.dataset.line===activeLine)));
 syncPlayhead();
}
function seekToRadioMs(radioMs){
 seek=(mode?radioMs:mapTime(radioMs,false))/1000;
 resume=true;
 if(!waiting){
  audio.currentTime=Number.isFinite(audio.duration)?Math.min(seek,audio.duration):seek;
  audio.play().catch(()=>{});
  mark();
 }
}
function choose(m){
 if(!waiting){seek=audio.currentTime===0||mode===m?audio.currentTime:mapTime(audio.currentTime*1000,m===1)/1000;resume=!audio.paused}
 waiting=true;audio.pause();mode=m;
 buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===m)));
 cues.forEach(b=>{const s=Math.floor(start(b));b.querySelector('time').textContent=fmt(s)});
 audio.onloadedmetadata=()=>{waiting=false;audio.currentTime=Math.min(seek,audio.duration);mark();if(resume)audio.play().catch(()=>{})};
 audio.src=files[m];audio.load();
}
buttons.forEach((b,i)=>b.onclick=()=>{if(mode!==i&&!waiting)choose(i)});
cues.forEach(b=>b.onclick=()=>{seek=start(b);resume=true;selectDraftLine(b.dataset.line);if(!waiting){audio.currentTime=seek;audio.play().catch(()=>{});mark()}});
document.querySelectorAll('.tl-stage [data-radio-ms]').forEach(el=>el.onclick=ev=>{
 ev.stopPropagation();
 if(el.dataset.line)selectDraftLine(el.dataset.line);
 seekToRadioMs(Number(el.dataset.radioMs));
});
document.querySelectorAll('.tl-lane').forEach(lane=>lane.onclick=ev=>{
 const rect=tlStage.getBoundingClientRect();
 if(rect.width>0)seekToRadioMs(Math.max(0,Math.min(1,(ev.clientX-rect.left)/rect.width))*totalMs);
});
document.querySelectorAll('.jump button').forEach(b=>b.onclick=()=>{
 const list=cues.filter(c=>b.id==='next-note'?c.dataset.note==='1':c.dataset.actor===b.dataset.role);
 const t=waiting?seek:audio.currentTime;
 const line=list.find(c=>start(c)>t+.08)||list[0];
 if(!line)return;
 line.click();
 const head=document.querySelector('header').getBoundingClientRect().bottom;
 const box=line.getBoundingClientRect();
 if(box.top<head||box.bottom>innerHeight) window.scrollBy(0,box.top-head-10)
});
audio.addEventListener('timeupdate',mark);
audio.addEventListener('seeked',mark);
audio.addEventListener('play',()=>{cancelAnimationFrame(rafId);rafId=requestAnimationFrame(tick)});
audio.addEventListener('pause',()=>{cancelAnimationFrame(rafId);syncPlayhead()});
const dLine=document.getElementById('draft-line'),dBefore=document.getElementById('draft-before'),dDuring=document.getElementById('draft-during'),dAfter=document.getElementById('draft-after'),dNote=document.getElementById('draft-note'),dOut=document.getElementById('draft-json'),dStatus=document.getElementById('draft-status');
const dMotion=document.getElementById('draft-motion');
const byIdx=Object.fromEntries(draftMeta.lines.map(x=>[String(x.idx),x]));
const savedDrafts=new Map();
function currentEntry(){
 const item=byIdx[dLine.value];
 if(!item)return null;
 const entry={idx:item.idx,scene:item.scene,line:item.line,speaker:item.speaker,text:item.text,before:dBefore.value,during:dDuring.value,after:dAfter.value,note:dNote.value.trim()};
 entry.movement=item.can_move?dMotion.value:'';
 return (entry.before||entry.during||entry.after||entry.movement||entry.note)?entry:null;
}
function renderDraftJson(){
 const merged=new Map(savedDrafts);
 const live=currentEntry();
 if(live)merged.set(String(live.idx),live);
 const events=[],notesList=[];
 [...merged.values()].sort((a,b)=>a.idx-b.idx).forEach(e=>{
  if(e.before||e.during||e.after||e.movement){
   const ev={scene:e.scene,line:e.line};
   if(e.before)ev.before=e.before;
   if(e.during)ev.during=e.during;
   if(e.after)ev.after=e.after;
   if(e.movement)ev.movement=e.movement;
   ev.text=e.text;
   events.push(ev);
  }
  if(e.note)notesList.push({scene:e.scene,line:e.line,character:e.speaker,note:e.note});
 });
 const epObj={events};
 if(notesList.length)epObj.notes=notesList;
 const doc={complete:draftMeta.complete,theme:draftMeta.theme};
 if(draftMeta.adaptation)doc.adaptation=draftMeta.adaptation;
 doc.episodes={[draftMeta.episode]:epObj};
 dOut.value=JSON.stringify(doc,null,2);
}
function loadLineForm(){
 const saved=savedDrafts.get(dLine.value);
 dBefore.value=saved?saved.before:'';
 dDuring.value=saved?saved.during:'';
 dAfter.value=saved?saved.after:'';
 dMotion.disabled=!byIdx[dLine.value]?.can_move;
 dMotion.value=saved?saved.movement:'';
 dNote.value=saved?saved.note:'';
 renderDraftJson();
}
function selectDraftLine(idxStr){
 if(!byIdx[idxStr]||dNote.value.trim()&&!savedDrafts.has(dLine.value))return;
 dLine.value=idxStr;
 loadLineForm();
}
dLine.onchange=loadLineForm;
[dBefore,dDuring,dAfter,dMotion,dNote].forEach(el=>el.oninput=renderDraftJson);
document.getElementById('draft-add').onclick=()=>{
 const live=currentEntry();
 if(live){savedDrafts.set(String(live.idx),live);dStatus.textContent='Replik #'+live.idx+' taslağa eklendi.'}
 else{savedDrafts.delete(dLine.value);dStatus.textContent='Seçili replik taslaktan kaldırıldı.'}
 renderDraftJson();
};
document.getElementById('draft-clear').onclick=()=>{
 savedDrafts.clear();dBefore.value='';dDuring.value='';dAfter.value='';dMotion.value='';dNote.value='';dStatus.textContent='Taslak temizlendi.';renderDraftJson();
};
document.getElementById('draft-copy').onclick=()=>{
 renderDraftJson();
 if(navigator.clipboard&&navigator.clipboard.writeText){
  navigator.clipboard.writeText(dOut.value).then(()=>{dStatus.textContent='JSON panoya kopyalandı.'}).catch(()=>{dOut.select();document.execCommand('copy');dStatus.textContent='JSON seçildi.'});
 }else{dOut.select();document.execCommand('copy');dStatus.textContent='JSON kopyalandı.'}
};
loadLineForm();
choose(1);
</script></html>"""
    (folder / "dinle.html").write_text(page, encoding="utf-8")
