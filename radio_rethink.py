"""A speaker reconsiders a thought in the same take. Never rewrite dialogue."""

import re
from typing import NamedTuple

import radio_confessor

from radio_reaction import plain
from radio_wordmarks import words

LEGACY_STYLE = "rethink-v1"
STYLE = "rethink-v2"
STYLES = (LEGACY_STYLE, STYLE)
RECALL_STYLE = "recalled-detail-v1"
RECALL_NOTE = "Emin başla, duyduğunu hatırlayınca temkinli bitir."
CONCESSION_STYLE = "concession-v1"
CONCESSION_NOTE = "İtirazın konuşurken çözülsün."
REDIRECT_STYLE = "unsaid-v1"
REDIRECT_NOTE = "Söylemekten vazgeç, konuyu değiştir."
RESTART_STYLE = "restart-tone-v1"
FAREWELL_STYLE = "unsaid-farewell-v1"
FAREWELL_NOTE = "Vedada son sözün içinde kalsın."
FAREWELLS = ("farewell", "held_farewell")
APOLOGY_STYLE = "apology-v1"
FAULT_NOTE = "Hatanı üstlen."
APOLOGY_NOTE = "Özrü zorlanarak dile."
APOLOGIES = ("apology", "halting_apology")
REMORSE = ("own_fault", *APOLOGIES)
REPLY_STYLE = "unsettled-apology-v1"
TIMING_STYLE = "emotional-turns-v1"
REPLY_NOTE = "Özür sana dokunsun, kırgınlığın sürsün."
APOLOGY_REPLIES = ("torn_reply", "need_time")


class Reading(NamedTuple):
    label: str
    cue: str
    wait_ms: int
    # Subtle changes towards the end of the first thought and into the next one.
    edges_db: tuple[float, float]


# The hesitation belongs to the first few words of the replacement thought.
# Keep the original neutral redirect for unmarked performances and older recordings.
RESTARTS = {
    "tentative": Reading("Yeni söze çekinerek giriyor",
                         "Açılacak gibi gir. Son heceyi bitir, bir an dur. Yeni sözün başında çekin, sonra toparlan.",
                         405, (-.32, -.42)),
    "cover": Reading("Telaşını örtmek için konuyu değiştiriyor",
                     "Kendini son anda tut. Son heceyi bitir, kısaca dur. Yeni söze hafif telaşla gir, sonra yavaşla.",
                     295, (-.38, .22)),
    "gentle": Reading("Karşısındakini incitmemek için vazgeçiyor",
                      "Açılacak gibi gir. Son heceyi bitir, bir an dur. Yeni söze temkinli gir, sesin yavaşça ısınsın.",
                      375, (-.38, -.19)),
}
REDIRECTS = ("redirect", *RESTARTS)
BRIEF_RESTART = {
    "tentative": "Son heceyi bitir. Yeni söze çekinerek gir, toparlan.",
    "cover": "Son heceyi bitir. Yeni söze telaşla gir, yavaşla.",
    "gentle": "Son heceyi bitir. Yeni söze geçerken yumuşa.",
}

THOUGHTS = {
    **RESTARTS,
    "silent_explain": Reading("Sessizliği açıklayarak bozuyor",
                              "İlk cümleyi bitir, cevabını bekle. Sessizlik uzayınca biraz tedirgin biçimde açıklamaya başla.",
                              600, (-.12, .13)),
    "silent_probe": Reading("Sessizlikte karşısındakini yokluyor",
                            "İtirafın ardından cevabını bekle. Gelmeyince kaygıyla sor, üsteleme.",
                            625, (-.15, -.10)),
    "silent_regret": Reading("Sessizlikte pişmanlığı duyuluyor",
                             "İlk cümlenin sonunda cevap bekle. Sessizliği güçlükle boz, pişmanlığı hafifçe duyur.",
                             645, (-.10, -.22)),
    "resume_explain": Reading("Karşılık gelmeyince açıklıyor",
                              "Cevap gelmedi. İlk söze biraz telaşla gir, anlatırken toparlan.", 0, (0., 0.)),
    "resume_regret": Reading("Karşılık gelmeyince pişmanlığını dile getiriyor",
                             "Sessizliği çekinerek boz. Pişmanlığı son vurguda hafifçe duyur.", 0, (0., 0.)),
    "resume_probe": Reading("Karşılık gelmeyince yokluyor",
                            "Sessizlik seni tedirgin etti. Cevabını arayarak sor, üsteleme.", 0, (0., 0.)),
    "after_disbelief": Reading("Şaşkınlık karşısında açıklıyor",
                               "Şaşkınlığını duydun. Açıklamaya hafif telaşla gir, sonuna doğru toparlan.", 0, (0., 0.)),
    "after_hurt": Reading("Kırgınlığı duyunca daha dikkatli açıklıyor",
                          "Sesindeki kırgınlığı duy. İlk sözü dikkatle seç, açıklarken üsteleme.", 0, (0., 0.)),
    "after_empathy": Reading("Anlaşıldığını hissedince rahatlıyor",
                             "Seni anladığını duydun. Gerginliğin biraz çözülsün, daha rahat anlat.", 0, (0., 0.)),
    "torn_reply": Reading("Affetmek istiyor, hâlâ kırgın",
                          "İlk sözün içten, sesin yumuşasın. Acıyı hatırlayınca hafifçe toparlan, sonunu sertleştirme.",
                          315, (.12, -.20)),
    "need_time": Reading("Özrü duydu, zaman istiyor",
                         "Özrü duyunca sesin azıcık ısınsın. Hâlâ kırgınsın, karar vermeden nazikçe bitir.",
                         0, (0., 0.)),
    "own_fault": Reading("Hatasını üstleniyor",
                         "Söze mahcup gir. Mazeret aramayı bırakıp kendi payını açıkça söyle. Sesini kısma.",
                         0, (0., 0.)),
    "apology": Reading("Özür dileyip karşılık bekliyor",
                       "Özrü güçlükle ama net söyle. Son hecede rahatlama, cevabını tedirginlikle bekle.",
                       0, (0., 0.)),
    "halting_apology": Reading("Özür dilemekte zorlanıyor",
                               "İlk sözden sonra bir an çekin. Özrü açıkça söyle. Sonunda cevabı kaygıyla bekle.",
                               340, (-.22, .12)),
    "farewell": Reading("Söze başlayıp vedaya dönüyor",
                        "Açılacak gibi başla. Son heceyi bitir, bir an dur. Sözü içine atıp sıcak ve net vedalaş.",
                        390, (-.32, -.16)),
    "held_farewell": Reading("Vedada söyleyemediği bir söz var",
                             "Bir şey daha söylemek ister gibi vedalaş. Son vurguda kendini tut. Sesini kısmadan net bitir.",
                             0, (0., 0.)),
    "redirect": Reading("Sözünü yarıda bırakıp konuyu değiştirme",
                        "Anlatacak gibi başla. Son heceyi tamamlayıp kısaca dur. Yeni konuya gündelik tonunla geç.",
                        360, (-.45, .15)),
    "find_word": Reading("Sözü arayıp bulma",
                         "Sözü ararken kısaca dur. Bulunca doğal hızına dön.", 275, (-.35, .20)),
    "connect": Reading("Bağlantıyı o anda kurma",
                       "Kısa bir esle bağlantıyı kur, sesin hafifçe canlansın.", 255, (-.2, .45)),
    "settle": Reading("Emin olmaya başlama",
                      "Önce tart. Kısa bir esle netleş, sesi yükseltme.", 285, (-.25, .25)),
    "revise": Reading("Kararını yeniden tartma",
                      "İlk fikri bırak. Kısaca dur, yeni karara ağırlık ver.", 320, (-.35, .3)),
    "reconsider": Reading("Duyduğu ayrıntıyla fikrinden kuşkulanma",
                          "Emin başla. Duyduğun ayrıntı aklına gelince bir an dur. Sonunu tartarak, net söyle.",
                          335, (.15, -.35)),
    "concede": Reading("İtirazdan hak vermeye",
                       "Kararlı itiraz et. Bir an dur. Sertliğin çözülünce ona içtenlikle hak ver.",
                       310, (-.42, -.15)),
    "consider": Reading("Karşısındakinin haklı olabileceğini düşünme",
                        "İtirazla gir. Bir an dur. Hâlâ emin değilsin, ihtimali tartarak net bitir.",
                        355, (-.32, -.40)),
}
CONCESSIONS = ("concede", "consider")

