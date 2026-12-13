# KitapDuy Radyo

Groq kaynak metinden sahne planını ve Türkçe replikleri yazar. Gemini seçilen oyuncu sesleriyle replikleri seslendirir. GitHub Actions sesleri kontrol eder, efektleri ekler ve miksi hazırlar. MP3 ve senaryo yedi gün boyunca aynı çalıştırmadan indirilebilir.

## Stüdyo ve dinleme

Başarılı bir **Pilot üret** veya günlük bölüm kaydından sonra **Radyo stüdyosu** aynı çalıştırmada otomatik açılır. Önizlemeler bu adımı çalıştırmaz. İlk arşivde temel ses kaydı, senaryo ve grup zamanları saklanır. Stüdyo hata verse bile bu arşivden yeniden miks yapılabilir. Günlük sıra temel kayıt arşivlendiğinde ilerler.

1. **Artifacts** içinden `radyo-studyo` ile başlayan arşivi indir, bir klasöre çıkar ve `dinle.html` dosyasını aç. Dört dakikadan uzun kayıtlarda iki MP3’ü sayfanın yanında tut.
2. `radyo.mp3` müzik ve hareket efektleriyle kurgulanmış sürümdür. `pilot.mp3` temel ortam ve ilk efektleri içerir. `zamanlama.json` içindeki `start_ms` ve `end_ms` temel kayda, `radio_start_ms` ve `radio_end_ms` radyo sürümüne aittir. Birlikte kaydedilen repliklerin sınırları sessizliklere göre tahmin edilir ve dinleme sayfasında ≈ işaretiyle gösterilir.
3. **Actions → Radyo stüdyosu → Run workflow** üzerinden temel sesin üretildiği çalıştırmanın numarasını, temayı ve müzik seviyesini seç. Bu iş akışı yalnızca GitHub'daki mevcut kaydı kullanır. Groq ve Gemini anahtarları bu işe verilmez. Arşivin süresi dolduysa indirilen klasörde yerel miks yapabilirsin.

Stüdyo müzik için polisiye, dram, macera, gerilim ve tarih seçeneklerini sunar. `kapali` müziği kapatır, hareket seslerini korur. Oda, liman, istasyon, yağmur ve dört temel efekt mevcut saha kayıtlarından gelir. 19 ek hareket sesi, üçer deterministik varyasyonla kod içinde sentezlenir. Kâğıt, anahtar, çekmece ve saat gibi sesler sahnenin gerektirdiği repliklerin sonuna bağlanır. Otomatik seçim senaryodaki `after` alanını izler.

### Karakter seslerini karşılaştırma

`dinle.html` içindeki karakter düğmesi o oyuncunun bir sonraki repliğine, **Dinleme notu** ise kontrol önerilen bir sonraki noktaya gider. Temel kayıt ile radyo kurgusu arasında aynı cümlede geçiş yapabilirsin. `kontrol.json` dosyasındaki notlar miks öncesindeki konuşmayı değerlendirir. `zamanlama.json` içinde uygulanan perde ve frekans düzeltmeleri `correction` alanında yer alır.

- Yeni kayıtlarda sistem aynı karakterin aynı sesle ve aynı modelle alınan en az iki ölçülebilir, ayrık repliğinden bir profil çıkarır. Dinleyiciye anlatım, iç ses ve sahne konuşması ayrı tutulur. Yeterli örnek yoksa karşılaştırma ertelenir. Kelime kontrolüyle tamamlanan bölümlerde seri kadrosuna yalnız sayısal özet yazılır. Yerleşmiş profiller her bölümde yeniden öğrenilmez.
- **Kayıt sırasında** belirgin perde ve tını farkı birlikte görülürse sistem aynı oyuncularla bir ek deneme yapabilir. Ortak kayıtta aynı oyuncunun en az iki repliğinde aynı yönde sapma gerekir. Her kayıt için en fazla bir, bölümün üretim oturumu boyunca en fazla iki ek tını denemesi yapılır. Bunlar ek ses ve seçilen denetime göre döküm kotası kullanabilir. Söz denetimi tekrarları bu sınıra dahil değildir. Ek kayıt daha iyi değilse, kontrolden geçmezse veya kotaya takılırsa onaylı ilk ses korunur.
- **Stüdyo miksinde** yalnız kesin zaman sınırları olan repliklere karaktere göre küçük düzeltmeler uygulanır. Perde kaydırması en fazla 1,35 yarım sestir. Tek başına perde farkı tekrar kayda yol açmaz. Ses ölçümleri oyuncunun kimliğini kesin olarak doğrulayamaz. Ortak konuşmanın tahmini kesimleri kalıcı profil oluşturmaz. Sherlock'un ilk bölümünde dinlenerek doğrulanan geçişler temel dosyanın sağlama toplamına bağlanmıştır.
- Stüdyo giriş, ara geçiş ve kapanış arasındaki uzun boşluklara aynı temada hafif müzik yerleştirir. Konuşma ve ortam türü seviyeyi belirler. Müziksiz sürüm için **kapali** seçilebilir. Stüdyoda yeni seslendirme yapılmaz.

