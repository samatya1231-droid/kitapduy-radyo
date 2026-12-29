"""A response belongs to a pair of spoken turns. Keep the acting cues out of the text."""
import re
import unicodedata
from typing import NamedTuple

EXCHANGE_STYLE = "dialogue-v3"
REPLY_STYLE = "partner-v1"
SHORT_REPLIES = frozenset(("finish", "listen", "keep_floor", "repair"))
NO_DOUBT = re.compile(r"\b(?:tereddut etme|tereddutsuz|duraksamadan|duraklama yapma)\b")

# Natural reply gaps in milliseconds. Explicit pauses and actual breathing take precedence.
RESPONSES = {
    "urgent": (175, "Son heceyi duyar duymaz karşılık ver. İlk sözü net, devamını tek nefeste söyle."),
    "interrupt": (190, "Yarım kalan düşünceyi yakala. İlk sözü tereddütsüz, devamını ölçülü söyle."),
    "certain": (235, "Soruyu bekliyordun. İlk cevabı hemen ver, ayrıntıya geçerken rahatla."),
    "follow_up": (305, "Son duyduğun ayrıntının peşinden git. Soruyu doğrudan ona sor."),
    "answer": (330, "Soruyu içinde tart. Cevabı bulduğun anda doğal bir nefesle başla."),
    "hesitant": (485, "Kararını orada ver. Kısa bir es bırak, sözü bulunca toparlan. Ek ses çıkarma."),
    "reluctant": (450, "Söylemekte zorlandığın ilk sözden sonra doğal bir nefes alıp devam et."),
    "reply": (365, "Karşındakinin son sözünü dinle. Kendi konuşma ritminle karşılık ver."),
}


