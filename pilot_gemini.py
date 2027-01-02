"""Gemini REST adapter for the Turkish radio pilot. Uses only the Python standard library."""

import base64
import binascii
import io
import json
import os
import re
import time
import unicodedata
import wave
from email.utils import parsedate_to_datetime
from http.client import IncompleteRead, RemoteDisconnected
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import radio_habits
import radio_ensemble
import radio_line_arc
import radio_face
import radio_silent
import radio_sentence
import radio_smile
import radio_rethink
import radio_genre
import radio_soundscape
import radio_startle
import radio_subtext_pairs
import radio_misread
import radio_lingering
from pilot_writer import DEFAULT_SCRIPT_MODEL, QuotaPause, request_json, writing_session
from radio_profiles import (AFFECTIONS, BODY_ACTIONS, EMOTIONS, EVENTS, EXPOSURES, KNOWLEDGE_EVENTS, LISTENER_BEATS, MOVEMENTS, NOTICES, PHYSICAL_STATES,
                            DECEPTION_TONES, SUBTEXTS, THEMES, WORD_REACTIONS, actor_index, align_cast, name_key, valid_cue)


DEFAULT_TEXT_MODEL = "gemini-3.8-flash"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
PREVIEW_TTS = ("gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts")
PRO_TTS = "gemini-2.5-pro-preview-tts"
TRANSCRIPT_MODELS = (DEFAULT_TEXT_MODEL, "gemini-3.5-flash-lite")
TRANSCRIPT_TIMEOUT_COOLDOWN = 90
CAST_SLOTS = ("A", "B", "C", "D", "E", "F")
ARCHETYPES = (
    "male_authority_baritone",
    "male_crisp_adult",
    "male_young_agile",
    "male_rough_older",
    "female_warm_mature",
    "female_crisp_young",
)
SPACES = ("wood_room", "stone_corridor", "exterior_open", "harbor_open", "small_cabin", "telephone")
MUSIC_MODES = ("none", "drone", "pulse", "theme", "tension")
MUSIC_CUES = ("none", "sting_bridge", "sting_reveal", "theme_enter", "cut_to_silence")
VOICES = {"A": "Kore", "B": "Charon", "N": "Schedar"}
NARRATOR_DELIVERY = "Dinleyiciye dönük dış anlatıcı tonuyla, olayın havasına uyarak."

_KEY_NAMES = ("GEMINI_API_KEY",) + tuple(f"GEMINI_API_KEY_{n}" for n in range(2, 7))
_unusable_keys = set()
# Keep the last working key for this model across dialogue and solo takes.
_model_retry_at = {}
_quota_models = set()
_active_models = {}

