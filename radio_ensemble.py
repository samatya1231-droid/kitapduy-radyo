"""Direct playable actions across an exchange without adding lines, voices or effects."""
from html import escape
import re

from radio_reaction import plain

STYLE = "ensemble-v1"

# The writer chooses an action, never a piece of free-form model instructions.
# The same vocabulary also works for an unambiguous local stage direction.
ACTIONS = {
    "probe": ("Ağzını arıyor", "Cevabı onda ara. Sorunun ucunu açık bırak.", "agzini ara|yokla|bilgi al"),
    "press": ("Üsteliyor", "Bir ayrıntının üstünde dur. Sesi yükseltmeden karşılık iste.", "ustele|sikistir"),
    "dodge": ("Geçiştiriyor", "Soruyu duy, konuşmayı başka yöne çek. Olağan tonunu koru.", "gecistir|konuyu degistir"),
    "defend": ("Kendini savunuyor", "Son sözü dinle. Kendi ritminle karşılık ver, asıl gerekçeyi vurgula.", "kendini savun"),
    "confide": ("İçini açıyor", "Önce söyleyeceklerini tart. Asıl söze gelince doğrudan ona söyle.", "icini ac|dertles"),
    "appeal": ("Destek istiyor", "İsteğini ona ulaştır. Son sözde karşılık bekle.", "destek iste|yardim iste|rica et"),
    "persuade": ("İkna etmeye çalışıyor", "Karşındakine ulaşacak gerekçeyi öne çıkar.", "ikna et|razi et"),
    "offer": ("Bir yol öneriyor", "Çözümü önüne koy. Son sözü ona bırak.", "oner|uzlasma oner|teklif et"),
    "refuse": ("Sınır koyuyor", "Kararını net duyur. Sesini büyütmeden son heceyi tamamla.", "geri cevir|reddet|sinir koy"),
    "accept": ("Kabul ediyor", "Sözü önce tart. Kararın netleşince karşılık ver.", "kabul et|razi ol"),
    "challenge": ("Meydan okuyor", "İtirazını doğrudan ona yönelt. Sonunda yanıtına yer bırak.", "meydan oku|itiraz et"),
    "reassure": ("Güven veriyor", "Nefesini dengede tut. İlk sözü yumuşat, sonunu kararlı bitir.", "guven ver|yatistir"),
    "defuse": ("Gerginliği azaltıyor", "Karşındakinin hızına kapılma. Sesini açmadan gerilimi azalt.", "gerilimi azalt|ortami yumusat"),
    "repair": ("Arayı düzeltiyor", "İlk sözü temkinli ver. Yakınlık için ona yer bırak.", "gonlunu al|barismaya calis"),
    "tease": ("Takılıyor", "Şakayı ona bırak. Gülmeden, son vurguda belli et.", "takil|saka yap"),
    "invite": ("Yakınlık kuruyor", "Onu yanına çağırır gibi açıl. Cevabı için yer bırak.", "davet et|yakinlik kur"),
    "warn": ("Uyarıyor", "Dikkatini çek. Uyarının kilit sözcüğünü kısa ve net ver.", "uyar|ikaz et"),
    "part": ("Vedalaşıyor", "Son sözü ona bırakır gibi yumuşat. Cümleyi tam bitir.", "vedalas|veda et"),
}
GUIDE = (
    "\nHer canlı karşılaşmada kişi karşısındakinden ne istiyor, ne engelliyor, aldığı yanıt neyi değiştiriyor? "
    "Bu soruları metne yazma. Kaynak açıksa amaç veya yöntem değiştiği sözde tek play_action seç. "
    + ", ".join(f"{key}={label.replace('İ', 'i').lower()}" for key, (label, _, _) in ACTIONS.items())
    + ". Sıradan söze, anlatıya ve belirsiz niyete işaret koyma. Aynı yönergeyi tekrarlama. "
    "Başkasını yatıştırırken kendi korkusunu sakladığı açıksa reassure ile birlikte kendi emotion ve "
    "subtext alanlarına fear veya worry yaz. Bunu karşısındakinin fark ettiğini varsayma. Yeni duygu uydurma."
)
_PATTERNS = {key: re.compile(r"\b(?:"+pattern+r")\b") for key, (_, _, pattern) in ACTIONS.items()}
# Public partner action → current intention. A listener never learns a private motive.
_TURNS = {
    ("dodge", "probe"): ("Ayrıntıya dönüyor", "Duyduğun cevabın eksik kalan yerini usulca yokla."),
    ("dodge", "press"): ("Cevabı geri istiyor", "Geçiştirilen noktaya dön. Aynı soruyu yükseltmeden daralt."),
    ("refuse", "persuade"): ("Yeni gerekçe arıyor", "Reddini duy. Diretmeyi bırak, farklı bir gerekçeyle ona ulaş."),
    ("refuse", "offer"): ("Başka yol öneriyor", "İtirazı kabul edip arayı aç. Yeni yolu sakin bir vurguyla sun."),
    ("refuse", "repair"): ("Mesafeye saygı duyuyor", "Mesafesini duy. Zorlamadan, açıkça yaklaş."),
    ("challenge", "defend"): ("İtirazı karşılıyor", "İtirazın ilk etkisini tut. Savunmanı gerekçende sağlamlaştır."),
    ("challenge", "defuse"): ("Tartışmayı yatıştırıyor", "Çıkışının hızını alma. Karşılık verirken gerilimi indir."),
    ("press", "dodge"): ("Baskıyı savuşturuyor", "Baskıyı hisset, bir an tart. Sözü doğal biçimde başka yana çek."),
    ("probe", "confide"): ("Açılmaya karar veriyor", "Soruyu tart. Söze girdiğinde anlatmaya karar vermiş ol."),
    ("confide", "reassure"): ("Derdine karşılık veriyor", "Anlattığını önce içine al. Yakın ve net bir sesle güven ver."),
    ("appeal", "offer"): ("Destek sunuyor", "İsteğini duy. Yapabileceğin kısmı sade ve net söyle."),
    ("offer", "accept"): ("Teklife ısınıyor", "Öneriyi tart. Kabul ederken son sözcükte kesinleş."),
    ("invite", "refuse"): ("Daveti geri çeviriyor", "Daveti duy. İlk sözü yumuşak, kararını net ver."),
    ("repair", "accept"): ("Barışmaya yanaşıyor", "Önce onu dinle. Kabul sözüne gelirken mesafeyi azalt."),
    ("tease", "tease"): ("Şakayı geri veriyor", "Son sözü yakala. Gülmeyi ona bırakıp şakayı geri ver."),
    ("warn", "challenge"): ("Uyarıya karşı çıkıyor", "Uyarı bir an sende kalsın. Sonra karşı çıkışını netleştir."),
    ("part", "part"): ("Vedaya karşılık veriyor", "Onun vedası bir an sende kalsın. Kendi sesinle uğurla."),
}
_AGAIN = {
    "probe": "Soruyu yinelemek yerine eksik noktayı daha yakından yokla.",
    "press": "Üstelemeyi sesine yükleme. Bu kez tek ayrıntıda ısrar et.",
    "appeal": "İlk isteğin ardından bu kez daha yalın ve doğrudan seslen.",
    "persuade": "Önceki vurguyu bırak. Bu kez gerekçeyi onun açısından anlat.",
    "refuse": "Kararını koru. Bu kez kısa ve sakin bitir.",
    "reassure": "Bu kez güveni son vurgudaki kararlılıkla ver.",
}
_MASK = {
    "steady": "Ona güven ver. Kendi kaygın bir solukta sezilsin, son sözü sağlam bitir.",
    "brisk": "Onu sakinleştir. Soluğun başta kısa kalsın, heceleri yutmadan toparlan.",
    "guarded": "Ona sakin bir sesle yaklaş. Kendi korkun arada sezilsin, hemen toparlan.",
}
_SPECIAL = ("face_reaction", "averted_gaze", "projection", "physical_beat", "physical_state", "body_action",
            "focus_word", "word_focus", "emotion_arc", "reply_intent", "notices", "perception", "insight",
            "knowledge", "trust", "trust_change", "hurt", "private_exchange", "listener_beat", "silent_beat",
            "sound_beat", "sound_reply", "sound_support", "sound_settle", "smile_hint", "smile_exchange",
            "intake", "word_reaction", "restart_tone", "turn_return", "phrase_intent",
            "affection", "affection_hint", "reply_preparation", "pace_turn", "concealment", "rethink")
