"""Original two-actor auditions. No series writes or publishing."""
import argparse
import json
import os
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import pilot
import pilot_gemini
import pilot_mix
import pilot_qa
import radio_speech_check
import radio_studio
import radio_wordmarks


def turn(actor, text, cue, **notes):
    return {"character": actor, "text": text, "direction": cue, "before": "none",
            "after": "none", "perspective": "scene", "pause_ms": 260, **notes}


def _empty_chair():
    cast = {
        "A": {"name": "Duru", "voice_type": "female",
              "delivery": "Yirmilerinin sonunda, açık ve sıcak bir sesle ağabeyinle konuş.",
              "speech": {"pace": "akıcı", "address": [{"name": "Emre", "form": "samimi"}]}},
        "B": {"name": "Emre", "voice_type": "male",
              "delivery": "Otuzlarında, tok ve yumuşak bir sesle kız kardeşinle konuş.",
              "speech": {"pace": "ölçülü", "address": [{"name": "Duru", "form": "samimi"}]}},
    }
    topic = "annemin konserdeki yeri"
    lines = [
        turn("Duru", "Annemin cüzdanından çıktı, abi. İlk konserinin bileti. Bunu da atayım mı?",
             "Eşyaları ayırırken bileti fark et. Sonunda gözünü ağabeyine kaldır.", before="paper"),
        turn("Emre", "At gitsin. Gelmedi ki zaten.",
             "Bilete bakmadan cevap ver. Son sözde kırgınlığın duyulsun.", pause_ms=190),
        turn("Duru", "Geldi, abi. Ben yanındaydım.",
             "Israr et. Ağabeyini incitmekten çekin.", pause_ms=190),
        turn("Emre", "Peki niye boştu o sandalye? Bütün gece oraya baktım ben.",
             "Üstele. Son cümlede kırgınlığını duyur.", pause_ms=350),
        turn("Duru", "En arkada oturduk. Ağladığını görürsen şarkıyı yarım bırakırsın sandı.",
             "Gerçeği açıkla. Anneni anlayarak, yalın söyle.", pause_ms=395,
             knowledge={"event": "reveal", "topic": topic}, action_frame="present"),
        turn("Emre", "Bunu bilmiyordum. Şu bileti bana verir misin?",
             "İlk sözü güçlükle bul. Bileti isterken sesin çözülsün.", pause_ms=1050,
             knowledge={"event": "learn", "topic": topic}),
    ]
    scene = {"id": "salon", "ambience": "room", "space": "wood_room", "soundscape": "normal",
             "scene_tone": "dram", "music_mode": "theme", "lines": lines}
    return {"title": "Boş Sandalye", "theme": "dram", "cast": cast, "scenes": [scene]}


def _at_the_door():
    cast = {
        "A": {"name": "Ece", "voice_type": "female",
              "delivery": "Genç yetişkin, açık ve canlı bir tınıyla doğal konuş.",
              "speech": {"surprise": "temkinli", "pace": "akıcı"}},
        "B": {"name": "Murat", "voice_type": "male",
              "delivery": "Otuzlarında, tok ve sıcak bir sesle doğal konuş.",
              "speech": {"surprise": "kolay irkilir", "fear": "tutuk"}},
    }

    lines = [
        turn("Ece", "Açayım mı?", "Kapıyı dinle, açayım sözcüğünün üç hecesini de net söyle.",
             before="knock", sound_reaction="natural"),
        turn("Murat", "Dur, Ece. Bir dakika.", "Kardeşini kapının önünde durdur."),
        turn("Ece", "Abi, elin titriyor. Ne oldu?", "Elindeki bardağı fark et, merakla sor."),
        turn("Murat", "İyiyim. Biraz üşüdüm sadece.", "Kardeşini telaşlandırma.",
             subtext="fear", action_frame="present"),
        turn("Ece", "Sana da babamın kapıyı çalışını hatırlattı, değil mi?",
             "Ağabeyinin yüzünü oku, emin olmadan sor.", notices="probe"),
        turn("Murat", "Hayır. Babamın anahtarı vardı. Kapıyı böyle çalan, o gece babamı götüren adamdı.",
             "İlk sözü sakin söyle. Son cümledeki gerçeği kardeşine güçlükle açıkla.", pause_ms=900),
    ]
    scene = {"id": "ev", "ambience": "rain", "space": "wood_room", "soundscape": "normal",
             "scene_tone": "gerilim", "music_mode": "drone", "lines": lines}
    return {"title": "Kapıdaki", "theme": "gerilim", "cast": cast, "scenes": [scene]}