PHYSICAL_GUIDE = radio_rethink.GUIDE + (
    " Kaynakta kişi hemen önceki açıklamaya inanmıyor ama bunu belli etmeden dinliyorsa, yalnız "
    "o kısa cevaba (örneğin ‘Anlıyorum.’ veya ‘Peki, devam edin.’) notices=hidden_doubt koy. "
    "Sıradan onay, gerçek güven, açık itiraz, alay ve soruda kullanma. Kuşku yalan kanıtı değildir. "
    "Muhatabın bilmediği bir sırrı kullanma. Söz ekleme, direction içinde kuşkuyu tekrar tarif etme. "
    "Kaynakta kişi bu kuşkuyu saklayıp aynı kişiyi daha sonra çelişkiyle yüzleştiriyorsa ilk kısa "
    "cevabına notices=hidden_doubt, iki veya dört replik sonraki yüzleşme sözüne contradiction_word "
    "koy. Değeri ilk iddiada ve yüzleşmede geçen tek somut isim olsun (örneğin zarf). "
    "Sıradan sorularda atla. İpucu, kanıt, suçluluk veya şaşkınlık uydurma. "
    " Yalnız kaynakta birini bilerek yanılttığı açık olan canlı konuşmada subtext=deception kullan. "
    "Karakter bir ayrıntıda duraksayıp toparlanıyorsa deception_tone=hesitant, sakin görünmek için "
    "her sözünü fazla ölçüyorsa deception_tone=composed seç. Aynı kişide seyrek kullan. "
    "Gerçek bilgisizlik, göz kaçırma, kaygı veya kuşku yeterli kanıt sayılmaz. Emin değilsen atla. "
    "Sırrı açıklama, repliğe dolgu sözü veya yeni durak işareti ekleme. "
    "\nİki kişi tartışırken veya ani tehlikede, gerçekten gerekiyorsa bir kez ilk sözü — ile yarım bırak, "
    "yanıtın direction alanına 'sözünü kes' yaz. Ad, sayı ve olumsuzlukları asla yarıda kesme."
    " Son kelimeyi tamamla. Yalnız düşünce yarım kalsın. Peş peşe söz kestirme. "
    "Söz kesildikten sonra karakterin vurgusu yatışsın. Aynı anda iki cümle okutma."
    "\nKaynakta ilk kişi kısa bir itirazdan sonra yarım kalan cümlesini gerçekten tamamlıyorsa "
    "üç sözü aynı sahnede art arda tut. İlk kişinin son tam sözcüğüne — koy. Araya girenin "
    "direction alanı ‘Sözünü kes.’, pause_ms 120–240 olsun. İlk kişinin devamına direction "
    "‘Kaldığın yerden devam et.’ yaz. Kaynaktaki tekrarı koru. Yeni tekrar, itiraz, dolgu veya "
    "‘ne diyordum’ ekleme. Yeni konuya geçişi veya başkasının cümleyi tamamlamasını böyle işaretleme."
    "\nTam cümleye beklemeden verilen doğal karşılıkta sözü bölme. Kaynağa uygunsa direction alanında "
    "‘Hemen itiraz et’, ‘Heyecanla söze atıl’ veya ‘Aceleyle uyar’ niyetini belirt. "
    "Böyle bir anda önceki pause_ms 100–300 olsun. Bu etki için fazladan ünlem veya söz ekleme."
    "\nKaynakta iki kişi tek düşünceyi birlikte tamamlıyorsa ilk sözü tam bir kelimeden sonra … ile "
    "açık bırak. İkinci kişinin direction alanına 'Cümlesini tamamla.' yaz. Tartışma, heyecan veya "
    "acele varsa bunu oyunculuk yönergesinde belirt. Yeni söz ekleme, sözcüğü iki kişiye bölme. "
    "İtirazı, söz kesmeyi ve ayrı tereddütleri ortak cümle gibi işaretleme. "
    "Eski dostların veya aile üyelerinin bildik bir sözü birlikte tamamladığı açıkça görülüyorsa "
    "ikinci repliği … ile başlat. İlk pause_ms 120–260 olsun. İlişkiyi iki kişinin de address "
    "alanına kaynağa göre yaz. Yakınlık göstermek için tek kişinin sözünü bölme, yeni anı uydurma."
    "\nphysical_state konuşanın o anki hâlidir. Kaynak açıksa, durumun başladığı ilk replikte işaretle. "
    "Koşup gelmiş veya hızlı tırmanışı yeni bitirmiş ve soluğu kesikse winded seç. "
    "Hâlâ merdiven çıkıyorsa climbing kullan. Kaynakta durduğu belliyse durduğu ilk repliğin "
    "direction alanına örneğin 'Sahanlıkta dur.' yaz. Sonraki cevaplarda yorgunluğu tekrarlama. "
    "Kaynakta hem efor hem duygu varsa aynı replikte physical_state ve emotion alanlarını kullan. "
    "Örneğin koşarak gelip kaygıyla haber veriyorsa winded ve worry seç. Nefesin açılması tek başına "
    "rahatlama değildir. Kaygının nedeni sürüyorsa ilk replikte emotion_hold true kullan. "
    "Öfkeyle ayağa kalkarak konuşuyorsa rising_angry "
    "ve emotion=anger seç. Tek başına öfke, ayağa kalkma veya duyulan adımlar yeterli değildir. "
    "Hareketi dinleyene yükleme. Aynı hareketi sonraki cevapta tekrarlama. "
    "Şu anda ağır yük kaldıran konuşmacıya lifting, yükü taşırken konuşana carrying, "
    "yükü indirirken veya devrederken konuşana setting_down yaz. Merdiven ya da yokuş çıkarken "
    "climbing, adımlarının konuşmasına etkisi belirginse walking seç. Eylemi kendi direction alanında "
    "kısaca belirt. Yalnızca sözünü ettiği, anlattığı veya başkasından istediği hareketi oynatma. "
    "Olağan yürüyüşü nefes nefese oynatma. Hareketi kaynakta yoksa ekleme. "
    "Konuşurken gerçekten kalkıyor, hızlı yürüyor veya tekrar oturuyorsa yalnız o repliğin direction "
    "alanına kısa bir komut yaz. Örneğin 'Sandalyeden kalk.', 'Kapıya hızla yürü.' ya da "
    "'Sandalyeye geri otur.' Nesne ve yönü ancak kaynakta belliyse yaz. "
    "Uykudan yeni uyandıysa waking, ağlamasını tutuyorsa "
    "holding_tears seç. Üzüntü veya özlem tek başına yetmez. Gözyaşını tutan kişinin yalnız ilk "
    "sözüne bu işareti ver. Sesinin durulması için işareti tekrarlama. Açıkça toparlandıysa steady "
    "kullan. Diğer repliklerde null bırak. "
    "Geçmişi anlatan, alıntı yapan veya başkasının durumundan söz eden kişiye o hâli verme. "
    "Bunu kalıcı sese, direction veya text alanına yazma. Nefes, esneme, hıçkırık sesi ya da yeni söz ekleme."
    "\nmovement yalnız kaynaktaki konuşanın konumudur. Yakın near, uzak far, yan oda next_room, "
    "yaklaşma approach, uzaklaşma away, önünden geçiş pass_by, içeri giriş enter_room, "
    "odadan çıkış leave_room, kapı arkası behind_door, kapıya yürüyüş to_door, pencereye to_window, "
    "sırtını dönüş turn_away, yere eğilme bend. Anı, mecaz ve olağan konuşmada null bırak. "
    "Her kişinin son odasını koru. Anlatımda tamamlanan girişi veya çıkışı konuşmada tekrarlama. "
    "Sahnenin space alanında konuşmanın geçtiği yeri kullan. "
    "Yankı, kısık ses ve filtre isteme. Uzak muhatabın adını ve yürüyüşü direction içinde belirt. "
    "Kaynakta varsa adım hızını belirt. Baş dönüşünü zaman ve hedefle ayrı yaz. "
    "‘Kapıya yürü. Son soruda başını Can’a çevir.’ "
    "Kaynakta yürürken durup tekrar yola çıkıyorsa ‘Yarı yolda dur. Sonra yürümeye devam et.’ yaz. "
    "Cevabı o yöne dönük bekliyorsa dönüşe ‘Öyle kal.’ ekle. Kısa bakış için ‘Bir an’ de. "
    "Yalnız bakışta movement null. ‘Son sözde bakışı rafa yönelt.’ Hareket uydurma."
    "\nKarşısındakinin sözünü dinlerken belirgin bir tepki varsa yalnız cevap verenin direction alanına yaz. "
    "Kaynak gerektiriyorsa ‘soluğunu bir an tut’, ‘kaygıyla yutkun’ veya ‘cevabı tart’ gibi tek bir not seç. "
    "Sarsıcı bir kayıp haberinde ‘kötü haberi sindir’ yazabilirsin. "
    "Son sözü inanamayarak soruyorsa ‘duyduğunu anlamaya çalış’ de. Teyit sorusuna şaşkınlık ekleme. "
    "Uygunsa ‘sözüne gülümseyerek karşılık ver’, ‘duyduğuna şaşır’ veya ‘son sözü bir an tart’ "
    "notlarından birini seyrek kullan. smile_hint seçtiğinde ayrıca gülümseme yönergesi verme. "
    "Kaynakta cevabın başında kısa bir şaşkınlık, tereddüt veya tutulan gülüş varsa ilk sözle "
    "devamını ayıran doğal noktalama işaretini koru. Fazladan ünlem, dolgu sözü veya efekt ekleme. "
    "Karşındakini dinle, cevabı önceden hazır okuma. "
    "Sahne gerektirmedikçe ‘hemen’ yazma. Sesli gülüş, ünlem veya ek söz uydurma. "
    "Bunları text içine koyma. Olağan konuşmaya tepki ekleme."
    "\nYalnız kaynakta gerçekten o an yapılan küçük hareketi oyuncunun direction alanına bir kez yaz. "
    "Örneğin ‘Koltuğa otur.’, ‘Koltuktan kalk.’, ‘Ceketini düzelt.’ Anlatıcı hareketi zaten "
    "söylüyorsa tekrarlama. Oturma daveti, anı veya niyet için hareket yazma. Aynı eyleme chair efekti ekleme."
    "\nKonuşan kişi repliği sırasında gerçekten palto, mont veya ceket giyiyorsa body_action=coat_on, "
    "çıkarıyorsa coat_off, ayakkabı bağcığını bağlayıp doğruluyorsa laces seç. Hareketin ortasına "
    "denk gelen, replikte bir kez geçen sözcüğü noktalamasız gesture_word alanına yaz. "
    "Örneğin 'Sen beni aşağıda bekle, yetişirim.' sözünde bağcığı bağlarken gesture_word=aşağıda. "
    "Sesi veya hareketi ayrıca during, movement ya da text alanına ekleme. Başkasına verilen talimat, "
    "anı ve niyette iki alan da null olsun. Kaynakta olmayan hareketi uydurma."
    "\nYalnızca hareket başkasının kısa sözü boyunca sürüyorsa başlangıç repliğinde gesture_continues=true "
    "seç. Örneğin bağcığını bağlarken biri araya girer, aynı kişi hâlâ eğikken cevap verir ve doğrulur. "
    "Aynı sahnede o kişinin sonraki cevabında doğrulmaya veya omzunu geri çevirmeye başladığı "
    "tek sözcüğü gesture_word olarak yaz. İki replikte de hareket o an oluyorsa action_frame=present seç. "
    "Cevapta body_action'ı tekrarlama. Araya girene bu hareketi verme. Diğer durumlarda gesture_continues null olsun."
    "\nDuyulmayan nesne eylemini direction'a yaz. ‘Anahtarı soldaki cam masaya bırak.’ ‘Anahtarı cebine koy.’ "
    "Kaynakta varsa ağırlığı ve hareketin kuvvetini koru. ‘Kalın kitabı masaya usulca bırak.’ "
    "‘Anahtarı masaya sertçe koy.’ Varsa temas yüzeyini belirt. ‘Anahtarı örtülü masaya bırak.’ "
    "‘Kitabı deri koltuğa koy.’ Bırakma, düşürme ve döndürmeyi ayır. ‘Anahtarı yere düşür.’ "
    "‘Madeni parayı masada döndür.’ ‘Kitapları kaldırıma düşür.’ "
    "Kaynakta bir nesne birkaç adımda kullanılıyorsa her adımı gerçekleştiği repliğe bağla. "
    "Örneğin ‘Anahtarı kilide sok.’ veya ‘Mektubu zarftan çıkar.’ gibi tek kısa hareket yaz. "
    "Söylenmiş hareketi, anıyı veya henüz yapılmamış bir emri sahne yönergesine ekleme. "
    "Kazara düşüş sözünü bölerse doğal bir cümlecik sınırı seç. Dinleyen, karşısındakinin kaldığı "
    "düşünceye cevap versin. Ses taklidi, fazladan ünlem ve yeni olay ekleme. "
    "Konuşma tonundan kuvvet çıkarma. Yön, yüzey, alıcı uydurma veya aynı efekti ekleme."
    "\nYalnız kaynakta iki kişi aynı düşünceyi kuruyorsa ilk söz üç noktayla bitsin, "
    "ikinci söz üç noktayla başlayıp cümleyi tamamlasın. İkinci oyuncuya ‘Cümlesini tamamla.’ yaz. "
    "Sözünü kendiliğinden yarım bırakıp dinleyene üç nokta koy. Devralanın direction alanına "
    "‘Sözü devral.’ veya sevinçle atılıyorsa ‘Heyecanla söze katıl.’ yaz. Bu geçişte pause_ms "
    "120–300 olsun. Kararsızlıkta kullanma. Sözcük çıkarma, yeni olay ya da ünlem uydurma. "
    "\nTartışmada ikisi aynı anda konuşmaya yelteniyor, biri sözü verip karşısındakini dinliyor "
    "ve ona cevap veriyorsa üç repliği aynı sahnede tut. Yalnız kaynakta bu üç adım da varsa "
    "sahnede bir kez kullan. İlk kişinin bir ila üç sözcüklük girişi … ile bitsin, direction "
    "‘Aynı anda söze gir, sözü ona bırak.’ olsun. İkinci kişi kendi itirazını tamamlasın, "
    "direction ‘Sözü devral.’ olsun. İlk kişinin duyduğuna verdiği yanıta ‘Dinleyip cevap ver.’ yaz. "
    "İlk ara 120–200, ikinci ara 200–350 ms olsun. listener_beat boş kalsın. Konuşmacıları "
    "yerinden oynatma. Ek dolgu, yarım söz veya itiraz uydurma."
    "\nDinleyenin kaynakta belirgin tepkisini sahnede en çok bir cevapta listener_beat ile belirt. "
    "Soluk breath, kıpırdanma shift, nefesi kesilme catch. Karşısındakinin sözünü kesmeden "
    "yanıt hazırlıyorsa prepare, söze girmekten vazgeçip sonra cevaplıyorsa withhold, "
    "sabırsızca sırasını bekliyorsa impatient kullan. Bunları cevap veren kişiye yaz. "
    "Olağan dinlemede null bırak. Söz kesme, yeni replik, ünlem veya nefes yönergesi ekleme."
    + radio_silent.GUIDE
    + radio_ensemble.GUIDE
)