## Kitaba özel ayarlar

İsteğe bağlı olarak `stories/roman.txt` yanına `stories/roman.yapim.json` eklenebilir. Örneğin devamı daha sonra yüklenecek bir kitapta otomatik kapanış için şu ayarlar kullanılabilir.

```json
{"complete": false, "theme": "polisiye"}
```

Metin bittiğinde üretim durur. `complete` yalnızca son parçanın nasıl kapanacağını belirler. Açıkça seçilen **Final** veya **Devamı var** önceliklidir. Sherlock'un yüklü dosyası bir parçadır. İki dakikalık otomatik planda, anlatan kişi Watson ve seri alanı boşken günlük seri ve otomatik kapanışlı manuel pilot aynı onaylı uyarlamayı kullanır.

Kadroda farklı adlar `aliases`, kişilik, ritim ve telaffuz `profile` altında tutulur. Yazar daha önceki bölümün son sözlerini ve varsa süreklilik notunu görür. 15 ve 20 dakikalık uyarlamalarda ilk plan bütün kaynağı görür. Yeterince uzun kaynakta sahneler sıra ile kendilerine ayrılan dilimi alır. Planın ses isteği sayısı tahmindir. Hata ve doğrulama tekrarları bu sayıyı artırabilir.

Yerel denetim için Python 3.12, FFmpeg ve `python -m pip install numpy==2.3.5 praat-parselmouth==0.4.7` gerekir. `python -B -m unittest` çevrimdışı testleri çalıştırır. `python -B radio_studio.py --folder output --theme otomatik --gain 0` mevcut kayıtları yeniden miksler. Önce temel arşivi ayrı bir klasöre çıkar. Bu komut aynı klasördeki stüdyo çıktılarını günceller. Zaman bilgileri eklenmeden önceki Sherlock kaydı için yalnız doğrulanmış arşivde `--archive 49085083582` seçeneği desteklenir.

## Günlük radyo serisi

**Actions → Günlük radyo serisi → Run workflow** üzerinden ana dalı seç. **Başlat** ilk bölümü hemen dener. Sonraki çalıştırmalar Türkiye saatiyle her gün 11.17 için planlanır. GitHub işleri gecikebilir. Günlük akış tek kitap ve takvim günü başına tek bölüm denemesiyle çalışır. Her bölüm kelime denetiminden geçer.

1. Önce **Radyo tiyatrosu → Bölüm planını göster** ile hedef süreyi seçip bölüm sayısını kontrol et.
2. **Günlük radyo serisi → Başlat** seç. Aynı dosya, süre ve bölümleme ayarlarını kullan. İlk üretilecek bölümü yaz. Kitabın içinde anlatan karakter varsa **Hikâyeyi anlatan karakter** alanına kadrodaki adını gir. Örneğin Sherlock öyküsünde Watson yazabilirsin. Bu alan boşsa bakış açısını senarist seçer.
3. **Durumu göster** ses üretmeden son durumu verir. **Duraklat** sonraki denemeleri durdurur. **Sürdür** kayıtlı ayarlarla devam eder. Sonuç **kontrol gerekli** ise sorunu giderdikten sonra aynı gün **Sürdür** ile aynı bölümü yeniden deneyebilirsin. Bu deneme kota kullanabilir. Başarılı üretim veya kota beklemesi sonrası ertesi gün beklenir. **Kapat** mevcut seriyi sonlandırır. Yeni kitap başlatmadan önce etkin serinin bitmesini bekle veya kapat.
4. Tamamlanan bölümün **Artifacts** alanından MP3 ve senaryoyu yedi gün içinde indir. Günlük çalışma yalnızca bu iki dosya yüklenince sıradaki bölüm numarasına geçer. Finalden sonra yeni ses üretilmez.