def plain(value):
    value = unicodedata.normalize("NFD", (value or "").casefold().replace("ı", "i"))
    return " ".join(re.findall("[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c))))


class Reading(NamedTuple):
    cue: str
    gap_ms: int


class Adjustment(NamedTuple):
    cue: str
    gap_ms: int
    label: str
    # Maximum level of the reply onset relative to the previous voice.
    # This is a ceiling for small corrections, never a request to boost.
    ceiling_db: float


ADAPTIVE = {
    "comfort": Adjustment("Bir an bekle. Biraz daha alçak, ağır ve sıcak gir. Fısıldama.", 455,
                          "Hüzne yumuşak karşılık", -.8),
    "considerate": Adjustment("Bir an alan bırak. Ölçülü ve azıcık alçak sesle, tane tane cevap ver.", 430,
                              "Üstelemeden karşılık veriyor", -.6),
    "ground": Adjustment("Bekletmeden, sakin ve biraz daha yavaş konuş. Sesin yumuşak ama net olsun.", 270,
                         "Kaygıya güven vererek cevap veriyor", -.4),
    "contain": Adjustment("Öfkesine kapılma. Kısa bir es ver. Sesini hafifçe indir, ağır ve net konuş.", 375,
                          "Öfkeyi büyütmeden yanıtlıyor", -.8),
    "brisk": Adjustment("Sözünü bitirir bitirmez canlı, bir parça hızlı gir. Bağırmadan, heceleri açık tut.", 175,
                        "Telaşa hızlı karşılık", 1.2),
    "share": Adjustment("Sevincine katıl. Gecikmeden, biraz daha canlı ve dolgun gir. Sonra kendi hızına dön.", 220,
                        "Sevince eşlik ediyor", 1.),
}


ATTUNED = {
    **ADAPTIVE,
    "composure": Reading("Öfkesini duy. İlk vurguyu hafiflet, sakin ve kararlı bitir.", 360),
    "tact": Reading("İlk sözü yumuşat, son vurguyu bırak. Üsteleme.", 455),
    "sympathy": Reading("Hüznünü duy. Sesini kısmadan yumuşak gir, son sözde sıcaklık bırak.", 425),
}


# These are directions, not dialogue. A turn gets only one reading. The
# listener's answer should change what the speaker does with the next phrase.
READINGS = {
    "certain": Reading("Sorunun son hecesini al. Cevaba net gir, sonunu bastırma.", 205),
    "call": Reading("Sana seslendiğini duy. Hemen ona dön, kısa ve açık karşılık ver.", 195),
    "counter": Reading("Soruyu duyunca bir an dur. Karşı soruyu ona yönelt, yanıtını bekle.", 355),
    "defer": Reading("Soruyu duyduğunu belli et. Cevabı sakla, sözü sakince başka yöne çevir.", 395),
    "detail": Reading("Duyduğun ayrıntıya takıl. Sadece onu açmasını iste, sesini yükseltme.", 235),
    "explain": Reading("Önce ona kısa bir cevap ver. Ayrıntıya geçerken anlatışın açılsın.", 310),
    "personal": Reading("İlk sözü yumuşat. Son sözü sadece ona söyle, sesini kısma.", 410),
    "reveal": Reading("İlk bilgiyi ver. Tepkisini sez, devamını ağırlaştır.", 345),
    "contrast": Reading("İtirazı duy. İki ayrıntı arasındaki farkı ona hissettir.", 295),
    "time_answer": Reading("Ne zaman olduğunu merak ediyor. Zamanı hafifçe öne al, devamını rahat bırak.", 265),
    "place_answer": Reading("Yeri merak ediyor. Yeri ona gösterir gibi söyle, sonunu zorlamadan bırak.", 280),
    "choice_answer": Reading("İki seçenekten seçtiğini hafifçe vurgula. Gerisini gündelik tonda ona söyle.", 240),
    **ATTUNED,
}


def _focus(q, a):
    """Only direct a concrete answer. Never ask an actor to fill in missing information."""
    words = a.split()
    if len(words) > 8 or re.search(r"\b(?:belki|galiba|sanirim|herhalde|bilmem|bilmiyorum|hatirlamiyorum|"
                                   r"degil\w*|kararsizim|ikisi\w*|hicbiri\w*|fark etmez|"
                                   r"kim bilir|fikrim yok|belli olmadi)\b", a):
        return
    if re.search(r"\b(?:ne zaman|kacta|saat kac|hangi gun)\b", q):
        if re.search(r"\b(?:sabah|aksam|yarin|bugun|ogle(?:n|yin)?|gece|haftaya|az sonra|simdi|birazdan|"
                     r"pazartesi|sali|carsamba|persembe|cuma|cumartesi|pazar)\b", a) or re.search(
                         r"\b(?:bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|\d+) ?(?:de|da|te|ta)\b", a):
            return "time_answer"
    if re.search(r"\b(?:nerede|neredesin|neredeler|neredeyiz)\b", q):
        if re.search(r"\b(?!iste\b)[a-z]{2,}(?:de|da|te|ta)(?:yim|yiz|lar|ler)?\b", a):
            return "place_answer"
    choices = re.findall(r"\b([a-z]{2,}) (?:mi|mu)\b", q)
    if len(set(choices)) == 2 and len(choices) == 2 and len(set(choices).intersection(words)) == 1:
        return "choice_answer"


def reply_shape(before, answer, cue, *, focus=False):
    """Read an adjacent exchange in Turkish. No guessed speaker or quoted speech."""
    if (not before or before.get("speaker") == answer.get("speaker")
            or not 0 <= before.get("pause_ms", 0) <= 400
            or before.get("after", "none") != "none" or answer.get("before", "none") != "none"
            or any(t.get("speaker") in (None, "N") or t.get("perspective", "scene") != "scene"
                   or t.get("action_frame") == "reported" or t.get("space") == "telephone"
                   or t.get("during", "none") != "none"
                   or re.search(r'[«»“”"]', t["text"]) for t in (before, answer))):
        return None
    prev = before["text"].strip()
    text = answer["text"].strip()
    if not text or not prev or prev.endswith(("…", "...", "—")):
        return None
    ask, reply = prev.endswith("?"), text.endswith("?")
    q, a, note = plain(prev), plain(text), plain(cue)
    if not a or not q or re.search(r"\b(?:bir an bekle|durakla|dusunerek|tereddutle|acele etme|"
                                    r"soluklan\w*|uzun es|sozunu kes|firsat verme|fisild\w*)\b", note):
        return None
    if a == "efendim" and (ask or prev.endswith("!")):
        return "call"
    if reply and not ask and len(a.split()) <= 5:
        if (re.match(r"(?:peki )?(?:hangi\w*|kim|kimler|kime|kimin|kimden|nasil|neden|nerede\w*|neydi|ne zaman)\b", a)
                or any(len(word) >= 5 and word in q.split() for word in a.split())):
            return "detail"
    if not ask:
        return None
    if reply:
        if re.search(r"\b(?:peki ya|ya sen|sen olsan|sen ne|sence|nereden biliyorsun)\b", a):
            return "counter"
        return None
    if (re.search(r"\b(?:cevapsiz birak|konuyu degistir|cevabi sakla|gecistir)\b", note)
            or re.match(r"(?:bunu )?(?:sonra (?:anlatirim|soylerim)|simdi sirasi degil|vakti gelince)\b", a)):
        return "defer"
    if re.search(r"\b(?:ozlemi\w*|ozledig\w*|kirilgan\w*|ictenlikle|yumusatarak|incitmeden)\b", note):
        return "personal"
    if q.startswith("ama ") and re.search(r"\b(?:karsilastir|sozcuklerini ayir|farki vurgula)\b", note):
        return "contrast"
    if (NO_DOUBT.search(note) or re.search(r"\b(?:suphe birakma|beklemeden cevap ver)\b", note)
            or (len(a.split()) <= 6 and re.search(r"\b(?:eminim|kesinlikle|asla|elbette|kesin)\b", a))):
        return "certain"
    if len(a.split()) >= 9 and re.search(r"[.!?]\s+\S", text):
        if re.match(r"(?:peki )?(?:kim|kimler|neydi|ne oldu|kimin)\b", q):
            return "reveal"
        if re.search(r"\b(?:nasil|neden|niye|nereden|ne zaman)\b", q):
            return "explain"
    if focus and not re.search(r"[?!…]|\.{2}", text) and prev.count("?") == 1:
        return _focus(q, a)
    return None


def freeze_replies(script, scenes):
    if script.get("reply_style") != REPLY_STYLE:
        return
    for scene, recorded in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in recorded["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("reply_shape", None)
            if isinstance(turn.get("_reply_shape"), str) and turn["_reply_shape"] in READINGS:
                line["reply_shape"] = turn["_reply_shape"]


def classify(previous, line):
    last = previous["text"].rstrip(' ”»"\t\n')
    text = plain(line["text"])
    cue = plain(line.get("direction", ""))
    if re.search(r"\b(?:duraksay\w*|karar verem\w*|tereddut\w*|kararsiz\w*|dusunerek|cekine\w*|"
                 r"cevap vermeden once|bir an bekle|sozu ara)\b", cue) or re.match(
                     r"(?:bilmem|belki|sanirim|galiba|emin degilim|yani|sey)\b", text):
        return "hesitant"
    if re.search(r"\b(?:mahcup|itiraf et|utanarak|guclukle|istemeyerek)\b", cue):
        return "reluctant"
    if re.match(r"(?:cabuk|kos|dur|dikkat|hemen|yapma|acele et|bekle|sus|cekil)\b", text):
        return "urgent"
    if last.endswith(("…", "...", "—")):
        return "interrupt"
    if last.endswith("?"):
        if re.match(r"(?:evet|hayir|elbette|kesinlikle|aynen|tabii|dogru|hic|asla)\b", text):
            return "certain"
        return "answer"
    if line["text"].rstrip(' ”»"\t\n').endswith("?"):
        return "follow_up"
    return "reply"


def may_pause(line):
    return (line["text"].rstrip().endswith(("…", "...")) or
            re.search(r"\b(?:soluklan|nefes\w*|durak\w*|tereddut\w*|suskun\w*|bekle|kararsiz\w*|"
                      r"uzun es|kisa bir es)\b", plain(line.get("direction", ""))) is not None)


class Response(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    onset_db: float


# One playable intention at a change of speaker. Never put spoken text in a cue.
PLAYS = {
    "weigh": Response("Cevabı tartma", "Soruyu bitirene kadar dinle. Kısaca düşün, sonra cevap ver.", 510, 0.),
    "hesitate": Response("İlk sözde tereddüt", "İlk sözü geciktirme. Orada bir an tereddüt et, sonra devam et.", 200, 0.),
    "absorb": Response("Haberi sindirme", "Sözün ağırlığını duy. Acele etmeden cevap ver.", 605, -.85),
    "admit": Response("İtiraf", "Bir an tart. İlk sözü güçlükle çıkar, sonra açıl.", 645, -1.55),
    "decide": Response("Karar anı", "Cevabı ararken kısa bir es ver, kararınla netleş.", 510, -1.15),
    "steady": Response("Yatıştırma", "Telaşını duy. İlk sözü yumuşak, devamını güvenle ver.", 325, -1.25),
    "check": Response("Kuşkuyla sorma", "Son ayrıntı aklına takıldı. Soruyu sakin ama ısrarlı sor.", 230, .75),
    "insist": Response("Kesin cevap", "Sorudaki kuşkuyu duy. İlk sözü netleştir, sonra açıkla.", 210, .95),
    "offer": Response("Yardım teklifi", "Telaşını duyunca yardıma yönel. Sonunda cevabını bekle.", 240, .85),
    "shock": Response("Şaşkınlık", "Duyduğun seni durdursun. İlk söze şaşkınlıkla dön.", 395, .85),
    "retort": Response("Öfkeli itiraz", "Söze çevik gir, sonunu netleştir.", 185, .4),
    "restrain": Response("Öfkeyi dizginleme", "Bir an kendini tut. Ölçülü cevap ver.", 425, -.55),
    "flinch": Response("Çekinme", "Çıkışı duyunca bir an dur. İlk söze çekinerek gir, sonra toparlan.", 595, -1.05),
    "defend": Response("Kendini savunma", "Son sözünü duyunca kendini savun. Net gir, bağırmadan açıkla.", 195, .75),
    "soothe": Response("Öfkeyi yatıştırma", "Öfkesine kapılma. Yumuşak ama net gir, son sözü güvenle bitir.", 350, -.65),
    "resume": Response("Yarım kalan söze dönüş", "Yarım kalan sözü tamamla. İlk vurgunu kaldığın yerden sürdür.", 195, .45),
    "evade": Response("Cevabı erteleme", "Soruyu geçiştir. Karşındakinin tepkisini kolla.", 380, -.45),
    "return_question": Response("İlk soruya dönüş", "İlk soruna dön. Israrını sesini yükseltmeden duyur.", 175, .65),
    "probe": Response("Ayrıntıyı sınama", "Cevaptaki ayrıntıyı yokla. Soruyu kısa tut, yanıtı dinle.", 175, .45),
    "confirm": Response("Cevabının arkasında durma", "Cevabını savun. İlk sözü netleştirip ayrıntıda rahatla.", 145, .75),
    "pivot": Response("Yeni soruya geçiş", "Cevabı tart. Yeni sorunun vurgusunu değiştir.", 465, -.55),
    "search": Response("Sözü arama", "Sözü ara. Kısa bir tereddütten sonra cümleyi tek nefeste toparla.", 555, -.85),
    "rally": Response("Hızlı atışma", "Tempoyu yakala. Son heceyi duyup kısa karşılık ver.", 150, .4),
    "finish": Response("Cümleyi tamamlama", "Son heceyi duyup düşünceyi tamamla. Üste çıkma.", 145, .1),
    "listen": Response("Dinlediğini hissettirme", "Kısaca karşılık verip sözü ona bırak. Yeni bir konu açma.", 165, -.65),
    "keep_floor": Response("Anlatmayı sürdürme", "Aynı düşünceyi ritmini bozmadan sürdür.", 185, .0),
    "repair": Response("Kendini düzeltme", "İlk söze gir, düzeltmeden önce duraksayıp toparla.", 245, -.25),
}
_CHECK = re.compile(r"\b(?:emin mi\w*|gercekten mi|kesin mi|yanilmiyor mu\w*|dogru mu)\b")


def play(before, line, previous=None, current=None):
    """Read the other actor's last *turn*, not a feeling mentioned in the plot."""
    if (any(t.get("speaker") in (None, "N") or t.get("perspective", "scene") != "scene"
            for t in (before, line)) or before["speaker"] == line["speaker"]
            or (before.get("pause_ms") or 0) < 0 or line.get("emotion") == "neutral"):
        return None
    mood = (current or {}).get("emotion") or line.get("emotion")
    last = (previous or {}).get("emotion") or before.get("emotion")
    ask, reply = (t["text"].rstrip(' ”»"\t\n') for t in (before, line))
    words = plain(reply)
    question = ask.endswith("?")
    cue = plain(line.get("direction"))
    if re.search(r"\b(?:sozunu kes|araya gir|beklemeden|tereddutsuz|duraksama|duraklama yapma)\b", cue):
        return None
    if (current or {}).get("source") == "news":
        return "absorb"
    if reply.endswith("?"):
        if mood == "surprise":
            return "shock"
        if last in ("fear", "urgency", "worry") and re.search(r"\b\w*(?:ayim|eyim) mi\b", words):
            return "offer"
        if _CHECK.search(words):
            return "check"
        return None
    if last in ("worry", "fear", "urgency") and re.match(
            r"(?:sakin ol|merak etme|korkma|iyiyim|yanindayim|gececek|her sey yolunda)\b", words):
        return "steady"
    if not question or classify(before, line) == "urgent":
        return None
    if ((mood == "shame" and line.get("undertone") != "shame")
            or re.search(r"\b(?:itiraf et|itiraf ederken|mahcup bir)\b", cue)
            or re.match(r"(?:itiraf ediyorum|benim sucum|bendim)\b", words)):
        return "admit"
    if mood == "doubt" or re.search(r"\b(?:karar veremeyip|tereddut ederek|cekinerek)\b", cue):
        return "decide"
    if _CHECK.search(plain(ask)) and classify(before, line) == "certain":
        return "insist"
    return None
