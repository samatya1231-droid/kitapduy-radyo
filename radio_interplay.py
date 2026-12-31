"""Play an immediate reaction without turning every short reply into a cut."""
import re

import radio_address
import radio_context
import radio_dialogue
import radio_habits
import radio_rethink
import radio_turns
from radio_reaction import plain, play

STYLE = "interplay-v1"
CONVERSATION_STYLE = "conversation-v1"
INTERRUPTION_STYLE = "interruptions-v1"
SPONTANEOUS_STYLE = "spontaneous-v1"
ANTICIPATION_STYLE = "last-syllable-v1"
OVERLAP_STYLE = "measured-entry-v1"
FLOOR_STYLE = "shared-floor-v1"
SHARED_START_STYLE = "shared-start-v1"
SHARED_START_CUES = ("ayni anda soze gir sozu ona birak", "sozu devral", "dinleyip cevap ver")
ENTRY_MS = {"cut": 30, "protest": 20, "counterpoint": 20, "hurry": 25, "eager": 15}
ENTRY_NOTES = {
    "cut": "Son sözü yakala. İlk heceyi net ver, sonra kendi hızına dön.",
    "hurry": "Tehlikeyi fark edip hemen seslen. Uyarıyı net ver, ardından nefesini toparla.",
    "eager": "Sevincin ilk sözde taşsın. Söze atıl, sonra karşındakinin hızına dön.",
    "protest": "İlk itirazın kendiliğinden çıksın. Açıklarken hızını düşür, heceleri koru.",
}
ENTRY_NOTES["counterpoint"] = ENTRY_NOTES["protest"]
LABELS = {"warning": "Ani uyarı", "objection": "Anlık itiraz", "surprise": "Ani şaşkınlık",
          "take_floor": "Sözünü yarım bırakıp dinleme",
          "ready": "Hazır cevap", "counterpoint": "Son söze karşılık",
          "protest": "Söze atılıp itiraz etme", "eager": "Heyecanla söze katılma", "hurry": "Aceleyle araya girme",
          "cut": "Araya giriş", "stop": "Harekete geçmeden durdurma"}
CUES = {
    "take_floor": "Yarım bıraktığını duy. İlk sözü ona söyle, kendi düşünceni sürdür.",
    "protest": "Son sözü duyar duymaz itiraz et, ilk kelimeyi net söyle ve açıklarken sakinleş.",
    "eager": "Son sözü yakalayıp sevinçle atıl, gülümsemeni sesine taşı ve heceleri açık tut.",
    "hurry": "Vakit dar, son heceyi duyunca gir ve ilk sözü yutmadan karşındakini harekete geçir.",
    "stop": "Sorunun son hecesini duyunca hemen durdur.",
    "warning": "Tehlikeyi fark eder etmez uyar, ilk heceyi yutma.",
    "objection": "İtirazın hazır, ilk sözü net verip açıklarken yumuşa.",
    "surprise": "Son söze şaşırıp hemen sor, ardından cevabı dinle.",
    "cut": "Son heceyi yakala, araya net girip sonra hızını azalt.",
}
# These are *quiet* intervals in a shared take. Never crossfade a joint voice track.
REST_MS = {"warning": 55, "objection": 75, "surprise": 100}
QUICK_MS = {"protest": 75, "eager": 100, "hurry": 65, "ready": 145, "counterpoint": 125, "take_floor": 175}
ENTRY_KINDS = frozenset(QUICK_MS) | {"cut"}
YIELD_CUE = "Son kelimeyi net söyle, sesini uzatmadan sözü ona bırak."
PASS_CUE = "Son heceyi tam söyle. Tempoyu düşürmeden sözü ona bırak."
RELEASE = {
    "take_floor": "Söze girdiğini sez. Son kelimeyi tam söyle, devamından vazgeçip onu dinle.",
    "eager": "Heyecanını fark et. Son heceyi net duyurup ona yer aç.",
}
AFTER_END = {
    "take_floor": CUES["take_floor"],
    "ready": "Sorunun son hecesini duyunca net gir. İlk sözü uzatma.",
    "counterpoint": "Son heceyi duyunca karşılık ver. İlk vurgudan sonra açıl.",
    "protest": "İtirazın hazır. Son heceyi duyunca net gir, sonra yumuşa.",
    "eager": "Sevincini duyur. Son heceyi duyunca coşkuyla, net gir.",
    "hurry": "Telaşını tut. Son heceyi duyunca ilk sözü net ver.",
}
_STOP = re.compile(r"\b(?:itiraz etme|araya girmeden|sozunu bolmeden|lafini kesmeden|"
                   r"bitmesini bekle|dinledikten sonra|acele etmeden|agirdan al|"
                   r"duraksayarak|tereddutle|fisild\w*|aglayarak|nefes\w*|soluklan\w*)\b")