Kota dolarsa aynı bölüm bir sonraki günlük çalıştırmada yeniden ele alınır. Oyun metni, onaylı kayıtlar ve döküm bekleyen sesler GitHub önbelleğinden geri alınır. Önbellek kalıcı arşiv değildir. Önceden kaydedilen ara veriler kaybolursa, dosya değişirse veya kalite denetimi aşılamazsa seri duraklar. İlk durumda kaybı kontrol edip gerekirse **Kapat** ve ilgili bölümden **Başlat** kullan. Kaynağı değiştirirsen bölüm sınırlarını yeniden kontrol et.

`radyo-gunluk.json` seçilen dosyayı, ayarları, bölüm numarasını ve sonucun durumunu saklar. Depo herkese açıksa bu bilgiler, eklediğin metin ve çalıştırma çıktıları da paylaşılır. Otomasyon mevcut Groq ve Gemini hesaplarını kullanır. Başka bir hizmete yayın yapmaz.

### Sherlock için hazır uyarlama

**Günlük radyo serisi** içinde `sherlocl1.bölüm.txt` dosyasının iki dakikalık otomatik bölüm planı, anlatıcı **Watson** ve boş seri adıyla eşleştiğinde dört hazır senaryo kullanılır. Kayıtlı seri durakladıysa **Sürdür** yeterlidir. Bu seçimde senaryo yazmak için istek gönderilmez. Ses ve kelime denetimi Gemini üzerinden yapılır. Diğer kitaplarda ve ayrı **Radyo tiyatrosu** akışında Groq senarist olarak kalır.

[Senaryolar](sherlocl1.bölüm.radio.json) sırasıyla *Teneke Kutu*, *Roy Kimi Tanıdı?*, *Üçüncü Kişi* ve *Prag Damgası*. İlk iki oyuncu Holmes ve Watson. Üçüncü bölümde Bennett de ayrı bir sesle katılır. Dördüncü bölüm, yüklenen parçanın sonunda biter. Öykünün çözümü bu dosyada bulunmuyor.

İlk kayıtta serinin senaryo sürümü sabitlenir. Metni veya hazır senaryoyu değiştirirsen sistem eski kayıtları yeni metinle birleştirmez. İlgili kitabın arşivini indirdikten sonra gerekirse yeni bir seri başlat.

## İlk pilot

1. **Settings → Secrets and variables → Actions** bölümünde `GROQ_API_KEY` senaryo yazımı ve kelime kontrolü, `GEMINI_API_KEY` (ve isteğe bağlı yedekler `GEMINI_API_KEY_2`, `GEMINI_API_KEY_3`, `GEMINI_API_KEY_4`) seslendirme ve döküm için kullanılır. İsteğe bağlı `OPENROUTER_API_KEY` tanımlıysa **Bağlantı testi** bu anahtarı da doğrular. Senaryo modeli varsayılan olarak `openai/gpt-oss-120b`. Groq yapılandırılmış çıktı destekleyen başka bir modele erişim veriyorsa `PILOT_SCRIPT_MODEL` değişkenine model adını yazabilirsin. Eski bir üretimi sürdürdüğünde kayıtlı plan ve bitmiş sahneler korunur. Kalan sahneleri Groq yazar.
2. **Actions → Radyo tiyatrosu → Run workflow** yolunu aç. **Pilot üret**, `son-vapur.txt`, **3** dakika ve **kelime** denetimi ilk dinleme için önerilen ayarlardır. **Kurulum testi** teknik denemedir ve API kotası kullanmaz.
3. Çalıştırma tamamlandığında sayfanın **Artifacts** bölümündeki **radyo-pilotu** arşivini indir. `pilot.mp3` son miks, `senaryo.json` ise replikler, efektler ve oyunculuk yönergeleridir.

