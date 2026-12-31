"""Speech patterns belong to named roles in one book, never to a voice or a slot."""

import re

import radio_confessor
import radio_line_arc
import radio_face
import radio_sentence
import radio_smile
import radio_smalltalk
from radio_profiles import actor_index, plain
from radio_reaction import plain as fold

STYLE = "speech-v1"
RHYTHM_STYLE = "character-rhythm-v1"
RELATION_STYLE = "relationship-v1"
# An acting cue and a preference for the quiet part of an ordinary handoff.
# Never change playback speed, syllable duration or the actor's pitch.
RHYTHMS = {
    "curious": ("Soruyu merakla yakala. Son heceyi net bırak.", -115),
    "wry": ("Şakayı belli etmeden, son söze hafifçe yaslan.", 95),
    "measured": ("Düşünceni tart, sözü kesin bitir.", 135),
    "flowing": ("Düşünceleri doğal bir nefesle bağla.", -45),
    "brisk": ("Çabuk karşılık ver, heceleri tam söyle.", -75),
}
_FIXED = re.compile(r"\b(?:acele\w*|hemen|yavas\w*|agir agir|agir(dan)? al|durak\w*|"
                    r"bekle\w*|tek nefeste|soluk\w*|ara ver|es ver|es birak|hizlan\w*|"
                    r"fisild\w*|bagir\w*|kiligin\w*|taklit\w*|yasli\w*|ihtiyar\w*|"
                    r"tereddut\w*|kesik kesik|duz oku|dedi|diyordu|diye sordu)\b")
_MASK = re.compile(r"\b(?:kiligin[ad]\w*|kiliga gir\w*|takli[dt]\w*|kimligini gizle\w*|"
                   r"(?:yasli|ihtiyar)\b.{0,38}\b(?:sesi\w*|gibi))\b")
_HIDDEN = re.compile(r"\b(?:kiligini|kilik degistir\w*|kimligini sakla\w*)\b")


def in_disguise(script, *turns):
    """Don't reveal a relationship via the reply to an assumed identity."""
    relational = script.get("relationship_style") == RELATION_STYLE
    if not relational and script.get("rhythm_style") != RHYTHM_STYLE:
        return False
    for line in turns:
        if not line or line.get("speaker") == "N" or line.get("perspective", "scene") != "scene":
            continue
        actor = (script.get("cast") or {}).get(line.get("speaker")) or {}
        local = (line.get("direction") or "").removeprefix((actor.get("delivery") or "").strip())
        cue = fold(local)
        if _MASK.search(cue) or (relational and _HIDDEN.search(cue)):
            return True
    return False


def rhythm(actor, line, beat=None):
    """Prefer a book-local trait supported by this turn. No speaker or voice defaults."""
    speech = clean(actor.get("speech"))
    beat = beat or {}
    if (not speech or line.get("speaker") == "N" or line.get("perspective", "scene") != "scene"
            or line.get("space") == "telephone" or line.get("emotion") == "neutral"
            or (beat.get("emotion") or line.get("emotion")) in ("anger", "fear", "sorrow", "surprise", "urgency")
            or beat.get("source") in ("exchange", "mask", "news") or beat.get("unresolved")
            or beat.get("stage") in ("held", "peak")
            or any(line.get(field) for field in ("projection", "physical_beat", "undertone",
                                                  "perception", "insight", "sound_reply", "listening"))):
        return None
    text = line.get("text", "").strip()
    local = (line.get("direction") or "").removeprefix((actor.get("delivery") or "").strip()).strip()
    cue = fold(local)
    if (len(text.split()) < 3 or text.endswith(("…", "...", "!", "—"))
            or re.search(r'[“”«»"]', text) or _FIXED.search(cue)
            or re.search(r"\b(?:dedi|demisti|diyordu|diye sordu)\b", fold(text))):
        return None
    humor = fold(speech.get("humor", ""))
    if (re.search(r"\b(?:kuru|ince)\b", humor)
            and not re.search(r"\b(?:yok\w*|degil\w*|sevmez|kullanmaz|kacin\w*)\b", humor)
            and re.search(r"\b(?:sakaci\w*|saka yap|takil|espri yap|muzip\w*)\b", cue)
            and not re.search(r"\b(?:birak\w*|sakasiz|ciddi\w*|yapma\w*|olma\w*|degil\w*|kacin\w*)\b", cue)):
        return "wry"
    if speech.get("syntax") == "soru ağırlıklı" and "?" in text and not re.search(
            r"\b(?:gecistir\w*|retorik|sitem\w*)\b", cue):
        return "curious"
    return {"ölçülü": "measured", "akıcı": "flowing", "atik": "brisk"}.get(speech.get("pace"))


