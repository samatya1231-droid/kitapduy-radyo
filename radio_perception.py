"""Let an addressed listener respond to a hint in the immediately preceding turn."""

import re

import radio_address
import radio_context
import radio_dialogue
import radio_emotion
import radio_exchange
import radio_habits
import radio_knowledge
import radio_rethink
import radio_subtext
import radio_turns
from radio_profiles import PERCEPTION_STYLE as STYLE
from radio_reaction import plain, play
from radio_subtext import Reading

HEARD_DENIAL = radio_exchange.HEARD_DENIAL
DOUBT_STYLE = "hidden-doubt-v1"
CHALLENGE_STYLE = "delayed-challenge-v1"
CHALLENGES = {
    "challenge": Reading("Çelişkiyi soruyor",
                         "Önceki sakinliğini koru. Ayrıntıya gelince tonunu netleştir. Soruyu alçak, kararlı bitir.",
                         90, (-.08, .28)),
    "counterfact": Reading("Çelişkiyi ortaya koyuyor",
                           "Sohbet eder gibi gir. Çelişen ayrıntıyı sakin ve kesin söyle. Sonunda sesini yükseltme.",
                           80, (-.08, .18)),
}
HIDDEN_DOUBT = {
    "hidden_doubt": Reading("Kuşkusunu saklıyor",
                            "Sözü tart. Kabul eder gibi başla, son vurguda azıcık kuşku sezilsin. Alay etme.", 75, (0., -.20)),
    "polite_doubt": Reading("Kuşkusunu nezaketle örtüyor",
                            "İlk sözde kuşkun bir an duyulsun. Nezaketini koru, kendi ritmine dön. Alay etme.", 60, (-.18, 0.)),
}
DOUBT_READINGS = {**HIDDEN_DOUBT, **CHALLENGES}
GUARD_STYLE = "questioned-v1"
EXPOSURE_STYLE = "denial-evidence-v1"
EXPOSED = {
    "relent": Reading("Yakalandığını anladı, savunmayı bıraktı",
                      "İlk söze hafif tutuk gir. Savunmayı bırakırken sesin gevşesin, son hece açık kalsın.",
                      125, (-.45, -.1)),
    "resist": Reading("Yakalandığını anladı, direnmeyi sürdürdü",
                      "İlk sözde güvenin bir an sarsılsın. Hemen toparlan, sesini yükseltmeden son vurguyu sıkı tut.",
                      80, (-.35, .25)),
}
GUARDED = {
    "guarded_reply": Reading("Kuşkuyu sezdi, toparlandı",
                             "Kuşkuyu duy. İlk sözde hafif geril, sonra toparlanıp kendi tonuna dön.", 80, (.3, 0.)),
    "hesitant_reply": Reading("Önce çekindi, toparlandı",
                              "Kuşkuyu duy. İlk sözde hafif çekin, sonra sesini kısmadan toparlan.", 105, (-.35, 0.)),
    "firm_reply": Reading("Savunmaya geçti, sakinleşti",
                          "Kuşkuyu duy. İlk vurguyu biraz sıkı tut, sesini yükseltmeden gevşe.", 55, (.4, 0.)),
    "calming_reply": Reading("Gerildi, sonra yatıştırdı",
                             "Kuşkuyu duy. Önce hafif geril, sonra yatıştırırken kendi tonuna dön.", 75, (-.2, 0.)),
}
_BY_CONFLICT = {"çekinir": "hesitant_reply", "kendini savunur": "firm_reply", "yatıştırır": "calming_reply"}
UNSAID_STYLE = "heard-unsaid-v1"
UNSAID = {
    "invite": Reading("Yarım kalan sözü sezdi, dinlemeye hazır",
                      "Yarım kalan sözü sez. Önce merak ve hafif kaygı duyulsun, sonra sesinle güven ver.", 80, (-.35, .1)),
    "ask_gently": Reading("Yarım kalan sözü merak etti",
                          "Yarım kalan sözü merak et. Hafif kaygıyla sor, cevaba zorlama.", 65, (.15, -.35)),
    "let_go": Reading("Tereddüdü fark etti, üstelemedi",
                      "Söylemekten vazgeçtiğini sez. Merakını tut, son sözü yumuşak bırak.", 100, (-.15, -.35)),
}
WITHDRAWALS = (*radio_rethink.REDIRECTS, "withdraw", "farewell")
READINGS = {
    **DOUBT_READINGS,
    **EXPOSED,
    **UNSAID,
    **GUARDED,
    HEARD_DENIAL: Reading("Tereddüdü sezdi",
                          "O duraksamayı duy. Soruyu hafif kuşkuyla aç, suçlamadan bitir.", 95, (-.3, .25)),
    "probe": Reading("Tereddüdü yokluyor", "Bir an tart. Hafif kuşkuyla sor, cevabı bekle.", 105, (-.4, .4)),
    "verify": Reading("Sözü sınamak istiyor", "Kuşkunu hafif tut. Tek bir ayrıntıyı yokla.", 85, (.2, -.4)),
    "comfort": Reading("Destek veriyor", "Yumuşak gir. Son sözünle güven ver.", 70, (-.55, .25)),
    "tact": Reading("Üstelemiyor", "Anladığını belli belirsiz sezdir. Son vurguyu bırak.", 135, (.1, -.6)),
}
_CHECK = re.compile(r"(?:gercekten |sahi )?(?:iyi mi(?:sin|siniz)|emin mi(?:sin|siniz)|"
                    r"bir seyin(?:iz)? mi var|(?:benden |bizden )?bir sey mi sakliyor(?:sun|sunuz)|"
                    r"sesin(?:iz)? neden titriyor)")