Örnek öykü *Son Vapur* bu pilot için yazıldı. Kendi öykün için `stories/` altına uyarlama hakkı sende olan bir UTF-8 `.txt` dosyası koy ve başlatırken dosya adını yaz. 2, 3 ve 5 dakikalık oyunlarda seçilen kaynak bölüm en fazla 16.000 karakter olabilir.

## Kitabı otomatik bölümleme

1. Tek bir UTF-8 metin dosyasını `stories/` klasörüne koy. Herkese açık depolardaki kaynak metinler de herkese açıktır.
2. **Actions → Radyo tiyatrosu → Run workflow → Bölüm planını göster** seç. Dosya adını ve hedef süreyi gir. **Ayraçsız kitabı hedef süreye göre böl** açık kalsın. Özet ekranında bölüm sayısı, kaynak sözcük ve karakter sayıları ile otomatik kapanışlar görünür. Bu işlem Groq ve Gemini kullanmaz.
3. **Pilot üret** seçip aynı dosya ve süreyle istediğin bölüm numarasını gir. Her çalıştırma tek bölüm üretir. Sonraki bölümlerde dosyayı, süreyi ve bölümleme ayarını aynı tut. Bunlardan birini değiştirirsen sınırlar kayabilir. Kitabı tek oyun olarak uyarlamak için otomatik bölümlemeyi kapatabilirsin.
4. Yarım kalan bir kayda devam etmek için aynı bölüm bilgileriyle **Önceki üretim numarası** gir. Önbellekteki bölümleme ayarı kullanılır. Eski kayıtlarda yalnızca elle koyulan bölüm ayraçları geçerlidir.

Otomatik plan dakikada yaklaşık 170 kaynak sözcük varsayar. Uygun aralıkta önce bölüm başlığı veya sahne ayracı, ardından paragraf ve cümle sonu aranır. Gerçek süre, uyarlamaya ve oyuncuların konuşma hızına göre değişir. Sınırlar edebî açıdan uygun gelmezse elle ayırabilirsin. Yalnızca seçilen bölüm uyarlanır. Bölüm geçişleri için önceki bölümün sonundan en fazla 1.800, sonraki bölümün başından en fazla 1.200 karakter de senariste bağlam olarak verilir.

Senaryo hazır olunca günlükte planlanan ses kaydı sayısı görünür. Ortak kayıtta birden çok replik olabilir. Bu sayı gerçek günlük kotayı göstermez. Önceden onaylanan kayıtlar tekrar kullanılabilir, kalite kontrolünde reddedilenler ek istek gerektirebilir.

Yerel planı `python3 -B pilot.py --story roman.txt --minutes 3 --auto-split --plan-only` ile görebilirsin.

## Bölümleri elle belirleme ve seri üretimi

İki bölümün arasına ayrı bir satırda `=== BÖLÜM ===` koy. Dosyada ayraç varsa otomatik bölümleme bu sınırları değiştirmez. İlk bölüm dosyanın başında, son bölüm dosyanın sonunda biter.

```text
Birinci bölümün kaynak metni burada.
=== BÖLÜM ===
İkinci bölümün kaynak metni burada.
```

1. **Actions → Radyo tiyatrosu → Run workflow → Pilot üret** seç. Dosya adını, hedef süreyi (**15** veya **20**) ve bölüm numarasını gir. Her çalıştırma bir bölüm üretir. Uzun oyunlarda her kaynak bölüm en fazla 64.000 karakter olabilir.
2. **Otomatik** kapanışta, dosyada sırada bir bölüm varsa senaryo bir olayı sonuca bağlar ve sonraki gelişmenin sonucunu merak ettiren anda keser. Son bölümde öykünün finalini oynar. Her bölüm ayrı dosyadaysa bölüm numarasını **1** bırak ve ara bölümler için **Devamı var**, son bölüm için **Final** seç.
3. Aynı dosyadan sonraki bölümü üretirken bölüm numarasını artır ve **Önceki üretim numarası** alanını boş bırak. Bu alan yarım kalan çalışmayı sürdürmek veya önizlemek içindir. Sürdürürken aynı dosya, bölüm, süre, kapanış ve denetimi seç.