PACE = {"ölçülü": "Ölçülü ilerle.", "akıcı": "Akıcı konuş.", "atik": "Çevik ve net konuş."}
BREATH = {"kısa": "kısa bir nefes payı bırak.", "rahat": "rahatça soluk al.",
          "bağlı": "akışı bozmadan soluk al."}
EMPHASIS = {"yumuşak": "Vurgun yumuşak olsun.", "net": "Vurguyu net bir söyleyişle ver.",
            "ritmik": "Vurguyu ritimle duyur."}
REACTION = {"keskin": "Vurguları keskinleştir.", "tutuk": "İlk söze çekinerek gir.",
            "kontrollü": "Gerilimi dizginle.", "telaşlı": "Telaşı heceleri yutmadan duyur."}
SURPRISE = ("soğukkanlı", "temkinli", "kolay irkilir")
CONFLICT = {"çekinir": "flinch", "kendini savunur": "defend", "yatıştırır": "soothe"}
ADDRESS = {"samimi": "İçten seslen.", "resmi": "Resmiyeti koru.",
           "mesafeli": "Mesafeni koru.", "şefkatli": "Şefkatle seslen."}
# The listener's role relative to the speaker. Trust and suspicion are temporary.
RELATIONS = ("ebeveyn", "evlat", "kardeş", "eş", "dost", "amir", "ast")
FIELDS = {"pace": "Tempo", "breath": "Nefes", "emphasis": "Vurgu",
          "syntax": "Cümleler", "words": "Sözcük seçimi", "humor": "Mizah",
          "anger": "Öfkelendiğinde", "fear": "Korktuğunda", "surprise": "Ani ses duyduğunda",
          "conflict": "Kendisine çıkışıldığında"}


def _choice(values):
    return {"type": "string", "enum": list(values)}