READINGS = {
    **THOUGHTS,
    "correct": Reading("Kendini düzeltme",
                       "Yanıldığını o anda fark et. Kısaca dur, doğru sözü net vurgula.", 300, (-.35, .55)),
    "regret": Reading("Söylediğine pişman olma",
                      "Söylediğine o anda pişman ol. Bir an dur, sesini kısmadan yumuşa.",
                      420, (.20, -.65)),
    "withdraw": Reading("Söylemekten vazgeçme",
                        "Söyleyecek gibi başla. Son anda dur, vazgeçtiğini sezdirerek açıkça bitir.",
                        380, (-.55, -.30)),
}

GUIDE = (
    "\nKaynakta kişi aynı replikte kendini düzeltiyor, söylediğine pişman oluyor veya "
    "söylemekten vazgeçiyorsa iki düşünceyi aynı replikte tut. Dönüşü uygun noktalamayla "
    "göster, niyeti direction alanına yaz. Kaynakta olmayan özür, tekrar veya tereddüt ekleme. "
    "Kişi ağzından bir şey kaçacakken kendiliğinden durup başka konuya geçiyorsa "
    f"direction içine ‘{REDIRECT_NOTE}’ yaz. Son kelimeyi bitir, iki konuyu tek üç noktayla ayır. "
    "Yalnız kaynakta bu geçiş varsa kullan. Söylenmeyen şeyi metne veya nota yazma. "
    "Konuşan söyleyeceğinden son anda vazgeçip başka bir şey söylüyorsa ve kaynak yeni söze nasıl "
    "başladığını gösteriyorsa restart_tone seç. Yeni sözde de tereddüt ediyorsa tentative, "
    "telaşını örtmek için konuyu hızla değiştiriyorsa cover, karşısındakini incitmemek için yumuşuyorsa gentle. "
    "İkisini tek replikte tut. Dolgu sözü ekleme. Sıradan durak, kelime arama, düzeltme, söz kesilmesi, "
    "veda veya belirsizlikte restart_tone null. "
    "Bu geçişte knowledge, emotion, emotion_arc ve subtext null olsun. "
    "Veda sırasında konuşanın bir şey söylemek isteyip vazgeçtiği kaynakta açıksa "
    f"yalnız o repliğin direction alanına ayrı cümle olarak ‘{FAREWELL_NOTE}’ yaz. "
    "Söze başlamışsa yarım kalan düşünceyi ve vedayı aynı replikte tut. Yalnız vedası duyuluyorsa "
    "sadece o sözleri koru. İtiraf, dolgu sözü veya sır ekleme. Bu durumda konuyu değiştirme notu verme, "
    "knowledge, emotion, emotion_arc ve subtext null kalsın. Her ayrılığı böyle yorumlama. "
    "Geçmişteki bir hatasından pişman olduğu kaynakta açıksa sorumluluğu aldığı sözün direction alanına "
    f"‘{FAULT_NOTE}’ yaz. Özür dilemekte zorlanıyorsa yalnız o replikte ‘{APOLOGY_NOTE}’ kullan. "
    "Nezaket özründe kullanma. Dolgu sesi, üç nokta, suç, özür veya bağışlama uydurma. "
    "Özrü duyan kişi hem yumuşuyor hem hâlâ kırgınsa yalnız kaynakta bu ikisi de açık olduğunda "
    f"cevabın direction alanına ‘{REPLY_NOTE}’ yaz. İki duyguyu aynı replikte tut. "
    "Zaman istemeyi barışma sayma. Kesin kabulde veya rette bu notu verme. "
    "Kişi konuşurken doğru sözü buluyor, bir bağlantı kuruyor, emin oluyor veya karar değiştiriyorsa "
    "yalnız o dönüşü direction içinde belirt. Örneğin “İki olayı birleştir.” ya da “Sözü ara.” "
    "Düşünceyi repliğin içinde duyur. Başına bekleme, dolgu sesi veya fazladan üç nokta ekleme. "
    "Konuşurken az önce duyduğu bir ayrıntıyı hatırlayıp fikrinden kuşkulanıyorsa "
    f"direction alanına ‘{RECALL_NOTE}’ yaz. "
    "Bu durumda emotion alanı null olsun. Ayrıntıyı tekrarlatma, kaynakta olmayan kuşku ekleme. "
    "Konuşmacı itiraz ederken muhatabına hak veriyor veya onun haklı olabileceğini düşünüyorsa "
    f"bu dönüşü aynı replikte tut. direction içine ‘{CONCESSION_NOTE}’ yaz, emotion ve emotion_arc null olsun. "
    "Baştaki öfkeyi tüm repliğe yayma. İhtimali kesin kabule çevirme, kaynakta olmayan bir uzlaşma ekleme."
)

_BREAK = re.compile(r"(?:\.{3}|…|[—–]|[.!]+(?=\s)|,(?=\s))\s*")
_REPORT = re.compile(r"\b(?:dedi|dedim ki|demisti\w*|diyordu\w*|diye|soylemisti\w*|anlatti\w*)\b")
_SKIP = re.compile(r"\b(?:alay\w*|saka\w*|rol yap\w*|taklit\w*|tekduze\w*|duz oku|tek nefeste|"
                   r"duraksama(?:dan)?|duraklama yapma|hic durma|soluksuz|beklemeden|bir cirpida|"
                   r"aceleyle|tereddutsuz|nefes\w*|uzun (?:es|durak\w*)|araya gir\w*|sozunu kes\w*|"
                   r"vurgula\w*|pisman degil\w*|pisman olma|pismanlik duyma|duzeltme|vazgecme|duygusuz\w*)\b")
_REGRET = re.compile(r"(?:(?:bunu|boyle|oyle|onu|sunu|bu sozu) )?(?:soylememeliydim|dememeliydim)|"
                     r"keske (?:(?:bunu|boyle|onu) )?(?:soylemeseydim|demeseydim)|"
                     r"(?:sozumu|lafimi|soyledigimi) geri aliyorum|"
                     r"(?:soyledigime|soylediklerime|bu sozume) pismanim")
_WITHDRAW = re.compile(r"(?:neyse |yok )?(?:bos ver|bosver|bos verin|vazgectim|onemli degil|"
                       r"soylemeyecegim|unut gitsin)|neyse")
_CHANGE = re.compile(r"^(?:hayır|hayir|yok|pardon)\s*[,!]\s*\w", re.IGNORECASE)

# A pause alone says nothing about the speaker's intention. Require a
# specific phrase in the dialogue or a matching local direction at the break.
_POINT = re.compile(r"(?:…|\.{3}|[.!?](?=\s))")
_FAST = re.compile(r"\b(?:hemen|aninda|hizla|hizlan\w*|acele\w*|dusunmeden|tereddut etme|"
                   r"kesintisiz|tek solukta|uzatma|durma|bekleme|es verme|ara verme|"
                   r"duraklama\w*|kesinlikle|panikle|uyar|soluk\w*|es ver|es birak|ara ver|"
                   r"(?:sozu|kelimeyi|sozcugu) arama|dusunme|kararsiz kalma)\b")