İlk seslendirmeden önce karakterlerin adları, sesleri, temel söyleyişleri, anlatıcının sesi ve ses modeli depodaki `kadrolar/` klasörüne kaydedilir. Sonraki bölümlerde bir karakter farklı sırada konuşsa veya birkaç bölüm sonra dönse de kendi sesiyle devam eder. Replikteki duygu ve vurgu sahneye göre değişebilir.

Yeni bir karaktere ses seçerken senaryodaki `voice_type` kullanılır. Metinden anlaşılıyorsa `male` veya `female` grubundan ayrı bir ses atanır. Yeni bir rol açıkça `unknown` ise karaktere uygun sesi kadroya eklemek gerekir. Eski, ses türü alanı olmayan senaryoların varsayılanları korunur. Kayıtlı sesle açık bir çelişki varsa ses isteği yapılmadan önce kadro kontrolü istenir. Sherlock uyarlamasında Holmes’u Orus, Watson’ı hem anlatımda hem diyaloglarda Charon oynar.

Tek kitap dosyası kullanırken **Seri adı** alanını boş bırakabilirsin. Bölümleri ayrı dosyalar halinde yüklersen hepsinde aynı seri adını gir. Örneğin ilk dosya `son-vapur.txt` ile başladıysan ikinci dosya `son-vapur-2.txt` için seri adı olarak `son-vapur` yaz. Yarım kalan kaydı sürdürürken de aynı seri adını kullan. Kadro GitHub'da saklandığı için yeni bölümü başlatırken eski çalıştırmanın numarasına ihtiyacın yok.

15 dakikalık bölüm beş, 20 dakikalık bölüm altı sahne olarak yazılır. Her sahnenin konuşulan sözcük sayısı seslendirmeden önce kontrol edilir. Gerçek dinleme süresi oyuncuların hızına, efektlere ve duraklamalara bağlıdır. Kota yüzünden kesilen uzun üretimde yazılmış sahneler ve onaylı ses kayıtları GitHub önbelleğinden geri alınabilir.

## Onaylı replikleri dinleme

**Kayıttan önizle** ile önceki üretimin numarasını gir. Öykü, süre, model ve denetim ayarları önceki üretimle eşleşmeli. Başlangıçtan itibaren art arda onaylı replikler yeni miksle birleştirilir. Önizleme ilk eksik replikte veya yaklaşık 90 saniyelik konuşmadan sonra replik sonunda biter. Ortam, efektler ve duraklamalar süreye eklenir. **Artifacts** içindeki `onizleme.mp3` dinleme kopyasıdır. Bu işlem Gemini veya Groq isteği göndermez.

Yeni bölümlerde karakterin temel söyleyişi sabit kalır. Oyuncu, son sözü kimin söylediğine ve yarım kalan bir düşünceye ya da bir soruya karşılık verip vermediğine göre kısa bir yönlendirme alır. Replik metni değişmez. Seslendirme için verilen yönergeler konuşma metninden ayrı tutulur.

Anlatım ve diyalog aynı temel ses işleme zincirinden geçer. Hafif ton farkı, konuşanın dinleyiciye mi yoksa sahnedeki kişiye mi seslendiğini hissettirir. Diyaloğa yapay yankı eklenmez. Ortam sesi konuşma başladığında geri çekilir. Son miks iki geçişte ölçülür ve yaklaşık −16 LUFS hedeflenir.

Hikâyeyi bir karakter anlatıyorsa o karakterin kayıtlı sesi korunur. Dinleyiciye anlatım ve iç ses daha yakından duyulur. Diyaloglar sahnenin akustiğinde kalır. Akıcı karşılıklı konuşmalarda en çok altı replik, toplam 450 karakter ve 400 milisaniyeye kadar ara ile ortak kaydedilebilir. Arada efekt, bakış açısı değişimi veya uzun bir sessizlik varsa ayrı kayıt yapılır. Eski onaylı kayıtlar kendi gruplama düzenini korur.