_SUPPORT = {"istersen konusabiliriz", "isterseniz konusabiliriz", "yanindayim", "yaninizdayim",
            "anlatmak ister misin", "anlatmak ister misiniz", "yaninda kalayim mi", "yalniz degilsin"}
_TACT = {"ustelemeyecegim", "peki sormuyorum", "sormayacagim",
         "anlatmak zorunda degilsin", "anlatmak zorunda degilsiniz", "istersen burada birakalim"}
_OVERRIDE = re.compile(r"\b(?:fark etme\w*|sezme\w*|anlamadan|suphelenme\w*|kuskulanma\w*|"
                       r"oldugu gibi inan|hic suphe\w*|hic kusku\w*|aldir\w*|konuyu degistir|"
                       r"sezdirme|aldan\w*|inanarak|kuskusuz|suphesiz|inanmis|farkina varma\w*|"
                       r"duygusuz|tekduze|duz oku|tonunu degistirme|tereddutsuz|es ver|es birak|"
                       r"bekle|duraksama\w*|soluksuz|tek nefeste|alay\w*|saka\w*|sert\w*|ofke\w*|"
                       r"fisil\w*|bagir\w*|haykir\w*|hickir\w*|taklit et|sesini degistir)\b")


_CONTRADICTION = re.compile(
    r"(?:(?:oyleyse|o halde|o zaman|madem oyle|bilmiyorsan|hatirlamiyorsan|gormediysen) "
    r"(?:\w+ ){0,7}(?:neden|niye|nasil|nereden|nerden) (?:\w+ ){0,4}"
    r"(?:sende|sizde|senin|sizin|sana|size|biliyorsun(?:uz)?|acikliyorsun(?:uz)?|"
    r"anladin(?:iz)?|buldun(?:uz)?|aldin(?:iz)?|gordun(?:uz)?|duydun(?:uz)?|"
    r"susuyorsun(?:uz)?|sakliyorsun(?:uz)?|duraksadin(?:iz)?)|"
    r"(?:peki )?(?:neden|niye) (?:bir an )?(?:duraksadin(?:iz)?|tereddut ettin(?:iz)?))")
_DISMISS = re.compile(r"\b(?:inan|inanmis gibi|ikna ol\w*|kusku duyma\w*|suphe duyma\w*|"
                      r"sorgulama\w*|sucla\w*|hesap sor\w*|baski kur\w*|sikistir\w*|"
                      r"duraksamayi duyma\w*|tereddudu duyma\w*)\b")
_DEFENCE = re.compile(
    r"(?:hayir |lutfen |dur |sadece )?(?:(?:sana |size )?(?:(?:her seyi|bunu) )?"
    r"(?:anlatacagim|anlatayim|aciklayacagim|aciklayabilirim|aciklayayim)|"
    r"beni (?:bir )?dinle(?:yin)?|beni yanlis anladi(?:n|niz)|(?:bunu )?ben yapmadim|"
    r"(?:bu )?benim sucum degil|(?:o )?ben degildim|(?:sandigin|sandiginiz) gibi degil)")
_UNMOVED = re.compile(r"\b(?:umursama\w*|etkilenme\w*|sogukkanli\w*|rahat\w*|gerilme\w*|"
                      r"savunma\w* gecme\w*|kendini savunma\w*|itiraf et|sakin kal|hic bozma\w*)\b")