_WORD = re.compile(r"\b(?:sozu|kelime(?:yi|lerini)|sozcugu|dogru ifadeyi|adi(?:ni)?) "
                   r"(?:ara|ararken|arayarak|bul|sec|hatirla)\b")
_LINK = re.compile(r"\b(?:baglanti\w* (?:o anda )?(?:kur|fark et)|(?:iki )?(?:olayi|ipucunu|parcayi|"
                   r"ipuclarini|olaylari|parcalari) birlestir|oyununu coz|o anda (?:anla|kavra|fark et))\b")
_CERTAINTY = re.compile(r"\b(?:emin ol|eminles|netles|kesinlestir|kararini ver|karara var)\b")
_REVISION = re.compile(r"\b(?:(?:kararini|fikrini|dusunceni) (?:degistir|yeniden tart)|"
                       r"yeniden karar ver|ilk (?:fikrinden|kararindan) vazgec)\b")
_NEW_PLAN = re.compile(r"(?:vazgectim|aslinda|yok en iyisi|en iyisi|fikrimi degistirdim) ")
_INFERENCE = re.compile(r"(?:demek|oyleyse|o halde|dur bakayim|simdi anladim|iste bu yuzden)\b")
_SEARCHING = re.compile(r"\b(?:nasil desem|nasil soylesem|nasil anlatsam|ne desem|adi neydi|neydi adi)$")
_UNSAID = re.compile(r"(?:(?:ben )?(?:sana|size) (?:bir sey|(?:soylemem|anlatmam) gereken(?: bir sey)?|"
                     r"(?:soyleyecegim|anlatacagim) bir sey)|ben aslinda|aslinda ben|hani sana|ben sana)")
_REDIRECT_VETO = re.compile(
    r"\b(?:konuyu degistirme\w*|vazgecme\w*|sozunu tamaml\w*|vazgecmeden|kendini duzelt\w*|"
    r"itiraf et\w*|yanildigini\w*|pisman\w*|sesini degistir\w*|fisilda\w*|bagir\w*|"
    r"sozunu bitir\w*|durmadan|tonunu degistirme\w*|surdur\w*|kesil\w*)\b")


_GOODBYE = re.compile(
    r"(?:hosca ?kal(?:in)?|gule gule(?: git| gidin)?|gorusuruz|gorusmek uzere|"
    r"kendine iyi bak|kendinize iyi bakin|(?:sana |size )?iyi yolculuklar|"
    r"yolun(?:uz)? acik olsun|saglicakla kal(?:in)?|elveda|allaha? ?ismarladik|"
    r"allaha emanet ol(?:un)?|esen kal(?:in)?|hadi kal saglicakla)")
_UNFINISHED = re.compile(
    r"(?:(?:ben )?(?:sana|size) (?:bir sey (?:soyleyecektim|diyecektim|anlatacaktim|soylemek istiyordum)|"
    r"(?:soylemem|anlatmam) gereken(?: bir sey)?|soylemek istedigim(?: bir sey)?)|"
    r"(?:bir sey |sunu )(?:soyleyecektim|diyecektim|soylemek istiyordum))")
_NO_PARTING = re.compile(
    r"\b(?:veda etme|vedalasma|hic belli etme|sezdirme|hicbir sey hissettirme|"
    r"soguk\w*|sitem\w*|alay\w*|kinaye\w*|kizgin\w*|ofke\w*|neseyle|sert\w*|"
    r"kararli\w*|kesin konus|agla\w*|hickir\w*|itiraf\w*|icinde kalmasin|taklit\w*)\b")


def _without_address(text, cast, speaker):
    """Remove a single known vocative for matching only, never from the recording."""
    from radio_address import named_roles

    pieces = text.strip(" .!").split(",")
    if len(pieces) == 2:
        for i, part in enumerate(pieces):
            names = named_roles([part], cast)
            if len(names) == 1 and speaker not in names:
                return plain(pieces[1-i])
    return plain(text)


def farewell(script, text, cue, speaker=None):
    """An unsaid thought needs evidence beyond a goodbye or an ellipsis."""
    if (script.get("farewell_style") != FAREWELL_STYLE or not text or speaker == "N"
            or _SKIP.search(cue) or _FAST.search(cue) or _REDIRECT_VETO.search(cue)
            or _NO_PARTING.search(cue) or _WORD.search(cue) or _REVISION.search(cue)
            or _LINK.search(cue) or _REPORT.search(plain(text))
            or re.search(r'[“”"«»‘?\d]|(?<!\w)[’\x27]|[’\x27](?!\w)', text)):
        return
    marked = re.search(r"\b"+re.escape(plain(FAREWELL_NOTE))+r"\b", cue)
    parts = re.split(r"…|\.{3}|[—–]", text.strip())
    if len(parts) > 2 or (len(parts) == 1 and not marked):
        return
    tail = parts[-1].strip()
    if not tail or re.search(r"[.!;:]", tail[:-1]):
        return
    cast = script.get("cast") or {}
    ending = _without_address(re.sub(r"^neyse\s*,\s*", "", tail, flags=re.I), cast, speaker)
    if not _GOODBYE.fullmatch(ending):
        return
    if len(parts) == 1:
        # No internal break. This is a direction only, not an edit point.
        return "held_farewell", len(words(text).split())
    before = parts[0].strip()
    if re.search(r"[.!;:]", before):
        return
    opening = _without_address(before, cast, speaker)
    if (_UNFINISHED.fullmatch(opening)
            or (_UNSAID.fullmatch(opening) and (marked or re.match(r"^neyse\s*,", tail, re.I)))
            or (marked and opening in ("ben", "aslinda", "ben seni", "ben sizi", "seni", "sizi"))):
        return "farewell", len(words(before).split())


def restart(script, line):
    """Only a current writer's explicit, bounded hint can select an inflected restart."""
    tone = line.get("restart_tone")
    if (script.get("restart_style") == RESTART_STYLE and isinstance(tone, str) and tone in RESTARTS
            and line.get("speaker") != "N" and line.get("perspective", "scene") == "scene"
            and line.get("action_frame") != "reported" and line.get("space") != "telephone"):
        return tone


def redirect(text, cue, tone=None):
    """Require a real restart by the same speaker, not an ellipsis or a correction alone."""
    if (not text or _SKIP.search(cue) or _FAST.search(cue) or _REDIRECT_VETO.search(cue)
            or _WORD.search(cue) or _REVISION.search(cue) or _LINK.search(cue)
            or _REPORT.search(plain(text)) or re.search(r'[“”"«»‘]|\d|(?<!\w)[’\x27]|[’\x27](?!\w)', text)):
        return
    parts = re.split(r"…|\.{3}|[—–]", text.strip())
    if len(parts) != 2:
        return
    before, after = (p.strip() for p in parts)
    if (not before or not after or re.search(r"[.!?]", before+after[:-1])
            or re.match(r"^[,.;:!?]", after)
            or after[-1] not in ".?" or _SEARCHING.search(plain(before))):
        return
    left, tail = plain(before), plain(after)
    marked = re.search(r"\b"+re.escape(plain(REDIRECT_NOTE))+r"\b", cue)
    nuanced = isinstance(tone, str) and tone in RESTARTS
    if not marked and not (_UNSAID.fullmatch(left) and (nuanced or re.match(r"^neyse\s*[,;]\s*\w", after, re.I))):
        return
    restart = tail.removeprefix("neyse ")
    short = nuanced and marked and left in ("ben", "seni", "sizi", "sana", "size")
    if ((len(left.split()) < 2 and not short) or len(restart.split()) < 2 or _WITHDRAW.fullmatch(tail)
            or _REGRET.fullmatch(restart) or _NEW_PLAN.match(restart)
            or re.match(r"^(?:ki|hayir|pardon|yok|yani|daha dogrusu|demek istedigim|aslinda|"
                        r"cabuk|hemen|dikkat|yardim edin|kos|kacin|imdat|soylemeyecegim|onemli degil|"
                        r"neyse|bos ver\w*|vazgectim|soylemek istedigim|ozur dilerim|affet beni)\b", restart)
            or restart.startswith(left+" ") or restart == left):
        return
    if nuanced and (before.endswith(("-", ",", ":", ";")) or _GOODBYE.fullmatch(restart)
                    or _SEARCHING.search(restart) or re.match(r"^sey (?:yani|sey|hayir|daha dogrusu|pardon)\b", restart)):
        return
    return (tone if nuanced else "redirect"), len(words(before).split())


