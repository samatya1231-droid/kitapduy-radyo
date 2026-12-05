# KitapDuy Radyo

Kısa bir Türkçe öyküden iki oyunculu, gerektiğinde anlatıcı kullanan bir radyo oyunu üretir. GitHub Actions sahneleri sıraya koyar, replikleri doğrular ve efektlerle birleştirir. Senaryo, seslendirme ve isteğe bağlı ses dökümü için Google Gemini API’si kullanılır. Miks GitHub’ın Ubuntu çalıştırıcısında yapılır. MP3 ve senaryo yedi gün boyunca aynı çalıştırmadan indirilebilir.

## İlk pilot

1. Deponun **Settings → Secrets and variables → Actions → New repository secret** bölümünde `GEMINI_API_KEY` adında bir secret oluştur. Değer olarak ses üretimine erişimi olan bir Google Gemini API anahtarı kullan. Öykü ve oyunculuk yönergeleri bu anahtarın projesiyle Google’a iletilir.
2. **Actions → Radyo tiyatrosu → Run workflow** yolunu aç. **Pilot üret**, `son-vapur.txt`, **3** dakika ve **kelime** denetimi ilk dinleme için önerilen ayarlardır. **Kurulum testi** teknik denemedir ve API kotası kullanmaz.
3. Çalıştırma tamamlandığında sayfanın **Artifacts** bölümündeki **radyo-pilotu** arşivini indir. `pilot.mp3` son miks, `senaryo.json` ise replikler, efektler ve oyunculuk yönergeleridir.

Örnek öykü *Son Vapur* bu pilot için yazıldı. Kendi öykün için `stories/` altına uyarlama hakkı sende olan bir UTF-8 `.txt` dosyası koy ve başlatırken dosya adını seç. Pilot 16.000 karaktere kadar girdi, en fazla 48 replik ve yaklaşık 2, 3 veya 5 dakikalık süre hedefiyle çalışır. Gerçek süre oyunculuğa ve duraklamalara bağlıdır.

## Ses ve tekrar deneme

İki oyuncunun ve anlatıcının sesleri oyun boyunca sabittir. Zil, kapı tıklaması, ayak sesi, kâğıt hışırtısı ve ortam sesleri çalıştırıcıda sentezlenir. Efektler gerçek replik sürelerine göre senaryodaki konuma yerleştirilir. Her denetim kaydın boş, bozuk veya aşırı kısa olup olmadığına bakar. **Kelime** seçeneği ayrıca repliği yazıya döktürüp senaryoyla karşılaştırır. Kalite uyuşmazlığında o replik bir kez yeniden üretilir. Sözcük denetiminin ilave API maliyeti vardır.

Kota veya geçici servis sorunu nedeniyle çalışma durursa GitHub’da aynı çalıştırmayı açıp **Re-run failed jobs** seç. Saklanan ara kayıtlar hâlâ GitHub önbelleğindeyse onaylı repliklerden devam edilir. Yeni bir **Run workflow** yeni bir senaryo ve kayıt başlatır.

Google hesabının erişebildiği farklı, uyumlu modelleri seçmek için **Settings → Secrets and variables → Actions → Variables** altında `PILOT_TEXT_MODEL` ve `PILOT_TTS_MODEL` tanımlanabilir. Ses modeli replik başına oyunculuk yönergesini ve 24 kHz mono ses çıkışını desteklemelidir. Aynı Google projesine ait anahtarlarla KitapDuy ve radyo pilotu model kotalarını paylaşabilir.