_HOLD_TONE = re.compile(r"\b(?:sesini degistirme\w*|(?:ses )?tonunu (?:koru|bozma\w*)|"
                        r"ayni tonla|hic belli etme\w*|hic istifini bozma\w*)\b")


def _words(line, speaker):
    """Strip only a verified form of address, never qualifiers in the sentence."""
    parts = line["text"].strip(".?!… ").split(",")
    if len(parts) == 2:
        names = {plain(n) for n in (speaker["name"], *speaker.get("aliases", []))}
        for i, part in enumerate(parts):
            if re.sub(r" (?:bey|hanim|efendi|pasa)$", "", plain(part)) in names:
                return plain(parts[1-i])
    return plain(line["text"])


def _intent(line, speaker, hidden):
    requested = line.get("notices")
    if requested == "miss":
        return None
    question = line["text"].rstrip().endswith("?")
    words = _words(line, speaker)
    # With no writer signal, require a direct check or a clear offer of support.
    if not requested:
        if question and _CHECK.fullmatch(words):
            requested = "probe"
        elif words in _SUPPORT:
            requested = "comfort"
        elif not question and words in _TACT:
            requested = "tact"
    if requested == "probe" and question:
        return "verify" if hidden == "deception" else "probe"
    if requested == "comfort" and hidden in ("fear", "sorrow", "shame", "worry"):
        return "comfort"
    if requested == "tact" and not question:
        return "tact"
    return None


def _follow_up(script, scene, i, source):
    """Require the original questioner, a verified denial and an actual follow-up."""
    a, b = scene["lines"][i-1:i+1]
    note = a["concealment"]
    if (script.get("conceal_style") != radio_subtext.CONCEAL_STYLE
            or a.get("undertone") != "deception" or a.get("undertone_manner") != radio_subtext.CONCEALED
            or note.get("source") != source-1 or any(t.get("action_frame") == "reported" for t in (a, b))
            or scene["lines"][i-2].get("speaker") != b.get("speaker")
            or note.get("listener") != (script["cast"].get(b.get("speaker")) or {}).get("name")
            or b.get("notices") not in (None, "probe") or b["text"].count("?") != 1
            or not b["text"].rstrip().endswith("?") or radio_habits.in_disguise(script, a, b)
            or any(b.get(k) for k in ("trust", "trust_change", "word_reaction", "affection_hint", "physical_beat"))
            or _DISMISS.search(plain(radio_emotion._parts(b, script)[1]))):
        return False
    words = _words(b, script["cast"][a["speaker"]])
    return bool(b.get("notices") == "probe" or _CHECK.fullmatch(words) or _CONTRADICTION.fullmatch(words))


def _pair(a, b, cast, members, beat):
    if (not radio_dialogue._pair(a, b) or b.get("undertone") or b.get("subtext")
            or b.get("trust", {}).get("event") or b.get("insight", {}).get("kind") not in (None, "curious", "theory")
            or b.get("emotion") not in (None, "worry", "doubt")
            or (beat and (beat["emotion"] not in ("worry", "doubt") or beat["stage"] != "begin"))
            or a["text"].rstrip().endswith(("…", "...", "–", "—"))
            or radio_emotion._time_cut(b) or "!" in b["text"]):
        return False
    for line, other in ((a, b), (b, a)):
        cue = radio_exchange.entry_cue(line, plain(line["direction"]))
        if (line["action_frame"] != "present" or line.get("space") == "telephone" or line["pause_ms"] < 0
                or radio_address._QUOTED.search(line["text"]) or radio_address._REPORT.search(plain(line["text"]))
                or _OVERRIDE.search(cue) or radio_turns.CUT.search(cue) or radio_turns.WAIT.search(cue)
                or radio_address.listener(line, cast, members) != other["speaker"]):
            return False
    return not radio_turns.FAST.search(plain(b["direction"]))


_ACK = r"(?:anliyorum|anladim|peki(?: pekala)?|pekala|demek oyle|tamam|tabii|elbette|olur)"
_COURTESY = r"(?:efendim|buyur(?:un)?|devam et|devam edin|seni dinliyorum|sizi dinliyorum|tesekkur ederim)"
_RESERVED = re.compile(rf"(?:(?:{_ACK}) )?{_COURTESY}")
_ACCEPTED = re.compile(_ACK)
_BELIEF = re.compile(r"\b(?:guven\w*|icten\w*|samimi\w*|inan\w*|ikna\w*|kuskulan|sorgula\w*|"
                     r"kabullen\w*|onayla\w*|tehdit\w*|kucumse\w*|imayla|kinaye\w*|ironik\w*)\b")