SCHEMA = {"type": "object", "properties": {
    "breath": _choice(BREATH), "emphasis": _choice(EMPHASIS),
    "pace": _choice(PACE), "syntax": _choice(("kısa", "bağlantılı", "soru ağırlıklı", "değişken")),
    "words": {"type": "string", "maxLength": 60}, "humor": {"type": "string", "maxLength": 36},
    "anger": _choice(REACTION), "fear": _choice(REACTION),
    "surprise": _choice(SURPRISE),
    "conflict": _choice(CONFLICT),
    "address": {"type": "array", "maxItems": 5, "items": {
        "type": "object", "properties": {"name": {"type": "string", "maxLength": 100},
                                          "form": _choice(ADDRESS), "relation": _choice(RELATIONS)},
        "required": ["name", "form"]}},
}}
WRITE = ("\nHer kişinin speech kaydını repliklerine yansıt. Cümle yapısı ve kelimeleri kişiye, "
         "hitabı muhataba göre kur. Aynı kişi farklı muhataplara farklı yakınlıkta konuşabilir. "
         "Oyuncu o anda fiziksel bir bileti, mektubu veya kâğıdı gerçekten gösteriyorsa direction "
         "içinde ayrı cümle olarak ‘Bileti göster.’, ‘Mektubu göster.’ veya ‘Kâğıdı göster.’ yaz. "
         "Geçmişteki bir alışverişte, ekranda veya yalnızca bahsi geçtiğinde bu hareketi ekleme. "
         "O anki niyet önceliklidir. Hitabı belli etmek için isim ekleme. "
         "Anlamı değiştiren bir karşıtlık, düzeltme, ikna gerekçesi veya belirgin bir sorunun cevabında "
         "focus_word için replikte bir kez geçen tek sözcüğü aynen seç. Kişi soruluyorsa kişiyi, "
         "zaman soruluyorsa zamanı öne çıkar. Belirsiz veya sıradan sözlerde null bırak. "
         "Vurguyu text içinde işaretleme, direction içinde tekrarlama. "
         "Yalnız konuşan o anda doğrudan muhatabından kuşkulanıyorsa direction içine ayrı cümle olarak "
         "“Karşındakinden kuşkulan.” yaz. Habere veya üçüncü kişiye dair kuşkuda kullanma. "
         "Mizahı yalnız yerinde kullan. Gerilimde kişiye özgü tepkiyi "
         "direction ile oynat. Çıkışan kişi repliğin sonunda hâlâ öfkeliyse emotion=anger ver. "
         "Kaynakta açıkça sesini yükseltiyorsa direction içine ayrı cümle olarak “Sesini yükselt.”, "
         "öfkesini kontrol ediyorsa “Öfkeni dizginle.” yaz. Ünlemden ses şiddeti çıkarma. "
         "Cevabı kaynaktaki niyete ve dinleyenin conflict özelliğine göre kur. "
         "Karakter üstelemeyi sürdürüyorsa baskıyı muhatabın mizacına göre oynat. "
         "Kaynakta gerçekten karşısındakini yatıştırıyorsa o repliğin direction alanına ‘Onu yatıştır.’ yaz. "
         "Gerilim yavaşça çözülsün. Özrü ve barışmayı ayır. "
         "Yalnız konuşanın muhatabına güveni o anda açıkça sarsılırsa trust_change=lost, "
         "sarsılan güvenin onarıldığına dair ilk somut adımı kendisi kabul ederse repair, "
         "yeniden güvendiği kesinleşirse restored yaz. Özür, söylenti, soru ve tahminde null bırak. "
         "Güven değişimini sonraki konuşmalara yansıt, göstermek için replik uydurma. "
         "Yakınlık gelişirse yalnız o muhataba karşı tonu kademeli yumuşat. Unvanları ve hitap biçimini koru. "
         "Sahne sayısını yakınlık sayma, tarafların aynı duyguyu paylaştığını varsayma. "
         "Kaynakta yoksa barışma veya yeni bir tartışma ekleme. "
         "Yalnız kaynakta açık dayanağı olan gizleme anında subtext seç. Korkuyu örterse fear, "
         "kaygısını gizlerse worry, hüznünü saklarsa sorrow, öfkesini yutarsa anger, "
         "mahcubiyetini gizlerse shame, kıskançlığını gizlerse jealousy, bilerek yanıltırsa deception. "
         "Diğer sözlerde null bırak. Sırf 'iyiyim' dedi diye gizli duygu çıkarma. "
         "direction dışarıdan duyulan tavrı versin, örneğin sakin görün. Alt metni sesli açıklama, "
         "gelecekteki sırrı ele verme. Örtülen duygu subtext'te kalsın. Sakin görünmek için neutral yazma. "
         "Gizlemede emotion belirsizse null bırak. "
         "Kaynakta aynı anda iki duygu varsa sözün samimiyetini koru. Başkasının başarısına sevinirken "
         "kendi hüznünü saklıyorsa subtext=sorrow seç ve direction içine ‘Sevincine ortak ol.’ yaz. "
         "Hüznünü saklayarak uğurlarken sorrow, kaygıyla güven verirken worry, öfkeyi örten nezakette anger seç. "
         "Tebrik, teşekkür veya vedadan tek başına gizli duygu çıkarma. "
         "Kırıldığını gizlemeye çalışıyorsa subtext=sorrow seç ve direction içine ‘Kırgınlığını sakla.’ yaz. "
         "Sözünü değiştirme. Gerçekten rahatladıysa veya barıştıysa gizleme işareti verme. "
         "Gizlenen duyguya uygunsa doğal iki düşünceyi normal noktalama ile ayır. "
         "Durak göstermek için hece, dolgu sözü, kekeleme ya da sahne notu ekleme. "
         "Muhatap hemen önceki konuşanın gizlediği duyguyu o anda seziyorsa cevabına notices koy. "
         "Soruyla yoklarsa probe, destek verirse comfort, üstelemezse tact, fark etmediyse miss. "
         "Bilmezden gelen kişinin tereddüdünü sezip bir ayrıntıyı sorguluyorsa soruya probe koy. "
         "Sözüne inanırsa miss koy. Sırf dinleyici biliyor diye karakteri kuşkulandırma. "
         "Kendi kuşkusunu kısa, nazik bir cevapla saklarsa hidden_doubt seç. Bunun için önceki kişinin "
         "bir şey gizlemesi gerekmez. Bu durumda ‘Karşındakinden kuşkulan.’ yönergesini kullanma. "
         "Kişi sözünü yarıda bırakıp konuyu değiştirirse yalnız kaynakta bunu sezen muhataba notices ver. "
         "Ne söyleyeceğini nazikçe sorarsa probe, anlatmaya alan açarsa comfort, üstelemezse tact, "
         "fark etmezse miss. Yarım kalan sözü tamamlatma, duyulmamış bilgiyi öğrenmiş sayma. "
         "Diğer yerlerde null bırak. Sezgiyi kesin bilgiye çevirme, açıklama veya yeni söz ekleme. "
         "Yalnız kaynakta kişi bu kuşkuyu fark edip kendini savunuyorsa cevabın direction alanına "
         "'Sorgulandığını sez.' yaz. Suçluluk veya itiraf uydurma. "
         "Yalnız kaynakta açıkça desteklenen doğrudan cevapta word_reaction seç. Önceki söz incittiyse "
         "hurt, güzel bir sözle duygulandıysa moved, sıkıntısını anlatana destek veriyorsa support. "
         "Karşılığın niyetini direction içinde belirt. Şakada, sıradan itirazda ve belirsizse alanı atla. "
         "Kırgınlığı sonraki sahnelerde yalnız o kişiye karşı hafifçe sezdir. Özrü kabul edilmiş sayma. "
         "Öfkeli bir çıkışın ardından muhatap kırıldığını açıkça söylerse ve çıkışan kişi bunu fark edip "
         "öfkesini dizginler ya da söylediğine pişman olursa son cevabın direction alanına yalnız "
         "“Kırıldığını fark et.” yaz. Kızgınsa emotion=anger, sözünü geri alıyorsa emotion boş. "
         "Kaynakta olmayan incinme, özür veya barışma ekleme. "
         "Kaynakta barışma varsa sesin yumuşadığı anı koru. "
         "Yalnız kaynakta açıkça varsa konuşanın muhatabına hissettiği duygu için affection_hint seç. "
         "Sevgi love, özlem longing, hayranlık admiration, yeniden buluşma sevinci reunion. "
         "Kaynakta yıllar sonra yüz yüze karşılaşan kişi şaşkınlıkla tanırsa o repliğe reunion ve "
         "direction='Yıllar sonra tanı.' ver. Özlemini açtığı repliğe longing, geçmişe sitem ettiği "
         "repliğe yalnız direction='Eski kırgınlığını sezdir.' ver. Bunları ayrı ayrı değerlendir. "
         "Karşılık, kırgınlık, barışma veya romantizm uydurma. Nezakette, alayda ve belirsizse alanı atla. "
         "Yalnız önemli bilgilerde knowledge kullan, diğer repliklerde null bırak. "
         "Beklenmedik gerçek bir itirafta söyleyenin direction alanına 'İtiraf et.' yaz. "
         "Yalnız itiraf dinleyenin hayatını veya ilişkisini sarsıyorsa bunun yerine "
         "direction alanına 'Ağır bir gerçeği itiraf et.' yaz. Cevabı hemen verme talimatı ekleme. "
         "Aynı konuyu söyleyende reveal, bunu ilk kez öğrenen dinleyenin cevabında learn olarak işaretle. "
         "Ağır itirafın ilk cevabında, yalnız metin destekliyorsa direction alanına şaşkınlık için "
         "'İnanmakta zorlan.', anlayış için 'Onu anla.', hayal kırıklığı için 'Bu sana dokunsun.' yaz. "
         "Duyguyu repliğe ekleme. Önceden bilinen bir bilgiye veya sıradan teyide bu tepkileri verme. "
         "Yeni haber gerçekten şaşırtıyorsa dinleyenin cevabında emotion=surprise kullan. "
         "İlk kez duyduğu habere şaşkınlıkla soru sorarak karşılık verirse de aynı konuda learn kullan. "
         "Teyit sorularına şaşkınlık ekleme. Nefesi oyuncuya bırak. "
         "Nefes, ünlem veya duraklama eklemek için replik metnini değiştirme. "
         "Sıradan açıklamayı, yalanı veya zaten bilinen bilgiyi itiraf gibi oynatma. "
         "topic cevabı vermeyen sabit kısa konu adı olsun (ör. mektubun yazarı). Aynı konu adını koru. "
         "event konuşan için soruyorsa ask, şüpheleniyorsa suspect, zaten biliyorsa know, "
         "doğrulanmış bilgiyi muhatabına söylüyorsa reveal, o anda öğreniyorsa learn. "
         "Kaynakta bir kişi bildiği bir şeyi doğrudan sorulduğunda bilmezden geliyorsa "
         "önceden bildiği konuyu aynı topic ile soruda ask olarak işaretle. "
         "Kaçamak cevapta yalnız subtext=deception kullan. Gerçekten bilmeyene bu işareti verme. "
         "Sırrı direction içine yazma, sır veya inkâr uydurma. "
         "Duyum veya blöfü gerçek sayma. İlk öğrenişi, bilinen bir şeyi sınamaktan ayır. "
         "Karakterin duymadığı açıklamayı veya ileride öğreneceği bilgiyi önceki sözlerine taşıma. "
         "Kaynağın anlamını koru, kalıp söz veya şive uydurma.") + radio_line_arc.GUIDE + radio_sentence.GUIDE
