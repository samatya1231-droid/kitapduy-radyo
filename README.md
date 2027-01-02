# KitapDuy Radyo

## Açılış ve kapanış

**Pilot üret** ve günlük üretim, tamamlanan oyunun iki ucuna otomatik olarak **KitapDuy Radyo Tiyatrosu** anonsu ekler. Eser adının bütün bölümlerde aynı okunması için TXT'nin ilk satırına yalnız eserin adını yazın ve altına boş satır bırakın. Sistem kısa bir başlık bulamazsa senaryonun başlığını kullanır. Bölüm numarasını seçiminizden alır ve Türkçe okunuşuyla söyler.

İlk satırda `# Gümüş Yol` veya `Eser adı: Gümüş Yol` da kullanılabilir. Başlığı doğrudan `Yazar:` satırı izleyebilir. **Otomatik** kapanışta sistem dosyanın bölüm sırasını izler. Elinizde yalnız ilk bölüm varsa ve hikâye sürecekse **Devamı var** seçin veya eserin ayarlarına `"complete": false` ekleyin.

> KitapDuy Radyo Tiyatrosu sunar. Sherlock Holmes maceralarından… Boş Ev. Birinci bölüm.
>
> Boş Ev. Birinci bölüm sona erdi. Bir sonraki bölümde, yine KitapDuy Radyo Tiyatrosu’nda buluşmak üzere.

Finalde sunucu “KitapDuy Radyo Tiyatrosu’nu dinlediğiniz için teşekkürler.” diyerek vedalaşır. İki anonsu kadro dışından aynı ses okur. Sunucunun eseri tanıtırken okuyacağı kısa bir ifade varsa kitabın `.yapim.json` dosyasında `announcement_prelude` alanına ekleyebilirsiniz. Bu alan en çok 80 karakter alır ve yalnız o kitaba uygulanır.

KitapDuy'un dört notalı açılışı 5,10 saniye sürer. Sunucu 3,46. saniyede girerken piyano ve yaylılar kitabın müziğine bağlanır. Senaryo veya yapım ayarındaki türe göre on eşlikten biri seçilir. Aynı başlık ve tür için müzik her bölümde aynı yerden başlar. Uzun adlarda eşlik sunucuyla birlikte uzar. Son sözden sonra 5,62 saniyelik iki bitişten biri çalar. Ara bölümde melodi askıda kalır, finalde son akor çözülür.

`kapali` seçilince yalnız anons sesleri kalır. Jenerik müziği yerel ses dosyalarından gelir ve model kotası kullanmaz. Yeni sesli anonslar seslendirme kotasına dahildir. Anonslar hedef oyun süresine eklenir. Stüdyo, anonsları oyuncu analizi ve sahne efektlerinden ayrı işler. Anonslu yapımların yeniden miksinde arşivdeki `dry_voices.flac` dosyasını ve kayıt bilgilerini koruyun. Önceki sürümle kaydedilen oyunlar kendi jeneriklerini kullanır.

GitHub üretimlerinde `PILOT_ANNOUNCEMENTS=1` hazırdır. Yerel tam üretimde aynı ayar kullanılabilir. İlk geçişte iki ek ses isteği ve kelime denetimi açıksa iki ek döküm gerekir. Tekrarlar ek kota kullanabilir. Sistem önce oyuncuların kayıtlarını tamamlar. Kota kesintisinde aynı üretime devam edildiğinde onaylı anonsu tekrar okumaz. Yalnız döküm yarım kalmışsa mevcut sesle denetimi sürdürür. Plan, kısmi önizleme, oyuncu provası ve eski arşivin yeniden miksi yeni anons üretmez.

### Yalnız anonsları denemek

1. GitHub Actions'ta **KitapDuy · Anons provası** akışını açın. Eser adını, bölüm numarasını, müzik temasını ve gerekiyorsa sunuş ifadesini girin. Son bölümde **Son bölüm** kutusunu işaretleyin.
2. **ikisi**, **intro** (açılış) veya **outro** (kapanış) seçin. Yeni provada Gemini seçilen her anons için bir kayıt üretir. Senaryo ve oyuncular değişmez.
3. Denetimden geçen kayıtlar WAV ve jenerikli MP3 olarak bir gün saklanır. `-incele.wav` ile biten kayıtlar kelime denetimini geçmemiştir.
4. Aynı kaydı yeniden kontrol etmek veya farklı müzikle dinlemek için arşiv süresi dolmadan **çalışma numarası** alanına önceki provanın GitHub Actions numarasını girin. Eseri, sunuşu ve bölümü aynı bırakın. Bu işlem yeni ses üretmez. Onaylanmış kayıtların dökümünü de tekrarlamaz. Eksik dosya ya da farklı metin varsa işlem durur.

## Sevgi, özlem ve hayranlık

Yeni uyarlamalarda sistem, karakterin kime seslendiğine ve söylediği söze göre oyuncuya kısa bir not verir. Aynı karakterin dostuyla konuşmasıyla resmî hitap ettiği birine duyduğu hayranlık farklı yorumlanabilir. Sözler, karakterin sesi ve telaffuz notları korunur.

| Kaynakta geçen söz | Oyunculuk yönü |
| --- | --- |
| “Seni çok seviyorum.” | Dolgun ve sıcak bir sesle konuşur, son sözcüğü net bırakır. |
| “Seni çok özledim.” | Özlemini ilk sözde tutar, son vurguda biraz daha açık eder. |
| “Cesaretinize hayran kaldım.” | Takdirini ölçülü, belirgin bir vurguyla duyurur. |
| “Deniz! Bunca yıl sonra! Seni çok özledim.” | İlk sözcükteki kavuşma sevinci yerini rahat bir sıcaklığa bırakır. |

“Ben de seni” cevabı yalnızca aynı iki kişinin hemen önceki açık ifadesiyle anlam kazanır. Sistem karşılık uydurmaz. Aynı sahnede aynı kişiye yönelen aynı duygu için bir kez ek oyunculuk notu verir. Kalabalık sahnelerde muhatabın adı veya kayıtlı hitabı gerekir. Kırgınlık, gizlenen duygu, yönetmenin özel talimatı ve ses kimliği önceliklidir.

Açık örnekler yerel olarak tanınır. Dolaylı ifadelerde senaristin isteğe bağlı `affection_hint` alanı (`love`, `longing`, `admiration`, `reunion`), sözler ve oyunculuk notu birlikte değerlendirilir. “Her akşam senin ayak seslerini bekledim” gibi bir cümle bu yolla özlemle okunabilir. Tanınmayan ifadelerde mevcut oyunculuk yönergesi korunur.

Stüdyo doğrulanmış sözcük zamanları varsa ilk ve son sözcükte en fazla 0,52 dB ek vurgu uygulayabilir. Belirsiz zamanlamada, sesler örtüştüğünde veya oyuncunun kendi vurgusu zaten belirginse bu işlem atlanır. Bu replikler karakterin olağan sesine örnek alınmaz. Kavuşmada “özledim” sözü kayıp anları için kullanılan uzun duraklamayı tetiklemez.

**Yıllar sonra karşılaşma.** Yeni uyarlamalarda “Can, sen misin?” sorusunu izleyen “On yıl olmuş” cevabı gibi bir konuşma, oyuncuya ilk anda hafifçe şaşırıp tanıdıkça sesini açması için işaret verir. Süre yalnız kaynakta anlatılmışsa senarist tanıma repliğinde `affection_hint=reunion` ile `Yıllar sonra tanı.` notunu birlikte kullanabilir. Tek başına “Hoş geldin” bu etkiyi başlatmaz.

Sistem aynı iki kişinin en fazla sekiz repliğini birlikte değerlendirir. “Sesini özlemişim” diyen kişinin sesine sıcaklık gelir. “Bir kez olsun arayabilirdin” sözündeki kırgınlık son vurguda duyulur. “Seni özledim ama bana hiç yazmadın” gibi sözlerde sıcaklık cümlenin içinde geri çekilir. Daha belirsiz bir sitem için senarist ancak kaynak destekliyorsa `Eski kırgınlığını sezdir.` notunu verebilir. Karşı tarafın da özlediği veya ikisinin barıştığı varsayılmaz. Telefon, aktarılan konuşma, muhatap değişikliği veya yeni sahne bu takibi keser.

Ses kontrolünde **Karşılaşmayı dinle** ile tanıma anından son işaretli repliğe kadar olan geçişi dinleyebilirsin. Düğme aynı konuşmada birden fazla uygun replik varsa görünür. Kayıtlı bölümler kaldıkları yerden önceki oyunculuk planıyla devam eder.

Ortak kayıtta sözcük zamanları yoksa stüdyo, isimle hitaptan sonraki duraklamayı da hesaba katar. “Elif. On yıl olmuş.” sözlerini tek replikte tutabilmek için önce kayıttaki duraklamaların sayısını ve konuşma sürelerini metinle karşılaştırır. Bu eşleşmeden çıkan süreler tahmini kalır.

Örnekleri `ses-kontrol.html` içindeki **Sevgi, özlem ve hayranlık** bölümünde dinleyebilirsin. `dinle.html` kime seslenildiğini gösterir. `zamanlama.json` içindeki `affection` alanında oyunculuk türü ve ek vurgu durumu bulunur.

## Karakter konuşurken fikrini değiştirirse

Yeni uyarlamalarda senarist, kaynakta zaten bulunan bir fikir değişikliğini aynı oyuncunun tek repliğinde tutar. Oyuncu, sözü aradığı veya kararını değiştirdiği anı cümlenin içinde oynar. Böylece cevabın başında ayrıca beklemesi gerekmez.

| Replik | Oyunculuk yönü |
| --- | --- |
| “Salı… hayır, çarşamba.” | Yanlışını fark eder, kısa bir aradan sonra düzeltmeyi net söyler. |
| “Senin yüzünden! Bunu söylememeliydim.” | Söylediğine pişman olur, sesini kısmadan yumuşar. |
| “Sana bir şey… neyse, boş ver.” | Söylemek üzere olduğu şeyden vazgeçer, son sözleri anlaşılır kalır. |
| “Nasıl desem… Kırıcı oldu.” | Sözü bulunca doğal hızına döner. |
| “Kırık saat! Demek bu yüzden kaçtı.” | İki olayı bağladığı anda sesine hafif bir canlılık gelir. |
| “Sanırım… Evet, doğru yol bu.” | Emin oldukça sesi netleşir, sesini yükseltmez. |
| “Burada kalalım. Yok, en iyisi yola çıkalım.” | Önceki planı bırakır, yeni karara ağırlık verir. |

Sistem repliğe kelime eklemez. Tek başına üç nokta veya özür dilemek yeterli değildir. Anlatım, aktarılan söz, açık bir bekleme talimatı ve başka bir oyunculuk önceliği varsa yeni yönlendirme devreye girmez. Eski senaryolar kendi ayarlarını korur.

Karakterin temposuna göre hedef değişir. Tablonun son dört örneğinde stüdyo yalnızca sözcük zamanları ve iki ses kanalındaki sessizlik aynı yeri gösterirse mevcut arayı en fazla 90 ms uzatabilir. İlk üç durumda sınır 145 ms olur ve ortak kayıtlar için sözcük zamanları gerekir. İki taraftaki konuşma seviyeleri zaten belirgin biçimde farklıysa oyuncunun vurgusu korunur. Aksi halde aranın her iki yanındaki en fazla 480 ms boyunca seviye değişimi 0,65 dB ile sınırlıdır.

Yeni kayıtlarda karakter sözünden vazgeçip aynı replikte konuyu değiştirirken 900–1900 ms ara vermişse stüdyo, doğrulanmış iki sözcüğün arasında her iki kanalda da kesintisiz sessiz kalan kısmı arar. Nefesin üzerinden atlamaz. En fazla aranın dörtte birini ve en çok 280 ms çıkarır, en az 750 ms bırakır. Sözcük zamanları eksikse, oyuncuya özellikle beklemesi söylenmişse veya yeterli sessizlik yoksa ara korunur. Yapılan değişikliği `ses-kontrol.html` içinde önceki ve sonraki süreleriyle görebilirsin.

`ses-kontrol.html` içinde **Sözünü değiştirirken** başlığından örnek replikleri dinleyebilirsin. `dinle.html` oyunculuk türünü gösterir. `zamanlama.json` içindeki `rethink` alanı, oyuncuya verilen yönlendirmeyi ve ölçüm yapıldıysa kayıttaki, eklenen ve son ara sürelerini gösterir.

### Sözünü yarıda bırakıp konuyu değiştirme

“Sana söylemem gereken… Neyse, çayın soğuyor.” diyen oyuncu ilk düşünceye anlatmaya niyetli başlar. “Gereken” sözcüğünün son hecesini bitirir, kısa bir an durur ve aynı sesle gündelik konuya döner. İki düşünce tek replikte kalır. Senarist söylenmeyen ayrıntıyı repliğe veya oyunculuk notuna eklemez.

Yeni kitaplarda kaynak bu değişimi destekliyorsa senarist oyunculuk notuna “Söylemekten vazgeç, konuyu değiştir.” yazar. Bu not yoksa sistem yalnızca “Ben aslında…” gibi yarım kalmış belirli bir başlangıçtan sonra “Neyse,” ile yeni bir cümleye geçildiğinde bu yorumu seçer. “Neyse ki yetiştik” ya da “Neyse, boş ver” ayrı değerlendirilir. Üç nokta tek başına yeterli olmaz.

Oyuncunun temposuna göre hedef ara 330–395 ms arasında değişir. Stüdyo yalnızca sözcük zamanlarıyla iki kanaldaki sessizlik uyuştuğunda mevcut arayı en çok 90 ms uzatabilir. Nefes, belirsiz sözcük sınırı veya uzun bir durak varsa kayıt korunur. Sahnede bir sırrın açıklanması yarım kaldığında muhatap o sırrı öğrenmiş sayılmaz.

### Konuşurken karşısındakine hak verme

Yeni uyarlamalarda bir karakter “Buna katılmıyorum… ama sen haklısın” dediğinde itirazına kararlı başlar. Duyduğu sözü tartarken sertliği çözülür ve karşısındakine hak verdiği duyulur. “Yanılıyorsun! Belki de haklısın” derse sesinde hâlâ bir miktar kuşku kalır. İki düşünce de aynı oyuncunun tek repliğinde kalır.

Senarist kaynakta bu değişimi gördüğünde `direction` alanına “İtirazın konuşurken çözülsün.” yazabilir. Sistem önceki konuşmacıyı ve repliğin iki tarafını kontrol eder. “Haklısın sanma”, alay, alıntı ve açık bir söz kesme talimatı bu yorumu engeller. Başta duyulan geçici öfke cümlenin sonuna ve sonraki cevaba taşınmaz. Senaryonun özellikle sürmesini istediği duygu korunur.

Stüdyo sözcük zamanlarıyla doğruladığı bir sessizliği en fazla 90 ms uzatabilir. Zaman bilgisi eksikse oyuncunun kayıttaki ritmini korur. `ses-kontrol.html` sayfasında **Sözünü değiştirirken** bölümündeki **Önceki sözle birlikte dinle** düğmesi iki konuşmacıyı art arda çalar. Bu özellik için ek seslendirme isteği yapılmaz.

### Son anda vazgeçip başka bir şey söyleme

> **Murat** — Ben sana… Bu atkı sende kalsın.
>
> **Ece** — Seni dinliyorum.

Murat ilk düşüncesini yarıda bırakırken “sana” sözcüğünü tamamlar. “Bu atkı” derken tereddüdü biraz daha duyulur. Cümle ilerledikçe kendi ritmine döner. Ece yarıda kalan sözü sezebilir. Murat’ın söylemediği şey konuşmaya veya karakterin öğrendikleri arasına eklenmez.

Yeni uyarlamalarda kaynak bu geçişin nasıl oynanacağını gösteriyorsa senarist `restart_tone` alanını kullanabilir. `tentative` yeni sözün başında çekinmeyi, `cover` telaşı örtmek için konuya biraz hızlı girmeyi, `gentle` karşısındakini incitmemek için yumuşamayı anlatır. Üç nokta tek başına yeterli olmaz. Söz kesme, veda, sözcük arama ve düzeltme ayrı değerlendirilir.

İki düşünce aynı oyuncunun tek kaydında kalır. Stüdyo iki sözcük arasındaki sessizliği kelime zamanlarından ve iki ses kanalından doğrularsa kısa arayı en fazla 90 ms uzatabilir. Çok uzun ve temiz bir sessizliği en fazla 280 ms kısaltabilir. Doğrulanmış geçişi `ses-kontrol.html` içinde **Sözü değiştirdiği anı dinle** düğmesinden kontrol edebilirsin.

### Bir ayrıntıyı hatırlayıp fikrinden kuşkulanma

> **Ada** — Masada kırmızı zarf duruyor.
>
> **Can** — Bundan eminim. Ama kırmızı zarf yüzünden yanılıyor olabilirim.

Can ilk cümleyi kendinden emin söyler. Zarfı hatırladığında bir an durur, kalan sözleri daha temkinli ve anlaşılır biçimde tamamlar. İki düşünce aynı oyuncunun tek repliğinde kalır. Bu yorum için ek ses kaydı istenmez.

Yeni uyarlamalarda ve provalarda sistem aynı sahnedeki önceki dört repliğe bakar. İlk düşüncede güven, devamında gerçek bir kuşku ve karşılıklı konuşmada tek bir kaynağa bağlanabilen bir ayrıntı arar. “Kırmızı zarf” ile “kırmızı zarfı” gibi bazı çekimleri eşleştirebilir. Oyuncunun hemen önceki söze açıkça atıfta bulunduğu durumlarda yönetmen notunu da kullanabilir. Her “ama” yeni bir duygu başlatmaz. Anlatıcı araya girerse, konuşmanın muhatabı belirsizse veya başka bir oyunculuk talimatı öncelikliyse bu yorum uygulanmaz.

Stüdyo, kelime zamanlarını ve iki kanalda aynı yerde duyulan sessizliği doğrularsa var olan arayı en fazla 90 ms uzatabilir. Geçişi **Sözünü değiştirirken → Önceki sözle birlikte dinle** düğmesiyle bağlamı içinde kontrol edebilirsin. `zamanlama.json` içindeki `rethink.from_line` hatırlanan repliğin numarasını gösterir.

## Bir nesnenin peş peşe kullanılması

Yeni yapımlarda stüdyo, nesneyi kimin kullandığını ve son hareketini sahne içinde izler. Anlatıcının söylediği “Deniz anahtarı cebinden çıkarıp kilide soktu, çevirdi ve kapıyı açtı” cümlesinde, Deniz sahnedeki bir oyuncuysa, dört hareket ayrı ayrı zamanlanabilir. Kilide sokma, çevirme ve geri çekme sesleri kapıyla aynı yönden gelir. Anahtar hâlâ kilitteyse ikinci kez takma sesi duyulmaz.

Mektupta zarfı eline alma, açma, mektubu çıkarma, katlarını açma, yeniden katlama ve masaya bırakma ayrı seslerdir. Oyuncu hareketi sözle belirtmiyorsa senaryoda her repliğin `direction` alanına tek bir kısa hareket yazılabilir. Örneğin “Anahtarı kilide sok.” komutu oyuncuya verilmiş bir sahne yönergesiyse ses eklenebilir. Bir karakterin başkasına verdiği sözlü emir tek başına yeterli olmaz.

Sistem yalnızca tanıdığı ve sahnede gerçekleştiğini saptayabildiği hareketleri işler. Eksik adımları kendi kendine tamamlamaz. Elde sözcük zamanları varsa efektler eyleme denk getirilir. Yeterli boşluk yoksa kimi hareketler atlanabilir. `ses-kontrol.html` içinde **Nesne hareketleri → Hareketleri birlikte dinle** ile aynı nesnenin yakın aralıklı seslerini dinleyebilirsin. Kitap, defter ve gazetede de bu dinleme seçeneği kullanılabilir. Eski senaryolar kendi efekt ayarlarını korur.

## Diyalogda araya girme

**Anlatıcı arası.** Bir karakter soru soruyor, anlatıcı kısa bir bakışı aktarıyor, diğeri cevap veriyor. Yeni uyarlamalarda sistem bu üç repliğin aynı konuşmaya ait olduğunu saptarsa sorunun son vurgusuyla cevabın girişini birlikte yönlendirir. Örneğin kaygıyla sorulan bir soruya karşı oyuncu yumuşak girer. Anlatıcı, kahramanlardan biri olsa bile dinleyiciye dönük söyleyişini korur. Geri dönüşlerde, telefon konuşmasında, sahne değişiminde ve özel oyunculuk ya da efekt işaretleriyle çakışan yerlerde olağan plan sürer.

İki taraftaki konuşmalar sırayla aynı iki kişiye aitse, toplam altı replik ve 450 karaktere kadar oyuncular birlikte kayda girebilir. Bunun için uyumlu çok sesli model, kelime denetimi ve zamanlı Groq dökümü gerekir. Anlatıcı ayrı okunur. Stüdyo, doğrulanan sözcüklerin arasında sessiz bir kesim noktası bulursa anlatıcıyı senaryodaki yerine yerleştirir. Sözcük zamanları eksikse veya kesim noktasında ses varsa ayrı kayıt planına döner. Kısa anlatımın iki yanındaki aralar, sorunun tonuna göre yalnızca iki kanal da sessizken uzatılabilir. Eski senaryolar ve onaylı kayıtlar korunur.

**Kısa oyunculuk provası → İki İskele** seçeneğinde Elif’in sorusundan Kerem’in cevabına kadar olan geçişi `ses-kontrol.html` içinde **Anlatıcı arası → Sorudan cevaba dinle** ile kontrol edebilirsin. Kotasız plan için `python3 -B scene_rehearsal.py --scene iki-iskele` çalıştır. Sesli provada ortak kayıt onaylanırsa anlatıcı dahil iki ses isteği kullanılır. Doğrudan ayrı okunursa üç, ortak kayıttan ayrı kayıtlara dönülürse toplam dört ses isteği gerekebilir. Kelime kontrolü de kota kullanır.

**Sözü devralma** yeni eserlerde ve provalarda otomatik açılır. Oyuncu “Yine geç kaldıysam…” derken diğeri “Daha başlamadık.” diyorsa senarist ikinci oyuncuya “Sözü devral.” yönergesi verebilir. İlk oyuncu son kelimeyi tamamlar, cümleyi sürdürmekten vazgeçip karşısındakini dinler. “Heyecanla söze katıl.” yönergesi ve sevinçli bir çıkış birlikteyse cevap biraz daha erken gelebilir. İki kişi aynı cümleyi kuruyorsa ikinci replik üç noktayla başlar. Örneğin “Bu tiyatroyu kurtarmanın tek yolu…” sözü “…salonu doldurmak.” diye devam edebilir.

Üç nokta tek başına sözü devretmez. Tereddütte, aktarılan konuşmada, araya giren bir efektte veya kimin kime konuştuğu belirsizse stüdyo yeni geçişi uygulamaz. Uygun bir arada iki ses kanalındaki sessizlik ölçülür. İlk oyuncunun son vurgusu hafifçe gevşer, karşı oyuncunun ilk vurgusu öne gelebilir. Zaten zayıf olan bir bitiş veya güçlü bir başlangıç korunur. `zamanlama.json` içindeki `floor_turn` alanı geçişin iki tarafını gösterir. `quick_entry` ve `completion` alanlarında ölçülen ara ve varsa yapılan değişiklik yer alır.

**Karşısındakini dinleyen oyuncu** yeni uyarlamalarda ve provalarda duyduğu söze uygun bir tepki verebilir. Şakaya karşılık verirken ilk kelimede hafifçe gülümseyebilir, beklenmedik bir sözü duyunca küçük bir soluk alabilir veya cevabını tartabilir. Oyunculuk notu yalnızca seslendirme yönergesine eklenir. Aynı oyuncu aynı tepkiyi aynı sahnede bir kez alır. Sistem repliğe sözcük, kahkaha veya ayrı bir nefes kaydı eklemez.

**Konuşma arasındaki küçük hareketler** için **Kısa oyunculuk provası → Mutfak Lambası** sahnesini seçebilirsin. Kemal, kızının güvenle döndüğünü anlayınca son sözünden sonra hafifçe soluk verir. Bu anı ilk olarak aynı kayıt içinde oyuncunun canlandırması istenir. Altı replik tek kayda sığar.

Yeni uyarlamalarda senarist iki kişilik bir sahnede, kaynakta açıkça tarif edilen bir hareketi biten repliğin `silent_beat` alanına işaretleyebilir. `actor` hareketi yapan kişinin tam adıdır. `kind` konuşanın soluk vermesi için `release`, dinleyenin kıpırdanması için `sleeve` olur. Konuşan devam ederken dinleyenin bir önceki replikten hâlâ orada olduğu anlaşılabiliyorsa kıpırtı onun yönünden gelir. Geçmiş anlatımında, telefonda ve belirsiz sahnelerde bu hareketler kullanılmaz.

Stüdyo, doğrulanmış kelime zamanları arasındaki iki kanalı inceler. Olası bir nefes algılarsa arayı korur. Kayıtta zaten ses varsa ikinci bir efekt bindirmez. Yalnızca yeterince uzun ve temiz bir boşluk varsa, son hecenin sönmesini de hesaba katarak hafif bir soluk veya kumaş hışırtısı yerleştirebilir. Bu efekt için ara uzatılmaz. Sahne başına en fazla bir ekleme yapılır ve iki ekleme arasında en az 16 saniye bırakılır. Ek seslendirme isteği gönderilmez.

Eklenen sesi `ses-kontrol.html` içinde **Sahneyi dinle** ile kontrol edebilirsin. `zamanlama.json` içindeki `silent_action` hareketi, kişiyi ve işlem sonucunu gösterir. `mixed` sesin eklendiğini, `recorded` olası bir soluk algılandığını, `occupied` boşlukta ses bulunduğunu, `kept` ise başka bir nedenle ekleme yapılmadığını belirtir. Bu özellik yeni senaryolarda etkinleşir.

Stüdyo, olağan bir cevap fazla erken geliyorsa oyuncunun konuşma hızına, cümlenin uzunluğuna ve soru olup olmadığına göre iki kanaldaki temiz sessizliği en fazla 135 ms uzatır. Oyuncu zaten soluk almışsa veya ilk sözcükten sonra bekliyorsa bu arayı korur. Uyarılar ve bilinçli söz kesmeler kendi ritmini izler. Daha önce kaydedilmiş senaryoların ayarları korunur.

`dinle.html` ve `ses-kontrol.html` içinde oyunculuk notlarını inceleyebilirsin. `zamanlama.json` dosyasında `listening` alanı tepkiyi, `reply_space_ms` ise olağan cevaplara eklenen süreyi gösterir. Notlar oyuncudan istenen yorumu belirtir. Soluğun veya gülümsemenin kayıtta nasıl duyulduğunu dinleyerek değerlendirebilirsin.

**Senaryoda söz kesme** için senarist ani tehlike veya tartışma sırasında yarım kalan düşünceyi uzun çizgiyle, karşı oyuncunun girişini “sözünü kes” yönergesiyle işaretleyebilir. Ortak kayıtta kısa bir uyarı için yalnız ölçülen sessizlik kısalır. Böyle bir söz kesmede, ayrı kayıtlarda ancak her iki sözcüğün zamanları doğrulanmışsa ve ilk sesin son ünlüsü iyice sönmüşse sonraki ses en fazla 30 milisaniye o ünlünün üzerine girebilir. Belirsiz muhatap, bekleme yönergesi ve korunan sözcük sonları bu geçişi engeller.

**Tartışmada aynı anda söze yeltenme** için **Kısa oyunculuk provası → Satılık Dükkân** sahnesini seçebilirsin. Murat ve Ece aynı anda konuşmaya hazırlanır. Murat ilk sözcüklerini tamamlayıp susar. Ece itirazını bitirince Murat duyduğuna karşılık verir.

| Oyuncu | Replik | Senaryodaki yönerge |
| --- | --- | --- |
| Murat | Ama ben… | Aynı anda söze gir, sözü ona bırak. |
| Ece | Babam o tezgâhı kendi elleriyle yaptı! | Sözü devral. |
| Murat | Biliyorum. Ben de o tezgâhta büyüdüm. | Dinleyip cevap ver. |

Yeni uyarlamalarda senarist bu üç adımı yalnızca kaynak destekliyorsa işaretler. İlk giriş bir ila üç sözcüktür. Kimin kime konuştuğu, aynı yerde olmaları ve ilk kişinin yanıt vermesi birlikte denetlenir. Üç nokta tek başına bu yorumu başlatmaz. Öfke sürüyorsa oyuncu onu yanıtındaki ilk vurguda duyurabilir.

Stüdyo iki oyuncunun sözcüklerini üst üste bindirmeden, uygun bir sessizlik varsa sözü alacak oyuncunun yönünden kısa bir soluk duyurur. Ses kaydında soluk varsa, bir efektle çakışıyorsa veya kelime zamanları belirsizse bu ekleme atlanır. Sözü alan kişinin girişi kısa tutulur. İlk kişinin yanıtından önce gerekiyorsa en fazla 150 ms düşünme payı eklenir. `ses-kontrol.html` içindeki **Sözü geri alma** bölümünde üç repliği birlikte dinleyebilirsin. `zamanlama.json` içinde bu konuşma `shared_start` işaretiyle, soluk eklendiyse süresi `breath_ms` alanıyla gösterilir.

**Kesilen cümleye dönüş** için yeni uyarlamalarda sistem aynı kişinin yarım bıraktığı düşünceyi kısa bir itirazdan sonra tamamladığı konuşmaları izler. **Kısa oyunculuk provası → Son Bilet** sahnesinde bunu deneyebilirsin.

| Oyuncu | Replik | Oyunculuk |
| --- | --- | --- |
| Selim | Bak, o adresin hemen altında— | Son heceyi tam söyler, düşünceyi açık bırakır. |
| Duru | Bir dakika! | Araya girer, ilk vurgudan sonra sözü geri bırakır. |
| Selim | Babamın imzası var. | Kendi tınısıyla aynı cümleyi tamamlar. |

Senarist araya girişte “Sözünü kes.”, dönüşte “Kaldığın yerden devam et.” yönergesini kullanır. Sistem sahneyi, konuşanları, muhatapları ve replik sınırlarını kontrol eder. Ortadaki itiraz en fazla yedi sözcük olabilir. Kaynakta ilk kişi son birkaç sözcüğü tekrarlıyorsa tekrarı hafif söyleyip yeni bilgiye vurgu yapar. Sistem repliğe tekrar veya dolgu sözcüğü eklemez. Konu değiştiğinde, araya bir efekt girdiğinde veya konuşmacılar belirsizse bu üçlü yorum uygulanmaz.

Kayıt modeli ve grup sınırları izin verdiğinde üç replik birlikte seslendirilir. Ortak kayıtta stüdyo sözcük zamanlarını ve iki kanaldaki sessizliği doğrular. Araya girişteki fazla boşluğu kısaltabilir, ilk kişi hemen geri dönerse en fazla 80 ms nefes payı bırakabilir. Konuşma hızı değişmez. `ses-kontrol.html` içindeki **Sözü geri alma** bölümünde iki arayı karşılaştırabilir ve üç repliği birlikte dinleyebilirsin. `zamanlama.json` içindeki `resumption` alanı yapılan düzenlemeyi gösterir. Eski kayıt planları korunur.

**Kendiliğinden söze girme** tam bir cümlenin ardından da duyulabilir. Örneğin “Oyun bitti.” sözüne “Hayır, devam ediyor.” diye itiraz eden oyuncu hemen karşılık verebilir. “Harika, ben de geliyorum!” gibi sevinçli bir giriş ile “Çabuk, buradan çık!” gibi acele bir uyarının oyunculuk notları ve zamanlaması farklıdır. İlk oyuncuya son kelimeyi uzatmadan net bitirmesi söylenir. Sistem sözcük eklemez ve bu geçiş için kayıtları bölmez.

**Son heceyi duyarak cevap verme** yeni uyarlamalarda ve provalarda otomatik çalışır. “Hazır mısın?” sorusuna heyecanla “Hazırım!” diyen oyuncu son heceyi bekler. “Oyun bitti.” sözüne “Hayır, devam ediyor.” diye karşı çıkan oyuncu ilk vurgudan sonra rahatlar. İlk oyuncu son heceyi tam söyler.

### Provalarda ve bölümlerde ses denetimi

**Ses kimliği** denetimi kısa oyunculuk provasında da kurulur. `ses-kontrol.html` modelin açılıp açılmadığını, kaç repliği ölçtüğünü ve kaç referans bulduğunu gösterir. Referans yoksa aynı ortak kayıtta sınırları doğrulanan kısa yanıtlar oyuncu başına birleştirilerek karşılaştırılabilir. Bu karşılaştırma yalnızca dinleme önerisi üretir. Kalıcı ses profili oluşturmaz ve tekrar kayıt başlatmaz.

**Diyalog dengesi** tüm eserlerin stüdyo miksinde kuru konuşma kanalıyla otomatik çalışır. Tekli kayıtların düzeyi kayıt bazında ayarlanır. Aynı kayıtta konuşan oyuncular için durakları ve sahne konumu doğrulanan repliklerde etkin konuşma seviyeleri karşılaştırılır. Her oyuncunun ortanca değeri eşit ağırlık taşır. Ek ayar replik başına en fazla 1,8 dB, tek kelimede 0,8 dB olur. Fısıltı, bağırma, uzaklaşma ve üst üste konuşma gibi durumlar korunur. Her düzeltme `kontrol.json` içindeki `dialogue_balance` alanında görünür. Eski arşivlere uygulamak için kuru sesleriyle tekrar mikslemek gerekir.

**Kayıtlı provada ses denetimi** iş akışına başarılı kısa provanın çalıştırma numarasını gir. Arşiv hâlâ erişilebilir olmalı. Yalnızca mevcut kuru kaydın ilk 30 saniyesine kadar olan bölümü Groq'a gönderilir. Yeni seslendirme yapılmaz. Hizmet kelime zamanı seçeneğini reddederse sistem aynı sesi sade JSON ile denetler. Ana döküm modeli kullanımdan kaldırılmışsa Whisper Turbo denenir. Başarılı seçenek o çalıştırma boyunca korunur. Zaman bilgisi eksikse kelime kontrolü yine yapılır. Ham hata yanıtı, replikler ve anahtarlar denetim günlüğüne yazılmaz.

**İki sesin kısa süre buluşması** yalnızca ayrı kaydedilmiş iki oyuncu arasında mümkündür. İki kaydın da metinle eşleşen kelime zamanları bulunmalı, son ünlünün sesi giderek azalmalı ve cevap net başlamalıdır. Sevinçli bir girişte en fazla 15 ms, itirazda 20 ms, acele bir uyarıda 25 ms, açıkça yazılmış söz kesmede 30 ms örtüşmeye izin verilir. Arka arkaya iki örtüşme arasına en az dört başka geçiş girer. Yakında açık bir söz kesme varsa öncelik onundur.

Ad, sayı, olumsuzluk, nefes, bekleme ve belirsiz kelime sınırları için koruma uygulanır. Açık bir söz kesmede sınırlar güvenli bulunmazsa iki kaydın arasına 55 ms eklenir. Ortak ses kaydında yalnızca iki kanalda da doğrulanmış sessizlik düzenlenir. Bu özellik için ek seslendirme isteği gönderilmez.

Hem cevabın metni hem oyunculuk notu hızlı girişi desteklemelidir. Yönergeye “Cevabın hazır.” yazılabilir. Sistem konuşan kişileri, karakterlerin alışkanlıklarını ve bekleme talimatlarını kontrol eder. Aynı sahnede iki otomatik hızlı cevap arasında en az iki başka replik bırakır.

Stüdyo, karakterin ve kaydın temposuna göre 100–200 ms aralık hedefler. İki kanalda doğrulanmış sessizliği en fazla 320 ms kısaltır. Ölçülen 65–99 ms araları 100 ms’ye tamamlayabilir. Tahmini ortak kayıt sınırında sözcük zamanları gerekir. Nefes, çelişen sözcük zamanı veya belirsiz ses sınırı varsa kayıt korunur. Önceki sürümle kaydedilen senaryolar kendi ayarlarıyla devam eder.

Geçişi `ses-kontrol.html` içindeki **Karşılıklı konuşmalar** bölümünden dinleyebilirsin. `dinle.html` ve `zamanlama.json` içindeki `quick_entry` bilgisi aranın değişip değişmediğini gösterir. `word_overlap_ms` sözcük zamanlarının kesiştiği süreyi verir. Kayıt başındaki ve sonundaki sessizlik nedeniyle bu süre iki kaydın toplam örtüşmesinden (`take_overlap_ms`) kısa olabilir.

## Üretim ve stüdyo

Groq veya OpenRouter kaynak metinden sahne planını ve Türkçe replikleri yazar. Gemini seçilen oyuncu sesleriyle replikleri seslendirir. GitHub Actions sesleri kontrol eder, kayıpsız kuru konuşma kanalını (`dry_voices.flac`) arşivler, efektleri ve müziği ekler, miksi hazırlar. MP3 ve senaryo yedi gün boyunca aynı çalıştırmadan indirilebilir.

## Stüdyo ve dinleme

Başarılı bir **Pilot üret** veya günlük bölüm kaydından sonra **Radyo stüdyosu** aynı çalıştırmada otomatik açılır. Önizlemeler bu adımı çalıştırmaz. İlk arşivde temel ses kaydı, senaryo ve grup zamanları saklanır. Stüdyo hata verse bile bu arşivden yeniden miks yapılabilir. Günlük sıra temel kayıt arşivlendiğinde ilerler.

1. **Artifacts** içinden `radyo-studyo` ile başlayan arşivi indir, bir klasöre çıkar ve `dinle.html` dosyasını aç. Dört dakikadan uzun kayıtlarda iki MP3’ü sayfanın yanında tut.
2. Yeni yapımlarda temel arşivde kayıpsız tek kanal 24 kHz `dry_voices.flac` kuru konuşma kanalı saklanır. Stüdyo bu dosya bulunduğunda ortam seslerini (`inner` iç seste daha derin bastırarak), hareket efektlerini ve müziği doğrudan temiz seslerin üzerine kurgular; eski arşivlerde otomatik olarak `pilot.mp3` temel kaydına döner. `radyo.mp3` tam radyo kurgusudur; `pilot.mp3` temel ortam ve ilk efektleri içerir. `zamanlama.json` içindeki `start_ms` ve `end_ms` temel kayda, `radio_start_ms` ve `radio_end_ms` radyo sürümüne aittir. Birlikte kaydedilen repliklerin sınırları sessizliklere göre tahmin edilir ve dinleme sayfasında ≈ işaretiyle gösterilir.
3. **Actions → Radyo stüdyosu → Run workflow** üzerinden temel sesin üretildiği çalıştırmanın numarasını, temayı ve müzik seviyesini seç. Bu iş akışı yalnızca GitHub'daki mevcut kaydı kullanır. Groq, OpenRouter ve Gemini anahtarları bu işe verilmez. Arşivin süresi dolduysa indirilen klasörde yerel miks yapabilirsin (`--dry-stem` ile özel bir kuru ses dosyası da verilebilir).

Stüdyo müzik için [on tür ve otomatik sahne seçimi](#kitabın-türü-ve-sahnenin-havası) sunar. `kapali` müziği kapatır, hareket seslerini korur.

Sahnelerde `space` alanı (`wood_room`, `stone_corridor`, `exterior_open`, `harbor_open`, `small_cabin`, `telephone`) seslerin mekândaki ilk yansımalarını belirler. `music_mode` (`none`, `drone`, `pulse`, `theme`, `tension`) sahne altındaki müzik dokusunu seçer. `none` ile sahne müziksiz başlar. Repliklerdeki `music_cue` (`sting_bridge`, `sting_reveal`, `theme_enter`, `cut_to_silence`) geçiş, keşif, tema girişi ve ani sessizlik vurgularını yönetir. Replikler arasındaki 580 ms ve üzeri dramatik eslerde müzik hafifçe yükselip konuşma başlamadan önce geri çekilir.

Oda, liman, istasyon, yağmur ve dört temel efekt (`bell`, `knock`, `footsteps`, `paper`) mevcut CC0 saha kayıtlarından gelir; toplam 41 hareket efekti (`steps_wood`, `steps_gravel`, `steps_corridor`, `keys_jingle`, `lock_click`, `handle_rattle`, `door_creak_open`, `elevator_ding`, `elevator_ride`, `light_switch`, `drawer_wood`, `desk_rummage`, `chair_sit`, `pages_rapid`, `page_single`, `glass_set`, `outside_walk` vb.) replik öncesinde (`before`), replik sırasında (`during`) ve replik sonrasında (`after`) kullanılabilir. `during` efektlerinde yürüyüş ve ortam hareketleri konuşma boyunca hafif yatak olarak sürer; noktasal hareketler ise cümle içindeki ≥160 ms doğal nefes boşluklarına yerleştirilir. `audio/sfx/` altına bırakılan 24 kHz `.flac` veya `.wav` CC0 efektleri sentetik üretimin yerini otomatik alır; `audio/music/<tema>/` altındaki CC0 müzik kökleri (`pad.wav`, `pulse.wav`, `sting_bridge.wav`, `sting_reveal.wav`, `theme_enter.wav` vb.) varsa tema müziğinde kullanılır.

### Çok kanallı görsel zaman çizelgesi ve karakter seslerini karşılaştırma

`dinle.html` tamamen çevrimdışı çalışan **3 kanallı görsel zaman çizelgesi** içerir:
- **1. Ses & Perspektif:** Replik bloklarını `narration` (kehribar), `scene` (deniz mavisi) ve `inner` (mor) renkleriyle, negatif `pause_ms` (`-250..0` ms) söz kesme örtüşmelerini ve etkin oynatıcıya bağlı canlı oynatma imlecini gösterir.
- **2. Foley:** `zamanlama.json` içindeki `before`, `during` (`continuous` sürekli yatak ile `valley` nefes boşluğu hizalı vurguları ayırarak) ve `after` efektlerini konumlandırır.
- **3. Müzik & Esler:** `music_cue` vurgularını (`sting_bridge`, `sting_reveal`, `theme_enter`, `cut_to_silence`), sahne geçişlerindeki `space` / `music_mode` etiketlerini ve ≥580 ms es/müzik yükselme aralıklarını işaretler.

Çizelgedeki herhangi bir konuşma bloğuna, foley işaretine veya müzik vurgusuna tıklamak o an seçili olan oynatıcıyı (`radyo.mp3` veya `pilot.mp3`) doğrudan ilgili zamana sarıp oynatır. Katlanabilir **Stüdyo Notu / `.yapim.json` Taslağı** aracıyla bir repliği seçip `before`, `during`, `after` efektlerini veya dinleme notunu belirleyerek `stories/*.yapim.json` dosyasına yapıştırılmaya hazır JSON çıktısını kopyalayabilirsin.

`dinle.html` içindeki karakter düğmesi o oyuncunun bir sonraki repliğine, **Dinleme notu** ise kontrol önerilen bir sonraki noktaya gider. Temel kayıt ile radyo kurgusu arasında aynı cümlede geçiş yapabilirsin. `kontrol.json` dosyasındaki notlar miks öncesindeki konuşmayı değerlendirir. `zamanlama.json` içinde uygulanan perde ve frekans düzeltmeleri `correction` alanında yer alır.

- Yeni kayıtlarda sistem aynı karakterin aynı sesle ve aynı modelle alınan en az iki ölçülebilir, ayrık repliğinden bir profil çıkarır. Dinleyiciye anlatım, iç ses ve sahne konuşması ayrı tutulur. Yeterli örnek yoksa karşılaştırma ertelenir. Kelime kontrolüyle tamamlanan bölümlerde seri kadrosuna yalnız sayısal özet yazılır. Yerleşmiş profiller her bölümde yeniden öğrenilmez.
- **Kayıt sırasında** belirgin perde ve tını farkı birlikte görülürse sistem aynı oyuncularla bir ek deneme yapabilir. Bu ölçüm için ortak kayıtta aynı oyuncunun en az iki repliğinde aynı yönde sapma gerekir. Yeni karakter karşılaştırması da aşağıdaki koşullarda aynı deneme hakkını kullanır. Kayıt başına en fazla bir, bölüm boyunca toplam en fazla iki ek ses kimliği denemesi yapılır. Kota sonrası devam etmek bu sayacı sıfırlamaz. Bu kayıtlar ses ve seçilen denetime göre döküm kotası kullanabilir. Söz denetimi tekrarları ayrı sayılır. Ek kayıt iyileşme sağlamazsa, kontrolden geçmezse veya kotaya takılırsa onaylı ilk ses korunur.
- **Stüdyo miksinde** kesin zaman sınırları olan repliklere karaktere göre küçük düzeltmeler uygulanır. Ortak kayıtlarda aşağıda anlatılan sessizlik ve oyuncu kontrolleriyle geçici bir karşılaştırma da yapılabilir. Perde kaydırması en fazla 1,35 yarım tondur. Tek başına perde farkı tekrar kayda yol açmaz. Ses ölçümleri oyuncunun kimliğini kesin olarak doğrulayamaz. Ortak konuşmanın tahmini kesimleri kalıcı profil oluşturmaz. Sherlock'un ilk bölümünde dinlenerek doğrulanan geçişler temel dosyanın sağlama toplamına bağlanmıştır.
- Stüdyo giriş, ara geçiş ve kapanış arasındaki uzun boşluklara aynı temada hafif müzik yerleştirir. Konuşma ve ortam türü seviyeyi belirler. Müziksiz sürüm için **kapali** seçilebilir. Stüdyoda yeni seslendirme yapılmaz.

### Karakter seslerini karşılaştırma

Pilot ve günlük üretimde **kelime** denetimi açıkken sistem her rol için bölümdeki ilk iki uyumlu, onaylı okumayı sabit tutar. İlk kayıt diğerleriyle uyuşmuyorsa birbiriyle uyuşan iki kayıt beklenir. Aynı karakterin anlatıcı ve sahne sesleri ayrı değerlendirilir. Ortak kayıttaki bir replik yalnızca sözcük zamanları doğrulanmışsa mevcut tekli örneği destekleyebilir.

Yeni replik her iki örnekten ve genel ses profilinden belirgin biçimde uzaklaşırsa başka bir oyuncuya benzemese de ek kayıt denenebilir. Diksiyon düzeltmesinden sonra da aynı denetim yapılır. Tekrarın sözcük denetiminden geçmesi, karaktere daha yakın çıkması ve diğer oyuncunun performansını koruması gerekir. Ortak kaydın sözcük zamanları yoksa model o kaydı oyunculara ayırarak ses kimliği kararı vermez. Kısa veya özellikle duygulu yanıtlar tek başına bu denemeyi tetiklemez.

### Karşılıklı konuşma

Yeni yapımlarda oyuncu, önceki replikte duyulabilen öfkeye veya üzüntüye kendi mizacına göre karşılık verir. Örneğin ölçülü bir karakter, karşısındaki öfkelendiğinde ilk vurgusunu hafifletip sakin ve kararlı bitirebilir. Üzüntüyü fark ettiğinde mizahını o cevapta bırakır. Yakın birine sıcaklık gösterebilir, mesafeli olduğu kişiyi üstelemeden dinleyebilir. Senaryo özellikle alay, itiraz veya çekinme istiyorsa bu seçim korunur.

Bu karar için aynı sahnede kimin kime konuştuğu açık olmalıdır. Anlatılan bir anı, gizlenen duygu veya yalnızca metinde geçen “öfke” sözü tepkiyi tetiklemez. Stüdyo, 700 milisaniyeye kadar arayla söylenen replikleri birlikte yorumlar. 400 milisaniyeyi aşan arayı bu amaçla kısaltmaz. Uygulanan tepkiyi `senaryo.json` içinde `reply_shape` alanında görebilirsin.

**Tartışmanın seyri** yeni uyarlamalarda aynı iki kişi konuşmayı sürdürürken izlenir. Biri öfkeyle üstelediğinde kendini savunan kişi ikinci cevapta itirazını belirginleştirir, üçüncüde son sözüne ağırlık verir. Çekinen oyuncu söze girmekte biraz zorlanabilir. Karşısındakini yatıştırmaya çalışan oyuncu ise sakinliğini korur.

Örneğin “Seni dinliyorum” sözü gerçekten yatıştırma amacı taşıyorsa öfkeli karakterin ilk cevabında bir miktar sertlik duyulması, kendi sonraki cevabında doğal ritmine yaklaşması istenir. Alay, açık ret, anlatıcının araya girmesi veya muhatabın değişmesi bu geçişi keser. Sistem replik metnini korur ve bu işlem için ek kayıt istemez. Oyuncuya iletilen seçimler `senaryo.json` içindeki `influence` alanına yazılır. Stüdyoda işlenen örnekleri `ses-kontrol.html` sayfasında **Konuşmayı dinle** düğmesiyle karşılıklı dinleyebilirsin.

Yeni yapımlarda iki kişilik bir sahnedeki soru ve cevap birlikte yorumlanır. Örneğin “Sesimi duydun mu?” sorusuna “Duydum” diye hemen yanıt veren oyuncuya ayrıca durup düşünmesi söylenmez. Cevabı saklayan oyuncuya veya duygusal bir itirafta bulunan kişiye sözünü tartacak zaman bırakılır. Özel oyunculuk yönergeleri önceliklidir. Yeni notlar metne eklenmez. Kayıtlı senaryoyla devam ederken eski oyunculuk kararları korunur.

Stüdyo, iki kanaldaki sessizliği ölçer. Sözcüğün sonuna veya nefese denk gelen arayı kesmez. Yalnız konuşma sırası değişti diye karakterlerin sağ ve sol konumları değişmez. Sahnede yürüyen veya kapıya yönelen oyuncunun hareketi korunur.

### Dinleme kontrolü

Stüdyo çıktısındaki `ses-kontrol.html` sayfasında **Karakter sesleri** bölümünü açın. İşaret varsa **İkisini art arda dinle** düğmesi iki repliği son miksten çalar. Kılık değişimi sırasında yaşlı sesin tutarlılığı, uzun anlatımlardaki ani parlaklık değişimi ve yaklaşık replik sınırlarına dayanan bulgular dinleme önerisidir. Bu işaretler tek başına ek seslendirme başlatmaz. Yeni karşılaştırma güçlü duyguyla veya özel ses yönergesiyle okunan replikleri normal ses referansına katmaz. Çok kısa replikler ve bazı oyunculuk farkları gözden kaçabilir.

GitHub makinesinde [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html) ile [WeSpeaker ResNet34 LM](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) çalışır. Kurulum dosya özetlerini doğrular. Ses analizi için kayıtlar harici bir servise gönderilmez. Karşılaştırma vektörleri yalnız bellekte tutulur. Devam ederken doğrulanmış prova ve repliklerden yeniden çıkarılır. Bölümler arasında mevcut kadro, perde ve tını profilleri korunur. Model yüklenemezse temel denetimle üretim devam eder. `kontrol.json` içindeki `identity` alanı model durumunu ve dinleme önerilerini gösterir.

### Mikrofon ve kayıt dengesi

Stüdyo, aynı sahnede ve aynı ortamda bir karakterin sesinin aniden boğuklaşmasını veya keskinleşmesini denetler. Anlatım ve diyalog ayrı değerlendirilir. Diyalogda araya iki replik girebilir. Sistem en az dört saniye süren, sınırları belli konuşmaları karşılaştırır. Üst frekansların konuşmanın geri kalanına oranı en az 6 dB değişirse geçiş dinleme için işaretlenir.

Otomatik düzeltme için farkın olağan ses ayarlarından sonra da sürmesi, iki frekans aralığına yayılması ve kaydın en az üçte ikisinde görülmesi gerekir. Stüdyo keskin kaydın üst frekanslarını en fazla 3 dB azaltır, boğuk kaydınkileri en fazla 2,45 dB artırır. Ses perdesine ve replik süresine dokunmaz. Parlaklık farkı en az 1,5 dB azalmıyorsa veya konuşma düzeyi 0,45 dB’den fazla değişiyorsa iki kayıt da önceki haliyle kalır.

Telefon, belirgin duygu, kılık değiştirme, üst üste konuşma ve mikrofon mesafesini değiştiren hareketler bu işlemin dışında kalır. `ses-kontrol.html` içindeki **Karakter sesleri** bölümünde önceki ve sonraki parlaklık farkını görebilir, iki repliği son miksten dinleyebilirsin. Ölçümler müzik ve oda yansımaları eklenmeden önce yapılır. İşlem ek seslendirme gerektirmez.

## Kitaba özel ayarlar

İsteğe bağlı olarak `stories/roman.txt` yanına `stories/roman.yapim.json` eklenebilir. Örneğin devamı daha sonra yüklenecek bir kitapta otomatik kapanış için şu ayarlar kullanılabilir.

```json
{
  "complete": false,
  "theme": "polisiye",
  "episodes": {
    "1": {
      "events": [
        {"scene": 1, "line": 2, "before": "knock", "during": "pages_rapid", "after": "lock_click"}
      ]
    }
  }
}
```

`events` listesinde yeniden seslendirme yapmadan sahne ve replik bazında `before`, `during` ve `after` foley atamalarını güncelleyebilirsin. Metin bittiğinde üretim durur. `complete` yalnızca son parçanın nasıl kapanacağını belirler. Açıkça seçilen **Final** veya **Devamı var** önceliklidir. Sherlock'un yüklü dosyası bir parçadır. İki dakikalık otomatik planda, anlatan kişi Watson ve seri alanı boşken günlük seri ve otomatik kapanışlı manuel pilot aynı onaylı uyarlamayı kullanır.

Kadroda farklı adlar `aliases`, kişilik, ritim ve telaffuz `profile` altında tutulur. Yazar daha önceki bölümün son sözlerini ve varsa süreklilik notunu görür. 10, 15 ve 20 dakikalık uyarlamalarda ilk plan bütün kaynağı görür. Yeterince uzun kaynakta sahneler sıra ile kendilerine ayrılan dilimi alır. Planın ses isteği sayısı tahmindir. Hata ve doğrulama tekrarları bu sayıyı artırabilir.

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

1. **Settings → Secrets and variables → Actions** bölümünde `GROQ_API_KEY` ve/veya `OPENROUTER_API_KEY` senaryo yazımı için, `GEMINI_API_KEY` (ve isteğe bağlı yedekler `GEMINI_API_KEY_2`, `GEMINI_API_KEY_3`, `GEMINI_API_KEY_4`, `GEMINI_API_KEY_5`, `GEMINI_API_KEY_6`) seslendirme ve döküm için kullanılır (`GROQ_API_KEY` ayrıca Whisper kelime kontrolünü hızlandırır). `PILOT_SCRIPT_PROVIDER` değişkeni `auto` (varsayılan: önce Groq, erişim veya kota engeli varsa OpenRouter yedeği), `groq` veya `openrouter` olarak ayarlanabilir. Senaryo modeli varsayılan olarak `openai/gpt-oss-120b`; `PILOT_SCRIPT_MODEL` ve OpenRouter için `PILOT_OPENROUTER_MODEL` ile farklı yapılandırılmış çıktı modelleri seçilebilir. Kısa oyunlarda `PILOT_TWO_STAGE=1` tanımlandığında senarist önce sahne, akustik mekân (`space`), ses köprüsü ve müzik yayını planlar, ikinci adımda tam diyalog ve `during` foley koreografisini yazar. Eski bir üretimi sürdürdüğünde kayıtlı plan ve bitmiş sahneler korunur.
2. **Actions → Radyo tiyatrosu → Run workflow** yolunu aç. **Pilot üret**, `son-vapur.txt`, **3** dakika ve **kelime** denetimi ilk dinleme için önerilen ayarlardır. **Kurulum testi** teknik denemedir ve API kotası kullanmaz.
3. Tam miks için **Artifacts** altında **radyo-studyo** ile başlayan arşivi indir. `radyo.mp3` müzik ve efektleri içerir. `dinle.html` dosyasını açarak zaman çizelgesini takip edebilirsin. **radyo-pilotu** arşivinde temel miks `pilot.mp3` ve senaryo `senaryo.json` bulunur.

Örnek öykü *Son Vapur* bu pilot için yazıldı. Kendi öykün için `stories/` altına uyarlama hakkı sende olan UTF-8 kodlu bir `.txt` dosyası koy. **Günlük radyo serisi → Başlat** veya **Radyo tiyatrosu** ekranında **Hikâye seç (stories)** listesinden dosyayı seç. Günlük seriyi sürdürürken kayıtlı hikâye kullanılır. 2, 3 ve 5 dakikalık oyunlarda seçilen kaynak bölüm en fazla 16.000 karakter olabilir.

**Hikâye listesini güncelle** iş akışı `main` dalındaki `stories/` değiştiğinde alt klasörler dahil tüm TXT adlarını tarar. Her iki menüye yazabilmesi için depoya özel yazma yetkili deploy key'in özel kısmı `STORY_SYNC_KEY` adlı Actions secret olarak ayarlanmalıdır. Anahtar yoksa güncelleme indirilebilir bir yama olarak hazırlanır. Yerelde de `python3 -B sync_stories.py` ile iki menüyü güncelleyip değişiklikleri hikâyeyle birlikte gönderebilirsin. İşlem bittikten sonra açık Actions sayfasını yenile.

İkinci bir OpenRouter anahtarını `OPENROUTER_API_KEY_2` adlı Actions secret olarak ekleyebilirsin. İlk anahtar geçersizse, kredisi biterse veya kota beklemesi aynı istek için yapılan denemeleri aşarsa senarist yedek anahtarı dener. **Bağlantı testi** kayıtlı anahtarları ayrı ayrı denetler. İki anahtar aynı hesaba bağlıysa ortak bir sınıra takılabilir.

Dosyanın adı henüz menüye gelmediyse **Listede olmayan tek TXT** seçeneğiyle önce **Bölüm planını göster** işlemini çalıştır. Günlük seri ve pilot aynı seçeneği destekler. Listede olmayan tek bir dosya varsa adı işlem günlüğünde görünür. Hiç yoksa veya birden çoksa işlem API kullanmadan durur. Yarım kalan üretime kayıtlarından devam ettiğinde ilk dosya adı korunur.

### Senaryo denetimi

Otomatik seçimde Groq `organization_restricted` döndürürse ve OpenRouter tanımlıysa aynı senaryonun kalan taslakları OpenRouter ile yazılır. Yeni bir üretimde Groq yeniden denenir. Bu ayar seslendirme sağlayıcısını değiştirmez. OpenRouter üzerinden tam kısa senaryo yazılırken GPT-OSS için varsayılan düşünme düzeyi `low` olur. İstersen Actions değişkeni `PILOT_REASONING_EFFORT` ile `low`, `medium`, `high` veya `off` seçebilirsin.

Kayıtlı oyuncuların temel söyleyişi kadrodan alınır. Dış anlatıcıya ayrı bir oyuncu yuvası ayırma. Yeni oyuncunun `delivery` alanı en çok 65 karakter olmalı. Daha uzun bir açıklamanın ilk tam cümlesi bu sınıra uyuyorsa sistem onu kullanır. Bu işlem replik metnini değiştirmez. Çakışan oyuncular ve uzun yönergeler ayrı hatalar olarak bildirilir. Senaryo tamamlanmadan duran ve ara kayıt oluşturmayan bir pilot için **Pilot üret** seçip önceki çalıştırma numarasını boş bırak.

## Kitabı otomatik bölümleme

1. Tek bir UTF-8 metin dosyasını `stories/` klasörüne koy. Herkese açık depolardaki kaynak metinler de herkese açıktır.
2. **Actions → Radyo tiyatrosu → Run workflow → Bölüm planını göster** seç. Hikâyeyi ve hedef süreyi listeden seç. **Ayraçsız kitabı hedef süreye göre böl** açık kalsın. Özet ekranında bölüm sayısı, kaynak sözcük ve karakter sayıları ile otomatik kapanışlar görünür. Bu işlem Groq ve Gemini kullanmaz.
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

1. **Actions → Radyo tiyatrosu → Run workflow → Pilot üret** seç. Dosya adını, hedef süreyi (**10**, **15** veya **20**) ve bölüm numarasını gir. Her çalıştırma bir bölüm üretir. Uzun oyunlarda her kaynak bölüm en fazla 64.000 karakter olabilir.
2. **Otomatik** kapanışta, dosyada sırada bir bölüm varsa senaryo bir olayı sonuca bağlar ve sonraki gelişmenin sonucunu merak ettiren anda keser. Son bölümde öykünün finalini oynar. Her bölüm ayrı dosyadaysa bölüm numarasını **1** bırak ve ara bölümler için **Devamı var**, son bölüm için **Final** seç.
3. Aynı dosyadan sonraki bölümü üretirken bölüm numarasını artır ve **Önceki üretim numarası** alanını boş bırak. Bu alan yarım kalan çalışmayı sürdürmek veya önizlemek içindir. Sürdürürken aynı dosya, bölüm, süre, kapanış ve denetimi seç.

İlk seslendirmeden önce karakterlerin adları, sesleri, temel söyleyişleri, anlatıcının sesi ve ses modeli depodaki `kadrolar/` klasörüne kaydedilir. Sonraki bölümlerde bir karakter farklı sırada konuşsa veya birkaç bölüm sonra dönse de kendi sesiyle devam eder. Replikteki duygu ve vurgu sahneye göre değişebilir.

**Karakterlerin konuşma alışkanlıkları** yeni uyarlamalarda otomatik çıkarılır. Senaryo yazarı kaynakta ipucu buldukça oyuncunun `speech` kaydına temposunu, cümle yapısını, kelime seçimini, mizahını, korku ve öfke tepkilerini ve her muhataba nasıl seslendiğini yazar. Aynı kitabın sonraki bölümlerinde kayıtlı özellikler korunur, boş alanlar tamamlanabilir. Ayrı eserler için farklı dosya adları kullan ve ortak seri adı verme. Bir kitabı ayrı dosyalarla yüklüyorsan hepsine aynı seri adını ver.

Sahne yazılırken konuşma alışkanlıkları repliklere yön verir. Seslendirmede yalnızca uygun anlarda kısa bir oyunculuk notu eklenir. Duygu geçişleri, anlatım ve iç ses korunur. Onaylı metin sonradan değiştirilmez. Bu işlem ayrı bir model çağrısı gerektirmez. Yeni kayıtlarda `dinle.html` içindeki **Karakterlerin konuşma alışkanlıkları** bölümünden özellikleri inceleyebilirsin. Yarım kalmış eski kayıtlar önceki yönergeleriyle sürer.

### Karakterin konuşma ritmi

Yeni diyaloglarda oyuncunun kendi kitabındaki `speech` kartı cevabın ritmine de yön verir. Örneğin sorularla ilerleyen meraklı bir kişi söze daha çabuk girebilir. Ölçülü konuşan bir kişi karşılık vermeden önce biraz düşünebilir. İnce mizah için hem kartta bu özellik hem de replikte şakayı destekleyen bir oyunculuk yönergesi gerekir.

Anlatım, iç ses, söz kesme ve özel olarak yazılmış bekleyişler önceliklidir. Stüdyo kurgusu iki kanalda da sessiz bir aralık bulduğunda, uygun cevaplarda karaktere göre bekleme hedefini en fazla 115 ms kısaltabilir veya 135 ms uzatabilir. Sözcüklerin hızı ve ses perdesi değişmez. Uygulanan düzenleme `zamanlama.json` içindeki olayda `character_rhythm` alanıyla gösterilir. Önceki sürümden sürdürülen kayıtlar kendi ayarlarını korur.

Oyunculuk notunda kılık değiştirme veya ses taklidi varsa o replikte ve karşılığında otomatik yakınlık ve karakter temposu uygulanmaz. Böylece kimliğini saklayan birine diğer oyuncu önceden tanıyormuş gibi seslenmez.

### Göz temasından kaçınma

Yeni eserlerde senaryo yazarı, konuşanın kiminle göz teması kurmaktan kaçındığını ve nedenini kaynakta gördüğünde o repliğe `averted_gaze` ekler. Bakışını kaçıran birine kendiliğinden suçluluk yüklenmez. Telefon konuşmaları, aktarılan olaylar, iç ses, belirsiz muhataplar ve çelişen oyunculuk yönergeleri bu uygulamanın dışında kalır.

Utançta ilk vurgu hafifler, suçlulukta oyuncu söze güçlükle girip toparlanır, çekingenlikte yumuşak bir başlangıçtan kendi konuşma ritmine döner. Aynı oyuncu, aynı sözler ve aynı ses kaydı kullanılır. Stüdyo, iki kanalda da doğrulanmış kısa bir sessizlik bulursa yanıt öncesine en fazla 130 ms ekleyebilir. Oyuncunun zaten yaptığı duraksama korunur. `ses-kontrol.html` içinde **Gözlerini kaçırdığı an** bölümünden geçişi dinleyebilir ve aranın değişip değişmediğini görebilirsin.

### Replik içinde duygu değişimi

Yeni uyarlamalarda senarist, kaynak metin destekliyorsa aynı kişinin tek repliğine bir duygu geçişi seçebilir. Örneğin “Sana her şeyi anlattım, ama sen beni suçladın, yeter artık, çok kırıldım.” sözünü oyuncu sakin açar, öfkesini belli eder, kendini tutar ve son sözde kırgınlığını duyurur. Aynı oyuncunun sonraki cevabı için duygu belleğine son his girer.

Beş seçenek vardır. Sakinlikten öfke üzerinden kırgınlığa, kaygıdan rahatlamaya, tereddütten karara, korkudan cesarete veya sevinçten kırgınlığa geçilebilir. Bu özellik kısa ve uzun uyarlamalarda kendiliğinden çalışır. Replik tek parça kalır ve geçiş için ek ses isteği açılmaz.

Sistem en az ikişer sözcüklük üç veya dört doğal bölümü olan, toplam en fazla 42 sözcüklük sahne konuşmalarını değerlendirir. Alıntıları, aktarılan olayları, iç sesi ve anlatıcıyı atlar. Öncelikli başka bir oyunculuk talimatı varsa onu korur. Eski kayıtlar kaldığı yerden sürdürülürken yeni talimat eklenmez.

**Karşısındakinin yüz ifadesini fark etme** özelliği tüm yeni eserlerde kullanılabilir. Senaryo yazarı, kaynakta konuşanın fark ettiği bir mimik varsa konuşanın repliğine `face_reaction` ekler. Dinleyenin yüzünün düşmesi, gülümsemesi, kafasının karışması veya gözlerinde korku belirmesi farklı söyleyişlerle karşılık bulur. Sistem metni işler, görüntü analizi yapmaz.

Bu geçiş için ikişer veya daha fazla kelimelik iki ila dört parça yeterlidir. Konuşan ile dinleyenin aynı sahnede karşılıklı konuşması ve değişimden önceki son kelimenin tek bir durağı göstermesi gerekir. İlk parçanın söyleyişi korunur. Sonrasında oyuncu aynı kayıtta tonunu değiştirir. Sözcük zamanları doğrulanmışsa stüdyo yalnızca değişimden sonraki ilk parçanın ses düzeyini en fazla 0,5 dB düzenleyebilir. Ortak kayıtta konuşma sınırı tahminiyse oyuncunun kendi yorumu korunur.

`dinle.html` geçişin hedefini gösterir. `ses-kontrol.html` içinde **Replik içinde duygu değişimi** bölümünden örnek replikleri bütünüyle dinleyebilirsin. Stüdyo, yalnızca doğrulanmış sözcük zamanları doğal duraklarla örtüştüğünde ve ses düzeyleri birbirine yakınsa en fazla 0,65 dB ek düzenleme yapar. Dinleme kartı bu düzenlemenin uygulanıp uygulanmadığını gösterir. Duygunun nasıl duyulduğunu dinleyerek değerlendirmek gerekir.

**Replik sürerken niyet değişimi** için senaryo yazarı, kaynağın desteklediği ilk tonu ve dinleyenin ifadesini birlikte işaretleyebilir. Örneğin “Sonunda beni hatırladın. Öyle demek istemedim.” repliğinde Bora şakayla başlar. İpek’in yüzü düşünce “hatırladın” sözünden sonra gülüşünü bırakır ve ciddileşir. Oyuncu iki cümleyi tek seferde söyler.

| İlk söyleyiş | Dinleyenin ifadesi | Konuşanın devamı |
| --- | --- | --- |
| Şakacı | Yüzü düşer | Gülüşü kaybolur, ciddileşir |
| Israrcı | Ürker | Üstelemeyi bırakıp yatıştırır |
| Mesafeli | Gülümser | Sesine hafif bir sıcaklık gelir |
| Kendinden emin | Anlamadığı yüzünden okunur | Sözcükleri daha belirgin söyler |

Geçiş için `face_reaction.opening` ve `expression` birlikte değerlendirilir. İlk niyet açık değilse genel mimik yönergesi korunur. Konuşan kişinin şaka yapması tek başına bir tepki başlatmaz. Kime hitap ettiği belirsizse, dinleyeni göremiyorsa veya geçiş sözcüğü tekrarlanıyorsa bu yorum atlanır. Kaydedilmiş bölümlerin sesleri değişmez.

**Kısa oyunculuk provası → İkinci Fincan** ile iki geçişi aynı sahnede deneyebilirsin. Çevrimdışı oyunculuk planı için `python3 -B scene_rehearsal.py --scene ikinci-fincan` çalıştır. Sesli provada, geçişin iki yanındaki sözcük zamanları doğrulanmışsa `ses-kontrol.html` içindeki **Ton değişimini dinle** düğmesi o kesiti oynatır. Bu işaret reji hedefini gösterir. Oyuncunun tonu nasıl değiştirdiğini dinleyerek kontrol edebilirsin.

### Sözcük vurgusu

Yeni uyarlamalarda ve sahne provalarında bir önceki soru, cevapta hangi sözcüğün öne çıkacağını değiştirebilir. Örneğin aynı replik üç farklı biçimde oynanabilir.

| Önceki soru | Cevapta amaçlanan vurgu |
| --- | --- |
| Dün beni kim görmedi? | **Ben** seni dün görmedim. |
| Sen dün kimi görmedin? | Ben **seni** dün görmedim. |
| Sen beni ne zaman görmedin? | Ben seni **dün** görmedim. |

Senarist, anlamı belirleyen tek sözcüğü aynı senaryo isteğindeki `focus_word` alanında önerebilir. Sistem belirgin bir düzeltmeye (“Bugün değil, **dün** geldim.”) ve doğrudan soruya öncelik verir. Otomatik eşleştirme kısa Türkçe cümlelerdeki sınırlı kalıpları tanır. Önerilen sözcük replikte aynen bir kez geçmelidir. Özel bir oyunculuk talimatı, söz kesme veya anlatım varsa yeni vurgu eklenmez.

Vurgu, ses modeline oyunculuk yönergesiyle iletilir. Replik metni, oyuncu sesi ve kayıt grupları korunur. Karar `senaryo.json` içinde saklanır ve ara verilen kayıtta yeniden kullanılır. Önceden başlatılan yapımlar kendi ayarlarıyla sürer.

`ses-kontrol.html` içindeki **Sözcük vurgusu** bölümünden konuşmayı bağlamıyla dinleyebilirsin. Ses kaydında sözcüğün zamanı doğrulandıysa **Sözcüğü çevresiyle dinle** düğmesi de görünür. `zamanlama.json` içindeki `word_focus` kaydı, hedef sözcüğü ve varsa son miksteki zamanını gösterir. Oyuncunun vurguyu ne kadar doğal gerçekleştirdiğini dinleyerek değerlendirebilirsin.

### Muhataba göre hitap

Yeni bir eserde senarist kaynakta dayanak bulursa kişinin kime nasıl hitap ettiğini `speech.address` alanına kaydeder. Örneğin Deniz aynı “Sabah gelirim” sözünü arkadaşına rahat, amirine ölçülü söyleyebilir. Can’ın Deniz’e nasıl seslendiği ayrıca değerlendirilir. Bir kitaptaki ilişkiler diğerine taşınmaz.

| Hitap biçimi | Oyunculuk ve kurgu |
| --- | --- |
| Samimi | Söze rahatça girer, son vurguyu yumuşatır. |
| Resmî | Cevabı ölçülü verir, son heceyi netleştirir. |
| Mesafeli | Cevabı bir an tartar, kontrollü bitirir. |
| Şefkatli | Yumuşak başlar, son sözde güven verir. |

Yeni uyarlamalarda ve sahne provalarında `speech.address[].relation`, dinleyenin konuşana göre rolünü belirtir. Senarist yalnızca eserde o anda açıkça bilinen bağları kaydeder. Örneğin Deniz annesine seslenirken `ebeveyn`, annesi Deniz’e seslenirken `evlat` kullanılabilir. Bu iki yön ayrı değerlendirilir. `kardeş`, `eş`, `dost`, `amir` ve `ast` da desteklenir. Boş bırakılan ilişki alanı için ayrıca bir istek yapılmaz.

Deniz “Sabah gelirim” derken dostunun sözünü daha çabuk yakalar, annesine samimi bir cevap verirken son söze daha fazla özen gösterir. Annesiyle mesafeli konuşuyorsa mesafesini korur. İlişki ile hitap uyumluysa sistem o cevaba tek bir oyunculuk yönergesi, durak ve vurgu ayarı seçer. Kayıtlı bağlar aynı seride oyuncunun adı veya lakabıyla izlenir. Bu özellik daha önce kaydedilmiş senaryoların seslendirmesini değiştirmez.

Senarist karakterin o an karşısındakinden kuşkulandığını `direction` içinde “Karşındakinden kuşkulan.” yönergesiyle belirtebilir. Etkisi tek cevapla sınırlıdır. Bir habere veya üçüncü kişiye dair kuşku bu ayarı tetiklemez. Güven kaybı ve barışma kendi kurallarını izler.

İki kişilik sahnede sistem karşılıklı cevapları izler. Daha kalabalık sahnelerde replikte virgülle ayrılmış tek bir ad veya kayıtlı lakap arar. Konuşan üçüncü birine dönerse önceki oyuncuyla arasındaki duraklamaya hitap ayarı uygulanmaz. Tartışma, belirgin duygu, söz kesme ve açık oyunculuk talimatı önceliklidir. Anlatım, iç ses ve aktarılan konuşmalarda hitap etkisi kullanılmaz.

Ayrı konuşma kanalıyla yapılan stüdyo kurgusunda, uygun cevaplarda iki kanaldaki sessizlik denetlenir. Hitap için eklenen bekleme en fazla 135 ms, cümle kenarlarındaki vurgu değişikliği en fazla 0,75 dB’dir. Bu ayar sesin perdesini ve oynatma hızını değiştirmez. `ses-kontrol.html` içindeki **Muhataba göre hitap** bölümünde aynı oyuncunun farklı hitaplarını dinleyebilirsin. Süre gösterilirse kurgu sırasında cevap arasındaki toplam değişimi belirtir.

### Baş başa kalınca

Yeni uyarlamalarda bir karakter, başkaları duyabileceği için sözünü sakınırsa oyuncudan fısıldamadan, son sözü biraz tutarak konuşması istenir. Aynı bölümde, başka bir sahnede bile olsa, aynı kişiye o konuyu açtığında ilk sözü tartarak söylemesi ve sonra rahatlaması istenir. Resmî hitap, kırılmış güven ve özlem gibi belirgin duygular korunur. Sistem karakterin söylemediği bir sırrı dinleyiciye açıklamaz, yeni replik eklemez.

Senaryoda bu geçişi belirtmek için iki repliğe aynı kısa, tarafsız `privacy.topic` değerini ver. Örneğin “yolculuk kararı” yeterli. Bu ad oyunculuk yönergesine eklenmez.

| An | `privacy.event` | `direction` |
| --- | --- | --- |
| Başkalarının yanında konu erteleniyor | `hold` | Başkaları duyabilir. |
| İki kişi yalnız kalıyor ve konuşan aynı konuyu açıyor | `resume` | Baş başasınız. |

Kalabalık dağıldığında `sound_change=normal` kullan. Ortamın sessizleşmesi veya sahnede yalnız iki ses olması baş başa kaldıklarını kanıtlamaz. Etiketsiz bir sahnede de “Bunu herkesin içinde konuşamam” dedikten sonra muhatabı “Şimdi baş başayız. Ne söyleyecektin?” diye sorar ve karakter hemen “Sana yalan söyledim” gibi açık bir cevap verirse geçiş tanınabilir. Bu çıkarım sonraki sahneye taşınmaz.

İki yönerge de seslendirmeye girdiyse ve replikler kayıtla eşleştiyse `ses-kontrol.html` içindeki **Baş başa kalınca** bölümünde iki anı ayrı düğmelerden dinleyebilirsin. `dinle.html` içinde replikler de işaretlenir. Özellik ek ses isteği yapmaz ve önceki kayıtları değiştirmez.

### Güvenin değişimi

Yeni uyarlamalarda sistem her karakterin kime güvendiğini ayrı izler. Deniz, Can’a “Bana yalan söyledin” derse Deniz’in Can’a vereceği ilk uygun cevap temkinli, sonrakiler mesafeli olur. Can’ın hitabı ve Deniz’in diğer kişilerle konuşması korunur.

| Deniz’in Can’a söylediği söz | Sonraki konuşmalarda duyulan değişim |
| --- | --- |
| “Özrünü kabul ediyorum.” | Özür tek başına güveni geri getirmez. |
| “Bu kez sözünü tuttun.” | Deniz’in son vurgusu biraz gevşer. Kaynakta daha güçlü bir işaret gelene kadar temkin sürer. |
| “Sana yeniden güveniyorum.” | İlk uygun cevap ölçülü başlar ve yumuşar. İkinci cevapta Deniz eski ritmine, ardından alıştığı hitaba döner. |
| “Sana artık güvenmiyorum.” | Yumuşama yarıda kesilir. Mesafe yeniden hissedilir. |

Karakterin geçmişte kurduğu yakınlık, güven sarsıldığında saklanır. Güven geri geldikçe dostlar eski sıcaklıklarına dönebilir. Resmî konuşan biri saygılı tavrını korur. Sistem replikleri ve oyuncu seçimini değiştirmez. Ses modeli bu küçük farkları her kayıtta aynı ölçüde duyuramayabilir.

Sistem sınırlı bir Türkçe ifade listesi kullanır. “Bunu benden sakladın” gibi yoruma açık ifadelerde ayrıca senaristin `trust_change` işaretini arar. Bu alan güven kaybında `lost`, toparlanmanın ilk somut işaretinde `repair`, açıkça yeniden güvenildiğinde `restored` değerini alabilir. Tek başına model işareti, soru, alıntı veya belirsiz bir muhatap güven kaydını değiştirmez. Üç veya daha fazla konuşmacı varsa replikte ad ya da kayıtlı lakap gerekir. Üstü kapalı imalar ve bazı uzun cümleler gözden kaçabilir. Açık oyunculuk talimatı, duygu ve söz kesme önceliğini korur.

Kararlar bölüm kaydında saklanır. Uzun senaryolarda önceki sahnelerin durumu sonraki sahneyi yazan modele iletilir. Normal üretimde tamamlanan MP3’ün bölüm notu aynı serinin hemen sonraki bölümüne aktarılır. Bölüm atlanırsa aktarım yapılmaz. Önizleme ve bağımsız denemeler serinin durumunu güncellemez. Önceden kaydedilmiş senaryoların oyunculuk kararları korunur. Ek model isteği gerekmez.

Stüdyo çıktısındaki `ses-kontrol.html` dosyasında **Güvenin değişimi** başlığı görünürse dönüm noktasını ve ardından gelen örnekleri sırayla dinleyebilirsin. `dinle.html` içinde ilgili replikler de işaretlenir.

### Yakınlık ses tonuna nasıl yansır?

Deniz, Can’a önce mesafeli konuşuyor olsun. “Sana güveniyorum” dediğinde, oyunculuk talimatı izin veriyorsa son vurgusu biraz yumuşar. Başka bir sahnede “Beni hiç yalnız bırakmadın” diyerek Can’ın desteğini de kabul ederse artık “Sabah gelirim” gibi sıradan bir cevaba daha rahat girer. Aynı sözü tekrarlamak veya sahne sayısının artması bu geçişi sağlamaz. Can’ın Deniz’e ne kadar yakın hissettiği ayrıca izlenir.

“Aramıza biraz mesafe koymak istiyorum” gibi doğrudan bir söz, daha önce samimi konuşan kişinin de tonunu ölçülü hâle getirebilir. Kırgınlık, güven kaybı, gizlenen duygu ve belirgin oyunculuk talimatları önceliklidir. Resmî hitap, oyuncunun sesi ve replikler korunur. Sistem sınırlı Türkçe kalıpları ve doğrulanmış duygusal tepkileri kullanır. Dolaylı anlatılan değişimleri kaçırabilir.

Yeni üretimlerde **Güvenin değişimi** altında **İlk yumuşama**, **Yerleşen yakınlık** ve **Mesafe koyma** örneklerini dinleyebilirsin. Her etiket yalnızca seslendirme talimatına giren ve stüdyoda eşleşen bir cevap için gösterilir. İlişki aynı serinin hemen sonraki bölümüne tamamlanmış bölüm notuyla aktarılır. Eski kayıtlar değişmez ve ek ses isteği yapılmaz.

### Duygu değişirken karakterin sesi

Yeni kitaplarda oyuncu korkuyu nefesiyle, öfkeyi vurguyla, şaşkınlığı ilk sözcükte hissettirmeye yönlendirilir. Birinin korktuğundan söz etmek bu yönergeyi tek başına tetiklemez. Oyuncunun çekindiği, irkildiği veya kuşkusunu belli ettiği replikler normal sesini öğrenmek için kullanılmaz. Yarım kalan işlerde kayıtlı yönergeler korunur.

Stüdyo önce karakterin seri veya bölüm içindeki sesini esas alır. Kısa sahnelerde yeterli örnek yoksa aynı kişinin yakınındaki tek bir sakin repliği yalnız o sahnede karşılaştırma için kullanabilir. Bunun için konuşma sınırlarının belirli olması ve başka bir karakterle karışma şüphesi bulunmaması gerekir. Bu geçici karşılaştırmada her frekans bandı en fazla 0,85 dB değişir. Ses perdesine müdahale edilmez. Ölçüm iyileşmezse özgün kayıt korunur.

`kontrol.json` içindeki `voice_matching.scene_pairs` alanında ayarlanan repliği ve karşılaştırılan repliği görebilirsin. Bu işlem ek ses isteği göndermez. Ses modelinin her duyguyu aynı başarıyla oynaması garanti edilemez.

### Sözün altındaki duygu

Yeni kitaplarda ek ayar gerekmez. Örneğin Deniz, “Ben gayet iyiyim” dediğinde sözleri tek başına gizli bir duygu sayılmaz. Hemen önce korktuğunu biliyorsak ilk söze çekinerek girebilir. Az önce üzüldüyse cümlenin sonunu hafifçe yumuşatabilir. Rahatladığında veya içten konuşacağı belirtildiğinde bu yorum eklenmez.

Senarist kaynağa dayanarak yalnız ilgili replikte `subtext` işareti kullanabilir. Oyuncuya kısa bir yönerge gider. Replik, oyuncu ve ses kimliği korunur.

| İşaret | Oyunculuk örneği |
| --- | --- |
| `fear` | Korkusunu gizler. Tutuk biri ilk sözde çekinir, keskin konuşan biri ilk vurguyu yumuşatır. |
| `worry` | Karşısındakine güven vermeye çalışırken kısa bir tereddüt duyulur. |
| `sorrow` | Kırgınlığını veya üzüntüsünü saklarken sesindeki değişim kısa bir vurguda duyulabilir. |
| `anger` | Öfkesini tutarken bir vurgusu sertleşip hemen yumuşayabilir. Oyuncunun öfkelendiğindeki konuşma alışkanlığı korunur. |
| `shame` | Mahcubiyetini örterken kısa bir çekingenlikten sonra kendini toparlar. |
| `jealousy` | Nezaketini korur, son sözde gülümsemesi bir an donar. |
| `deception` | Bilerek yanıltan kişi, duruma göre sakinliğini korumaya çalışır veya kısa bir tereddüt yaşar. Bu söz bilgi ve güven kayıtlarını değiştirmez. |

**Gerçeği saklayan karakter.** Yeni kısa öykülerde ve uzun bölümlerde senarist, kaynakta bilerek yanıltma açıkça görülüyorsa `subtext=deception` ile birlikte bir konuşma biçimi seçebilir. Karakterin gözünü kaçırması, kaygılı olması veya “Bilmiyorum” demesi tek başına yeterli değildir. Bilmezden gelme sahnesinde kişinin o bilgiyi önceden edindiği de doğrulanır.

- `deception_tone=composed` seçildiğinde karakter ilk sözlerini biraz fazla ölçülü söyler, sonra kendi ritmine döner. Bu yorum için ek durak konmaz.
- `deception_tone=hesitant` seçildiğinde karakter ilk kısa düşünceden sonra bir an tereddüt eder ve toparlanır. Uygun bir ayrım yoksa tereddüdü söze girerken oynar. Stüdyo, ancak kelime zamanlarıyla doğrulanmış temiz bir arayı en fazla 60 ms uzatır. Eklemeyle toplam 245 ms aşılmaz, daha uzun doğal duraklar korunur.

Bu iki yorum doğrudan konuşmada, muhatap belli olduğunda uygulanır. Yönerge ses kaydına sığmamışsa stüdyo bu etkiyi sonradan eklemez. Aynı oyuncunun iki farklı yorumu `ses-kontrol.html` içinde ayrı ayrı dinlenebilir. Eski kayıtlar kendi yönergeleriyle sürdürülür.

Örneğin Deniz az önce üzülmüşse “İyiyim, merak etme” derken ilk sözün sonunda sesi hafifçe kırılabilir. Devamında karşısındakine güven vermek için toparlanır. Cümle “Merak etme, iyiyim” şeklindeyse ilk sözleri güvenle söylemesi ve üzüntüsünü son vurguda kısaca hissettirmesi istenir. Bu sıra farkı korku, kaygı, öfke ve mahcubiyette de dikkate alınır. Deniz rahatladıysa veya senaryo içten konuşmasını istiyorsa bu yorum eklenmez.

**Kırgınlığını saklayan karakter.** Yeni uyarlamalarda biri kırıcı bir söz söylediğinde, karşısındaki kişinin incindiğine dair bir işaret aranır. Aynı konuşmada hemen ardından “İyi misin?” veya “Seni kırdım mı?” diye sorulursa kısa bir “İyiyim” ya da “Hayır, kırılmadım” cevabı bu bağlamda yorumlanabilir. Kendini savunan karakterin ilk vurgusu sertleşebilir. Çekingen biri söze biraz zor başlayabilir. Karşısındakini yatıştırmak isteyen kişi ise hızla toparlanıp güven verir. Senarist, kaynak metinde açık bir dayanak gördüğünde doğrudan kırgınlığı gizleme yönergesi de verebilir.

Kırgınlığın ardından gelen bu kısa cevaplarda uygun bir sessizlik varsa oyuncunun tavrına göre 55–90 ms eklenebilir. `ses-kontrol.html` sayfasındaki dinleme örneği, yeterince yakınsa kırıcı sözü de içerir. Dinlerken karakterin sesindeki kısa değişimi ve kendi tonuna dönüşünü birlikte değerlendirebilirsin.

Sistem yalnızca kısa bir aralıktaki aynı karakterin duygusundan ve sınırlı sayıdaki Türkçe ifadeden çıkarım yapar. Kıskançlık ve yanıltma için senaryo işareti veya açık oyunculuk talimatı aranır. Anlatım, iç ses, alıntı ve aktarılan olaylar bu yorumun dışında kalır. Senarist gizli niyeti kaçırabilir veya yanlış yorumlayabilir.

Stüdyo, uygun sessizliklerde cevaba biraz daha zaman bırakabilir. Ölçülebilen konuşma parçalarında vurgu değişimi en çok 0,7 dB olur. Kayıt hızı ve ses perdesi bu işlemde değişmez. `ses-kontrol.html` içindeki **Sözün altındaki duygu** bölümünde örnekleri, mümkünse önceki sözle birlikte dinleyebilirsin. `dinle.html` içinde de ilgili anlar işaretlenir. Ek model çağrısı yapılmaz. Yarım kalan kayıtlar kendi yönergeleriyle sürer.

**Replik içinde kısa tereddüt.** Yeni uyarlamalarda karakter korkusunu saklarken “İyiyim, sen merak etme.” diyorsa ilk düşüncenin ardından kısa bir tereddüt duyulabilir. Kırgınlığını veya kıskançlığını saklayan birinin sesi son düşünceye geçerken değişebilir. “İyiyim” sözü tek başına böyle bir yorum için yeterli olmaz. Oyuncunun kayıtlı korku tepkisi süreyi ve vurguyu etkiler. Başka bir karakter aynı sözü farklı söyleyebilir.

Stüdyo, bu yorum için cevabın başına ikinci bir bekleme eklemez. Repliğin içinde iki kanalda da sessiz bir boşluk arar. Kelime zamanları varsa durak bunlarla eşleşmelidir. Ortak kayıtta konuşanların sınırı tahmin edilmişse kelime zamanları olmadan düzenleme yapılmaz. Uygun boşluk 150–299 ms arasındaysa stüdyo 50–135 ms ekleyebilir. Uzun duraklara, üst üste konuşmalara ve efekt için ayrılmış aralara dokunmaz. Tereddüt için yeni kelime veya yapay nefes eklenmez.

`ses-kontrol.html` sayfasında **Sözün altındaki duygu** bölümünde örneği dinleyebilir ve eklenen süreyi görebilirsin. `zamanlama.json` içinde `hesitation.after_word` duraktan önce kaç sözcük olduğunu, `start_ms` repliğin başına göre durağın yerini, `added_ms` eklenen süreyi, `duration_ms` ise son durak uzunluğunu gösterir.

### Sahne boyunca oyunculuk

Yeni diyalog kayıtlarında sistem, aynı sahnede iki oyuncunun birbirine nasıl cevap verdiğini izler. Örneğin bir oyuncunun merakı kaygıya dönüyorsa sesini aniden değiştirmek yerine kaygıyı son söze taşımasını ister. Bu kararları reji notlarından çıkarır. Söylenen cümleleri ve seçilen oyuncuları değiştirmez. Belirgin bir zaman atlamasında, yeni sahnede veya konuşma ortağı değiştiğinde önceki duyguyu taşımaz.

Ortak kayıt destekleniyorsa kısa soru ve cevabı mümkün olduğunca aynı kayda alır. Bir kayıtta en fazla altı replik ve 450 karakter bulunur. Müzik, efekt veya özel bekleme isteyen yerlerde kısa soru için ek süre tanımaz. Ayrı kayda düşen bir replikte aynı oyunculuk yönergesi korunur. Yarım kalan eski üretimlerde onaylanmış kayıtların sırası değişmez.

Stüdyoda `ses-kontrol.html` içindeki **Sahne boyunca oyunculuk** bölümünden aynı karakterin iki konuşmasını karşılaştırabilirsin. Sınırları belirgin, en az dört sözcüklü iki repliğin kuru sesinde dört yarım ton veya daha büyük fark varsa yeniden dinleme için işaretlenir. Bu işaret tek başına hatalı ses anlamına gelmez ve yeni ses isteği başlatmaz.

Daha önce üretilmiş bir bölümü kendi oyuncu kayıtlarıyla yeniden mikslemek için **Radyo stüdyosu** içindeki **Eski kayıt için güncel oda takibini kullan** seçeneğini açabilirsin. Komut satırındaki karşılığı `--refresh-rooms`. Kuru oyuncu kaydı mevcutsa eksik oda takibini ekler. Eski senaryoyu veya oyuncuların seslendirmesini değiştirmez.

### Karakterin temposu, soluğu ve vurgusu

Yeni oyunlarda her karakterin `speech` kartı aynı seri boyunca saklanır. Oyuncu sırası değişse veya karakter bilinen bir lakapla geri dönse bile mevcut tercihler korunur. Başka bir eserde aynı adı ya da sesi kullanan kişi kendi kartıyla başlar.

| Özellik | Seçenekler | Etkisi |
| --- | --- | --- |
| `pace` | ölçülü, akıcı, atik | Sakin repliklerde oyuncunun konuşma hızına yön verir. |
| `breath` | kısa, rahat, bağlı | Uzun bir sözde doğal düşünce geçişini ve uygun nefes aralığını belirler. |
| `emphasis` | yumuşak, net, ritmik | Sözcüğün nasıl öne çıkarılacağını belirler. Senaryodaki anlam odağı korunur. |

Senaryo yazarı kalıcı alışkanlıkları metindeki tekrarlanan ipuçlarından çıkarır. Dayanak bulamadığı alanlar boş kalabilir. Bir karakterin yalnızca bir sahnede telaşlanması, sonraki bölümlerde de hızlı konuşmasına yol açmaz. Özellikle belirtilmiş duygu, durak, fısıltı ve fiziksel hareket önceliklidir. Miks sırasında mevcut bir sessizlik iki kanalda da doğrulanırsa uzun cümledeki nefes arası en fazla 105 ms uzayabilir. Konuşma hızlandırılmaz ve yapay nefes eklenmez.

En az üç farklı, sakin ve tek başına kaydedilmiş replikte birbirine yakın hız ölçülürse serinin ses profiline bir referans kaydedilebilir. Hesaplama tahmini hece sayısını konuşma süresine böler. Karakter, ses ve model aynı kaldığı sürece açık tempo tercihi olmayan rollerde bu değer yol gösterir. Bu durumda 4,5 hece/sn altı ölçülü, 6,3 üstü atik, arası akıcı kabul edilir. Bunlar uygulamanın başlangıç ayarlarıdır. Bölümde en az üç uygun örnek varsa seri hızından yüzde 25'i aşan fark dinleme sayfasında işaretlenir. Bu fark tek başına seslendirmeyi tekrarlatmaz.

**Kısa oyunculuk provası → Konser Kuyruğu** ile Selin ve Cem'in altı repliğini karşılaştırabilirsin. Canlı prova mevcut ses ve kelime kontrolü kotasını kullanır. Çevrimdışı planı görmek için `python3 -B scene_rehearsal.py --scene konser-kuyrugu` çalıştır. `ses-kontrol.html` içindeki **Karakterlerin konuşma alışkanlıkları** bölümü tercihleri, örnek replikleri ve yeterli veri olduğunda hız ölçümlerini gösterir.

**Kâğıt hışırtısı** için reji notuna ayrı bir cümle olarak “Biletleri göster.”, “Mektubu göster.” veya “Kâğıdı göster.” yazılabilir. Stüdyo hareketi oyuncunun sözüne yakın bir duraklamaya yerleştirmeye çalışır. Bir bilet satın aldığını söylemek, dijital bilet göstermek veya geçmişteki bir olayı anlatmak bu efekti tetiklemez.

**Ortak kayıtta konuşmacı değişimi** için mekânlı sahnelerde kelime zamanlarıyla ses birlikte incelenir. Tahmin edilen replik sınırı bir sözcüğün içine denk geliyorsa stüdyo, her konuşmacı değişiminde iki kelime arasında tek bir belirgin sessizlik arar. Bütün geçişler doğrulanırsa analiz sınırlarını o aralara taşır. Oyuncunun cümle ortasındaki tereddüdü karşı tarafa geçmez. Bu işlem ses kaydını kesmez ve elle belirlenmiş sınırları değiştirmez.

### İlk tepki ve toparlanma

Yeni uyarlamalarda oyuncu duyduğuna şaşırıyor, gülüşünü tutuyor veya cevabı tartıyorsa sistem repliğin ilk kısa kısmını ayırır. Örneğin “Annem mi? O kadar yolu nasıl geldi?” sözünde şaşkınlığı ilk soruda duyurup ikinci soruda kendi sesine dönmesini ister. Bu ayar var olan oyunculuk notunun yerini alır. Metin, ses modeli ve oyuncu aynı kalır. Oyuncunun yarım kalan soluğunun üstüne bir nefes efekti eklenmez.

Bu yorum için karşılıklı konuşma, kaynağın desteklediği bir tepki ve doğal bir cümle sınırı gerekir. Kısa cevaplarda, alıntıda, telefon konuşmasında, araya girişte ve belirsiz hitapta mevcut okuma korunur. Eski bölümlerin kayıtları yeniden üretilmez.

**Kısa oyunculuk provası → Perde Açılmadan** iki oyuncunun altı repliğini tek kayıtta dener. Önce kotasız planı görmek için `python3 -B scene_rehearsal.py --scene perde-acilmadan` çalıştırabilirsin. Sesli provada `ses-kontrol.html` içindeki **İlk tepki ve toparlanma** bölümünde önceki sözü ve cevabı birlikte dinleyebilirsin. Kelime zamanları doğrulandıysa **Geçişi tekrar dinle** düğmesiyle cevabın devamına dönebilirsin. Raporda oyuncuya verilen yönerge gösterilir. Duygunun kayda nasıl yansıdığını dinleyerek değerlendirmek gerekir.

### Duygu değiştiğinde oyuncunun sesini koruma

Yeni diyaloglarda oyuncuya kendi ses aralığında kalması ve duyguyu vurguyla taşıması hatırlatılır. Bu not yalnızca yer varsa eklenir. Oyuncu kartı, telaffuz ve özel sahne yönergeleri korunur. Kayıt tekrar tek başına alındığında da aynı yönerge kullanılır.

Stüdyo, sahne akışı kaydedilmiş yapımlarda iki kişinin beş replik boyunca sırayla konuştuğu kısımları inceler. İlk oyuncu ayrı bir kayıtta yeniden söze girdiğinde aynı odadaki önceki iki sözü birbiriyle uyuşuyorsa geçici bir karşılaştırma yapılır. İki oyuncunun seslerinin ayırt edilebilmesi ve tahmini replik sınırlarında yeterli sessizlik bulunması gerekir. Bir seri profili varsa yerel ölçümlerin onunla da uyuşması gerekir. Bu örnekler oyuncunun kalıcı ses profiline eklenmez.

Tek bir sözcüğün vurgusu veya yalnızca perde değişikliği düzeltme başlatmaz. Hem ses rengi hem konuşma aralığı belirgin biçimde değişmişse stüdyo, cümlenin iniş çıkışlarını koruyarak en fazla 1,35 yarım ton ve frekans bandı başına en fazla 1,5 dB düzeltme dener. Sonucu tekrar ölçer. Perde ayarı denetimi geçmezse yalnızca tını düzeltmesini sınar. O da uygun olmazsa kaynak sesi korur. Konuşmacı modeli yoksa veya iki ses karışıyorsa bu işlem atlanır. Bunun için ek seslendirme isteği yapılmaz.

Prova için **Kapıdaki Çizgi (iki kayıt)** seçilebilir. `ses-kontrol.html` içinde **Sahne boyunca oyunculuk** bölümünde aynı oyuncunun iki sözünü dinle. `kontrol.json` içindeki `register_matches` uygulanan düzeltmeleri gösterir. `anchors` karşılaştırılan replikleri, `semitones` perde değişimini, `eq_db` frekans bantlarındaki ayarları gösterir. Bunlar oyuncu kimliğinin kesin doğrulandığı anlamına gelmez.

### Karşısındaki ne sezdi?

**Kısa oyunculuk provası** için GitHub Actions içinde aynı adlı iş akışını aç, ana dalı ve **Prova sahnesi** alanından istediğin sahneyi seç. Her prova iki karakter ve altı replikten oluşur. Kayıtlı kitaplara, seri kadrolarına ve üretim sırasına dokunulmaz.

- **Kapıdaki** varsayılan gerilim sahnesidir. İki kardeşin aynı kapı vuruşuna farklı tepki vermesini, Murat’ın korkusunu gizlemesini ve Ece’nin bunu sezmesini sınar.
- **Boş Sandalye** bir aile dramıdır. Duru, annesinin cüzdanında ağabeyi Emre'nin ilk konserine ait bir bilet bulur. İlk replikten önce kâğıt hışırtısını, Emre'nin itirazındaki kırgınlığı ve gerçeği öğrendikten sonra bileti nasıl istediğini dinleyebilirsin. Kardeşlerin sesleri aynı kalırken duyguları değişmeli.

- **Anahtar** sahnesinde Murat’ın kaçamak cevabını, Ece’nin kuşkusunu ve Murat’ın kendini toparlamasını dinleyebilirsin.
- **İmza** sahnesinde Murat’ın “Bilmiyorum” derken verdiği küçük arayı, Ece’nin teslim fişini sorma biçimini ve imza gösterildikten sonra Murat’ın “Peki” derken savunmayı bırakmasını karşılaştır.
- **Dükkân** sahnesinde Ece’nin Murat’a güveni yeniden oluşuyor. “Sana yeniden güveniyorum” dedikten sonra “Anahtar çekmecede” cevabının başındaki temkini ve son replikte çayla simitten söz ederken geri gelen sıcaklığı dinle.
- **Son Tren** sahnesinde Murat’ın kalabalık peronda “Burada olmaz, Ece” derken sözünü nasıl tuttuğunu ve tren gittikten sonra “Sen kal deseydin, o bileti hiç almazdım” derken nasıl açıldığını karşılaştır.
- **Kabul Mektubu** sahnesinde Ece “O mektubu ben yırttım” dediğinde Murat’ın bunu kavraması için geçen süreyi ve “Sen mi yırttın?” derken ilk kelimeyi nasıl bulduğunu dinle.
- **Tezgâh** sahnesinde Ece atölyeyi sattığını söylüyor. Murat susunca “Keşke önce seninle konuşsaydım” derken sesindeki pişmanlığı, Murat kırıldığını söyleyince kiradan nasıl söz ettiğini dinle.
- **Hesap** sahnesinde Ece “Bu sözün beni kırdı” diyor. Murat’ın ilk çıkışıyla parayı yeniden sorduğu anı karşılaştır. Hâlâ kızgın olmasına rağmen sesini nasıl dizginlediğine dikkat et.
- **Limon** sahnesinde Murat tartışmanın ardından çay teklif ediyor. Ece “Az olsun” deyince Murat’ın limondan söz ederken nasıl geri çekildiğini, ardından Ece’nin “Sen de otur, beraber içelim” derken sesindeki değişimi dinle.
- **İki Kişilik** sahnesinde Murat son otobüsteki yerleri anlatırken Ece sabırsızlanıyor. “İyi de tek koltuğa nasıl sığacağız?” derken ilk vurgusuna ve Murat’ın son hecesini bekleyip beklemediğine dikkat et.
- **İlan** sahnesinde Ece “Beni seçtiler!” derken sevinçli. Murat’ın yüzü düşünce aynı repliğin devamında yavaşlayıp sesini yumuşatıyor. Dinlerken değişimin “seçtiler” sözünden sonra başlayıp başlamadığına dikkat et.
- **Portre** sahnesinde Murat, Ece’nin defterindeki çizimi fark eder. Ece “Seni çizdim” derken gözlerini kaçırır. İlk iki sözcükteki çekingenliği ve koltuktan bahsederken kendi ritmine dönüp dönmediğini dinle.
- **Atkı** sahnesinde Murat “Ben sana…” diye başlayıp söyleyeceğinden vazgeçiyor. “Bu atkı” derken duyulan tereddüdü ve Ece’nin ona nasıl zaman tanıdığını dinle.
- **Makbuz** sahnesinde Murat, Ece’ye hazırladığı sürprizi saklıyor. “Mavi dosyada” derken korumaya çalıştığı sakinliği, “O mu?” sorusunun ardından gelen kısa tereddüdü ve hediyeyi açıkladığında sesinin nasıl rahatladığını karşılaştır.
- **Köprü** sahnesinde Ece iki kez “Anlıyorum” diyor. İlkinde vapuru kaçıran Murat’ı dinliyor. İkincisinde Murat, Ece’nin kapalı olduğunu bildiği köprüden geçtiğini söylüyor. Ece’nin ikinci cevabındaki son vurguyu ilkiyle karşılaştır.
- **Mavi Zarf** sahnesinde Murat, zarfın bütün gece cebinde olduğunu söylüyor. Ece “Anlıyorum” deyip tren yolculuğunu dinliyor. Zarfı masasında gördüğünü sorusuyla açığa vururken tonunun nasıl değiştiğine ve Murat’ın cevabına dikkat et.
- **Mektup** sahnesinde Murat’ın “Yine bankadan mı?” sorusuyla “Babamdan mı?” sorusunu karşılaştır. Yalnızca ikincisinde cevap öncesi hafif bir soluk ve ilk sözde şaşkınlık istenir.
- **Çay** sahnesinin dördüncü repliğinde Cem, Selin’e bir şey anlatacakken kendini durdurur. “Neyse” ile gündelik tonuna döner. Selin’in “Çay bekler. Seni dinliyorum.” cevabında ilk sözdeki hafif kaygının yerini güven veren bir tona bırakmasını dinle.

- **İlk Tren** sahnesinde Kerem kabul haberini verir ve sabah yola çıkacağını söyler. Elif’in “Senin adına çok sevindim” sözünde tebrikin sıcaklığını ve son kelimede duyulabilecek burukluğu dinle.
- **Peron** sahnesinde aynı iki oyuncu vedalaşır. Elif’in “Sana bir şey söyleyecektim…” sözünden “Hoşça kal, Kerem”e nasıl geçtiğini, sonra Kerem’in yalnızca “Kendine iyi bak, Elif” derken kendini nasıl tuttuğunu dinle.
- **Yıllar Sonra** sahnesinde Elif ve Kerem on yıl sonra istasyonda karşılaşır. Elif’in Kerem’i tanıdığı anı, sesini özlediğini söyleyişini ve atkıdan söz açıldıktan sonra gelen sitemi dinle.
- **Bir Cümle** aynı karşılaşmanın devamı. Kerem önce Elif’i yıllarca beklettiğini kabul eder. Elif istasyonda beklediği günleri anlatınca Kerem özür diler. “Ben…” derken nasıl duraksadığını ve Elif’in yanıtından önceki sessizliği dinle.
- **Bu Kez Ben** sahnesinde Kerem özür diler. Elif’in “Seni affetmek istiyorum” derken sesinin nasıl yumuşadığını, “ama hâlâ kırgınım” derken kendini nasıl topladığını ve Kerem’in cevaptan önce ne kadar beklediğini dinle.
- **İki Bardak** sahnesinde Elif, “İki bardak çıkarmıştım” der. Kerem’in kalmaya ne zaman karar verdiğini dinle. **Kısa oyunculuk provası** altında bu sahne seçilebilir.
- **Ayın Kaçı** sahnesinde Kerem’in “Niye kızıyorsun?” diye sorduğu anı, Elif’in doğum gününü hatırladıktan sonraki son yanıtıyla karşılaştır. İki ses de aynı ortak kayıtta üretilir.
- **Üst Rafta** sahnesinde Elif’in “Sana kırıldım” sözünden çay teklifine, Kerem’in mahcup cevabından şekerin yerini tarif edişine geçişi dinle.
- **Son Otobüs** sahnesinde Kerem’in üç cevabını karşılaştır. Elif’in hüznüne biraz zaman tanır, otobüs kalkarken sözü çabuk alır, sevinci duyunca sesi canlanır.
- **İlk Bilet** sahnesinde Elif’in haberi nasıl verdiğini, afişleri anlatırken heyecanının nasıl arttığını ve babasından söz ederken “onun” kelimesine nasıl ağırlık verdiğini dinle.
- **Fener** sahnesinde Elif’in ışığı görünce heyecanlanmasını ve babasının teknesini tanıyınca rahatlamasını dinle. “Vardığımızda” sözcüğünden sonra bir nefeslik yer var mı? Kerem kendi ritmini koruyor mu?
- **İki Çay** sahnesinde Elif “Bizim her zamanki…” derken sözü Kerem’e bırakıyor. Kerem’in “…iki çay, bir simit” diye devam ederken Elif’in son hecesini bekleyip kendi ses rengini koruyup korumadığını dinle.
- **Papyon** sahnesinde Elif eski konser fotoğrafını bulunca içten gülümsüyor. Papyonu sorarken sesine bir an tebessüm karışıyor. Son replikte Kerem’in gülmemek için kendini tutarken kelimeleri net bitirip bitirmediğini dinle.
- **Zarf** sahnesinde Elif “Dur, zarfı çekmeceye bıraktım. Çıkarken almayı unutma.” diyor. Kapının “bıraktım”dan sonra bir kez çalmasını ve Elif’in kısa bir an dinleyip yeniden Kerem’e yönelmesini dinle. `python3 -B scene_rehearsal.py --scene zarf` yalnızca oyunculuk planını gösterir.
- **Koridorun Ucunda** sahnesinde Elif, “Annem giderken elimi tuttu. Bırakmak istemedi.” diyor. “Tuttu”dan sonra soldan gelen asansör zilini dinleyip Kerem’e dönerken kaygısını koruması isteniyor. Altı repliğin planını kota kullanmadan görmek için `python3 -B scene_rehearsal.py --scene koridorun-ucunda` komutunu çalıştırabilirsin.
- **Gece Misafiri** sahnesinde Kerem “Sen otur.” dedikten sonra kapı çalıyor. Kerem sakin kalıp “Ben bakarım.” diye devam ediyor. Elif’in “Dur, önce kim olduğunu sor.” sözündeki ürpertiyi duyunca “Tamam.” sözcüğüne yumuşak giriyor. “Buradan sorarım.” derken kendi doğal tonuna dönüyor. Oyunculuk planını kota kullanmadan görmek için `python3 -B scene_rehearsal.py --scene gece-misafiri` komutunu çalıştırabilirsin. GitHub Actions’ta **Kısa oyunculuk provası → Gece Misafiri** ses ve kelime kontrolü kotası kullanır.
- **Kıyı Feneri** sahnesinde Kerem kendi korkusunu saklayarak Elif’i yatıştırır. **Son Masa** sahnesinde Elif önce işlerin iyi gideceğinden söz eder. Kerem itiraz edince babalarının müşterileriyle vedalaşmayı gündeme getirir. **Son Dilim** sahnesinde bir soru geçiştirilir, ısrar karşılıklı şakaya dönüşür. Üçünü de **Kısa oyunculuk provası** menüsünde bulabilirsin. Yalnızca planı görmek için `python3 -B scene_rehearsal.py --scene son-masa` komutunu kullan. Diğer iki sahnenin adı `kiyi-feneri` ve `son-dilim`. Sesli prova mevcut API kotasını kullanır.
- **Tanıdık Ses** ve **Kapıdaki Gölge** aynı üç replikle başlar. Kerem’in güvencesinden sonra Elif’in beşinci repliğini karşılaştır. İlkinde Elif kapıyı çalanı tanır. İkincisinde kapı hâlâ zorlanır. Planları çevrimdışı görmek için `python3 -B scene_rehearsal.py --scene tanidik-ses` ve `python3 -B scene_rehearsal.py --scene kapidaki-golge` komutlarını kullanabilirsin. İkisi de **Kısa oyunculuk provası** menüsündedir.
- **Düğme** sahnesinde Elif ve Kerem aynı kapının üç ayrı kez çalındığını duyuyor. Elif’in ilk irkilmeden sabırsızlığa, ardından hafif bir siteme geçişini Kerem’in giderek sakinleşen cevaplarıyla karşılaştır. `python3 -B scene_rehearsal.py --scene dugme` ile kota kullanmadan altı repliğin oyunculuk planını inceleyebilirsin.
- **İki Bilet** sahnesinde Elif “dakikan” derken paltosunu giyiyor. Kerem “aşağıda” derken bağcığını bağlamak için eğiliyor ve cevabını bitirmeden doğruluyor. `python3 -B scene_rehearsal.py --scene iki-bilet` ile ses üretmeden altı repliğin planını görebilirsin.
- **Son Basamak** sahnesinde Kerem bağcığına eğilmişken Elif “Ne oldu, yine mi çözüldü?” diye soruyor. Kerem’in “Bu sefer çift düğüm” derken nasıl doğrulduğunu dinle. `python3 -B scene_rehearsal.py --scene son-basamak` ile ses üretmeden prova planını inceleyebilirsin.
- **Yedek Anahtar** hafif komedi provasıdır. Elif anahtarı soldaki cam masaya bırakır, Kerem alıp cebine koyar. Son cevapta kısa bir tereddüt için yer varsa Kerem’in soluğunu dinle. `python3 -B scene_rehearsal.py --scene yedek-anahtar` yalnızca planı gösterir. GitHub’daki oyunculuk provası ise ses ve kelime kontrolü kotasını kullanır.
- **Son Sıra** provasında Elif’in “Bu tiyatroyu kurtarmanın tek yolu…” sözünü Kerem “…salonu doldurmak” diye tamamlar. Son iki replikte Kerem heyecanla söze girer, Elif son hecesini duyurup dinlemeye geçer. `python3 -B scene_rehearsal.py --scene son-sira` altı repliğin oyunculuk planını çevrimdışı gösterir. Sesli prova için GitHub Actions’ta **Kısa oyunculuk provası** içinden **Son Sıra** seçilebilir. Bu seçenek bir ortak ses kaydı ve kelime denetimi için kota kullanır.
- **Tören** provasında Kerem kürsüye çıkmadan önce elindeki kâğıdın alışveriş listesi olduğunu fark eder. Elif’in soğanı hatırlattığı anı ve Kerem’in gülüşünü bastırıp son kelimeleri ciddi bir tonla söyleyişini dinle. `python3 -B scene_rehearsal.py --scene toren` ses üretmeden oyunculuk planını gösterir.

**Gülümseme ve tutulan gülüş** yeni kısa ve uzun uyarlamalarda otomatik çalışır. Kaynakta konuşanın ifadesi belirginse senarist `smile_hint` alanında içten gülümseme için `warm`, istemsiz tebessüm için `fleeting`, gülüşü tutma için `held` seçebilir. Ölçülü konuşan veya kuru mizahı olan karakterlerde oyuncudan daha hafif bir ifade istenir. Aynı sahnede bir oyuncuya aynı ifade en fazla bir kez verilir. Özel duygu, nefes ve dinleme yönergeleri önceliklidir.

Sistem repliği korur ve ayrı bir kahkaha efekti eklemez. `zamanlama.json` içindeki `smile_reading` hangi yönergenin oyuncuya iletildiğini gösterir. Sonucu **ses-kontrol.html → Gülümseme ve tutulan gülüş** kartından dinle. Karşılıklı konuşmalarda **Önceki sözle dinle** düğmesi aynı sahnedeki kısa soruyu veya yorumu da çalar. Eski üretimler kayıtlı ayarlarıyla devam eder.

**Karşılıklı gülümseme ve şakalaşma** yeni eserlerde ve provalarda sahne başına en fazla bir kez kullanılabilir. Kaynakta karşılıklı bir an varsa senarist ilk oyuncuya `smile_hint`, hemen ardından yanıt verene `smile_exchange` yazar. İlk oyuncunun son seslendirme yönergesinde gülümseme kalmadıysa ikinci oyuncu da buna tepki vermez. Muhatap belirsizse, araya başka bir ses girerse veya güçlü bir duygu öne çıkarsa bu geçiş atlanır.

| Yanıt | Oyuncunun yorumu |
| --- | --- |
| `share` | Karşısındakinin gülümsemesini duyunca cevabın ortasında sesi ısınır. |
| `banter` | Sakin başlar, son vurguda şakaya karşılık verir. Kuru mizahı olan kişi daha ölçülü oynar. |
| `compose` | İlk vurguda gülüşünü bastırır, sesini kısmadan ciddi tonuna döner. |

Ortak kayıt destekleniyorsa ve ek istek gerekmiyorsa sistem iki repliği aynı kayda almayı dener. Stüdyo, sıcak bir karşılığa şakadan daha fazla zaman tanır. Yalnızca iki kanalda da doğrulanan sessizliği en fazla 110 ms kısaltabilir. Tutulan gülüşteki nefesi ve doğal beklemeyi korur. `zamanlama.json` içindeki `smile_timing` ölçülen arayı ve varsa değişikliği gösterir. Oyuncunun bunu nasıl seslendirdiğini **Önceki sözle dinle** düğmesiyle kontrol edebilirsin.

**Cümle içindeki ritim** kısa ve uzun uyarlamalarda otomatik çalışır. İki düşünceli bir replikte senarist
önemli haber için `phrase_intent=reveal`, artan heyecan için `excited`, ikna için `persuade` seçebilir.
İkna gerekçesinde vurgulanacak kelime `focus_word` ile bir kez işaretlenir. Yazılı replik olduğu gibi okunur.
Oyuncuya hız ve vurgu yönergesi verilir. Stüdyo, kelime zamanlarıyla doğrulanan temiz bir arayı
haber öncesinde en fazla 85 ms uzatabilir veya heyecanlı bir cümlede en fazla 90 ms kısaltabilir.
Sözcükler hızlandırılmaz. Uygulanan değişikliği **ses-kontrol.html** içinde **Cümle içindeki ritim** bölümünden dinleyebilirsin.

Yeni uyarlamalarda oyuncu, doğrudan kendisine konuşan kişinin oynadığı duyguya göre cevap verir.
Hız ve ses gücü oyunculuk yönergesine girer. Kayıt hızlandırılmaz. Oyuncunun kendi duygusu,
özel bir sahne talimatı veya saklı bir duygu varsa bu ayar geri çekilir.
Stüdyo, güvenilir bir sessizlik bulursa iki kanalı da denetleyerek arayı düzenler.
Ses başlangıcını dengelerken zaten yumuşak olan cevabı yükseltmez.
Uygun çiftleri **ses-kontrol.html** içinde **Karşısındakine nasıl uyum sağlıyor?** başlığından dinleyebilirsin.

**Konu değişince** yeni kısa ve uzun uyarlamalarda her oyuncu kendi duygusunu taşır. Kırgınlık, hüzün, mahcubiyet, korku, kaygı, öfke veya sevinç ilk gündelik replikte sezilir, aynı kişinin ikinci repliğinde hafifler. Birinin kırılması diğerinin de kırıldığı anlamına gelmez. Yeni bir duygu, sahne kesmesi, muhatap değişikliği ve özel oyunculuk yönergeleri önceliklidir. Senaryo tehlikenin sürdüğünü açıkça belirtiyorsa oyuncu sırf gündelik bir soru sordu diye rahatlamaz.

Senarist sıradan soru ve cevapları `reply_intent=routine` ile işaretleyebilir. Çay ikramı, eşya isteme ve saat sorma gibi bazı durumları sistem işaret olmadan da tanır. Onaylı kayıtlarda **Ses kontrolü → Konu değişince → Geçişi dinle** ilk duygudan son gündelik yanıta kadar konuşmayı çalar. Bu özellik ek ses isteği gerektirmez.

**Tartışmadan sonra gündelik konuşma.** Aynı iki karakter arasında biri konuyu değiştirerek havayı yumuşatmayı deneyebilir. Kaynak bunu destekliyorsa senarist gündelik teklifin `direction` alanına “Konuyu değiştirip ortamı yumuşat.” yazar. Kısa ve soğuk bir cevaba “Kısa ve mesafeli cevap ver.”, sıcak bir karşılığa “Yakınlığa karşılık ver.” notu verebilir. Bunlar seslendirilecek sözlere eklenmez.

Mesafeli bir karşılık duyan oyuncu bir sonraki sözünde üstelemez. Sıradan bir teşekkür iki tarafın da rahatladığı anlamına gelmez. Birlikte bir şey yapma daveti gibi açık bir karşılık geldiğinde önce o kişinin tonu ısınır. Diğeri de bu yakınlığa karşılık verirse ikisi kendi konuşma ritimlerine dönebilir. Önceki kırgınlık kaydı korunur. Yeni sahne, farklı muhatap, söz kesme veya yeni bir duygu bu geçişi durdurur.

`ses-kontrol.html` içinde **Tartışmanın ardından → Konuşmayı dinle** ile iki karakterin değişimini karşılaştırabilirsin. Sistem kayıt sırasında kullanılan yorumları saklar. Stüdyo, konuşmacı veya kelime sınırı belirsizse o repliğe bu yorumu uygulamaz. Önceki sürümlerde kaydedilen oyunlar kendi yönergeleriyle devam eder.

**Yanlış anlaşılan ses tonu.** Yeni kısa ve uzun uyarlamalarda bir karakter kırgınlığı veya korkuyu öfke, kaygıyı suçlama, çekinmeyi ilgisizlik sanabilir. İlk yanıtta o kişiye ait konuşma alışkanlıkları kullanılır. Karşısındaki gerçek duygusunu belli ettiğinde aynı oyuncu ilk vurgusunu gevşetip konuşma içinde tonunu değiştirebilir. Sistem metne özür veya barışma cümlesi eklemez.

Sistem aynı sahnedeki iki muhatabın art arda dört veya altı repliğini izler. Senarist yanılgının fark edildiği yanıta isteğe bağlı olarak `reply_intent=misread` yazabilir. Açık konuşmalarda işaret gerekmeyebilir. Sözler değişimi desteklemiyorsa, konuşmaya üçüncü kişi karışıyorsa veya daha belirgin bir oyunculuk yönergesi varsa bu yorum atlanır. Uygulanan geçişi ses kontrolünde **Yanlış anladığını ne zaman fark etti?** bölümünden baştan dinleyebilirsin.

**Diyalogda alt metin.** Yeni kısa ve uzun uyarlamalarda senarist, karşısındakinin söylemekten çekindiği şeyi sezen oyuncunun yanıtına isteğe bağlı bir işaret koyabilir. Kalma teklifini kabul etme, nazikçe ayrılma, dinlemeye hazır olma, zaman tanıma, güven verme ve konuyu değiştirme ayrı oynanır. İşaret tek başına yeterli olmaz. Sistem sözleri, muhatapları ve sahne yönergelerini kontrol eder. “Seni affetmek istiyorum ama…” gibi belirgin bir tereddüde verilen “Bu kez ben beklerim” cevabını işaret olmadan da tanıyabilir.

İki oyuncunun da yönergesi sığarsa ilk sözün sonu ile cevabın girişi birlikte çalışılır. Konuşma metni değişmez. Kalabalık sahnede kime seslenildiği belirsizse, anlatım veya özel oyunculuk yönergesi araya girerse bu yorum uygulanmaz. Ses kontrolünde **Karşısındaki ne sezdi?** altında **İkisini dinle** düğmesiyle bu geçişi dinleyebilirsin. Eski kayıtların oyunculuğu korunur.

**Mekânı dinlemek için** yeni bir bölümde veya provada `radyo.mp3` dosyasını aç. Oyuncuların konumu, yönü ve sesin çevreden dönüşü sahneye göre işlenir. Örneğin açık peronda (`ambience=station`, `space=exterior_open`) uzaktaki trenin sesi konuşma aralarında sürer. Kapalı gar salonunda (`stone_corridor`) taş duvarların yansımaları duyulur. Telefon, iç ses ve anlatıcının kendi ses ayarları korunur. Sahne içinde belirtilen hareketler sabit konumdan önceliklidir.

Bu ayar yeni diyaloglarda kendiliğinden açılır. Daha önce kaydedilmiş senaryolar kendi ayarlarını korur. İki oyuncunun sözleri güvenle ayrılabiliyorsa ve ayrı bir hareket efekti gerekmiyorsa, kelime kontrolünü bekleyen kısa provanın MP3 dosyasında da mekânı duyabilirsin. Bu önizleme kayıt onayı vermez. WAV dosyası her zaman ham kayıttır.

API kullanmadan oyunculuk planını incelemek için `python3 -B scene_rehearsal.py --scene bu-kez-ben` çalıştır. Diğer seçenekler `bir-cumle`, `yillar-sonra`, `peron`, `ilk-tren`, `cay`, `bos-sandalye`, `kapidaki`, `mektup` ve `anahtar`. Bu komutlar ses üretmez.

**Kısa oyunculuk provası** içinde **Kapıdaki Çizgi (iki kayıt)** seçeneği altı repliği üçer repliklik iki grupta seslendirir. Üçüncü replikteki merakla beşinci replikteki endişeyi ve diğer oyuncunun dördüncü replikte ciddileşmesini dinle. İki kayıt da kelime kontrolünü geçince bölüm mikslenir. Ses üretmeden yönergeleri görmek için `python3 -B scene_rehearsal.py --scene kapidaki-cizgi` çalıştır.

Diğer provalar tek ortak kayıt kullanır. Canlı provalarda ses ve kelime denetimi mevcut API kotasından düşer. Denetim gerekirse aynı ses üzerinde ikinci bir döküm alır. Reddedilen kaydı tekrar seslendirmez. GitHub çıktıları bir gün saklanır. Başarılı provada `radyo.mp3` stüdyo miksidir. Kelime kontrolü başarısız olursa `kontrol-bekleyen-ses.wav` denetimde kalan oyuncu kaydını içerir. Tek kayıtlı provalarda `kontrol-bekleyen-prova.mp3` ilk miksi de sunar. Bunlar yalnızca hatayı dinleyerek incelemek içindir.

Bir karakter korkusunu gizleyip “Ben gayet iyiyim” dediğinde, karşısındaki “Emin misin?” diye sorarken duyduğu tereddüdü tartabilir. Bir başkası kırgınlığı sezince sesini yumuşatabilir veya konuyu üstelemeyebilir. Bu yorum yeni kısa ve uzun uyarlamalarda kendiliğinden çalışır. Ek bir model çağrısı gerekmez.

**Pişmanlık ve özür.** Yeni kısa ve uzun uyarlamalarda “Seni kırdım. Özür dilerim.” gibi açık bir sorumluluk ve özür aynı replikteyse oyuncu ilk sözden sonra hafifçe çekinir, özrünü net bitirir. Senarist kaynakta dayanağı varsa `direction` alanına “Hatanı üstlen.” veya “Özrü zorlanarak dile.” yazabilir. Sistem bu notları replikle ve muhatapla birlikte değerlendirir. Tek başına nezaket özrüne mahcubiyet eklemez.

Aynı kişi hatasını üstlendikten sonra araya karşısındakinin tek cevabı girse de özrü önceki sözle ilişkilendirebilir. Yeni sahnede veya muhatap değişince bu ilişki kesilir. Özür dilemek karşı tarafın affettiği anlamına gelmez. Ses kontrolünde **Özrü ve cevabı dinle** düğmesiyle konuşmayı birlikte dinleyebilirsin.

**Özrü duyunca iki duygu arasında kalmak.** Yeni uyarlamalarda doğrudan özrü izleyen ilk karşılıkta hem yakınlaşma isteği hem süren kırgınlık açıkça dile getirilirse oyuncu ilk cümleyi yumuşatır, ardından kendini toplar. “Bana biraz zaman ver” gibi tek başına belirsiz bir yanıt ancak kaynakta her iki duygu da varsa ve senarist `direction` alanına “Özür sana dokunsun, kırgınlığın sürsün.” yazarsa bu yorumu alır. Bu cevap eski kırgınlığı silmez. **Önceki sözle birlikte dinle** düğmesiyle iki sesi art arda kontrol edebilirsin.

Yeni kayıtlarda stüdyo, hatayı üstlenme, özür dileme, kararsız yanıt ve yeniden karşılaşma gibi anlarda sessizliği konuşma hızına ve duygunun ağırlığına göre ayarlar. İki kanalda da sessiz olan bölümün ortasından en fazla 440 ms alır. Ortak kayıtta sözcük zamanları yoksa iki oyuncunun söz sırası ve cümle içi duraklar tek bir şekilde eşleştiğinde bu düzenlemeyi yapabilir. Tahmini sınırlar yine tahmini olarak gösterilir. Oyuncunun sesinin hızı değişmez. Önceki sürümde kaydedilen senaryolar bu ayarı kendiliğinden almaz.

Stüdyo iki bağımsız kayıt arasındaki kısa sessizliği ancak iki kanalda da yeterli boşluk varsa en fazla 105 ms uzatır. Ortak kayıtta özrü izleyen olağan yanıt için fazladan sessizlik eklemez. Replik içinde duraksama yalnız doğrulanmış sözcük sınırlarında ve uygun bir sessizlik varsa en fazla 90 ms uzatılabilir.

**Vedada söylenemeyen sözler** yeni uyarlamalarda iki şekilde oynanır.

- “Size söylemem gereken… İyi yolculuklar.” gibi açık bir vazgeçişte oyuncu son heceyi tamamlar, kısa bir an durur ve vedaya döner. Karakterin konuşma temposu ve gerilim karşısındaki alışkanlığı yorumu etkiler. Stüdyo yalnızca sözcük zamanları doğrulanmışsa ve iki kanalda da uygun sessizlik varsa arayı en fazla 90 ms uzatabilir.
- Yalnızca “Hoşça kal” gibi bir veda duyuluyorsa kaynakta karakterin daha fazlasını söylemek isteyip sustuğu belirtilmelidir. Bu durumda senarist `direction` alanına “Vedada son sözün içinde kalsın.” notunu ekler. Oyuncu tereddüdü vurguyla verir. Stüdyo bu cümlenin içine yeni bir durak eklemez.

Sistem duyulmamış bir itirafı metne eklemez ve diğer oyuncuya bilgi olarak aktarmaz. Tek başına üç nokta, bir ayrılık veya sıcak bir veda bu yorumu başlatmaz. Tanınan Türkçe ifade kalıpları sınırlıdır. Ses kontrolünde aynı sahnede hemen ardından uygun bir yanıt geliyorsa **Veda ve cevabı dinle** düğmesiyle iki repliği art arda dinleyebilirsin.

**Aynı sözde iki duygu** duyulabilir. Yeni kitaplarda senarist, kaynakta dayanak varsa karakterin sakladığı duyguyu `subtext` alanına yazar. Replik de uygun bir ifade içeriyorsa oyuncuya sözlerini değiştirmeden kısa bir yönerge verilir.

| Replik örneği | Saklanan duygu | Oyunculuk |
| --- | --- | --- |
| Senin adına çok sevindim. | Hüzün (`sorrow`) | İçten kutlarken son kelimede gülümsemesi hafifçe söner. |
| Yolun açık olsun. | Hüzün (`sorrow`) | Sıcak uğurlar, son vurguda ayrılığın ağırlığı sezilir. |
| Merak etme, her şey yoluna girecek. | Kaygı (`worry`) | İlk vurgudaki kaygıdan güven veren bir tona geçer. |
| Teşekkür ederim. | Öfke (`anger`) | İlk vurgudaki gerginliği bırakıp nezaketini korur. |

Tek başına bir tebrik veya veda bu yorumu başlatmaz. Sistem sınırlı sayıda Türkçe ifade tanır. Alıntı, alay ve açık oyunculuk talimatları önceliklidir. Yönerge ses kimliği ve sahne notlarıyla birlikte sığmazsa stüdyo bu ek vurguyu uygulamaz. Ortak kayıtlarda sözcük zamanları belirsizse kayıttaki vurgu korunur. Yorumun seçildiği anları `ses-kontrol.html` içinde önceki replikle birlikte dinleyebilirsin. Eski senaryolar kendi ayarlarıyla sürer.

Senarist, kaynakta dayanağı varsa hemen sonraki cevaba `notices` ekleyebilir. `probe` soruyla yoklamayı, `comfort` destek vermeyi, `tact` üstelememeyi, `miss` karakterin ipucunu kaçırdığını belirtir. İşaret yoksa sistem “Gerçekten iyi misin?” veya “İstersen konuşabiliriz” gibi sınırlı sayıda Türkçe ifadeyi tanır. `miss` bu çıkarımı kapatır. Sezgi, kendi başına bilgi veya güven kayıtlarını değiştirmez.

Bir oyuncu söylemekten vazgeçer veya sözünü yarıda bırakıp konuyu değiştirirse karşısındaki bunu sezebilir. “Ne diyecektin?” sorusuna hafif merak, “Seni dinliyorum” sözüne güven, “Peki. Sormayacağım.” cevabına ölçülü bir geri çekilme eşlik eder. Bu yönlendirme oyuncu başına aynı sahnede en çok bir kere kullanılır. Üç nokta tek başına yeterli olmaz. İlk oyuncunun tereddüdü ve ikinci oyuncunun cevabı kayda verilen yönergelerde birlikte yer alırsa stüdyo bu geçişi işler.

Ortak kayıtta ilk oyuncunun “Neyse” demeden önce verdiği ara ikinci oyuncunun girişiyle karışabilir. Stüdyo bu sınırı belirlerken varsa doğrulanmış sözcük zamanlarını kullanır. Zamanlar yoksa konuşulan kısımların sürelerine ve metnin hecelerine bakar. Uygun tek bir sessizlik bulabilirse geçişi oraya taşır. Bu durumda zamanlama tahmini olarak kalır. Birkaç durak aynı ölçüde uygunsa cevabın girişine ek vurgu ve durak ayarı uygulamaz. `dinle.html` içinde “Konuşmacı geçişi belirsiz” notunu görebilirsin.

Bu tepkiler yalnızca aynı sahnedeki ardışık iki replik için geçerlidir. İlk replikte gizlenen bir duygu veya vazgeçilen bir söz bulunmalı ve iki tarafın kime seslendiği anlaşılmalıdır. Kalabalık sahnelerde iki yönde de ad veya kayıtlı hitap aranır. Alıntı, iç ses, söz kesme, belirgin oyunculuk talimatı ve sahne hareketleri önceliklidir. İmalar kaçabilir, senarist de niyeti yanlış yorumlayabilir.

### Dinleyenin kuşkusunu gizlemesi

Yeni kısa öykülerde ve uzun bölümlerde senarist, karakterin az önceki açıklamaya inanmadığını sakladığı kaynakta belliyse kısa cevaba `notices=hidden_doubt` ekleyebilir. İlk konuşan doğruyu söylüyor da olabilir. Bu işaret tek başına karakterlerin bildiklerini veya kime güvendiklerini değiştirmez.

| Cevap | Oyunculuk yönergesi |
| --- | --- |
| “Anlıyorum.”, “Pekâlâ.”, “Demek öyle.” | Söze kabul eder gibi girer. Kuşku son vurguda hafifçe duyulur. |
| “Peki, devam edin.”, “Sizi dinliyorum.” | İlk sözdeki tereddüdü nezaketle örter ve kendi konuşma ritmine döner. |

Tek başına bu sözler yorumu tetiklemez. Sistem sınırlı sayıda kısa Türkçe ifade tanır. Aynı karakterin aynı kişiye verdiği cevaplarda bu yorumu sahne başına en fazla bir kez kullanır. Açık itirazlarda, sorularda, alaycı cevaplarda ve muhatabı belirsiz konuşmalarda atlar.

Stüdyo iki ses kanalında da temiz bir arayı doğrularsa cevaptan önce en fazla 75 ms ekleyebilir. Ortak kayıtta sözcük zamanları gerekir. Eklemeyle ara 360 ms’yi geçmez. Bu işlem oyuncunun daha uzun bıraktığı arayı kısaltmaz. `ses-kontrol.html` içindeki **İkisini dinle** düğmesiyle açıklama ve cevabı peş peşe dinleyebilirsin.

### Çelişkiyi doğru anda dile getirme

Yeni uyarlamalarda senarist, karakter bir çelişkiyi önce kendine saklayıp sonra aynı konuşmada gündeme getiriyorsa iki noktayı işaretleyebilir. İlk kısa cevapta `notices=hidden_doubt` kullanır. İki veya dört replik sonra gelen yüzleşmede `contradiction_word` alanına ilk iddia ve yüzleşmede geçen somut bir ismi yazar. Örneğin “Mavi zarf bütün gece cebimdeydi” ve “Öyleyse mavi zarf gece yarısı benim masamda ne arıyordu?” için ortak sözcük `zarf` olur.

Karakter soruya sohbet tonunda girer, ayrıntıyı söylerken sesine kararlılık gelir. “Oysa zarfı ben getirdim” gibi bir karşılıkta aynı ayrıntıyı sakin ve kesin söyler. Kaynak destekliyorsa diğer oyuncu şaşırabilir. Ortak bir sözcük tek başına çelişkiyi kanıtlamaz. Sistem senaristin işaretine, sınırlı Türkçe kalıplara ve bazı hâl eklerine dayanır. Sahne veya muhatap değişirse, araya aktarılmış bir olay girerse ya da ilk oyunculuk yönergesi kayda sığmazsa bu yorum atlanır.

Stüdyo temiz bir konuşmacı geçişi bulursa yüzleşme öncesinde en fazla 90 ms ekler. Bu eklemeyle ara 405 ms’yi geçmez. `ses-kontrol.html` içindeki **İlk sözden yüzleşmeye kadar dinle** düğmesi ilk iddiadan itibaren konuşmayı çalar. Eski kayıtlar kendi yönergeleriyle devam eder.

Stüdyo, konuşmayı kesmeden uygun sessizliği ve cevabın vurgusunu düzenler. `ses-kontrol.html` içinde **Karşısındaki ne sezdi?** başlığından iki oyuncuyu arka arkaya dinleyebilirsin. `dinle.html` içinde cevabın yanında oyunculuk notu görünür. Kaydedilmiş eski senaryolar ve yarım kalan sesler kendi ayarlarıyla devam eder.

**Tereddüdü sezdi** yorumunu duymak için **Kısa oyunculuk provası → Anahtar** sahnesindeki son üç repliği dinle. Murat, kasayı kimin açtığını bildiği hâlde “Bilmiyorum” der. Ece, duraksamasını sezince “Öyleyse kasanın anahtarı neden sende?” diye hafif bir kuşkuyla sorar. Ece'nin sırrı öğrendiği ya da Murat'a güvenini kaybettiği varsayılmaz.

Yeni uyarlamalarda bu tepki yalnızca ilk soruyu soran kişi hemen ardından bir ayrıntıyı yoklarsa verilir. Sistem senaristin `notices=probe` işaretini veya “O hâlde bunu nereden biliyorsun?” gibi belirgin Türkçe soru kalıplarını kullanır. Araya başka biri girerse, konu değişirse ya da `notices=miss` seçilirse tepki atlanır. “Cevabını bekle” talimatı sorunun sonunda korunur. Geçmişteki bir olayı sorgulamak o olayın ses efektlerini tetiklemez.

İki oyuncunun yorumu kayıttan önce birlikte planlanır. Ses modeli tereddüdü her kayıtta aynı ölçüde duyurmayabilir. Stüdyo yalnızca iki oyuncuya da ilgili talimat iletilmişse soruya ek vurgu verir. Yeni bir model isteği gerekmez.

**Kuşkuyu sezdi, toparlandı** yorumunu aynı provanın son cevabında dinleyebilirsin. Murat’ın “Kapıyı kapat” derken biraz gerilmesi, “Sana her şeyi anlatacağım” derken kendi tonuna dönmesi istenir. Yeni kitaplarda da ilk soruyu soran kişi kaçamak cevabı sorguladığında ve muhatabı hemen kendini savunmaya veya açıklamaya geçtiğinde bu yorum kullanılabilir. Senarist, kaynak destekliyorsa cevabın oyunculuk notuna “Sorgulandığını sez.” yazabilir.

Oyuncu kartındaki `speech.conflict` özelliğine göre karakter ilk anda çekinebilir, daha kararlı konuşabilir veya karşısındakini yatıştırabilir. Bu tepki karakterin bildiklerini, ilişkisini veya repliğini değiştirmez. Araya başka bir ses girerse, sahne değişirse ya da önceki oyunculuk talimatlarından biri kayda sığmazsa ek yorum uygulanmaz. Stüdyo uygun sessizlik bulursa cevaba en fazla 105 milisaniye daha zaman tanır. Önceden kaydedilmiş senaryolar kendi ayarlarıyla kalır.

**Yakalandığını anladığı an** için **Kısa oyunculuk provası → İmza** sahnesindeki son iki repliği dinle. Ece imzayı gösterdiğinde Murat ilk sözü tartar, ardından savunmayı bırakıp sesini gevşetir. İnkârı sürdüren bir karakter ise ilk sözdeki güven kaybından sonra toparlanıp son vurguyu sıkı tutar. Stüdyo uygun sessizlik bulursa cevaptan önce ilk durumda 125, ikincisinde 80 milisaniyeye kadar ek süre bırakır.

Yeni uyarlamalarda senarist bu işaretleri kaynak desteklediğinde kullanır. Senaryoyu elle düzenliyorsan şu sırayı izleyebilirsin.

1. Karakterin bildiği konuyu önceden `knowledge.event=know` ile kaydet. İlk soruda aynı `topic` için `ask`, bilmezden gelen cevapta `subtext=deception` kullan.
2. Soran kişi hemen kanıt gösterebilir. Arada bir kuşku sorusu ve kısa bir savunma varsa soruda `notices=probe` kullan.
3. İlk soruyu soran kişi aynı konuda kanıtı ortaya koyduğunda `knowledge.event=reveal` kullan. Yakalandığını fark edenin ilk cevabında savunmayı bırakıyorsa `exposure=relent`, direniyorsa `exposure=resist` seç. Yalnızca kuşku, blöf veya belirsizlik varsa bu alanı boş bırak.

Başka biri araya girerse, sahne veya konu değişirse ya da yönerge tonu korumayı gerektirirse ek yorum uygulanmaz. Mevcut oyuncu sesleri ve replikler korunur. Eski kayıtlar kendiliğinden değişmez.

### Kim neyi biliyor?

Yeni uyarlamalarda senarist önemli bilgileri konuşan kişiye ve konuya göre işaretler. Örneğin Can “Mektubu kim yazdı?” diye sorduğunda Deniz’in cevabı bildiğini önceden öğrenmiş olabiliriz. Can bu cevabı ilk kez duyuyorsa kısa bir şaşkınlıkla karşılık verebilir. Zaten biliyorsa aynı soruyu bu kez Deniz’in tepkisini yoklayarak sorabilir. Tahmini varsa duyduğunu tartar. Bir karakterin içinden geçirdiği bilgi başkalarına aktarılmaz.

Senaryoda `knowledge.topic` alanı için cevabı ele vermeyen, aynı konu her geçişinde korunan kısa bir ad kullanılır. `knowledge.event` o replikte ne olduğunu gösterir.

| İşaret | Konuşan kişinin durumu |
|---|---|
| `ask` | Bir konuyu sorar. Bilinen konudaki soru, bilgiyi sınama amacıyla oynanabilir. |
| `suspect` | Bir ihtimali değerlendirir. Bu aşamada bilgi kesinleşmez. |
| `know` | Konuyu önceden bilir. Karşısındaki bunu kendiliğinden öğrenmez. |
| `reveal` | Kesin bilgiyi açıklar. Yalnızca belirlenebilen muhatap için kayda geçer. |
| `learn` | Bilgiyi öğrenir. Önceden bildiği bilgide ilk şaşkınlık tekrarlanmaz. |

Ek alanları elle doldurman gerekmez. İşaret bulunmazsa sistem “Mektubu kim yazdı?” ve “Mektubu Selin yazdı” gibi sınırlı sayıda açık soru ve cevabı da eşleştirebilir. Kalabalık sahnelerde doğrudan hitap aranır. Eksik ya da yanlış işaretler, farklı adlarla anılan aynı ipucu, ima ve ironi kaçırılabilir. Bu özellik kaynak metnin doğruluğunu denetlemez.

Uzun senaryolarda tamamlanan sahnelerin bilgi durumu bir sonraki sahne yazılırken kullanılır. Bölüm tamamlandığında aynı serinin hemen sonraki bölümü için son 24 kişi ve konu eşleşmesi saklanır. Önizleme ve bağımsız deneme seriyi ilerletmez. Eski kayıtlar kendi yönergeleriyle sürer. Ek bir model çağrısı yapılmaz.

Stüdyo çıktısında `ses-kontrol.html` içindeki **Kim neyi biliyor?** bölümünden örnekleri dinleyebilirsin. Dinleyenin ilk tepkisi kısa bir açıklamanın hemen ardından geliyorsa ikisini birlikte duyarsın. Sahnedeki güçlü duygu, açık oyunculuk talimatı ve güven değişimi önceliklidir. Konu adı seslendirilmez.

**Bildiğini saklıyor** örneğini dinlemek için GitHub Actions’ta **Kısa oyunculuk provası → Anahtar** seç. Murat aynı cümleyi ikinci ve dördüncü replikte söyler. İlk sorunun yanıtını bilmiyor. İkinci sorunun yanıtını biliyor ve Ece’den saklıyor. İki yorum aynı ses isteğinde kaydedilir. Prova ses ve döküm kotası kullanır, seriyi ilerletmez.

Yeni uyarlamalarda bu yorum için önceki sahnelerden veya bölümden gelen kesin bilgi, aynı konuda doğrudan soru ve senaryoda bilerek yanıltma işareti (`subtext=deception`) birlikte aranır. “Bilmiyorum” tek başına yeterli olmaz. Açık inkârın ardından kısa bir tereddüt duyulabilir. Oyuncu sonra kendi konuşma tonuna döner. Stüdyo yalnızca sözcük zamanlarıyla doğrulanan temiz bir arayı en fazla 65 ms uzatır. Toplam ara 245 ms’yi aşacaksa ek süreyi sınırlar, uzun doğal duraklamaları kırpmaz. Dolaylı kaçamaklar ve kime yöneldiği belirsiz sorular gözden kaçabilir.

Her bölümde `A`–`F` yuvalarıyla altı konuşan karaktere kadar rol dağıtılabilir. Yeni bir karaktere ses seçerken senaryodaki `voice_type` ve varsa altı ses arketipi (`male_authority_baritone`, `male_crisp_adult`, `male_young_agile`, `male_rough_older`, `female_warm_mature`, `female_crisp_young`) kullanılır; karakterin konuşma dokusu ve nefes/ritim rengi `vocal_persona` alanında seri boyunca korunur. Metinden anlaşılıyorsa `male` veya `female` grubundan ayrı bir ses atanır. Yeni bir rol açıkça `unknown` ise karaktere uygun sesi kadroya eklemek gerekir. Eski, ses türü alanı olmayan senaryoların varsayılanları korunur. Kayıtlı sesle açık bir çelişki varsa ses isteği yapılmadan önce kadro kontrolü istenir. Sherlock uyarlamasında Holmes’u Orus, Watson’ı hem anlatımda hem diyaloglarda Charon oynar.

Tek kitap dosyası kullanırken **Seri adı** alanını boş bırakabilirsin. Bölümleri ayrı dosyalar halinde yüklersen hepsinde aynı seri adını gir. Örneğin ilk dosya `son-vapur.txt` ile başladıysan ikinci dosya `son-vapur-2.txt` için seri adı olarak `son-vapur` yaz. Yarım kalan kaydı sürdürürken de aynı seri adını kullan. Kadro GitHub'da saklandığı için yeni bölümü başlatırken eski çalıştırmanın numarasına ihtiyacın yok.

10 dakikalık bölüm dört, 15 dakikalık bölüm beş, 20 dakikalık bölüm altı sahne olarak yazılır. Her sahnenin konuşulan sözcük sayısı seslendirmeden önce kontrol edilir. Gerçek dinleme süresi oyuncuların hızına, efektlere ve duraklamalara bağlıdır. Kota yüzünden kesilen uzun üretimde yazılmış sahneler ve onaylı ses kayıtları GitHub önbelleğinden geri alınabilir.

## Onaylı replikleri dinleme

**Kayıttan önizle** ile önceki üretimin numarasını gir. Öykü, süre, bölüm, anlatıcı ve denetim ayarları önceki üretimle eşleşmeli. Önizleme ilk eksik kayıtta durur. **Artifacts** içindeki `onizleme-studyo.mp3` müzik ve efektlerle hazırlanan sürümdür. `onizleme.mp3` ilk mikstir. Bu işlem yeni seslendirme yapmaz ve altyazı ya da ses için API çağırmaz.

**Efekt yönetmeniyle önizle** aynı kayıtları açar. Yalnızca onaylanmış kısımdaki replikler, konuşmacı kodları, mekân ve efekt işaretleri analiz edilir. Seslendirme başlatılmaz. Varsayılan olarak GitHub çalışma makinesinde [Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B-GGUF) ve [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b8390) kullanılır. Bu önizleme için Gemini, Groq veya OpenRouter anahtarı gerekmez. Her çalışma yaklaşık 2,5 GB model ve 30 MB çalıştırıcı indirir. İndirmeler doğrulandıktan sonra yalnızca geçici çalışma makinesinde kullanılır. GitHub Actions süresi uzayabilir.

Tam üretimde ve günlük seride bu plan otomatik hazırlanır. Seçenek, senaryo ve oyuncu kayıtlarının sağlayıcılarını değiştirmez. Depodaki Actions değişkeni `RADIO_DIRECTOR` ayarlanmamışsa `qwen` kullanılır. `local` yalnızca kuralları çalıştırır. `groq` seçersen bölümün yukarıdaki metin bilgileri Groq'a gönderilir ve mevcut Groq kotasından kullanılır. Model kurulamazsa, süre veya kota aşılırsa kalan sahneler yerel kurallarla işlenir. Her grup en çok 36 replik ve 4.800 karakter diyalog içerir. Aynı grubu planlamak için ikinci bir istek gönderilmez.

Stüdyo, `ses-plani.json` dosyasını yalnız eşleşen senaryoyla kullanır. Planda replik numarası, sadeleştirilmiş metin içindeki yaklaşık konum, efekt, mesafe ve polisiye için müzik önerileri yer alır. Aynı kaydı stüdyoda tekrar mikslemek için model gerekmez. Onaylı konuşmaların dosyaları değişmez. Zamanlama sözcüklerin konumundan ve ses boşluklarından tahmin edilir. `onizleme-efektler.json` ve tam sürümün `zamanlama.json` dosyasında yeni seslerin kaynağı, kullanılan kayıt numarası ve giriş zamanı görülebilir.

Stüdyo, ayrı konuşma kanalı bulunan kayıtlarda kapı vuruşu, gazete açma, sayfa çevirme, not alma ve kitap düşmesi gibi belirli Türkçe eylem kalıplarını tanır. Replik içindeki yaklaşık konumu ve yakın ses duraklarını kullanır. Bir `during` efekti elle seçilmişse o repliğe ek otomatik hareket yerleştirilmez. Önizlemedeki efekt ve müzik girişlerini milisaniye cinsinden `onizleme-efektler.json` dosyasında görebilirsin.

### Otomatik ortam ve nesne sesleri

Yeni bir kitap yüklediğinde ek bir ayar gerekmez. Stüdyo, ham konuşma kanalı (`dry_voices.flac`) bulunan yapımlarda sahnenin mekânına, dönemine ve repliklerin ses kaydındaki zamanlarına göre çalışır. Sonucu `radyo.mp3` veya kısa provada `onizleme-studyo.mp3` üzerinden dinleyebilirsin. Yalnızca eski bir MP3'ü bulunan yapımlarda bu katman uygulanmaz. Daha önce dışa aktarılan bölümler kendiliğinden değişmez.

* Yağmur, liman ve istasyonda mevcut ortam kaydı korunur. Ortam çok kısıksa konuşmaların seviyesine göre güçlendirilir. Oda ve sokak sesleri uygun sahnelerde yumuşak geçişlerle sürer. Sessizlik, pencere ve iç ses işaretleri önceliklidir.
* Bir replikte mektup yırtılabilir, biri diğerinin kolunu tutabilir ve ardından taş koridorda yürüyebilir. Stüdyo bu hareketleri ayrı ayrı zamanlar. Zemin açıkça belirtilmişse adımlar o malzemeye uyar. Hazır efekt varsa aynı hareket ikinci defa çalınmaz.
* Anlatıcı birinin arabaya bindiğini söylediğinde dönem bilgisi önemlidir. Günümüzde geçen bir sahnede sırf “araba” dendiği için nal sesi duyulmaz. Bir anıyı anlatmak, bir istekte bulunmak veya bir nesnenin adını söylemek tek başına yeni bir hareket başlatmaz.

Yeni katman hazır kayıtları kullanır ve ek model isteği yapmaz. Her hareket için bir ses kaydı bulunmayabilir. Konuşmaya yeterli alan kalmadığında stüdyo ayrıntıyı atlayabilir. `kontrol.json` içindeki `environment` bölümünde ortam aralığı, eklenen ayrıntı ve düzeyi değiştirilen efekt sayısını görebilirsin. `zamanlama.json` içinde `scene_air` ortamı, `source=environment` yeni hareketleri, `detail_gain_db` mevcut efektlerdeki seviye değişimini gösterir.

### Küçük hareketler

Yeni uyarlamalarda ve provalarda ayrı konuşma kanalıyla çalışan stüdyo, bir oyuncunun oturmasını, koltuktan kalkmasını veya giysisini düzeltmesini kısa seslerle destekler. `gesture_style = gesture-v1` yeni senaryolarda otomatik seçilir. Eski senaryolar aynı şekilde mikslenmeye devam eder. Bu işlem için ek model çağrısı gerekmez.

| Sahnedeki hareket | Stüdyoda duyulan ses |
| --- | --- |
| Koltuğa oturmak | Kumaş, yumuşak bir temas ve kısa bir gıcırtı |
| Sandalyeden kalkmak | Ahşabın hafifçe esnemesi ve giysi hareketi |
| Ceketi düzeltmek veya yakayı kaldırmak | Kısa bir hışırtı |

Anlatıcının “Karşıma oturdu” gibi eylem cümlelerinde stüdyo fiilin sonunu ve yakındaki kısa duraklamayı izler. “Otursana” gibi bir davet tek başına ses oluşturmaz. Hareket yalnızca oyuncunun yönergesindeyse stüdyo konuşma içinde uygun bir boşluk arar. Yeterli boşluk yoksa efekti atlar. Bir repliğe en fazla bir küçük hareket ekler. Elle belirlenmiş efektler, nesne hareketleri ve yürüyüşler önceliklidir.

Stüdyo aynı oyuncunun peş peşe iki kez oturmasını veya kalkmasını seslendirmez. Sahnede iki kişi konuşuyorsa ve anlatıcı bu kişilerden biriyse “Karşıma oturdu” cümlesindeki hareketi diğer kişiye yerleştirir. Kişi belirsizse ses ortadan gelir. Aktarılan olaylar, iç sesler, telefon konuşmaları, çakışan veya sınırları belirsiz replikler bu işlemin dışında kalır.

`ses-kontrol.html` içindeki **Küçük hareketler** bölümünde her türden bir örneği dinleyebilirsin. `zamanlama.json` içindeki `source = gesture` kayıtları, hareketin türünü, eşleşen kişiyi ve son MP3 üzerindeki zamanı verir.

### Konuşurken giyinme ve eğilme

Yeni kısa ve uzun uyarlamalarda stüdyo, karakterin konuşurken yaptığı hareketi sesiyle birlikte zamanlar. Paltosunu, montunu veya ceketini giyerken (`body_action=coat_on`) ya da çıkarırken (`coat_off`) sesi hafifçe omzuna doğru döner. Bağcığını bağlarken (`laces`) sesi aşağıya yönelir. Karakter doğrulunca ses eski konumuna döner. Ses perdesi ve replik süresi korunur.

Senarist hareketin ortasına denk gelen sözcüğü replikte bir kez geçecek şekilde seçer. Örneğin “Sen beni aşağıda bekle, hemen geliyorum.” için `gesture_word=aşağıda` seçildiğinde bağcık sesiyle eğilme aynı sözcüğe denk gelir. Stüdyo oyuncunun yönergesinden de hareketi tanıyabilir. Başkasına verilen emirler, anılar, telefondaki konuşmalar ve çakışan replikler için bu efekti eklemez. Elle ayarlanan efekt ve hareketler önceliklidir.

Ortak kayıtta sözcük zamanları yoksa stüdyo yalnızca konuşmacının sınırlarını duraklamalardan ayırabildiğinde zamanlama tahmini yapar. Sözcük belirsizse veya doğrulmak için süre kalmıyorsa hareketi atlar. `zamanlama.json` içinde `word` sözcük işaretlerini, `speech` konuşmadan tahmin edilen zamanı gösterir. Hareketleri `dinle.html` ve `ses-kontrol.html` üzerinden dinleyebilirsin. Bu işlem ek seslendirme isteği gerektirmez. Eski senaryolarda `gesture_sync_style` işareti yoksa önceki miks davranışı korunur.

**Hareket bir sonraki cevaba uzadığında** stüdyo ilk repliğin sonunda oyuncunun duruşunu korur. Diğer oyuncu kendi konumunda konuşur. İlk oyuncu cevap verirken yavaşça doğrulur veya yeniden karşısına döner. Giysi ya da bağcık sesi yalnızca hareketin başında duyulur.

Senarist ilk repliğe `gesture_continues=true` yazar. Aynı kişinin ilk cevabındaki `gesture_word`, eski konumuna dönmeye başladığı sözcüktür. Bu cevapta `body_action` tekrarlanmaz. Stüdyo “eğik kal” gibi açık oyuncu yönergelerini de tanır. `gesture_continues=false` hareketi tek replikle sınırlar.

Stüdyo aynı sahnede ve aynı mekânda araya en çok iki kısa replik girmesine izin verir. Bağcık hareketi için en çok 8 saniye, dış giysi için 5,5 saniye boyunca devamlılık arar. Kişi veya zamanlama belirsizse, bir kesinti varsa ya da oyuncu yeni bir harekete başladıysa önceki duruşu sonraki repliğe taşımaz. `gesture-sync-v1` ile kaydedilen eski senaryolarda hareket aynı replikte tamamlanır.

`ses-kontrol.html` içindeki **Küçük hareketler** bölümünde **2 → 4. replik** gibi bir aralık gördüğünde **Hareketi dinle** düğmesiyle aradaki konuşmayı da dinleyebilirsin. `zamanlama.json` içindeki `continues_to` ve `resumes_from` alanları bu iki repliği birbirine bağlar.

### Pencereden gelen sesler

Yeni diyalog ve prova kayıtlarında stüdyo, pencerenin hareketine göre dış sesin yüksekliğini ve netliğini birlikte değiştirir. Pencere aralandığında sokak hafifçe duyulur, tamamen açıldığında ses belirginleşir. Kapanınca dışarıdaki sesler yumuşar. Konuşma ve müzik kanalları bu filtreden geçmez. Ayrı konuşma kanalı ve `window_style = window-v1` gerekir. Eski kayıtların miksi kendiliğinden değişmez.

Senarist kaynağa göre sahnede `outside` alanına yağmur için `rain`, sokak uğultusu için `street` yazar. Kapalı mekânda `ambience = rain` varsa stüdyo aynı yağmur kaydını kullanır. Odaya sırf pencereden söz edildiği için sokak veya yağmur eklenmez.

| Hareket | Replikteki işaret | Duyulan değişim |
| --- | --- | --- |
| Pencereyi arala. | `window = ajar` | Dış ses biraz belirginleşir. |
| Pencereyi aç. | `window = open` | Dış ses netleşir. |
| Pencereyi kapat. | `window = close` | Dış ses hafifler. |

Stüdyo açık bir hareket yönergesini veya anlatıcının “Pencereyi açtı” gibi kısa eylem cümlelerini de tanıyabilir. Aktarılan olaylarda, iç seslerde, belirsiz veya üst üste gelen repliklerde pencereyi hareket ettirmez. Önce yürüyüş varsa oyuncunun pencereye ulaşmasını bekler. Eylem söyleniyorsa sözcüğün zamanını, yalnız yönerge varsa uygun bir konuşma arasını kullanır. İlk hareket kapatma ise pencerenin başlangıçta açık olduğu varsayılır. Aynı odada kesintisiz süren sahnelerde (`continues = true`) pencerenin konumu korunur.

`ses-kontrol.html` içindeki **Pencereden gelen sesler** bölümünde hareket öncesi ve sonrasını birlikte dinleyebilirsin. `zamanlama.json` içindeki `when = window` işaretleri, dış sesin değişmeye başladığı ve geçişi tamamladığı zamanı son MP3 üzerinde milisaniye cinsinden gösterir.

### Oyuncunun konumuna göre değişen ortam

Yeni diyalog ve prova kayıtlarında `environment_style = environment-motion-v1` otomatik açılır. Stüdyo ayrı konuşma kanalındaki hareket zamanlarını kullanır. Mevcut MP3'ler değişmez. Yeni bir seslendirme isteği gerekmez.

- **Pencereye yaklaşma.** İç mekânda bir oyuncu pencereye yürürken (`to_window`) yağmur veya sokak sesi adımlarla birlikte belirginleşir. Oyuncu konuşmayı başka birine bıraktığında dış ses aynı kalır. Pencere yanındaki son oyuncu da uzaklaşınca (`away`) ses eski düzeyine iner. Camı açma ve kapatma hareketleri ayrıca işlenir. Yürümek tek başına mandal sesi üretmez.
- **Odadan çıkma ve dönüş.** Kaynakta bitişik mekân belli olduğunda senarist sahnenin `adjoining_space` alanını doldurur. Ahşap oda için `wood_room`, taş koridor için `stone_corridor`, dar kabin için `small_cabin` kullanılır. Oyuncu çıkarken (`leave_room`) sesi yavaşça yeni mekânda yankılanmaya başlar. Bitişik mekândan konuştuğu sürece (`next_room`) bu akustik korunur. İçeri girince (`enter_room`) eski akustiğe döner. Diğer oyuncuların konumu ve ses perdesi değişmez.
- **Belirsiz durumlar.** Bakış, iç ses, aktarılan olay ve tahmini replik sınırları bu geçişleri başlatmaz. Senaryoda bir hareket gerçekten o anda gerçekleşiyorsa `action_frame = present` işareti bunu netleştirir. Dış ses veya bitişik mekân bilinmiyorsa ilgili efekt atlanır.

`ses-kontrol.html` içinde pencere hareketlerini ve bitişik mekân etiketli yürüyüşleri dinleyebilirsin. `zamanlama.json` dosyasında `when = window_distance` dış sesin değiştiği aralığı, `when = movement` içindeki `adjoining_space` ise oyuncunun geçtiği veya seslendiği bitişik mekânı gösterir.

### Konuşma mesafesi

Yeni bir kitap üretirken ek ayar gerekmez. Senarist kaynakta belirgin bir mesafe varsa `movement` alanına konuşanın konumunu veya hareketini yazar. Oyuncu kime seslendiğini, stüdyo da sesin hangi yönden ve ne kadar uzaktan geleceğini aynı sahne planından belirler. Örneğin yan odadaki birine cevap veren kişi sesini ona ulaştırır. Dinleyici o cevabı bulunduğu odadan duyar.

**Oda takibi ve yankı sınırı**

Yeni uyarlamalarda ve provalarda `room_tracking_style = room-tracking-v1` otomatik açılır. Örneğin iki kişilik bir sahnede karakterlerden biri “Koridorun sonunda döndük. Geniş bir odaya girdik.” diye anlatırsa ikisi de sonraki konuşmaya odada başlar. Stüdyo aynı girişi ikinci kez duyurmaz. Bir kişi koridora çıktığında yalnız onun konumu değişir. Belirtilen bir dönüşe, yeni bir mekâna veya zaman atlamasına kadar konumu korunur. Yapım notlarındaki elle seçilmiş hareketler önceliklidir.

Konuşma kanalında stüdyo ilk yansımaları, odanın yankısını ve varsa bitişik mekânın yansımalarını birlikte ölçer. Her iç mekân repliğinde bu toplamın ortalama gücünü doğrudan duyulan konuşmanın en az **18 dB altında** tutar. Ayrıca 240 milisaniyelik aralıklarda kısa sözleri kontrol eder. Yansıma düzeyini yumuşak geçişlerle azaltır. Bu sınır stüdyonun eklediği yankıya uygulanır. Kaynak sesin kendi yankısını temizlemez.

`ses-kontrol.html` içindeki **Oda ve yankı** bölümünde kaç repliğin ölçüldüğünü görebilir ve yankısı azaltılan örnekleri dinleyebilirsin. `zamanlama.json` içinde `room_position` konuşanın konumunu, `room_return.relative_db` replikteki yansımanın doğrudan sese göre düzeyini verir. Bu işlem ek seslendirme isteği göndermez. Önceden kaydedilmiş senaryolar kendi ayarlarını korur.

**Yürürken durma ve cevap bekleme**

Yeni uyarlamalarda ve oyunculuk provalarında stüdyo, ses ile adımları aynı hareket planına göre yerleştirir. Bu özellik tüm kitaplarda geçerlidir ve ek seslendirme kotası kullanmaz. Daha önce kaydedilen senaryoların ayarları korunur.

* **Yarı yolda durma.** “Pencereye yürü. Yarı yolda dur. Sonra yürümeye devam et.” gibi bir oyuncu yönergesi varsa stüdyo kayıtta doğal bir ara arar. O arada adımlar, sesin uzaklaşması ve pencere dışından gelen sesin yaklaşması birlikte durur. Oyuncunun yürüyüşü bitirmesi için yeterli süre yoksa stüdyo durak eklemez. Ahşap zeminde son adımda tabanın yere yerleşmesi de duyulur.
* **Dönüp cevap bekleme.** “Kapıya yürü. Son soruda başını Can’a çevir.” dendiğinde ayaklar kapıya giderken ses Can’a yönelir. Oyuncu yerinde dönüyorsa “Pencereye bak. Öyle kal.” da kullanılabilir. Aynı oyuncu en fazla bir kısa cevabın ardından dokuz saniye içinde yeniden konuşursa ilk sözleri önceki yönden gelir. Sonra ses yeni bakışa ya da doğal duruşuna yumuşakça döner. “Bir an bak” gibi geçici bakışlar taşınmaz.
* **Kontrol.** Ortak kayıtlarda stüdyo, konuşmacıların ayrıldığı araları ölçer. Geçiş belirsizse yeni hareketi uygulamaz. Sahne kesildiğinde veya oyuncu oda değiştirdiğinde önceki bakışı bırakır. Yönergeleri yalnızca olay o anda yaşanıyorsa oyuncunun `direction` alanına yaz. Replik metnindeki bir emir, tek başına bu hareketleri başlatmaz.

`blocking_style = blocking-v1` açıkken `ses-kontrol.html` içinde **Hareketi dinle** düğmesiyle duruşu ve karşılıklı konuşmayı kontrol edebilirsin. `zamanlama.json` dosyasında hareketin `rest` alanı duruşun başlangıç ve bitişini milisaniye cinsinden gösterir. `head_from.line` ise dönüşün hangi replikten taşındığını belirtir.

**Hareket sırasında konuşma**

Yeni uyarlama ve provalarda `posture_style = posture-v1` otomatik açılır. Oyuncu konuşurken gerçekten hareket ediyorsa senarist o repliğin `direction` alanına “Sandalyeden kalkıp kapıya hızla yürü.” veya “Sandalyeye geri otur.” gibi kısa bir yönerge yazar. Kalkışta ilk anlam aralığında kısa bir durak, hızlı adımlarda daha kısa soluklar, oturuşta gevşeyen bir söyleyiş istenir. Çok kısa sözler tek parça kalır. Oyuncunun anlattığı veya başkasından yapmasını istediği bir hareket tek başına bu ayarı başlatmaz.

Stüdyo ilk söz grubunun sonunu kuru kayıtta arar. Uygun arayı bulursa ses seviyesini en fazla 0,9 dB değiştirir. Hızlı yürüyüşte yalnızca iki kanalda da ayırt edebildiği hafif bir nefesi öne çıkarabilir. Yapay nefes eklemez, sözcükleri kesmez ve sesin perdesini değiştirmez. Ortak kayıtta oyuncu sınırları belirsizse veya yürüyüşe süre kalmadıysa bu ayarı atlar.

`zamanlama.json` içindeki `movement_voice` olaylarında `movement` hareketi, `rest_ms` korunan arayı, `breath_ms` ise öne çıkarılan nefesin süresini gösterir. Sıfır değeri, nefese müdahale edilmediği anlamına gelir.

**Masadan kalkıp kapıya gitme**

Yeni uyarlamalarda ve kısa provalarda `interaction_style = interaction-v1` otomatik açılır. Örneğin kaynakta Cem masadan kalkıp dış kapıyı açıyorsa senarist `direction` alanına “Sandalyeden kalkıp kapıya yürü. Dış kapıyı aç.” yazabilir. Stüdyo sandalye sesini ilk adımdan önce ve sandalyenin bulunduğu yerde tutar. Giysi hışırtısını adımların arasına, kapı kolunun sesini de yürüyüşten sonraki uygun konuşma boşluğuna yerleştirmeye çalışır. Konuşma süresini değiştirmez.

Sahnede `outside` alanı `rain` veya `street` ise dış kapı açılınca yağmur ya da sokak sesi belirginleşir. Aynı kapının hemen ardından kapandığı duyulursa bu ses geri çekilir. Kapanış belli değilse dış ses kısa sürede söner. Mutfak ve salon gibi iç kapılar bu dış sesi başlatmaz.

“Kapıyı aç” sözünü duymak tek başına efekt eklemez. Stüdyo karakterin sahnede o anda yaptığı hareketi, replik sınırlarını ve mevcut efektleri kontrol eder. Ortak kayıtta sınırlar belirsizse ya da süre çok kısaysa bazı hareketler sessiz kalabilir. Eski senaryolar kendi ayarlarını korur. `ses-kontrol.html` içindeki **Küçük hareketler** bölümünden eklenen sesleri dinleyebilirsin. `zamanlama.json` dosyasında `source` değeri `interaction` olan olaylar bu sesleri, `hinge_ms` ise kapı kolunun veya dilinin duyulduğu anı gösterir.

**Konuşma ve adımların aynı yolu izlemesi**

Yeni uyarlamalarda ve kısa provalarda `walking_style = walking-v1` otomatik açılır. Oyuncu yönergesine (`direction`) “Konuşurken pencereye doğru usulca yürü.” yazıldığında stüdyo, seçtiği ayakkabı kayıtlarında ayağın yere bastığı anları ölçer. Konuşanın sesi bu ritimle yer değiştirir. Yarı yolda durursa konumu sabit kalır. Bir sonraki repliğe vardığı noktadan başlar. İki kişilik sahnede “Ona doğru birkaç adım at.” yönergesi karşısındaki kişinin son konumunu hedefler.

Yalnızca pencereye bakmak, başka birine yürümesini söylemek veya geçmişte olanları aktarmak bu yürüyüşü başlatmaz. Ortak kayıtta konuşmacı sınırları doğrulanmamışsa yeni eşleme uygulanmaz. Elle verilmiş efektler ve sayısı belirlenmiş adımlar korunur. Daha önce kaydedilmiş senaryolarda bu ayar yoksa eski yürüyüş düzeni devam eder.

`ses-kontrol.html` içindeki **Hareketi dinle** bölümünde eşleşen adım sayısını görebilirsin. `zamanlama.json` içinde ilgili `movement` olayının `footfalls_ms` listesi, açılış süresi dâhil son miksteki basış anlarını verir.

**Hareketi kulaklıkta ve tek hoparlörde dinleme**

Yeni uyarlamalar ve oyunculuk provaları ayrı konuşma kanalında `spatial_style = perspective-v1` kullanır. Kulaklıkta oyuncunun hangi yönden geldiğini, tek hoparlörde ise doğrudan sesiyle odadan yansıyan sesin dengesi değiştikçe yaklaşıp uzaklaştığını duyabilirsin. Stüdyo bu geçişler için konuşmayı hızlandırmaz ve ses perdesini değiştirmez.

- “Hızla uzaklaş” ve “Ağır ağır uzaklaş” farklı yürüyüş süreleri verir. Uzun bir replikte oyuncu yürüyüşü bitirince vardığı yerde konuşmayı sürdürür. Adımlar da aynı yolu izler.
- “Başını Can’a çevir” sesin rengini ve yönünü hafifçe değiştirir. Oyuncu başını çevirdiğinde odanın öbür tarafına geçmez. “Soldan sağa geç” ise sesi dinleyicinin önünden geçirir.
- Replik sırasında bir kapı açılıyorsa stüdyo geçişi kapı sesiyle eşler. Oyuncu kapı kapanmadan önce geçer. İki odanın yankısı da aynı zamanlamayı izler.

Önce **ses-kontrol.html** içindeki **Hareketi dinle** düğmesiyle geçişi kulaklıkta dene. Sonra aynı kısmı tek hoparlörde dinleyerek uzaktaki kişinin sözlerinin anlaşılır kaldığını kontrol edebilirsin. Stüdyo elle belirlenmiş hareketleri ve konuşmacı geçişi doğrulanamayan kayıtları önceki ayarlarıyla işler. Eski senaryolarda bu özellik kendiliğinden açılmaz ve ek seslendirme isteği gerekmez.

**Pencereye yürüyüş, bakış ve eğilme.** Yeni diyalog ve prova kayıtları `movement_style = movement-v1` kullanır. Ayrı konuşma kanalıyla yapılan stüdyo miksinde “Pencereye yürüyüp son soruda başını Can’a çevir” yönergesi iki aşamada işlenir. Konuşan pencereye gider, adımları durduğunda yüzünü Can’a çevirir. Pencerenin odanın sağında olduğu varsayılır. Yürüyüş süresi, zemin ve konuşan kişiye göre tekil adım kayıtları seçilir. Baş dönüşü tek başına adım sesi oluşturmaz.

| Sahne yönergesi | Stüdyodaki karşılığı |
| --- | --- |
| Pencereye yürü. | `to_window` ile uzaklık ve yön birlikte değişir. |
| Arkanı dönerek cevap ver. | `turn_away` ile ses hafifçe kısılır ve tizler yumuşar. |
| Son sözde bakışı rafa yönelt. | Baş konuşmadaki uygun durakta döner. Oyuncunun yeri korunur. |
| Yere eğilerek konuş. | `bend` ile ses alçalır, doğrulunca önceki konumuna döner. |
| Ece’ye doğru yürüyüp yaklaş. | `approach` ile Ece’nin sahnedeki konumuna yaklaşılır. |

Sistem bu hareketleri oyuncunun `direction` alanında arar. Bir karakterin diğerine söylediği “Pencereye yürü” emri konuşanı hareket ettirmez. Anlatım, iç ses, telefon ve aktarılan olaylar bu yorumun dışında kalır. Replik sınırları tahminiyse otomatik bakış ve eğilme uygulanmaz. Hareketleri `ses-kontrol.html` içinde dinleyebilir, zamanlarını `zamanlama.json` içindeki `movement` olaylarından kontrol edebilirsin.

**Aynı odada ayrı kaydedilen oyuncular.** Yeni uyarlamalarda ve sahne provalarında stüdyo, aynı kapalı mekânda art arda konuşan oyuncular için ortak bir dinleme noktası kullanır. Odanın yankı seviyesini belirlerken her oyuncunun kayıtlarına eşit ağırlık verir. Böylece bir oyuncunun uzun bir konuşması odanın yankısını tek başına belirlemez. Karakterlerin yönleri, kapıya yürüyüşleri ve baş dönüşleri korunur. Elle belirlenen konumlar ve özellikle yakın ya da uzak konuşma talimatları önceliklidir.

İki ayrı kayıt arasındaki sessizlik 80–720 ms sürüyorsa stüdyo, uygun geçişlerde arka planın birden yükselmesini sınırlar. Bu ayar duraklama süresini değiştirmez. Anlatıcı, iç ses, telefon, farklı odalar, üst üste binen konuşmalar ve sınırı belirsiz replikler ortak yankı hesabına katılmaz. Tek parça kaydedilmiş bir konuşma kendi ayarını korur. Yeni bir mekân başladığında ortak yankı sıfırlanır.

`ses-kontrol.html` içindeki **Geçişi dinle** düğmesiyle soru ve cevabı birlikte dinleyebilirsin. `zamanlama.json` içinde `shared_room` işareti ortak oda ayarını, varsa `bridge_ms` ortam sesi dengelenen aralığı gösterir. `kontrol.json` içinde `shared_rooms` bu ayarın uygulandığı konuşma gruplarının sayısıdır. Bu işlem ayrı konuşma kanalı olan `room_style = shared-room-v1` senaryolarında çalışır. Ek bir seslendirme isteği gönderilmez. Eski senaryolardaki kayıtlar kendiliğinden değişmez.

| Sahnedeki durum | Hareket seçimi |
| --- | --- |
| Kişi hemen yanında konuşuyor | `near` |
| Aynı mekânın öteki ucundan sesleniyor | `far` |
| Yan odadan veya kapı arkasından konuşuyor | `next_room` veya `behind_door` |
| Konuşurken yaklaşıyor veya uzaklaşıyor | `approach` veya `away` |
| Kapıya doğru yürüyor | `to_door` |
| İçeri giriyor veya odadan çıkıyor | `enter_room` veya `leave_room` |

Konum aynı sahnede cevaplar boyunca korunur. Kapı açıldığında duvarın sesi perdeleme etkisi azalır. `near` ve `far` seçimi kendi başına adım sesi eklemez. Birden fazla muhatap varsa sistem yalnız açıkça tanıdığı kişiye özel bir yönlendirme yapar. İç ses, anlatıcı ve telefon konuşmaları bu işlemin dışında kalır. Oyuncunun belirgin bir fiziksel durumu veya fısıltı talimatı varsa o öncelik kazanır.

**Yürürken başını çevirme** yeni uyarlamalarda ve sahne provalarında çalışır. Örneğin Deniz kapıya ilerlerken Can’a dönüyorsa `movement` alanı `to_door`, `direction` alanı “Kapıya doğru yürü. Son soruda başını Can’a çevir.” olabilir. Adımlar kapıya ilerlerken son soru Can’a yönelir. Deniz’in mikrofona uzaklığı ve bir sonraki replikteki yeri korunur. “Bir an başını Can’a çevir” dendiğinde vakit varsa ses yeniden eski yönüne döner. Tek başına baş dönüşü adım sesi üretmez.

Stüdyo dönüşü replikteki uygun bir duraklamaya denk getirir. Duraklama bulamazsa replik süresine göre yumuşak bir geçiş yapar. Bu zamanlama yaklaşık hesaplanır. Kimin konuştuğu veya kime dönüldüğü belirsizse, sesler üst üste biniyorsa ya da replik yarım saniye kadar kısaysa ek dönüş uygulanmaz. Elle seçtiğin hareket önceliklidir. Önceden kaydedilen senaryolar eski hareket kurallarını korur.

Kuru ses kanalıyla hazırlanmış stüdyo çıktısında `ses-kontrol.html` içindeki **Konuşma mesafesi** bölümünden örnekleri dinleyebilirsin. Hareket örneklerinde baş dönüşünün zamanı ve hedef kişi de görünür. `zamanlama.json` dosyasındaki hareket kaydının `facing` alanı dönüşün son MP3 üzerindeki başlangıç ve bitiş zamanını milisaniye cinsinden verir. `dinle.html` içindeki hareket alanından konumu elle değiştirebilirsin. Yeniden mikslemek mevcut oyuncu kaydının mekândaki duyuluşunu değiştirir. Yeni oyunculuk talimatları yalnız yeni senaryolarda seslendirme sırasında uygulanır.

### Fiziksel durum ve toparlanma

Yeni kitaplarda senarist, kaynakta açıkça görülen geçici bir hâli ilgili oyuncunun ilk repliğinde `physical_state` ile işaretler. Bu özellik kısa ve uzun bölümlerde otomatik çalışır. Ayrı bir ayar veya ek senaryo isteği gerekmez.

| Sahnedeki durum | İşaret | Oyunculuk |
| --- | --- | --- |
| Koşudan sonra soluğu kesilmiş | `winded` | En fazla üç sözcüğü tek kısa solukta söyler. Uzun cümlede anlam aralarında toparlanır, son heceyi korur. |
| Öfkeyle ayağa kalkıyor | `rising_angry` ve `emotion=anger` | Kalkışın enerjisi ilk vurguda duyulur. Öfkesini tutan bir karakter ilk sözü daha ölçülü söyler. |
| Ağır bir nesneyi kaldırıyor | `lifting` | İlk vurguda ağırlığı hissettirir, son heceyi açık tutar. |
| Yük taşıyor | `carrying` | Uzun sözleri kısa anlam öbeklerine ayırıp aralarda soluk alır. |
| Yükü indiriyor veya devrediyor | `setting_down` | Yük elinden çıkarken soluğu açılır, sonraki yakın cevabında kendi ritmine döner. |
| Merdiven veya yokuş çıkıyor | `climbing` | Adım arasında konuşur, uzun cümlede nefesini tazeler. |
| Yürüyor | `walking` | Adımları konuşmasına hafifçe yansır, soluğu rahat kalır. |
| Uykudan yeni uyanmış | `waking` | İlk söze biraz ağır girer, dikkati açıldıkça doğal hızına döner. |
| Ağlamasını tutuyor | `holding_tears` | Kısa sözde ses bir an hafifçe titreyip durulur. Uzun sözde ilk vurgudan sonra oyuncu yavaşça toparlanır. |
| Toparlanmış | `steady` | O kişinin geçici hâlini bitirir. |

**Koşu ve tırmanıştan sonra** yeni uyarlama ve provalarda `recovery_style = breath-recovery-v1` otomatik açılır. Sistem her oyuncunun soluğunu ayrı takip eder. Koşarak gelen ya da hızlı tırmanışı bitiren oyuncu ilk söze kısa solukla girer. Yakın bir sonraki cevabında soluğu biraz açılır. Sonraki sözünde doğal ritmine döner. Başka biri araya girerse onun konuşma süresi hesaba katılır.

Merdiveni hâlâ çıkan oyuncuya `climbing` verilir. “Merdivenleri çıkmaya devam et.” notuyla aynı efor korunur. “Sahanlıkta dur.” gibi bir not geldiğinde toparlanma başlar. Oyuncu daha ilk repliğinde merdiveni hızla çıkmışsa `winded` ve “Merdivenleri hızla çıktın.” yeterlidir. Replikte merdivenden söz edilmesi veya adım efekti duyulması bu ayarı başlatmaz.

Kayıttan önce sistem hece sayısından ve yazılı duraklardan süreyi tahmin eder. Yaklaşık 6,5 saniye geçince ara aşamayı atlar. 12,5 saniye geçince eski yorgunluğu bırakır. Bunlar oyunculuk planındaki yaklaşık sürelerdir. Stüdyo kaydın hızını veya perdesini değiştirmez. `steady` ilgili oyuncunun toparlanmasını hemen bitirir. Sahne değişikliği, zaman atlaması, iç ses, anlatım ve aktarılan olaylarda takip sıfırlanır. Çakışan talimatlarda söz kesme ve özel duygu yönergeleri önceliklidir.

Diğer geçici hâllerde aynı oyuncunun en fazla bir sonraki yakın cevabına toparlanma notu verilir. Örneğin öfkeyle ayağa kalkan oyuncu ikinci sözünde kendi hızına dönerken öfkesini vurguda taşıyabilir.

Yeni yapımlarda oyuncunun hareketi senaryodaki işaretten veya o repliğin oyunculuk notundan alınır. Örneğin “Ağır bavulu Can’a uzat” notu bavulu uzatan kişinin soluğunu etkiler. “Can yükü indirirken konuş” notunda konuşan kişiye yük taşıma talimatı verilmez. Duraklama tek başına yükün bırakıldığı anlamına gelmez.

Oyuncu nefes ve ritim talimatını seslendirme sırasında alır. Stüdyo, uygun bir konuşma kaydında ilk cümle sınırına denk gelen 150–1.050 ms arası bir durak bulursa iki yanındaki vurguyu en fazla 0,85 dB ayarlar. Durağın içindeki ses, ses perdesi ve süre korunur. Çakışan konuşmalarda veya sınır güvenle bulunamadığında bu ayar atlanır. Uygulanan ayarlarda durağın süresi `ses-kontrol.html` içinde görünür. Ek model isteği gerekmez.

Yeni kayıtlarda ağlamasını tutan oyuncu bir sonraki cevabında hüznü sürse bile kendi ritmine döner. Araya giren konuşma 28 sözcüğü aşarsa bu bağ kesilir. İlk repliğin uzunluğu bu hesaba katılmaz. Senarist aynı anda tekrar işaret verse bile titreme peş peşe uygulanmaz. Yalnızca üzülmek, özlemek veya birinin ağladığını söylemek yeterli değildir. Bu yorum seslendirme sırasında istenir. Kayıt sonrasında yapay titreşim eklenmez.

Stüdyo, işaretli replikteki doğal soluğu korur. Hazır nefes, esneme veya hıçkırık efekti eklemez. Bu kayıtları oyuncunun kalıcı sesine örnek seçmez. Eski kayıtlar ve yarım kalmış bölümlerin kayıtlı talimatları korunur.

`dinle.html` içinde karakterin yanında durumunu görebilirsin. `ses-kontrol.html` içindeki **Fiziksel durum ve toparlanma** bölümünde **Tüm aşamaları sırayla dinle** ile aynı oyuncunun repliklerini karşılaştır. İki replik varsa **İkisini sırayla dinle** görünür. Bu işaretler yönetmenlik talimatını gösterir. Ses modelinin yorumu kayıttan kayda değişebilir.

**Kısa oyunculuk provası → Beşinci Kat** seçeneğinde Elif’in ilk, üçüncü ve beşinci repliklerini karşılaştırabilirsin. Canlı prova mevcut ses ve kelime kontrolü kotasını kullanır. Yalnızca yönergeleri çevrimdışı görmek için `python3 -B scene_rehearsal.py --scene besinci-kat` çalıştır.

### Nefes açılırken duygunun sürmesi

Yeni uyarlama ve provalarda `effort_emotion_style = effort-emotion-v1` otomatik açılır. Koşu, tırmanış, hızlı yürüyüş veya ağır bir yükle uğraşma sırasında oyuncu nefes ve vurguyu birlikte tarif eden tek bir yönerge alır. Bunun için ek ses isteği yapılmaz.

Örneğin koşarak gelen bir karakter kaygıyla haber veriyorsa aynı replikte `physical_state=winded` ve `emotion=worry` kullanılabilir. Kaygının nedeni sürüyorsa `emotion_hold=true` yazılır. Karakterin soluğu düzelse bile kaygısı son vurguda duyulabilir. Yeni bir tehlikeyle `emotion=fear` başlayabilir. Tehlike geçince `emotion=relief` yazılır. Başka birinin tesellisi tek başına kaygıyı bitirmez. `physical_state=steady` nefes takibini bitirir.

**Kısa oyunculuk provası → Kırmızı Uçurtma** sahnesinde Elif'in üç repliğini `ses-kontrol.html` içindeki **Fiziksel durum ve toparlanma** bölümünden sırayla dinleyebilirsin. İlk sözünde kaygılı ve soluksuz, ikinci sözünde daha rahat nefes alırken daha korkmuş, üçüncüsünde ise rahatlamış olmalı. Düğmelerdeki duygu adları oyuncuya verilen yönergeyi gösterir. Ses modelinin bunu ne kadar iyi oynadığını dinleyerek değerlendir.

Canlı prova mevcut ses ve kelime kontrolü kotasını kullanır. Çevrimdışı prova planını görmek için `python3 -B scene_rehearsal.py --scene kirmizi-ucurtma` çalıştır. Eski senaryolar önceki ayarlarıyla devam eder.

### Kitabın türü ve sahnenin havası

Yeni bir kitap için **Ana müzik** seçimini **otomatik** bırak. Senarist kısa ve uzun yapımlarda uyarlamanın genel türünü (`theme`) ve gerektiğinde her sahnenin havasını (`scene_tone`) aynı senaryo istekleri içinde seçer. Örneğin bir polisiye içinde iki arkadaş şakalaşırken komedi, birinin takip edildiklerini fark ettiği sahnede gerilim kullanabilir. Ayrı bir hava belirtilmeyen sahne ana temaya döner.

| Sahne | Oyunculuk ve müzik |
| --- | --- |
| Polisiye, dram, macera, gerilim, tarih | Ayrıntı, duygu, hareket, tetikte olma veya hitap biçimi öne çıkar. |
| Romantik | Sıcak konuşma, cevaba alan bırakan esler ve yumuşak tuş sesleri |
| Korku | Normal sesle temkinli konuşma, daha uzun bekleyiş ve alçak yaylılar |
| Fantastik | Ölçülü hayret ve yankılı, cam tınılı notalar |
| Komedi | Ciddi söylenen espri, çevik cevap ve aralıklı kısa notalar |
| Bilim kurgu | Terimleri doğal söyleyiş ve elektronik ritim |

Sahne havası oyuncunun sesini, yaşını veya aksanını yeniden seçmez. Belirgin bir oyunculuk talimatı, özel tepki veya iç ses varsa öncelik ondadır. Ritim ayarı yalnız uygun konuşma boşluklarını kısaltır. Başka bir müzik seçersen stüdyo tüm sahnelerde o temayı kullanır. `kapali` müziği tamamen kapatır. Açık sessizlik ve müzik giriş işaretleri geçerliliğini korur.

`dinle.html` sahne havasını gösterir. `ses-kontrol.html` içindeki **Sahne havası ve müzik** bölümünden geçişleri karşılaştırabilirsin. Kayıtlı eski senaryolar otomatik olarak yeniden yorumlanmaz. Mevcut kaydı stüdyoda mikslemek oyuncuların söyleyişini değiştirmez.

### Sahne yorumu, dönem ve müzik

**Replik içinde vurgu** bölümünde çağrının ricaya dönmesi, tereddüdün karara dönüşmesi ve itirafın ardından gelen açıklama gibi anları dinleyebilirsin. Stüdyo, oyuncunun gerçekten durakladığı yerleri ölçer. Uygun repliklerde her söz grubunun ses düzeyini ayrı ayarlar. İlk söze iki kez vurgu uygulamaz. Soluklanma ve telaş anlarında oyuncunun nefesini korur. Konuşmayı hızlandırmaz, yapay nefes eklemez. Anlatıcı, iç ses ve üst üste konuşmalar bu işlemin dışında kalır.

Yeni senaryolardaki oyunculuk yönergeleri tepkiyi ve duyguyu kısa bir talimatta birleştirir. Yarım kalan bölümlerin mevcut sesleri ve kayıt talimatları korunur. Eski kayıtları yeniden seslendirmeden stüdyo ayarlarını denemek için **Efekt yönetmeniyle önizle** işlemini kullanabilirsin.

**Müzik ve oyunculuk** bölümünde fon müziğinin konuşmaya göre değiştiği anlardan örnekler dinleyebilirsin. Stüdyo, belirgin bir itiraf öncesinde soruları izler ve cevabın başında müziği susturur. Ortak kayıtta ölçülmüş bir durak yoksa bu kesmeyi yapmaz. Hazır polisiye müziğinde, gerilim veya nabız ritmi seçilmişse ve o aralıkta fon yoksa kısa bir müzik cümlesi de girebilir. Müziksiz sahneler ve elle seçilmiş müzik girişleri korunur.

Bir ipucunun ardından gelen fark edişte ve şüphe içeren sorularda mevcut müziğin şiddeti kademeli değişir. Oyuncu uzaklaşırken ya da cevabını tartarken fon kısılır. Ses kayıtları ve efektlerin zamanları aynı kalır. Zamanlama dosyasındaki `dynamic` işaretleri ve dinleme paneli son miksin saatini kullanır.

Stüdyo miksinde senarist, o anda gerçekleşen hareketleri (action_frame = present) ve sonradan anlatılan olayları (reported) ayrı repliklere yazar. Eski senaryolarda sistem aynı sahnedeki soruyu, yanıtı ve zaman ifadelerini inceler. Tanığın anlattığı merdiven çıkışını otomatik olarak seslendirmez. Yapım dosyasında elle belirlediğin efektler önceliklidir. Aynı replik hem anı hem güncel hareket içeriyorsa en güvenilir sonuç için ikiye ayır.

Anlatıcıya geçerken sistem ayrı kayıtlardaki sessizliği gerektiğinde uzatır. Birine çarpma ve ardından kitapların düşmesi gibi bağlantılı hareketlerde ilk darbeyi konuşmadaki uygun boşluğa yerleştirir. Zaman çizelgesinde bridge ile eklenen süreyi, diction ile dinlenip düzeltilen telaffuzları bulabilirsin.

Yeni kayıtlarda benzer seslerin karışabileceği sözcükler için oyuncuya kısa bir söyleyiş notu verilir. Onaylı seslerde kendiliğinden hece değiştirilmez. mixes/diction.json içindeki elle incelenmiş düzeltmeler yalnızca aynı anlatıcının eşleşen tekli kayıtlarında ve ses denetimi geçerse stüdyo kopyasına uygulanır. Kaynak sesler ve onaylı kayıtlar korunur.

### Uzun cümlelerde nefes ve duraklama

Yeni bir kitap için `stories` içine farklı isimli bir TXT yükle. **Radyo tiyatrosu → Pilot üret** adımında dosyayı seç. Tek dosyada **Seri adı** alanını boş bırakırsan kitap kendi dosya adına göre bir kadro alır. Aynı serinin ayrı dosyalardaki bölümlerinde aynı seri adını kullan. Anlatan karakteri elle seçersen o eserde geçen bir ad gir.

Yeni uyarlamalarda replik metni korunur. Anlatıcı veya oyuncu uzun bir cümlede iki düşünceyi birbirine bağlıyorsa, yönergede yer olduğunda bir kez kısa bir nefes payı önerilir. Kısa cevaplar, telaşlı söz kesmeler ve özel nefes yönergeleri korunur. Yarım kalmış işlerin kayıtlı söyleyiş ayarları değişmez.

**Duygu ve nefes** yeni uyarlamalarda her oyuncunun kendi sahne yönergesini izler. Heyecan arttığında soluklar hafifçe sıklaşabilir. Telaşta kısa soluklarla da son heceyi duyurması, rahatlamada ise iç çekmeden kendi hızına dönmesi istenir. Başkasının heyecanından söz etmek tek başına yeterli değildir. `ses-kontrol.html` içindeki **Duygu ve nefes** kartları bu yönergelerin verildiği replikleri dinletir. `zamanlama.json` içindeki `breath_reading` oyuncuya verilen yönergeyi gösterir. Nefesin nasıl duyulduğunu kayıttan kontrol et.

Uzun bir cümlede virgül olmasa da “vardığımızda” gibi tek ve belirgin bir zaman ifadesinin ardından kısa bir pay önerilebilir. Stüdyo böyle bir aralığı ancak iki komşu kelimenin zamanları doğrulanmışsa ve araları sessizse uzatır. Nefesin duyulduğu aralık korunur.

Stüdyo, cümle içinde doğru yerde zaten bir sessizlik varsa ve iki kanal da uygunsa bu araya 45–105 ms ekleyebilir. Aynı replikte en fazla bir kez uygular. Belirsiz bir ortak kayıtta doğrulanmış kelime zamanları yoksa veya aralıkta bir ses varsa düzenlemeyi atlar. Konuşmanın hızı ve ses perdesi korunur. Yeni nefes örneği veya seslendirme isteği eklenmez.

Bir düzenleme yapılırsa **`ses-kontrol.html` → Diğer stüdyo kontrolleri ve oyunculuk örnekleri → Cümle içinde nefes** bölümünde önceki ve sonraki durak sürelerini karşılaştırıp son miksi dinleyebilirsin. `zamanlama.json` içindeki `breath_space` kayıtları aynı aralığı gösterir.

### Konuşma hızı ve hece netliği

Stüdyo, müzik ve efektlerden ayrı konuşma kanalını otomatik inceler. **`ses-kontrol.html` → Son dinleme → Konuşma hızı ve hece netliği** bölümünde hızları karşılaştırabilir ve ilgili repliği dinleyebilirsin. Şüpheli kesitler `son-dinleme.mp3` içine de girer. Ölçümler ve son MP3 üzerindeki zamanlar `kontrol.json` içindeki `final_check.speech` ve `final_check.findings` alanlarındadır.

- Metindeki ünlülerden yaklaşık hece sayısı çıkarılır. Hız hesabında uzun duraklamalar dışarıda bırakılır. En az üç uygun başka replik olduğunda aynı karakterin diyalog, iç ses ve anlatım hızları ayrı ayrı karşılaştırılır.
- Sistem kısa süreli hızlanmaları ve hızlı konuşmada birbirinden zor ayrılan ses vurgularını işaretler. Doğrulanmış kelime zamanları varsa çevresine göre hem kısa hem zayıf kalan çok heceli sözcükleri de arar. Telaşlı oyunculukta hız uyarısı için daha yüksek eşik kullanır.
- Konuşmacı geçişleri güvenilir biçimde ayrılamazsa ortak kayda tek ölçüm verilir. Üst üste konuşmalar, rakam içeren metinler ve sekiz heceden kısa kayıtlar hız karşılaştırmasına girmez. Kelime kontrolü başarısız olan kısa provada yalnızca taslağa göre tahmini ortak hız günlüğe yazılır.

Bu işaretler dinlemeye yardımcı olur. Tek başlarına bir hecenin yutulduğunu kesinleştirmez. Hız denetimi sesi değiştirmez, üretimi durdurmaz ve yeni API isteği göndermez.

**Kısa sözcüklerin duyulması.** Yeni senaryolarda anlatıcı veya oyuncu “bunu da”, “seni de”, “onu mu” gibi bir ifade kullanıyorsa, yönergede yer olduğu sürece replik başına bir kısa söyleyiş notu alır. Örneğin “bunu da” sözünde “nu” hecesini tamamlaması istenir. Repliğin metni, noktalaması ve oyuncu seçimi değişmez. Daha önce kaydedilmiş senaryoların ilk okuma yönergeleri korunur.

Üretimde **`kelime`** denetimini seçin. Döküm metinle uyuşmazsa sistem önce aynı sesi senaryoyu göstermeden tekrar denetler. “Bunu da” yerine “bunda” duyulması veya olumsuzluk ekinin kaybolması kabul edilmez. Uyuşmazlık sürerse sistem en fazla üç sözcüklük hedefi saklar. Ortak kayıtta hangi repliğin etkilendiği belirlenebilirse yeni söyleyiş notunu yalnız o oyuncuya verir. İki oyuncu birlikte bir kez daha dener. Bu da başarısız olursa replikler ayrı kaydedilip doğrulanır. **`teknik`** mod kelimeleri karşılaştırmaz. Tek kayıtlık sahne provası hatayı bildirir ve otomatik olarak yeni ses üretmez.

**Duygu sürekliliği** her oyuncu için ayrı izlenir. Senaryo yazarı, aynı konuşma iki sahneye ayrıldığında ikinci sahneyi `continues: true` olarak işaretleyebilir. Bu durumda araya kısa bir anlatım girse bile (en fazla 20 sözcük) aynı oyuncu konuşmasını önceki duygusuyla sürdürebilir. Zaman atlamasında, tanık aktarımında veya `continues: false` ile başlayan yeni bir sahnede bu bağ kurulmaz. İşaret yoksa sistem aynı mekândaki doğrudan soru ve cevap geçişlerine bakar.

**Sahne değiştiğinde** karakter bir tartışmadan çıkıp hemen sokaktaki arkadaşına “Araba burada mı?” diye sorabilir. İlk vurguda öfkesini biraz duyurur. “Anahtarı verir misin?” derken yumuşar, “Sağ ol” derken doğal ritmine döner. Arkadaşı bu tartışmayı yaşamış gibi cevap vermez.

Yeni uyarlamalarda senaryo yazarı, aynı karakterin hemen başka bir yere veya konuşmaya geçtiği sahnede `immediate_followup` alanını `true` yapar ve `continues` alanını boş bırakır. Bu işareti elle eklemen gerekmez. Öfke, kaygı, korku, mahcubiyet ve sevinç en fazla üç, hüzün en fazla beş yanıtta hafifler. Yalnızca karakterin kendi yanıtları sayılır. Yeni bir sahne açılması sayacı başa döndürmez. Barışma, yeni bir olay ve özellikle sürmesi istenen duygular önceliklidir.

**Karakterin duygusal hafızası.** Yeni uyarlamalarda oyuncunun geçici tepkisiyle yaşadığı olayın etkisi ayrı izlenir. Örneğin bir kayıp haberi alan karakter “Ben giderim” derken kararını net söyler. İlk sözünde hüznü hissedilebilir. Sonraki cevabında sesini toparlar. Anlatıcının ve karşı oyuncunun kendi duyguları korunur.

Doğrudan verilen bir kayıp haberi için otomatik takip en fazla karakterin kendi beş sonraki cevabı boyunca sürer. Senarist kaygı, korku, öfke, hüzün veya mahcubiyetin nedeni devam ediyorsa başlangıçta `emotion_hold` alanını açabilir. O durumda geçici şaşkınlık, telaş, kararlılık veya tereddütten sonra asıl duygu yeniden sezilebilir. Açıkça rahatlama, nötrleşme, yeni bir baskın duygu ya da sahnede zaman atlaması bu takibi sonlandırır. Aynı kitapta yeni bir bölüm açıldığında önceki bölümün duygusu otomatik taşınmaz.

Uzun uyarlamalarda senaryo yazarı bu bilgiyi sahneler arasında ve taslaktan devam ederken kullanır. Stüdyoda **`ses-kontrol.html` → Diğer stüdyo kontrolleri ve oyunculuk örnekleri → Duygu geçişleri** bölümünden aynı karakterin cevaplarını sırayla dinleyebilirsin. Etiketler planlanan oyunculuk yönünü gösterir. Yarım kalan ses kayıtları kendi kayıtlı ayarlarıyla sürer.

Yeni senaryolarda bir olayın etkisi sürüyorsa yazar, karakterin kaygı, korku, üzüntü, öfke veya mahcubiyetini `emotion_hold: true` ile koruyabilir. Böylece örneğin tehlike geçmeden kaygı kendiliğinden sönmez. İki kişilik konuşmalarda “Sakin ol” gibi bir teselli kaygıyı hafifletebilir. “Peşimizdeler!” gibi doğrudan bir uyarı kaygıyı yeniden artırabilir. Bu çıkarım sınırlı bir ifade listesi kullanır. Sorular, alıntılar ve dolaylı anlatımlar için uygulanmaz. `emotion: relief` rahatlamayı, `emotion: neutral` duygunun sona erdiğini belirtir.

Yeni repliklerin oyunculuk yönergeleri hazırlanırken bu geçişler hesaba katılır. Kayıtlı yapımlar sürdürüldüğünde eski seslendirme yönergeleri korunur. Stüdyo, hazır kayıtlarda uygun repliklerin ses düzeyini hafifçe şekillendirebilir. **Duygu geçişleri** bölümünde aynı oyuncunun sözlerini ayrı ayrı veya **Sahne içinde dinle** düğmesiyle araya giren yanıtlarla birlikte dinleyebilirsin. Uzun konuşmalarda en fazla 45 saniyelik bir kesit seçilir.

Yeni yapımlarda repliğin başında önceki duygunun izi korunabilir. Örneğin kaygıdan korkuya geçen oyuncu ilk kelimeyi kaygıyla söylerken korkuyu giderek duyurur. Oyuncu üzüntüsünü şakayla gizlemeye çalışıyorsa gülüşün altında aynı his kalabilir. Geçici duygular karakterin kendi cevapları boyunca giderek hafifler. Örneğin şaşkınlık bir cevap, geçici hüzün en fazla beş cevap boyunca taşınır. Diğer kişilerin replikleri bu süreyi tüketmez. Açık oyunculuk yönergeleri ve `emotion` seçimi önceliklidir.

İki kişilik bir konuşmada bir oyuncu diğerine yakınını kaybettiğini açıkça söylüyorsa sistem cevap için kısa bir duraklama ve konuşurken toparlanma yönergesi önerebilir. Belirsiz konuşmalarda, alıntılarda ve sorularda bu çıkarımdan kaçınır. Senarist uzun bölümün sonraki sahnesini yazarken son sözlerle birlikte her karakterin o andaki duygusunu da alır. Duraklatılan uyarlamaya devam ederken bu bilgi kayıtlı sahnelerden tekrar hesaplanır. Ayrı bir model çağrısı yapılmaz.

**Duygusal tepkiler** yeni senaryolarda cevabın nasıl başlayacağını da yönlendirir. Kayıp haberinde veya iki kişi arasında “Kötü haberi sindir” yönergesi verildiğinde oyuncudan önce kısa bir nefes alması istenir. Şaşkınlık bir anlık duraklamayla duyulabilir. Öfkeli itirazın hızı, o kitaptaki karakterin `speech.anger` özelliğine göre değişir. Örneğin kontrollü biri ilk sözü tartarken keskin biri çabuk karşılık verebilir. Aynı duygu sonraki repliklere taşındığında ilk tepki tekrarlanmaz.

Önceden kayıtlı bir bölümün seslendirme talimatları korunur. Ayrı konuşma kanalı olan stüdyo mikslerinde sistem mevcut nefesi korur ve gerçek sessizlikleri ölçer. Keskin bir itirazdaki iki cümle arasında yalnızca doğrulanmış kelime zamanları ve iki kanalda da sessizlik varsa en çok 105 ms kısaltma yapabilir. Konuşma hızını dijital olarak değiştirmez ve yapay nefes eklemez. `ses-kontrol.html` içinde **Duygusal tepkiler** görünüyorsa önceki sözü ve karşılığını birlikte dinleyebilirsin. Gösterilen süre farkları kurgu değişikliğini belirtir.

**Bir karakter diğerine çıkıştığında** yeni uyarlamalarda karşılık veren oyuncunun tavrı da planlanır. Kaynakta yeterli ipucu varsa senarist, o kitabın oyuncu kartına `speech.conflict` alanını ekler. Bu özellik sonraki bölümlerde karakterin adıyla eşleşir. Aynı isimli başka bir kitabın karakterine aktarılmaz.

| Karakterin alışkanlığı | Cevabın oynanışı |
| --- | --- |
| Çekinir | İlk sözden önce bir an bekler, sonra toparlanır. |
| Kendini savunur | Sözün bitmesini bekler, itirazını net söyler ve açıklarken yumuşar. |
| Yatıştırır | Karşısındakinin öfkesine kapılmadan güven veren bir sesle cevap verir. |

O andaki yönerge ve repliğin anlamı önceliklidir. Örneğin normalde çekinen biri “Ben yapmadım” diyorsa bu kez kendini savunabilir. Sistem, sahnede yeni veya artan bir öfke ve doğrudan hitap arar. Üç veya daha fazla konuşmacı varsa tepkiyi kime yönelteceğini belirlemek için isimle hitap bekler. Geçmişteki bir konuşmanın aktarımında, belirsiz bir hitapta veya oyuncunun tepkisini gizlediği yerde bu çıkarımı yapmaz. Sözcük eklemez. Ek ses isteği yapmaz.

**Sesini yükseltme ve öfkeyi dizginleme** ilk karşılığın oynanışını değiştirir. Senarist kaynakta açık bir işaret varsa ilk oyuncuya “Sesini yükselt.” veya “Öfkeni dizginle.” yönergesi verir. Sistem bu notu dinleyenin o kitaptaki alışkanlıklarıyla birlikte değerlendirir. Ünlem tek başına yeterli değildir.

Örneğin “Bunu neden yaptın?” sorusuna verilen “Bir dakika, anlatayım.” cevabında şu farklar hedeflenir.

| Dinleyen kişi | Karşısındaki sesini yükselttiğinde | Karşısındaki öfkesini tuttuğunda |
| --- | --- | --- |
| Çekiniyor | Kolay irkiliyorsa bir an irkilip toparlanır. Soğukkanlıysa nefesini sabit tutar. Diğer durumlarda sesini biraz alçaltır. | Gerilimi sezerek ilk sözü tartar. |
| Kendini savunuyor | Sözün sonunu bekler ve ilk vurguyu sert verir. | Kısa bir an düşünür ve ölçülü itiraz eder. |
| Yatıştırıyor | Kısa bir duraklamayla gerilimi düşürür. | İlk sözcükten itibaren güven vermeye çalışır. |

Kalabalık sahnede kayıtlı lakap da tek bir kişiyi belirtebilir. Birden fazla kişiye sesleniliyorsa bu tepki seçilmez. Stüdyo ölçülebilen sessizlikte cevabın girişini ayarlayabilir. Konuşmacı sınırı tahminiyse, sözcük aralığa taşıyorsa veya arada nefes varsa bu ayarı atlar.

`ses-kontrol.html` içindeki **Duygusal tepkiler** bölümünde “Mert → Ada” satırından önce Mert’in çıkışını, sonra Ada’nın karşılığını dinleyebilirsin. Buradaki ve `dinle.html` içindeki tepki adları senaryodaki oyunculuk hedefidir. Sistem ses kaydından duygu teşhisi yapmaz. Kayıttan devam ederken eski oyunculuk talimatları korunur.

### Tartışmanın ardından

Yeni uyarlamalarda karşılıklı konuşmadaki gerginlik iki kişi için ayrı ayrı izlenir. İlk çıkış ve ilk tepkinin ardından her oyuncunun en fazla üç cevabında tartışmanın izi giderek azalabilir. Birinin kendini savunması, çekinmesi veya karşısındakini yatıştırması bu geçişi etkiler. Anlatıcının kısa bir araya girmesi oyuncuların cevap hakkını tüketmez. Zaman atlaması, yeni bir konuşmacı ya da bağlantısız bir sahne bu takibi sonlandırır.

İki kişi arasında “Özür dilerim” sözü gerilimi azaltabilir. “Özrünü kabul ediyorum” ile bu tartışmanın etkisi sona erer. “Özrünü kabul etmiyorum” ile gerginlik yeniden artabilir. Bu geçişler açık Türkçe ifadelerle sınırlıdır. Yeni bir tartışma veya özür cümlesi eklenmez. Yazarın açık duygu ve süreklilik işaretleri önceliklidir.

Yeni kayıtlarda oyunculuk yönergeleri otomatik hazırlanır. Yarım kalan kayıtların talimatları korunur. Stüdyoda ayrı konuşma kanalı varsa sonraki cevapların vurgusu hafifçe değişebilir. İlk gergin cevap fazla hızlı gelirse iki kanalda doğrulanan kısa bir sessizlik en fazla 145 ms uzatılabilir. Örnekleri dinlemek için `ses-kontrol.html` içinde **Tartışmanın ardından** bölümünü aç. Bu bölüm, böyle bir geçiş saptandığında görünür.

**Dinleme kontrolü** için arşivi çıkarıp önizlemede `onizleme-kontrol.html`, tam stüdyo çıktısında `ses-kontrol.html` dosyasını aç. MP3 dosyasını aynı klasörde tut. **Duygu geçişleri** bölümünde aynı karakterin bağlantılı repliklerini **Geçişi sırayla dinle** düğmesiyle dinleyebilirsin. Etiketler senaryodaki oyunculuk hedefini gösterir. Yalnızca iki veya daha fazla uygun replik bulunduğunda bu bölüm görünür. Oyuncu karşılaştırma düğmeleri aynı karakter ve anlatım kipindeki iki ayrı kayıttan kısa kesitler çalar. Ortak kayıtlarda kesitlerin başlangıçları yaklaşık olabilir.

**Son dinleme** için `dinle.html` içinden **Kontrolü aç** bağlantısına veya doğrudan `ses-kontrol.html` dosyasına git. **İşaretleri sırayla dinle** birden fazla kesit olduğunda görünür. Düğmeler tam bölümdeki zamanı gösterir. Diğer örnekleri görmek için **Diğer stüdyo kontrolleri ve oyunculuk örnekleri** bölümünü aç. En yüksek 100 milisaniye, dinleme örneğidir. Tek başına bir uyarı sayılmaz.

Son taramada işaret kalırsa stüdyo arşivine `son-dinleme.mp3`, stüdyo önizlemesine `onizleme-son-dinleme.mp3` eklenir. Bu kısa dosyada yalnızca kontrol gereken yerler, yakınındaki konuşmalar ve gerekiyorsa karşılaştırma repliği bulunur. Yakın uyarılar tek kesitte birleştirilebilir. Kesitler arasına 350 ms ara konur. Kısa dosyadaki konumu her kartın **Kısa MP3** satırında görebilirsin. Ana MP3 değişmez. İşaret yoksa ek dosya oluşturulmaz. Kısa MP3 hazırlanamazsa işaretleri kontrol sayfasından dinleyebilirsin.

- Tarama stüdyonun dışa aktardığı MP3’ü tekrar açar ve ani yükselmeleri önceki güçlü seslerle karşılaştırır. Ayrı konuşma kanalı olmayan eski kayıtlarda yalnızca bu kontrol çalışır.
- Ayrı konuşma kanalı varsa sistem bu kayıtla MP3’ü karşılaştırarak olası ses kesintilerini arar. Başlangıcı ve sonu bilinen, üst üste binmeyen repliklerde ilk veya son hecenin kesilmiş olabileceği anları da işaretler. Efektlerin dengelenmesinden sonra konuşmayla aynı frekans aralığında en az 100 ms boyunca rekabet eden efektler ayrıca kontrol edilir.
- **Ortak kayıtlardaki konuşmacı geçişleri** aynı kayıtta karşılıklı söylenen 2–6 repliği de denetler. Stüdyo, konuşma kanalındaki duraklamaları doğrulanmış sözcük zamanlarıyla karşılaştırır. Sözcük zamanları yoksa senaryodaki konuşma sırasını, hece ve harf sayılarından tahmin edilen süreleri ve kayıtta gerçekten konuşulan süreyi birlikte değerlendirir. İki olası ara birbirine çok yakınsa, konuşmalar çakışıyorsa veya veriler çelişiyorsa kaydı atlar. Bu sınırlar yalnızca dinleme kontrolü içindir. Ses, müzik, efektler ve oyuncu referansları bu tahminlerle değiştirilmez.
- **Konuşmacı geçişlerini dinle** altında her cevabı önceki repliğin sonuyla birlikte dinleyebilir veya geçişleri sırayla oynatabilirsin. Süre, son belirgin sesle cevabın başlangıcı arasındaki aradır. İsimler senaryodan gelir. “Tekrar dinle” uyarısı, geçişin bir ucunun MP3 ile net eşleşmediğini gösterir. `kontrol.json` içindeki `final_check.joint_turns` ölçülen ve atlanan replik sayılarını, `transitions` ise stüdyo MP3’ündeki geçiş zamanlarını milisaniye cinsinden verir.
- **İlk hece kontrolü** ilk belirgin sesin 120 milisaniyesini inceler. Stüdyo, konuşma kanalındaki düzeyi ve sesin son MP3’te ne kadar korunduğunu aynı repliğin devamıyla karşılaştırır. Onaylı bir telaffuz düzeltmesi daha erken başlıyorsa o kısmı da dinler. Kaynakta konuşma hemen başlıyorsa dinleme önerisi görebilirsin. Bu tek başına hece kaybı anlamına gelmez. Eşleşme de kaynakta her harfin söylendiğini kanıtlamaz.
- **Son sözcük ve cevap arası** repliğin sonundaki sessizliği geçip son belirgin sesin 120 milisaniyesini inceler. Müzik veya efekt bu sesi örtüyorsa ilgili kanalı kısa süreliğine en fazla 4,5 dB kısabilir. Son MP3’te zayıflayan veya başka bir sesle karışan bitişleri dinleme listesinde gösterir. Aynı replikte en az üç uygun sözcük ve doğrulanmış kelime zamanları varsa çok hızlı söylenmiş olabilecek son sözcükleri de işaretler. Bir kelimenin süresini değiştirmez.
- **Son sözü ve karşılığını dinle** düğmeleriyle kısa araları ve değiştirilen yerleri dinleyebilirsin. Normal bir diyalogda iki ses arasında 120 ms’den az boşluk kaldıysa ve iki kanalda da en az 45 ms temiz sessizlik bulunuyorsa stüdyo arayı en fazla 100 ms uzatabilir. Hızlı atışma, bilinçli söz kesme, belirsiz sınır veya çakışan sesler varsa bu ayarı atlar. `kontrol.json` içinde `final_check.endings` ölçümleri, `final_check.ending_protection` müzik ve efekt ayarlarını gösterir. `zamanlama.json` içinde eklenen süreyi `word_space` olayında bulabilirsin.
- Başlangıçta müzik veya efekt konuşmanın baskın frekans aralığına en az 40 ms boyunca girerse stüdyo ilgili arka plan kanalını kısa süreliğine en fazla 3 dB kısabilir. Konuşma kaydına dokunmaz. İç ses, telefon, özel olarak korunan okumalar ve belirsiz ya da üst üste binen replikler bu ayarın dışında kalır. **Son dinleme → İlk sözcükleri dinle** bölümünde işaretli başlangıçları duyabilirsin. `kontrol.json` dosyasında `final_check.onsets` ölçümleri, `final_check.onset_protection` ise arka plan ayarlarını gösterir.
- Oyuncunun düzeltilmiş sesinde perde ve tını birlikte değiştiğinde aynı rolden bir karşılaştırma kaydı sunulur. Anlatım ve diyalog ayrı değerlendirilir. Belirgin duygu değişimleri, tahmini replik sınırları ve yetersiz örnekler bu karşılaştırmaya girmez.
- Aynı oyuncunun aynı konuşma biçiminde en az iki başka bağımsız ve tutarlı kaydı varsa 7 dB veya daha büyük seviye farkları da incelenir. Konuşmacı hareket ediyorsa bu uyarı atlanır. Dinleme sırasında önce karşılaştırma kaydı çalar.
- Sistem, müziği konuşmaya göre kıstıktan sonra ayrı müzik ve konuşma kanallarını karşılaştırır. Aynı frekans aralığında en az 240 ms süren belirgin rekabet **Müzik ve konuşma** olarak işaretlenebilir. Sözcüklerin gerçekten anlaşılıp anlaşılmadığını dinleyerek doğrula.
- Replik içinde en az 2 saniye, aynı sahnenin iki repliği arasında en az 2,5 saniye süren sessizlikler hem konuşma kanalında hem son MP3’te aranır. Sahne geçişleri ve işaretli dramatik duraklamalar korunur. Beş saniyeyi aşan beklemelerin yalnızca iki ucu dinleme listesine alınır.

`kontrol.json` içinde `final_check.findings` son uyarıları, `final_check.review.clips` dinleme sırasını içerir. `start_ms` ve `end_ms` bölümdeki kesit sınırlarını, `review_ms` kısa dosyadaki başlangıcı gösterir. Bu kontrol ek yapay zekâ isteği göndermeden çalışır.

**Otomatik düzeltme** ayrı konuşma kanalı bulunan stüdyo mikslerinde ve stüdyo önizlemelerinde çalışır. Kısa bir efekt konuşmayı örtüyorsa sistem yalnızca efektin ilgili kısmını 1,5, 3 veya 4,5 dB kısarak sınar. Kontrolden geçen en küçük ayarı seçer. Replik sınırları belirsizse veya oyuncular aynı anda konuşuyorsa bu ayar uygulanmaz. Konuşma ve nefeslerden uzaktaki kısa ses yükselmeleri en fazla 3 dB azaltılır.

Sistem gerekirse kayıpsız miksten bir kez daha MP3 hazırlar ve sonucu yeniden dinleme kontrolünden geçirir. Hedef uyarı sürerse, başka bir uyarı çıkarsa, süre değişirse veya düzey kontrolü geçmezse ilk miks korunur. Doğrulanan ayarları **Son dinleme** bölümünden dinleyebilirsin. Tam stüdyo arşivindeki `kontrol.json` dosyasında `final_check.adjustments` alanı konumları ve kısma miktarlarını gösterir.

Kalan işaretler dinleme önerisidir. Başlangıç, bitiş, telaffuz ve karakter sesi uyarıları bu aşamada otomatik düzeltilmez. Tarama eksik sözcükleri veya oyuncunun kimliğini kesin biçimde saptayamaz. Yeni seslendirme veya döküm isteği göndermez.

Ş sesinin s gibi duyulabileceği noktalar, konuşma kanalında efektler eklenmeden önce taranır. Otomatik tarama yalnızca süre ve konuşmacı sınırı uygun, üst üste binmeyen kayıtlara uygulanır. Bir sözcük işaretlenirse dinleyerek doğrula. İşaret çıkmaması kusursuz telaffuz garantisi vermez. Bu kontrol çevrimdışı çalışır, ek kayıt istemez ve üretimi durdurmaz. Kelime denetimi iki dökümde de farklılık bulursa mevcut tekrar hakkı içinde oyuncuya hedefli bir söyleyiş notu verilir.

Yeni seslendirmelerde bu bilgi yalnızca oyuncunun söyleyiş yönergesine girer. Önceki kayıtların imzaları ve replik metinleri korunur. Ayrı konuşma kanalı bulunan stüdyo mikslerinde ses seviyesi replik boyunca en fazla 1,65 dB değişir. Bu işlem anlatıcıya, iç sese veya üst üste binen repliklere uygulanmaz. Kayıtlı oyunculuğun duygusunu yeniden üretemez. Tam bölümün `dinle.html` oynatıcısında oyuncunun yanında duygu bilgisi görünür. Zamanlama dosyasında `when` alanı `acting` olan kayıtlarda duygu, aşama ve uygulanmışsa ses seviyesi ayarı bulunur.

**Ses sürekliliği** için yeni kayıtlarda önce oyuncunun sabit ses tarifi korunur. Ek yönergeler alana tam cümle olarak sığarsa kullanılır. Kayıttan devam edildiğinde eski yönergeler değişmez. Stüdyo bir oyuncunun anlatımını ve diyaloglarını ayrı ayrı karşılaştırır. Güvenilir örnekler varsa konuşma seviyesini en çok 1,65 dB dengeler. Uzun kayıtlarda doğal aralarla ayrılmış bir cümle boyunca hem tını hem perde sapıyorsa en çok 0,9 yarım seslik bir düzeltme dener. Ölçüm iyileşmezse o değişiklik uygulanmaz. Sınırı belirsiz ortak kayıtlarda ve belirgin duygu değişimlerinde bu işlem atlanır.

Kontrol sayfasında **Ses sürekliliği** altında oyuncunun düzeltmeden sonra en çok ayrışan iki ardışık kaydını dinleyebilirsin. Bu, sesin yanlış olduğunu kanıtlamaz. Yeterli veri yoksa karşılaştırma görünmez.

**Dramatik duraklamalar** bölümünde önemli bir soru, kayıp veya fark ediş çevresindeki beklemeleri dinleyebilirsin. Stüdyo, bir oyuncunun kaydında uygun bir cümle arası bulursa mevcut sessizliği en çok 380 ms uzatır. Bu sırada ortamı ve fon müziğini kademeli kısar. Uygun aralık yoksa konuşmayı bölmez. Zamanlama dosyasında bu düzenlemelerin türü `dramatic_pause` olarak görünür.

**Karşılıklı konuşma** için yeni senaryolarda oyuncu, karşısındakinin son sözüne ve kendi rolüne göre bir tepki yönergesi alır. Örneğin acele bir uyarı daha çabuk gelirken kararsız bir cevapta oyuncuya düşünme payı kalır. Metne dolgu sözcüğü veya yapay nefes eklenmez.

**Dinleyenin sözsüz tepkisi.** Yeni uyarlamalarda ve sahne provalarında senarist, kaynakta karşılığı varsa cevap veren oyuncunun `direction` alanına tek bir tepki yazabilir. Şaşıran kişi soluğunu bir an tutabilir, kaygıyla boğazı düğümlenen biri hafifçe yutkunabilir veya kararsız biri son sözü tartabilir. Aynı karakter aynı tepkiyi bir sahnede en fazla bir kez alır. Kalabalık sahnelerde muhatap belli olmalıdır. Bu bir oyunculuk yönergesidir. Modelin yutkunmayı duyuracağı garanti edilmez. Stüdyo ses efekti eklemez ve bu işlem ayrı bir seslendirme isteği gerektirmez.

Stüdyo cevabın başındaki duraklamayı iki kanalda da ölçer. İlk kısa sözün ardından belirgin bir ara varsa cevaptan önce ikinci bir bekleme eklemez. Uygun bir sessizlik bulunduğunda tepki için en fazla 145 ms ekleyebilir. Sözcükleri, kayıttaki nefesleri ve yutkunmaları kesmez.

Yeni bölümlerde bir oyuncu sarsıcı bir haber aldığında veya duyduğuna inanamayarak kısa bir soru sorduğunda karakterin tepkisi ayrıca değerlendirilir. “Gitmedim.” ve “Gitmedin mi?” eşleşir. “Gittin mi?” farklı bir anlam taşıdığı için aynı tepkiyi tetiklemez. Sıradan bir teyit sorusu için oyuncudan şaşkınlık istenmez.

**İlk kez duyulan haberler.** Yeni uyarlama ve provalarda `news_reaction_style = heard-news-v1` otomatik açılır. Örneğin “Kardeşin yarışmayı kazandı.” sözünü duyan karakter “Gerçekten mi?” diye sorabilir. Temkinli biri cevabı tartar, kolay irkilenin soluğu kısaca takılabilir, soğukkanlı biri kısa bir sessizliğin ardından cevap verir. Karakterin bu özelliği belirtilmemişse oyuncudan hafif bir nefes istenir.

**Cevap öncesi şaşkınlık** yeni kayıtlarda `intake_style = surprised-reply-v1` ile çalışır. Bir kişi ilk kez duyduğu habere kısa bir soruyla karşılık verip konuşmaya devam edebilir. Bu durumda aynı konudaki açıklama ve öğrenme işaretleriyle birlikte şaşkınlık aranır. Oyuncudan tek bir soluk alması, ilk sözcüğü net söylemesi ve kendi tonuna dönmesi istenir. Bu ek yorum aynı oyuncuya bir sahnede en fazla bir kez verilir. Metne ünlem veya ses efekti eklenmez.

Stüdyo iki kanalda uygun bir ara bulduğunda müziği ve ortam sesini kısa süreliğine geri çeker. Kayıtta bir soluk veya erken bir durak saptanmışsa ikinci bir bekleme eklemez. Ses modeli nefesi atlayabilir veya ilk heceye bağlayabilir.

Oyuncunun soluğu saptanmazsa stüdyo yalnızca temiz ve yeterince uzun bir boşlukta, cevabın seviyesine ve yönüne uygun hafif bir soluk efekti kullanabilir. Efekt konuşmayı geciktirmez, ham kaydı değiştirmez ve aynı bölümde 12 saniyeden sık tekrarlanmaz. Sözcük sınırıyla çakışma veya başka bir ses saptanırsa aralık korunur. `ses-kontrol.html` ve `dinle.html` içinde oyunculuk talimatı, kayıtta saptanan olası nefes ve sonradan eklenen efekt ayrı gösterilir.

Sistem haberi kimin kime verdiğini, konuyu ve dinleyenin bunu ilk kez öğrenip öğrenmediğini kontrol eder. Bilgi işareti bulunmuyorsa kısa bir tepki cümlesiyle birlikte şaşkınlığı destekleyen bir oyunculuk notu arar. Aynı sahnede her dinleyici için en fazla bir kez bu yorumu seçer. İtiraflar, söz kesmeler ve özel efektler kendi zamanlamalarını korur. Repliğin sözcükleri değişmez.

Stüdyo, ayrı konuşma kanalında cevabın başlangıcını iki tarafta da inceler. Kısa bir nefes veya ilk sözcükten sonra doğal bir tereddüt bulursa ikinci bir durak eklemez. Güvenli sessizlikte gerekirse en fazla 145 ms ekler. Nefes için ayrı ses dosyası veya ek seslendirme isteği kullanılmaz. Oyuncunun yönergeyi ne ölçüde uyguladığı kayda bağlıdır.

`ses-kontrol.html` içindeki **Dinleyenin tepkisi ve cevap seviyesi** bölümünden iki repliği birlikte dinleyebilirsin. `zamanlama.json` içindeki `listening.kind` oyunculuk tercihini, `recorded_air_ms` kayıtta ölçülebilen olası nefesin süresini, `added_ms` ise eklenen sessizliği gösterir.

**Haberi verenin tonu ve dinleyenin cevabı** yeni uyarlamalarda birlikte değerlendirilir. Örneğin biri “Ben o trene binmedim.” dediğinde karşısındaki “Binmedin mi?” diye şaşkınlıkla soracaksa, sakin ve kesin bir açıklamanın ardından kısa bir soluk alabilir. Aynı sözü telaş içinde duyduğunda daha hızlı karşılık verebilir. Temkinli ve kolay irkilen karakterler kendi konuşma alışkanlıklarına göre tepki verir. Yorum, senaryodaki söyleyiş notlarına dayanır. Sistem ilk oyuncunun kaydını dinleyip duygusunu tahmin etmez.

**Uzun diyaloglarda tempo** yeni uyarlamalarda ve sahne provalarında otomatik çalışır. Aynı sahnede iki karakter en az dört replik boyunca karşılıklı konuştuğunda sistem son dört replikte iki tarafın da ısrar edip etmediğine bakar. Tartışma sürüyorsa oyunculara giderek daha çevik karşılık vermeleri için kısa reji notları verir. Bir ünlem ya da tek kişinin öfkesi tek başına yeterli olmaz. Özür, uzlaşma, yeni muhatap veya sahne değişimi geldiğinde hızlanma sona erer.

Bir karakter önemli bir gerçeği ilk kez öğrendiğinde sistem açıklamanın duyulması için cevaptan önce biraz zaman tanıyabilir. Stüdyo, sesin çalma hızını değiştirmeden iki kanaldaki sessizliği, konuşmanın vurgularını ve oyuncunun temposunu değerlendirir. Kayıtta zaten bulunan duraklamayı, müzik geçişlerini ve özel oyunculuk notlarını gözetir. Önceki senaryolar kayıtlı ayarlarıyla sürer. Ek seslendirme isteği gerekmez.

**İtirafın ardından sessizliği kim bozuyor?** Yeni uyarlamalarda senarist, kaynakta karşısındakinden yanıt alamayan kişinin ilk itirafını ve ardından söylediği sözü aynı replikte iki cümle olarak tutar. Böylece oyuncu, karşısındakini bekleyip söze geri dönerken sesini aynı kayıtta sürdürebilir. Metne özür, itiraf veya cevap eklenmez.

| Kaynaktaki durum | İtiraf yönergesinin ardından gelen not | Oyuncunun yorumu |
| --- | --- | --- |
| Kendini açıklıyor | Yanıt gelmeyince açıkla. | Söze biraz tedirgin girer, konuşurken toparlanır. |
| “Neden sustun?” diye soruyor | Yanıt gelmeyince yokla. | Karşısındakinin tepkisini arar, üstelemez. |
| “Keşke önce seninle konuşsaydım” diyor | Yanıt gelmeyince pişmanlığını sezdir. | Sessizliği güçlükle bozar, pişmanlık hafifçe duyulur. |

İlk söz `knowledge.event=reveal` ile aynı sahnedeki muhataba açıklanan yeni bir bilgi olmalı. Dinleyenin bildiği veya önceden tahmin ettiği bir konu, tek başına uzun bir durak ya da belirsiz bir hitap bu yorumu başlatmaz. Tek replikteki arayı uzatmak için doğrulanmış sözcük zamanları ve iki kanalda aynı yerde sessizlik gerekir. Stüdyo bu araya en fazla 90 ms ekler. Ayrı yazılmış iki replikte aynı konuşanın ikinci sözüne bu yorum ancak en az 500 ms yazılı ara ve açık bir yönergeyle verilebilir.

Dinleyen ağır bir itirafa kısa bir karşılık verdiyse senarist, itirafı yapan kişinin hemen sonraki açıklamasına “Karşılık alınca açıkla.” notunu koyabilir. Şaşkınlık duyarsa biraz telaşlanır, kırgınlık duyarsa daha dikkatli konuşur, anlayış görürse rahatlar. Bu seçenek için ilk tepkinin dinleyenin seslendirme yönergesine girmiş olması gerekir. `ses-kontrol.html` içindeki **Duraksamalar ve söz değişiklikleri** bölümünde **İtiraftan itibaren dinle** ile üç repliği birlikte kontrol edebilirsin.

**Kırdığını fark eden karakter** bir an durup öfkesini dizginlemeye çalışır. Bu yorum için aynı sahnede birinin öfkeyle çıkışması, diğerinin kırıldığını belli etmesi ve ilk kişinin bu tepkiyi fark ederek daha ölçülü konuşması gerekir. Kaynak bu değişimi destekliyorsa senarist son cevabın `direction` alanına “Kırıldığını fark et.” yazar. “Peki” gibi belirsiz bir cevap tek başına yeterli olmaz. İki kişinin önceki kırgınlıkları korunur. Sistem metne özür eklemez ve kimsenin diğerini affettiğini varsaymaz.

**Sert bir sözden hemen sonra pişmanlık** iki farklı anda duyulabilir. Bu yorum yeni eserlerde kaynak metne ve karakterin öfkelendiğindeki konuşma alışkanlığına bağlıdır.

- **Konuşurken fark ederse** “Sen her şeyi mahvediyorsun! Bunu söylememeliydim.” tek replik olarak kalır. Senarist, dinleyenin yüzünün düştüğü kaynakta açıksa `face_reaction` içinde `opening=harsh`, `expression=downcast` ve `after_word=mahvediyorsun` seçer. Konuşan, o kelimeden sonra sert vurgusunu bırakır. Stüdyo iki komşu sözcüğün zamanı doğrulanırsa aralarındaki temiz sessizliğe en fazla 90 ms ekler. Nefese, çakışan sese ve uzun duraklara dokunmaz. Geçişi **Kısa oyunculuk provası → Kırık Kalem** ile deneyebilirsin. Zamanı doğrulanan geçiş için `ses-kontrol.html` içinde **Ton değişimini dinle** düğmesi görünür.
- **Karşılığını duyunca fark ederse** “Beni kırdın” sözünün ardından “Sana böyle söylememeliydim” diyen oyuncu, cevaba girerken yumuşar. Öfke sürüyorsa senarist `emotion=anger` verir. Sözünü geri alan oyuncu için bu alanı boş bırakır. İki yorumda da oyuncu kendi ses rengini korur.

Keskin konuşan kişi ilk vurgunun ardından sesini yumuşatır. Tutuk konuşan kişi ilk söze güçlükle girer. Stüdyo iki kanalda güvenli bir sessizlik bulursa karakterin konuşma tarzına göre mevcut araya en fazla 145 ms ekler. Uzun bir duraklama veya son cevabın başında bir tereddüt varsa ek süre vermez. `ses-kontrol.html` içinde **Kırgınlık ve barışma → Üç repliği dinle** düğmesiyle çıkışı, incinen kişinin cevabını ve karşılığı birlikte dinleyebilirsin.

**Beklenmedik bir itirafın etkisi** yeni uyarlamalarda ve sahne provalarında iki repliklik konuşmalarda bile başlayabilir. Örneğin “O sayfayı ben kopardım.” sözünü ilk kez duyan oyuncu “Bunu bilmiyordum.” derken duyduğunu bir an tartar. Karşısındaki “Evet, bendim.” diye doğrularsa “Bunu bana neden söylemedin?” sorusuna önceki sözün ağırlığıyla girip kendi ritmine döner. Soğukkanlı, temkinli ve kolay irkilen kişilerin ilk tepkileri farklıdır.

Senarist itirafı ve dinleyenin ne bildiğini aynı senaryo isteğinde işaretler. Sistem önceden bilinen veya tahmin edilmiş bir gerçeğe bu tepkiyi eklemez. İtirafın etkisini en fazla aynı dinleyenin bir sonraki bağlantılı cevabına taşır. Bunun için açık bir doğrulama ve önceki söze dönüş gerekir. Konu, muhatap veya sahne değişirse etki biter. Mevcut özel oyunculuk ve efekt talimatları önceliklidir.

Stüdyo, iki kanalda da güvenli bir sessizlik ölçebilirse olağan bir itiraftan sonraki ilk cevaptan önce en fazla 180 ms, ikinci cevaptan önce en fazla 90 ms ekleyebilir. Doğal bir tereddüt zaten duyuluyorsa ikinci bir bekleme eklemez. Aynı konuşmayı `ses-kontrol.html` içinde **Uzun diyaloglarda tempo** bölümünden dinleyebilirsin. `zamanlama.json` içinde ilk karşılık `admission`, devamı `reflection` olarak işaretlenir.

**Ağır bir itirafın ardından** dinleyenin cevabı kendi sözlerine ve mizacına göre şekillenir. Senarist, dinleyenin hayatını veya ilişkisini sarsan bir açıklama için konuşanın `direction` alanına “Ağır bir gerçeği itiraf et.” yazar. İlk duyuluşu aynı konuya bağlı `reveal` ve `learn` işaretleriyle belirtir. Yalnızca kaynak destekliyorsa ilk cevaba aşağıdaki yönergelerden birini verir. Sistem bazı açık tepkileri replikten de tanır.

| İlk cevap | Dinleyenin yönergesi | Oyunculuk |
| --- | --- | --- |
| “Sen mi yırttın?” | İnanmakta zorlan. | İlk sözü güçlükle bulur, sesini yükseltmeden sorar. |
| “Seni anlıyorum.” | Onu anla. | Söyleneni sindirir, ilk sözden sonra sesi ısınır. |
| “Bunu senden hiç beklemezdim.” | Bu sana dokunsun. | Söze ölçülü girer, kırgınlığı son vurguda duyulur. |

Karakterin mizacına göre temel hedef 620–765 ms olur. Anlayışta bu hedef 85 ms kısalır, şaşkınlıkta 45 ms, kırgınlıkta 95 ms uzar. Stüdyo mevcut sessizliğe bir defada en fazla 350 ms ekler. Örneğin 190 ms kaydedilmiş bir arayı en fazla 540 ms yapar. Daha uzun bir doğal durak korunur. İki kanalda güvenli bir boşluk yoksa ya da oyuncu cevabın içinde zaten duraksamışsa ek bekleme yapılmaz. Genel şaşkınlık tepkisi ikinci bir ara eklemez.

Yeni kayıtlarda `ses-kontrol.html` içindeki **Uzun diyaloglarda tempo** bölümünde oyuncuya iletilen tepkiyi ve ölçülebilen süreleri görebilirsin. Tepki etiketi, verilen oyunculuk yönergesini gösterir. Yorumun kulağa nasıl geldiğini değerlendirmek için **Konuşmayı baştan dinle** düğmesini kullan. Bu özellik ek ses isteği yapmaz.

O anda fon müziği varsa stüdyo sessizlikteki otomatik yükselişi dengeler, fonu konuşma altındaki düzeyinden 4,5 dB geri çeker ve cevap başladığında yumuşakça eski düzeyine getirir. Ortam sesi, konuşmalar ve efektler bu müzik ayarından etkilenmez. Önceden belirlenmiş müzik geçişleri önceliklidir. Müziksiz sahnede müzik eklenmez. Uygulanan geçişi **Müzik ve oyunculuk** bölümünde dinleyebilirsin. `pace_turn.recorded_ms` ölçülen arayı, `final_ms` son süreyi, `music_dip_db` uygulanan fon ayarını gösterir. Eski kayıtlara bu özellik kendiliğinden eklenmez.

`ses-kontrol.html` içinde **Uzun diyaloglarda tempo** başlığından konuşmayı baştan dinleyebilirsin. Okun solundaki süre standart kurgudaki arayı, sağındaki süre tempo ayarından sonraki arayı gösterir. Ölçüm güvenilir değilse sayısal karşılaştırma yapılmaz. Kararlar `zamanlama.json` dosyasında ilgili repliğin `pace_turn` alanındadır.

**Sözü geri alma** yeni uyarlamalarda aynı sahnedeki üç repliği birlikte ele alır. Örneğin “Bunu kendim yaptım.” → “Yaptın mı?” → “Evet, tek başıma.” konuşmasında oyuncu şaşkınlığın anlaşılması için kısa bir an tanır. İtiraza daha çevik karşılık verir. Samimi bir sohbet için kitabın oyuncu kartında yakınlık bilgisi de gerekir. Reji notu kayıttan önce belirlenir. Stüdyo daha sonra karakterin temposunu, ilk arayı ve konuşmadaki vurguları ölçerek son cevabın önündeki sessizliği ayarlar.

İki kanalda da güvenli bir sessizlik bulunmazsa bu ayar kaydı kesmez. Belirsiz muhataplar, alıntılar, özel duraklamalar ve efekt geçişleri korunur. Uygun örnekleri `ses-kontrol.html` içindeki **Sözü geri alma** bölümünden dinleyebilir, ölçümleri `zamanlama.json` içindeki `turn_return` alanında görebilirsin. Önceden kaydedilmiş senaryolar aynı yönergelerle sürer. Bu özellik ek ses isteği göndermez.

Senarist rahatlamayı açıkça işaretlediyse “Tehlike geçti.” gibi bir haberin ardından gerginliğin çözülmesi oynanabilir. Korkan birine “Yanındayım.” diyen oyuncuya da teselli niyeti varsa yumuşak bir başlangıç önerilir. Oyunculuk notu konuşma metninden ayrı gönderilir. Ek ses isteği gerekmez. Daha önce kaydedilmiş senaryolar kendi yönergeleriyle devam eder.

**Karşısındakinin sözünden etkilenme** yeni uyarlamalarda otomatik çalışır. Örneğin yakını “Seni bir daha görmek istemiyorum” dediğinde karakterin “Peki” cevabında kısa bir duraklama ve kırgınlık duyulabilir. Çekingen biri ilk sözü zor çıkarırken kendini savunan biri “Bunu bana nasıl söylersin?” sorusunu daha kararlı bitirebilir. “Seninle gurur duyuyorum” sözüne sıcak ya da ölçülü bir teşekkür, “Kendimi çok yalnız hissediyorum” sözüne yumuşak bir destek gelebilir. Sistem replik eklemez.

Senarist cevabın nedenini `word_reaction` alanında incinme (`hurt`), duygulanma (`moved`) veya destek (`support`) olarak işaretleyebilir. Belirli Türkçe söz kalıpları da tanınır. Sistem cevabı, oyunculuk niyetini ve karakterin konuştuğu kişiye hitabını kontrol eder. Tek başına akrabalık yakınlık kanıtı sayılmaz. Belirsiz muhataplar, şaka, alıntı, söz kesme ve öncelikli efektlerde yorum atlanır. İnce imalar gözden kaçabilir.

Bu tepkiler aynı sahnede her oyuncuya en fazla bir kez uygulanır. Stüdyo uygun sessizlikte cevaba en fazla 145 ms daha tanır. Mevcut kısa soluğu veya duraksamayı algılarsa ek süre koymaz. Tepkiyi ve ölçülen süreleri aşağıdaki dinleme bölümünde kontrol edebilirsin.

**Kırgınlık ve barışma** aynı bölümün sonraki sahnelerinde iki kişi arasındaki hitabı etkiler. Örneğin Can’ın sözüne kırılan Deniz, birkaç sahne sonra ona “Sabah gelirim” derken hafifçe mesafeli konuşabilir. Ece’ye aynı sözü söylerken olağan tavrını korur. İlk karşılaşmada mesafe biraz daha belirgindir. Sonrakilerde hafif bir iz kalır. Her sahnede aynı kişiye en fazla bir sıradan yanıtta bu ek yönlendirme verilir.

İlk kırgınlık için doğrulanmış kişisel tepki veya “Sözlerin beni çok kırdı” gibi doğrudan bir ifade gerekir. Üç veya daha fazla kişinin olduğu sahnelerde kime seslenildiği isimden ya da kayıtlı hitaptan anlaşılmalıdır. Sistem alıntı, şaka, kılık değiştirme ve geçmişteki bir olayı anlatma gibi durumlarda yeni karar vermez. Uzun uyarlamalarda tamamlanmış sahnelerden çıkarılan kişi çiftleri senariste de iletilir. Taslaktan devam ederken bu bilgi yeniden hesaplanır.

“Özür dilerim” tek başına kırgınlığı bitirmez. “Seni affediyorum” gibi açık bir kabul veya özrün hemen ardından aynı kişiye söylenen “Sorun değil” ile hitap yumuşar. Özür reddedilirse mesafe sürer. Güven kaybı ayrı izlenir. Kırgınlık kalıcı oyuncu kartına yazılmaz ve başka bölüme taşınmaz.

`ses-kontrol.html` içindeki **Kırgınlık ve barışma** bölümünde ilk tepkiyi ve sonraki sahnelerden örnekleri dinleyebilirsin. `dinle.html` hitabı, `zamanlama.json` içindeki `hurt` alanı da kırgınlığın başladığı repliği ve muhatabı gösterir. Özel bir oyunculuk talimatı varsa o korunur. Uygun bir cevap arasında ek bekleme en fazla 85 ms olur. Belirsiz kelime sınırına veya nefese süre eklenmez.

**Cevaba yer açan sessizlik** yeni uyarlamaların stüdyo miksinde otomatik çalışır. Bir karakter ağır bir gerçeği ilk kez duyduğunda, kırıcı bir sözle incindiğinde veya beklenmedik bir açıklamaya şaşırdığında, stüdyo iki kanalda da konuşmaya ara verildiğini kontrol eder. Uygun bir arada fon müziğinin olağan yükselişini engeller. Haber ağırlaştıkça müzik 4–7 dB, ortam sesi 2–4 dB kadar geri çekilir. Bunlar konuşma altındaki olağan seviyeye göre hedeflerdir. Oyuncunun nefesi, sözleri ve hareket efektleri korunur. Bu işlem fazladan duraklama eklemez.

İlk sözcüklerle birlikte arka plan hafifçe duyulmaya başlar. Kısa cevabın ardından yeterli boşluk varsa geçiş 900 ms içinde tamamlanır. Uzun bir konuşmada ortam en geç ilk 3,2 saniye içinde olağan düzeyine döner. Sonraki oyuncu daha erken giriyorsa geçiş de erken biter. Stüdyo art arda iki geçiş arasında en az 7 saniye bırakır. Özel müzik işaretleri, sahne değişimleri ve önceden düzenlenmiş dramatik esler önceliklidir. Müzik kapalıysa yalnızca mevcut ortam sesi değişebilir.

Örneği `ses-kontrol.html` içindeki **Sinematik atmosfer** bölümünden dinleyebilirsin. `dinle.html` zaman çizelgesindeki turkuaz işaret de aynı geçişe götürür. `zamanlama.json` dosyasındaki `reaction_space` kaydı etkilenen katmanları, aranın başlangıcını, cevabın girişini ve geri dönüş zamanını gösterir. Eski senaryolar önceki miks ayarlarını korur. Yeni ses kaydı veya API isteği gerekmez.

`ses-kontrol.html` içindeki **Dinleyenin tepkisi ve cevap seviyesi** bölümünde iki oyuncuyu birlikte dinleyebilirsin. `zamanlama.json` içindeki `listening.target_ms` hedef arayı gösterir. Kayıttaki nefes, mevcut tereddüt ve kapanış müziği önceliklidir. Hedefe ulaşmak için uzun bir duraklama kesilmez.

Ortak kayıtta stüdyo iki kanalda aynı sessizliği bulamazsa dinleyenin duraklamasına dokunmaz. Bölüm böyle kısa bir şaşkınlık sorusuyla bitiyorsa ve yeterli kapanış süresi varsa `sting_bridge` müziği sorudan 120 ms sonra girer. `zamanlama.json` dosyasında `listening.recorded_gap_ms` kayıtta ölçülen arayı, `added_ms` varsa eklenen süreyi gösterir. Eski kayıtlar kendi sürümlerindeki zamanlamayı korur.

**Cevap seviyesi.** Stüdyo oyuncuların sahnedeki konumunu uyguladıktan sonra ilk oyuncunun son sözüyle diğerinin girişini karşılaştırır. Ayrı kayıtlarda beklenmedik bir sıçrama duyulursa cevabın başını en fazla 3,6 dB azaltır. Kısık cevapları yükseltmez. Üst üste konuşmaları, tahmini replik sınırlarını, telefon sesini ve özellikle bağırılması istenen replikleri bu ayarın dışında tutar.

`ses-kontrol.html` içinde **Dinleyenin tepkisi ve cevap seviyesi** bölümünden iki repliği birlikte dinleyebilirsin. `zamanlama.json` içindeki `listening` oyunculuk niyetini ve duraklama ölçümünü, `reply_balance` uygulanan seviye ayarını gösterir. Yeni kurallar `listening_style` değeri `listening-v1` olan senaryolarda açıktır. Eski senaryoları sürdürürken onaylı kayıtların yönergeleri korunur.

**Konuşma aralarındaki kısa tıklar.** Stüdyo, yeni senaryolarda (`declick_style = declick-v1`) müzik ve efektleri eklemeden önce ayrı konuşma kanalını tarar. Bir repliğin içindeki duraklamada iki yanında da en az 110 ms sakin alan bulunan tek veya ikili tıkları hafifletir. Sesin kaynağını kesin olarak belirlemez. Kelimelere yakın sesleri, uzayan nefesleri, özellikle yutkunma istenen replikleri ve üst üste konuşmaları korumak için kuşkulu aralıkları atlar. Kayıttan süre kesmez, onaylı dosyayı değiştirmez ve ek API isteği göndermez.

Bir tık hafifletildiyse `ses-kontrol.html` içinde **Aralığı dinle** ile öncesini ve sonrasını birlikte dinleyebilirsin. Sayfa en fazla altı örnek gösterir. Tüm aralıkların son miksteki zamanları ve konuşma kanalındaki en yüksek azaltma miktarı `zamanlama.json` içinde `declick` olarak yer alır. `kontrol.json` içindeki `declick` bölümünde aralık ve tık sayıları bulunur.

**Keskin ünsüzler (de-esser).** Yeni yapımlarda ve sahne provalarında (`deesser_style = deesser-v1`) stüdyo S, Ş ve Z içeren repliklerde tizlerin çevredeki hecelere göre ne kadar öne çıktığını ölçer. Yalnızca belirgin ve kısa süreli tizleri yumuşatır. Daha alt frekanslarda yoğunlaşan ünsüzlerde azaltma en fazla 3 dB, daha üsttekilerde en fazla 4 dB olur. İşlem telaffuz kontrolünden sonra, yankı, müzik ve efektler eklenmeden önce ayrı konuşma kanalında çalışır. Yeni kayıt veya API isteği gerektirmez.

Doğrulanmış kelime zamanları varsa müdahale ilgili sözcüklerle sınırlanır. Kelime zamanları yoksa sesin hangi harfe ait olduğu kesin olarak bilinemez. Telefon sesi, üst üste konuşmalar, belirsiz replik sınırları ve bilerek fısıldanan replikler korunur. 320 ms'den kısa veya 35 saniyeden uzun tek bir replik işleme girmez. Eski senaryolar ve onaylı kaynak sesler değişmez.

`ses-kontrol.html` içinde **Ünsüzü dinle** ile en belirgin örnekleri çevrelerindeki konuşmayla birlikte dinleyebilirsin. `zamanlama.json` dosyasındaki `deesser` işaretleri her müdahalenin son miksteki zamanını, filtrenin başladığı frekansı ve en yüksek azaltmayı gösterir. `kontrol.json` içindeki `deesser` bölümünde toplam aralık sayısı ve en yüksek azaltma bulunur.

**Mikrofon patlamaları (De-Plosive).** Yeni yapımlarda ve sahne provalarında (`deplosive_style = deplosive-v1`) stüdyo P veya B içeren repliklerdeki kısa bas darbelerini arar. Konuşmadan önceki duraklamayı, darbenin süresini ve onu izleyen heceyi kontrol eder. Kelime zamanları varsa ilgili sözcüğün yakınında çalışır. Uygun bir darbe bulursa yalnızca o aralıktaki en düşük frekansları en fazla 10 dB azaltır. Oyuncunun ölçülen ses perdesine göre filtrenin üst sınırını ayarlar. Eserin türü veya karakter adı bu kararı etkilemez.

İşlem müzik, efekt ve yankıdan önce ayrı konuşma kanalında çalışır. Kaynak dosyayı değiştirmez ve ek API isteği göndermez. Telefon sesleri, üst üste konuşmalar, tahmini replik sınırları, özellikle fısıldanan replikler ve 220 ms ile 35 saniye aralığının dışındaki replikler atlanır. Eski senaryolarda kendiliğinden açılmaz. Hava darbesiyle doğal bası her zaman ayırt etmek mümkün olmadığı için bazı patlamalar kalabilir.

Düzeltme varsa `ses-kontrol.html` içindeki **Bas düzeltmesini dinle** düğmesiyle kelimeyi çevresindeki konuşmayla birlikte kontrol edebilirsin. `zamanlama.json` içindeki `deplosive` işaretleri her müdahalenin son miksteki zamanını ve filtredeki en yüksek azaltma miktarını içerir. `kontrol.json` toplam sayıyı ve en yüksek azaltmayı gösterir.

**Cevabın zamanı** yeni yapımlarda sahneye göre belirlenir. Aynı hikâyeyi tekrar yüklemen gerekmez. Yarım kalmış kayıtlar önceki yönergelerle sürer.

- “Açayım mı?” sorusuna “Dur, Ece” diyen kişi, yönetmenlik yönergesi de durdurmayı işaret ediyorsa son heceyi bekleyip hemen karşılık verir. Stüdyo iki sesin arasındaki boşluktan en fazla 420 ms alabilir. Gerçek söz kesmelerde “sözünü yarıda kes” ve “lafını böl” gibi yönergeler ayrı değerlendirilir. “Sözünü kesme” ve “lafını bölmeden dinle” yönlendirmeleri önceliklidir.
- “Sen olsan ne yapardın?” sorusuna cevap verirken oyuncu düşünüp konuşabilir. Uygun bir boşluk varsa stüdyo en fazla 220 ms ekler.
- “Ben… sanırım giderdim” gibi bir replikte oyuncu önce söze girer. Stüdyo tereddüdün duyulduğu aralığı en fazla 145 ms uzatabilir. Aynı cevap için ayrıca giriş beklemesi eklenmez.

Stüdyo bu üç düzenlemede replik sınırlarını veya doğrulanmış kelime zamanlarını kullanır. Konuşma, nefes ya da belirsiz bir kesim algıladığında ilgili aralığı korur. `zamanlama.json` içinde uygulanan değişiklikleri `stop`, `weigh` ve `hesitate` olarak bulabilirsin.

Yeni yapımlarda iki oyuncunun birbirine verdiği cevaplar aynı sahne içinde birlikte değerlendirilir. Bir soru geçiştirilince ilk oyuncu tekrar sorusuna dönebilir. Sözü kesilen oyuncu son heceyi net bırakır ve metin devamı işaret ediyorsa yarım kalan düşüncesine döner. Soruşturma sırasında kısa bir doğrulama ile yeni konuya geçiş farklı hızlarda oynanır. Kararlar metindeki ve oyunculuk yönergesindeki ipuçlarına dayanır. Konuşmacı çifti değişince, sahne bitince veya araya belirgin bir eylem girince bu takip sıfırlanır.

**Karşılıklı konuşmalar** bölümünde **Konuşmayı dinle** düğmesi, iki kişinin repliklerini aradaki beklemeler ve efektlerle kesintisiz çalar. Uygun konuşma bulunduğunda bu bölüm önizlemede ve stüdyo kontrol sayfasında görünür. Kayıtlı yapımlarda oyunculuk yönergeleri korunur. Yeni stüdyo kurgusu ayrı konuşma kanalında yalnızca uygun boşlukları ve ilk vurgunun seviyesini ayarlar. Bu işlem ek seslendirme veya yapay zekâ isteği gerektirmez.

**Söz kesme ve son söze tepki** için yeni senaryolarda oyuncuya önceki sözü nasıl karşılayacağı anlatılır. “Hiç düşmedim.” sözüne gelen “Düşmedin mi?” sorusu aynı kelimeyi vurgular. Oyuncu yönergeleri konuşma metninin dışında kalır. Son sözcüğü geri sormak, söz kesmeyi gerektirmez.

Ayrı kayıtlarda yarım kalan bir söz veya açık bir söz kesme yönergesi varsa miks iki sesi en fazla 130 ms üst üste getirebilir. Güçlü heceler çakışıyorsa bu süre kısalır veya sıfıra iner. Sahne başına sabit sayıda söz kesme yoktur. İki söz kesme arasında en az dört başka geçiş bırakılır. Anlatıcı ve iç ses bu düzenlemenin dışında kalır.

Stüdyo, eski kayıtlar da dahil olmak üzere ayrı konuşma kanalı varsa iki oyuncu arasındaki sessizliği ölçer. Ortak kayıtta yalnızca kesintisiz ve çok sessiz bir aralığın ortasından en fazla 440 ms, hızlı bir karşılıkta en fazla 550 ms alır. Yazılmış uzun beklemeleri, anlatıcı geçişlerini ve efektle işaretli araları korur. Kaynak ses değişmez. Oynatıcı iki sürümün zamanlarını eşler. `zamanlama.json` içinde `when` alanı `reply` olan kayıtlar sessizliğin ne kadar kısaldığını, `interruption` olanlar iki kaydın kaç milisaniye örtüştüğünü gösterir.

**Oyuncu hareketi** ayrı konuşma kanalı bulunan stüdyo miksinde otomatik çalışır. Konuşan kişi yürürken sesin yönü, uzaklığı ve odadan gelen yansımalar birlikte değişir. Birine döndüğünde ses yön değiştirir, oyuncu yerinde kalır. Aynı mekânda kesintisiz süren konuşmalarda konum bir sonraki sahneye taşınır. Kapıya gelen biri uzaklaştığında ilk geldiği tarafa döner. Anlatım ve iç ses ortada kalır. Ortak kayıtta replik sınırı tahminiyse hareket hafifletilir.

Taş koridorda sesin yansıması ahşap odadan daha uzun sürer. Küçük kabinde daha kısa ve hafiftir. Açık alana, telefon sesine ve anlatıcıya oda yankısı eklenmez. “Kapının arkasından seslen” gibi açık bir oyunculuk yönergesi o replikte sesi kapının ardından duyurur. Bu etkiyi yalnızca karakterden söz etmek tetiklemez.

**Anlatımdan sahneye** bölümünden anlatıcının başka bir konuşmacıya söz verdiği belirgin geçişleri dinleyebilirsin. Yeni senaryolarda bir anı ya da ifade canlandırılırken, kaynak izin veriyorsa son anlatı cümlesi konuşmacıyı tanıtır. Stüdyo eski kayıtların sözlerini değiştirmez. Ayrı kayıtlarda temiz bir boşluk bulursa kısa bir ara bırakır. Duruşma bağlamı belirginse yargıcın sorusundan hemen önce hafif bir salon uğultusu girer ve anlatıcıya dönünce sona erer. Bu ortam sesi zamanlama dosyasında `hearing_room` olarak yer alır.

Kilitli kapıda yeniden vurulmadan önce uygun bir sessizlik varsa stüdyo beklemeye biraz daha zaman verir. Gerilim anlarında müzik ve ortam sesi kısa süreliğine geri çekilir. Sözler ve hareket sesleri korunur. Zamanlama dosyasında bu aralıklar “quiet”, uzatılan beklemeler “bridge” ve “suspense” olarak görünür.

Yeni senaryolarda isteğe bağlı `movement` alanı vardır. Eski kayıtlarda stüdyo yalnızca belirli oyunculuk yönergelerini ve kapı hareketi gibi ipuçlarını yorumlar. `dinle.html` içindeki **Stüdyo Notu** bölümünde **Oyuncu hareketi** seçerek bir repliği değiştirebilir veya **Yerinde kal** ile hareketi engelleyebilirsin. Seçim bir sonraki stüdyo miksinde kullanılmak üzere `.yapim.json` taslağına eklenir. Hazır MP3 o anda değişmez.

**Sinematik atmosfer** bölümünde gerilim, ipucu ve sahne geçişlerini dinleyebilirsin. Stüdyo mevcut ortam sesini gerilim yükselirken koyulaştırır. Önemli bir ipucu duyulmadan önce müziği geri çeker. Sahne cevapsız bir soruyla kapanırsa, kısa bir sessizliğin ardından yeni mekândaki kalabalık uzaktan duyulabilir. Bunun için sonraki sahnenin kaydı ve o mekâna uygun bir kalabalık efekti gerekir. Sonraki sahne yoksa geçiş eklenmez.

Bu düzenleme ayrı konuşma kaydı bulunan stüdyo mikslerinde çalışır. Müzik kapalıysa uygulanmaz. Zamanlama dosyasındaki `cinema` kayıtlarında `focus_ms` odak anını, `layers` değişen ses katmanlarını gösterir. Dinleme paneli her türden bir örnek seçer.

**Tepki zamanlaması** bölümünde bir oyuncunun son sözüyle diğerinin ilk cevabını birlikte dinleyebilirsin. Stüdyo, ayrı konuşma kaydında sesin belirgin biçimde yükseldiği anların aralıklarını ölçer. Hızlı bir karşılık, şaşkınlık ve tereddüt için farklı süreler seçer. Belirgin bir vurgu zaten varsa ilk sözcüğü tekrar güçlendirmez. Bu işlem sesin hızını veya perdesini değiştirmez.

Yeni bölümlerde sistem, karşısındakinin cümlesini tamamlayan kişiyi ve kısa bir onayla sözü geri veren dinleyiciyi ayırt eder. Karakterin kayıtlı temposuna göre bazı cevapların hedef süresini 25 ms kısaltır veya 35 ms uzatır. Açık bir bekleme, anlatıcıya geçiş, efekt veya uzun bir duraklama önceliklidir.

**İki oyuncunun tek cümleyi paylaşması.** Yeni uyarlama ve provalarda `completion_style = shared-sentence-v2` otomatik açılır. Kaynakta bir karakter “Şimdi çıkarsak…” derken diğeri “…son trene yetişebiliriz.” diye devam ediyorsa senarist ikinci repliğe “Cümlesini tamamla.” yönergesini koyabilir. İlk oyuncu son kelimeyi tam söyler ve düşünceyi açık bırakır. İkinci oyuncu son heceyi bekler, sonra aynı düşünceyi kendi sesiyle sürdürür. Stüdyo bu geçişte repliklere sözcük eklemez ve sesleri üst üste bindirmez.

İki karakterin kayıtlarında birbirleriyle uyumlu bir dostluk veya aile bağı varsa ya da hikâyenin o noktasına kadar iki taraf da yakınlık geliştirmişse, oyuncular sözü daha rahat devredebilir. Ortak alışkanlıklarda ilk oyuncudan sesiyle hafifçe gülümsemesi istenir. Mesafe, güvensizlik veya kırgınlık varsa bu sıcak yorum devreye girmez. Yakınlık tek başına bir repliği bölmeye yetmez. “Şimdi çıkarsak…” ve “…son trene yetişiriz” örneğinde olduğu gibi iki replikte de devam işareti ve belirgin bir dil bağlantısı varsa sistem, açık yönerge olmadan da devamı tanıyabilir.

Hazırdaki iki kayıt grubunun sınırı tam bu araya gelirse ve iki replik bir arada sığarsa sistem grupları yeniden dengeleyebilir. Böylece yeni bir kayıt isteği açmadan oyuncular aynı kayıtta konuşur. Ayrı kalmaları gerekirse iki oyuncu da kendi yönergesini korur.

Başlangıçta hedeflenen ara sakin konuşmada 165 ms, birbirini iyi tanıyanlarda 145 ms, ortak alışkanlıkta veya tartışmada 135 ms, heyecanda 125 ms ve aceleyle konuşurken 110 ms’dir. Oyuncunun temposu ve kayıttaki vurgular hedefi değiştirebilir. Stüdyo yalnızca iki kanalda da güvenle ayırabildiği sessizliği düzenler. Bir geçişi en fazla 320 ms kısaltır. Çok kısa bir arada heceleri ayırmak için sessizliği 100 ms’ye çıkarabilir. Belirsiz konuşmacı sınırında, kelimeyle çakışan bir arada veya algılanan nefeste kaydı korur. Önceden başlatılmış bölümler kendi ayarlarıyla sürer.

`ses-kontrol.html` içindeki **Karşılıklı konuşmalar** bölümünde replikleri birlikte dinleyebilirsin. `dinle.html` sahnenin temposunu ve değişen arayı gösterir. `zamanlama.json` içinde ikinci repliğin `completion` kaydında ölçüm yapılabildiyse `recorded_ms` ve `target_ms`, değişiklik uygulandıysa `final_ms` bulunur.

**Ani tepkiler ve söz kesme** yeni uyarlamalarda otomatik çalışır. Örneğin “Olur mu hiç?” repliğiyle birlikte “hemen itiraz et” yönergesi gelirse oyuncu ilk sözü hızlı ve net verir. Ani uyarı, itiraz ve şaşkınlık için stüdyo sırasıyla yaklaşık 55, 75 ve 100 ms boşluk hedefler. Karşısındaki kişi belirsizse bu kararı vermez. Ortak kayıtta sadece iki kanalda da sessiz kalan aralığı kısaltır. Bu tepkiler için yeni ses kaydı istemez.

Açıkça yönetilmiş bir söz kesmede iki ayrı kayıt varsa sistem son ve ilk kelimenin konumlarını ses düzeyiyle birlikte denetler. İki kaydın da metin ve sesle eşleşen kelime zamanları varsa her uçta en çok 50 ms ek düşük sesli bölümü örtebilir. Kayıtların toplam örtüşmesi en fazla 130 ms olur. İşaretli kelimeler arasındaki boşluk 40 ms’nin altına inecekse örtüşmeyi azaltır veya iptal eder. Zaman bilgisi eksikse önceki sessizlik denetimini kullanır. Geçişleri `dinle.html` içinde ve `ses-kontrol.html` dosyasındaki **Karşılıklı konuşmalar** bölümünde dinleyebilirsin. Önceden başlatılmış bölümler kendi kayıt düzeniyle sürer.

“Salı… hayır, çarşamba” gibi bir düzeltmede oyuncuya ikinci düşünceden önce duraksaması söylenir. Stüdyo, replik sınırları kesin ve tek bir uygun sessizlik varsa bu aralığı biraz uzatabilir. Konuşma metnine dolgu sözü eklenmez. Yeni davranışlar için ek ayar gerekmez. Yarım kalmış eski kayıtlar kendi konuşma düzeniyle sürer.

Yalnızca iki replik arasındaki doğrulanmış sessizlik düzenlenir. Yazılmış uzun beklemeler, gerçek söz kesmeler ve sahne geçişleri kendi zamanlamalarını korur. Ölçüm için yeterli ipucu yoksa önceki ritim kuralları geçerlidir. Zamanlama dosyasında `cadence` işaretli aralıklar son miksteki sessizliği gösterir. Bu işlem yeni kayıt gerektirmez.

**Konuşma ve efekt dengesi** bölümünde konuşmayla çakışan en fazla dört örneği dinleyebilirsin. Stüdyo, ayrı konuşma kaydı varsa efektlerin toplamını konuşmayla her 10 milisaniyede üç frekans aralığında karşılaştırır. Gerektiğinde yalnızca çakışan aralığı iki kanalda birlikte hafifletir. Kısa bir geçişle efekt eski düzeyine döner. Konuşma, müzik ve sürekli ortam kaydı bu işlemden geçmez. Yeni seslendirme gerekmez.

Zamanlama dosyasında `clarity`, efekt sürerken uygulanan en güçlü ayarı gösterir. `at_ms` anı, `band` frekans aralığını ve `cut_db` o aralıktaki azaltmayı belirtir. Aynı anda birden çok efekt varsa değer bunların toplamı içindir. Bu ölçüm sözcüğün eksiksiz okunduğunu doğrulamaz.

**Sahne hareketleri** bölümünde en fazla beş farklı hareketi doğrudan stüdyo miksinden dinleyebilirsin. Kulaklıkta kapının yönüne ve uzaklaşan oyuncunun sesinden adımlarına geçişe dikkat et. Stüdyo yönü, iki kulak arasındaki küçük zaman ve tını farklarıyla verir. Tek hoparlörde bu ek farklar birbirini dengeler. Uzaklık hissini sesin düzeyi, rengi ve odadaki yansımaları taşır. Bu işlem yeni ses kaydı gerektirmez.

**Kapı ve mesafe** ayarları her eser için geçerlidir. `next_room` ile yan odadan seslenen veya `leave_room` ile koridora çıkan oyuncu, başka biri cevap verdiğinde de yerini korur. Kapı repliğin ortasında açılıp kapanırsa sesin rengi kapı efektiyle birlikte değişir. `enter_room` ile konuşan kişi içeri girer. Mekân değişince konumlar sıfırlanır. Anlatıcı, iç ses ve telefon konuşması bu hareketlerin dışında kalır.

“Son cümlede Deniz'e yürüyerek yaklaş” yönergesinde oyuncu, konuşmadaki arada yürümeye başlar ve Deniz'in bulunduğu tarafa gider. Üç veya daha çok kişi varsa hedefi adıyla belirt. Adımlar zemine ve hareketin süresine uyar. Replikte başka efekt varsa yürüyüş otomatik eklenmez. Geçmişteki bir yürüyüş anlatılırken otomatik hareket uygulanmaz. Elle girilen stüdyo notu önceliklidir.

Stüdyo notlarında **Öne eğilip doğrul** (`lean_in`) oyuncuyu adım sesi olmadan kısa süreliğine yaklaştırır. **Önünden geç** (`pass_by`) sesi bir yandan diğerine taşır. En yakın an geçişin ortasındadır. Yönü “soldan sağa” veya “sağdan sola” diye belirtebilirsin.

**Sahne sürekliliği** kontrolü ayrı ses kanalıyla hazırlanan stüdyo miksinde çalışır. Aynı kapı kapanmadan tekrar açılırsa veya açılmadan tekrar kapanırsa yinelenen ses çıkarılır. Kapı vuruşları ve elle eklenen stüdyo notları korunur. Birden çok kapı varsa “sokak kapısı”, “mutfak kapısı” gibi ayırt edici ifadeler kullan. Adsız kapı son kullanılan kapı kabul edilir.

Koridora çıkan bir oyuncu sağa yürüdüğünde hâlâ dışarıdan duyulur. Geri dönüş için `enter_room` kullanabilirsin. Anlatımda “Deniz odadan çıktı.” veya “Deniz ve Can salona girdiler.” gibi açık hareketler de konumu günceller. İkiden fazla kişinin olduğu bir sahnede “içeri girdik” sözündeki kişiler belirsizse stüdyo konumları korur. Anılar, alıntılar ve konuşma içindeki emirler oda değişikliği sayılmaz. Kesintisiz devam eden sahnelerde konumlar korunur.

Kararları `ses-kontrol.html` içindeki **Sahne sürekliliği** bölümünden dinleyebilirsin. Tüm kararlar `kontrol.json` içinde `stage_continuity` alanındadır. Kaynak metin ve onaylı oyuncu sesleri değişmez.

**Nesne hareketleri** bölümünde gazete, kitap, defter, mektup, kâğıt, anahtar, bardak ve fincan için seçilen sesleri dinleyebilirsin. Stüdyo “Gazetenin sayfasını çevirip bir kenara koydum” gibi bir cümlede iki hareketi ayrı zamanlar. Gazetenin masaya inişi ile kalın bir kitabın bırakılışı farklı duyulur. Replik çok kısaysa veya başka bir efektle çakışıyorsa her harekete ayrı ses eklenmeyebilir.

Bir oyuncu “Gazeteyi Ece'ye verdim” dediğinde ve Ece sahnede tanımlıysa gazetenin sesi ona doğru gider. Ece'nin “Sayfayı çevirdim” sözü artık aynı gazeteyle ilişkilendirilir. Stüdyo yalnızca tanıdığı Türkçe eylem kalıplarını ve açık kişi adlarını izler. Belirsiz bir zamirden alıcı çıkarmaz. Her tür için bir nesne izler. “Diğer kitabı” gibi bir ifade o tür için yeni takip başlatır. Ayrı bir sahnede veya açık bir zaman atlamasında takip sıfırlanır.

**Nesnenin bırakıldığı yer** yeni uyarlamalarda hatırlanır. “Anahtarı soldaki cam masaya bıraktım” dendiğinde temas soldan duyulur. Diğer oyuncu “Anahtarı masadan aldım” dediğinde ses önce aynı noktadan gelir, ardından o oyuncuya doğru hareket eder. Masa, sehpa, raf, tezgâh, tepsi, koltuk, kanepe, halı ve zemin takip edilir. Yön belirtilmemişse ilk temasın yeri oyuncunun konumundan tahmin edilir.

**Temas yüzeyi** replikten veya sahne yönergesinden anlaşılır. Replikte “Kitabı masaya koydum” denirken aynı hareketin `direction` alanında “Kitabı soldaki örtülü masaya koy.” yazıyorsa tek bir efekt soldan gelir. Çelişki olduğunda replikteki açık tarif önceliklidir. Yüzey belirtilmemişse aynı mekânda açıkça tanımlanmış tek bir eşleşme aranır. Belirsizlik sürüyorsa nesnenin olağan sesi kullanılır.

| Sahne yönergesi | Duyulan fark |
| --- | --- |
| Anahtarı mermer tezgâha bırak. | Kısa, sert taş teması ve anahtarın kendi şıngırtısı duyulur. |
| Anahtarı örtülü cam masaya bırak. | Örtü camın çınlamasını bastırır ve anahtarın sekmesi kısalır. |
| Anahtarı deri koltuğa bırak. | Kısa bir deri sürtünmesi anahtarın hareketine eşlik eder. |
| Kitabı halıya koy. | Kapak daha boğuk inerken sayfa hışırtısı korunur. |
| Bardağı çelik tepsiye koy. | Cam sesine kısa bir metal titreşimi katılır. |

Ahşap, cam, taş, metal, kumaş, deri ve halı için mevcut kayıtlar yerel olarak işlenir. Mermer ve granit taş grubundadır. Sahne kesilince yer bilgisi sıfırlanır. Birbirini kesintisiz izleyen sahneler aynı konumları kullanabilir. Bu işlem ek seslendirme isteği gerektirmez.

**Düşme, sekme ve dönme** için stüdyo ilk darbenin ardından ne duyulacağını replikten veya kısa bir sahne yönergesinden çıkarır. Bu hareketler için ikinci bir efekt yazmaya gerek yoktur.

| Örnek yönerge | Beklenen ses |
| --- | --- |
| Anahtarı mermer zemine düşür. | Darbeden sonra araları kısalan, giderek hafifleyen en çok üç metal teması duyulur. |
| Anahtarı halıya düşür. | Halı ilk darbeyi yumuşatır. Anahtarın kendi şıngırtısı kalır. |
| Madeni parayı masada döndür. | Kenar temasları sıklaşır, para yatarken kısa ve tok bir ses duyulur. |
| İki kitabı kaldırıma düşür. | İki ayrı iniş ve kapakların birbirine çarpması duyulur. |

Sekme ve dönüş için eldeki süre ve zemin belirleyicidir. Halı, deri ve örtüde ikinci darbeler eklenmez. Dönüş için 400 milisaniyeden az zaman kaldığında ilk temas korunur. Para saymak, anahtarı kilitte çevirmek veya bir nesneyi masaya bırakmak kendiliğinden sekme ya da dönüş başlatmaz. Bir yığındaki kitaplar için en çok dört ayrı iniş kullanılır. Zemin, düşüşün süresini ve kapak seslerini etkiler.

Dinleme raporunda anahtar ve madeni para hareketleri, zamanlama dosyasında ise hareketin türü ve ek temasların başlangıca göre milisaniye cinsinden konumları görülebilir. Kitapların inişleri tek bir olayda toplanır. Prova ve normal miks aynı yerel ses kayıtlarını kullanır.

**Düşüş sırasında konuşma** yeni eser ve provalarda otomatik yönetilir. Örneğin oyuncu “Al, bundan sonra kapıda kalmazsın.” derken `direction` alanına “Anahtarı soldaki mermer zemine düşür.” yazılabilir. Oyuncu kendi ses rengini korur. Soğukkanlı bir karakter düşüncesini daha çabuk sürdürürken kolay irkilen bir karakter biraz daha geç toparlanabilir. Karşısındaki oyuncu onun bıraktığı düşünceye yanıt verir. Bu yönergeler repliğe sözcük eklemez.

Stüdyo sahne başına en fazla bir beklenmedik düşüşü izler. Anahtar veya madeni paranın sekmesi ya da birden fazla kitabın düşmesi mikse girmiş olmalıdır. Her iki kanalda da uygun bir konuşma arası varsa stüdyo bu arayı en fazla 185 milisaniye uzatır. Ardından sözcük ve efekt konumlarını yeniden hesaplar. Aynı odada kimin yanıt verdiği belliyse cevabın başı kısa süreliğine sesin geldiği yöne dönebilir. Güvenli aralık bulunamazsa konuşma süresi korunur. Bir anıyı anlatmak, nesneyi masaya bırakmak ve halıya düşürmek bu tepkiyi başlatmaz.

`zamanlama.json` içindeki `contact_response` kaydı oyuncuyu, tepkinin kaynağını ve yönünü gösterir. Uzatılan aralarda `contact_pause` olayının `added_ms` alanı eklenen süreyi verir.

**Gündelik karşılıklı konuşmada** sorunun aradığı bilgi vurguyu belirleyebilir. “Tren ne zaman geliyor?” sorusuna verilen “Yarın sabah sekizde geliyor.” cevabında oyuncu zamanı öne alır. Yer sorularında yer bilgisi, “Çay mı kahve mi?” gibi sorularda seçilen sözcük öne çıkar. Yanıt belirsizse ya da daha özel bir oyunculuk yönergesi varsa bu ek vurgu atlanır. Yeni oyunculuk yönergeleri ilk seslendirmede uygulanır. Eski onaylı kayıtlar kendiliğinden yeniden üretilmez.

**Ağırlık ve hareketin kuvveti** için metin ve `direction` alanındaki açık eylem yönergesi kullanılır. “Kalın kitabı masaya usulca bırak.” dendiğinde kitabın tok sesi korunur, darbe ve sonrasındaki titreşim hafifler. “Anahtarı cam masaya sertçe bırak.” dendiğinde daha sert bir anahtar kaydı seçilir. Yalnızca oyuncunun öfkeli konuşması sert bir vuruşa yol açmaz. Eylem replikte de anlatılmışsa aynı hareket için tek efekt üretilir ve replikteki açık tarif önceliklidir.

Stüdyo kitap, defter, gazete, mektup, kâğıt, fincan, bardak ve anahtarları izler. Ağırlık, nesne el değiştirince korunur. Yeni bir nesne veya zaman atlaması bu bilgiyi sıfırlar. Kuvvet her hareket için yeniden değerlendirilir. Ağırlık sınıfları yaklaşık değerlerdir. Belirsiz tariflerde nesnenin olağan sesi kullanılır. Aynı türden birden fazla nesnenin bağımsız takibi sınırlıdır.

Dinleme raporunda nesne hareketlerinin yanında ağırlık ve kuvvet gösterilir. `kontrol.json` içindeki `props` ve `zamanlama.json` içindeki efekt kayıtlarında `weight` alanı `light`, `medium` veya `heavy`, `force` alanı `gentle`, `normal` veya `firm` olur. İşlem yerel miks sırasında gerçekleşir.

Yalnızca sahne yönergesinde yapılan hareketler için `direction` içinde “Anahtarı masadan al.” veya “Anahtarı cebine koy.” gibi kısa bir cümle yeterlidir. Ortak kayıtta konuşma sınırları belirsizse stüdyo bu hareketi atlar. Anahtar cebindeyken yürüyen oyuncunun gerçek adımlarından birine hafif bir şıngırtı eşlik edebilir. Tekrarlar arasında en az beş saniye bırakılır. Anahtar çıkarıldığında, birine verildiğinde veya bırakıldığında cep sesi kesilir.

Bu kontrol ayrı ses kanalı olan stüdyo miksinde yerel olarak çalışır. `kontrol.json` dosyasındaki `props` listesi her eylem için nesneyi, yapan kişiyi, varsa alıcıyı, son sahibini ve ses kararını gösterir. `zamanlama.json` içindeki `source: "prop"` kayıtlarında gerçek miks zamanları ve ses yönü bulunur. `place`, `material` ve `pan` alanları konumu, yüzeyi ve sesin izlediği yolu gösterir.

**Otomatik efekt zamanlaması** stüdyo miksinde bütün eserler için çalışır. Ortak kayıtta cümle içi duraklamalar konuşmacı değişimiyle karışırsa, stüdyo her repliğin konuşulan süresini metinle karşılaştırır. Bütün kayıt uyuştuğunda ve geçişler iki kanalda da sessiz olduğunda sahne yönergelerini uygular. Belirsiz geçişler, örtüşen konuşmalar ve eksik kelime zamanları için tahminde bulunmaz.

Stüdyo, kısa bir efektin en güçlü kısmını yakındaki konuşma boşluğuna taşımayı dener. Örneğin anahtarı alan oyuncunun ilk hecesini örtmemek için, alma sesi cevaptan hemen önceki sessizlikte başlayabilir. Dosyanın başındaki hafif sürtünme de korunur. Elle yerleştirilmiş efektler, doğrulanmış kelimeye bağlı vurgular, adımlar ve sürekli ortam sesleri bu işlemle kaydırılmaz. Güvenli boşluk yoksa mevcut zaman korunur. `kontrol.json` içindeki `confirmed_pauses` bu yolla doğrulanan yeni geçişleri, `cue_shifts` taşınan efekt sayısını gösterir. `zamanlama.json` içinde `shift_ms` negatifse ses öne alınmıştır.

Anahtarın masaya bırakılma, kaldırılma, el değiştirme ve cebe girme sesleri için [ayrı saha kayıtları](audio/README.md#anahtar-hareketleri) kullanılır. Eşyanın yüzeye temas ettiği an, efekt kaydındaki darbenin yerine göre belirlenir. Ortak kayıtta son heceyi müzik örterse stüdyo yalnızca o andaki müziği kısarak ikinci bir MP3 dener. Son hece yeniden doğrulanırsa ve yeni bir uyarı çıkmazsa ikinci miks saklanır. Bu işlemler ek seslendirme kotası kullanmaz.

**Dinleyen oyuncu** için senarist cevap repliğindeki `listener_beat` alanına hafif nefes (`breath`), yerinde kıpırdanma (`shift`), bir an soluğu kesilme (`catch`) veya söze girmekten vazgeçme (`withhold`) işareti verebilir. Stüdyo iki kanalda da sessiz bir yer arar. Konuşma, mevcut nefes, başka bir efekt veya güvenilmez bir replik sınırı varsa tepkiyi atlar. Bir sahnede en fazla bir tepki ekler. Eklenen tepkinin çevresinde fon müziğini kısaca azaltır.

**Söz sırasını beklerken** yeni uyarlamalarda, kaynakta açıkça görülen bir tepki dinleyenin hemen sonraki repliğine taşınır. `listener_beat` alanında `prepare` yanıtını hazırlayan kişiyi, `withhold` araya girmekten vazgeçip karşısındakini dinleyen kişiyi, `impatient` ise sabırsızlığını ilk vurguda belli eden kişiyi belirtir. Üçünde de konuşanın son hecesi beklenir. Sıradan bir duraklama kendi başına bu tepkiyi başlatmaz. Başka bir oyuncuya dönüldüğünde, söz kesildiğinde veya öncelikli bir duygu devreye girdiğinde sistem bu yorumu atlar.

Stüdyo önce konuşanın cümlesi içinde, zamanları doğrulanan sözcüklerin arasında uygun bir boşluk arar. Ardından iki replik arasındaki sessizliği değerlendirir. Dinleyenin yönünden gelen kısa soluk için depodaki sesler kullanılır. Güvenli yer yoksa oyunculuk yönergesiyle yetinilir. Kayıt süresi uzatılmaz. `ses-kontrol.html` içinde **Geçişi dinle** ile iki repliği karşılaştırabilir, ek soluk kullanılıp kullanılmadığını görebilirsin. `zamanlama.json` içinde `reply_preparation` alanı, eklenen soluğun yerini ve süresini gösterir. Önceden kaydedilmiş bölümler kendi sürümleriyle devam eder.

### Eserin müzik teması

Otomatik stüdyo miksinde en az 16 saniye süren `theme` sahnelerinde konuşmanın altında sürekli yaylı tekrarı duyulmaz. Stüdyo eserin temasını kısa bir piyano cümlesiyle tanıtır ve diyaloğa alan bırakır. Senarist `theme_enter` ile bir dönüş seçmişse o sahnede ikinci bir tema başlatılmaz. Anonssuz önizlemenin son 13 saniyesinde gelen dönüş, yeterli süre varsa son sözün ardından çalar. Bu düzenleme, özel müzik dosyaları ve ayrı polisiye düzenlemesi kullanılan yapımları etkilemez.

Yeni bir kitapta **otomatik** miks, esere özgü beş notalık bir tema hazırlar. Öyküyü bölümler hâlinde ayrı dosyalarla yüklediğinde her seferinde aynı seri adını kullan. Sistem temayı belirlerken kadro dosyasının adını ve kitabın ana türünü kullanır. Bölüm numarası, ilk konuşan kişi ve seslendirme modeli melodiyi değiştirmez. Seri adı olmayan bağımsız provalarda eserin başlığı kullanılır.

Piyano temayı tanıtır. Yakınlaşma ve hatırlama anlarında yaylılar uzar. Gizem ve hareket sahnelerinde kısa yaylı dokunuşları ile ritim değişir. Karakterin adına göre eşliğin cevap verdiği an da değişebilir. Bölüm devam edecekse son nota beklenti bırakır. Eser bitiyorsa melodi ana sese döner. KitapDuy'un açılış ve kapanış anonsları kendi jeneriğini korur.

Stüdyo yalnız mevcut fonun uygun olduğu, en az 4,7 saniyelik kesintisiz aralıklarda temaya yer açar. Uygun aralık yoksa temayı zorla eklemez. Müziksiz sahneler, elle seçilen müzik işaretleri ve özel müzik dosyaları korunur. Kayıtlı eski senaryolar, elle seçilen türler ve müziği kapalı provalar eski ayarlarıyla çalışır. İşlem GitHub üzerinde yerel çalgı örneklerini kullanır ve yeni bir API isteği göndermez.

**ses-kontrol.html** dosyasında **Müzik ve oyunculuk → Temayı dinle** ile seçili anları karşılaştırabilirsin. Yeni senaryolarda `story_music_style = story-score-v1` bulunur. `zamanlama.json` içindeki `story_motif` kayıtları tema kimliğini, düzenlemeyi, başlangıç ve bitiş zamanını içerir.

**Karakter müziği** otomatik mikste iki ana oyuncunun girişinde veya uzun bir aradan sonra yeniden duyulduklarında kısa bir motif kullanabilir. Motifin ritmini eser ve karakter, duyulan notalarını o anki fon müziği belirler. Müziksiz sahnede, özel müzik işaretinde veya dramatik sessizlikte devreye girmez. `ses-kontrol.html` içinde **Dinleyen oyuncu ve karakter müziği** bölümünden örnekleri dinleyebilirsin.

### Sahne geçişleri ve son miks

Yeni uyarlamalarda ve provalarda stüdyo, iki farklı ortamın arasındaki konuşma boşluğunu kuru ses kaydından ölçer. Örneğin bekleme salonundan dışarı çıkıldığında son sözün ardından yağmur yavaşça duyulur. Eşit güçle yapılan geçiş, kullanılabilir boşluğa göre 380 ms ile 1,8 saniye arasında sürer. Repliklerin ve efektlerin yerleri değişmez.

Aynı ortam sürüyorsa, sahneler birbirinin devamıysa veya arada nefes, özel bir sessizlik ya da kapı efekti varsa sistem ek geçiş zorlamaz. Müziksiz sahne müziksiz kalır. **Otomatik** mikste uygun fonlar doğrudan birbirine bağlanır. Müzik geçişte en çok 4,5 dB geri çekilir ve yeni sahnede kademeli döner. Özel müzik dosyaları ve elle seçilen müzik türleri bu ayarın dışındadır.

**ses-kontrol.html → Sahne geçişleri → Geçişi dinle** ile son repliğin sonunu ve yeni sahnenin girişini birlikte dinleyebilirsin. Stüdyo son MP3'te geçiş sırasında ani ses yükselmesini ve tek hoparlörde belirgin ses kaybını kontrol eder. Uyarı varsa dinleyerek değerlendir. Geçişin süreleri `zamanlama.json` dosyasında `scene_change` olarak, ölçümler `kontrol.json` dosyasında `final_check.scene_changes` altında bulunur. Bu özellik `transition_style = scene-change-v1` taşıyan senaryolarda çalışır. Önceden kaydedilmiş senaryoların geçişleri korunur.

**Uyarlama kontrolü** anlatıcının konuşmayla birebir aynı cümleyi tekrarladığı ya da kısa bir eylemi ses efektiyle birlikte aktardığı anları incelemeye sunar. En az iki karakterin konuştuğu, en az 80 sözcüklük sahnelerde anlatım payı yüzde 55’e ulaşırsa uzun bir anlatım örneği de gösterir. Bu eşikler yalnızca dinleme önerisi üretir. Metin ve kayıtlar otomatik kesilmez. Sahne başına sözcük sayıları ve işaretler `kontrol.json` içindeki `adaptation` alanındadır.

**Efekt zamanlaması** bölümünde hareketin sesini ilgili sözcükle birlikte dinleyebilirsin. Örneğin “Çekmeceyi açtım” cümlesinde stüdyo çekmece sesini “açtım” sözüne yerleştirir. Kâğıt hışırtısı gibi zamanla belirginleşen sesler fiilden biraz önce başlayabilir. Birden fazla olası karşılığı olan `during` efekti için stüdyo mevcut duraklama kuralını korur.

Anlatıcı “Kapı açıldı. Bir de baktım, bizim ihtiyar!” dediğinde, replik sonuna yazılan kapı sesi artık “açıldı” sözünün hemen ardından duyulabilir. Stüdyo kapı, çekmece, anahtar, ışık düğmesi, bardak ve sayfa gibi tanıdığı hareketlerde tek bir eşleşme arar. Anlatım en az 650 ms daha sürüyorsa fiilin yanındaki kısa duraklamayı kullanır. Duraklama yoksa yalnızca doğrulanmış kelime zamanıyla sesi konuşmanın altına yerleştirebilir. Elle ayarlanmış efektler, sonraki oyuncunun tepki vereceği sesler ve belirsiz eşleşmeler korunur.

Dinleme paneli öne alınan seslere öncelik verir ve kaç saniye taşındıklarını gösterir. `kontrol.json` içindeki `retimed_effects` listesinde eski ve yeni zamanları `from_ms` ve `to_ms` alanlarında görebilirsin. Bu işlem ayrı konuşma kanalı bulunan stüdyo kurgusunda çalışır. Ek API isteği göndermez ve kaynak senaryoyu değiştirmez.

- **Döküm zamanı** gösteriliyorsa Groq kelime denetiminden dönen zamanlar kullanılmıştır. Ses kontrolü ile zamanlar aynı istekte alınır. Dökümün kelimeleri, sırası veya zamanları uyuşmazsa bu bilgi kullanılmaz. Onaylı kayda bağlı `.words` dosyası yalnızca kayıt ve metin özetiyle sayısal aralıkları içerir.
- **Konuşma ritminden tahmin** gösteriliyorsa stüdyo sesli kısımları, cümle sınırlarını ve Türkçe hece uzunluklarını kullanmıştır. Bu yöntem eski kayıtlarla ve kelime zamanı olmayan yeni kayıtlarla çalışır. Hızlı konuşmalarda sapma olabilir. Üst üste konuşmalarda ve güvenilir biçimde ayrılamayan repliklerde önceki zamanlama korunur.

`kayitlar.json` içindeki `word_frames` kayıt başlangıcına göre 24 kHz örnek aralıklarıdır. `zamanlama.json` içindeki `word_start_ms` ve `word_end_ms` son MP3'ün zamanına göredir. `timing` alanı döküm için `word`, tahmin için `speech` değerini alır. `word_index` replikte noktalama işaretleri ayrıldıktan sonraki sıra numarasıdır. `kontrol.json` içindeki `effect_timing` her iki yöntemin kaç efektte kullanıldığını gösterir.

**Ortama göre konuşma** yeni uyarlamalarda otomatik çalışır. Senaryo yazarı sahne başında duyulan ortamı `soundscape` ile, konuşma sırasındaki değişimi `sound_change` ile işaretleyebilir. Bir oyuncu kütüphaneden bahsettiğinde sahne kendiliğinden kütüphaneye dönüşmez. Ortam belirsizse sistem olağan konuşmayı korur.

| Ortam | Oyunculuk ve stüdyo miksi |
| --- | --- |
| `quiet` | Kütüphane gibi sessiz yerlerde oyuncu fısıldamadan, biraz daha alçak sesle konuşur. |
| `crowd` | Kalabalık bir garda oyuncu sesini karşısındakine duyurmaya çalışır. Stüdyo mevcut insan uğultusu kaydını kullanır. Boş bir istasyona sırf tren garı olduğu için kalabalık eklemez. |
| `downpour` | Açık havada `ambience=rain` ile birlikte yağmur güçlenir. Oyuncu heceleri net tutar. Kapalı odada dışarıdan gelen yağmur bu yönergeyi tetiklemez. |
| `normal` | Özel koşul biter. Örneğin sağanak hafiflediğinde sahnenin olağan yağmur sesi sürer. |

Değişim sahnedeki diğer oyuncular için de geçerlidir. Anlatım, iç ses, telefon, özel mesafe ve fiziksel durum yönergeleri önceliklidir. Kısık bir replikte stüdyo kalabalığı veya yağmuru biraz daha geri çeker. `ses-kontrol.html` içindeki **Ortama göre konuşma** bölümünde, uygun kayıt varsa aynı oyuncuyu olağan sesiyle karşılaştırabilirsin. Ek seslendirme isteği gerekmez. Önceki bölümlerin kayıt düzeni korunur.

**Ani seslere tepki** yeni kitapların kısa ve uzun uyarlamalarında çalışır. Senaryo yazarı beklenmedik kapı vuruşunu (`knock`), cam kırılmasını (`glass_break`) veya gök gürültüsünü (`thunder`) sahneye yerleştirdiğinde `sound_reaction=natural` ile oyuncunun alışkanlığını kullanabilir. O an için açıkça yazılan `listen` (dinle), `startle` (irkil) ve `none` (tepki verme) seçimleri önceliklidir. Yalnızca “cam kırıldı” denmesi veya bardağın masaya konması bu tepkiyi başlatmaz.

**Aynı sesi duyan iki kişi** için ayrı oyunculuk yönergeleri hazırlanır. İki kişilik sahnede ses ilk konuşanın `during` alanında bir kez belirtilir. Sözcük sınırı `attention_after` ile seçilebilir. Kaynakta iki kişi de duyuyorsa hemen gelen yanıtta da `sound_reaction=natural` kullanılır. Özellikle tren, telefon, zil ve asansör zili için dinleyen kişide bu onay aranır. Her iki karakterin `speech.surprise` bilgisi veya rolündeki açık mizaç ipuçları ayrı değerlendirilir. Soğukkanlı kişi olağan ritminde karşılık verir. Temkinli kişi ilk sözcüğü tartar. Kolay irkilen kişi sesi duyduğunda yaşadığı ürpertinin izini ilk heceye taşır. Kişilik farkı uydurulmaz.

Konuşan sakin veya temkinliyken karşısındaki kolay irkiliyorsa stüdyo, kayıtta uygun boşluk bulduğunda dinleyenin konumuna 145 ms kadar kısa bir soluk yerleştirebilir. Bunun için bekleme uzatılmaz. Sahnede en fazla bir kez uygulanır ve iki ek soluk arasında en az 16 saniye bulunur. Doğal nefes, tekrarlanan ses, belirsiz konuşmacı sınırı veya çakışan bir hareket varsa soluk eklenmez. `ses-kontrol.html` içinde iki tepki aynı kesitte dinlenebilir. `zamanlama.json` içindeki `sound_listener` olayı, soluk gerçekten eklendiyse kaynağı ve tepki veren kişiyi gösterir.

**Sahneler arası ses tutarlılığı** yeni uyarlamalarda otomatik çalışır. Bir karakter birkaç sahne sonra geri dönse bile ilk uygun repliğinde doğal ses aralığını hatırlatan bir yönetmen notu alır. Bu not yalnızca yönergede yer varsa ve daha özel bir ses talimatıyla çelişmiyorsa eklenir. Önceden onaylanan kayıtların yönergeleri değişmez.

Stüdyo miksinde temiz konuşma kaydı varsa aynı oyuncu ve karakterin farklı sahnelerdeki sesleri karşılaştırılır. Anlatım ile diyalog ayrı izlenir. Kısa replikler birlikte değerlendirilebilir. Telefon, fısıltı, kılık değiştirme ve üst üste konuşma gibi durumlar örnek ses olarak kullanılmaz. Her oyunun karşılaştırmaları kendi içinde kalır. Kayıtlı seri profili varsa öncelik ondadır.

Otomatik düzeltme için ses kimliği modeli ve birbiriyle uyuşan en az iki bağımsız, nötr kayıt gerekir. Tek başına perde farkı yeterli olmaz. Yeni düzeltme en fazla 0,7 yarım ses ve frekans bandı başına 0,9 dB ile sınırlıdır. Ses kimliği, vurgu, süre veya seviye kontrolü başarısız olursa deneme uygulanmaz. Bu işlem yeni seslendirme isteği göndermez.

Üretim çıktısındaki **ses-kontrol.html → Sahneler arası ses tutarlılığı** bölümünde **Sahneleri art arda dinle** ile aynı rolün iki kaydını karşılaştırabilirsin. Yeterli kayıt yoksa bu bölüm görünmez. Belirgin bir oyuncu karışıklığı şüphesinde kayıt dinlemeye ayrılır. Karşılaştırılan replik numaraları ve düzeltme sonucu `kontrol.json` içindeki `scene_voice` alanında yer alır.

**Karşılıklı oyunculuk ve dinleme** yeni kısa ve uzun uyarlamalarda otomatik çalışır. Senarist, kaynakta belirgin bir amaç varsa ilgili repliğe 18 seçenekten birini `play_action` olarak ekleyebilir. Bu alan boşsa reji, “Konuyu değiştir.” gibi açık bir sahne talimatını da kullanabilir. Replikte geçen bir emir tek başına oyunculuk talimatı sayılmaz.

Kimin kime konuştuğu belliyse reji bir önceki yanıtı hesaba katar. Bir önerinin reddedilmesi, ikinci denemedeki vurguyu değiştirebilir. Birini teselli ederken korkusunu gizleyen kişinin tepkisini kendi konuşma alışkanlığı belirler. Karşısındaki kişi bu gizli kaygıyı otomatik olarak öğrenmez. İç ses, aktarılmış olay, belirsiz muhatap, çakışan özel reji veya mekân değişimi iki replik arasındaki bağı keser. Metin, ses seçimi ve kayıt grupları korunur. Bu işlem ayrı bir model çağrısı yapmaz. Önceden kaydedilmiş senaryolar `ensemble_style` taşımıyorsa aynı yorumla devam eder.

`senaryo.json` içinde sahneye ait `ensemble` bölümü, seslendirme talimatına sığan kararları saklar. Stüdyo çıktısındaki `ses-kontrol.html` sayfasında **Oyuncuların niyeti ve karşılığı** altında bu sözleri çevresindeki repliklerle dinleyebilirsin. Doğrulanmış sözcük zamanlarında iki konuşmacı arasında art arda dört cevap arası 130–800 ms içindeyse ve en uzun ile en kısa arasındaki fark 30 ms’yi aşmıyorsa dinleme işareti eklenir. Bunlar bu proje için seçilmiş inceleme eşikleridir. Ritim otomatik değiştirilmez. Çakışan sözler, işaretli duraklamalar, efektler ve belirsiz sınırlar ölçüm dışında kalır.

Yöntem, [Norwich’in oyuncunun amacı ve taktikleri üzerine çalışmasından](https://norwichuni.ac.uk/app/uploads/2022/05/NUA-Summer-Worksheet-2-Acting.pdf#page=3) ve [Spotlight’ın sesli drama rehberinden](https://www.spotlight.com/news-and-advice/the-industry/working-in-radio-and-audio-drama/) yararlanır. [Konuşma sırasına ilişkin araştırma](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2015.00509/full) cevap süresini bağlam içinde inceleme kararına dayanak oldu. [Gemini seslendirme belgesinde](https://ai.google.dev/gemini-api/docs/speech-generation) anlatılan konuşma sırasına özgü yönlendirme, talimat ile söylenecek sözü ayrı tutar.

**Karşısındakinin irkildiğini fark eden karakter** yeni iki kişilik sahnelerde ilk cevabıyla güven verebilir. Konuşurken irkilen kişiye arkadaşı hemen karşılık verebilir. Dinleyen kişinin ürpertisi ilk cevabında duyuluyorsa onu izleyen söz yumuşayabilir. Senaryoda yatıştırma niyeti varsa o söze `direction` içinde “Güven ver.” yazılır. Açık bir teselli sözü veya yakın arkadaşlar arasındaki kısa bir kabul de yeterli olabilir. Karakterin temkinli, soğukkanlı veya samimi tavrı korunur. Mesafe, kırgınlık, aciliyet, tekrarlanan ses veya mekân değişiminde bu yorum atlanır. Ek söz, nefes veya efekt üretilmez.

Oyuncuya verilen yönerge son kayda gidecek metne sığdıysa `senaryo.json` içinde `sound_support` görünür. Stüdyo, kuru kayıtta sesin yerini ve replik sınırlarını doğrularsa ilk vurguyu en çok 0,95 dB hafifletir. En geç 550 ms içinde normal seviyeye döner. `ses-kontrol.html` içindeki aynı kesit, yatıştıran cevabı da kapsar. Etiket oyunculuk planını gösterir. Modelin bu niyeti ne kadar iyi yansıttığını dinleyerek değerlendir.

**Güvence duyduktan sonra** sıra yeniden irkilen kişiye geldiğinde, sahnede gerçekten rahatladığı belirtilmişse (`emotion=relief`) ilk sözünde ürperti kalır. Soluğu gevşerken kendi konuşma ritmine döner. Kaygının nedeni sürüyorsa `emotion=worry` ya da `emotion=fear` ile birlikte `emotion_hold=true` kullanılır. Bu durumda kişi tetikte kalır. Yalnızca “Korkma” sözünü duymak rahatladığı anlamına gelmez. Karar sadece o kişinin hemen sonraki repliğine uygulanır.

`senaryo.json` içindeki `sound_settle` alanı oyunculuk kararını (`ease` veya `alert`) gösterir. Stüdyo kaynağı ve konuşmacıları doğruladığında `ses-kontrol.html` kesiti bu cevabı da kapsar. Rahatlama için gerekirse iki kanalda da sessiz olan kısa bir ara, karakterin konuşma hızına göre en çok 90 ms uzatılır. Gerçek nefes veya belirsiz sınır varsa ek süre verilmez. Konuşma hızı dijital olarak değiştirilmez ve ek nefes üretilmez. Zaman çizelgesinde yalnızca gerçekleşen uzatmalar `after_support` olarak görünür.

**Dikkatin dağılıp söze dönmesi.** Yeni uyarlamalarda senaryo yazarı aynı repliğin içinde `during=knock`, `sound_reaction=listen` ve `attention_after=bıraktım` seçebilir. Sözcük, duraktan hemen önce gelmeli ve tek bir noktayı göstermeli. Oyuncu iki cümleyi tek seferde okur. Efekt ve kısa yön değişimi stüdyoda aynı durakla eşleşir. Açık bir sözcük işareti yoksa yalnızca tek bir uygun noktalama sınırı olan replikler bu şekilde işlenir.

Yeni kitaplarda, oyuncu sesin geldiği yöne kısa süre kulak verip karşısındakine dönebilir. Örneğin “Sana anlatacaktım. Fırsat bulamadım.” derken gardan bir tren geçiyorsa senarist `during=train`, `sound_reaction=listen` ve `attention_after=anlatacaktım` seçebilir. Aynı yorum zil, telefon ve asansör zili için de geçerlidir. Bu dört seste konuşmanın kime yöneldiği belli olmalı ve duraktan önceki kelime mutlaka işaretlenmelidir. Tren için sahne ortamı da `station` olmalıdır. Sadece bir peronda bulunmak tepki oluşturmaz.

Stüdyo bu dört arka plan sesi için kayıttaki arayı doğrular, gerekirse en fazla 560 ms ekler ve konuşma yeniden başlamadan efekti kısar. Güvenilir durak yoksa efekt ve yön değişimi atlanır.

Yeni uyarlamalarda sesin yönü biliniyorsa senarist `sound_side=left` veya `right` seçebilir. Stüdyo aynı mekânda aynı kaynak için ilk yönü korur. Kapı vuruşu odanın sabit kapı konumundan, yönü belirtilmeyen diğer sesler sağdan gelir. Karakterin başı kısa süre o yöne çevrilir. Yerini değiştirmeden ilk birkaç hecede eski açısına döner. Gök gürültüsü, cam kırılması ve kapı vuruşunda da efektin devamı konuşma başlamadan kısılır.

Oyunculuk yönergesi, repliğin kendi duygusunu dikkate alır. Karakter kaygılıysa kaygısı sürebilir, duygusunu saklıyorsa sırf sesi duyduğu için açığa vurmaz. Tekrarlanan seslerde alışma ve sabırsızlık gibi önceki yorumlar korunur. `ses-kontrol.html` içinde yönü, sesle konuşmaya dönüş arasındaki süreyi ve varsa oyuncuya iletilen duygu hedefini görebilirsin. Bu hedef sesin gerçekten nasıl duyulduğunu ölçmez.

Ortak kayıtta ilgili sözcüklerin zamanları ve iki kanalda da temiz bir durak gerekir. Tek başına kaydedilen veya ayrı ayrı kayda alınmış replikte sözcük zamanları yoksa tek bir durak ve hece dağılımı birlikte kontrol edilir. Güvenli yer bulunamazsa stüdyo o efekti atlar ve `zamanlama.json` içinde `attention_skipped` alanına kaydeder. Başarılı geçişi `ses-kontrol.html` ve `dinle.html` içinde yön etiketinden bulabilirsin.

**Tekrarlanan seslere alışma.** Yeni uyarlamalarda aynı sahnede aynı kapı tekrar çalarsa ya da gök yeniden gürlerse her karakterin önceki tepkisi ayrı izlenir. İlkinde irkilen biri ikinci sesi tanıyabilir, üçüncüde konuşmasına daha kolay dönebilir. Kapıya yönelik sabırsızlık ve sitem için oyunculuk notunda veya repliğin ilgili kısmında bir işaret aranır. Cam kırılması, yeni bir tehlike veya açık bir irkilme talimatı kendi tepkisini korur. Tek bir efektteki birkaç vuruş bir olay sayılır.

Senaryo yazarı tekrar için `sound_reaction=natural` seçer. Farklı kapıları ayırmak için `sound_source` alanına “ön kapı” veya “arka kapı” gibi kısa bir ad verebilir. Karakterin aynı kaynağı duyduğu son altı replik içindeki en fazla iki tepki dikkate alınır. Araya 45 sözcükten fazlası, sahne değişimi ya da zaman atlaması girerse alışma sürdürülmez.

Stüdyo, doğrulanmış duraklar arasında en fazla 24 saniye varsa sese yönelme hareketini ve eklenen beklemeyi hafifletir. Kaydedilmiş konuşmayı kısaltmaz. Güvenli durak bulunmadığı için atlanan bir efekt mikste tekrar sayılmaz. Oyunculuk yönergesi kayıttan önce verildiği için böyle bir durumda seslendirme kendiliğinden yenilenmez. Aynı kişinin yakın aralıklı iki tepkisini `ses-kontrol.html` içindeki **Önceki sesle dinle** düğmesiyle karşılaştırabilirsin.

**Aynı ses, farklı tepkiler.** Karakterin `speech.surprise` özelliği kitap veya seri kadrosunda adıyla saklanır. İsim, yaş, cinsiyet veya seçilen ses modeli kişiliği belirlemez. Kaynakta yeterli ipucu varsa üç eğilimden biri kullanılabilir.

| Karakter | Sesi duyunca | Hemen ardından cevap veriyorsa |
|---|---|---|
| Soğukkanlı | Kısaca durur, daha az yönelir. | Sakin bir giriş yapar. |
| Temkinli | Biraz dinler, sözüne ölçülü döner. | İlk sözcükleri tartarak söyler. |
| Kolay irkilir | Daha hızlı yönelir, toparlanmaya zaman ayırır. | İlk sözcükteki ürküntü hafifler. |

Önceki kadroda `surprise` yoksa açıkça kaydedilmiş mizaç veya korku tepkisi kullanılabilir. Bilgi yetersizse olağan tepki korunur. İlk oyuncudan hemen sonra cevap veren kişi de sesi duyabilecek durumdaysa ve kiminle konuştuğu açıksa, ilk cevabında aynı olayın izi duyulabilir. Stüdyo efekti bir kez çalar. Uzun aralarda, belirsiz kalabalık konuşmalarında veya sahne değişiminde etkiyi sonraki oyuncuya taşımaz.

Örneğin oyuncu “Olur mu hiç? Tam vaktinde geldin.” derken `during=knock` ve `sound_reaction=listen` seçildiyse stüdyo iki cümle arasında **en az 150 ms** gerçek bir boşluk arar. İki kanalı ve varsa sözcük zamanlarını kontrol eder. Uygun durak bulursa vuruşa yer açar ve oyuncunun kısa süreliğine sese dönmesini sağlar. Güvenli boşluk yoksa repliği bölmez. Ses, `before=knock` ile replikten hemen önce veya aynı sahnede önceki repliğin `after` alanında da verilebilir. Anılar, iç ses, anlatıcı ve telefon konuşmaları bu işlemden ayrılır.

`ses-kontrol.html` içindeki **Ani seslere tepki** düğmeleriyle efektin öncesini ve sonrasını dinleyebilirsin. İki isim varsa karşılıklı tepkiler aynı kesitte çalar. `zamanlama.json` içinde ilgili repliğin `reaction.sound_ms` ve `reaction.resume_ms` değerleri, efekt başlangıcını ve konuşmaya ayrılan durak sonunu bölümün başlangıcına göre milisaniye cinsinden gösterir. İkinci oyuncunun `sound_reply.source_line` alanı ilk tepkinin replik numarasına işaret eder. Ek ses kaydı istenmez. Eski taslaklar yeniden işlenirken yeni tepkiler kendiliğinden eklenmez.

Kapı açılışını gösteren ses efekti varsa stüdyo bulunduğu odanın bilinen dış ortamını kısa süreliğine yükseltir. Örneğin yağmur duyulan bir odada `space` değeri `wood_room`, `ambience` değeri `rain` olabilir. Bitişik dış sahneye geçerken de o sahnenin ortamı kullanılabilir. Kapı vuruşu ve kilit sesi bu geçişi tetiklemez. Dış ortam belirsizse yeni ses eklenmez. `zamanlama.json` içindeki `doorway` olayları duyulan aralığı gösterir.

Kitapların düşüşü, adımlar ve koşu için stüdyo zemini de değerlendirir. “Kitaplar kaldırıma saçıldı” cümlesinde dört kitap hafifçe farklı yönlere düşer. Taş, ahşap ve halı için ayrı kayıtlar kullanılır. Belirsiz bir düşüşte aynı sahnenin yakınındaki yer tarifine ve mekân ayarına bakılır. İpucu yoksa sade bir kitap sesi çalınır. Replikten sonra sayfa efekti işaretliyse ve yeterli boşluk varsa ilk darbe son sözcükten sonra gelir. Kullanılan zemin, zamanlama dosyasındaki `surface` alanında görülebilir.

Qwen, her sahne için baskın duyguyu seçer. Önerilen bir hareketin yakında mı, uzakta mı duyulacağına, hareket edip etmediğine veya atlanmasına karar verebilir. Cümle numaraları sayesinde her öneri tekrar metinle eşleştirilir. Model çalışamazsa stüdyo yerel Türkçe kalıplarla devam eder.

Stüdyo, kadro dosyasıyla aynı adı taşıyan kaynak metnin ilk 650 karakterine yerel olarak bakar. Dönem tahmininde açılıştaki tarih, konuşmalar ve güncel teknoloji işaretleri kullanılır. Kaynak metnin bu ek kısmı modele gönderilmez. Eski dönemlerde mekân ve eylem de uygunsa sarkaç, uzaktaki koşum takımı veya yoldan geçen at arabası duyulabilir. Dönem belirsizse bu sesler eklenmez. Bu ilk ses grubu özellikle 19. yüzyıl kent sahnelerine yöneliktir.

Polisiye temasında bir ipucunu fark etme, geçmişi hatırlama ve şüphe için kısa müzik cümleleri var. Örneğin müzik sorudan önce yükselip Watson soruyu sorduğunda çekilebilir. Çarpışma sırasında müzik kitapların düşüşüne yer açar. Yerel kalıplar olayları bulur, Qwen o olay için izin verilen tepkilerden birini seçer. `none` sahneyi sessiz başlatır. Açık bir `theme_enter` işareti müziği başlatabilir. `cut_to_silence` ile bir sonraki sahneye veya açık girişe kadar ara verilir. Özel polisiye müzik dosyaları önceliklidir. Kayıtların kaynakları [ses arşivinde](audio/README.md) listelenir.

Yeni bölümlerde karakterin temel söyleyişi sabit kalır. Oyuncu, son sözü kimin söylediğine ve yarım kalan bir düşünceye ya da bir soruya karşılık verip vermediğine göre kısa bir yönlendirme alır. Replik metni değişmez. Seslendirme için verilen yönergeler konuşma metninden ayrı tutulur.

Anlatım ve diyalog aynı temel ses işleme zincirinden geçer. Hafif ton farkı, konuşanın dinleyiciye mi yoksa sahnedeki kişiye mi seslendiğini hissettirir. Diyaloğa yapay yankı eklenmez. Ortam sesi konuşma başladığında geri çekilir. Son miks iki geçişte ölçülür ve yaklaşık −16 LUFS hedeflenir.

Hikâyeyi bir karakter anlatıyorsa o karakterin kayıtlı sesi korunur. Dinleyiciye anlatım ve iç ses daha yakından duyulur. Diyaloglar sahnenin akustiğinde kalır. Hızlı itiraz veya doğal söz kesmelerde negatif `pause_ms` (`-250` ile `0` ms arası) kullanılarak repliklerin uç uca örtüşmesi sağlanabilir. Akıcı karşılıklı konuşmalarda en çok altı replik, toplam 450 karakter ve 400 milisaniyeye kadar pozitif ara ile ortak kaydedilebilir. Arada efekt, söz kesme örtüşmesi, bakış açısı değişimi veya uzun bir sessizlik varsa ayrı kayıt yapılır. Eski onaylı kayıtlar kendi gruplama düzenini korur.

### Kapanış ve konuşmacı geçişlerini dinleme

Yeni kapanışlarda sunucu “Kitapduy” adını tek nefeste söyler. Açılış yönergesi korunur.
Eski bölümlerin ayrı ses kayıtlarıyla yeniden miksinde, kapanışta uzun bir boşluk varsa
stüdyo açılış ve kapanışın hece seslerini karşılaştırır. Yalnız tek bir güvenilir eşleşmede
açılıştaki marka okumasını kullanır. Sonucu `kontrol.json` içindeki `signoff` alanı gösterir.

Ortak kayıtta konuşmacının değiştiği yer belirsizse ve yakında daha güçlü bir durak varsa
`ses-kontrol.html` iki repliği dinlemeye açar. Bu uyarı kendi başına sesi kesmez.
Dinlenerek belirlenmiş sınır, hece ve perde düzeltmeleri yalnız denetlenen sesle eşleştiğinde
uygulanır. Yeni kayıtlara eski bölümün ses parçaları aktarılmaz.

Stüdyo, senaryodaki yürüyüş efektini “bir adım attım” gibi ifadelerde sayıya göre kısaltır.
İki oyuncunun ortak kaydında uzun bir sorunun ardından düşünülerek verilen yanıta,
iki kanalda da sessizlik doğrulanırsa en fazla 180 milisaniye ekleyebilir.

## Anlatım ve oyunculuk notları

**Karakter provası** yeni bir **Pilot üret** çalıştırmasında `kelime` denetimiyle ve yeni günlük bölümlerde otomatik çalışır. Farklı bir kitabı yeni bir dosya adıyla yükle ve seri adını boş bırak. Böylece uyarlamada o kitaba ait kadro kullanılır. Ortak seri adı yalnızca aynı yapımın farklı dosyaları içindir.

1. Sistem aynı serideki karakterin doğrulanmış ses profilini arar. Profil yoksa önce bölümde tek başına söyleyeceği uygun replikleri kaydeder. Bunlar son mikste senaryodaki yerlerinde çalar.
2. Yeterli uyumlu örnek yoksa eksik karakter başına en fazla **iki kısa ek kayıt** alır ve kelimeleri denetler. Bu sınır o bölümde karakterin diyalog, anlatım ve iç sesi için ortaktır. Prova cümleleri bölüme girmez. Ek kayıt ve döküm API kotası kullanır. Bölümün kendi repliklerindeki kalite tekrarları ayrı sayılır.
3. Sistem güvenilir iki örnek bulursa sonraki repliklerin perdesini ve ses rengini bu profille karşılaştırır. Uyuşma yetersizse seçilen oyuncuyu korur. Başarılı bölümden sonra doğrulanmış profiller aynı seride tekrar kullanılabilir. **radyo-studyo**, **radyo-pilotu** veya **radyo-bolum** arşivindeki `karakter-provasi.html` dosyasında mevcut örnekleri dinleyebilirsin.

Yerel çalıştırmada bu özellik `PILOT_REHEARSAL=auto` ile açılır. Teknik denetim, eski kaydın devamı ve kayıttan önizleme yeni bir prova başlatmaz. Kota nedeniyle kesilen provaya ara kayıtlar geri yüklenerek devam edilirse kaydedilmiş örnekler yeniden üretilmez.

Uzun bir anlatım yüksek veya düşük bir perdeden başlayıp kendi kendine normale dönebilir. Böyle bir girişte stüdyo, güvenilir bir referans ve belirgin bir susma bulduğunda yalnız ilk cümle grubunun perdesini ayarlar. Dinleme kaydında `opening_ms` bu kısmın süresini gösterir.

**Karakter sesini karşılaştırma** için dinleme kontrolünde aynı oyuncunun iki repliğini art arda çalabilirsin. Anlatım, iç ses ve sahnedeki konuşma ayrı değerlendirilir. Birbiriyle uyuşmayan iki örnekle kalıcı ses profili oluşturulmaz.

Stüdyo, kuru kayıtta ses rengini sınırlı ölçüde dengeler ve sonucu yeniden ölçer. Karakterin ses rengine yaklaşmayan deneme atılır. Perde ayarı yalnızca repliğin üç kısmında da aynı yönde fark varsa yapılır ve 0,9 yarım sesi geçmez. Belirgin duygusal tepkilerde perde korunur. Sınırları tahmini ortak kayıtlarda iki oyuncunun da güvenilir referansı varsa ve ölçüm ayırt ediciyse yalnızca repliğin iç kısmında hafif ton ayarı yapılabilir. Üst üste konuşmalara dokunulmaz. Önizlemedeki `voice_match` kayıtları kabul edilen işlemlerin zamanlarını gösterir. Otomatik ölçümler oyuncunun kimliğini doğrulamaz.

Yeni senaryolarda bir oyuncunun cevabı önceki repliğe göre yönlendirilir. Örneğin kuşkuyu gideren kısa cevap daha net başlar. Utanarak yapılan bir itirafın başında düşünme payı kalır. Kayıt başlamışsa eski oyunculuk yönergeleri ve onaylı sesler korunur.

Stüdyo, kuru konuşma kanalında iki oyuncu arasındaki sessizliği ölçer. Uygun bir boşluk varsa tepki için en fazla 350 ms ekler. İlk sözün vurgusu en fazla 1,55 dB değişir. Konuşmadan ayrılabilen belirgin nefesleri en fazla 3 dB hafifletir. Yeni nefes sesi eklemez. Üst üste konuşmalarda bu ayarları atlar. Nefes tespiti yaklaşık olduğundan şüpheli yerleri dinleyerek kontrol et. Önizlemenin `onizleme-efektler.json` dosyasında `reaction` ve `breath` işaretleriyle ilgili zamanları bulabilirsin.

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