_LOCKS = ("_entrance", "_handoff", "_wait", "_interrupted", "_identity_protected", "_effort", "_breathing",
          "_shared_smile", "_smile", "_rethink", "_sound_settle", "_sound_support", "_reply_shape",
          "_preparing", "_pickup", "_yield_floor", "_influence", "_ambient", "_mixed", "_concealed",
          "_scene_flow")
_EXCLUDE = re.compile(r"\b(?:gibi|rol yap\w*|numara\w*|taklit\w*|yapma|etme|degil|aslinda|"
                      r"kendi kendine|kendine|kendini (?:ikna|teselli|yatistir\w*|sakinlestir\w*)|"
                      r"icinden|ic ses\w*|kendi icinde|mirildan\w*|dusunerek soyle|"
                      r"gercekten degil|sakince degil|bir an sus|fisild\w*|bagir\w*|"
                      r"kandir\w*|alay\w*|ironi\w*|kinaye\w*|sesini degistir\w*|duymadi\w*|"
                      r"bilerek sus\w*|tek nefeste|duygusuz\w*|soguk\w*|mesafeli\w*)\b")


def clean(line):
    """Never accept computed instructions from the writer or infer from the transcript."""
    line.pop("_ensemble", None)
    action = line.get("play_action")
    if (not isinstance(action, str) or action not in ACTIONS or line.get("perspective") != "scene"
            or line.get("action_frame") == "reported"):
        line.pop("play_action", None)