def _hidden_doubt(script, a, b, members, beat):
    """A listener can doubt an honest statement. Never infer doubt from the statement itself."""
    if (b.get("notices") != "hidden_doubt" or not _pair(a, b, script["cast"], members, beat)
            or radio_habits.in_disguise(script, a, b) or radio_emotion._time_cut(a)
            or re.search(r"[?!…—–]|\.{2,}", a["text"] + " " + b["text"])
            or (a.get("insight") or {}).get("kind") == "tell"
            or len(plain(a["text"]).split()) < 2 or _BELIEF.search(plain(b["direction"]))
            or _DISMISS.search(plain(b["direction"]))
            or any(b.get(k) for k in ("knowledge", "insight", "trust_change", "exposure", "word_reaction",
                                      "reply_intent", "affection_hint", "physical_beat", "privacy", "listener_beat",
                                      "sound_change", "emotion_arc", "restart_tone", "focus_word"))):
        return None
    words = _words(b, script["cast"][a["speaker"]])
    if _RESERVED.fullmatch(words):
        return "polite_doubt"
    if _ACCEPTED.fullmatch(words):
        return "hidden_doubt"


_CHALLENGE_QUESTION = re.compile(r"\b(?:neden|niye|nasil|nerede\w*|nereden|kim|ne (?:ariyor\w*|isi|oldu))\b")
_COUNTERFACT = re.compile(r"\b(?:oysa|oysaki|halbuki|ama|fakat|gelgelelim)\b")


def _challenge(script, scene, lines, i, first, members, beats, entries, waits):
    """Tie an explicit contradiction to an earlier guarded answer, never to future evidence."""
    answer = lines[i]
    hint = answer.get("contradiction_word")
    detail = plain(hint) if isinstance(hint, str) and hint.isalpha() else ""
    if (not re.fullmatch("[a-z]{3,30}", detail) or detail in radio_rethink._GENERIC
            or any(answer.get(k) for k in ("knowledge", "notices", "insight", "exposure", "word_reaction",
                                            "trust_change", "reply_intent", "focus_word", "physical_beat",
                                            "privacy", "affection_hint", "emotion_arc", "listener_beat"))
            or not _pair(lines[i-1], answer, script["cast"], members, beats[i])
            or _DISMISS.search(plain(answer["direction"])) or _BELIEF.search(plain(answer["direction"]))):
        return None
    text = answer["text"].strip()
    if text.endswith("?") and text.count("?") == 1 and _CHALLENGE_QUESTION.search(plain(text)):
        kind = "challenge"
    elif "?" not in text and _COUNTERFACT.search(plain(text)):
        kind = "counterfact"
    else:
        return None
    # The claim and the later question may use different Turkish case endings.
    def matches(line):
        return sum(radio_rethink._same_noun(detail, w) for w in plain(line["text"]).split()) == 1

    for delay in (2, 4):
        start = i-delay-1
        if start < 0:
            continue
        setup = scene["lines"][start+1].get("perception") or {}
        if setup.get("kind") not in HIDDEN_DOUBT or setup.get("source") != first+start+1:
            continue
        chain = lines[start:i+1]
        if (not matches(chain[0]) or not matches(answer)
                or any(entries[start:i+1]) or any(waits[start:i+1])
                or radio_habits.in_disguise(script, *chain)
                or any(t.get("speaker") != chain[j % 2]["speaker"] or radio_emotion._time_cut(t)
                       or t.get("action_frame") != "present" or t.get("space") == "telephone"
                       or t.get("pause_ms", 0) < 0 or radio_address._QUOTED.search(t["text"])
                       or radio_address._REPORT.search(plain(t["text"]))
                       or radio_address.listener(t, script["cast"], members) != chain[1 - (j % 2)]["speaker"]
                       for j, t in enumerate(chain))
                or any(not radio_dialogue._pair(left, right) for left, right in zip(chain, chain[1:]))
                or any(t.get("notices") or t.get("knowledge") or t.get("contradiction_word")
                       or t.get("trust_change") or _OVERRIDE.search(plain(t["direction"]))
                       for t in chain[2:-1])):
            continue
        return dict(kind=kind, source=first+i, claim=first+start+1, delay=delay, setup=setup["kind"])


def doubt_played(mark, earlier):
    delay = mark.get("delay")
    return (delay in (2, 4) and len(earlier) > delay and mark.get("setup") in HIDDEN_DOUBT
            and earlier[-delay].get("_hidden_doubt") == mark["setup"])