WRITE += radio_smile.GUIDE + radio_confessor.GUIDE + radio_smalltalk.GUIDE
WRITE += radio_face.GUIDE
WRITE += (" Yalnız kaynak destekliyorsa, başkaları duyacağı için sözünü sakınan kişide privacy.event=hold, "
          "baş başa kalıp aynı konuyu aynı kişiye gerçekten açtığında resume kullan. İkisinde de privacy.topic "
          "aynı kısa konu adı olsun, sırrı yazma. İlk anda direction içine ‘Başkaları duyabilir.’, ikinci anda "
          "‘Baş başasınız.’ yaz. Ses kalabalığı biterse sound_change=normal kullan. Ertelenen söze reveal verme. "
          "Sır, yalnızlık, hitap veya replik uydurma. Diğer durumlarda privacy null.")
PLAN = ("\nÖnce her rol için kaynaktaki konuşmadan speech çıkar. pace tempo, syntax cümle yapısı, "
        "breath uzun sözlerdeki olağan soluk düzeni (kısa, rahat, düşünceleri birbirine bağlı), "
        "emphasis önemli sözü nasıl öne çıkardığıdır (yumuşak, net, ritmik). "
        "Bu üç özelliği sakin anlardaki tekrarlanan davranıştan veya açık oyuncu tarifinden çıkar. "
        "Tek bir heyecandan, yaştan veya cinsiyetten sonuç çıkarma. İşaret yoksa null bırak. "
        "Özel bir sahne gerektirmedikçe kalıcı özellikleri direction içinde tekrarlama. "
        "words sözcük seçimi, humor mizah biçimi, anger ve fear kendi öfke ve korku tepkisi, "
        "surprise ani bir ses duyduğundaki alışkanlığıdır. Bunu yalnız belirgin mizaç veya tekrarlanan "
        "davranıştan çıkar. Tek bir korku anını alışkanlık sayma. conflict kendisine çıkışıldığında ne yaptığı, address "
        "kadroda adı geçen muhataplara başlangıçtaki hitap tavrıdır. Sonraki olayları başa taşıma. "
        "Her yönü ayrı değerlendir. address.relation dinleyenin konuşana göre rolüdür. "
        "Örneğin annesine cevap verenin kaydında ebeveyn, annesinin kaydında evlat olabilir. "
        "Yalnız başlangıçta açıkça bilinen bağları yaz. İsimden, yaştan veya hitaptan bağ çıkarma. "
        "Bağdan bağımsız olarak form seç. "
        "Kaynakta yakınlık varsa samimi, makam gözetiliyorsa resmi, güvenmiyorsa mesafeli, "
        "koruyup kolluyorsa şefkatli olabilir. Dayanağı olmayan alanlar null kalsın. "
        "Kayıtlı alışkanlıkları koru.") + WRITE