_QUOTE = re.compile(r'[“”"«»]|\b(?:dedi|demişti|diye bağırdı|diye seslendi)\b', re.IGNORECASE)
_FAST = re.compile(r"\b(?:hemen|aninda|birden|hizla|aceleyle|refleksle|panikle|"
                   r"atilarak|tersle|tez canli|itiraz et|itirazla|soze atil)\b")
_BLOCK = re.compile(r"\b(?:sozunu|lafini|cumlesini) (?:yarida )?(?:bol|bolerek|kesip|keserek|kes)\b")
_LET_FINISH = re.compile(r"\b(?:(?:sozunu|lafini|cumlesini) (?:yarida )?(?:bolme|kesme|bolmeden|kesmeden)"
                         r"|araya (?:girme|girmeden)|bitirmesini bekle)\b")
_ASK = re.compile(r"\b[a-z]+(?:ayim|eyim|alim|elim) mi$")
_HALT = re.compile(r"\b(?:durdur|durdurarak|engel ol|onunu kes|hareketini kes)\b")
_THINK = re.compile(r"\b(?:bir an dusun(?:up|erek)?|(?:cevabi|cevabini|yaniti|yanitini) tart"
                    r"|kararini (?:simdi|orada|o anda) ver|kelimelerini sec|tereddutle|kararsizca)\b")
_DECISION = re.compile(r"\b(?:yoksa|sen olsan|siz olsaniz|ne yapalim|hangisini|hangi yolu)\b")
_UNCERTAIN = re.compile(r"^(?:bilmiyorum|bilmem|emin degilim|sanirim|belki|galiba|karar veremedim)\b")
_OPEN = {"ben", "biz", "yani", "sey", "aslinda", "sanirim", "belki"}
_ALARM = re.compile(r"\b(?:telas\w*|tehlike\w*|uyar\w*|koru\w*|panik\w*|acilen|engelle\w*)\b")
_RESERVED = re.compile(r"\b(?:sakin\w*|yavas\w*|alay\w*|saka\w*|durak\w*|bekle|sus\w*|"
                       r"fisild\w*|bagir\w*|haykir\w*|sesini (?:kis|alcalt)\w*|taklit\w*|"
                       r"nefes\w*|soluk\w*|soze atilma\w*|agir agir|es (?:ver|birak)|"
                       r"itiraz etme|hemen (?:girme|cevap verme)|acele etme\w*|"
                       r"heyecanlanma\w*|telaslanma\w*|telas etme\w*|sozunu bitir\w*|"
                       r"son (?:kelimeyi|sozu|heceyi) (?:uzat|vurgula)|aglay\w*|dedi\w*|diye)\b")
_PROTEST = re.compile(r"^(?:hayir|ama|olmaz|yeter|yaniliyorsun(?:uz)?|buna itirazim var|bir dakika)\b")
_START = (
    ("protest", _PROTEST,
     re.compile(r"\b(?:itiraz (?:et|ederek)|itirazla|karsi cik|ofkeyle|kizarak)\b")),
    ("eager", re.compile(r"^(?:harika|yasasin|sonunda|iste bu|muthis|basardik|ne guzel|bulduk|ben de)\b"),
     re.compile(r"\b(?:sevincli|sevincle|heyecanla|coskuyla|sabirsizlikla)\b")),
    ("hurry", re.compile(r"^(?:cabuk|hemen|kos|acele et|dur|cekil|bekle|vakit yok|haydi|hadi|dikkat)\b"),
     re.compile(r"\b(?:aceleyle|acilen|telasla|panikle|vakit dar|alelacele|hizla uyar)\b")),
)