REPLY_INTENTS = [*radio_subtext_pairs.READINGS, radio_misread.TAG, radio_lingering.TAG]
_LINE_REQUIRED = ["character", "perspective", "text", "direction", "before", "after", "pause_ms"]
_LINE_FIELDS = {
    "character": {"type": "string"},
    "perspective": {"type": "string", "enum": ["scene", "narration", "inner"]},
    "text": {"type": "string"},
    "direction": {"type": "string", "maxLength": 175},
    "play_action": {"type": "string", "enum": list(radio_ensemble.ACTIONS)},
    "before": {"type": "string", "enum": ["none", "bell", "knock", "footsteps", "paper"]},
    "after": {"type": "string", "enum": list(EVENTS)},
    "during": {"type": "string", "enum": list(EVENTS)},
    "music_cue": {"type": "string", "enum": list(MUSIC_CUES)},
    "movement": {"type": "string", "enum": list(MOVEMENTS)},
    "emotion": {"type": "string", "enum": list(EMOTIONS)},
    "emotion_arc": {"type": "string", "enum": list(radio_line_arc.ARCS)},
    "face_reaction": radio_face.SCHEMA,
    "averted_gaze": radio_face.GAZE_SCHEMA,
    "restart_tone": {"type": "string", "enum": list(radio_rethink.RESTARTS)},
    "phrase_intent": {"type": "string", "enum": list(radio_sentence.LABELS)},
    "smile_hint": {"type": "string", "enum": list(radio_smile.LABELS)},
    "smile_exchange": {"type": "string", "enum": list(radio_smile.EXCHANGES)},
    "emotion_hold": {"type": "boolean"},
    "physical_state": {"type": "string", "enum": list(PHYSICAL_STATES)},
    "body_action": {"type": "string", "enum": list(BODY_ACTIONS)},
    "gesture_continues": {"type": "boolean"},
    "gesture_word": {"type": "string", "maxLength": 30},
    "listener_beat": {"type": "string", "enum": list(LISTENER_BEATS)},
    "silent_beat": radio_silent.SCHEMA,
    "sound_change": {"type": "string", "enum": list(radio_soundscape.STATES)},
    "window": {"type": "string", "enum": list(radio_soundscape.WINDOW)},
    "sound_reaction": {"type": "string", "enum": list(radio_startle.KINDS)},
    "attention_after": {"type": "string", "maxLength": 30},
    "sound_side": {"type": "string", "enum": list(radio_startle.SIDES)},
    "sound_source": {"type": "string", "maxLength": 30},
    "trust_change": {"type": "string", "enum": ["lost", "repair", "restored"]},
    "subtext": {"type": "string", "enum": list(SUBTEXTS)},
    "deception_tone": {"type": "string", "enum": list(DECEPTION_TONES)},
    "reply_intent": {"type": "string", "enum": REPLY_INTENTS},
    "word_reaction": {"type": "string", "enum": list(WORD_REACTIONS)},
    "affection_hint": {"type": "string", "enum": list(AFFECTIONS)},
    "notices": {"type": "string", "enum": list(NOTICES)},
    "contradiction_word": {"type": "string", "maxLength": 30},
    "exposure": {"type": "string", "enum": list(EXPOSURES)},
    "privacy": {"type": "object", "required": ["event", "topic"], "properties": {
        "event": {"type": "string", "enum": ["hold", "resume"]},
        "topic": {"type": "string", "maxLength": 48},
    }},
    "focus_word": {"type": "string", "maxLength": 30},
    "knowledge": {"type": "object", "required": ["topic", "event"], "properties": {
        "topic": {"type": "string", "maxLength": 48},
        "event": {"type": "string", "enum": list(KNOWLEDGE_EVENTS)},
    }},
    "action_frame": {"type": "string", "enum": ["present", "reported"]},
    "pause_ms": {"type": "integer", "minimum": -250, "maximum": 1500},
}
_SCENE_REQUIRED = ["id", "ambience", "lines"]
_SCENE_FIELDS = {
    "id": {"type": "string"},
    "scene_tone": {"type": "string", "enum": list(radio_genre.GENRES)},
    "soundscape": {"type": "string", "enum": list(radio_soundscape.STATES)},
    "outside": {"type": "string", "enum": list(radio_soundscape.OUTSIDE)},
    "adjoining_space": {"type": "string", "enum": list(radio_soundscape.INTERIORS)},
    "continues": {"type": "boolean"},
    "immediate_followup": {"type": "boolean"},
    "ambience": {"type": "string", "enum": ["none", "room", "rain", "station", "harbor"]},
    "space": {"type": "string", "enum": list(SPACES)},
    "music_mode": {"type": "string", "enum": list(MUSIC_MODES)},
    "lines": {"type": "array", "items": {
        "type": "object", "properties": _LINE_FIELDS, "required": _LINE_REQUIRED,
    }},
}
_CAST_ROLE = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "delivery": {"type": "string", "maxLength": 65},
                   "aliases": {"type": "array", "items": {"type": "string"}},
                   "profile": {"type": "string", "maxLength": 240},
                   "speech": radio_habits.SCHEMA,
                   "voice_type": {"type": "string", "enum": ["male", "female", "unknown"]},
                   "archetype": {"type": "string", "enum": list(ARCHETYPES)},
                   "vocal_persona": {"type": "string", "maxLength": 95}},
    "required": ["name", "delivery", "voice_type", "aliases", "profile"],
}
_EDITOR = {"theme": {"type": "string", "enum": list(THEMES)},
           "continuity": {"type": "string", "maxLength": 460}}
_SCRIPT_SCHEMA = {
    "type": "object",
    "required": ["title", "cast", "scenes", *_EDITOR],
    "properties": {
        **_EDITOR,
        "title": {"type": "string"},
        "cast": {"type": "object", "properties": {slot: _CAST_ROLE for slot in CAST_SLOTS},
                 "required": ["A"]},
        "scenes": {"type": "array", "items": {
            "type": "object", "properties": _SCENE_FIELDS, "required": _SCENE_REQUIRED,
        }},
    },
}
_SHORT_PLAN_SCENE = {
    "type": "object",
    "required": ["id", "location", "space", "music_mode", "sound_bridge", "emotional_turn"],
    "properties": {
        "id": {"type": "string"},
        "scene_tone": _SCENE_FIELDS["scene_tone"],
        "soundscape": _SCENE_FIELDS["soundscape"],
        "location": {"type": "string", "maxLength": 100},
        "space": {"type": "string", "enum": list(SPACES)},
        "music_mode": {"type": "string", "enum": list(MUSIC_MODES)},
        "sound_bridge": {"type": "string", "maxLength": 140},
        "emotional_turn": {"type": "string", "maxLength": 180},
    },
}
_SHORT_PLAN_SCHEMA = {
    "type": "object",
    "required": ["theme", "music_arc", "scenes"],
    "properties": {
        "theme": {"type": "string", "enum": list(THEMES)},
        "music_arc": {"type": "string", "maxLength": 240},
        "scenes": {"type": "array", "items": _SHORT_PLAN_SCENE},
    },
}


class _InvalidKey(Exception):
    """An expired or invalid credential may be replaced by a configured backup."""


class _ModelBackoff(RuntimeError):
    def __init__(self, message, cooldown, *, quota=False):
        super().__init__(message)
        self.cooldown = cooldown
        self.quota = quota


def compatible_models(primary, *, transcription=False):
    # Only transcription may change models. All takes use the series' recorded
    # voice engine, even when the credential changes or a dialogue is split.
    if not transcription or primary not in TRANSCRIPT_MODELS:
        return (primary,)
    return (primary,) + tuple(name for name in TRANSCRIPT_MODELS if name != primary)


def configured_keys(*, audio=True):
    order = list(range(1, len(_KEY_NAMES)+1))
    if not audio:
        order[0], order[1] = 2, 1
    unique = {}
    for slot in order:
        key = os.environ.get(_KEY_NAMES[slot - 1], "").strip()
        if re.fullmatch(r"[!-~]+", key):
            unique.setdefault(key, slot)
    return [(slot, key) for key, slot in unique.items()]


def _voice_payload(model, payload):
    """3.8 has per-turn metadata. Preview models use a text script and prebuilt voices."""
    if model not in (*PREVIEW_TTS, PRO_TTS):
        return payload
    config = payload["generationConfig"]
    speech = config.get("speechConfig")
    if not speech:
        return payload
    parts = payload["contents"][0]["parts"]
    multi = speech.get("multiSpeakerVoiceConfig")
    if multi:
        assignments = [{"speaker": entry["speaker"], "voiceConfig": {
            "prebuiltVoiceConfig": {"voiceName": entry["voiceConfig"]["voice"]}}}
            for entry in multi["speakerVoiceConfigs"]]
        speech = {"multiSpeakerVoiceConfig": {"speakerVoiceConfigs": assignments}}
        lines = [p["speechMetadata"]["speaker"] + ": " + p["text"] for p in parts]
    else:
        lines = [p["text"] for p in parts]
    notes = [f'{n}. {p["speechMetadata"]["style"]}' for n, p in enumerate(parts, 1)]
    prompt = ("Türkçe radyo oyunu. Yalnız METİN kısmını aynen seslendir. Replik numaralarını, "
              "oyuncu etiketlerini ve yönetmen notlarını okuma.\nYönetmen notları\n"
              + "\n".join(notes) + "\nMETİN\n" + "\n".join(lines))
    return {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {**config, "speechConfig": speech}}


def _error_details(error):
    # Inspect structured reasons and retry hints only. Provider text can contain input.
    try:
        data = json.loads(error.read(65536))
    except (ValueError, UnicodeError):
        return []
    body = data.get("error") if isinstance(data, dict) else None
    details = body.get("details") if isinstance(body, dict) else None
    return [item for item in details if isinstance(item, dict)] if isinstance(details, list) else []