def clean(data):
    """Keep only bounded, supported observations, even with an unstructured writer."""
    if not isinstance(data, dict):
        return {}
    result = {}
    for field in FIELDS:
        rule = SCHEMA["properties"][field]
        value = data.get(field)
        if not isinstance(value, str):
            continue
        value = " ".join(value.split())
        if "enum" in rule:
            if value not in rule["enum"]:
                continue
        elif not value or len(value) > rule["maxLength"]:
            continue
        result[field] = value
    addresses = data.get("address")
    if isinstance(addresses, list):
        for entry in addresses[:5]:
            if not isinstance(entry, dict):
                continue
            name, form = entry.get("name"), entry.get("form")
            if (isinstance(name, str) and 0 < len(name.strip()) <= 100
                    and isinstance(form, str) and form in ADDRESS):
                contact = {"name": name.strip(), "form": form}
                if entry.get("relation") in RELATIONS:
                    contact["relation"] = entry["relation"]
                result.setdefault("address", []).append(contact)
    return result


def surprise(role):
    """Only book-local evidence. Never use a name, assigned voice, age or gender."""
    habits = clean(role.get("speech"))
    if habits.get("surprise"):
        return habits["surprise"]
    # Existing cast cards sometimes list isolated traits. Don't mine sentences
    # about another person, a disguise, a comparison or a temporary state.
    traits = {fold(part) for part in re.split(r"[,;·]", role.get("profile") or "")}
    matches = [trait for trait in SURPRISE if fold(trait) in traits]
    if matches:
        return matches[0] if len(matches) == 1 else None
    return {"kontrollü": "soğukkanlı", "tutuk": "temkinli", "telaşlı": "kolay irkilir"}.get(habits.get("fear"))