_READY = re.compile(r"\b(?:cevabin hazir|yanitin hazir|son heceyi (?:duyunca|duyar duymaz)|"
                    r"hazircevap|hemen|aninda|heyecanla|coskuyla|sabirsizlikla|"
                    r"itiraz et|karsi cik|sevincle|laf yetistir)\b")
_HOLD_BACK = re.compile(
    r"\b(?:hazir degil\w*|hemen (?:degil|yanitlama|cevaplama)|durup|cevap vermeden once|"
    r"kararsiz\w*|cekin\w*|tereddut\w*|itiraf\w*|dusun\w*|sozu ara|"
    r"mahcup\w*|tedirgin\w*|kork\w*|sitem\w*|kirgin\w*|huzun\w*|"
    r"yutkun\w*|tartarak|bekley\w*|agirlik ver|heyecanlanma\w*)\b")
_DIRECT_ANSWER = re.compile(
    r"^(?:evet|hayir|tabii|elbette|kesinlikle|asla|hazirim|haziriz|tamam|peki|"
    r"varim|variz|olur|olmaz|aynen|dogru|geliyorum|geliyoruz|gidiyoruz)\b")
_REBUTTAL = re.compile(
    r"^(?:tam tersine|asla|yok artik|yanlis|hic de bile|buna katilmiyorum|"
    r"daha baslamadik|o kadar da degil|imkansiz|olur mu hic|hayir)\b")


_TAKE = re.compile(r"\b(?:sozu devral|kestirip at|(?:kisa|homurtu\w*|cevabi) kestir)$")
_JOIN = re.compile(r"\b(?:heyecanla|coskuyla|sevincle|sabirsizlikla) (?:soze katil|soze atil|sozu devral)\b")
_YIELD_VETO = re.compile(r"\b(?:geri cekilme|vazgecme|duraksa\w*|tamamla\w*|ara ver|sozu ara|"
                         r"bekle\w*|tereddut\w*|sonunu getir|dinlemeden|araya girme|kendi kendine|"
                         r"fisild\w*|taklit\w*|sozu birakma|lafini kesme|soluk\w*|nefes\w*)\b")


def _open_turn(a, b, cast, actors, script, *, shared=False):
    """A trailing thought plus a direct intention to enter. Never infer from dots alone."""
    text = a["text"].rstrip()
    tail = re.sub(r"(?:…|\.{3})$", "", text)
    cue, answer = plain(b["direction"]), b["text"].strip()
    single = shared and plain(tail) in {"ben", "ama", "biz", "sen", "fakat", "peki"}
    if (text == tail or tail.rstrip().endswith(("?", "!", ".", "…", "—", "–"))
            or not (single or radio_turns.clear_ending(tail)) or "?" in tail[-36:]
            or not 1 <= len(plain(answer).split()) <= 16 or answer.startswith(("…", "...", "—"))
            or answer.endswith(("…", "...", "—", "–")) or (answer.endswith("?") and not shared)
            or radio_address.listener(a, cast, actors) != b["speaker"]
            or radio_address.listener(b, cast, actors) != a["speaker"]
            or radio_habits.in_disguise(script, a, b)
            or any(_YIELD_VETO.search(plain(t["direction"])) or radio_turns.WAIT.search(plain(t["direction"]))
                   or (t.get("emotion") not in (None, "neutral", "joy")
                       and not (shared and t.get("emotion") == "anger"))
                   or any(t.get(k) for k in ("listening", "subtext", "undertone", "insight", "pace_turn",
                                             "trust", "perception", "turn_return", "emotion_arc", "sound_reply",
                                             "sound_beat", "focus_word", "word_focus", "hesitation_after",
                                             "hurt", "affection", "lingering")) for t in (a, b))):
        return
    if _JOIN.search(cue):
        actor = cast.get(b["speaker"]) or {}
        if (re.match(r"^[^.!?…]{1,55}!", answer) and not _HOLD_BACK.search(cue)
                and radio_habits.surprise(actor) not in ("soğukkanlı", "temkinli")
                and (actor.get("speech") or {}).get("pace") != "ölçülü"):
            return "eager"
        return
    if _TAKE.search(cue) and not re.search(r"\b(?:sozu devralma|istemeden|gonulsuzce)\b", cue):
        return "take_floor"