_TURN = re.compile(r"(?<!\w)(?:ama|fakat|oysa|ancak|yine de|gerçi)\s+", re.IGNORECASE)
_SURE = re.compile(r"\b(?:eminim|eminiz|hic (?:bir )?(?:suphem|kuskum) yok|kesinlikle|kesin|"
                   r"suphesiz|elbette|belli|imkansiz|asla|yanilmam)\b")
_DOUBT = re.compile(r"\b(?:belki|sanirim|galiba|ya eger|olabilir|olabilirim|olabiliriz|"
                    r"emin degil(?:im|iz)|supheliyim|acele etmeyelim|"
                    r"(?:bir daha|yeniden) (?:dusun|incele|bak)\w*|gerekebilir|temkinli ol\w*)\b")
_RECALL = re.compile(r"\b(?:duydugunu|uyarisini|sozunu|sozlerini|soyledigini|ayrintiyi) hatirla\w*\b")
_BLOCK_RECALL = re.compile(r"\b(?:hatirlama\w*|fikrini degistirme|kusku duyma|tereddut etme|temkinli bitirme|"
                           r"suphe etme|emin bitir|tonunu degistirme|gizle\w*|fisilda\w*|bagir\w*)\b")
_GENERIC = set("ama fakat yine eger bir daha herkes kadar bile cok hic icin sonra simdi once "
               "olabilir dogru belki emin eminim degil ben sen biz siz benim senin onun bizim sizin bana sana bunu "
               "sunu nasil neden ihtimal tamam her sey var yok olay bence zaten hala zaman biraz yalniz olacak".split())

# A concession needs two contrary positions spoken to the same person.
# Match the whole ending so “haklısın sanma” and “haklısın ama” cannot pass.
_OPPOSE = re.compile(
    r"(?:(?:ama |ben )?(?:asla|olmaz)|(?:hayir |ama |ben |yok ){0,2}"
    r"(?:(?:(?:bu|boyle bir sey|o|bu is) )?(?:imkansiz|olamaz|mumkun degil|dogru degil|yanlis)|"
    r"(?:buna |sana |size |bu fikre |bu konuda sana )?(?:hic |asla )?(?:katilmiyorum|inanmiyorum|karsi cikiyorum)|"
    r"(?:(?:bunu|buna|boyle bir seyi) )?(?:kabul etmiyorum|kabul edemem|itiraz ediyorum)|"
    r"(?:(?:sen|siz) )?(?:yaniliyorsun(?:uz)?|haksizsin(?:iz)?|hakli degilsin(?:iz)?)|"
    r"ben hakliyim))")
_RESIST = re.compile(r"\b(?:itiraz ediyorum|kabul edemem|karsiyim|hakli degil\w*|yanlis\w*|"
                     r"yaniliyor\w*|imkansiz|eminim|asla|olamaz|olmaz|katilmiyorum|"
                     r"yapmam|etmem|gitmem|\w+(?:mayacagim|meyecegim|miyorum|muyorum|muyoruz|miyoruz))\b")
_AGREE = re.compile(
    r"(?:(?:ama|fakat|ancak|oysa|gerci|yok) )?(?:(?:bir dakika|dur(?: bir dakika| bir an)?|simdi anladim) )?"
    r"(?P<tentative>belki de |belki |galiba |sanirim |herhalde )?(?:(?:bu konuda|bu kez|aslinda) )?"
    r"(?:(?:sen |siz )?(?:haklisin(?:iz)?|hakliymissin(?:iz)?|hakliydin(?:iz)?|"
    r"(?P<possible>hakli olabilirsin(?:iz)?))|(?:sana|size) hak veriyorum|"
    r"(?:dedigin|dediginiz|soyledigin|soylediginiz) dogru|(?:ben )?yanilmisim)")
_STUBBORN = re.compile(r"\b(?:hak verme|hakli bulma|kabul etme|itirazdan vazgecme|"
                        r"tonunu (?:koru|degistirme)|ayni ton\w*|ofkeni (?:koru|surdur)|"
                        r"sonuna kadar|yumusama|iron\w*|kinaye\w*|igneyici|isteksizce|"
                        r"sesini yukselt\w*|haykir\w*|gizle\w*|belli etme|itiraf et)\b")
_CONCEDE_CUE = re.compile(r"\b(?:itirazin konusurken cozulsun|(?:ona |sonra )?hak ver|"
                          r"hakli (?:oldugunu|olabilecegini) (?:anla|fark et|kabul et))\b")
_FULL_CUE = re.compile(r"(?:once )?(?:itiraz et|karsi cik|ofkeyle basla|kizgin basla)"
                       r"(?: sonra)?(?: ona)? hak ver")
_ANGER_OPEN = {
    "keskin": "İlk itirazı keskin vur.",
    "kontrollü": "Öfkeni tutarak itiraz et.",
    "tutuk": "İlk itirazı zorlanarak söyle.",
    "telaşlı": "İtiraza hızlı ama net gir.",
}


class Recall(NamedTuple):
    after_word: int
    heard_back: int
    kind: str = "reconsider"
    listener: str = ""


_FAULT = re.compile(
    r"(?:(?:evet|haklisin|haklisiniz|ben) )?(?:"
    r"(?:seni|sizi) (?:(?:cok|orada|o gun|yillarca|bunca yil) )?"
    r"(?:kirdim|incittim|uzdum|beklettim|yalniz biraktim|yuzustu biraktim|hayal kirikligina ugrattim)|"
    r"(?:sana|size) (?:(?:o gun|dun) )?(?:haksizlik ettim|yalan soyledim|verdigim sozu tutmadim)|"
    r"(?:(?:yaptigimdan|yaptiklarimdan|yaptigima|soylediklerime|yaptiklarima) )?(?:cok )?pismanim|"
    r"(?:bu )?(?:benim hatamdi|benim sucumdu|hata yaptim|sozumu tutmadim|haksizdim)|"
    r"(?:seni|sizi) (?:aramaliydim|bekletmemeliydim|yalniz birakmamaliydim))")
_SORRY = re.compile(r"(?:(?:senden|sizden) )?(?:(?:cok|gercekten) )?ozur (?:dilerim|diliyorum)|"
                    r"(?:lutfen )?(?:beni (?:affet(?:in)?|bagisla(?:yin)?)|(?:affet(?:in)?|bagisla(?:yin)?) beni)")
_REASON = re.compile(r"(?:(?:seni|sizi) (?:kirdigim|incittigim|uzdugum|yalniz biraktigim|beklettigim)|"
                     r"(?:sana|size) (?:yalan soyledigim|haksizlik ettigim)|sozumu tutmadigim|"
                     r"yaptiklarim|soylediklerim)")