def _guarded_reply(script, question, answer, members, beat):
    """Only a direct defence or explanation, never an inference of guilt."""
    cast = script["cast"]
    if (any(answer.get(k) for k in ("notices", "knowledge", "insight", "trust", "trust_change",
                                    "word_reaction", "affection_hint", "physical_beat", "listening"))
            or radio_habits.in_disguise(script, question, answer)
            or not _pair(dict(question, action_frame="present"), answer, cast, members, beat)):
        return None
    cue = plain(answer["direction"])
    if _UNMOVED.search(cue) or answer["text"].rstrip().endswith(("…", "...", "—", "–")):
        return None
    # A short request may precede the explanation. Don't match a fragment
    # inside a longer thought, quotation or conditional.
    thoughts = [t for t in re.split(r"[.!?…]+", answer["text"]) if t.strip()]
    if not thoughts or len(thoughts) > 2:
        return None
    words = _words(dict(answer, text=thoughts[-1]), cast[question["speaker"]])
    explicit = re.search(r"\bsorgulandigini sez\b", cue) and len(words.split()) >= 2
    if not explicit and ("?" in answer["text"] or not _DEFENCE.fullmatch(words)):
        return None
    habits = radio_habits.clean(cast[answer["speaker"]].get("speech"))
    return _BY_CONFLICT.get(habits.get("conflict"), "guarded_reply")


_ASK_AGAIN = re.compile(
    r"(?:(?:bana )?(?:ne (?:diyecek|soyleyecek|anlatacak)ti(?:n|niz)|ne diyordu(?:n|nuz))|"
    r"(?:bir sey mi (?:soyleyecek|diyecek|anlatacak)ti(?:n|niz))|"
    r"(?:neden|niye) (?:sustu(?:n|nuz)|vazgecti(?:n|niz)))")
_INVITE = re.compile(r"(?:(?:ben |hala )?(?:seni|sizi) dinliyorum|dinliyorum|"
                     r"(?:istersen|isterseniz) (?:bana )?anlatabilir(?:sin|siniz)|"
                     r"hazir (?:oldugunda|oldugunuzda) (?:buradayim|dinlerim))")
_PRESSURE = re.compile(r"\b(?:israr et\w*|ustele|sorgula\w*|hesap sor\w*|baski kur\w*|zorla|"
                       r"umursama\w*|farkina varma\w*|tepkisiz\w*|sikistir\w*|sucla\w*|"
                       r"itiraf et\w*|yalan\w*|sakliyor\w*|soyle artik|mecbur\w*)\b")


def _notice_unsaid(script, a, b, members, beat):
    """Recognise an invitation, a gentle question or a deliberate decision to let it go."""
    requested = b.get("notices")
    if (requested == "miss" or not re.search(r"…|\.{3}|[—–]", a["text"])
            or any(t.get("speaker") not in members for t in (a, b))
            or radio_habits.in_disguise(script, a, b)
            or any(t.get(k) for t in (a, b) for k in ("knowledge", "insight", "trust", "trust_change",
                "word_reaction", "affection_hint", "hurt", "physical_beat", "pace_turn", "listening",
                "projection", "sound_reply", "sound_beat", "emotion_arc", "subtext", "undertone"))):
        return
    cue = plain(a["direction"])
    choice = (radio_rethink.identify(a["text"], cue)
              or radio_rethink.farewell(script, a["text"], cue, a["speaker"])
              or radio_rethink.redirect(a["text"], cue, radio_rethink.restart(script, a)))
    if not choice or choice[0] not in WITHDRAWALS:
        return
    # Only the first speaker's writer tag authorises changing the subject.
    source = dict(a, direction=cue.replace(plain(radio_rethink.REDIRECT_NOTE), ""))
    if not _pair(source, b, script["cast"], members, beat):
        return
    text = b["text"].strip()
    if (_PRESSURE.search(plain(b["direction"])+" "+plain(text))
            or text.endswith(("…", "...", "—", "–")) or text.count("?") > 1):
        return
    words = _words(b, script["cast"][a["speaker"]])
    tail = plain(re.split(r"[.]", text.rstrip(". "))[-1])
    if "?" not in text and (words in _TACT or tail in _TACT):
        kind = "let_go"
    elif words in _SUPPORT or _INVITE.fullmatch(words) or _INVITE.fullmatch(tail):
        kind = "invite"
    elif text.endswith("?") and (_ASK_AGAIN.fullmatch(words) or _CHECK.fullmatch(words)):
        kind = "ask_gently"
    elif requested == "probe" and text.endswith("?"):
        kind = "ask_gently"
    elif requested == "comfort":
        kind = "invite"
    elif requested == "tact" and "?" not in text:
        kind = "let_go"
    else:
        return
    if requested in (None, {"invite": "comfort", "ask_gently": "probe", "let_go": "tact"}[kind]):
        return kind