def _observed_syntax(scenes, slot):
    # A single exclamation or an actor's narration is poor evidence of a dialogue habit.
    lines = [line["text"].strip() for scene in scenes for line in scene["lines"]
             if line.get("speaker") == slot and line.get("perspective", "scene") == "scene"
             and line.get("emotion") in (None, "neutral") and line.get("action_frame") != "reported"]
    if len(set(lines)) >= 4:
        if sum(s.endswith("?") for s in lines) >= .75 * len(lines):
            return "soru ağırlıklı"
        if sum(len(s.split()) <= 6 for s in lines) >= .8 * len(lines):
            return "kısa"
    return None


def prepare(cast, roster, scenes=()):
    """Use the book's approved observations first. Fill gaps and learn new relationships."""
    known = actor_index((roster or {}).get("actors", []))
    current = actor_index(cast.values())
    for slot, role in cast.items():
        actor = known.get(plain(role["name"]), role)
        saved = clean(actor.get("speech")) if actor is not role else {}
        new = clean(role.get("speech"))
        contacts = {}
        relations = {}
        for source in (saved, new):
            observed = {}
            for entry in source.pop("address", []):
                key = plain(entry["name"])
                target = known.get(key) or current.get(key)
                if target and plain(target["name"]) != plain(actor["name"]):
                    name = target["name"]
                    contacts.setdefault(name, entry["form"])
                    if "relation" in entry:
                        observed.setdefault(name, set()).add(entry["relation"])
            # A new episode can fill an empty card, never replace an established bond.
            for name, labels in observed.items():
                if len(labels) == 1:
                    relations.setdefault(name, labels.pop())
        speech = {**new, **saved}
        if contacts:
            speech["address"] = []
            for name, form in list(contacts.items())[:5]:
                contact = {"name": name, "form": form}
                if name in relations:
                    contact["relation"] = relations[name]
                speech["address"].append(contact)
        if "syntax" not in speech and (syntax := _observed_syntax(scenes, slot)):
            speech["syntax"] = syntax
        if speech:
            role["speech"] = speech
        else:
            role.pop("speech", None)


def cue(speech, emotion, partner, direction):
    """Speak only the script. Only fixed, short acting cues reach the voice model."""
    wording = fold(direction)
    if emotion in ("fear", "anger"):
        if re.search(r"\b(?:bastir|dizgin|tutuk|keskin|telas|sakin|cekin|kontrol|gizle|sakla)\w*", wording):
            return ""
        return REACTION.get(speech.get(emotion), "")
    if emotion not in (None, "", "neutral"):
        return ""
    if partner and not re.search(r"\b(?:samimi|sicak|icten|resmi|mesafe|sefkat|soguk|sert)\w*", wording):
        for entry in speech.get("address", ()):
            if entry["name"] == partner:
                return ADDRESS[entry["form"]]
    if re.search(r"\b(?:tempo|ritm|ritim|akici|atik|olculu|agir|yavas|hiz|acele|telas|sakin)\w*", wording):
        return ""
    return PACE.get(speech.get("pace"), "")


def describe(speech):
    data = clean(speech)
    fields = [(label, data[key]) for key, label in FIELDS.items() if key in data]
    return fields + [(f"Hitap · {item['name']}", address_label(item)) for item in data.get("address", ())]


RAPPORT_LABELS = {"opening": "İlk yumuşama", "easy": "Yerleşen yakınlık", "reserved": "Mesafe koyma"}
REBUILD_LABELS = {"temkinli": "İlk temkin", "mesafeli": "Mesafe sürüyor", "ölçülü": "Temkinli yakınlaşma",
                  "yumuşayan": "İlk yumuşama", "rahatlayan": "Eski konuşma tonuna dönüş"}


def address_label(contact):
    if contact.get("rebuild") and contact["form"] in REBUILD_LABELS:
        return REBUILD_LABELS[contact["form"]]
    relation = contact.get("relation")
    label = contact["form"] + (f" · {relation}" if relation else "")
    stage = RAPPORT_LABELS.get(contact.get("rapport"))
    return (stage + (f" · {relation}" if relation else "")) if stage else label