def _intent(line, local):
    tag = line.get("play_action")
    found = [key for key, pattern in _PATTERNS.items() if pattern.search(local)]
    if ((tag and (not isinstance(tag, str) or tag not in ACTIONS)) or len(found) > 1
            or (found and tag and found[0] != tag)):
        return None
    return tag or (found[0] if found else None)


def _address(line, script, members, space, local):
    import radio_address
    import radio_delivery
    import radio_emotion
    import radio_habits
    import radio_turns

    if (line["speaker"] not in members or line.get("perspective", "scene") != "scene"
            or line.get("action_frame") == "reported" or space in ("telephone", "none")
            or line.get("pause_ms", 0) < 0 or radio_emotion._time_cut(line)
            or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))
            or radio_habits.in_disguise(script, line) or radio_delivery.intentional(local)
            or any(p.search(local) for p in (_EXCLUDE, radio_turns.WAIT, radio_turns.CUT, radio_turns.FAST))):
        return
    return radio_address.listener(line, script["cast"], members)


def _mask(line, beat, actor, local):
    """A protective delivery needs the speaker's own documented distress."""
    import radio_emotion
    kind = line.get("undertone") or line.get("subtext")
    hidden = kind in ("fear", "worry") or radio_emotion.MASK.search(local)
    if (not hidden or line.get("emotion") not in ("fear", "worry")
            or beat.get("emotion") not in (None, "fear", "worry") or beat.get("source") == "exchange"
            or kind not in (None, "fear", "worry") or beat.get("stage") in ("peak", "release")
            or line.get("undertone_manner") not in (None, "teselli", "kontrollü", "telaşlı", "tutuk", "keskin")):
        return
    manner = (actor.get("speech") or {}).get("fear")
    if manner in ("telaşlı", "keskin"):
        return "brisk"
    if manner == "tutuk":
        return "guarded"
    return "steady"