def _exposure(script, scene, lines, i, first, members, beats):
    """A denial followed by addressed evidence, optionally with a probe and defence in between."""
    proof, reply = lines[i-1:i+1]
    kind = reply.get("exposure")
    if (not isinstance(kind, str) or kind not in EXPOSED or script.get("exposure_style") != EXPOSURE_STYLE
            or script.get("conceal_style") != radio_subtext.CONCEAL_STYLE
            or script.get("knowledge_style") != radio_knowledge.STYLE):
        return None
    source = first+i
    prior = scene["lines"][i-2].get("perception") or {}
    guarded = prior.get("kind") in GUARDED and prior.get("source") == source-2
    start = i - (5 if guarded else 3)
    if start < 0:
        return None
    question, denial = lines[start:start+2]
    hidden = denial.get("concealment") or {}
    asked = question.get("insight") or {}
    told = proof.get("insight") or {}
    # Never infer exposure from a question, a second subject or a third party.
    if (hidden.get("source") != first+start+1 or asked.get("kind") != "curious"
            or question["speaker"] != proof["speaker"] or denial["speaker"] != reply["speaker"]
            or (proof.get("knowledge") or {}).get("event") != "reveal"
            or told.get("kind") != "tell" or told.get("topic") != asked.get("topic")
            or told.get("listener") != script["cast"][reply["speaker"]]["name"]
            or not radio_knowledge.reading(proof, script, beats[i-1])):
        return None
    cue = plain(reply["direction"])
    if (not _pair(proof, reply, script["cast"], members, beats[i])
            or radio_turns.protected(lines[i-2], proof) or radio_emotion._time_cut(proof)
            or radio_habits.in_disguise(script, proof, reply)
            or any(t.get(k) for t in (proof, reply) for k in (
                "notices", "trust", "trust_change", "word_reaction", "affection_hint", "physical_beat",
                "reply_intent", "smile_hint", "smile_exchange", "emotion_arc", "physical_state"))
            or reply.get("knowledge") or reply.get("insight") or "?" in reply["text"]
            or reply["text"].rstrip().endswith(("…", "...", "—", "–"))
            or _UNMOVED.search(cue) or _HOLD_TONE.search(cue)):
        return None
    return {"kind": kind, "source": source, "guarded": guarded}


def enacted(mark, earlier):
    """Do not play a payoff when the direction for its setup was displaced."""
    if mark.get("guarded"):
        return (len(earlier) >= 4 and bool(earlier[-4].get("_concealed"))
                and bool(earlier[-3].get("_heard_denial")) and bool(earlier[-2].get("_guarded_reply")))
    return len(earlier) >= 2 and bool(earlier[-2].get("_concealed"))


def _responses(lines, replies, beats):
    for j, reply in enumerate(replies):
        if reply:
            yield reply.kind
        elif j:
            yield play(lines[j-1], lines[j], beats[j-1], beats[j])
        else:
            yield None