_FORGIVENESS = re.compile(r"beni (?:affeder|affedebilir|bagislar|bagislayabilir) mi(?:sin|siniz)")
_INSINCERE = re.compile(r"\b(?:sahte\w*|yapmacik\w*|iron\w*|kinaye\w*|gizle\w*|sakla\w*|"
                        r"ofke\w*|kizgin\w*|kaba\w*|bagir\w*|fisild\w*|alay\w*|"
                        r"belli etme\w*|rol yap\w*|numara\w*|nezaket\w*|gecistir\w*|"
                        r"umursama\w*|pismanlik yok|ozur dileme\w*|soguk\w*|tekduze\w*)\b")


def _remorse(line, cue, target, prior, *, include_plain=False):
    """A social apology is not evidence of guilt. Match the complete addressed thought."""
    from radio_personal import _words

    text = line["text"].strip()
    if (line.get("emotion") not in (None, "shame", "sorrow") or re.search(r"[!—–\d]", text)
            or text.endswith(("…", "...")) or _FAST.search(cue) or _SKIP.search(cue)
            or any(line.get(k) for k in ("trust_change", "word_reaction", "notices", "emotion_hold",
                                         "subtext", "undertone", "physical_state", "affection_hint", "hurt",
                                         "insight", "affection", "knowledge", "listening", "emotion_arc"))
            or any(line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))):
        return
    phrase = _words(text, target)
    length = len(words(text).split())
    tagged = cue == plain(APOLOGY_NOTE)
    if "?" in text:
        if prior and text.endswith("?") and text.count("?") == 1 and _FORGIVENESS.fullmatch(phrase):
            return Recall(length, 0, "apology", target["name"])
        return
    if _FAULT.fullmatch(phrase) and (cue in (plain(FAULT_NOTE), "pismanlikla soyle", "mahcup soyle")
                                    or phrase.endswith("pismanim") or line.get("emotion") == "shame"):
        return Recall(length, 0, "own_fault", target["name"])
    # Keep the reason connected to the verb. No inserted hesitation at “için”.
    reason, _, apology = phrase.partition(" icin ")
    if apology and _REASON.fullmatch(reason) and _SORRY.fullmatch(apology):
        return Recall(length, 0, "apology", target["name"])
    if _SORRY.fullmatch(phrase):
        if tagged or prior or line.get("emotion") == "shame":
            return Recall(length, 0, "apology", target["name"])
        if include_plain and "…" not in text and "..." not in text:
            return Recall(length, 0, "plain_apology", target["name"])
    for point in _BREAK.finditer(text):
        lead = _words(text[:point.start()], target)
        tail = _words(text[point.end():], target)
        if not _SORRY.fullmatch(tail):
            continue
        if (_FAULT.fullmatch(lead) or (lead in ("ben", "ben sana", "ben size", "nasil soylesem")
                and point.group().strip() in ("…", "...") and (tagged or prior))):
            return Recall(len(words(text[:point.start()]).split()), 0, "halting_apology", target["name"])


_SOFTEN = re.compile(r"(?:(?:seni|sizi) (?:affetmek|bagislamak) istiyorum|"
                     r"(?:ozrunu|ozrunuzu|bunu) duymak (?:bana )?iyi geldi|"
                     r"(?:sana|size) inanmak istiyorum|(?:ozrun|ozrunuz) benim icin (?:cok )?onemli)")
_NOT_READY = re.compile(r"(?:(?:ama|yine de|fakat|yalniz) )?(?:(?:(?:sana |size )?(?:hala |henuz )?|"
                        r"(?:hala|henuz) (?:sana|size) )"
                        r"(?:cok |biraz )?(?:kirginim|incinmisim|hazir degilim|unutamiyorum)|"
                        r"(?:hala )?canim (?:hala )?yaniyor|(?:o gunu |olanlari )(?:hala )?unutamiyorum)")
_TIME_REQUEST = re.compile(r"(?:bana (?:biraz |biraz daha )?zaman ver(?:in)?|"
                           r"(?:biraz |biraz daha )?zamana ihtiyacim var|henuz hazir degilim)")


def _apology_reply(line, cue, target):
    """Keep a qualified opening distinct from forgiveness, outright refusal or a polite delay."""
    from radio_personal import _words

    text = line["text"]
    hurt = line.get("hurt") or {}
    if (line.get("emotion") not in (None, "sorrow", "doubt") or _SKIP.search(cue) or _FAST.search(cue)
            or (hurt and (hurt.get("name") != target["name"] or hurt.get("phase") not in ("held", "trace", "distance")))
            or any(line.get(k) for k in ("emotion_hold", "notices", "word_reaction", "trust_change", "affection_hint"))
            or re.search(r"[?!—–\d]", text) or text.rstrip().endswith(("…", "..."))):
        return
    phrase = _words(text, target)
    if _TIME_REQUEST.fullmatch(phrase) and cue == plain(REPLY_NOTE):
        return Recall(len(words(text).split()), 1, "need_time", target["name"])
    for point in re.finditer(r"…|\.{3}|[.,;](?=\s)|\s+(?=(?:ama|fakat|yine de)\s)", text, re.I):
        left = _words(text[:point.start()], target)
        right = _words(text[point.end():], target)
        if _SOFTEN.fullmatch(left) and _NOT_READY.fullmatch(right):
            return Recall(len(words(text[:point.start()]).split()), 1, "torn_reply", target["name"])


def _concession(line, cue):
    """Locate the earliest unambiguous boundary before a change of stance."""
    text = line["text"]
    if (line.get("emotion") not in (None, "anger", "doubt") or _BLOCK_RECALL.search(cue)
            or _FAST.search(cue) or _STUBBORN.search(cue) or _SKIP.search(cue)
            or re.search(r"[?\d—–]", text) or text.rstrip().endswith(("…", "..."))
            or any(line.get(k) for k in ("emotion_arc", "emotion_hold", "subtext", "undertone", "trust",
                                         "trust_change", "knowledge", "physical_state", "sound_reaction",
                                         "listening", "physical_beat", "sound_reply", "sound_beat", "hurt",
                                         "perception", "insight", "affection", "turn_return", "pace_turn"))
            or any(line.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))):
        return
    marked = _CONCEDE_CUE.search(cue)
    if line.get("emotion") == "anger" and not marked:
        return
    for point in re.finditer(r"…|\.{3}|[.!;,](?=\s)|\s+(?=(?:ama|fakat|ancak|oysa|gerçi)\s)", text, re.I):
        first = plain(text[:point.start()])
        tail = _AGREE.fullmatch(plain(text[point.end():]))
        if not tail or not first or len(first.split()) > 16:
            continue
        if not _OPPOSE.fullmatch(first):
            # A writer cue may clarify a less formulaic objection. Never
            # treat a second agreement or a conditional as an objection.
            if (not marked or len(first.split()) < 2 or _DOUBT.search(first) or not _RESIST.search(first)
                    or re.search(r"\b(?:haklisin\w*|katiliyorum|dogru|eger|keske|sanma\w*|"
                                 r"ama|fakat|ancak|oysa|gerci|itirazim yok)\b", first)):
                continue
        tentative = bool(tail["tentative"] or tail["possible"])
        if line.get("emotion") == "doubt" and not tentative:
            return
        return Recall(len(words(text[:point.start()]).split()), 1, "consider" if tentative else "concede")