def _open(line, turn, beat, mask, action):
    if (any(line.get(key) for key in _SPECIAL) or any(turn.get(key) for key in _LOCKS)
            or line.get("movement") not in (None, "none", "still")
            or any(line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or turn.get("_response") not in (None, "steady") or (turn.get("_response") and action != "reassure")
            or line.get("listening") not in (None, "reassure")
            or (line.get("listening") and action != "reassure")
            or (line.get("rapport") or {}).get("stage") == "reserved" or line.get("held_address")
            or (line.get("text") or "").rstrip().endswith(("—", "…", "..."))):
        return False
    if mask:
        return True
    return (not line.get("subtext") and not line.get("undertone") and not line.get("hesitation_after") and not beat
            and line.get("emotion") in (None, "neutral") and not line.get("emotion_hold")
            and not turn.get("_expressive"))


def _reading(action, mask, heard, again):
    if mask:
        return "Korkusunu saklayıp güven veriyor", _MASK[mask]
    if (heard, action) in _TURNS:
        return _TURNS[heard, action]
    if again and action in _AGAIN:
        return ACTIONS[action][0] + " · Yaklaşım değişiyor", _AGAIN[action]
    return ACTIONS[action][:2]


def direct(takes, scene, script, originals, beats):
    """Plan in scene order. Grouping or re-recording one part must not change a choice."""
    if script.get("ensemble_style") != STYLE:
        return
    import radio_delivery
    import radio_emotion
    import radio_soundscape

    turns = (t for take in takes for t in take.get("turns", [take]))
    members = {t["speaker"] for t in originals if t["speaker"] in script.get("cast", {})
               and t["speaker"] != "N" and t.get("perspective", "scene") == "scene"}
    if len(members) < 2:
        return
    prior = None
    last = {}
    used = set()
    for line, turn, beat in zip(originals, turns, beats, strict=True):
        turn.pop("_ensemble", None)
        actor = line["speaker"]
        space = line.get("space") or scene.get("space")
        local = plain(radio_emotion._parts(line, script)[1])
        partner = _address(line, script, members, space, local)
        if not partner:
            prior = None
            last.clear()
            continue
        # Only the two adjacent speakers know what has just been said.
        linked = prior and prior[:3] == (partner, actor, space) and 0 <= prior[3] <= 700
        if not linked:
            last.clear()
        heard = prior[4] if linked else None
        action = _intent(line, local)
        prior = None
        if not action:
            if (not any(line.get(k) for k in ("sound_beat", "physical_beat", "projection"))
                    and line.get("after", "none") == "none"):
                prior = actor, partner, space, line.get("pause_ms", 0), None
            last.pop(actor, None)
            continue
        mask = _mask(line, beat or {}, script["cast"][actor], local) if action == "reassure" else None
        if not _open(line, turn, beat, mask, action):
            last.pop(actor, None)
            continue
        # An unanswered attempt can motivate a new tactic. Do not read the
        # partner's unspoken intentions or treat a change of subject as defeat.
        again = bool(linked and last.get(actor) == action and heard in ("refuse", "challenge", "dodge", "press"))
        label, cue = _reading(action, mask, heard, again)
        if (actor, partner, cue) in used:
            last.pop(actor, None)
            continue
        duplicate = re.sub(r"^(?:ablana|kardesine|arkadasina|ona|karsindakine) ", "", local)
        direction = radio_delivery.everyday(line, script, cue, serious=action != "tease",
                                             replace_local=bool(_PATTERNS[action].fullmatch(duplicate)))
        if not direction:
            last.pop(actor, None)
            continue
        if script.get("location_style") == radio_soundscape.LOCATION_STYLE:
            direction = radio_soundscape.in_place(dict(turn, direction=direction), line, scene)["direction"]
        turn["direction"] = direction
        if mask:
            turn["_expressive"] = True
        turn["_ensemble"] = dict(action=action, partner=partner, mask=mask, heard=heard, again=again,
                                 reply=bool(linked), label=label, cue=cue)
        used.add((actor, partner, cue))
        # Only the outward act of reassuring can be heard, never the hidden fear.
        prior = actor, partner, space, line.get("pause_ms", 0), action
        last[actor] = action


def freeze(script, scenes):
    """Persist only intentions that survived voice, diction and staging constraints."""
    if script.get("ensemble_style") != STYLE:
        return
    for scene, group in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in group["lines"] for t in take.get("turns", [take]))
        notes = {}
        for i, (line, turn) in enumerate(zip(scene["lines"], turns, strict=True), 1):
            item = turn.get("_ensemble")
            if item and item["cue"] in turn["direction"] and turn["text"] == line["text"]:
                notes[str(i)] = {k: item[k] for k in ("action", "partner", "mask", "heard", "again", "reply")}
        if notes:
            scene["ensemble"] = group["ensemble"] = notes
        else:
            scene.pop("ensemble", None)
            group.pop("ensemble", None)


