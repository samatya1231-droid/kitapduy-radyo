# Radyo tiyatrosunun ses kayıtları

Aşağıdaki tablodaki kayıtlar [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) ile yayımlanmış kaynaklardan hazırlandı. Tablodaki dosyalar tek kanallı ve 24 kHz örnekleme hızında. Kısa efektler WAV, ortamlar kayıpsız FLAC biçiminde. Üretim sırasında harici ses indirilmez.

### Ahşap zeminde yürüyüş

`foley/shoe_oak.wav` için OpenAI Sound ile KitapDuy'a özel bir ahşap parke yürüyüşü üretildi. Düşük frekanslı uğultu azaltıldı ve 24 kHz tek kanallı kayıttan beş ayrı adım kesildi. İlk dört örnek yürüyüşte dönüşümlü kullanılır. Beşinci örnekte topuğun ardından tabanın yere yerleşmesi duyulur. Bu örnek, oyuncu yürüyüşün ortasında durduğunda kullanılır.

### Kilit ve mektup sesleri

Bu bölümdeki altı kısa ses KitapDuy için OpenAI Sound ile üretildi. Kayıtlar tek kanala indirildi, 24 kHz’e dönüştürüldü, sessiz aralardan kesildi ve giriş çıkışları yumuşatıldı.

* `foley/key_insert.wav` anahtarın kilide sürtünmesiyle son metal temasını birleştirir. `foley/key_turn.wav` çevrilme anıdır. Miks sırasında `foley/lock.wav` içinden kısa bir mekanizma sesi eklenir. `foley/key_remove.wav` içinde metalin geri çekilmesine aşağıdaki kyles kaydından kısa bir anahtar hareketi eşlik eder.
* `foley/envelope_open.wav`, `foley/letter_draw.wav` ve `foley/letter_unfold.wav` sırasıyla zarfın kenarını açma, kâğıdı çekme ve katlarını açma hareketleridir. Yeniden katlama için kâğıt hışırtısının sonu sayfa sesiyle birleştirilir.

### Anahtar hareketleri

Anahtar sesleri iki CC0 saha kaydından kesildi. Kayıtlar tek kanala ve 24 kHz'e dönüştürüldü. Alt frekanslar süzüldü, düzeyler ayarlandı ve kesim kenarları yumuşatıldı. Kaynaklardaki başlangıç zamanları `foley/index.json` içinde milisaniye olarak bulunur.