## Anlatım ve oyunculuk notları

Yeni kayıtlarda anlatıcı normal konuşma gücünü korur. Gerilimi duraklama, tempo ve sözcük vurgusuyla aktarır. Öykünün gerektirdiği bir fısıltı, sahnedeki karakterin konuşmasında kullanılabilir.

Hazır senaryoda isteğe bağlı `*.yorum.json` dosyası kullanabilirsin. Örnek olarak [Sherlock oyunculuk notlarına](sherlocl1.bölüm.yorum.json) bak. `adaptation` değeri kayıtlı uyarlamayla eşleşmelidir. `actors` bölümünde oyuncu adlarına temel söyleyişler, `episodes` bölümünde ise her bölüm için replik sırasına göre kısa yönergeler yer alır. Kayıt başladığında notlar sabitlenir. Senaryodaki sözcükler, karakter sesleri ve önceki kayıtlar korunur.

## Son bölümü tek başına yeniden kaydetme

Hazır senaryolu günlük seride önce **Duraklat**, ardından **Son bölümü yeniden kaydet** seç. Bu işlem son tamamlanan bölümün metnini ve kadrosunu koruyarak yeni sesler üretir. Bölüm numarası, asıl kayıt ve sıradaki bölüm değişmez. Yeni sürüm kendi çalıştırmasının **Artifacts** bölümüne kaydedilir.

Kota beklerken **Günlük radyo serisi → Ara kaydı dinle** seçeneğiyle baştan itibaren onaylanan repliklerin yaklaşık ilk 90 saniyesini dinleyebilirsin. Duraklatılmış seride varsa son tekrar kaydı kullanılır. Bu işlem yeni ses üretmez, sırayı değiştirmez ve ara kayıtların üzerine yazmaz. **Artifacts** altında `radyo-onizleme` ile başlayan dosyayı indir.

Kota dolarsa sonraki zamanlanmış deneme yalnızca bu kaydı sürdürür. Bu denemeyi de durdurmak için **Duraklat** seç. Kelime kontrolünde takılan bir kayda aynı işlemle devam edebilirsin. Yeni kayıt tamamlandığında seri duraklatılmış kalır. **Sürdür** sıradaki bölümü etkinleştirir.

## Ses ve tekrar deneme

Yeni serilerde varsayılan ses modeli Gemini 3.8 Flash TTS. Önceden başlayan seriler kendi kadro dosyalarındaki ses modelini kullanır. Kota hatasında aynı model, aynı ses, aynı oyunculuk notu ve aynı replik sıradaki anahtarla denenir. Dört anahtar desteklenir. Boş veya tekrarlı anahtarlar atlanır. Ses modeli otomatik değişmez. Günlük üretimin tamamlanması birden çok güne yayılabilir.

Kısa süreli sınırda tüm seçenekler bekliyorsa en erken uygun zamanda en fazla iki kez yeniden denenir. Günlük kotası biten anahtar ve model çifti o çalıştırmada tekrar denenmez. Tüm seçenekler kota nedeniyle tükenirse günlük seri onaylı kayıtları saklayıp ertesi gün devam eder. Önceki gün kota bekleyen seri **Sürdür** ile de başlatılabilir. Aynı Google projesinin anahtarları kota paylaşır.

Sonraki replikte öncelik çalışan anahtardadır. Actions günlüğündeki **Ses modeli** satırında modelin adı ve anahtarın sıra numarası görünür. Anahtarın kendisi kaydedilmez. Sabit model ve karakter sesi, ayrı kayıtlarda tını farklılıkları olasılığını azaltır. Eski kayıtlar yeniden seslendirilmez.

Groq döküm isteğini reddederse aynı ses Gemini ile doğrulanır. Gemini dökümünde önce ikinci anahtar, ardından birinci, üçüncü ve dördüncü anahtar kullanılır. Kota dolduğunda her anahtarda 3.8 Flash ve 3.5 Flash-Lite modelleri değerlendirilir. Döküm seçimi oyuncuların ses modelinden bağımsızdır. Döküm hizmetlerine ulaşılamazsa bekleyen ses saklanır. Sonraki çalıştırmada aynı kayıt yeniden denetlenir ve ancak kontrolden geçince mikse girer.