def _same_noun(a, b):
    """Compare one Turkish case ending after plain() folds ç/c, ğ/g and vowel harmony."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    suffix = long[len(short):]
    if not suffix:
        return False
    if suffix in ("i", "u", "a", "e"):
        softened = {"p": "b", "t": "d", "k": "g"}.get(short[-1])
        if softened and long.startswith(short[:-1]+softened):
            return True
        return long.startswith(short)
    if suffix in ("yi", "yu", "ya", "ye", "ni", "nu", "na", "ne"):
        return short[-1] in "aeiou" and long.startswith(short)
    return suffix in ("da", "de", "ta", "te", "dan", "den", "tan", "ten") and long.startswith(short)


def _detail_in(tail, source):
    """Match a concrete two-word detail, allowing a case ending on the noun."""
    heard = plain(source).split()
    pairs = list(zip(heard, heard[1:]))
    ending = tail.split()
    for a, b in zip(ending, ending[1:]):
        if min(len(a), len(b)) < 3 or a in _GENERIC or b in _GENERIC:
            continue
        for x, y in pairs:
            if a != x or len(y) < 3 or y in _GENERIC or len(a)+min(len(y), len(b)) < 8:
                continue
            if _same_noun(b, y):
                return True
    return False


def _doubt_turn(text, cue):
    """Require a confident statement and a real change of stance in the spoken words."""
    if (_SKIP.search(cue) or _FAST.search(cue) or _BLOCK_RECALL.search(cue)
            or re.search(r'[“”"«»‘—–]|\d', text) or _REPORT.search(plain(text))):
        return
    switches = list(_TURN.finditer(text))
    if len(switches) != 1:
        return
    point, = switches
    first = text[:point.start()].rstrip()
    left, right = plain(first), plain(text[point.end():])
    if (len(left.split()) < 2 or len(right.split()) < 3 or "?" in first
            or _DOUBT.search(left) or "emin degil" in left
            or re.search(r"\b(?:kesin degil\w*|suphem var|kuskum var|emin olama\w*)\b", left)
            or not (_SURE.search(left) or re.search(r"\b(?:emin|kararli|kendinden emin) (?:basla|gir)\b", cue))
            or not (_DOUBT.search(right) or (right.startswith("ya ") and text.rstrip().endswith("?")))):
        return
    return len(words(first).split()), right


def recalls(script, scene):
    """Index the earlier speaker's line only inside an unbroken, addressed conversation."""
    enabled = script.get("concession_style") == CONCESSION_STYLE
    recall = script.get("recall_style") == RECALL_STYLE
    apologies = script.get("apology_style") == APOLOGY_STYLE
    replies = script.get("apology_reply_style") == REPLY_STYLE
    confessions = script.get("confessor_style") == radio_confessor.STYLE
    if not (enabled or recall or apologies or confessions) or script.get("rethink_style") != STYLE:
        return {}
    import radio_address
    import radio_context
    import radio_emotion
    import radio_habits
    import radio_subtext

    cast = script.get("cast") or {}
    lines = scene["lines"]
    members = {t["speaker"] for t in lines if t.get("speaker") != "N" and t.get("perspective", "scene") == "scene"}
    history, decisions = [], {}
    pending = heard = None
    last = -4
    frames = radio_context.frames({"scenes": [scene]})
    for i, (line, frame) in enumerate(zip(lines, frames, strict=True)):
        actor = line["speaker"]
        apology, heard = heard, None
        other = radio_address.listener(line, cast, members)
        text = line["text"]
        cue = plain(radio_emotion._parts(line, script)[1])
        if (not other or frame != "present" or line.get("perspective", "scene") != "scene"
                or (line.get("space") or scene.get("space")) in ("telephone", "none")
                or line.get("pause_ms", 0) < 0 or radio_habits.in_disguise(script, line)
                or line.get("projection") or line.get("movement") not in (None, "none", "still", "near")
                or radio_address._QUOTED.search(text) or _REPORT.search(plain(text))):
            history.clear()
            pending = None
            continue
        if apologies:
            # Allow one intervening reply by the addressee, never an unrelated exchange.
            pair = actor, other
            target = cast.get(other) or {}
            if (scene.get("space") == "telephone" or not target.get("name") or not (cast.get(actor) or {}).get("name")
                    or cast[actor]["name"] == target["name"] or radio_emotion._time_cut(line)
                    or _INSINCERE.search(cue) or radio_subtext.deceptive(line, script)):
                pending = None
            else:
                prior = pending and pending[0] == pair and i-pending[1] <= 2
                moment = _remorse(line, cue, target, prior, include_plain=replies)
                if replies and moment and moment.kind in (*APOLOGIES, "plain_apology"):
                    if line.get("pause_ms", 0) <= 900:
                        heard = other, actor
                    # The words may affect the listener without directing the speaker to feel shame.
                    if moment.kind == "plain_apology":
                        moment = None
                elif not moment and apology == pair:
                    moment = _apology_reply(line, cue, target)
                if moment:
                    decisions[i] = moment
                    pending = (pair, i) if moment.kind == "own_fault" and line.get("pause_ms", 0) <= 900 else None
                elif (pending and (pair != pending[0][::-1] or i != pending[1]+1
                                   or line.get("pause_ms", 0) > 900 or line.get("emotion") == "anger")):
                    pending = None
        if (enabled and history and history[-1][1:3] == (other, actor) and i-last >= 4
                and not history[-1][3].rstrip().endswith(("…", "...", "—", "–"))
                and not radio_emotion._time_cut(line) and not radio_emotion._time_cut(lines[i-1])
                and lines[i-1].get("after", "none") == "none" and lines[i-1].get("pause_ms", 0) <= 700
                and (change := _concession(line, cue))):
            decisions[i] = change
            last = i
        turn = _doubt_turn(text, cue) if recall else None
        if turn and line.get("emotion") in (None, "doubt") and i-last >= 4:
            cut, tail = turn
            sources = []
            for j, who, to, said in reversed(history):
                if {who, to} != {actor, other}:
                    break
                if (who == other and not said.rstrip().endswith(("?", "…", "...", "—"))
                        and (_detail_in(tail, said) or (j == i-1 and _RECALL.search(cue)
                             and re.search(r"\b(?:dedigin\w*|soyledigin\w*|uyarin\w*|sozlerin\w*)\b", tail)))):
                    sources.append(j)
            if len(sources) == 1:
                decisions[i] = Recall(cut, i-sources[0])
                last = i
        history = (history+[(i, actor, other, text)])[-4:]
    if confessions:
        for i, item in radio_confessor.decisions(script, scene).items():
            decisions.setdefault(i, Recall(*item))
    return decisions


def thought(text, cue):
    """Locate one playable change within a line, including a concluding question."""
    if (not text or re.search(r'[“”"«»‘—–]|\d|(?<!\w)[’\x27]|[’\x27](?!\w)', text)
            or _REPORT.search(plain(text)) or _SKIP.search(cue) or _FAST.search(cue)
            or len(re.findall(r"…|\.{3}", text)) > 1):
        return
    matches = []
    for point in _POINT.finditer(text):
        before, after = text[:point.start()], text[point.end():].strip()
        left, right = plain(before), plain(after)
        if not left or not right or after.startswith(("…", "...")):
            continue
        suspended = point.group() in ("…", "...")
        if re.match(r"(?:cabuk|kos|kacin|hemen|dikkat|yardim edin)\b", right):
            return
        if _REVISION.search(cue) and _NEW_PLAN.match(right):
            kind = "revise"
        elif (_LINK.search(cue) and _INFERENCE.match(right)
              or suspended and re.match(r"dur bakayim .+", right) and after.endswith("?")):
            kind = "connect"
        elif (suspended and _CERTAINTY.search(cue)
              and (re.search(r"\b(?:kadariyla|sanirim|galiba|belki|emin degilim|bir bakayim)$", left)
                   or re.match(r"(?:evet|tamam|iste|simdi) ", right))):
            kind = "settle"
        elif (not after.endswith("?")
              and (suspended and (_SEARCHING.search(left) or _WORD.search(cue))
                   or point.group() == "?" and _SEARCHING.search(left) and _WORD.search(cue))):
            kind = "find_word"
        else:
            continue
        matches.append((kind, len(words(before).split())))
    if len(matches) == 1:
        return matches[0]