def _anticipated(a, b, actor, cue, answer):
    """A short, already formed reply needs evidence in both dialogue and direction."""
    text = a["text"].strip()
    if (not _READY.search(cue) or not 1 <= len(answer.split()) <= 9
            or b["text"].rstrip().endswith(("?", "…", "...", "—", "–"))
            or not text.endswith(("?", ".", "!")) or not radio_turns.clear_ending(text.rstrip("?"))
            or re.search(r"[.…!?—–]", text[:-1]) or re.search(r"…|\.{3}|[—–]", b["text"])
            or not 2 <= len(plain(text).split()) <= 14):
        return
    if re.search(r"\b(?:itiraz et|karsi cik|laf yetistir)\b", cue):
        if (_REBUTTAL.search(answer)
                and (actor.get("speech") or {}).get("conflict") not in ("çekinir", "yatıştırır")):
            return "counterpoint"
        return
    if not text.endswith("?"):
        return
    # "Geldin mi?" → "Geldim." Only change the person ending.
    last = [w for w in plain(text).split() if w not in radio_turns.PARTICLES]
    first = answer.split()[0]
    if (_DIRECT_ANSWER.search(answer)
            or (last and len(last[-1]) >= 4 and last[-1].endswith("yor") and first == last[-1]+"um")
            or (last and len(last[-1]) >= 5 and last[-1].endswith(("din", "dun", "tin", "tun"))
                and first == last[-1][:-1]+"m")):
        return "ready"


def _spontaneous(a, b, actor, script):
    """Require both a direct reply and a matching local intention, never punctuation alone."""
    text, answer = a["text"].strip(), plain(b["text"])
    cue = plain(b.get("direction"))
    if (any(t.get("emotion") in ("sorrow", "shame", "doubt")
                   or any(t.get(k) for k in ("listening", "subtext", "undertone", "insight", "pace_turn",
                                             "trust", "perception", "turn_return", "emotion_arc", "sound_reply",
                                             "sound_beat", "focus_word", "hesitation_after")) for t in (a, b))
            or b.get("emotion") == "neutral" or radio_habits.in_disguise(script, a, b)
            or _RESERVED.search(cue) or _RESERVED.search(plain(a.get("direction")))
            or radio_turns.WAIT.search(plain(a.get("direction"))) or _THINK.search(cue)):
        return
    if script.get("anticipation_style") == ANTICIPATION_STYLE:
        if any(_HOLD_BACK.search(plain(t.get("direction"))) or t.get("emotion") in ("fear", "worry")
               or t.get("hurt") or t.get("affection") or t.get("knowledge") or t.get("word_focus")
               for t in (a, b)):
            return
        kind = _anticipated(a, b, actor, cue, answer)
        if kind:
            return kind
    if (not 2 <= len(answer.split()) <= 18
            or not text.endswith((".", "!")) or not radio_turns.clear_ending(text)
            or re.search(r"(?:m[ae](?:m|yiz)?| mi| mu)$", plain(text)) or "?" in text[-20:]):
        return
    habits = actor.get("speech") or {}
    for kind, words, direction in _START:
        if not words.search(answer) or not direction.search(cue):
            continue
        if kind == "protest" and habits.get("conflict") in ("çekinir", "yatıştırır"):
            return
        if kind == "eager" and (radio_habits.surprise(actor) in ("soğukkanlı", "temkinli")
                                or b.get("emotion") in ("anger", "fear", "worry")):
            return
        return kind