Yeni oyunlarda her karakterin adı, temel söyleyişi, seçilen ses ve ses modeli senaryoyla birlikte kaydedilir. Böylece oyuna başka bir gün devam ettiğinde aynı oyuncu ayarları kullanılır. İki karakterin art arda gelen kısa karşılıklı konuşmaları en fazla altı replik ve toplam 450 karakter olacak şekilde tek kayıtta oynanır. Anlatıcı, bir efekt veya belirgin bir susma gerektiğinde yeni kayıt başlar. Eski oyunlar önceki kayıt düzeniyle sürdürülebilir.

**Son Vapur oyunculuk provası** seçeneği serinin kayıtlı ses modeli ve oyuncularıyla Kemal, Derya ve tekrar Kemal’in konuştuğu kısa bir iskele sahnesi üretir. İlk ve son repliği dinleyerek Kemal’in ses rengini karşılaştırabilirsin. Tam oyun üretiminden bağımsız olarak çalışır.

Groq dökümü replikle uyuşmazsa aynı ses bir kez de Gemini ile kontrol edilir. Gemini yanıt veremezse ikinci kontrolü Groq Whisper Turbo yapar. Dökümlerden birinin metni doğrulaması gerekir. Yeni yapımlarda ortak kayıt ilk kelime kontrolünden geçmezse aynı oyuncular birlikte bir kez daha dener. İkinci ortak kayıt da reddedilirse oyuncular ayrı ayrı seslendirilir. Ayrı kayıtta her replik için en fazla iki deneme yapılır. İkinci denemede oyuncudan sözcükleri daha net söylemesi istenir. Onaylanan replikler saklanır. Oyunculuk provasında kelime kontrolünden onay alamayan kaydı dinleme incelemesi için ayrı bir MP3 olarak indirebilirsin.

[Ses kayıtları ve kaynakları](audio/README.md) depoda yer alır. Kâğıt hışırtısı, ahşap zeminde adımlar, zil ve kapı vuruşları gerçek kayıtlardan hazırlanmıştır. Aynı mekânda ortam sesi, sahneler arasında kesintisiz sürer. Ortam değişiminde 1,6 saniyeye kadar yumuşak geçiş uygulanır. Efektler repliklerin gerçek sürelerine göre konumlandırılır.

Her denetim kaydın boş, bozuk veya aşırı kısa olup olmadığına bakar. **Kelime** seçeneğinde ses dökümü senaryoyla karşılaştırılır. Hazır Sherlock uyarlaması bu işlem için Gemini kullanır. Diğer oyunlarda önce Groq Whisper denenir. Kelime farkı doğrulanırsa ilgili replik yeniden kaydedilir. Döküm isteği kullanılan hizmetin kotasından harcar.

**Bağlantı testi** seçeneği teknik testleri çalıştırır, ardından Google ve Groq’tan ilgili modellerin bilgilerini ister. Anahtarları kontrol ederken öykü veya ses göndermez.

Kota veya geçici servis sorunu nedeniyle çalışma durursa GitHub’da aynı çalıştırmayı açıp **Re-run failed jobs** seç. Güncellenen kodla devam etmek için **Run workflow** ekranında eski çalıştırmanın numarasını gir ve aynı öykü, süre, model ve denetimi kullan. Numara çalıştırma adresinde `/runs/` sonrasında görünür. Önceki senaryo ile onaylı replikler GitHub önbelleğinden alınır. Numarayı boş bıraktığında yeni bir oyun başlar.

Google hesabının erişebildiği farklı, uyumlu modelleri seçmek için **Settings → Secrets and variables → Actions → Variables** altında `PILOT_TEXT_MODEL` ve `PILOT_TTS_MODEL` tanımlanabilir. Ses modeli replik başına oyunculuk yönergesini ve 24 kHz mono ses çıkışını desteklemelidir. Aynı Google projesine ait anahtarlarla KitapDuy ve radyo pilotu model kotalarını paylaşabilir.