def mark(script, rows):
    """Resolve only known labels for audition. A note is not proof of the model's performance."""
    if script.get("ensemble_style") != STYLE:
        return
    cursor = iter(rows)
    for scene in script["scenes"]:
        notes = scene.get("ensemble") or {}
        for i, line in enumerate(scene["lines"], 1):
            row = next(cursor)
            row.pop("ensemble", None)
            note = notes.get(str(i)) if isinstance(notes, dict) else None
            if (not isinstance(note, dict) or row.get("mode") != "scene" or row.get("_overlap")
                    or row.get("reply_alignment") == "uncertain" or row.get("action_frame") == "reported"
                    or row.get("name") != line.get("character") or row.get("space") == "telephone"):
                continue
            action, mask, heard = note.get("action"), note.get("mask"), note.get("heard")
            slot = note.get("partner")
            if (not isinstance(slot, str) or slot == line["speaker"] or not script["cast"].get(slot)
                    or not isinstance(action, str) or action not in ACTIONS
                    or (mask is not None and (not isinstance(mask, str) or mask not in _MASK or action != "reassure"))
                    or (heard is not None and (not isinstance(heard, str) or heard not in ACTIONS))):
                continue
            linked = bool(i > 1 and note.get("reply") and scene["lines"][i-2]["speaker"] == slot)
            if heard and (not linked or (rows[row["line"]-2].get("ensemble") or {}).get("action") != heard):
                continue
            label, _ = _reading(action, mask, heard, note.get("again") is True)
            row["ensemble"] = dict(action=action, label=label, partner=script["cast"][slot]["name"],
                                   from_line=row["line"]-1 if linked else None)


def audit(rows):
    """Flag unusually uniform word gaps for audition, never randomize performed timing."""
    from radio_score import SR

    streak, review, measured = [], [], 0
    for i, row in enumerate(rows):
        if i == 0:
            continue
        left = rows[i-1]
        before, after = left.get("_clock"), row.get("_clock")
        if streak and rows[i-2]["name"] != row["name"]:
            streak.clear()
        # Read only the validated word clock. This flags a listening excerpt,
        # never a boundary where an automatic time edit would be safe.
        if (left["scene"] != row["scene"] or left["name"] == row["name"]
                or left.get("space") != row.get("space") or row.get("space") == "telephone"
                or not before or not after or before[-1][-1] != "word" or after[0][-1] != "word"
                or any(t.get("mode") != "scene" or t.get("action_frame") == "reported"
                       or t.get("_overlap") or t.get("_intentional") or t.get("reply_alignment") == "uncertain"
                       or t.get("reaction") or t.get("physical_beat") or t.get("_keep_air")
                       or t.get("handoff") or t.get("entrance") or t.get("sound_support")
                       or any(t.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
                       for t in (left, row))):
            streak.clear()
            continue
        gap = round((after[0][2]-before[-1][3])*1000/SR)
        if not 130 <= gap <= 800:
            streak.clear()
            continue
        measured += 1
        streak.append(gap)
        if len(streak) == 4:
            if max(streak)-min(streak) <= 30:
                review.append(dict(start=rows[i-4]["line"], end=row["line"], gaps_ms=streak.copy()))
                streak.clear()
            else:
                streak.pop(0)
    return dict(directed=sum(bool(r.get("ensemble")) for r in rows), measured=measured, even=review)


def clips(rows, report=None):
    """Audition a change in approach together with the lead-in and the reply."""
    for span in (report or {}).get("even", [])[:4]:
        first, last = rows[span["start"]-1], rows[span["end"]-1]
        values = " · ".join(str(int(t)) for t in span["gaps_ms"])
        yield (f'<article><b>Birbirine yakın dört cevap arası</b><p>{values} ms</p>'
               f'<button data-start="{first["radio_start_ms"]}" data-end="{last["radio_end_ms"]}">'
               'Konuşma ritmini dinle</button></article>')
    selected = [i for i, row in enumerate(rows) if row.get("ensemble")]
    if len(selected) > 12:
        selected = [selected[round(i*(len(selected)-1)/11)] for i in range(12)]
    for i in selected:
        row = rows[i]
        note = row.get("ensemble")
        if not note or not isinstance(row.get("radio_start_ms"), int):
            continue
        start = row["radio_start_ms"]
        end = row["radio_end_ms"]
        if i and note["from_line"] == rows[i-1]["line"] and rows[i-1]["scene"] == row["scene"]:
            start = max(rows[i-1]["radio_start_ms"], start-6500)
        if i+1 < len(rows) and rows[i+1]["scene"] == row["scene"] and rows[i+1]["name"] == note["partner"]:
            end = min(end+4500, rows[i+1]["radio_end_ms"])
        yield (f'<article><b>{escape(row["name"])} → {escape(note["partner"])}</b>'
               f'<p>{escape(note["label"])}</p>'
               f'<button data-start="{max(0, start-120)}" data-end="{end}">Birlikte dinle '
               f'<time>{start//60000:02}:{start//1000%60:02}</time></button></article>')