def prepare(script, *, planner, sources=None):
    """Freeze a local acting choice after the story, trust and knowledge passes."""
    if script.get("perception_style") != STYLE or script.get("subtext_style") != radio_subtext.STYLE:
        return
    cast = script["cast"]
    frames = radio_context.frames(script)
    count = 0
    for scene, beats in zip(script["scenes"], planner(script), strict=True):
        if sources is None:
            for line in scene["lines"]:
                line.pop("perception", None)
        lines = [dict(t, action_frame=next(frames)) for t in scene["lines"]]
        first = count
        count += len(lines)
        unsaid = (sources is None and script.get("unsaid_style") == UNSAID_STYLE
                  and script.get("redirect_style") == radio_rethink.REDIRECT_STYLE
                  and script.get("rethink_style") == radio_rethink.STYLE
                  and any(re.search(r"…|\.{3}|[—–]", t["text"]) for t in lines))
        doubt = (sources is None and script.get("hidden_doubt_style") == DOUBT_STYLE
                 and any(t.get("notices") == "hidden_doubt" for t in lines))
        if scene.get("space") == "telephone" or not (unsaid or doubt or any(t.get("undertone") for t in lines)):
            continue
        members = {t["speaker"] for t in lines if t.get("speaker") in cast and t.get("perspective", "scene") == "scene"}
        # Only the vocal exchange is live. Keep the alibi's reported frame
        # for foley and every other acting pass.
        candidates = set()
        if sources is None:
            for i in range(2, len(lines)):
                if lines[i-1].get("concealment") and _follow_up(script, scene, i, first+i):
                    candidates.add(i)
                    lines[i]["perception"] = {"kind": HEARD_DENIAL, "source": first+i}
        local, replies, entries, waits = radio_exchange.score(lines, beats, script)

        responses = list(_responses(local, replies, beats))
        noticed = set()
        reserved = set()
        challenged = set()
        for i in range(1, len(lines)):
            a, b = local[i-1:i+1]
            if (doubt and i >= 3 and script.get("challenge_style") == CHALLENGE_STYLE
                    and b.get("contradiction_word") and responses[i] in (None, "check", "probe", "steady")
                    and not (i+1 < len(lines) and entries[i+1] == "cut_in")):
                mark = _challenge(script, scene, local, i, first, members, beats, entries, waits)
                if mark and mark["claim"] not in challenged:
                    scene["lines"][i]["perception"] = mark
                    challenged.add(mark["claim"])
                    continue
            if b.get("notices") == "hidden_doubt":
                pair = (b.get("speaker"), a.get("speaker"))
                if (doubt and pair not in reserved and not any((waits[i-1], waits[i], entries[i-1], entries[i]))
                        and responses[i] in (None, "steady")
                        and not (i+1 < len(lines) and entries[i+1] == "cut_in")):
                    kind = _hidden_doubt(script, a, b, members, beats[i])
                    if kind:
                        scene["lines"][i]["perception"] = {"kind": kind, "source": first+i}
                        reserved.add(pair)
                continue
            if (sources is None and i >= 3 and b.get("exposure")
                    and not (waits[i-1] or waits[i] or entries[i-1] or entries[i] or responses[i])
                    and not (i+1 < len(lines) and entries[i+1] == "cut_in")):
                mark = _exposure(script, scene, local, i, first, members, beats)
                if mark:
                    scene["lines"][i]["perception"] = mark
                    continue
            if (unsaid and b.get("speaker") not in noticed and not waits[i-1] and not waits[i]
                    and entries[i] not in ("cut_in", "pickup", "quick_answer")
                    and responses[i] in (None, "check", "probe", "offer", "steady")
                    and not (i+1 < len(lines) and entries[i+1] == "cut_in")):
                kind = _notice_unsaid(script, a, b, members, beats[i])
                if kind:
                    scene["lines"][i]["perception"] = {"kind": kind, "source": first+i}
                    noticed.add(b["speaker"])
                    continue
            # Use the accepted question, not a provisional candidate from score().
            question = scene["lines"][i-1].get("perception") or {}
            if (sources is None and script.get("guard_style") == GUARD_STYLE and i >= 3
                    and question.get("kind") == HEARD_DENIAL and question.get("source") == first+i-1
                    and b.get("speaker") == local[i-2].get("speaker")
                    and not (waits[i] or entries[i] or responses[i])
                    and not (i+1 < len(lines) and entries[i+1] == "cut_in")):
                kind = _guarded_reply(script, a, b, members, beats[i])
                if kind:
                    scene["lines"][i]["perception"] = {"kind": kind, "source": first+i}
                    continue
            if i in candidates:
                a, b = (dict(t, action_frame="present") for t in (a, b))
            elif a.get("concealment") and b.get("notices") != "tact":
                # Never fall back to a generic probe after a rejected pairing.
                continue
            # A late check-in only updates its immediate listener. Leave
            # existing staging and unrelated conversations intact.
            if sources is not None and (first+i not in sources or any(
                    b.get(k) for k in ("perception", "physical_beat", "listening", "sound_reply",
                                       "sound_beat", "projection", "pace_turn", "turn_return", "hurt"))):
                continue
            if (not a.get("undertone") or waits[i-1] or waits[i] or entries[i] not in (None, "press")
                    or (i+1 < len(lines) and entries[i+1] == "cut_in")
                    or not _pair(a, b, cast, members, beats[i])
                    or not radio_subtext.reading(a, script, beats[i-1], response=responses[i-1], entry=entries[i-1])):
                continue
            kind = HEARD_DENIAL if i in candidates else _intent(b, cast[a["speaker"]], a["undertone"])
            if not kind or responses[i] not in (None, "check", "probe", "offer", "steady"):
                continue
            scene["lines"][i]["perception"] = {"kind": kind, "source": first+i}