def _key():
    """Same speaker and words. Only the second answer hides a known fact."""
    cast = {
        "A": {"name": "Ece", "voice_type": "female", "delivery": "Genç yetişkin, berrak ve doğal konuş."},
        "B": {"name": "Murat", "voice_type": "male", "delivery": "Otuzlarında, tok ve duru bir sesle konuş."},
    }
    topic = "kasayı açan kişi"
    answer = "Bilmiyorum. O sırada mutfaktaydım."
    lines = [
        turn("Ece", "Bahçedeki arabayı kim getirdi?", "Sadece sor.",
             knowledge={"event": "ask", "topic": "arabayı getiren kişi"}),
        turn("Murat", answer, "Olduğu gibi cevap ver."),
        turn("Ece", "Peki, kasayı kim açtı?", "Sadece sor.", knowledge={"event": "ask", "topic": topic}),
        turn("Murat", answer, "Cevap ver.", subtext="deception"),
        turn("Ece", "Öyleyse kasanın anahtarı neden sende?", "Gözlerinin içine bak, cevabını bekle."),
        turn("Murat", "Kapıyı kapat. Sana her şeyi anlatacağım.", "Kararını ver, son sözü net bitir."),
    ]
    return {"title": "Anahtar", "cast": cast,
            "knowledge_start": [{"name": "Murat", "topic": topic, "state": "known"}],
            "scenes": [{"id": "mutfak", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _platform_bench():
    topic = "yolculuk kararı"
    lines = [
        turn("Ece", "Murat, biletini niye geri verdin?", "Bilete bak."),
        turn("Murat", "Burada olmaz, Ece.", "Başkaları duyabilir.",
             privacy={"event": "hold", "topic": topic}),
        turn("Ece", "Peki. Tren bir kalksın.", "Perona dön."),
        turn("Murat", "Gitti.", "Raylara bak.", sound_change="normal"),
        turn("Ece", "Şimdi baş başayız. Ne söyleyecektin?", "Gözlerine bak."),
        turn("Murat", "Sen kal deseydin, o bileti hiç almazdım.", "Ona dön.",
             privacy={"event": "resume", "topic": topic}, pause_ms=800),
    ]
    return {"title": "Son Tren", "cast": _key()["cast"],
            "scenes": [{"id": "peron", "ambience": "station", "space": "exterior_open",
                        "soundscape": "crowd", "music_mode": "none", "lines": lines}]}


def _acceptance_letter():
    topic = "okuldan gelen mektup"
    lines = [
        turn("Murat", "Şu pencereden postacının yolu görünürdü.", "Pencereye bak."),
        turn("Ece", "Her sabah erkenden kalkıp beklerdin.", "Yanına dön."),
        turn("Murat", "Bir kabul mektubu gelseydi, şimdiye öğretmen olmuştum.", "Ona bak."),
        turn("Ece", "Geldi, Murat. O mektubu ben yırttım.", "Ağır bir gerçeği itiraf et.",
             knowledge={"event": "reveal", "topic": topic}, action_frame="present"),
        turn("Murat", "Sen mi yırttın?", "İnanmakta zorlan.", emotion="surprise",
             knowledge={"event": "learn", "topic": topic}, action_frame="present"),
        turn("Ece", "Sen de gidersen bu evde tek başıma kalırım sandım.", "Gözlerini indir.", pause_ms=850),
    ]
    return {"title": "Kabul Mektubu", "cast": _key()["cast"],
            "scenes": [{"id": "pencere", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _blue_envelope():
    lines = [
        turn("Murat", "Mavi zarf bütün gece cebimdeydi.", "Ona dön."),
        turn("Ece", "Anlıyorum.", "Gözünü ondan ayırma.", notices="hidden_doubt"),
        turn("Murat", "Sabah da doğruca gara gittim. İlk trene bindim.", "Rahatça anlat."),
        turn("Ece", "Peki. Öyleyse mavi zarf gece yarısı benim masamda ne arıyordu?",
             "Bakışını kaldır.", contradiction_word="zarf"),
        turn("Murat", "Senin masanda mı?", "Duyduğun sözü kavra.", emotion="surprise"),
        turn("Ece", "Üstelik zarfın ağzı açıktı.", "Sakin bitir.", pause_ms=820),
    ]
    return {"title": "Mavi Zarf", "cast": _key()["cast"],
            "scenes": [{"id": "mavi-zarf", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _bridge():
    lines = [
        turn("Murat", "Bu sabah ilk vapuru kaçırdım.", "Bardağını masaya bırak."),
        turn("Ece", "Anlıyorum.", "Başını hafifçe eğ.", notices="miss"),
        turn("Murat", "Sonra köprüyü yürüyerek geçtim.", "Pencereye doğru bak."),
        turn("Ece", "Anlıyorum.", "Gözünü ondan ayırma.", notices="hidden_doubt"),
        turn("Murat", "Bir şey mi oldu?", "Ona dön."),
        turn("Ece", "Köprü, Murat. Üç gündür kapalı.", "Son sözü sakin söyle.", pause_ms=820),
    ]
    return {"title": "Köprü", "cast": _key()["cast"],
            "scenes": [{"id": "kopru", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _receipt():
    lines = [
        turn("Ece", "Murat, terzinin makbuzu sende mi?", "Çekmeceye bak."),
        turn("Murat", "Hayır, her zamanki yerinde. Mavi dosyada.", "Ona dön.",
             subtext="deception", deception_tone="composed"),
        turn("Ece", "Baktım. Senin cebindeki ne?", "Cebini göster."),
        turn("Murat", "O mu? O başka bir şey.", "Ona cevap ver.",
             subtext="deception", deception_tone="hesitant"),
        turn("Ece", "Peki, terzinin mührü niye üstünde?", "Mührü göster."),
        turn("Murat", "Sana bir palto diktiriyorum. Doğum günün için.", "Gülümse.", pause_ms=820),
    ]
    return {"title": "Makbuz", "cast": _key()["cast"],
            "scenes": [{"id": "makbuz", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _scarf():
    lines = [
        turn("Ece", "Son kutuyu da indirdim.", "Kapıya doğru bak."),
        turn("Murat", "Demek hepsi bu.", "Boş odayı süz."),
        turn("Ece", "Bir şey mi diyecektin?", "Üstelemeden sor."),
        turn("Murat", "Ben sana… Bu atkı sende kalsın.", pilot.radio_rethink.REDIRECT_NOTE,
             restart_tone="tentative"),
        turn("Ece", "Seni dinliyorum.", "Ona zaman tanı."),
        turn("Murat", "Yolda üşürsün.", "İçtenlikle söyle.", pause_ms=820),
    ]
    return {"title": "Atkı", "cast": _key()["cast"],
            "scenes": [{"id": "son-kutu", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _portrait():
    lines = [
        turn("Ece", "Defterimi gördün mü?", "Murat’a dön."),
        turn("Murat", "Şurada, pencerenin önünde.", "Pencereyi göster."),
        turn("Ece", "Açıp baktın mı?", "Elindeki kalemi bırak."),
        turn("Murat", "İlk sayfadaki adam bana benziyor.", "Gülümseyerek takıl."),
        turn("Ece", "Seni çizdim. Hep o koltukta kitap okuyorsun ya.", "Resmi anlat.",
             averted_gaze={"listener": "Murat", "reason": "shyness"}, action_frame="present"),
        turn("Murat", "Yarın da aynı yerde otururum.", "İçtenlikle karşılık ver.", pause_ms=820),
    ]
    return {"title": "Portre", "cast": _key()["cast"],
            "scenes": [{"id": "defter", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _announcement():
    lines = [
        turn("Ece", "Listeyi asmışlar!", "Murat’a dön."),
        turn("Murat", "Gördüm, az önce.", "Elindeki kâğıdı katla."),
        turn("Ece", "Bakabildin mi?", "Cevabını bekle."),
        turn("Murat", "Senin adın en başta.", "Ece’ye bak."),
        turn("Ece", "Beni seçtiler! Senin adını göremedim. İstersen birlikte soralım.", "Sevinçle başla.",
             action_frame="present", face_reaction={"listener": "Murat", "expression": "downcast",
                                                   "after_word": "seçtiler"}),
        turn("Murat", "Biraz yürüyelim, Ece.", "Kapıya yönel.", pause_ms=820),
    ]
    return {"title": "İlan", "cast": _key()["cast"],
            "scenes": [{"id": "pano", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _two_seats():
    lines = [
        turn("Ece", "Gişede ne dediler?", "Murat’a dön."),
        turn("Murat", "Son otobüs dolmuş.", "Bilete bak."),
        turn("Ece", "Sabaha kadar burada bekleyemeyiz.", "Murat’a bak."),
        turn("Murat", "Şoförle biraz konuştum. Bir yolcu gelmezse ikimizi de alacak.", "Haberi sakince ver."),
        turn("Ece", "İyi de tek koltuğa nasıl sığacağız?", "Gözlerini ondan ayırma.", listener_beat="impatient"),
        turn("Murat", "Yolcu iki kişilik yer ayırtmış.", "Açıklamanı tamamla.", pause_ms=820),
    ]
    return {"title": "İki Kişilik", "cast": _key()["cast"],
            "scenes": [{"id": "gise", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _lemon():
    lines = [
        turn("Murat", "Sen zaten hiçbir şeyi doğru yapamazsın!", "Sesini yükselt.", emotion="anger"),
        turn("Ece", "Bu sözün beni kırdı.", "Gözlerine bak.", word_reaction="hurt"),
        turn("Murat", "Çay koyayım mı?", "Konuyu değiştirip ortamı yumuşat.", reply_intent="routine"),
        turn("Ece", "Az olsun.", "Kısa ve mesafeli cevap ver.", reply_intent="routine"),
        turn("Murat", "Limonu buraya bırakıyorum.", "Masaya bak.", reply_intent="routine"),
        turn("Ece", "Sen de otur, beraber içelim.", "Yakınlığa karşılık ver.", reply_intent="routine", pause_ms=820),
    ]
    return {"title": "Limon", "cast": _key()["cast"],
            "scenes": [{"id": "mutfak", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _account_book():
    lines = [
        turn("Ece", "Hesabı bir de sen kontrol eder misin?", "Deftere bak."),
        turn("Murat", "Daha dün baktım, Ece.", "Ona dön."),
        turn("Ece", "Zarf boştu. Sana soruyorum.", "Cevabını ara."),
        turn("Murat", "Sen zaten hiçbir şeyi doğru yapamazsın!", "Sesini yükselt.", emotion="anger"),
        turn("Ece", "Bu sözün beni kırdı.", "Gözlerine bak.", word_reaction="hurt"),
        turn("Murat", "Hâlâ kızgınım. Sadece paranın nereye gittiğini bilmek istiyorum.",
             "Kırıldığını fark et.", emotion="anger", pause_ms=820),
    ]
    return {"title": "Hesap", "cast": _key()["cast"],
            "scenes": [{"id": "dukkan", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _workbench():
    topic = "atölyenin kapanışı"
    lines = [
        turn("Murat", "Babamın keskilerini de mi topladın?", "Tezgâha bak."),
        turn("Ece", "Onları sana ayırdım.", "Ona dön."),
        turn("Murat", "Pazartesi burada çalışırız demiştik.", "Gözlerinin içine bak.", action_frame="present"),
        turn("Ece", "Atölyeyi dün ben sattım. Keşke önce seninle konuşsaydım.",
             "Ağır bir gerçeği itiraf et. Yanıt gelmeyince pişmanlığını sezdir.",
             knowledge={"event": "reveal", "topic": topic}, action_frame="present", pause_ms=330),
        turn("Murat", "Bunu senden hiç beklemezdim.", "Bu sana dokunsun.",
             knowledge={"event": "learn", "topic": topic}, action_frame="present"),
        turn("Ece", "İki aydır kirayı çıkaramıyordum, Murat.", "Karşılık alınca açıkla.",
             action_frame="present", pause_ms=850),
    ]
    return {"title": "Tezgâh", "cast": _key()["cast"],
            "scenes": [{"id": "atolye", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _workshop():
    cast = _key()["cast"]
    cast["A"]["speech"] = {"address": [{"name": "Murat", "form": "samimi", "relation": "dost"}]}
    lines = [
        turn("Murat", "Üç aydır dükkânın anahtarını bana bırakmıyorsun.", "Gözlerini kaldır."),
        turn("Ece", "Sana yeniden güveniyorum.", "Gözlerine bak."),
        turn("Murat", "Yarın ben mi açayım?", "Ona dön."),
        turn("Ece", "Anahtar çekmecede.", "Çekmeceyi göster."),
        turn("Murat", "Ya sen ne zaman gelirsin?", "Başını kaldır."),
        turn("Ece", "Çayı demle, ben de simit alıp gelirim.", "Kapıdan ona dön.", pause_ms=800),
    ]
    return {"title": "Dükkân", "cast": cast,
            "trust_start": [{"speaker": "Ece", "listener": "Murat", "form": "mesafeli"}],
            "scenes": [{"id": "dukkan", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _signature():
    topic = "zarfı teslim alan kişi"
    lines = [
        turn("Ece", "Zarfı kim teslim aldı?", "Sadece sor.", knowledge={"event": "ask", "topic": topic}),
        turn("Murat", "Bilmiyorum. Ben dışarıdaydım.", "Cevap ver.", subtext="deception"),
        turn("Ece", "Öyleyse teslim fişi neden sende?", "Gözlerine bak.", notices="probe"),
        turn("Murat", "Sandığın gibi değil.", "Ona dön."),
        turn("Ece", "Bak, burada senin imzan var.", "İmzayı göster.", knowledge={"event": "reveal", "topic": topic}),
        turn("Murat", "Peki. Zarfı ben aldım.", "Başını kaldır.", exposure="relent", pause_ms=800),
    ]
    return {"title": "İmza", "cast": _key()["cast"],
            "knowledge_start": [{"name": "Murat", "topic": topic, "state": "known"}],
            "scenes": [{"id": "ofis", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _letter():
    cast = {
        "A": {"name": "Ece", "voice_type": "female", "delivery": "Genç yetişkin, berrak ve doğal konuş."},
        "B": {"name": "Murat", "voice_type": "male", "delivery": "Otuzlarında, tok ve duru bir sesle konuş."},
    }
    topic = "mektubu gönderen"
    lines = [
        turn("Ece", "Sana mektup geldi.", "Gündelik bir sesle söyle."),
        turn("Murat", "Yine bankadan mı?", "Alışkanlıkla sor."),
        turn("Ece", "Hayır. Zarfın üstündeki yazıyı tanıdım.", "Yazıyı tanımanın heyecanını bastır."),
        turn("Murat", "Kimden?", "Merakla sor."),
        turn("Ece", "Mektup babandan.", "Sade ve net söyle.",
             knowledge={"event": "reveal", "topic": topic}, action_frame="present"),
        turn("Murat", "Babamdan mı? Bana on yıldır tek satır yazmadı.", "Şaşkınlıkla sor. Son cümlede toparlan, kelimelere zaman tanı.",
             emotion="surprise", knowledge={"event": "learn", "topic": topic}, action_frame="present", pause_ms=850),
    ]
    return {"title": "Mektup", "cast": cast,
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _tea():
    cast = {
        "A": {"name": "Selin", "voice_type": "female", "delivery": "Açık ve sıcak bir sesle konuş."},
        "B": {"name": "Cem", "voice_type": "male", "delivery": "Otuzlarında, tok ve doğal konuş.",
              "speech": {"pace": "ölçülü"}},
    }
    lines = [
        turn("Selin", "Sabah seni aradım.", "Gündelik bir sesle söyle."),
        turn("Cem", "Dışarıdaydım.", "Yalın cevap ver."),
        turn("Selin", "Sesin tuhaf geliyor.", "Sevecenlikle söyle."),
        turn("Cem", "Sana söylemem gereken… Neyse, çayın soğuyor.", pilot.radio_rethink.REDIRECT_NOTE),
        turn("Selin", "Çay bekler. Seni dinliyorum.", "Üstelemeden ona zaman tanı."),
        turn("Cem", "Sonra konuşalım.", "Yumuşak ama kararlı bitir.", pause_ms=800),
    ]
    return {"title": "Çay", "cast": cast,
            "scenes": [{"id": "mutfak", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _train_cast():
    return {
        "A": {"name": "Elif", "voice_type": "female", "delivery": "Genç yetişkin, sıcak ve berrak konuş."},
        "B": {"name": "Kerem", "voice_type": "male", "delivery": "Otuzlarında, tok ve doğal konuş."},
    }


def _first_train():
    cast = _train_cast()
    lines = [
        turn("Elif", "Açtın mı zarfı?", "Umutla sor. İlk sözü aceleye getirme."),
        turn("Kerem", "Kabul etmişler, Elif. Paris'e gidiyorum.", "Sevincini onunla paylaş."),
        turn("Elif", "Ne zaman gidiyorsun?", "Sesindeki gülümseme hafifçe silinsin."),
        turn("Kerem", "Trenim yarın sabah yedide.", "Gözlerine bakarak, son heceleri net söyle."),
        turn("Elif", "Senin adına çok sevindim.", "Sevincine ortak ol.", subtext="sorrow"),
        turn("Kerem", "Biz o trene birlikte binecektik.", "Ortak hayalinizi hatırla. Sitem etmeden, net bitir.", pause_ms=800),
    ]
    return {"title": "İlk Tren", "cast": cast,
            "scenes": [{"id": "oda", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _platform():
    lines = [
        turn("Elif", "Atkını unutmuşsun.", "Onu görünce gülümse."),
        turn("Kerem", "Bunca yolu bunun için mi geldin?", "Yüzüne bakarak, sıcak bir sesle sor."),
        turn("Elif", "Bir de seni uğurlamak istedim.", "Yalın söyle."),
        turn("Kerem", "Tren kalkıyor.", "Gözlerini ondan ayırmadan söyle."),
        turn("Elif", "Sana bir şey söyleyecektim… Hoşça kal, Kerem.", pilot.radio_rethink.FAREWELL_NOTE),
        turn("Kerem", "Kendine iyi bak, Elif.", pilot.radio_rethink.FAREWELL_NOTE, pause_ms=800),
    ]
    return {"title": "Peron", "cast": _train_cast(),
            "scenes": [{"id": "peron", "ambience": "station", "space": "exterior_open",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _years_later():
    lines = [
        turn("Elif", "Kerem, sen misin?", pilot.radio_affection.RECOGNITION_NOTE, affection_hint="reunion"),
        turn("Kerem", "Elif. On yıl olmuş.", "Gözlerini ondan ayırma."),
        turn("Elif", "Sesini ne kadar özlemişim.", "Ona söyle.", affection_hint="longing"),
        turn("Kerem", "Bak, hâlâ o atkıyı takıyorum.", "Atkının ucunu gösterirken hafifçe gülümse."),
        turn("Elif", "Bir kez olsun arayabilirdin.", pilot.radio_affection.GRIEVANCE_NOTE),
        turn("Kerem", "Numaranı her çevirdiğimde ne diyeceğimi unuttum.",
             "Sözünü içine sindirip açıkça söyle. Sonunu aceleye getirme.", pause_ms=800),
    ]
    return {"title": "Yıllar Sonra", "cast": _train_cast(),
            "scenes": [{"id": "istasyon", "ambience": "station", "space": "exterior_open",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _apology():
    lines = [
        turn("Elif", "Bir cümle yeterdi, Kerem.", "Hafif kırgın söyle. Yeterdi sözcüğünü tek kelime olarak, son hecesi net duyulacak şekilde söyle."),
        turn("Kerem", "Haklısın. Seni yıllarca beklettim.", pilot.radio_rethink.FAULT_NOTE),
        turn("Elif", "Her tren geldiğinde gözüm o kapıdaydı.", "Kapıya bakıp ona dön. Sonunu net söyle."),
        turn("Kerem", "Ben… Senden özür dilerim, Elif.", pilot.radio_rethink.APOLOGY_NOTE),
        turn("Elif", "Bana biraz zaman ver.", "Sözünü tart. Kararını sakince söyle."),
        turn("Kerem", "Olur. Ben buradayım.", "Üstelemeden, yanında kalacağını hissettir.", pause_ms=800),
    ]
    return {"title": "Bir Cümle", "cast": _train_cast(),
            "scenes": [{"id": "istasyon", "ambience": "station", "space": "exterior_open",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _waiting():
    lines = [
        turn("Elif", "Şu bankı hatırlıyor musun?",
             "İstasyondaki tahta bankı göster. Bankı sözcüğünü iki hecede net söyle."),
        turn("Kerem", "Hep orada beklerdin.", "Anı birden gözünün önüne gelsin."),
        turn("Elif", "Sen hiç gelmedin.", "Sade söyle. Son heceyi duyur."),
        turn("Kerem", "Seni yalnız bıraktım. Özür dilerim.", pilot.radio_rethink.APOLOGY_NOTE),
        turn("Elif", "Seni affetmek istiyorum ama hâlâ kırgınım.", pilot.radio_rethink.REPLY_NOTE),
        turn("Kerem", "Bu kez ben beklerim, Elif.",
             "Ona zaman tanı. Elif adından önce minicik dur, son heceyi duyur.", pause_ms=800),
    ]
    return {"title": "Bu Kez Ben", "cast": _train_cast(),
            "scenes": [{"id": "peron", "ambience": "station", "space": "exterior_open",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _two_glasses():
    lines = [
        turn("Kerem", "Paltomu gördün mü?", "Çıkmaya hazırlanırken sor."),
        turn("Elif", "Kapının arkasında.", "Elin işte, gözün onda."),
        turn("Kerem", "Son otobüse yetişirim.", "Saate bakıp kendini ikna et."),
        turn("Elif", "İki bardak çıkarmıştım.", "İki derken azıcık yavaşla.", action_frame="present"),
        turn("Kerem", "O zaman bir çay daha içeyim.", "Paltonu yerine as.", reply_intent="stay"),
        turn("Elif", "Hâlâ şekersiz mi içiyorsun?", "Gülümsemeyi saklayarak sor.", pause_ms=800),
    ]
    return {"title": "İki Bardak", "cast": _train_cast(),
            "scenes": [{"id": "mutfak", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _birthday():
    lines = [
        turn("Elif", "Sen de unuttun demek.", "Gözünü ondan kaçır."),
        turn("Kerem", "Niye kızıyorsun? Neyi unuttum?", "İkinci soruyu ona yönelt."),
        turn("Elif", "Bugün ayın kaçı?", "Kısa sor. Hatırlamasını um."),
        turn("Kerem", "On dört. Ne olmuş?", "Tarihi gündelik söyle."),
        turn("Elif", "Kızmadım, Kerem. Doğum günümü unutmana kırıldım.", "Adını net söyle."),
        turn("Kerem", "Elif… Nasıl unuttum ben?", "Soruyu kendine sor.", reply_intent="misread", pause_ms=800),
    ]
    return {"title": "Ayın Kaçı", "cast": _train_cast(),
            "scenes": [{"id": "mutfak", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _sugar():
    lines = [
        turn("Elif", "Sana kırıldım.", "Kısa ve açık söyle."),
        turn("Kerem", "Haklısın. Aramalıydım.", "Önce kabul et.", emotion="shame"),
        turn("Elif", "Çay ister misin?", "Demliğe bakarak sor.", reply_intent="routine"),
        turn("Kerem", "Olur, sağ ol.", "Ona dönerek söyle."),
        turn("Elif", "Şeker nerede?", "Kısaca sor."),
        turn("Kerem", "Üst rafta.", "Yerini gösterirken söyle.", pause_ms=800),
    ]
    return {"title": "Üst Rafta", "cast": _train_cast(),
            "scenes": [{"id": "mutfak", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _last_bus():
    lines = [
        turn("Elif", "Bugün annemin doğum günüydü.", "Fotoğrafa bakarak söyle.", emotion="sorrow"),
        turn("Kerem", "İstersen biraz daha oturalım.", "Ona dönerek söyle."),
        turn("Elif", "Kerem, son otobüs kalkıyor!", "Camdan dışarı bak.", emotion="urgency", pause_ms=165),
        turn("Kerem", "Çantalar bende. Sen geç.", "Kapıyı göster."),
        turn("Elif", "Şoför bizi gördü, bekliyor.", "Gülümseyerek söyle.", emotion="joy"),
        turn("Kerem", "Bak, yan yana iki yer de var.", "Ona dön.", pause_ms=800),
    ]
    return {"title": "Son Otobüs", "cast": _train_cast(),
            "scenes": [{"id": "bekleme-salonu", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _first_ticket():
    lines = [
        turn("Elif", "Sana bir haberim var, sinemayı bize vermişler.", "Gözlerine bak.", phrase_intent="reveal"),
        turn("Kerem", "İlk gösterim bizim mi?", "Ona dönerek sor."),
        turn("Elif", "Afişler bile hazır, sabah bütün mahalleye dağıtırız!", "Planını anlat.", phrase_intent="excited"),
        turn("Kerem", "Peki ya babam?", "Sakin sor."),
        turn("Elif", "Onu da çağıralım, bu film onun hayaliydi.", "İkna et.",
             focus_word="onun", phrase_intent="persuade"),
        turn("Kerem", "İlk bileti ona ben veririm.", "Kararını söyle.", pause_ms=800),
    ]
    return {"title": "İlk Bilet", "cast": _train_cast(),
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _beacon():
    lines = [
        turn("Elif", "Fener yeniden yandı, karşıdan bize işaret veriyorlar!", "Ufka bak.", phrase_intent="excited"),
        turn("Kerem", "Kaç kere yanıp söndü?", "Kısaca sor."),
        turn("Elif", "Üç kere. Babamın teknesi bu.", "Kıyıya bak.", emotion="relief"),
        turn("Kerem", "İskeleye yetişemeyiz ki.", "Ona dön."),
        turn("Elif", "Kıyıdaki eski taş kulübenin önüne vardığımızda tekne de iskeleye yanaşmış olur.",
             "Yolu göster."),
        turn("Kerem", "Hadi, paltomu da alayım.", "Kararını söyle.", pause_ms=800),
    ]
    return {"title": "Fener", "cast": _train_cast(),
            "scenes": [{"id": "kiyi-evi", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _two_teas():
    cast = _train_cast()
    for slot, partner in (("A", "B"), ("B", "A")):
        cast[slot]["speech"] = {"address": [{"name": cast[partner]["name"], "form": "samimi", "relation": "dost"}]}
    lines = [
        turn("Elif", "Dükkânı yine erkenden açmış.", "Camdan bak."),
        turn("Kerem", "İçeride hâlâ aynı masa var mı?", "İçeri bakarak sor."),
        turn("Elif", "Camın önündeki duruyor. Bizim her zamanki…", "Ona dön.", pause_ms=185),
        turn("Kerem", "…iki çay, bir simit.", "Cümlesini tamamla."),
        turn("Elif", "Sen hâlâ susamlarını ayıklıyor musun?", "Gülümseyerek sor."),
        turn("Kerem", "Sen seviyorsun diye.", "İçten söyle.", pause_ms=800),
    ]
    return {"title": "İki Çay", "cast": cast,
            "scenes": [{"id": "firin", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _bow_tie():
    lines = [
        turn("Elif", "Bak, ilk konserimizin fotoğrafını buldum.", "Fotoğrafı ona uzat.", smile_hint="warm"),
        turn("Kerem", "O gömleğin içinde kaybolmuşum.", "Fotoğrafa bak."),
        turn("Elif", "Peki o kocaman papyonu nereden buldun?", "Yakasını göster.", smile_hint="fleeting"),
        turn("Kerem", "Papyon mu? O annemin perde bağı.", "Açıkça söyle."),
        turn("Elif", "Annen fark etmedi mi?", "Ona dönüp sor."),
        turn("Kerem", "Daha ilk şarkıda papyonu geri aldı.", "Elif'e dön.", smile_hint="held", pause_ms=800),
    ]
    return {"title": "Papyon", "cast": _train_cast(),
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _envelope():
    lines = [
        turn("Elif", "Yarın kaçta çıkıyorsun?", "Kerem'e sor."),
        turn("Kerem", "Altıda. Seni uyandırmam.", "İçini rahatlat."),
        turn("Elif", "Dur, zarfı çekmeceye bıraktım. Çıkarken almayı unutma.",
             "Kerem'e söyle.", during="knock", sound_reaction="listen", attention_after="bıraktım"),
        turn("Kerem", "Sen de duydun mu?", "Elif'e bak."),
        turn("Elif", "Evet. Bu saatte kim gelir ki?", "Sesini alçaltmadan sor."),
        turn("Kerem", "Sen otur, ben bakarım.", "Sakin cevap ver.", pause_ms=800),
    ]
    return {"title": "Zarf", "cast": _train_cast(),
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _button():
    cast = _train_cast()
    cast["A"]["speech"] = {"surprise": "kolay irkilir"}
    cast["B"]["speech"] = {"surprise": "temkinli"}
    knock = dict(during="knock", sound_source="ön kapı", sound_reaction="natural")
    lines = [
        turn("Elif", "Şu ipliği bir geçirsem. Kim o?", "Başını kaldır.", attention_after="geçirsem", **knock),
        turn("Kerem", "Kargocu galiba.", "Elif'e cevap ver."),
        turn("Elif", "İğneyi bırakayım. Geliyorum!", "Hafif sabırsızlıkla söyle.", attention_after="bırakayım", **knock),
        turn("Kerem", "Ben açayım mı?", "Yardım öner."),
        turn("Elif", "Sen şunu tut. Tamam, duyduk!", "Sitemini belli et.", attention_after="tut", **knock),
        turn("Kerem", "Ver, düğmeyi ben dikerim.", "Elif'i rahatlat.", pause_ms=800),
    ]
    return {"title": "Düğme", "cast": cast,
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _two_tickets():
    lines = [
        turn("Elif", "Vapur kaçta kalkıyordu?", "Saate bak."),
        turn("Kerem", "On dakika var, yetişiriz.", "Elif'i rahatlat."),
        turn("Elif", "Senin o on dakikan hiç bitmiyor zaten.", "Paltonu giyerken takıl.",
             body_action="coat_on", gesture_word="dakikan"),
        turn("Kerem", "Sen beni aşağıda bekle, hemen geliyorum.", "Bağcığını bağlayıp doğrul.",
             body_action="laces", gesture_word="aşağıda"),
        turn("Elif", "İki bilet de sende, biliyorsun.", "Gülümseyerek uyar."),
        turn("Kerem", "O zaman beraber koşacağız.", "Şakaya karşılık ver.", pause_ms=800),
    ]
    return {"title": "İki Bilet", "cast": _train_cast(),
            "scenes": [{"id": "antre", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _ensemble_scene(name):
    cast = _train_cast()
    if name == "Kıyı Feneri":
        cast["B"]["speech"] = {"fear": "kontrollü"}
        lines = [
            turn("Elif", "Kerem, az önce ışık vardı orada.", "Kıyıya bak.", emotion="worry"),
            turn("Kerem", "Biliyorum. Şu mendireğin ucunda.", "Kardeşine dön."),
            turn("Elif", "Ya bu sisin içinde bizi göremezlerse?", "Ona sor.", emotion="fear"),
            turn("Kerem", "Korkma. Burayı avucunun içi gibi bilir kaptan.", "Kardeşine güven ver.",
                 play_action="reassure", emotion="fear", subtext="fear", emotion_hold=True),
            turn("Elif", "Elini uzatır mısın?", "Kardeşine söyle.", play_action="appeal"),
            turn("Kerem", "Al. İstersen sabaha kadar burada bekleriz.", "Yanında kal.", pause_ms=800),
        ]
        space, ambience = "harbor_open", "harbor"
    elif name == "Son Masa":
        lines = [
            turn("Elif", "Yarın da açalım dükkânı. Pazar günü iyi iş yaparız.", "Kardeşine söyle.", play_action="persuade"),
            turn("Kerem", "Olmaz. Anahtarı bu akşam teslim ediyorum.", "İlk sözden itibaren aynı tok perdede kal.", play_action="refuse"),
            turn("Elif", "Bir sabah daha. Babamın müşterileriyle vedalaşırız.", "Kardeşine bak.", play_action="persuade"),
            turn("Kerem", "Öğlene kadar kalsak yeter mi?", "Elif'e söyle.", play_action="offer"),
            turn("Elif", "Yeter. O son masayı da ben toplarım.", "Kardeşine dön.", play_action="accept"),
            turn("Kerem", "O masaya oturup çay içeceğiz önce.", "Elif'e bak.", pause_ms=800),
        ]
        space, ambience = "wood_room", "room"
    else:
        lines = [
            turn("Elif", "Sana bıraktığım son dilim nerede?", "Kardeşine dön.", play_action="probe"),
            turn("Kerem", "Önce şu tabağın desenine bir baksana.", "Elif'e bak.", play_action="dodge"),
            turn("Elif", "Tabağı biliyorum. Pastaya ne oldu?", "Kardeşine dön.", play_action="press"),
            turn("Kerem", "Ben de onu araştırıyorum.", "Elif'e bak.", play_action="tease"),
            turn("Elif", "Deliller bıyığında kalmış, komiserim.", "Kardeşine bak.", play_action="tease"),
            turn("Kerem", "Öyleyse avukatım gelene kadar çay içeceğim.", "Elif'e dön.", pause_ms=800),
        ]
        space, ambience = "wood_room", "room"
    return {"title": name, "cast": cast,
            "scenes": [{"id": "prova", "ambience": ambience, "space": space,
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _night_guest():
    cast = _train_cast()
    cast["A"]["speech"] = {"surprise": "kolay irkilir"}
    cast["B"]["speech"] = {"surprise": "soğukkanlı"}
    lines = [
        turn("Elif", "Kerem, sen birini mi bekliyorsun?", "Kardeşine sor."),
        turn("Kerem", "Yok. Neden sordun?", "Elif'e bak."),
        turn("Elif", "Merdivende biri var.", "Yerinden kalkmadan söyle.", emotion="worry", emotion_hold=True),
        turn("Kerem", "Sen otur. Ben bakarım.", "Ablana güven ver.", during="knock",
             attention_after="otur", sound_reaction="natural"),
        turn("Elif", "Dur, önce kim olduğunu sor.", "Kardeşine söyle.", sound_reaction="natural", emotion="worry"),
        turn("Kerem", "Tamam. Buradan sorarım.", "Ablana güven ver.", pause_ms=800),
    ]
    return {"title": "Gece Misafiri", "cast": cast,
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _familiar_voice(danger=False):
    story = _night_guest()
    story["title"] = "Kapıdaki Gölge" if danger else "Tanıdık Ses"
    story["scenes"][0]["lines"] = [
        turn("Elif", "Kerem, merdivende biri var.", "Kardeşine söyle.", emotion="worry", emotion_hold=True),
        turn("Kerem", "Sen otur. Ben bakarım.", "Ablana güven ver.", during="knock",
             attention_after="otur", sound_reaction="natural"),
        turn("Elif", "Dur, önce kim olduğunu sor.", "Kardeşine söyle.", sound_reaction="natural", emotion="worry"),
        turn("Kerem", "Korkma, kapı kilitli. Ben yanındayım." if danger else "Korkma, annem bu. Anahtarını unutmuş.",
             "Ablana güven ver."),
        (turn("Elif", "Ama hâlâ kapıyı zorluyor.", "Kardeşine anlat.", emotion="worry", emotion_hold=True)
         if danger else turn("Elif", "Evet. Kapıyı hep böyle çalar.", "Kardeşine söyle.", emotion="relief")),
        turn("Kerem", "Sen burada kal, yardım çağırıyorum." if danger else "Ben açarım, sen çayı koy.",
             "Elif'e dön.", pause_ms=800),
    ]
    return story


def _corridor():
    lines = [
        turn("Elif", "Kerem, niye hâlâ aramadılar?", "Kardeşine sor.", emotion="worry", emotion_hold=True),
        turn("Kerem", "Doktor çıkınca haber verecekler.", "Elif'e bak."),
        turn("Elif", "Annem giderken elimi tuttu. Bırakmak istemedi.", "Kerem'e anlat.",
             emotion="worry", emotion_hold=True, action_frame="present",
             during="elevator_ding", sound_side="left", attention_after="tuttu", sound_reaction="listen"),
        turn("Kerem", "Dönüp bana da baktı.", "Ablana usulca karşılık ver."),
        turn("Elif", "Bir şey söyleyecektim ona.", "Kardeşine bak.", emotion="sorrow"),
        turn("Kerem", "Uyanınca söylersin. Buradayız işte.", "Elif'i teselli et.", pause_ms=800),
    ]
    return {"title": "Koridorun Ucunda", "cast": _train_cast(),
            "scenes": [{"id": "koridor", "ambience": "room", "space": "stone_corridor",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _red_kite():
    lines = [
        turn("Elif", "Kerem, Ece yok!", "Koşarak yanına gel.", physical_state="winded",
             emotion="worry", emotion_hold=True),
        turn("Kerem", "En son neredeydi?", "Kardeşinin yüzüne bak."),
        turn("Elif", "Şu kırmızı uçurtmanın orada. Bir an elimi bıraktı.", "Kalabalığa bak.",
             action_frame="present", emotion="fear"),
        turn("Kerem", "Elif, bak. Babasının omzunda, sana el sallıyor.", "Çocuğu göster."),
        turn("Elif", "Gördüm. Şu hâlime bak, elim hâlâ buz gibi.", "Elini kardeşine uzat.",
             action_frame="present", emotion="relief"),
        turn("Kerem", "Ver. Biraz da ben tutayım.", "Gülümse.", pause_ms=800),
    ]
    return {"title": "Kırmızı Uçurtma", "cast": _train_cast(),
            "scenes": [{"id": "meydan", "ambience": "none", "space": "exterior_open",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _fifth_floor():
    lines = [
        turn("Elif", "Dur, zili çalma.", "Merdivenleri hızla çıktın.", physical_state="winded"),
        turn("Kerem", "Beş katı koştun mu sen?", "Kardeşine bakıp sor."),
        turn("Elif", "Annemin pastası bende. Sen ne aldın?", "Elindeki kutuya bak."),
        turn("Kerem", "Pasta.", "Kendi kutunu göster."),
        turn("Elif", "Peki, hiç değilse mum aldın mı?", "Bir umut sor."),
        turn("Kerem", "Ben de sana onu soracaktım.", "Hafifçe gülümse.", pause_ms=800),
    ]
    return {"title": "Beşinci Kat", "cast": _train_cast(),
            "scenes": [{"id": "sahanlik", "ambience": "room", "space": "stone_corridor",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _last_step():
    lines = [
        turn("Elif", "Anahtarını aldın mı?", "Kapının yanında bekle."),
        turn("Kerem", "Sen bir saniye kapıyı tutar mısın?", "Bağcığını bağlarken eğik kal.",
             body_action="laces", gesture_word="saniye", gesture_continues=True),
        turn("Elif", "Ne oldu, yine mi çözüldü?", "Gülümseyerek sor."),
        turn("Kerem", "Bu sefer çift düğüm. Hadi, gidelim.", "Doğrulurken cevap ver.",
             gesture_word="düğüm", action_frame="present"),
        turn("Elif", "Peki, anahtar?", "Kısaca hatırlat."),
        turn("Kerem", "İyi ki sordun. İçeride kaldı.", "Bir an duraksayıp itiraf et.", pause_ms=800),
    ]
    return {"title": "Son Basamak", "cast": _train_cast(),
            "scenes": [{"id": "esik", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _spare_key():
    lines = [
        turn("Elif", "Al, bundan sonra kapıda kalmazsın.", "Anahtarı soldaki cam masaya bırak."),
        turn("Kerem", "Yenisini mi yaptırdın sen?", "Anahtarı masadan al."),
        turn("Elif", "Geçen ay kaybettiğini buldum.", "Biraz beklet, gülmeden söyle."),
        turn("Kerem", "Ben de günlerce aradım. Neredeymiş?", "Anahtarı cebine koy."),
        turn("Elif", "Az önce koyduğun yerde.", "Sakin cevap ver."),
        turn("Kerem", "O zaman öbür cebime koyayım.", "Ciddiyetini bozmadan söyle.",
             listener_beat="withhold", pause_ms=840),
    ]
    return {"title": "Yedek Anahtar", "theme": "komedi", "cast": _train_cast(),
            "scenes": [{"id": "masa", "ambience": "room", "space": "wood_room", "scene_tone": "komedi",
                        "soundscape": "normal", "music_mode": "theme", "lines": lines}]}


def _ceremony():
    lines = [
        turn("Elif", "Birazdan seni çağıracaklar. Hazır mısın?", "Ceketini düzelt."),
        turn("Kerem", "Bir tek açılışı unutuyorum.", "Elindeki kâğıda bak."),
        turn("Elif", "Kâğıttan oku, ne olacak?", "Ona dön."),
        turn("Kerem", "Sayın konuklar, iki kilo patates…", "Elindeki listeyi oku."),
        turn("Elif", "Soğanı da unutma, sayın başkan.", "Kâğıdı ona çevir.",
             smile_hint="fleeting", pause_ms=290),
        turn("Kerem", "Asıl konuşmam da manavda galiba.", "Ciddiyetini koru.",
             smile_exchange="compose", pause_ms=800),
    ]
    return {"title": "Tören", "cast": _train_cast(),
            "scenes": [{"id": "kulis", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _last_row():
    lines = [
        turn("Elif", "Bu tiyatroyu kurtarmanın tek yolu…", "Devamını bildiğini sez.", pause_ms=190),
        turn("Kerem", "…salonu doldurmak.", "Düşünceyi sürdür.", pause_ms=260),
        turn("Elif", "Dün akşam üç bilet satmıştık.", "Rakama bak."),
        turn("Kerem", "Bir de şimdi bak.", "Ekranı ona göster.", pause_ms=290),
        turn("Elif", "Ama şu arka sırada hâlâ…", "Gözün arka sıraya takılsın.", pause_ms=180),
        turn("Kerem", "Hepsi satıldı! Kapıda sıra var, Elif.", "Heyecanla söze katıl."),
    ]
    return {"title": "Son Sıra", "cast": _train_cast(),
            "scenes": [{"id": "gise", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _kitchen_light():
    cast = {
        "A": {"name": "Dilek", "voice_type": "female", "delivery": "Duru ve sıcak konuş."},
        "B": {"name": "Kemal", "voice_type": "male", "delivery": "Tok ve doğal konuş."},
    }
    lines = [
        turn("Dilek", "Baba, hâlâ ayakta mısın?", "Kapıdan seslen."),
        turn("Kemal", "Saat kaç oldu, haberin var mı?", "Kızına dön."),
        turn("Dilek", "Son otobüs de gelmeyince yürüdüm.", "Yanına gel."),
        turn("Kemal", "Ben de başına bir şey geldi sandım.", "Yüzüne bak.", pause_ms=395,
             action_frame="present", silent_beat={"actor": "Kemal", "kind": "release"}),
        turn("Dilek", "Sen beni burada mı bekledin?", "Bir an düşün."),
        turn("Kemal", "Çorbanı ısıtayım mı?", "Konuyu değiştir."),
    ]
    return {"title": "Mutfak Lambası", "cast": cast,
            "scenes": [{"id": "ev", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _broken_pen():
    cast = {
        "A": {"name": "Ece", "voice_type": "female", "delivery": "Berrak ve sıcak konuş.",
              "speech": {"pace": "akıcı"}},
        "B": {"name": "Murat", "voice_type": "male", "delivery": "Tok ve duru konuş.",
              "speech": {"pace": "ölçülü", "anger": "keskin"}},
    }
    lines = [
        turn("Ece", "Babanın dolma kalemini buldum.", "Kalemi uzat."),
        turn("Murat", "Ucuna ne olmuş bunun?", "Kaleme bak."),
        turn("Ece", "Cebimden düştü. Yaptıracaktım.", "Ona dön."),
        turn("Murat", "Sen her şeyi mahvediyorsun! Bunu söylememeliydim.", "Ona bak.",
             action_frame="present", face_reaction=dict(listener="Ece", expression="downcast",
                                                       opening="harsh", after_word="mahvediyorsun")),
        turn("Ece", "Üç gündür nasıl söyleyeceğimi düşünüyorum.", "Gözlerini kaldır."),
        turn("Murat", "Ver, bir de ben bakayım.", "Elini uzat."),
    ]
    return {"title": "Kırık Kalem", "cast": cast,
            "scenes": [{"id": "oda", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _shop_for_sale():
    cast = {
        "A": {"name": "Ece", "voice_type": "female", "delivery": "Berrak ve sıcak konuş.",
              "speech": {"pace": "akıcı"}},
        "B": {"name": "Murat", "voice_type": "male", "delivery": "Tok ve yumuşak konuş.",
              "speech": {"pace": "ölçülü"}},
    }
    lines = [
        turn("Ece", "Dükkânı satışa mı çıkardın?", "İlanı göster."),
        turn("Murat", "Başka çaremiz mi var?", "Karşılık ver."),
        turn("Ece", "Bana da sorabilirdin.", "Ona dön."),
        turn("Murat", "Ama ben…", "Aynı anda söze gir, sözü ona bırak.", pause_ms=130),
        turn("Ece", "Babam o tezgâhı kendi elleriyle yaptı!", "Sözü devral.", pause_ms=250),
        turn("Murat", "Biliyorum. Ben de o tezgâhta büyüdüm.", "Dinleyip cevap ver.", pause_ms=800),
    ]
    return {"title": "Satılık Dükkân", "cast": cast,
            "scenes": [{"id": "dukkan", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _last_ticket():
    cast = {
        "A": {"name": "Duru", "voice_type": "female", "delivery": "Berrak ve sıcak konuş.",
              "speech": {"pace": "akıcı"}},
        "B": {"name": "Selim", "voice_type": "male", "delivery": "Tok ve yumuşak konuş.",
              "speech": {"pace": "ölçülü"}},
    }
    lines = [
        turn("Duru", "O bileti niye sakladın?", "Bilete bak."),
        turn("Selim", "Arkasını çevirdin mi?", "Gözlerine bak."),
        turn("Duru", "Bir adres yazıyor.", "Kâğıda bak."),
        turn("Selim", "Bak, o adresin hemen altında—", "Ona dön.", pause_ms=-100),
        turn("Duru", "Bir dakika!", "Sözünü kes.", pause_ms=180),
        turn("Selim", "Babamın imzası var.", "Kaldığın yerden devam et.", pause_ms=800),
    ]
    return {"title": "Son Bilet", "cast": cast,
            "scenes": [{"id": "bilet", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _second_cup():
    cast = {
        "A": {"name": "İpek", "voice_type": "female", "delivery": "Berrak ve sıcak konuş.",
              "speech": {"pace": "akıcı"}},
        "B": {"name": "Bora", "voice_type": "male", "delivery": "Tok ve yumuşak konuş.",
              "speech": {"pace": "ölçülü"}},
    }
    lines = [
        turn("İpek", "İki kahve söyledim.", "Masaya bak."),
        turn("Bora", "Biri benim için mi?", "Fincana bak."),
        turn("İpek", "Karşımda başka kim var?", "Ona dön."),
        turn("Bora", "Sonunda beni hatırladın. Öyle demek istemedim.", "Ona bak.", action_frame="present",
             face_reaction={"listener": "İpek", "opening": "teasing",
                            "expression": "downcast", "after_word": "hatırladın"}),
        turn("İpek", "Üç aydır her cuma bu masada seni bekliyorum.", "Gözlerine bak."),
        turn("Bora", "Bunu bilmiyordum. Gelecek cuma kahveler benden.", "Ona bak.", pause_ms=800,
             face_reaction={"listener": "İpek", "opening": "guarded",
                            "expression": "smile", "after_word": "bilmiyordum"}),
    ]
    return {"title": "İkinci Fincan", "cast": cast,
            "scenes": [{"id": "masa", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _before_curtain():
    cast = {
        "A": {"name": "Deniz", "voice_type": "female", "delivery": "Berrak ve sıcak konuş.",
              "speech": {"surprise": "kolay irkilir", "pace": "akıcı"}},
        "B": {"name": "Mert", "voice_type": "male", "delivery": "Tok ve yumuşak konuş.",
              "speech": {"pace": "ölçülü"}},
    }
    lines = [
        turn("Mert", "İstersen bu akşam ilk şarkıyı ben söyleyeyim.", "Ona dön."),
        turn("Deniz", "Yok, bu kez ben başlayacağım.", "Duyduğunu tart."),
        turn("Mert", "Dizlerin de sana eşlik edecek mi?", "Dizlerine bak."),
        turn("Deniz", "Ederse, en azından ritmi kaçırmam.", "Ona dön.", smile_hint="held"),
        turn("Mert", "Annen de geldi. İlk sırada oturuyor.", "Ona dön."),
        turn("Deniz", "Annem mi? O kadar yolu nasıl geldi?", "Duyduğuna şaşır.", pause_ms=800),
    ]
    return {"title": "Perde Açılmadan", "cast": cast,
            "scenes": [{"id": "kulis", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _concert_queue():
    cast = {
        "A": {"name": "Selin", "voice_type": "female", "delivery": "Berrak ve doğal söyle.",
              "speech": {"pace": "atik", "breath": "bağlı", "emphasis": "net"}},
        "B": {"name": "Cem", "voice_type": "male", "delivery": "Sıcak ve tok konuş.",
              "speech": {"pace": "ölçülü", "breath": "rahat", "emphasis": "yumuşak"}},
    }
    lines = [
        turn("Selin", "Gün ağarmadan gişenin önüne gittim, ama kuyruk sokağın başına kadar uzanıyordu.", "Ona anlat."),
        turn("Cem", "Bütün sabah burada telefonun başında bekledim, fakat seni aramaya elim varmadı.", "Dürüst ol."),
        turn("Selin", "Peki neden bana haber vermedin?", "Sebebini sor."),
        turn("Cem", "O konsere yalnız gidersin sandım.", "Ona bak."),
        turn("Selin", "Cem, ben iki bilet aldım.", "Biletleri göster.", focus_word="iki"),
        turn("Cem", "Ben de iki bilet aldım.", "Gülümseyerek itiraf et.", pause_ms=800),
    ]
    return {"title": "Konser Kuyruğu", "cast": cast,
            "scenes": [{"id": "oda", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _two_piers():
    lines = [
        turn("Elif", "Demek o akşam iskeledeydin.", "Yüzüne bak."),
        turn("Kerem", "Biletin hâlâ bende.", "Sözcükleri tart."),
        turn("Elif", "Beni sahiden orada bekledin mi?", "Kaygıyla sor.", pause_ms=320),
        turn("Anlatıcı", "Kerem, Elif'in yüzüne baktı.", "Kısaca anlat.", perspective="narration", pause_ms=320),
        turn("Kerem", "Son vapur kalkana kadar.", "Yalın söyle."),
        turn("Elif", "Ben de öbür iskeledeydim.", "Gerçeği ilk kez anla.", pause_ms=780),
    ]
    return {"title": "İki İskele", "cast": _train_cast(),
            "scenes": [{"id": "salon", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


def _height_marks():
    lines = [
        turn("Elif", "Şu çizgiye bak. Ben bu kadar küçük müydüm?", "Gülümseyerek sor."),
        turn("Kerem", "Her sabah kapıya dayanırdın. Boyum abime yetişti mi diye.", "Hafifçe takıl."),
        turn("Elif", "Bir dakika, en üstteki çizgiyi kim çizmiş?", "Merakla sor.", pause_ms=560),
        turn("Kerem", "Annemin yazısı bu. Bak, yanına tarih de atmış.", "Şakanın bittiğini duyur. Tarihi göster."),
        turn("Elif", "Kerem, bu tarih geçen ayın on ikisi. Ev on yıldır kilitli.", "Gerçeği söylemekten çekin."),
        turn("Kerem", "Biliyorum. Peki annem burada kimin boyunu ölçüyordu?", "Ciddi bir cevap ara.", pause_ms=800),
    ]
    return {"title": "Kapıdaki Çizgi", "cast": _train_cast(),
            "scenes": [{"id": "oda", "ambience": "room", "space": "wood_room",
                        "soundscape": "normal", "music_mode": "none", "lines": lines}]}


SCENES = {"kapidaki": _at_the_door, "bos-sandalye": _empty_chair, "anahtar": _key,
          "perde-acilmadan": _before_curtain,
          "ikinci-fincan": _second_cup,
          "son-bilet": _last_ticket,
          "satilik-dukkan": _shop_for_sale,
          "kirik-kalem": _broken_pen,
          "mutfak-lambasi": _kitchen_light,
          "iki-iskele": _two_piers,
          "kapidaki-cizgi": _height_marks,
          "konser-kuyrugu": _concert_queue,
          "son-sira": _last_row,
          "toren": _ceremony,
          "imza": _signature,
          "dukkan": _workshop,
          "son-tren": _platform_bench,
          "kabul-mektubu": _acceptance_letter,
          "tezgah": _workbench,
          "hesap": _account_book,
          "limon": _lemon,
          "iki-kisilik": _two_seats,
          "ilan": _announcement,
          "portre": _portrait,
          "atki": _scarf,
          "makbuz": _receipt,
          "kopru": _bridge,
          "mavi-zarf": _blue_envelope,
          "yedek-anahtar": _spare_key,
          "son-basamak": _last_step,
          "besinci-kat": _fifth_floor,
          "kirmizi-ucurtma": _red_kite,
          "koridorun-ucunda": _corridor,
          "gece-misafiri": _night_guest,
          "kiyi-feneri": lambda: _ensemble_scene("Kıyı Feneri"),
          "son-masa": lambda: _ensemble_scene("Son Masa"),
          "son-dilim": lambda: _ensemble_scene("Son Dilim"),
          "tanidik-ses": _familiar_voice, "kapidaki-golge": lambda: _familiar_voice(danger=True),
          "iki-bilet": _two_tickets,
          "dugme": _button,
          "zarf": _envelope,
          "papyon": _bow_tie,
          "iki-cay": _two_teas,
          "fener": _beacon,
          "ilk-bilet": _first_ticket,
          "son-otobus": _last_bus,
          "ust-rafta": _sugar,
          "ayin-kaci": _birthday,
          "iki-bardak": _two_glasses,
          "mektup": _letter, "cay": _tea, "ilk-tren": _first_train, "peron": _platform,
          "yillar-sonra": _years_later, "bir-cumle": _apology, "bu-kez-ben": _waiting}


def prepare(scene="kapidaki"):
    script = pilot_gemini._prepare_performances(SCENES[scene]())
    if scene == "konser-kuyrugu":
        script["rhythm_style"] = pilot.radio_habits.RHYTHM_STYLE
    script.update(take_policy=pilot.TAKE_POLICY, response_style="responsive-v2", diction_style="tr-v1",
                  reply_detail_style=pilot.radio_reply_detail.STYLE,
                  ensemble_style=pilot.radio_ensemble.STYLE,
                  articulation_style=pilot.radio_articulation.STYLE,
                  breath_style=pilot.radio_breath_plan.DYNAMIC,
                  memory_style=pilot.radio_memory.STYLE,
                  scene_emotion_style=pilot.radio_memory.SCENE_STYLE,
                  emotion_style=pilot.radio_emotion.STYLE, turn_style=pilot.radio_exchange.STYLE,
                  completion_style=pilot.radio_completion.FAMILIAR,
                  floor_style=pilot.radio_interplay.FLOOR_STYLE,
                  shared_start_style=pilot.radio_interplay.SHARED_START_STYLE,
                  interplay_style=pilot.radio_interplay.STYLE, impulse_style=pilot.radio_impulse.STYLE,
                  outburst_style=pilot.radio_outburst.STYLE,
                  conversation_style=pilot.radio_interplay.CONVERSATION_STYLE,
                  interruption_style=pilot.radio_interplay.INTERRUPTION_STYLE,
                  spontaneous_style=pilot.radio_interplay.SPONTANEOUS_STYLE,
                  anticipation_style=pilot.radio_interplay.ANTICIPATION_STYLE,
                  overlap_style=pilot.radio_interplay.OVERLAP_STYLE,
                  tension_style=pilot.radio_tension.STYLE, voice_style=pilot.radio_delivery.STYLE,
                  influence_style=pilot.radio_influence.STYLE,
                  identity_style=pilot.radio_delivery.IDENTITY_STYLE,
                  speech_style=pilot.radio_habits.STYLE, address_style=pilot.radio_address.STYLE,
                  address_priority=pilot.radio_address.PRIORITY,
                  relationship_style=pilot.radio_habits.RELATION_STYLE,
                  trust_style=pilot.radio_address.TRUST_STYLE, knowledge_style=pilot.radio_knowledge.STYLE,
                  rebuild_style=pilot.radio_address.REBUILD_STYLE,
                  privacy_style=pilot.radio_privacy.STYLE,
                  conceal_style=pilot.radio_knowledge.CONCEAL_STYLE,
                  deception_style=pilot.radio_subtext.DECEPTION_STYLE,
                  rapport_style=pilot.radio_address.RAPPORT_STYLE,
                  subtext_style=pilot.radio_subtext.STYLE, hesitation_style=pilot.radio_subtext.HESITATION_STYLE,
                  mask_style=pilot.radio_subtext.MASK_STYLE,
                  restraint_style=pilot.radio_subtext.RESTRAINT_STYLE,
                  mixed_style=pilot.radio_subtext.MIXED_STYLE,
                  perception_style=pilot.radio_perception.STYLE, genre_style=pilot.radio_genre.STYLE,
                  hidden_doubt_style=pilot.radio_perception.DOUBT_STYLE,
                  challenge_style=pilot.radio_perception.CHALLENGE_STYLE,
                  guard_style=pilot.radio_perception.GUARD_STYLE,
                  exposure_style=pilot.radio_perception.EXPOSURE_STYLE,
                  unsaid_style=pilot.radio_perception.UNSAID_STYLE,
                  physical_style=pilot.radio_physical.STYLE, distance_style=pilot.radio_distance.STYLE,
                  effort_style=pilot.radio_physical.EFFORT_STYLE,
                  movement_voice_style=pilot.radio_physical.MOVEMENT_VOICE_STYLE,
                  posture_style=pilot.radio_physical.POSTURE_STYLE,
                  recovery_style=pilot.radio_physical.RECOVERY_STYLE,
                  effort_emotion_style=pilot.radio_physical.EMOTION_STYLE,
                  tears_style=pilot.radio_physical.TEARS_STYLE,
                  facing_style=pilot.radio_distance.FACING_STYLE,
                  movement_style=pilot.radio_distance.MOVEMENT_STYLE,
                  spatial_style=pilot.radio_distance.SPATIAL_STYLE,
                  blocking_style=pilot.radio_distance.BLOCKING_STYLE,
                  walking_style=pilot.radio_distance.WALKING_STYLE,
                  gesture_style=pilot.radio_physical.GESTURE_STYLE,
                  interaction_style=pilot.radio_physical.INTERACTION_STYLE,
                  prop_space_style=pilot.radio_physical.PROP_STYLE,
                  prop_steps_style=pilot.radio_prop_steps.STYLE,
                  contact_reply_style=pilot.radio_contact_reply.STYLE,
                  role_motif_style=pilot.radio_genre.MOTIF_STYLE,
                  story_music_style=pilot.radio_genre.STORY_STYLE,
                  transition_style=pilot.radio_genre.TRANSITION_STYLE,
                  gesture_sync_style=pilot.radio_physical.SYNC_STYLE,
                  window_style=pilot.radio_soundscape.WINDOW_STYLE,
                  environment_style=pilot.radio_soundscape.ENVIRONMENT_STYLE,
                  room_style=pilot.radio_distance.ROOM_STYLE,
                  location_style=pilot.radio_soundscape.LOCATION_STYLE,
                  room_tracking_style=pilot.radio_distance.TRACKING_STYLE,
                  declick_style=pilot.radio_declick.STYLE,
                  deesser_style=pilot.radio_deesser.STYLE,
                  deplosive_style=pilot.radio_deplosive.STYLE,
                  listening_style=pilot.radio_listener.STYLE,
                  news_reaction_style=pilot.radio_listener.NEWS_STYLE,
                  intake_style=pilot.radio_listener.INTAKE_STYLE,
                  listener_style=pilot.radio_listener.LISTENER_STYLE,
                  personal_style=pilot.radio_listener.PERSONAL_STYLE,
                  hurt_style=pilot.radio_hurt.STYLE,
                  checked_anger_style=pilot.radio_hurt.CHECK_STYLE,
                  remorse_style=pilot.radio_hurt.REMORSE_STYLE,
                  affection_style=pilot.radio_affection.STYLE,
                  reunion_style=pilot.radio_affection.REUNION_STYLE,
                  reaction_bed_style=pilot.radio_listener.REACTION_STYLE,
                  return_style=pilot.radio_rejoin.STYLE,
                  resume_style=pilot.radio_rejoin.RESUME_STYLE,
                  pace_style=pilot.radio_pacing.STYLE,
                  disclosure_style=pilot.radio_disclosure.STYLE,
                  admission_pause_style=pilot.radio_disclosure.PAUSE_STYLE,
                  reception_style=pilot.radio_disclosure.RECEPTION_STYLE,
                  confessor_style=pilot.radio_confessor.STYLE,
                  focus_style=pilot.radio_focus.STYLE,
                  arc_style=pilot.radio_line_arc.STYLE,
                  face_style=pilot.radio_face.STYLE,
                  face_turn_style=pilot.radio_face.TURN_STYLE,
                  gaze_style=pilot.radio_face.GAZE_STYLE,
                  sentence_style=pilot.radio_sentence.STYLE,
                  smile_style=pilot.radio_smile.STYLE,
                  smile_exchange_style=pilot.radio_smile.EXCHANGE_STYLE,
                  rethink_style=pilot.radio_rethink.STYLE,
                  redirect_style=pilot.radio_rethink.REDIRECT_STYLE,
                  restart_style=pilot.radio_rethink.RESTART_STYLE,
                  farewell_style=pilot.radio_rethink.FAREWELL_STYLE,
                  apology_style=pilot.radio_rethink.APOLOGY_STYLE,
                  apology_reply_style=pilot.radio_rethink.REPLY_STYLE,
                  subtext_pair_style=pilot.radio_subtext_pairs.STYLE,
                  tone_repair_style=pilot.radio_misread.STYLE,
                  lingering_style=pilot.radio_lingering.STYLE,
                  smalltalk_style=pilot.radio_smalltalk.STYLE,
                  preparation_style=pilot.radio_preparation.STYLE,
                  silent_style=pilot.radio_silent.STYLE,
                  attunement_style=pilot.radio_attunement.DYNAMIC, reply_style=pilot.radio_reaction.REPLY_STYLE,
                  dialogue_timing_style=pilot.radio_rethink.TIMING_STYLE,
                  recall_style=pilot.radio_rethink.RECALL_STYLE,
                  concession_style=pilot.radio_rethink.CONCESSION_STYLE,
                  soundscape_style=pilot.radio_soundscape.STYLE, reaction_style=pilot.radio_startle.STYLE,
                  attention_style=pilot.radio_startle.ATTENTION_STYLE,
                  refocus_style=pilot.radio_startle.REFOCUS_STYLE,
                  sound_return_style=pilot.radio_startle.RETURN_STYLE,
                  shared_sound_style=pilot.radio_startle.SHARED_STYLE,
                  reassure_style=pilot.radio_reassure.STYLE,
                  settle_style=pilot.radio_reassure.SETTLE_STYLE,
                  sound_memory_style=pilot.radio_startle.memory.STYLE,
                  scene_flow_style=pilot.radio_scene_flow.STYLE,
                  scene_voice_style=pilot.radio_scene_flow.SCENE_VOICE,
                  pickup_style=pilot.radio_pickup.STYLE,
                  prosody_style=pilot.radio_prosody.STYLE,
                  register_style=pilot.radio_scene_flow.REGISTER)
    pilot.radio_subtext.prepare(script, planner=pilot.radio_tension.plan)
    initial_trust = script.get("trust_start", [])
    pilot.radio_trust.prepare(script)
    pilot.radio_knowledge.prepare(script)
    pilot.radio_perception.prepare(script, planner=pilot.radio_tension.plan)
    pilot.radio_physical.prepare(script)
    pilot.radio_distance.prepare(script)
    pilot.radio_soundscape.prepare(script)
    pilot.radio_startle.prepare(script)
    pilot.radio_subtext.prepare_hesitations(script)
    pilot.radio_listener.prepare(script)
    pilot.radio_rejoin.prepare(script)
    pilot.radio_pacing.prepare(script)
    pilot.radio_listener.prepare_news(script)
    pilot.radio_hurt.prepare_for_recording(script)
    pilot.radio_affection.prepare(script)
    pilot.radio_listener.prepare_reactions(script)
    pilot.radio_listener.prepare_intakes(script)
    pilot.radio_rapport.prepare(script, initial_trust)
    pilot.radio_privacy.prepare(script)
    pilot.radio_preparation.prepare(script)
    pilot.radio_face.prepare(script)
    pilot.radio_silent.prepare(script)
    model = pilot_gemini.DEFAULT_TTS_MODEL
    script["recording"] = {"model": model, "voices": {"A": "Kore", "B": "Charon"}}
    if scene == "iki-iskele":
        script["recording"]["voices"]["N"] = pilot_gemini.VOICES["N"]
    scenes = pilot.recording_scenes(script, model)
    pilot.radio_reaction.freeze_replies(script, scenes)
    pilot.radio_focus.freeze(script, scenes)
    pilot.radio_line_arc.freeze(script, scenes)
    pilot.radio_face.freeze(script, scenes)
    pilot.radio_rejoin.freeze(script, scenes)
    pilot.radio_sentence.freeze(script, scenes)
    pilot.radio_smile.freeze(script, scenes)
    pilot.radio_breath_plan.freeze(script, scenes)
    pilot.radio_rethink.freeze(script, scenes)
    pilot.radio_hurt.freeze(script, scenes)
    pilot.radio_rapport.freeze(script, scenes)
    pilot.radio_trust.freeze(script, scenes)
    pilot.radio_privacy.freeze(script, scenes)
    pilot.radio_disclosure.freeze(script, scenes)
    pilot.radio_knowledge.freeze(script, scenes)
    pilot.radio_listener.freeze_intakes(script, scenes)
    pilot.radio_subtext.freeze_readings(script, scenes)
    pilot.radio_perception.freeze(script, scenes)
    pilot.radio_affection.freeze(script, scenes)
    pilot.radio_physical.freeze(script, scenes)
    pilot.radio_startle.freeze(script, scenes)
    pilot.radio_reassure.freeze(script, scenes)
    pilot.radio_outburst.freeze(script, scenes)
    pilot.radio_influence.freeze(script, scenes)
    pilot.radio_subtext_pairs.freeze(script, scenes)
    pilot.radio_misread.freeze(script, scenes)
    pilot.radio_lingering.freeze(script, scenes)
    pilot.radio_smalltalk.freeze(script, scenes)
    pilot.radio_preparation.freeze(script, scenes)
    pilot.radio_scene_flow.freeze(script, scenes)
    pilot.radio_pickup.freeze(script, scenes)
    pilot.radio_prosody.freeze(script, scenes)
    pilot.radio_reply_detail.freeze(script, scenes)
    pilot.radio_ensemble.freeze(script, scenes)
    return script, scenes


def location_preview(script, pcm):
    """Listen to the rejected *whole* performance in place, without granting studio approval."""
    import numpy as np
    import radio_shared_room

    if script.get("location_style") != pilot.radio_soundscape.LOCATION_STYLE or len(script["scenes"]) != 1:
        return
    scene = script["scenes"][0]
    lines = scene["lines"]
    if any(t.get(k, "none") != "none" for t in lines for k in ("before", "during", "after")):
        return
    dry = np.frombuffer(pcm, "<i2").astype(np.float32)/32768
    # With no transcript never force a change of actor at a guessed syllable.
    if len(dry) < radio_studio.SR:
        return
    lead = radio_studio.SR
    voice = np.pad(dry, (lead, lead))
    meta = dict(sample_rate=lead, takes=[dict(scene=1, start=lead, end=lead+len(dry),
                                               count=len(lines), bounds=[])])
    rows = radio_studio.timeline(script, meta, voice)
    if not all(row.get("_dialogue_pause") for row in rows[1:]):
        return
    pilot.radio_distance.stage(script, rows, voice, radio_studio.find_speech_valleys, ())
    radio_shared_room.position(rows, radio_studio.resolve_space)
    stereo = np.column_stack([voice, voice])
    radio_studio.direct(stereo, rows, {}, dry=True)
    radio_studio._mix_dry_scene_world(stereo, script, meta, rows, voice)
    return stereo


def _separate_takes(output, script, scenes, *, insert=False):
    """Keep the approved dialogue on either side of an optional narrator."""
    model = os.getenv("PILOT_TEXT_MODEL") or pilot_gemini.DEFAULT_TEXT_MODEL
    engine = script["recording"]
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        takes = scenes[0]["lines"]
        if insert:
            pilot._capture_pickup(work, 1, 1, *takes, engine["voices"], engine["model"], model, None)
        for i, take in enumerate(takes, 1):
            path = work / f"01-{i:02d}.pcm"
            if path.is_file():
                continue
            if take.get("turns"):
                pcm = pilot_gemini.speak_dialogue(take["turns"], engine["voices"], engine["model"])
            else:
                pcm = pilot_gemini.speak(take["text"], take["direction"],
                                         engine["voices"][take["speaker"]], engine["model"])
            pilot_qa.verify(pcm, take["text"], model, transcribe=False)
            try:
                marks = pilot_qa.verify(pcm, take["text"], model, transcribe=True, second_opinion=True)
            except RuntimeError:
                with wave.open(str(output / "kontrol-bekleyen-ses.wav"), "wb") as stream:
                    stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                    stream.writeframes(pcm)
                raise
            path.write_bytes(pcm)
            radio_wordmarks.store(path, pcm, take["text"], marks, pilot.save)
        radio_studio.write(output / "senaryo.json", script)
        pilot_mix.render(scenes, work, output)
    report = radio_studio.render_studio(output, level=-3)
    print(json.dumps(report["master"], ensure_ascii=False))


def rehearse(output, *, live=False, scene="kapidaki"):
    script, scenes = prepare(scene)
    if scene in ("kapidaki-cizgi", "iki-iskele"):
        takes = scenes[0]["lines"]
        insert = scene == "iki-iskele"
        expected = [3, 1, 2] if insert else [3, 3]
        if ([len(t.get("turns", [t])) for t in takes] != expected
                or (insert and not pilot.radio_pickup.pair(*takes))):
            raise ValueError("Provanın kayıt sırası değişti.")
        for i, take in enumerate(takes, 1):
            for turn in take.get("turns", [take]):
                print(i, turn["character"], turn["text"], turn["direction"], flush=True)
        if live:
            output.mkdir(parents=True, exist_ok=False)
            _separate_takes(output, script, scenes, insert=insert)
        return
    take, = scenes[0]["lines"]
    turns = take["turns"]
    if len(turns) != 6 or len(take["text"]) > 450:
        raise ValueError("Prova tek bir ortak kayda sığmadı.")
    for turn in turns:
        print(turn["character"], turn["text"], turn["direction"], flush=True)
    if not live:
        return
    output.mkdir(parents=True, exist_ok=False)
    engine = script["recording"]
    pcm = pilot_gemini.speak_dialogue(turns, engine["voices"], engine["model"])
    model = os.getenv("PILOT_TEXT_MODEL") or pilot_gemini.DEFAULT_TEXT_MODEL
    pilot_qa.verify(pcm, take["text"], model, transcribe=False)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        path = work / "01-01.pcm"
        path.write_bytes(pcm)
        try:
            marks = pilot_qa.verify(pcm, take["text"], model, transcribe=True, second_opinion=True)
        except RuntimeError:
            # Keep the exact take for listening without room effects. Never put a
            # rejected take at an approved stem path or go through studio delivery.
            with wave.open(str(output / "kontrol-bekleyen-ses.wav"), "wb") as stream:
                stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                stream.writeframes(pcm)
            target = output / "kontrol-bekleyen-prova.mp3"
            try:
                preview = location_preview(script, pcm)
                if preview is not None:
                    radio_studio.export(target, preview)
            except (ValueError, OSError, subprocess.CalledProcessError):
                print("Mekânlı önizleme hazırlanamadı. İlk miks korunuyor.", flush=True)
                preview = None
            if preview is None:
                pilot_mix.render(scenes, work, work).replace(target)
            rate = radio_speech_check.rehearsal_rate(pcm, take["text"])
            if rate is not None:
                print(f"Ortak prova · taslak metne göre yaklaşık {rate:.1f} hece/sn. "
                      "Döküm doğrulanmadığı için oyuncu bazında değerlendirme yapılmadı.", flush=True)
            raise
        radio_wordmarks.store(path, pcm, take["text"], marks, pilot.save)
        radio_studio.write(output / "senaryo.json", script)
        pilot_mix.render(scenes, work, output)
    report = radio_studio.render_studio(output, level=-3)
    print(json.dumps(report["master"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--scene", choices=SCENES, default="kapidaki")
    args = parser.parse_args()
    rehearse(Path("prova"), live=args.live, scene=args.scene)