def quick_target(kind, actor, pulse, *, anticipate=False):
    """Follow the measured cadence within a narrow, intelligible pause range."""
    pace = ((actor or {}).get("speech") or {}).get("pace")
    shift = {"atik": -10, "ölçülü": 20}.get(pace, 0)
    if pulse is not None:
        shift += round((pulse-200)*.25)
    if anticipate:
        baseline = {"protest": 120, "eager": 135, "hurry": 110}.get(kind, QUICK_MS[kind])
        return max(100, min(200, baseline+shift))
    return max(55, min(135, QUICK_MS[kind]+shift))


def quick_label(info):
    """Distinguish a measured word overlap from a short but separate reply."""
    label = LABELS[info["kind"]]
    if info["status"] == "overlap":
        return f'{label} · Son ünlüde {info["word_overlap_ms"]} ms örtüşme'
    if info["kind"] == "cut":
        return f"{label} · Son hece korundu"
    if info["status"] == "adjusted":
        return f'{label} · Ara {info["recorded_ms"]} ms → {info["final_ms"]} ms'
    return f"{label} · Kayıttaki ara korundu"


def _guard_entry(line):
    cue = plain(line.get("direction"))
    return (_protected(line) or line.get("space") == "none" or _RESERVED.search(cue)
            or _HOLD_BACK.search(cue) or radio_turns.WAIT.search(cue)
            or line.get("emotion") in ("shame", "sorrow", "doubt")
            or any(line.get(k) for k in ("affection", "hurt", "subtext", "undertone", "word_focus",
                                         "focus_word", "listening", "sound_reply", "hesitation_after")))


def mark_entries(local, script, entries, hold, rows, space):
    """An acting decision is only a candidate. The dry recordings have the final veto."""
    if script.get("overlap_style") != OVERLAP_STYLE:
        return
    cast = script.get("cast") or {}
    members = {}
    for i, line in enumerate(local):
        line.pop("_entry_window_ms", None)
        if line.get("speaker") != "N" and line.get("perspective", "scene") == "scene":
            members.setdefault(rows[i]["scene"] if rows else 0, set()).add(line["speaker"])
    last = -5
    for i in range(1, len(local)):
        if rows and rows[i]["scene"] != rows[i-1]["scene"]:
            last = i-5
            continue
        a, b = local[i-1:i+1]
        kind = b.get("_entrance")
        cut = entries[i] == "cut_in"
        if cut:
            # Zero explicitly disables the legacy negative-pause overlap.
            b["_entry_window_ms"] = 0
        if (kind not in ENTRY_MS or hold[i] or i-last < 5 or space in ("telephone", "none")
                or radio_turns.protected(a, b) or _guard_entry(a) or _guard_entry(b)):
            continue
        if not cut and (entries[i] != "pickup" or any(
                entries[j] == "cut_in" and (not rows or rows[j]["scene"] == rows[i]["scene"])
                for j in range(i+1, min(i+5, len(local))))):
            continue
        actors = members[rows[i]["scene"] if rows else 0]
        actor = (cast.get(b["speaker"]) or {}).get("speech") or {}
        text = a["text"].strip()
        ending = plain(text).split()
        cue = plain(b.get("direction"))
        if (not ending or not radio_turns.clear_ending(text) or not ending[-1].endswith(tuple("aeiou"))
                or ending[-1].endswith(("ma", "me")) or ending[-1] in radio_turns.PARTICLES
                or radio_address.listener(a, cast, actors) != b["speaker"]
                or radio_address.listener(b, cast, actors) != a["speaker"]
                or radio_habits.in_disguise(script, a, b) or let_finish(cue)
                or (not cut and actor.get("pace") == "ölçülü")
                or (cut and not b.get("_takeover"))
                or (kind == "counterpoint" and not _PROTEST.search(plain(b["text"])))):
            continue
        b["_entry_window_ms"] = ENTRY_MS[kind]
        last = i


def _urgent_warning(before, reply, cue):
    """A short prohibitive imperative plus evidence of immediate danger, never punctuation alone."""
    if before["text"].rstrip().endswith("?") or not _ALARM.search(cue):
        return False
    first, mark, _ = reply["text"].partition("!")
    if not mark or len(first.split()) > 5 or re.search(r"[.?…]", first):
        return False
    return bool(re.search(r"(?:\b(?:durun|cekilin|kacin|egilin|dikkat|sakin)|\w+m[ae]y[iu]n(?:[iu]z)?)$",
                          plain(first)))


