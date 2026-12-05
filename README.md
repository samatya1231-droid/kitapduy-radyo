# KitapDuy Radyo

Kısa bir Türkçe öyküden iki oyunculu, gerektiğinde anlatıcı kullanan bir radyo oyunu üretir. Gemini öyküyü senaryoya uyarlar ve replikleri seslendirir. GitHub Actions sesleri kontrol eder, efektleri ekler ve miksi hazırlar. MP3 ve senaryo yedi gün boyunca aynı çalıştırmadan indirilebilir.

## İlk pilot

1. Actions anahtarlarını **Settings → Secrets and variables → Actions** bölümünde yönetebilirsin. `GEMINI_API_KEY` seslendirmede, tanımlıysa `GEMINI_API_KEY_2` senaryoda önceliklidir. Tek Gemini anahtarıyla iki görev de çalışır. Google bir anahtarın geçersiz olduğunu bildirirse pilot diğerini dener. `GROQ_API_KEY` isteğe bağlı Türkçe kelime kontrolünü sağlar.
2. **Actions → Radyo tiyatrosu → Run workflow** yolunu aç. **Pilot üret**, `son-vapur.txt`, **3** dakika ve **kelime** denetimi ilk dinleme için önerilen ayarlardır. **Kurulum testi** teknik denemedir ve API kotası kullanmaz.
3. Çalıştırma tamamlandığında sayfanın **Artifacts** bölümündeki **radyo-pilotu** arşivini indir. `pilot.mp3` son miks, `senaryo.json` ise replikler, efektler ve oyunculuk yönergeleridir.

Örnek öykü *Son Vapur* bu pilot için yazıldı. Kendi öykün için `stories/` altına uyarlama hakkı sende olan bir UTF-8 `.txt` dosyası koy ve başlatırken dosya adını seç. Pilot 16.000 karaktere kadar girdi, en fazla 48 replik ve yaklaşık 2, 3 veya 5 dakikalık süre hedefiyle çalışır. Gerçek süre oyunculuğa ve duraklamalara bağlıdır.

## Onaylı replikleri dinleme

**Kayıttan önizle** ile önceki üretimin numarasını gir. Öykü, süre, model ve denetim ayarları önceki üretimle eşleşmeli. Başlangıçtan itibaren art arda onaylı replikler yeni miksle birleştirilir. Önizleme ilk eksik replikte veya yaklaşık 90 saniyelik konuşmadan sonra replik sonunda biter. Ortam, efektler ve duraklamalar süreye eklenir. **Artifacts** içindeki `onizleme.mp3` dinleme kopyasıdır. Bu işlem Gemini veya Groq isteği göndermez.

Yeni senaryolarda oyuncuların temel söyleyişi ve her replikte karşısındakinden beklediği tepki tarif edilir. Anlatıcı gerektiğinde devreye girer. İskele ve kıyı sahnelerinde dalga sesli bir ortam da seçilebilir. Ses miksinde her oyuncu için ortak bir seviye düzeltmesi uygulanır, böylece fısıltı ve normal konuşma arasındaki fark korunur. Ortam sesi konuşma başladığında geri çekilir. Son miks iki geçişte ölçülerek yaklaşık −16 LUFS hedefiyle hazırlanır.

## Ses ve tekrar deneme

Yeni oyunlarda bir karakter diğerine hemen cevap veriyorsa iki replik tek Gemini kaydında, iki ayrı sesle oynanır. İki sözü birlikte yazıya dökerek metin sırasını kontrol ederiz. Anlatıcı girişi, belirgin bir susma ya da araya girecek bir efekt varsa replikler ayrı kaydedilir. Eski oyunu sürdürdüğünde kayıt düzeni korunur. Miks, kayıt uçlarındaki uzun sessizlikleri kısaltır ve sahne için planlanan duraklamaları ekler.

**Son Vapur oyunculuk provası** seçeneği Kemal ve Derya’nın iki cümlesini Gemini 3.8 Flash-Lite TTS ile birlikte kaydeder. Kelime kontrolünden sonra iskele ortamıyla bir MP3 üretir. Bu kısa deneme pilotun kayıtlarından bağımsızdır.

Normal pilot üretiminde ortak kayıt kelime kontrolünden geçmezse aynı iki replik ayrı ayrı seslendirilip doğrulanır. Onaylanan replik tekrar denemeler için saklanır. Oyunculuk provasında ise reddedilen kaydı yalnız dinleme incelemesi için ayrı bir MP3 olarak indirebilirsin.

İki oyuncunun ve anlatıcının sesleri oyun boyunca sabittir. Zil, kapı tıklaması, ayak sesi, kâğıt hışırtısı ve ortam sesleri çalıştırıcıda sentezlenir. Efektler gerçek replik sürelerine göre senaryodaki konuma yerleştirilir. Her denetim kaydın boş, bozuk veya aşırı kısa olup olmadığına bakar. **Kelime** seçeneğinde her repliğin sesi Türkçe döküm için Groq Whisper’a gönderilir ve döküm senaryoyla karşılaştırılır. Groq anahtarı yoksa veya Groq kotası dolmuşsa dökümü Gemini yapar. Sözcük uyuşmazlığında o replik bir kez yeniden üretilir. Döküm, kullanılan sağlayıcının kotasından harcar.

**Bağlantı testi** seçeneği teknik testleri çalıştırır, ardından Google ve Groq’tan ilgili modellerin bilgilerini ister. Anahtarları kontrol ederken öykü veya ses göndermez.

Kota veya geçici servis sorunu nedeniyle çalışma durursa GitHub’da aynı çalıştırmayı açıp **Re-run failed jobs** seç. Güncellenen kodla devam etmek için **Run workflow** ekranında eski çalıştırmanın numarasını gir ve aynı öykü, süre, model ve denetimi kullan. Numara çalıştırma adresinde `/runs/` sonrasında görünür. Önceki senaryo ile onaylı replikler GitHub önbelleğinden alınır. Numarayı boş bıraktığında yeni bir oyun başlar.

Google hesabının erişebildiği farklı, uyumlu modelleri seçmek için **Settings → Secrets and variables → Actions → Variables** altında `PILOT_TEXT_MODEL` ve `PILOT_TTS_MODEL` tanımlanabilir. Ses modeli replik başına oyunculuk yönergesini ve 24 kHz mono ses çıkışını desteklemelidir. Aynı Google projesine ait anahtarlarla KitapDuy ve radyo pilotu model kotalarını paylaşabilir.