def redundant_note(part):
    """Replace the writer's shorthand only when it is the entire instruction."""
    cue = plain(part)
    return cue == plain(CONCESSION_NOTE) or _FULL_CUE.fullmatch(cue)


def performance(kind, local, actor=None):
    """Use an existing directed stop instead of asking for a second one."""
    if kind in radio_confessor.KINDS:
        cue = READINGS[kind].cue
        habit = ((actor or {}).get("speech") or {}).get("conflict")
        if habit == "çekinir":
            cue = cue.replace("hafif telaşla", "çekinerek").replace("biraz tedirgin biçimde", "çekinerek")
        elif habit == "kendini savunur":
            cue = cue.replace("hafif telaşla", "kendini savunur gibi").replace("biraz tedirgin biçimde", "aceleyle")
        return cue
    pause = re.search(r"\b(?:dur|durup|durakla|duraksayarak)\b", plain(local))
    if kind in APOLOGY_REPLIES:
        cue = READINGS[kind].cue
        if ((actor or {}).get("speech") or {}).get("conflict") == "çekinir":
            cue = cue.replace("hafifçe toparlan", "bir an çekin")
        return cue
    if kind in REMORSE:
        cue = READINGS[kind].cue
        if pause:
            cue = cue.replace("İlk sözden sonra bir an çekin.", "İlk sözde mahcubiyetin sezilsin.")
        if ((actor or {}).get("speech") or {}).get("conflict") == "çekinir":
            cue = cue.replace("Özrü açıkça söyle.", "Çekinerek de olsa özrü net söyle.")
        return cue
    if kind in FAREWELLS:
        cue = READINGS[kind].cue
        if pause:
            cue = cue.replace("Son heceyi bitir, bir an dur.", "Son heceyi net bırak.")
        habit = ((actor or {}).get("speech") or {}).get("conflict")
        if habit == "çekinir":
            cue = cue.replace("Açılacak gibi başla.", "Söze hafifçe çekinerek gir.").replace(
                "Son vurguda kendini tut.", "Son vurguda bir an çekin.")
        if habit == "yatıştırır":
            cue = cue.replace("sıcak ve net vedalaş.", "ona güven vererek vedalaş.").replace(
                "Son vurguda kendini tut.", "Son vurgunda ona güven ver.")
        return cue
    if kind in RESTARTS:
        cue = RESTARTS[kind].cue
        if pause:
            cue = re.sub(r", (?:bir an|kısaca) dur\.", ".", cue)
        return cue
    if kind == "redirect":
        cue = READINGS[kind].cue
        if pause:
            cue = cue.replace("Son heceyi tamamlayıp kısaca dur.", "Son heceyi net bırak.")
        return cue
    if kind in CONCESSIONS:
        cue = READINGS[kind].cue
        if re.search(r"\b(?:ofke\w*|kizgin\w*)\b", plain(local)):
            manner = ((actor or {}).get("speech") or {}).get("anger")
            cue = _ANGER_OPEN.get(manner, "Öfken ilk vurguda duyulsun.") + cue.partition(".")[2]
        return cue.replace(" Bir an dur.", "") if pause else cue
    if kind in THOUGHTS and pause:
        return {
            "find_word": "Sözü bulunca doğal hızına dön.",
            "connect": "Bağlantıyı o anda kur, sesin hafifçe canlansın.",
            "settle": "Sesini yükseltmeden netleş.",
            "revise": "Yeni kararına ağırlık ver.",
            "reconsider": "İlk sözde eminsin. Duyduğun ayrıntı aklına gelince temkinli, net bitir.",
        }[kind]
    return READINGS[kind].cue


_OWN_WORDS = re.compile(r"(?:(?:sana|size) )?(?:boyle|oyle) (?:konusmamaliydim|soylememeliydim|dememeliydim)|"
                        r"(?:seni|sizi) (?:kirmak|incitmek) istemedim|(?:cok )?agir konustum|"
                        r"(?:bu )?sozum (?:cok )?agir oldu|(?:oyle|boyle) demek istemedim")


def regrets_words(text):
    """Only an explicit retraction, with the partner's reaction established separately."""
    if re.search(r'[?…“”"«»]|\.{2}|[—–]', text):
        return False
    statement = plain(text)
    return bool(_REGRET.fullmatch(statement) or _OWN_WORDS.fullmatch(statement))


def identify(text, cue):
    """Require a single unambiguous switch. Never infer regret from an apology alone."""
    if (not text or re.search(r'[“”"«»‘?]|\d|(?<!\w)[’\x27]|[’\x27](?!\w)', text)
            or _REPORT.search(plain(text)) or _SKIP.search(cue)):
        return
    matches = []
    for point in _BREAK.finditer(text):
        before, after = text[:point.start()].strip(), text[point.end():].strip()
        if not before or not after or not words(before):
            continue
        marker = point.group().strip()
        broken = marker in ("—", "–", "…", "...")
        tail = plain(after)
        if marker != "," and (_REGRET.fullmatch(tail)
                or (tail in ("ozur dilerim", "affet beni", "beni affet")
                    and re.search(r"\b(?:pisman\w*|incittigini anla)\b", cue))):
            kind = "regret"
        elif broken and _WITHDRAW.fullmatch(tail):
            kind = "withdraw"
        elif (re.match(r"^daha dogrusu \w", tail)
              or (broken and _CHANGE.match(after) and not _WITHDRAW.fullmatch(tail))
              or (broken and re.match(r"^(?:yani|demek istedigim|yok yok) \w", tail)
                  and re.search(r"\b(?:duzelt\w*|yanildigini)\b", cue))):
            kind = "correct"
        else:
            continue
        matches.append((kind, len(words(before).split())))
    if len(matches) == 1:
        return matches[0]


def _choice(script, text, cue, recall=None, *, speaker=None, tone=None):
    if recall and recall.kind in radio_confessor.KINDS and script.get("confessor_style") == radio_confessor.STYLE:
        return recall.kind, recall.after_word
    if recall and recall.kind in APOLOGY_REPLIES and script.get("apology_reply_style") == REPLY_STYLE:
        return recall.kind, recall.after_word
    if recall and recall.kind in REMORSE and script.get("apology_style") == APOLOGY_STYLE:
        return recall.kind, recall.after_word
    if (recall and recall.kind in CONCESSIONS and script.get("concession_style") == CONCESSION_STYLE
            and script.get("rethink_style") == STYLE):
        return recall.kind, recall.after_word
    choice = identify(text, cue)
    if choice or script.get("rethink_style") != STYLE:
        return choice
    if recall and recall.kind == "reconsider" and script.get("recall_style") == RECALL_STYLE:
        return recall.kind, recall.after_word
    if parting := farewell(script, text, cue, speaker):
        return parting
    if script.get("redirect_style") == REDIRECT_STYLE and (change := redirect(text, cue, tone)):
        return change
    return thought(text, cue)