def let_finish(cue):
    return bool(_LET_FINISH.search(cue))


def immediate_cue(script, before, cue):
    """Resolve 'sözünü kesmeden hemen' only for an intact, non-overlapping turn."""
    if (script.get("anticipation_style") != ANTICIPATION_STYLE
            or not 0 <= before["pause_ms"] <= 300 or not before["text"].rstrip().endswith("?")
            or _HOLD_BACK.search(cue) or _RESERVED.search(cue)
            or _BLOCK.search(cue) or radio_turns.CUT.search(cue)):
        return cue
    return re.sub(r"\b(?:sozunu|lafini|cumlesini) (?:kesmeden|bolmeden) (?=hemen |aninda )", "", cue)


def cut_choice(before, answer, cue):
    """Use the same protected word endings and cut budget as explicit interruptions."""
    if _BLOCK.search(cue):
        answer = dict(answer, direction=cue + " sozunu kes")
    return radio_dialogue.entry(before, answer)


def deliberation(before, answer, cue):
    if not before["text"].rstrip().endswith("?") or answer["text"].rstrip().endswith("?"):
        return
    if (_FAST.search(cue) or radio_dialogue._IMMEDIATE.search(cue) or answer.get("sound_reply")
            or answer.get("perception") or answer.get("undertone") or answer.get("insight")
            or answer.get("emotion") not in (None, "doubt", "worry")):
        return
    text = answer["text"].strip()
    parts = re.split(r"…|\.{3}", text)
    deciding = _DECISION.search(plain(before["text"]))
    if len(parts) > 1:
        if (len(parts) == 2 and plain(parts[0]) in _OPEN and len(plain(parts[1]).split()) >= 2
                and (deciding or _THINK.search(cue) or answer.get("emotion") == "doubt")):
            return "hesitate"
        return
    if _THINK.search(cue) or (deciding and _UNCERTAIN.search(plain(text))):
        return "weigh"


def stop(before, answer, cast):
    """A direct stop after an offer, even if there is no exclamation mark."""
    if not (before["text"].rstrip().endswith("?") and _ASK.search(plain(before["text"]))
            and _HALT.search(plain(answer.get("direction")))):
        return False
    first = re.split(r"[.!?…]", answer["text"], 1)[0]
    head, comma, name = first.partition(",")
    if plain(head) not in ("dur", "bekle", "bir dakika", "bir saniye"):
        return False
    if not comma:
        return True
    actor = cast.get(before["speaker"], {}).get("name") or before.get("character")
    return bool(plain(actor) and plain(name) in (plain(actor), plain(actor).split()[0]))


def _attack(before, reply):
    text = reply["text"].strip()
    first = re.split(r"[?!.…]", text, 1)[0]
    if len(first.split()) > 5 or not text[len(first):].startswith(("?", "!")):
        return None
    cue = plain(reply.get("direction"))
    if not _FAST.search(cue) or reply.get("emotion") in ("neutral", "sorrow", "shame", "doubt"):
        return None
    head = plain(first)
    if text[len(first)] == "!" and plain(first.split(",")[0]) in {
            "dur", "cekil", "dikkat", "yapma", "sakin dokunma", "egil", "kos", "kac"}:
        return "warning"
    if head in {"ne", "nasil", "ne diyorsun", "ne diyorsunuz", "gercekten mi", "olamaz"}:
        return "surprise"
    if (head in {"hayir", "yok artik", "olur mu hic", "olur mu oyle sey", "bir dakika",
                 "bir saniye", "hic de bile", "asla", "imkansiz", "yaniliyorsun", "yaniliyorsunuz"}
            and not before["text"].rstrip().endswith("?")):
        return "objection"


def _protected(line):
    return (_QUOTE.search(line["text"]) or line.get("action_frame") == "reported"
            or line.get("space") == "telephone" or line.get("physical_beat")
            or (line.get("projection") or {}).get("kind") in ("call", "far", "room", "approach", "away")
            or line.get("movement") not in (None, "none", "still", "near"))