def _provider_delay(header, details):
    """Return the longest requested wait, or infinity for an unreadable wait."""
    waits = []
    if header:
        try:
            delay = int(header) if header.isascii() and header.isdigit() else (
                parsedate_to_datetime(header).timestamp() - time.time())
            waits.append(max(0, delay))
        except (TypeError, ValueError, OverflowError, OSError):
            return float("inf")
    for item in details:
        if item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
            duration = item.get("retryDelay")
            if not isinstance(duration, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?s", duration):
                return float("inf")
            waits.append(float(duration[:-1]))
    return max(waits, default=None)


def _request(model, data, key, *, script=False, has_backup=False):
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    request.add_unredirected_header("x-goog-api-key", key)
    delays = (15, 30, 60, 120) if script else (2, 4)
    timeout = 240 if script else (60 if has_backup and model in TRANSCRIPT_MODELS else 120)
    max_wait = 180 if script else 20
    for attempt in range(len(delays) + 1):
        wait = 0
        is_timeout = False
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise RuntimeError(f"{model}: Gemini yanıtı geçerli JSON içermiyor.") from None
        except HTTPError as error:
            with error:
                status = error.code
                retry_header = error.headers.get("Retry-After") if error.headers else None
                details = _error_details(error)
            if status == 401 or (status in (400, 403) and any(
                item.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo"
                and item.get("reason") in ("API_KEY_INVALID", "API_KEY_EXPIRED")
                for item in details
            )):
                raise _InvalidKey from None
            wait = _provider_delay(retry_header, details)
            if status == 404 and has_backup:
                raise _ModelBackoff(f"{model}: HTTP 404. Model bulunamadı.", float("inf")) from None
            if status == 429:
                ids = [str(v.get("quotaId", "")).lower() for item in details
                       if item.get("@type") == "type.googleapis.com/google.rpc.QuotaFailure"
                       for v in (item.get("violations") or []) if isinstance(v, dict)]
                if any("perday" in identifier or "daily" in identifier for identifier in ids):
                    if not has_backup:
                        raise QuotaPause(f"{model}: HTTP 429. Google günlük kota sınırı bildirdi.") from None
                    raise _ModelBackoff(f"{model}: HTTP 429. Google günlük kota sınırı bildirdi.",
                                        float("inf"), quota=True) from None
                kind = "dakikalık sınır" if any("perminute" in i for i in ids) else "istek sınırı, dönemi belirtilmedi"
                if has_backup:
                    raise _ModelBackoff(f"{model}: HTTP 429 ({kind}).",
                                        max(2, wait if wait is not None else 60), quota=True) from None
                if attempt >= 2 or (wait is not None and wait > 120):
                    raise QuotaPause(f"{model}: HTTP 429 ({kind}). Ara kayıtlarla daha sonra sürdürülebilir.") from None
                pause = max(2 ** (attempt + 1), wait if wait is not None else 60)
                print(f"{model}: HTTP 429 ({kind}). Aynı istek {pause:g} saniye sonra yeniden denenecek.", flush=True)
                time.sleep(pause)
                continue
            if status not in (500, 502, 503, 504):
                raise RuntimeError(f"{model}: Gemini isteği tamamlanamadı (HTTP {status}).") from None
            if has_backup and (model in TRANSCRIPT_MODELS or attempt == len(delays) or (wait or 0) > max_wait):
                raise _ModelBackoff(f"{model}: servis hatası (HTTP {status}).", max(15, wait or 0)) from None
            if wait is not None and wait > max_wait:
                raise RuntimeError(f"{model}: Gemini daha sonra yeniden deneme istiyor (HTTP {status}).") from None
            reason = f"servis hatası (HTTP {status})"
        except (URLError, TimeoutError, RemoteDisconnected, IncompleteRead, ConnectionResetError) as error:
            is_timeout = isinstance(getattr(error, "reason", error), TimeoutError)
            if is_timeout:
                reason = f"yanıt zaman aşımı ({timeout} saniye)"
            else:
                reason = "bağlantı hatası"
        if has_backup and (attempt == len(delays) or model in TRANSCRIPT_MODELS):
            cooldown = TRANSCRIPT_TIMEOUT_COOLDOWN if is_timeout and model in TRANSCRIPT_MODELS else 15
            raise _ModelBackoff(f"{model}: {reason}.", cooldown) from None
        if attempt == len(delays):
            raise RuntimeError(f"{model}: {reason}, {attempt + 1} deneme tamamlanamadı.") from None
        pause = max(delays[attempt], wait or 0)
        print(f"{model}: {reason}. Deneme {attempt + 2}/{len(delays) + 1}, {pause:g} saniye sonra.", flush=True)
        time.sleep(pause)


def generate_content(model: str, payload: dict, *, transcription=False) -> dict:
    audio = "AUDIO" in payload.get("generationConfig", {}).get("responseModalities", ())
    if not (audio or transcription):
        return _generate_one(model, payload)

    label = "Ses" if audio else "Döküm"
    slots = configured_keys(audio=audio)
    if not slots:
        raise RuntimeError("GitHub Actions için geçerli bir Gemini anahtarı bulunamadı.")
    models = compatible_models(model, transcription=transcription and not audio)
    routes = [(slot, key, candidate) for slot, key in slots for candidate in models]
    # Prefer the last successful voice on subsequent lines. No key material in logs/cache.
    # A failed second opinion may use the first recognizer temporarily. Return
    # to the requested recognizer as soon as its own cooldown expires.
    active = _active_models.get(model) if audio else None
    if active:
        routes.sort(key=lambda r: (r[0] != active[0], r[0] == active[0] and r[2] != active[1]))
    for window in range(3):
        for slot, key, candidate in routes:
            pair = (slot, candidate)
            if key in _unusable_keys or _model_retry_at.get(pair, 0) > time.monotonic():
                continue
            print(f"{label} modeli: {candidate} · anahtar #{slot}", flush=True)
            try:
                request = _voice_payload(candidate, payload) if audio else payload
                result = _generate_one(candidate, request, has_backup=True, credential=key)
            except _InvalidKey:
                _unusable_keys.add(key)
                print(f"Anahtar #{slot} geçersiz. Diğer anahtar kontrol ediliyor.", flush=True)
                continue
            except _ModelBackoff as error:
                until = time.monotonic() + error.cooldown
                if error.quota:
                    _model_retry_at[pair] = until
                    _quota_models.add(pair)
                else:
                    # A model outage is not fixed by changing the credential.
                    for number, _ in slots:
                        other = (number, candidate)
                        if other not in _quota_models or _model_retry_at.get(other, 0) <= time.monotonic():
                            _model_retry_at[other] = until
                            _quota_models.discard(other)
                print(f"Anahtar #{slot} · {error} Sıradaki uygun seçenek kontrol ediliyor.", flush=True)
                continue
            if audio:
                _active_models[model] = pair
            _quota_models.discard(pair)
            return result

        pending = [(slot, candidate) for slot, key, candidate in routes if key not in _unusable_keys]
        if not pending:
            raise RuntimeError("Yapılandırılan Gemini anahtarlarıyla kimlik doğrulanamadı.")
        pause = max(0, min(_model_retry_at[p] for p in pending) - time.monotonic())
        if window == 2 or pause > 120:
            error = QuotaPause if any(p in _quota_models for p in pending) else RuntimeError
            reason = f"Sabit ses modeli {model}" if audio else "Gemini döküm hizmeti"
            raise error(f"{reason} şu an kullanılamıyor. "
                        "Onaylı kayıtlarla daha sonra devam edilebilir.")
        print(f"{label} seçenekleri beklemede. {pause:.1f} saniye sonra yeniden denenecek.", flush=True)
        time.sleep(pause)


def _generate_one(model, payload, *, has_backup=False, credential=None):
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
        raise ValueError("Geçersiz Gemini model kimliği.")
    audio = "AUDIO" in payload.get("generationConfig", {}).get("responseModalities", ())
    keys = [credential] if credential else [key for _, key in configured_keys(audio=audio)]
    if not keys:
        raise RuntimeError("GitHub Actions secret GEMINI_API_KEY bulunamadı.")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    for key in keys:
        if key in _unusable_keys:
            continue
        try:
            script = payload.get("generationConfig", {}).get("responseMimeType") == "application/json"
            result = _request(model, data, key, script=script, has_backup=has_backup)
            break
        except _InvalidKey:
            if credential:
                raise
            _unusable_keys.add(key)
    else:
        raise RuntimeError(f"{model}: Yapılandırılan Gemini anahtarlarıyla kimlik doğrulanamadı.")
    if not isinstance(result, dict):
        raise RuntimeError(f"{model}: Gemini yanıt biçimi geçersiz.")
    if result.get("promptFeedback", {}).get("blockReason"):
        raise RuntimeError(f"{model}: Gemini isteği engelledi.")
    candidates = result.get("candidates") or []
    if not candidates or candidates[0].get("finishReason") != "STOP":
        reason = str(candidates[0].get("finishReason", "")) if candidates else ""
        reason = reason if re.fullmatch(r"[A-Z_]{1,45}", reason) else "EMPTY"
        raise RuntimeError(f"{model}: Gemini tamamlanmış bir çıktı vermedi ({reason}).")
    return result


def _direction_key(text):
    normalized = unicodedata.normalize("NFC", text).translate(str.maketrans("Iİ", "ıi")).lower()
    return " ".join(re.findall(r"[^\W_]+", normalized))


def _compact_clause(text, budget):
    """Fit a vocal_persona snippet cleanly inside budget characters (including trailing '.')."""
    cleaned = " ".join(text.split()).strip().rstrip(".,;:")
    if not cleaned or budget < 18:
        return ""
    if len(cleaned) + 1 <= budget:
        return cleaned + "."
    clipped = cleaned[:budget - 1]
    for sep in (". ", "; ", ", "):
        pos = clipped.rfind(sep)
        if pos >= max(12, (budget - 1) // 2):
            return clipped[:pos].rstrip(".,;:") + "."
    if " " in clipped:
        word_cut = clipped.rsplit(" ", 1)[0].rstrip(".,;:")
        if len(word_cut) >= 12:
            return word_cut + "."
    return clipped.rstrip(".,;:") + "."


def compose_direction(delivery, direction, vocal_persona="", *, limit=250):
    """Combine actor delivery, optional vocal_persona, and per-line direction within <= limit chars."""
    base = delivery.strip().rstrip(".") + "."
    local = direction.strip()
    persona = ""
    if isinstance(vocal_persona, str) and vocal_persona.strip():
        persona_clean = " ".join(vocal_persona.split()).strip().rstrip(".,;:")
        if persona_clean:
            persona = persona_clean + "."
    if persona:
        combined = f"{base} {persona} {local}"
        if len(combined) <= limit:
            return combined
        avail = limit - len(base) - 1 - len(local) - 1
        compact = _compact_clause(persona, avail)
        if compact:
            return f"{base} {compact} {local}"
    fallback = f"{base} {local}"
    if len(fallback) <= limit:
        return fallback
    room = limit - len(base) - 1
    if room >= 12:
        trimmed = _compact_clause(local, room)
        if trimmed:
            return f"{base} {trimmed}"
    return fallback[:limit].rstrip()


def extract_local_direction(combined, role, *, limit=250):
    """Recover the per-line direction from a composed delivery [+ persona] + direction string."""
    delivery = role["delivery"].strip()
    prefix = delivery.rstrip(".") + ". "
    if not combined.startswith(prefix):
        raise ValueError("Replikte karakterin temel söyleyişi tanınamadı.")
    rest = combined[len(prefix):]
    persona_raw = role.get("vocal_persona")
    if isinstance(persona_raw, str) and persona_raw.strip():
        persona_clean = " ".join(persona_raw.split()).strip().rstrip(".,;:")
        if persona_clean:
            full_prefix = persona_clean + ". "
            if rest.startswith(full_prefix):
                return rest[len(full_prefix):]
            start = 0
            while True:
                idx = rest.find(". ", start)
                if idx == -1:
                    break
                candidate_persona = rest[:idx]
                candidate_local = rest[idx + 2:]
                if (candidate_persona and candidate_local
                        and persona_clean.startswith(candidate_persona)
                        and compose_direction(delivery, candidate_local, persona_raw, limit=limit) == combined):
                    return candidate_local
                start = idx + 2
    return rest


def narrator_guide(name):
    if not name:
        return ""
    return ("\nBu hikâyeyi kendi gözünden anlatan karakter " + json.dumps(name, ensure_ascii=False) +
            ". Onu cast içinde aynı adla tut. Bölümün açılışında en az bir kısa narration repliği "
            "ona ait olsun. Sahne içindeki yanıtlarında aynı adı ve scene kipini kullan. Dış ses ekleme.")


def check_narrator(script, name):
    if not name:
        return
    lines = [line for scene in script["scenes"] for line in scene["lines"]]
    narrators = [line["character"] for line in lines if line.get("perspective") == "narration"
                 or line["speaker"] == "N"]
    if not narrators or any(_direction_key(actor) != _direction_key(name) for actor in narrators):
        raise ValueError("Anlatımı seçilen karakter kendi adıyla ve narration kipinde yapmalı.")


def normalize_draft_cast(script, roster):
    """Repair generated casting metadata only, before validating or caching the script."""
    align_cast(script, roster)
    cast = script.get("cast")
    if not isinstance(cast, dict):
        return
    known = {name_key(actor["name"]): actor for actor in (roster or {}).get("actors", [])}
    external_lead = False
    for slot, role in list(cast.items()):
        if slot not in CAST_SLOTS or not isinstance(role, dict) or not isinstance(role.get("name"), str):
            continue
        key = name_key(role["name"])
        if key == name_key("Anlatıcı"):
            # The external narrator has a dedicated N slot. The line and perspective
            # checks below still reject dialogue assigned to that narrator.
            del cast[slot]
            external_lead |= slot == "A"
            continue
        if key in known:
            # bind_cast will use this exact delivery and persona. A discarded draft
            # description must not cause a full rewrite or change a recurring voice.
            actor = known[key]
            role["delivery"] = actor["delivery"]
            if actor.get("vocal_persona"):
                role["vocal_persona"] = actor["vocal_persona"]
            else:
                role.pop("vocal_persona", None)
        elif isinstance(role.get("delivery"), str):
            delivery = " ".join(role["delivery"].split())
            if len(delivery) > 65:
                # Keep a complete instruction. Do not clip a negation mid-sentence.
                first = re.split(r"(?<=[.!?])\s+", delivery, maxsplit=1)[0]
                if 0 < len(first) <= 65:
                    delivery = first
            role["delivery"] = delivery
    if external_lead:
        for slot in CAST_SLOTS[1:]:
            if isinstance(cast.get(slot), dict):
                cast["A"] = cast.pop(slot)
                break


def _prepare_performances(script):
    """Store the complete acting instruction once, before a new script is cached."""
    script.pop("subtext_pairs_locked", None)
    script.pop("tone_repairs_locked", None)
    script.pop("lingering_locked", None)
    script.pop("smalltalk_locked", None)
    cast = script.get("cast")
    if not isinstance(cast, dict) or "A" not in cast:
        raise ValueError("Yeni senaryoda ana karakterin oyuncu kaydı eksik.")
    for slot in CAST_SLOTS[1:]:
        if slot in cast and cast[slot] is None:
            cast.pop(slot, None)
    delivery = {"N": NARRATOR_DELIVERY}
    personas = {"N": ""}
    roles = {name_key("Anlatıcı"): "N"}
    canonical = {name_key("Anlatıcı"): "Anlatıcı"}
    for speaker, role in cast.items():
        if (speaker not in CAST_SLOTS or not isinstance(role, dict)
                or not isinstance(role.get("name"), str) or not role["name"].strip()
                or not isinstance(role.get("delivery"), str) or not role["delivery"].strip()):
            raise ValueError("Karaktere ad ve bir temel söyleyiş verilmeli.")
        voice_type = role.get("voice_type", "unknown")
        if voice_type not in _CAST_ROLE["properties"]["voice_type"]["enum"]:
            raise ValueError("Oyuncu ses türü male, female veya unknown olmalı.")
        if not isinstance(role.get("profile", ""), str) or len(role.get("profile", "")) > 240:
            raise ValueError("Karakter profili en fazla 240 karakter olmalı.")
        if "archetype" in role and role["archetype"] is None:
            role.pop("archetype", None)
        archetype = role.get("archetype")
        if archetype is not None:
            if not isinstance(archetype, str) or archetype not in ARCHETYPES:
                raise ValueError("Oyuncu ses arketipi geçersiz.")
            if voice_type in ("male", "female") and not archetype.startswith(voice_type + "_"):
                raise ValueError("Oyuncu ses arketipi ses türüyle uyumlu olmalı.")
        if "vocal_persona" in role and role["vocal_persona"] is None:
            role.pop("vocal_persona", None)
        vocal_persona = role.get("vocal_persona", "")
        if not isinstance(vocal_persona, str) or len(vocal_persona.strip()) > 95:
            raise ValueError("Karakterin ses kişiliği en fazla 95 karakter olmalı.")
        vocal_persona = vocal_persona.strip()
        if vocal_persona:
            role["vocal_persona"] = vocal_persona
        elif "vocal_persona" in role:
            role.pop("vocal_persona", None)
        delivery[speaker] = role["delivery"].strip()
        personas[speaker] = vocal_persona
        name = role["name"].strip()
        key = name_key(name)
        if key in roles:
            if roles[key] == "N":
                raise ValueError(f"Karakter adı benzersiz olmalı. {speaker} yuvasına dış anlatıcıyı ekleme.")
            raise ValueError(f"Karakter adı benzersiz olmalı. {roles[key]} ve {speaker} aynı kişiye ait. "
                             "Bu kişi için tek yuva kullan.")
        if len(delivery[speaker]) > 65:
            raise ValueError(f"{speaker} oyuncusunun delivery alanı {len(delivery[speaker])} karakter. "
                             "En çok 65 karakterlik tek bir kısa cümle yaz.")
        roles[key] = speaker
        canonical[key] = name

    actor_index(cast.values())
    for scene in script["scenes"]:
        scene.pop("ensemble", None)
        if scene.get("immediate_followup") is not True or "continues" in scene:
            scene.pop("immediate_followup", None)
        if scene.get("scene_tone") not in radio_genre.GENRES:
            scene.pop("scene_tone", None)
        if scene.get("soundscape") not in radio_soundscape.STATES:
            scene.pop("soundscape", None)
        if scene.get("outside") not in radio_soundscape.OUTSIDE:
            scene.pop("outside", None)
        if scene.get("adjoining_space") not in radio_soundscape.INTERIORS:
            scene.pop("adjoining_space", None)
        if "space" in scene and scene["space"] is None:
            scene.pop("space", None)
        if "space" in scene and scene["space"] not in SPACES:
            raise ValueError("Sahne akustik mekânı geçersiz.")
        if "music_mode" in scene and scene["music_mode"] is None:
            scene.pop("music_mode", None)
        if "music_mode" in scene and scene["music_mode"] not in MUSIC_MODES:
            raise ValueError("Sahne müzik kipi geçersiz.")
        for line in scene["lines"]:
            radio_ensemble.clean(line)
            line.pop("_entrance", None)
            line.pop("_quick_edge", None)
            line.pop("_anticipation", None)
            line.pop("_entry_window_ms", None)
            line.pop("_takeover", None)
            line.pop("_influence", None)
            line.pop("influence", None)
            line.pop("_effort", None)
            line.pop("_effort_feeling", None)
            line.pop("effort_repeat", None)
            line.pop("_yield_floor", None)
            line.pop("_release_cue", None)
            line.pop("_rethink", None)
            line.pop("rethink", None)
            line.pop("hurt", None)
            line.pop("_hurt", None)
            line.pop("checked_anger", None)
            line.pop("_checked_anger", None)
            line.pop("rapport", None)
            line.pop("_rapport", None)
            line.pop("_trust_form", None)
            line.pop("trust_played", None)
            line.pop("held_address", None)
            line.pop("trust", None)
            line.pop("affection", None)
            line.pop("_affection", None)
            line.pop("ambient_state", None)
            line.pop("_ambient", None)
            line.pop("sound_beat", None)
            line.pop("sound_reply", None)
            line.pop("sound_support", None)
            line.pop("_sound_support", None)
            line.pop("sound_settle", None)
            line.pop("_sound_settle", None)
            if (not isinstance(line.get("sound_source"), str) or len(line["sound_source"]) > 30
                    or not any(line.get(k) in ("knock", "thunder") for k in ("before", "during", "after"))):
                line.pop("sound_source", None)
            if line.get("sound_reaction") not in radio_startle.KINDS:
                line.pop("sound_reaction", None)
            if line.get("sound_change") not in radio_soundscape.STATES:
                line.pop("sound_change", None)
            if line.get("window") not in radio_soundscape.WINDOW:
                line.pop("window", None)
            char_name = line.get("character")
            char_key = name_key(char_name) if isinstance(char_name, str) else ""
            role_id = roles.get(char_key)
            if line.get("after", "none") not in EVENTS:
                raise ValueError("Bilinmeyen sahne hareketi.")
            if "during" in line and line["during"] is None:
                line.pop("during", None)
            if "during" in line:
                if not isinstance(line["during"], str) or line["during"].strip() not in EVENTS:
                    raise ValueError("Eşzamanlı foley alanı geçersiz.")
                line["during"] = line["during"].strip()
            if line.get("attention_after") is None or line.get("during") not in radio_startle.SOURCES:
                line.pop("attention_after", None)
            elif not isinstance(line["attention_after"], str) or len(line["attention_after"]) > 30:
                line["attention_after"] = ""  # A malformed hint must never select another pause.
            if (line.get("sound_side") not in radio_startle.SIDES
                    or line.get("during") not in radio_startle.SOURCES or line["during"] == "knock"):
                line.pop("sound_side", None)
            if "music_cue" in line and line["music_cue"] is None:
                line.pop("music_cue", None)
            # A missing or malformed optional staging note must not cost a new script request.
            if not valid_cue("movement", line.get("movement")) or line.get("perspective") != "scene":
                line.pop("movement", None)
            if line.get("emotion") not in EMOTIONS or line.get("perspective") != "scene":
                line.pop("emotion", None)
            if (line.get("emotion_hold") is not True or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or line.get("emotion") in ("neutral", "relief")):
                line.pop("emotion_hold", None)
            if line.get("action_frame") not in ("reported", "present"):
                line.pop("action_frame", None)
            if (not isinstance(line.get("body_action"), str) or line["body_action"] not in BODY_ACTIONS
                    or role_id == "N" or line.get("perspective") != "scene" or line.get("action_frame") == "reported"):
                line.pop("body_action", None)
            if type(line.get("gesture_continues")) is not bool:
                line.pop("gesture_continues", None)
            if (not isinstance(line.get("listener_beat"), str) or line["listener_beat"] not in LISTENER_BEATS
                    or line.get("perspective") != "scene" or line.get("action_frame") == "reported"):
                line.pop("listener_beat", None)
            if (not radio_silent.valid(line.get("silent_beat")) or role_id == "N"
                    or line.get("perspective") != "scene" or line.get("action_frame") == "reported"):
                line.pop("silent_beat", None)
            if line.get("gesture_word") is None:
                line.pop("gesture_word", None)
            elif not isinstance(line["gesture_word"], str) or len(line["gesture_word"]) > 30:
                line["gesture_word"] = ""  # Preserve the veto of a malformed timing hint.
            if (line.get("affection_hint") not in AFFECTIONS or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("affection_hint", None)
            if (line.get("trust_change") not in ("lost", "repair", "restored")
                    or line.get("perspective") != "scene" or line.get("action_frame") == "reported"):
                line.pop("trust_change", None)
            line.pop("undertone", None)  # A performance decision, never a writer-supplied instruction.
            line.pop("undertone_manner", None)
            for field in ("heard_request", "_pair_hint", "_pair_answer", "_pair_option", "tone_repair", "_tone_repair",
                          "lingering", "_lingering", "smalltalk", "_smalltalk", "reply_preparation", "_preparing",
                          "reply_shape", "_reply_shape"):
                line.pop(field, None)
            if (not isinstance(line.get("reply_intent"), str)
                    or line["reply_intent"] not in REPLY_INTENTS
                    or line.get("perspective") != "scene" or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("reply_intent", None)
            line.pop("mixed_played", None)
            line.pop("_mixed", None)
            line.pop("deception_delivery", None)
            line.pop("_deception", None)
            line.pop("concealment", None)
            line.pop("_concealed", None)
            line.pop("_heard_denial", None)
            line.pop("_guarded_reply", None)
            line.pop("_exposure", None)
            line.pop("_privacy", None)
            line.pop("_reception", None)
            line.pop("private_exchange", None)
            marker = line.get("privacy")
            if (not isinstance(marker, dict) or marker.get("event") not in ("hold", "resume")
                    or not isinstance(marker.get("topic"), str) or not 1 <= len(marker["topic"].strip()) <= 48
                    or role_id == "N" or line.get("perspective") != "scene" or line.get("action_frame") == "reported"
                    or scene.get("space") == "telephone"):
                line.pop("privacy", None)
            else:
                line["privacy"] = {"event": marker["event"], "topic": marker["topic"].strip()}
            line.pop("_heard_unsaid", None)
            line.pop("_hidden_doubt", None)
            line.pop("_challenge", None)
            line.pop("_possible_denial", None)
            line.pop("listening", None)
            line.pop("intake", None)
            line.pop("_intake", None)
            if (line.get("word_reaction") not in WORD_REACTIONS or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("word_reaction", None)
            line.pop("hesitation_after", None)
            line.pop("perception", None)
            line.pop("physical_beat", None)
            line.pop("projection", None)
            if (line.get("physical_state") not in PHYSICAL_STATES or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("physical_state", None)
            if (line.get("notices") not in NOTICES or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("notices", None)
            detail = line.get("contradiction_word")
            if (not isinstance(detail, str) or not 3 <= len(detail) <= 30 or not detail.isalpha()
                    or line.get("perspective") != "scene" or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("contradiction_word", None)
            if (line.get("exposure") not in EXPOSURES or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("exposure", None)
            if (line.get("subtext") not in SUBTEXTS or line.get("perspective") != "scene"
                    or line.get("action_frame") == "reported" or role_id == "N"):
                line.pop("subtext", None)
            if line.get("subtext") != "deception" or line.get("deception_tone") not in DECEPTION_TONES:
                line.pop("deception_tone", None)
            marker = line.get("knowledge")
            line.pop("word_focus", None)
            line.pop("sentence_rhythm", None)
            line.pop("_sentence", None)
            line.pop("breath_reading", None)
            line.pop("_breathing", None)
            line.pop("completion_bond", None)
            if (not isinstance(line.get("focus_word"), str) or not 2 <= len(line["focus_word"]) <= 30
                    or line.get("perspective") != "scene" or role_id == "N"):
                line.pop("focus_word", None)
            if (not isinstance(marker, dict) or marker.get("event") not in KNOWLEDGE_EVENTS
                    or not isinstance(marker.get("topic"), str) or not 1 <= len(marker["topic"].strip()) <= 48
                    or line.get("perspective") not in ("scene", "inner") or line.get("action_frame") == "reported"):
                line.pop("knowledge", None)
            if "music_cue" in line and line["music_cue"] not in MUSIC_CUES:
                raise ValueError("Replik müzik işareti geçersiz.")
            voice = delivery.get(role_id)
            direction = line.get("direction")
            if voice is None or not isinstance(direction, str) or not direction.strip():
                raise ValueError("Repliğin oyuncusu veya oynama niyeti eksik.")
            mode = line.get("perspective")
            if mode is not None and mode not in ("scene", "narration", "inner"):
                raise ValueError("Replik için geçersiz anlatım biçimi.")
            if role_id == "N" and mode not in (None, "narration"):
                raise ValueError("Dış anlatıcı yalnız narration kipinde konuşabilir.")
            direction = direction.strip()
            if len(direction) > 175:
                raise ValueError("Bir repliğin oyunculuk yönergesi 175 karakteri aşıyor.")
            base_key = _direction_key(voice)
            dir_key = _direction_key(direction)
            if base_key and (dir_key == base_key or dir_key.startswith(base_key + " ")):
                raise ValueError("Repliğin direction alanı temel söyleyişi tekrar edemez; yalnız o ana özgü ton yaz.")
            line["character"] = canonical[char_key]
            line["speaker"] = role_id
            tone = line.get("restart_tone")
            if (not isinstance(tone, str) or tone not in radio_rethink.RESTARTS
                    or role_id == "N" or mode not in (None, "scene") or line.get("action_frame") == "reported"
                    or scene.get("space") == "telephone" or line.get("space") == "telephone"
                    or not radio_rethink.redirect(line["text"], radio_rethink.plain(direction), tone)):
                line.pop("restart_tone", None)
            radio_sentence.normalize(line, direction)
            radio_smile.normalize(line, scene.get("space"))
            if scene.get("space") == "telephone":
                line.pop("phrase_intent", None)
                line.pop("emotion_arc", None)
            radio_line_arc.normalize(line, direction)
            line["direction"] = compose_direction(voice, direction, personas.get(role_id, ""))
    script["recording_format"] = "dialogue-v2"
    return script


def _check_direction_variety(script):
    """Reject drafts where a speaker repeats the same direction across lines."""
    cast = script.get("cast", {})
    narrator_prefix = NARRATOR_DELIVERY.rstrip(".") + ". "
    labels = {"N": "Anlatıcı"}
    for slot, role in cast.items():
        labels[slot] = role["name"].strip()
    by_speaker = {}
    for scene in script["scenes"]:
        for line in scene["lines"]:
            slot = line["speaker"]
            if slot == "N":
                local = (line["direction"][len(narrator_prefix):]
                         if line["direction"].startswith(narrator_prefix) else line["direction"])
            elif slot in cast:
                try:
                    local = extract_local_direction(line["direction"], cast[slot])
                except ValueError:
                    prefix = cast[slot]["delivery"].strip().rstrip(".") + ". "
                    local = line["direction"][len(prefix):] if line["direction"].startswith(prefix) else line["direction"]
            else:
                local = line["direction"]
            by_speaker.setdefault(slot, []).append(_direction_key(local))
    for slot, keys in by_speaker.items():
        if len(keys) >= 2 and (len(set(keys)) == 1 or (len(keys) >= 3 and len(set(keys)) * 2 <= len(keys))):
            raise ValueError(
                f"{labels.get(slot, slot)} repliklerinde aynı direction tekrarlanıyor; her replikte olaya göre değişen ayrı ton yaz."
            )


def acting_guide(target_minutes, scene_count, line_limit, ending, *, scene_words=None, narrator=""):
    narration = (
        f'Tüm narration repliklerinde character={json.dumps(narrator, ensure_ascii=False)} kullan. '
        'Dış ses ekleme. Diğer oyuncular olayı anlatsalar bile karşılarındaki kişiye scene kipinde konuşur.'
        if narrator else
        'Bağımsız dış ses N için Schedar kullanılır. Bağımsız Anlatıcı cast listesine girmez. '
        'Onu yalnız repliklerde character="Anlatıcı", perspective="narration" olarak göster.'
    )
    duration = (f"Bu sahne yaklaşık {scene_words} konuşulan sözcük içersin." if scene_words else
                f"Hedef {target_minutes} dakika, yaklaşık {target_minutes * 95}–{target_minutes * 115} konuşulan sözcük.")
    return f"""Öyküyü Türkçe radyo oyununa uyarla. İlişkileri, nedenleri, sonuçları ve finalin
zamanlamasını koru. {scene_count} Her sahneyi kaynaktaki somut eylemle aç. Biri diğerinden
bir şey istesin. Söz, sessizlik veya hareket sonraki repliği değiştirsin. {ending} Ders ekleme.
Bölümlü kaynakta yalnız uyarlanacak_metin alanını oyna. İlk tepkide önceki bölümün sonunu
hissettir. Sonraki bölüm yalnız bağlamdır.

{duration} Sayıları, sıra sayılarını, saatleri ve kısaltmaları doğal Türkçe okunuşlarıyla yaz.
En çok {line_limit} replik, her biri en çok 450 karakter, genellikle 1–2 cümle.
Sıra scene-01, scene-02. Mekân ve zaman değişimini ses ve tepkiyle hemen duyur.
Anlatıcı duyulanı tekrarlamasın. Anlaşılmayan zamanı, kişiyi veya ipucunu sırrı açmadan belirt.
Ortak bilgiyi karşılıklı açıklatma. Başlık ve yönergeler okunmaz.

İlk 30 saniyede uygunsa ilişkiyi kısa atışmayla duyur. Ritimleri çeşitlendir. Önce merak uyandır.
Mizahı, olay sırasını, ipuçlarının kaynağını ve öğrenilme anını koru. Olay, kanıt veya son uydurma.
continuity için kronoloji, kişilerin bilgisi ve açık ipuçlarını özetle. theme türe uysun. Yalnız şemayı ver.

Oyuncu dağılımı oyun boyunca sabit. {narration}
cast içinde kişiye tek yuva ayır (A zorunlu, boş B–F null). name kaynaktaki ad veya rol.
voice_type erkekse male, kadınsa female, belirsizse unknown. A–F cinsiyet belirtmez.
İsteğe bağlı archetype ile ses tipini (male_authority_baritone,
male_crisp_adult, male_young_agile, male_rough_older, female_warm_mature, female_crisp_young) ve
vocal_persona alanıyla (en çok 95 karakter) yaş, hafif yöresel ritim/şive ve mizacı belirtebilirsin.
Aynı cinsiyetten kişiler konuşabilir. Geri dönen kişinin sesi adıyla eşleşir.
aliases yalnız kesin diğer adlar, yoksa []. profile yaş, mizaç, ilişkiler ve özel adların Türkçe okunuşu.
speech ayrıntılarını tekrarlama.
direction ile repliğin tek niyetini, vurguyu ve gerekli telaffuzu ver.
Her repliğin character alanında bu adı birebir kullan.
Birinci şahısta kahramanın bakışını ve adını koru. Hem anlatıda hem sahnede aynı oyuncuyu kullan. Dış ses ekleme.
Her replikte perspective seç. Dinleyiciye anlatırken narration, karşısındakine konuşurken scene,
iç düşüncede inner kullan. İç düşünceye kimse yanıt veremez. Kimin gördüğünü ve kimin sorduğunu
kaynakla karşılaştır. Yalnız kaynaktaki ortamlara efekt seç.
Anlatıcı ile sahne içindeki karakterlerin tonunu muhatap ve niyet belirlesin. Aynı oyuncu anlatıdan
konuşmaya geçtiğinde yaşını, aksanını ve ses rengini korur. Anlatıcı dinleyiciye yaşadığı
bir olayı açık, dolgun ve doğal konuşma sesiyle aktarır. Anlatımda sesini kısma veya fısıltı
yönergesi verme. Gerilimi kısa bir durakla, cümlenin ritmiyle ve seçili kelime vurgusuyla kur.
Anlatıcının temel söyleyişini kısık ya da soluklu bir ses üzerine kurma. Sözcük sonları net duyulsun.
Yanıtta önceki sözün etkisi duyulsun. Sesin ritmi olayın havasına göre şekil alır.
Oyuncu, karşısındakinin sesinde sezdiği duyguya tepki versin. Öfkeyi yatıştırırken ilk vurguyu hafifletsin.
Üzüntüyü fark ettiğinde kaynak aksini gerektirmedikçe alayı bıraksın. Tepkiyi açıklayan söz ekleme.
Araya başkası girse de duygu sürsün. Yalnız scene'de olay duyguyu değiştirince emotion yaz.
Sürüyorsa null, çözülürken relief, bitince neutral seç. Geçici tepkiyi direction ile oynat.
Nedeni süren kaygı, korku, öfke, utanç veya hüzün başlarken emotion_hold true, yoksa null.
Gündeliğe dönüşte sıradan soru ve yanıtlara reply_intent=routine yaz. Duygu yavaşça dinsin.
Teselliyi rahatlama sayma. Karar almak acıyı silmez.
Hızlı atışmada itiraza hemen yanıt ver. İtirafı sindirmek için kısa, karar veya fark ediş için daha uzun bekle.
Anlatıcı aynı anda kendi konuşmasına geçiyorsa "dedi" ekleme, pause_ms genellikle 300–550.
Bir anı, ifade veya tutanak başka birinin sesiyle canlanıyorsa yeni konuşmacıyı son anlatı
cümlesinde kaynaktaki adı veya göreviyle sezdir. Özellikle soruyu kimin sorduğu anlaşılsın.
Adı zaten açıksa tekrarlama, gizli kimliği açığa çıkarma, kişi veya mekân uydurma.
Bu geçişte pause_ms 850–1100 olsun. Normal karşılıklı konuşmaya anlatıcı ekleme.
direction için ton, tempo, nefes veya vurguyu ikinci tekil emirle yaz. Üçüncü tekil fiil veya görsel sahne tasviri yazma, ses efekti ekleme.
Aynı mekânda ambience sabit. Duyulanı anlattırma. Tını, yaş, aksan ve perdeyi tekrarlama.
Çıkan dönene dek dışarıda kalır. Açık kapıyı açma, kapalıyı kapatma.
movement yalnız scene'de konuşan için. Emir ve anıda atla.
Yaklaş approach, uzaklaş away, öne eğil lean_in, önünden geç pass_by, kapıya git to_door,
pencereye yürü to_window, arkanı dön turn_away, yere eğil bend,
kapıya dön face_door, kişiye dön turn, sol/sağ left/right, kapı ardı behind_door, yan oda next_room,
gir/çık enter_room/leave_room. direction'a kime yaklaştığını ve yürüyüşü yaz.
Kapı sesi during/after. Dışarıdan yağmur geliyorsa rain ve oda space seç.
Tek kişilik öyküye konuşmacı ekleme. Kalıcı ses bilgisi delivery (en çok 65 karakter).
Her direction farklı olsun (en çok 175 karakter). delivery cümlesini asla kopyalama.
Oyuncu önceki sesi duymaz. Haberi verenin son tonunu ve dinleyenin ilk tepkisini kendi
direction alanlarına yaz. Bildiği habere şaşırmasın. Gerilimde ses dolgun kalsın.
Nefes doğal olsun. text yalnız söylenecek Türkçe sözleri içersin.
Doğal hitap et. İsimleri tekrarlatma.
{radio_subtext_pairs.GUIDE}
{radio_misread.GUIDE}
Aynı topic için knowledge.event=know, soruda ask, bilmezden gelende subtext=deception,
kuşku sorusunda notices=probe, inkârı çürüten kanıtta reveal kullan. Yalnız kaynağa göre
yakalandığını anlayanın ilk cevabında savunmayı bırakırsa exposure=relent, direnirse
exposure=resist seç. Blöfte veya belirsizlikte atla.
Sırrını saklayan söze rahat girip son kelimeyi tartabilir. Karar değişiminde duraksama veya
yarım cümle kullanabilirsin. Her yanıta dolgu, sesli nefes veya üç nokta ekleme.
Hızlı atışmada art arda iki ila dört kısa cevap kur, önceki pause_ms 0–250 olsun.
Karakter cevabını önceden biliyorsa ve heyecanla söze girecekse direction içine “Cevabın hazır.” yaz.
Son heceyi duyar duymaz yanıtlasın. Bu geçişte söz kesme, negatif pause_ms veya dolgu sözü kullanma.
Kısa anlatım girse bile konuşma sürüyorsa continues true, zaman atladıysa false seç.
Aynı kişi hemen mekân veya muhatap değiştirirse yalnız immediate_followup true yaz, continues alanını atla.
İlk sözünde duyguyu taşısın, yeni muhataba yüklemesin.
Oyuncunun amacını cevap boyunca izle. Kaynak uygunsa geçiştirilen soruya geri dön.
Tereddütte "sözü ara", kesilen düşünceyi sürdürürken "kaldığın yerden devam et" yönergesi ver.
Yalnız kaynakta varsa kısa onayda "sözü ona bırak", ortak düşüncede "cümlesini tamamla" de.
Kendini düzelten oyuncu düzeltme öncesi duraksasın. Sırf ritim için söz kesme veya takılma ekleme.

Nesneyi kimin tuttuğunu izle. Elden ele geçişi kaynağa sadık kur, aynı eylemi tekrarlama.
ambience işitilen ortamdır. İskele veya limanda harbor, uygun ortam yoksa none seç.
Tanıklık, aktarılan olay ve anı için action_frame reported, tüm efektler none.
Canlandırılan harekette present seç. İkisini ayrı repliklere böl. Belirsizse alanı atla.
before repliğin hemen öncesindeki gerekli sestir. Gerektiğinde çan (bell),
kapı vuruşu (knock), adım (footsteps), kâğıt (paper) seç. Aynı sesi ayrıca replikte anlatma.
after bir sözün hemen SONUNDA gerçekten gerçekleşen harekettir. Çoğu replikte none seç.
Düşünceye, anıya veya yalnızca adı geçen bir nesneye efekt ekleme. Aynı eylem için hem
after hem sonraki before kullanma. Hareket gerekiyorsa sonraki cevaba yeterli süre bırak.
pause_ms -250 ile 1500 arasında değişsin. Atışmada kısa, önemli kararda uzun tut.
Negatif pause_ms yalnız yarım kalan sözde, acil bir itirazda veya uyarıda olsun.
Araya girenin direction alanında "sözünü kes" yaz. Bunu seyrek kullan. Sorunun, adın,
sayının ve olumsuzluğun sonu duyulsun. Bir sözü geri sorarken son kelimeyi vurgula.

NTV Radyo kurgu ilkeleri:
- Ses köprüsü ve eylemi sözle tekrarlamama: Fiziksel eylemi during/after foley taşısın; 1. şahıs anlatıcı eylemi tekrar etmek yerine o anda gördüğü ayrıntıyı veya düşüncesini söylesin.
- 1. şahıs kendi konuşmasına geçerken "yanlarına gidip dedim ki" olmadan ses köprüsü (after / music_cue: "sting_bridge") + doğrudan perspective: "scene" diyaloğuyla gir.
- Söz kesmede -160..-80 ms. Ani itiraz için direction alanına "hemen itiraz et" yaz. Alayda "Hıh...", el yazısında "P... p-p-papağan" gibi hecele.
- Müzik dramaturjisi: Sahnede space ve music_mode (none/drone/pulse/theme/tension) ile kontrast kur; replikte keşifte sting_reveal, duygusal çözülmelerde theme_enter, gerilim zirvesinde cut_to_silence, geçişlerde sting_bridge (music_cue) seç."""


FINAL_ENDING = "Son sahneyi kaynağın kendi son imgesi, sözü veya eylemiyle bitir. Açılan temel soruyu karşıla."
SERIAL_ENDING = """Bölümün ilk sahnesinde bir istek veya soru aç. Son sahnede o bölümdeki bir olayı
sonuca bağla. Hemen ardından, kaynakta karşılığı olan bir kararın, fark edişin veya başlayan eylemin
sonucunu merak ettirerek kes. Önceden duyulmuş bir söz veya ses şimdi başka anlam kazanabilir.
Sonraki bölümün cevabını açıklama. Yeni bir tehlike uydurma, anlatıcıya soru sordurma,
'devam edecek' anonsu ekleme. Açılış ve kapanış ayrı ayrı dinlendiğinde de anlaşılır olsun."""


def _short_plan_guide(target_minutes, ending, cast_context="", narrator=""):
    return (
        f"Kullanıcı iletisindeki öykü için {target_minutes} dakikalık Türkçe radyo oyunu sahne, "
        f"ses köprüsü ve müzik arkı planı çıkar. İki ila dört sahne (scene-01, scene-02...) kur. {ending} "
        "Her sahne için mekân (location), akustik space, music_mode (none/drone/pulse/theme/tension kontrastı), "
        "giriş/çıkış ses köprüsü (sound_bridge: foley veya music_cue) ve duygusal dönüm noktasını "
        "(emotional_turn) kısa yaz. Kaynakta olmayan olay uydurma; yalnız şemada istenen JSON alanlarını ver."
        + radio_genre.BOOK_GUIDE + radio_genre.SCENE_GUIDE + radio_soundscape.GUIDE + cast_context + narrator_guide(narrator)
    )


@writing_session()
def adapt(story: str, target_minutes: int, model: str = DEFAULT_SCRIPT_MODEL, ending=FINAL_ENDING,
          cast_context="", validate=None, narrator="", roster=None,
          two_stage: bool | None = None) -> dict:
    use_two_stage = (os.environ.get("PILOT_TWO_STAGE", "").strip() == "1") if two_stage is None else bool(two_stage)
    base_guide = (acting_guide(target_minutes, "İki ila dört sahne kur.", 48, ending, narrator=narrator)
                  + radio_habits.PLAN + radio_genre.BOOK_GUIDE + radio_genre.SCENE_GUIDE
                  + PHYSICAL_GUIDE + radio_soundscape.GUIDE + radio_soundscape.WINDOW_GUIDE + radio_startle.GUIDE
                  + cast_context + narrator_guide(narrator))
    if validate:
        source_text = story
        if story.startswith("{"):
            try:
                section = json.loads(story).get("uyarlanacak_metin")
                if isinstance(section, str):
                    source_text = section
            except (AttributeError, ValueError):
                pass
        minimum = min(int(len(source_text.split()) * .45), 75 * target_minutes)
        maximum = 140 * target_minutes
        base_guide += (f"\nYalnızca repliklerin text alanlarını say. Toplam {minimum}–{maximum} sözcük "
                       "aralığını koru. Oyuncu başına delivery alanına tek kısa cümle yaz (en çok 65 karakter).")
    stage_source = story
    if use_two_stage:
        plan_guide = _short_plan_guide(target_minutes, ending, cast_context=cast_context, narrator=narrator)
        plan = request_json(model, plan_guide, story, _SHORT_PLAN_SCHEMA)
        if not isinstance(plan, dict) or not isinstance(plan.get("scenes"), list) or not plan["scenes"]:
            raise RuntimeError("Senaryo planı kullanılabilir bir sahne listesi vermedi.")
        story_payload = story
        if story.startswith("{"):
            try:
                story_payload = json.loads(story)
            except ValueError:
                pass
        stage_source = json.dumps({"sahne_plani": plan, "kaynak": story_payload}, ensure_ascii=False)
        base_guide += (
            "\nKullanıcı iletisindeki sahne_plani içindeki sahne sırası, id, scene_tone, soundscape, location, space, music_mode, "
            "sound_bridge ve emotional_turn kararlarına bağlı kalarak tam diyalogları ve "
            "during/before/after foley koreografisini yaz."
        )
    corrections = []
    for attempt in range(3):
        guide = "\n".join([base_guide, *corrections])
        script = request_json(model, guide, stage_source, _SCRIPT_SCHEMA)
        try:
            if not isinstance(script, dict) or not isinstance(script.get("scenes"), list) or not script["scenes"]:
                raise ValueError("Senaryo kullanılabilir bir sahne listesi içermiyor.")
            normalize_draft_cast(script, roster)
            prepared = _prepare_performances(script)
            if use_two_stage:
                # A revised draft may omit an optional field. Match by ID, never by position.
                plans = {s["id"]: s for s in plan["scenes"] if isinstance(s, dict) and isinstance(s.get("id"), str)}
                for scene in prepared["scenes"]:
                    planned = plans.get(scene.get("id"), {})
                    if planned.get("scene_tone") in radio_genre.GENRES:
                        scene.setdefault("scene_tone", planned["scene_tone"])
                    if planned.get("soundscape") in radio_soundscape.STATES:
                        scene.setdefault("soundscape", planned["soundscape"])
                    elif kind := radio_soundscape.location(planned.get("location")):
                        scene.setdefault("soundscape", kind)
            radio_habits.prepare(prepared["cast"], roster, prepared["scenes"])
            check_narrator(prepared, narrator)
            _check_direction_variety(prepared)
            if validate:
                validate(prepared)
                words = sum(len(line["text"].split()) for scene in prepared["scenes"] for line in scene["lines"])
                if not minimum <= words <= maximum:
                    raise ValueError(f"Toplam {words} sözcük var. {minimum}–{maximum} arasında kal.")
            return prepared
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            if attempt == 2:
                raise
            print(f"Senaryo düzeltme gerektiriyor (taslak {attempt + 1}): {exc}", flush=True)
            corrections.append(f"{attempt + 1}. taslaktaki şu hatayı tekrarlama. {exc}")


def speak(text: str, direction: str, voice: str, model: str = DEFAULT_TTS_MODEL) -> bytes:
    if not text.strip() or len(text) > 450 or len(direction) > 250:
        raise ValueError("Replik 1–450, oyunculuk yönergesi en çok 250 karakter olmalı.")
    result = generate_content(model, {
        "contents": [{"role": "user", "parts": [
            {"text": text, "speechMetadata": {"style": direction}}
        ]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    })
    return _pcm(result)


def speak_dialogue(lines, voices, model=DEFAULT_TTS_MODEL):
    """Record a short exchange with a stable cast declaration in every request."""
    pair = {line["speaker"] for line in lines}
    if not 2 <= len(lines) <= 6 or len(pair) != 2 or not pair <= set(CAST_SLOTS):
        raise ValueError("Diyalog kaydı için iki oyuncu ve iki ila altı replik gerekli.")
    if len(" ".join(line["text"] for line in lines)) > 450:
        raise ValueError("Diyalog kaydı en fazla 450 karakter olmalı.")
    parts = []
    speakers = [{"speaker": role, "voiceConfig": {"voice": voices[role]}} for role in sorted(pair)]
    for line in lines:
        role = line["speaker"]
        parts.append({"text": line["text"], "speechMetadata": {
            "speaker": role, "style": line["direction"]}})
    return _pcm(generate_content(model, {
        "contents": [{"role": "user", "parts": parts}], "generationConfig": {"responseModalities": ["AUDIO"],
            "speechConfig": {"multiSpeakerVoiceConfig": {"speakerVoiceConfigs": speakers}}}}))


def _pcm(result):
    parts = result["candidates"][0].get("content", {}).get("parts", [])
    pcm = bytearray()
    for part in parts:
        blob = part.get("inlineData")
        if not blob:
            continue
        mime = blob.get("mimeType", "").lower().replace(" ", "")
        try:
            data = base64.b64decode(blob["data"], validate=True)
            if mime.split(";")[0] in ("audio/wav", "audio/x-wav"):
                with wave.open(io.BytesIO(data), "rb") as audio:
                    if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 24000):
                        raise ValueError("unexpected WAV format")
                    frames = audio.getnframes()
                    data = audio.readframes(frames)
                    if len(data) != frames * 2:
                        raise ValueError("incomplete WAV")
            else:
                media_type, *params = mime.split(";")
                fields = dict(param.split("=", 1) for param in params if "=" in param)
                if (media_type, fields.get("rate", "24000"), fields.get("channels", "1")) != ("audio/l16", "24000", "1"):
                    raise ValueError("unexpected PCM format")
        except (KeyError, binascii.Error, wave.Error, EOFError, ValueError):
            raise RuntimeError("Gemini geçerli 24 kHz mono PCM ses döndürmedi.") from None
        if not data or len(data) % 2:
            raise RuntimeError("Gemini boş veya yarım ses örneği döndürdü.")
        pcm.extend(data)
    if not pcm:
        raise RuntimeError("Gemini bu replik için ses döndürmedi.")
    return bytes(pcm)