def confession(script, original, turn, beat, actor, recall):
    """Save one playable change of intention without inserting a spoken stage direction."""
    if (not recall or recall.kind not in radio_confessor.KINDS
            or script.get("confessor_style") != radio_confessor.STYLE
            or turn.get("_response") not in (None, "admit")
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_entrance", "_handoff", "_yield_floor",
                                         "_offer_sentence", "_finish_sentence"))
            or any(original.get(k) for k in ("emotion_arc", "hesitation_after", "focus_word", "turn_return",
                                              "pace_turn", "hurt", "affection", "perception", "notices"))
            or original.get("emotion") == "neutral" or turn.get("_identity_protected")
            or (beat and (beat.get("emotion") not in ("shame", "worry", "sorrow")
                          or beat.get("stage") not in ("begin", "carry") or beat.get("unresolved")))):
        return
    if script.get("rethink_locked"):
        saved = original.get("rethink")
        return saved if valid(saved, (recall.kind, recall.after_word), recall) else None
    target = READINGS[recall.kind].wait_ms
    if target:
        target += {"atik": -30, "ölçülü": 35}.get((actor.get("speech") or {}).get("pace"), 0)
    return dict(kind=recall.kind, after_word=recall.after_word, heard_back=recall.heard_back,
                listener=recall.listener, target_ms=target)


def direction(script, original, turn, beat, local, space, actor, *, address=None, recall=None):
    if recall and recall.kind in radio_confessor.KINDS:
        return  # Already considered alongside disclosure and voice identity.
    if (space == "telephone" or original.get("space") == "telephone"
            or original.get("action_frame") == "reported" or original.get("emotion") == "neutral"
            or original.get("pause_ms", 0) < 0 or turn.get("_response") not in (None, "repair", "search", "evade")
            or any(turn.get(k) for k in ("_wait", "_interrupted", "_entrance", "_handoff",
                                         "_yield_floor", "_offer_sentence", "_finish_sentence"))
            or any(original.get(k) for k in ("emotion_arc", "trust", "knowledge", "listening", "perception",
                                             "physical_beat", "sound_reply", "sound_beat", "subtext", "projection",
                                             "turn_return", "focus_word", "word_focus", "pace_turn",
                                             "hesitation_after"))
            or any(original.get(k, "none") != "none" for k in ("before", "during", "after", "music_cue"))
            or (beat and (beat.get("stage") in ("held", "peak") or beat.get("source") == "exchange"))):
        return
    choice = _choice(script, original["text"], plain(local), recall, speaker=original.get("speaker"),
                     tone=restart(script, original))
    if not choice:
        return
    kind, cut = choice
    # A generic dodge after a question must not mask a specific restart within the answer.
    if turn.get("_response") == "evade" and kind not in RESTARTS:
        return
    if kind in RESTARTS and any(original.get(k) for k in ("face_reaction", "averted_gaze", "reply_preparation",
                                                          "phrase_intent", "emotion_hold", "private_exchange")):
        return
    if kind in (*REDIRECTS, *FAREWELLS, *REMORSE, *APOLOGY_REPLIES) and (
            original.get("perspective", "scene") != "scene" or original.get("speaker") == "N" or space == "none"
            or any(original.get(k) for k in ("trust_change", "word_reaction", "notices"))):
        return
    if kind in THOUGHTS:
        # A mild trace of the earlier feeling can stay in the delivery. Don't
        # flatten active emotion, a trust change or a response to another actor.
        local_doubt = (kind in ("reconsider", "consider") and beat and beat.get("emotion") == "doubt"
                       and beat.get("stage") == "begin" and beat.get("source") in ("script", "direction"))
        local_shame = (kind in REMORSE and beat and beat.get("emotion") in ("shame", "sorrow")
                       and beat.get("source") in ("script", "direction", "memory")
                       and beat.get("stage") in ("begin", "rise", "carry"))
        unsettled = kind in APOLOGY_REPLIES
        local_sorrow = (unsettled and beat and beat.get("emotion") in ("sorrow", "doubt")
                        and beat.get("source") in ("script", "direction", "memory")
                        and beat.get("stage") in ("begin", "rise", "carry"))
        if (turn.get("_response") == "repair"
                or (address and (not address["reply"] or address.get("trust") or address.get("relation") == "kuşku"))
                or (original.get("hurt") and not unsettled)
                or any(original.get(k) for k in ("affection", "undertone", "insight", "physical_state"))
                or (beat and not local_doubt and not local_shame and not local_sorrow and not (
                    beat.get("source") == "memory" and beat.get("stage") == "carry"
                    and beat.get("strength", 1) <= .5 and not beat.get("unresolved")))):
            return
    elif address or turn.get("_response") == "search":
        return
    if script.get("rethink_locked"):
        saved = original.get("rethink")
        return saved if valid(saved, choice, recall) else None
    pace = (actor.get("speech") or {}).get("pace")
    target = READINGS[kind].wait_ms
    if target:
        target += {"atik": -30, "ölçülü": 35}.get(pace, 0)
    result = {"kind": kind, "after_word": cut, "target_ms": target}
    if kind in REMORSE or kind in APOLOGY_REPLIES:
        result["listener"] = recall.listener
    elif recall and kind == recall.kind:
        result["heard_back"] = recall.heard_back
    return result


def valid(saved, choice, recall=None):
    return (isinstance(saved, dict) and choice and (saved.get("kind"), saved.get("after_word")) == choice
            and (choice[0] not in radio_confessor.KINDS or (recall and saved.get("listener") == recall.listener
                                                          and saved.get("heard_back") == recall.heard_back))
            and (choice[0] not in ("reconsider", *CONCESSIONS) or (recall and type(saved.get("heard_back")) is int
                                              and saved["heard_back"] == recall.heard_back))
            and type(saved["after_word"]) is int and type(saved.get("target_ms")) is int
            and (choice[0] not in (*REMORSE, *APOLOGY_REPLIES)
                 or (recall and saved.get("listener") == recall.listener))
            and (READINGS[choice[0]].wait_ms or saved["target_ms"] == 0)
            and saved["target_ms"]-READINGS[choice[0]].wait_ms in (-30, 0, 35))


def freeze(script, scenes):
    """Keep only decisions that fit beside the voice identity and local direction."""
    if script.get("rethink_style") not in STYLES or script.get("rethink_locked"):
        return
    for scene, directed in zip(script["scenes"], scenes, strict=True):
        turns = (t for take in directed["lines"] for t in take.get("turns", [take]))
        for line, turn in zip(scene["lines"], turns, strict=True):
            line.pop("rethink", None)
            if turn.get("_rethink"):
                line["rethink"] = dict(turn["_rethink"])
    script["rethink_locked"] = True


def mark(script, rows, lines):
    if script.get("rethink_style") not in STYLES or not script.get("rethink_locked"):
        return
    from radio_emotion import _parts

    history = {}
    offset = 0
    for scene in script.get("scenes", ()):
        history.update({offset+i: note for i, note in recalls(script, scene).items()})
        offset += len(scene["lines"])
    for index, (row, line) in enumerate(zip(rows, lines, strict=True)):
        saved = line.get("rethink")
        recall = history.get(index)
        if not saved or row["mode"] != "scene":
            continue
        if isinstance(saved, dict) and saved.get("kind") in radio_confessor.KINDS:
            start = index - recall.heard_back if recall else -1
            if (start < 0 or row.get("name") != line.get("character")
                    or (saved["kind"] in radio_confessor.ANSWER
                        and not (lines[index-1].get("pace_turn") or {}).get("played"))
                    or any(r["scene"] != row["scene"] or r.get("reply_alignment") == "uncertain"
                           or r.get("_overlap") or r.get("_intentional") or r.get("_projected")
                           or r.get("space") == "telephone" or r.get("action_frame") == "reported"
                           or r["name"] != lines[n].get("character")
                           for n, r in enumerate(rows[start:index+1], start))):
                continue
        choice = _choice(script, line["text"], plain(_parts(line, script)[1]), recall,
                         speaker=line.get("speaker"), tone=restart(script, line))
        if valid(saved, choice, recall):
            row["rethink"] = dict(saved, status="directed")
            if recall and recall.heard_back and saved["kind"] == recall.kind:
                row["rethink"]["from_line"] = row["line"]-recall.heard_back
            row["_keep_air"] = True