def plan(local, script, entries, replies, hold, rows, space, beats=None):
    """Only local copies are annotated. Preserve group sizes for inferred attacks."""
    anticipate = script.get("anticipation_style") == ANTICIPATION_STYLE
    frames = list(radio_context.frames({"scenes": [{"lines": local}]})) if rows is None else None
    members = {}
    for i, line in enumerate(local):
        line.pop("_entrance", None)
        line.pop("_quick_edge", None)
        if line["speaker"] != "N" and line.get("perspective", "scene") == "scene":
            members.setdefault(rows[i]["scene"] if rows else 0, set()).add(line["speaker"])
    changes = None
    last = -5
    for i in range(1, len(local)):
        a, b = local[i-1:i+1]
        if rows and rows[i]["scene"] != rows[i-1]["scene"]:
            last = i-5
            continue
        if (hold[i] or not radio_dialogue._pair(a, b)
                or (rows and (rows[i]["name"] == rows[i-1]["name"]
                              or radio_turns.protected(rows[i-1], rows[i])))):
            continue
        cut = entries[i] == "cut_in"
        conversational = script.get("conversation_style") == CONVERSATION_STYLE
        search = conversational and replies[i] and replies[i].kind == "search"
        ready = anticipate and entries[i] == "quick_answer"
        # One long speech can separate two pickups as clearly as several short turns.
        long_turn = (script.get("floor_style") == FLOOR_STYLE and i-last == 2
                     and a["text"].rstrip().endswith(("…", "..."))
                     and len(plain(a["text"]).split()) >= 12)
        if not cut and ((not ready and entries[i] not in (None, "pickup", "press"))
                        or (replies[i] and not search) or (i-last < 3 and not long_turn)):
            continue
        cue = plain(b.get("direction"))
        warning = (not cut and script.get("interruption_style") == INTERRUPTION_STYLE
                   and not let_finish(cue) and _urgent_warning(a, b, cue))
        timing_cue = re.sub(r"\btereddutle\b", "", cue) if conversational and not cut else cue
        if (space == "telephone" or _STOP.search(timing_cue) or _protected(a) or _protected(b)
                or (frames and "reported" in frames[i-1:i+1])
                or (rows and any(r.get("action_frame") == "reported" or r.get("mode") != "scene"
                                 or (r.get("_intentional") and not (warning and r.get("_disguise")))
                                 or r.get("space") == "telephone"
                                 for r in rows[i-1:i+1]))):
            if cut or entries[i] == "pickup" or (conversational and (
                    stop(a, b, script.get("cast") or {}) or deliberation(a, b, cue))):
                entries[i], hold[i] = None, True
            continue
        if cut:
            if script.get("interruption_style") == INTERRUPTION_STYLE:
                actors = members[rows[i]["scene"] if rows else 0]
                if radio_address.listener(a, script.get("cast") or {}, actors) != b["speaker"] or let_finish(cue):
                    entries[i], hold[i] = None, True
                    continue
                # Only an intentional cut on a fading open vowel can share voiced time.
                ending = plain(a["text"])
                if (ending.endswith(("a", "e", "i", "o", "u")) and not ending.endswith(("ma", "me"))
                        and (_BLOCK.search(cue) or radio_turns.CUT.search(cue) or _ALARM.search(cue))):
                    b["_takeover"] = True
            b["_entrance"] = "cut"
            last = i
            continue
        actors = members[rows[i]["scene"] if rows else 0]
        cast = script.get("cast") or {}
        if (conversational and not entries[i] and 0 <= a["pause_ms"] <= 400
                and not let_finish(cue)
                and (not beats or play(a, b, beats[i-1], beats[i]) in (None, "decide"))
                and radio_address.listener(a, cast, actors) == b["speaker"]):
            thought = deliberation(a, b, cue)
            if thought:
                replies[i] = radio_dialogue.Reply(thought, i-1)
                last = i
                continue
            if not search and not _STOP.search(cue) and a["pause_ms"] <= 300 and stop(a, b, cast):
                b["_entrance"], entries[i], last = "stop", "pickup", i
                continue
        if search or _STOP.search(cue):
            continue
        if (script.get("floor_style") == FLOOR_STYLE and anticipate and conversational
                and script.get("spontaneous_style") == SPONTANEOUS_STYLE
                and 0 <= a["pause_ms"] <= 350 and b.get("pause_ms", 0) >= 0
                and not hold[i-1] and entries[i-1] not in ("pickup", "cut_in")
                and (i+1 == len(local) or entries[i+1] != "cut_in")
                and not any((beat or {}).get("source") in ("exchange", "previous_scene", "news")
                            for beat in (beats or [])[i-1:i+1])
                and space != "none" and all(t.get("space") != "none" for t in (a, b))
                and (not rows or (rows[i-1].get("space") == rows[i].get("space") != "none"
                                  and not any(t.get("_overlap") or t.get("reply_alignment") == "uncertain"
                                              for t in rows[i-1:i+1])))):
            shared = (script.get("shared_start_style") == SHARED_START_STYLE and i+1 < len(local)
                      and local[i+1]["speaker"] == a["speaker"]
                      and (not rows or rows[i+1]["scene"] == rows[i]["scene"])
                      and tuple(plain(t["direction"]) for t in local[i-1:i+2]) == SHARED_START_CUES)
            kind = _open_turn(a, b, cast, actors, script, shared=shared)
            if kind:
                b["_entrance"], entries[i], last = kind, "pickup", i
                continue
        if (not 0 <= a["pause_ms"] <= 300 or a["text"].rstrip().endswith(("…", "...", "—", "–"))
                or radio_dialogue.waiting(plain(b["direction"])) or radio_turns.WAIT.search(plain(b["direction"]))):
            continue
        if (script.get("spontaneous_style") == SPONTANEOUS_STYLE
                and script.get("interruption_style") == INTERRUPTION_STYLE
                and space != "none" and not any(t.get("space") == "none" for t in (a, b))
                and (not rows or (rows[i-1].get("space") == rows[i].get("space") != "none"))
                and i-last >= (3 if anticipate else 5) and not hold[i-1] and entries[i-1] not in ("pickup", "cut_in")
                and (i+1 == len(local) or (entries[i+1] != "cut_in" and not replies[i+1]))
                and not any((beat or {}).get("source") in ("news", "exchange", "previous_scene")
                            for beat in (beats or [])[i-1:i+1])
                and not let_finish(cue) and not radio_turns.CUT.search(cue)
                and radio_address.listener(a, cast, actors) == b["speaker"]
                and radio_address.listener(b, cast, actors) == a["speaker"]):
            actor = cast.get(b["speaker"]) or {}
            kind = _spontaneous(a, b, actor, script)
            if kind == "protest" and script.get("concession_style") == radio_rethink.CONCESSION_STYLE:
                # A reflexive “Hayır” must not swallow the change of mind
                # later in the same line. An authored interruption wins above.
                if changes is None:
                    if rows is None:
                        notes = radio_rethink.recalls(script, {"lines": local, "space": space})
                        changes = {j for j, note in notes.items() if note.kind in radio_rethink.CONCESSIONS}
                    else:
                        changes = {j for j, r in enumerate(rows)
                                   if (r.get("rethink") or {}).get("kind") in radio_rethink.CONCESSIONS}
                if i in changes:
                    entries[i] = None
                    continue
            if kind:
                b["_entrance"], entries[i], last = kind, "pickup", i
                if (not anticipate and plain(a["text"]).endswith(("a", "e", "i", "o", "u"))
                        and (actor.get("speech") or {}).get("pace") != "ölçülü"):
                    b["_quick_edge"] = True
                continue
        if ready:
            continue
        kind = _attack(a, b)
        if not kind and warning:
            kind = "warning"
        if not kind:
            continue
        if radio_address.listener(a, script.get("cast") or {}, actors) != b["speaker"]:
            continue
        b["_entrance"], entries[i], last = kind, "pickup", i