* [kyles'ın anahtar kaydı](https://freesound.org/people/kyles/sounds/450357/) masaya bırakma ve alma için `foley/key_set.wav` ve `foley/keyring.wav` dosyalarında kullanıldı. Elde hareket için ikinci kesit de bu kayıttan. Senaryoda doğrudan belirtilen anahtar sesleri için `sfx/keys.wav` (24,182–24,890 sn) ve `sfx/keys_jingle.wav` (27,110–28,212 sn) hazırlandı.
* Aynı kayıttan alınan iki sert temas (5,991–6,559 ve 2,485–3,016 sn) `foley/key_firm.wav` dosyasında saklanır. Usulca bırakma için `foley/key_hand.wav` içindeki kısa el hareketi yüzey sesiyle birlikte kullanılır. Stüdyo farklı kayıtların seviyelerini dengeledikten sonra darbenin kuvvetini ve titreşimin sönme süresini ayarlar.
* [moxobna'nın anahtar kaydı](https://freesound.org/people/moxobna/sounds/32940/) eldeki ilk hareket ve cep seslerini sağlıyor. `foley/key_hand.wav` ve `foley/key_pocket.wav` dosyalarında ikişer kesit var. Cep seslerinde metalin öncesinde aynı kayıttan alınan hafif kumaş hışırtısı (4,50–5,09 ve 3,85–4,44 sn) başlıyor.

`platform.flac` bu proje için OpenAI Sound ile üretilmiş, anons ve müzik içermeyen 24 saniyelik stereo peron ortamıdır. Alt ve üst frekansları süzüldü ve 24 kHz’e dönüştürüldü. Açık peron sahnelerinde `station.flac` ile birlikte duyulur. Başlangıç ve bitiş miks sırasında bir saniyelik geçişle birleştirilir.

`sfx/train.flac` bu proje için OpenAI Sound ile üretilen yolcu treni geçişidir. Başlangıcı kısaltıldı, alt ve üst frekanslar süzüldü ve tek kanalda 24 kHz’e çevrildi. Konuşma arasında tren duyulduğunda geçiş yalnız bir kez çalar.

`intakes/quick.wav` ve `intakes/soft.wav` bu proje için OpenAI Sound ile üretilen sözsüz soluk efektleridir. İki kısa soluk kesildi, dip gürültüsü filtrelendi ve kayıtların başı ile sonu yumuşatıldı. Oyuncunun kendi nefesi duyulduğunda kullanılmazlar.

`intakes/release.wav` (530 ms, soluk verme) ve `intakes/sleeve.wav` (390 ms, giysi hışırtısı) bu proje için OpenAI Sound ile üretildi. Ayrı kayıtlardan seçilen hareketler tek kanala indirildi, 24 kHz'e örneklendi, alçak frekansları süzüldü ve uçları yumuşatıldı. Stüdyo bu sesleri yalnızca doğrulanmış boşlukta kullanır.

| Dosya | Kaynak ve kayıt sahibi | Düzenleme |
|---|---|---|
| `bell.wav` | [Various Sound Effects](https://opengameart.org/content/various-sound-effects) · laleksic · `bell.wav` | Perde düşürülüp tizler yumuşatıldı. |
| `paper.wav` | [Various Sound Effects](https://opengameart.org/content/various-sound-effects) · laleksic · `turn_page.wav` | Tek bir sayfa hareketi kesildi ve filtrelendi. |
| `footsteps.wav` | [Steps in wood floor](https://opengameart.org/content/steps-in-wood-floor) · mikeask | Üç adım seçildi, düşük frekanslı uğultu azaltıldı. |
| `knock.wav` | [100 CC0 SFX](https://opengameart.org/content/100-cc0-sfx) · rubberduck · `wooden_01.ogg` | Ahşap vuruşundan farklı şiddet ve aralıklarda üç vuruş hazırlandı. |
| `harbor.flac` | [Sea and river wave sounds](https://opengameart.org/content/sea-and-river-wave-sounds) · RandomMind · `VistulaShort_0.mp3` | Vistül Nehri'nde kaydedilmiş dalgalardan bir kıyı döngüsü yapıldı. |
| `rain.flac` | [Rain (loopable)](https://opengameart.org/content/rain-loopable) · Ylmir · `3.ogg` | Yağmurun alçak frekansları süzüldü ve uçları birleştirildi. |
| `room.flac` ve `station.flac` | [The Shop](https://opengameart.org/content/the-shop) · LEGIT Audio · ilk iki mağaza soğutucusu kaydı | İki farklı filtreyle hafif bir oda havası ve daha derin bir kapalı salon uğultusu oluşturuldu. |

Ortam döngüleri tek tek dengelendi. Aynı yerde kalındığında döngü kesilmez. Yalnız mekân değiştiğinde ortamlar iç içe geçer.

## Otomatik ortam ve hareket kayıtları

`environment/` altındaki WAV dosyaları, KitapDuy için Sound ile üretilen efektlerden seçildi. Konuşma ve müzik içermeyen kesitler filtrelendi, uçlarına kısa geçişler eklendi ve 24 kHz, 16 bit PCM olarak kaydedildi. Oda, sokak, şömine, şelale, fayton ve ahşap adımlar stereo kayıtlardır. Kâğıt, kumaş, gıcırdayan tahta ve yere basma sesleri sahnede konumlandırılabilmeleri için tek kanallıdır.

`chair_light.wav`, `chair_wood.wav` ve `chair_push.wav` aynı ahşap sandalyenin hafifçe çekilmesi, normal kayması ve sertçe itilmesi için üretilmiş üç ayrı tek kanallı kesittir. Stüdyo bunların seviyesini ve tınısını zemine göre ayarlar. Kıyafet için `sleeve.wav`, kapı için mevcut `foley/open.wav` ve `foley/shut.wav` kayıtları kullanılır.

Taş ve halı adımları ile eldeki anahtar sesi mevcut `foley/` kütüphanesindeki kayıtlardan gelir. Ayrı bir ses hizmeti bağlantısı gerekmez.

## Hareket sesleri ve müzik

`score/solo-notes.flac` dosyasında projede kullanılan [VS Chamber Orchestra Community Edition](https://github.com/sgossner/VSCO-2-CE) kütüphanesinden 15 tekil ses bulunur. Sam Gossner ve Simon Dalzell'in [CC0 1.0 lisanslı](https://github.com/sgossner/VSCO-2-CE/blob/master/LICENSE) örnekleri tek kanala indirildi. Giriş sessizlikleri kısaltıldı ve her notaya 24 kHz'de dört saniye ayrıldı. Dosya sırasıyla UR1 piyano (C3, G3, C4, G4, C5), yaylı susvib ve pizzT (her ikisi için G1, D2, A2, C3) ve LLVln keman (C4, G4) kayıtlarını içerir. `radio_story_music.py` bu tekil notalardan her kitap için özgün bir melodi oluşturur.

`foley/` arşivindeki 340 kısa kayıt 78 gruba ayrıldı. Aynı gruptaki farklı kayıtlar tek bir WAV içinde ardışık tutulur. `index.json` her kayıt için kaynak adını ve son örnekten sonraki konumu içerir. Kanallar birleştirildi, 24 kHz'e örneklendi, uçları temizlendi ve ses düzeyleri ayarlandı. Kalabalık kayıtlarında tek tek konuşmaları anlaşılmaz kılmak için bölümler üst üste bindirildi ve tizler azaltıldı. Kayıtlar CC0 1.0 ile sunulan paketlerden seçildi.

| Dizin anahtarı | Kaynak |
|---|---|
| `impact`, `rpg`, `cards` | Kenney · [Impact Sounds](https://kenney.nl/assets/impact-sounds), [RPG Audio](https://kenney.nl/assets/rpg-audio), [Casino Audio](https://kenney.nl/assets/casino-audio) |
| `rubberduck`, `laleksic`, `flip` | [100 CC0 SFX](https://opengameart.org/content/100-cc0-sfx), [Various Sound Effects](https://opengameart.org/content/various-sound-effects), Voltiment555 · [Book Flip Sounds](https://opengameart.org/content/book-flip-sounds) |
| `gbox`, `ezduzziteh` | GboxMikeFozzy · [Footsteps](https://opengameart.org/content/footsteps-0), ezduzziteh · [Horse Trotting](https://opengameart.org/content/horse-trotting) |
| `breviceps` | Breviceps · [Busy Room Ambience](https://freesound.org/people/Breviceps/sounds/457043/), [People talking](https://freesound.org/people/Breviceps/sounds/473586/) |

`actions/` içindeki sesler kısa, birlikte çalınacak parçalar halinde hazırlanmıştır. Aşağıdaki kaynakların lisansı CC0 1.0'dır.

* Kapı vuruşları ve kâğıt katmanları için rubberduck'ın [100 CC0 SFX](https://opengameart.org/content/100-cc0-sfx) paketindeki ahşap, darbe ve kâğıt sesleri farklı perdelerde üst üste getirildi.
* `volumes` kayıtlarında Kenney'nin kitap, deri, zemin teması ve kart sesleri, sayfa kayıtları ve GboxMikeFozzy'nin adım örnekleri kullanıldı. Taş sürümünde kapak sürtünmesi için süzülmüş gürültü ve kısa darbeler eklendi. Taş ve halı üzerindeki koşu sesleri de aynı arşivdeki ayak, kumaş ve darbe kayıtlarından hazırlandı.
* Mandal, kilit, para ve sayfa için laleksic'in [Various Sound Effects](https://opengameart.org/content/various-sound-effects) kayıtları kullanıldı. Gazete ve kitap seslerine Voltiment555'in [Book Flip Sounds](https://opengameart.org/content/book-flip-sounds) paketinden sayfa hışırtıları eklendi.
* Uzaklaşan adımlar için mikeask'in [Steps in wood floor](https://opengameart.org/content/steps-in-wood-floor) kaydı kesilip yeniden sıralandı. Kalem için süzülmüş gürültü ve kısa temas sesleri kullanıldı.

`period/` içindeki üç kısa kayıt yukarıdaki CC0 hareket arşivinden işlendi. Geçen at arabasında nal, ahşap, taş ve üretilmiş tekerlek uğultusu, bekleyen arabacılarda metal ve koşum hareketleri kullanıldı. Sarkaç için kısa mekanik vuruşlar ahşap tınısıyla birleştirildi.

`score/` içindeki kısa müzik parçaları bu yapım için bestelendi. Piyano, yaylı ve pizzicato çalgı örnekleri Sam Gossner ve Simon Dalzell'in [VS Chamber Orchestra Community Edition](https://github.com/sgossner/VSCO-2-CE) kütüphanesinden alındı. [Örneklerin lisansı](https://github.com/sgossner/VSCO-2-CE/blob/master/LICENSE) CC0 1.0. Çalgılar ayrı ayrı perdelendi, zamanlandı ve oda yansımasıyla birleştirildi.

`score/kitapduy-v2/` içindeki açılış (`intro.flac`), ara bölüm kapanışı (`continues.flac`) ve final (`final.flac`) aynı dört notalı KitapDuy motifini paylaşır. On türün her biri için dört ölçülük ayrı bir eşlik bestelendi. Eşliklerin sonundaki oda yansımaları başa taşındığı için uzun anonslarda müzik kesintisiz tekrarlanabilir.

Eski kayıtların yeniden miksi için ilk düzenleme `score/kitapduy-intro.flac` (3,75 sn) ve `score/kitapduy-outro.flac` (4,10 sn) dosyalarında saklanır. Her iki sürümde de yukarıdaki çalgı örnekleriyle birlikte `actions/page_turn.wav`, sentezlenmiş ince bir çan ve kısa oda yansımaları kullanıldı. Dosyalar 24 kHz stereo olup insan sesi içermez.