def freeze(script, scenes):
    """Require both acting notes to have survived direction and grouping."""
    if (script.get("conceal_style") != radio_subtext.CONCEAL_STYLE
            and script.get("unsaid_style") != UNSAID_STYLE and script.get("hidden_doubt_style") != DOUBT_STYLE):
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for group in directed["lines"] for t in group.get("turns", [group]))
        heard = questioned = withdrawn = False
        earlier = []
        for line, turn in zip(scene["lines"], turns, strict=True):
            mark = line.get("perception") or {}
            if mark.get("kind") == HEARD_DENIAL:
                mark["played"] = heard and bool(turn.get("_heard_denial"))
            elif mark.get("kind") in GUARDED:
                mark["played"] = questioned and bool(turn.get("_guarded_reply"))
            elif mark.get("kind") in EXPOSED:
                mark["played"] = enacted(mark, earlier) and bool(turn.get("_exposure"))
            elif mark.get("kind") in UNSAID:
                mark["played"] = withdrawn and bool(turn.get("_heard_unsaid"))
            elif mark.get("kind") in HIDDEN_DOUBT:
                mark["played"] = turn.get("_hidden_doubt") == mark["kind"]
            elif mark.get("kind") in CHALLENGES:
                mark["played"] = doubt_played(mark, earlier) and turn.get("_challenge") == mark["kind"]
            withdrawn = (turn.get("_rethink") or {}).get("kind") in WITHDRAWALS
            questioned = mark.get("kind") == HEARD_DENIAL and bool(mark.get("played"))
            heard = bool(turn.get("_concealed"))
            earlier.append(turn)


def heard_alibi(before, answer, prev, curr):
    """A past-tense alibi may have been spoken directly to the questioner."""
    return ((answer.get("perception") or {}).get("kind") == HEARD_DENIAL
            and (before.get("concealment") or {}).get("played")
            and not any(t.get("action_frame") == "reported" for t in (before, answer))
            and not any(r.get("_intentional") or r.get("space") == "telephone" for r in (prev, curr)))


def linked(before, answer, prev, curr, direct):
    """Link the reply only to an acting choice that survived recording."""
    if (answer.get("perception") or {}).get("kind") in DOUBT_READINGS:
        return direct
    if (answer.get("perception") or {}).get("kind") in EXPOSED:
        return direct and (before.get("insight") or {}).get("kind") == "tell"
    if radio_subtext.mixed(before.get("undertone"), before.get("undertone_manner")):
        return direct and before.get("mixed_played") and prev.get("subtext_manner") == before["undertone_manner"]
    if (answer.get("perception") or {}).get("kind") in UNSAID:
        return direct and (prev.get("rethink") or {}).get("kind") in WITHDRAWALS
    if (answer.get("perception") or {}).get("kind") in GUARDED:
        question = before.get("perception") or {}
        return (question.get("kind") == HEARD_DENIAL and question.get("played")
                and question.get("source") == prev["line"]-1
                and before.get("action_frame") != "reported" and curr.get("action_frame") != "reported"
                and not any(r.get("_intentional") or r.get("space") == "telephone" for r in (prev, curr)))
    return before.get("undertone") and (direct or heard_alibi(before, answer, prev, curr))


def reading(line, script, *, studio=False):
    if script.get("perception_style") == STYLE:
        mark = line.get("perception") or {}
        kind = mark.get("kind")
        if kind in CHALLENGES and (script.get("challenge_style") != CHALLENGE_STYLE
                                   or script.get("hidden_doubt_style") != DOUBT_STYLE
                                   or not line.get("contradiction_word") or (studio and not mark.get("played"))):
            return None
        if kind in HIDDEN_DOUBT and (script.get("hidden_doubt_style") != DOUBT_STYLE
                                     or line.get("notices") != "hidden_doubt"
                                     or (studio and not mark.get("played"))):
            return None
        if kind in EXPOSED and (script.get("exposure_style") != EXPOSURE_STYLE
                                or script.get("conceal_style") != radio_subtext.CONCEAL_STYLE
                                or (studio and not mark.get("played"))):
            return None
        if kind in UNSAID and (script.get("unsaid_style") != UNSAID_STYLE
                               or (studio and not mark.get("played"))):
            return None
        if kind in GUARDED and script.get("guard_style") != GUARD_STYLE:
            return None
        if kind == HEARD_DENIAL or kind in GUARDED:
            if script.get("conceal_style") != radio_subtext.CONCEAL_STYLE or (studio and not mark.get("played")):
                return None
        return READINGS.get(kind)
