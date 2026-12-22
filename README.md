# 3City OS

Malatya Büyükşehir Belediyesi (platform sahibi), Battalgazi ve Yeşilyurt belediyeleri (kiracılar) için akıllı şehir işletim sistemi. Bu depo ürünün **ilk çalışan sürümüdür (v0.1)**: gerçek 3D Malatya haritası üzerinde su, hava ve trafik, deprem ve acil durum modülleri, vatandaş uyarıları, iki aşamalı onay ve değiştirilemez denetim kaydı.

> **Önemli:** Harita, binalar, yollar, ilçe ve mahalle sınırları **gerçek** veridir. Sensör ölçümleri, DMA'lar, itfaiye istasyonları, olaylar ve vatandaş aboneleri **temsilidir (mock)** ve ekranda sarı **TEMSİLİ** etiketiyle işaretlidir. Gerçek kaynaklar bağlandıkça bu etiketler kalkar.

![Komuta panosu](docs/img/komuta.jpg)

## Çalıştırma (5 dakika)

Bilgisayarda yalnızca [Docker Desktop](https://www.docker.com/products/docker-desktop/) gerekir.

> **Mac kullanıcıları:** Depoyu iCloud ile eşitlenen bir klasöre (Belgeler, Masaüstü) koymayın; veritabanı orada
> açılamıyor. Ev klasörünüzde ayrı bir klasör kullanın, örneğin `mkdir -p ~/Projeler && cd ~/Projeler`.

```bash
git clone https://github.com/ahmetkose44/3city-os.git
cd 3city-os
docker compose up --build
```

İlk açılış birkaç dakika sürer (veritabanı kurulur, 74.114 bina yüklenir, 48 saatlik geçmiş veri üretilir). Sonra:

| Adres | Ne var |
| --- | --- |
| http://localhost:8080 | **Komuta panosu** (3D harita, modüller) |
| http://localhost:8000/docs | API belgeleri (deneyebileceğiniz arayüz) |
| http://localhost:8025 | Gönderilen uyarı e-postaları (Mailpit test kutusu) |

Durdurmak için `Ctrl+C`, verileri tamamen silip sıfırdan başlamak için `docker compose down -v`.

## Panoda neler var

- **Gerçek 3D Malatya:** Overture Maps / OpenStreetMap'ten 74.114 bina hacmi, yol ağı, Karakaya ve su yüzeyleri, 113 mahalle ve iki ilçenin gerçek sınırları, AWS arazi modeliyle dağlar ve vadiler. Binalar yüksekliğe, deprem risk sınıfına veya kullanıma göre renklenir; mahalleler nüfus yoğunluğu, riskli yapı payı veya deprem senaryosu hasarına göre boyanır. Her nesnenin üzerine gelince bilgi, tıklayınca ayrıntı ve grafik açılır. 2D/3D geçişi ve kamera döndürme var.
- **Üç belediye tek platformda:** Üst çubuktan Büyükşehir, Battalgazi veya Yeşilyurt seçilir. İlçe yalnızca kendi verisini görür (veritabanı seviyesinde satır güvenliği). Su, ulaşım ve itfaiye işlemleri 5216 sayılı Kanun gereği Büyükşehir yetkisindedir: ilçe bunları önerirse Büyükşehir Kent Operasyon Merkezi kuyruğuna talep olarak düşer.
- **Komuta:** Anlık göstergeler, uyarılar, 24 saatlik PM10 grafiği, Battalgazi ve Yeşilyurt karşılaştırması.
- **Su:** DMA bazında gelir getirmeyen su, gece minimum debisi (MNF) ile kaçak tahmini, 48 saatlik debi grafiği, basınç düşürme senaryosu (FAVAD yöntemi ile yıllık m³ ve TL tasarrufu, 2 bar hizmet sınırı kontrolü).
- **Hava ve trafik:** İstasyonlarda ulusal HKİ sınıfları, 48 saatlik PM10/PM2.5/NO₂, kavşak hizmet düzeyleri (HCM), uyarlanabilir sinyal planının TL ve CO₂ faydası. Plan onaylanınca kavşak gecikmeleri gerçekten düşer (kapalı döngü gösterimi).
- **Deprem ve acil:** Olay yaşam döngüsü, en yakın istasyondan sevk önerisi, itfaiye 8 dakika kapsaması ve en iyi yeni istasyon yeri, deprem senaryosu (Pütürge, Erkenek, Malatya Fayı), AFAD'dan gerçek son depremler.
- **İhbar ve şikâyet:** ALO 153, Beyaz Masa, mobil uygulama, web, CİMER ve sosyal medyadan gelen kayıtlar anlık olarak panoda ve haritada. Kayıt kategoriye göre doğru belediyeye düşer (su ve ulaşım Büyükşehir'e, diğerleri ilçeye), uygun saha ekibine atanır, ekibin durumu (müsait, yolda, sahada) ve konumu izlenir. Açık kayıtlar, süresi geçenler, ortalama çözüm süresi ve hedefte çözülme oranı hesaplanır. **ALO 153 ve Beyaz Masa kayıtları açıldığı an panoya düşer:** çağrı merkezi yazılımı imzalı web kancasıyla (Open311 biçimi) gönderir, kayıt saniyeler içinde listede ve haritada görünür, acil olanlar ekranda uyarı verir, en yakın uygun ekip önerilir (istenirse otomatik atanır). Aynı kayıt iki kez gelirse tek satır kalır; çağrı merkezinde kapatılan kayıt burada da kapanır. Firma geliştirme yapamazsa veritabanı değişiklik yakalama (Debezium) ya da 30 saniyelik çekme kullanılır. Firma için kılavuz: [docs/entegrasyon/alo153.md](docs/entegrasyon/alo153.md).
- **Saha ekibi telefon uygulaması** (`/saha.html`, ana ekrana eklenir): iş telefona düşer, ekip "yola çıktım" ve "vardım" der (vatandaşa bildirim gider, varış konumla kaydedilir). İş, iş yerine en çok 300 m'de çekilmiş konumlu ve saatli fotoğraf olmadan kapanmaz; fotoğrafın SHA-256 özeti saklanır. İnternet yokken çalışır: eylemler telefonda gerçek zamanıyla sırada bekler, bağlantı gelince gönderilir, aynı eylem iki kez işlenmez. Panoda "Saha ekipleri" ekranında canlı telefon önizlemesi var.
- **Nüfus ve sosyal:** mahalle düzeyinde yaş-cinsiyet piramidi, engelli payı, bakıma muhtaç ve yalnız yaşayan yaşlı sayısı, belediye anketinden memnuniyet endeksi (TÜİK yalnız il düzeyinde yayımlar). Seçilen gösterge haritayı renklendirir. Sistem bunlardan kural tabanlı öneriler çıkarır (mobil sağlık, kış ziyareti, tahliyede araç desteği, park eksikliği, ibadethanelerin dayanışma noktası olması); erişim mesafeleri gerçek kurum konumlarından hesaplanır.
- **KVKK:** panoda her şey toplulaştırılmıştır, 10 kişinin altındaki gruplar gizlenir. Kişi düzeyindeki kayıtlar (özel nitelikli veri) uygulama veritabanı rolüne kapalıdır; yalnız "Sosyal hizmetler uzmanı" rolü, amaç seçerek açar, 15 dakikada kendiliğinden kapanır, her açılış ve okuma denetim zincirine yazılır. Buradan verilen ziyaret görevinde kişinin adı ve adresi yalnız görevli ekibin telefonunda görünür.
- **Kurumlar ve ibadethaneler:** 1.305 gerçek nokta (Overture / OSM): okul, sağlık, emniyet, kamu, valilik, belediye, park ve 194 ibadethane; her kategori kendi rengiyle, ayrı ayrı açılıp kapanır.
- **Medya takibi:** Yerel haber ve sosyal medyada Malatya, Battalgazi, Yeşilyurt, belediye ve belediye başkanı geçen herkese açık güncel paylaşımlar. Konu (su, trafik, temizlik, deprem...) ve olumlu/olumsuz duygu analizi, başkan anılan içerikler, gündem grafiği. Kaynaklar: Google Haberler (yerel gazeteler dahil), yerel gazetelerin RSS beslemeleri, Bluesky. X, Instagram ve Facebook'un ücretsiz arama servisi yok; ücretli X API veya bir sosyal medya dinleme firmasıyla bağlanır.
- **Vatandaş uyarıları:** Hazır şablonlar (deprem, su kesintisi, hava kirliliği, yangın, sel), mahalle seçimi, kanal seçimi (SMS, belediye uygulaması bildirimi, e-posta), hedef kitle sayısı. Uyarı ikinci bir yetkili onaylayınca gönderilir ve uluslararası CAP 1.2 iletisi üretilir. Otomatik kurallar: Malatya'ya 100 km içinde **M5 ve üstü depremde uyarı onay beklemeden hemen gider**; M4-M5 arası deprem veya PM10 > 100 olunca sistem uyarı taslağını kendiliğinden onaya düşürür. Eşik `.env` içindeki `ALERT_AUTO_SEND_QUAKE_M` ile değişir.
- **Canlı araçlar:** Toplu taşıma (trambüs yeşil-turkuaz, otobüs yeşil), zabıta (mavi), itfaiye (kırmızı), belediye hizmet araçları (turuncu) ve tuzlama araçları (beyaz) haritada her türü ayrı renkte yanıp sönen ışıklar olarak 3 saniyede bir yer değiştirir. Üzerine gelince ya da tıklayınca hangi araç, hangi hat, hız, doluluk, gecikme, sonraki durak, kalan tuz görünür. Gerçek kurulumda araç takip (GPS/AVL) ve GTFS-Realtime akışı bağlanır; şimdilik `fleet` servisi gerçek yollar üzerinde temsili hareket üretir.
- **Ulaşım:** T1 trambüs (gerçek güzergâh ve duraklar) ve 5 temsili otobüs hattı; hat bazında gecikme ve doluluk. "Şehre gelişler ve ulaşım haberleri": Malatya Havalimanı'na inen uçaklar ve Maşti terminaline giren şehirlerarası otobüsler (sefer listesi temsili; DHMİ ve terminal peron sistemi bağlanacak).
- **Altyapı:** Elektrik nakil hatları, direkler, trafo merkezleri, santraller ve iletişim kuleleri OpenStreetMap'ten gerçek. İçme suyu, kanalizasyon, doğalgaz ve fiber kurum GIS verisi gelene kadar yol sınıfına göre şematik. AYKOME kazı izni çakışma kontrolü: yeni asfalttan sonra 120 gün içinde kazı "kritik", tarihleri örtüşen kazılar "ortak kanal fırsatı".
- **Kent işletmesi:** İçme suyu depoları (canlı doluluk, giriş/çıkış, kaç saat yeter), kış operasyonu (buzlanma riski, tuz stoku ve gecelik ihtiyaç, tuzlama araçları canlı), asfalt plenti ve stoklar, planlı yol bakım-onarım çalışmaları (ilerleme) ve ani tamiratlar.
- **Karar destek modelleri:** Olay önceliklendirme (5 ayarlanabilir ağırlık, her puanın bileşeni görünür), saha personeli kapasitesi (normal, kar, bayram senaryosu ve ekip kaydırma önerisi), su kayıp-kaçak (bütçeye göre en hızlı geri dönen müdahale paketi), elektrik tüketimi ve maliyet (üç zamanlı tarife, LED, pompayı geceye kaydırma, GES), hizmet süresi ve gecikme (atama, yol, sahada çözüm aşamaları). Hesaplar `services/api/app/domain/decision.py` içinde ve testli.
- **Yönetim 360°:** Başkanlık karar destek asistanı (tüm modüllerin güncel özetini okur; `.env` içinde `ANTHROPIC_API_KEY` varsa Claude Opus 5.5 ile yanıt verir, sunucu tarafı yedek model geçişi açıktır; anahtar yoksa kural tabanlı brifing üretir; veri değiştirmez, her soru denetim kaydına yazılır), bütçe ve harcama denetimi, ihale ve yüklenici performansı, imar ve kaçak yapı şüphesi, vatandaş memnuniyeti endeksi, araç filosu ve yakıt. Bütçe, ihale ve imar verisi temsilidir.
- **Dış canlı katmanlar** (OSIRIS projesindeki fikirlerden, kod baştan yazıldı; bkz. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)): Malatya üstündeki canlı uçaklar (OpenSky ADS-B, 10 sn) ve Malatya Havalimanı'na yaklaşan/inen uçaklar ulaşım haberlerinde; `OPENSKY_CLIENT_ID/SECRET` tanımlıysa gerçek geliş listesi temsili uçuş tablosunun yerine geçer. NASA FIRMS uydu yangın noktaları (`FIRMS_API_KEY`), USGS M2.5+ depremleri AFAD'ın yanında ikinci kaynak (aynı deprem 90 sn ve 30 km içinde ise bir kez yazılır, uyarı da bir kez gider), NASA EONET doğal olaylar ve gece-gündüz çizgisi. Kaynağa ulaşılamazsa katman boş kalır ya da `EXT_MOCK_FALLBACK=1` ile TEMSİLİ örnek gösterir.
- **Onay ve denetim:** Kritik her işlem (sinyal planı, basınç, sevk, toplu uyarı) iki farklı kişinin onayından geçer. Her adım SHA-256 zincirli, silinemez denetim kaydına yazılır; "Zinciri doğrula" düğmesi bütünlüğü kontrol eder.

![Deprem senaryosu](docs/img/deprem.jpg)

**Deneme senaryosu:** Battalgazi'ye geçin, Vatandaş uyarıları ekranından "Planlı su kesintisi" uyarısını Kernek için onaya gönderin. Sonra üst çubukta rolü "Vardiya amiri", kullanıcı adını başka bir isim yapın, Onay ve denetim ekranından onaylayın. Birkaç saniye içinde uyarı gönderilir; e-postaları http://localhost:8025 adresinde görürsünüz.

## Veri kaynakları

| Veri | Durum | Kaynak |
| --- | --- | --- |
| Binalar, yollar, su yüzeyleri, ilçe ve mahalle sınırları | Gerçek | Overture Maps 2026-11-18.0 (OpenStreetMap, ODbL) |
| Arazi yüksekliği | Gerçek | AWS Terrain Tiles (Mapzen), tarayıcı doğrudan çeker |
| Son depremler | Gerçek | AFAD açık olay servisi (internet yoksa temsili depremler gösterilir) |
| 2025 ilçe nüfusları | Gerçek | TÜİK ADNKS (mahallelere dağılımı temsili) |
| HKİ, HCM, FAVAD, IWA, CAP 1.2 | Gerçek yöntem | Ulusal ve uluslararası standartlar |
| Yerel haber ve sosyal medya | Gerçek (internet varsa) | Google Haberler RSS, yerel RSS, Bluesky; ulaşılamazsa temsili paylaşımlar |
| Sensör ölçümleri, DMA'lar, istasyonlar, olaylar, aboneler, bina risk sınıfları, ihbar kayıtları, saha ekipleri, mahalle yaş yapısı ve sosyal göstergeler, kişi kayıtları (sentetik) | **Temsili** | `services/api/app/seed.py`, `app/feeds/mock_feed.py` |
| Deprem hasar modeli | **Kaba gösterim** | OpenQuake ile değiştirilecek |

## Mimari

```
apps/web/            Komuta panosu: React + TypeScript + MapLibre GL (3D bina, arazi, vektör karo)
services/api/        Çekirdek API (Python FastAPI). Modüler monolit: her klasör bir servise karşılık gelir
  app/routers/       geo, live, water, mobility, emergency, actions, alerts, audit, ngsi-ld
  app/domain/        Hesap yöntemleri (su dengesi, FAVAD, HKİ, LOS, kapsama, deprem) ve birim testleri
  app/feeds/         TEMSİLİ sensör akışı (gerçek SCADA / IoT bağlanınca kalkar)
  app/integrations/  AFAD deprem akışı
  app/notify/        Vatandaş uyarıları: SMS, push, e-posta kanalları, CAP 1.2, otomatik kurallar
  app/media/         Medya takibi: kaynaklar, Türkçe konu ve duygu analizi, işçi
data/sql-migrations/ PostgreSQL + PostGIS + TimescaleDB şeması, satır düzeyi güvenlik, denetim zinciri
data/geo/            Malatya coğrafi verisi (Overture Maps)
scripts/overture/    Coğrafi veriyi Overture'dan yeniden üretme betikleri
docs/                Mimari karar kayıtları (ADR) ve yol haritası
```

Docker servisleri: `db` (PostgreSQL 16 + PostGIS + TimescaleDB), `seed` (ilk yükleme), `api`, `mock-feed` (sensör ve ihbar akışı), `notifier`, `media-monitor`, `mailpit`, `web` (nginx).

Dış sistemler için **NGSI-LD** uç noktası hazır: `GET /ngsi-ld/v1/entities?type=AirQualityObserved` (başlık `NGSILD-Tenant: yesilyurt`). Üretimde bu uç FIWARE Orion-LD'ye taşınacak.

## Geliştirici notları

```bash
# Sadece veritabanını docker'da, gerisini yerelde çalıştırmak için
docker compose up -d db mailpit
cd services/api && pip install -e ".[dev]"
GEO_DIR=../../data/geo python -m app.seed
uvicorn app.main:app --reload            # API :8000
python -m app.feeds.mock_feed            # ayrı terminalde
python -m app.notify.worker              # ayrı terminalde
pytest                                   # birim testleri
cd ../../apps/web && npm install && npm run dev   # pano :5173
```

Ayarlar için `.env.example` dosyasını `.env` olarak kopyalayın (SMS sağlayıcısı, birim maliyetler, otomatik uyarı eşiği).

## Bu sürümde olmayanlar (sıradaki işler)

- **Giriş sistemi:** Şimdilik kullanıcı ve rol üst çubuktan seçiliyor (geliştirme modu). Sırada Keycloak ile e-Devlet / kurumsal giriş.
- **Gerçek ihbar hattı ve ekip konumları:** ALO 153 / Beyaz Masa için giriş ucu hazır; çağrı merkezi firmasıyla anahtar ve kategori kodu eşlemesi yapılacak. Araç takip (GPS) entegrasyonu bekliyor.
- **Gerçek veri bağlantıları:** MASKİ SCADA, Çevre Bakanlığı hava istasyonları, belediye trafik sinyal sistemi, itfaiye sevk sistemi, TÜİK mahalle nüfusları, yapı envanteri. Her biri için kurum protokolü gerekir.
- **Gerçek SMS ve uygulama bildirimi:** Kanallar hazır, sağlayıcı (ör. Netgsm, İleti Merkezi) ve belediye uygulamasının Firebase projesi seçilince bağlanır. Şimdilik SMS ve bildirimler kayda yazılıyor.
- **Simülasyon motorları:** EPANET/WNTR (su), SUMO (trafik), OpenQuake (deprem) şu anki basit hesapların yerini alacak.
- **AI Mayor Copilot**, mobil saha uygulaması, Omniverse komuta duvarı, Kubernetes kurulumu.

Ayrıntılı yol haritası: [docs/yol-haritasi.md](docs/yol-haritasi.md).

Başka bir şehre kurulum (şehir paketi, ör. Nassau County, NY): [docs/yeni-sehir.md](docs/yeni-sehir.md).

## Lisans ve atıf

Harita verisi © OpenStreetMap katkıcıları (ODbL) ve Overture Maps Foundation. Arazi: AWS Terrain Tiles / Mapzen.

## Kullanıcı girişi (Keycloak)

Varsayılan geliştirme kipinde rol ve kullanıcı üst çubuktan seçilir. Gerçek girişle çalıştırmak için:

```bash
AUTH_MODE=oidc docker compose --profile auth up
```

Belediye (Büyükşehir / Battalgazi / Yeşilyurt) ve rol hesaptan gelir, sonradan değiştirilemez. Gösterim hesapları ve
üretime geçiş adımları: [docs/kimlik-dogrulama.md](docs/kimlik-dogrulama.md).

## Akıllı trafik yönlendirme

Kavşak kameralarından gelen sayımlarla 5/15/30 dk sonrasını tahmin eder; sıkışacak kollar için trafiği alternatif
güzergâhlara kaydırmayı, mahalle içi ve okul yollarına taşma olmadan, dener ve en iyi kararı önerir (yönlendirme,
sinyal süresi, ağır araç). Öneriler iki aşamalı onaydan geçer. Ekran: Hava ve trafik. Ayrıntı:
[docs/trafik-yonlendirme.md](docs/trafik-yonlendirme.md).

Kamerası olmayan yollarda hız TomTom'dan gelir: `.env` dosyasına `TOMTOM_API_KEY` yazıp `docker compose up -d`
yeterli. Ücretsiz katmanda aylık kota sayılır ve aşılmaz; kurumsal akış (protobuf, DATEX II) adresi verilince o
da kullanılır. Anahtar yoksa sistem temsili kamera akışıyla çalışmaya devam eder. Ayrıntı:
[docs/tomtom-trafik.md](docs/tomtom-trafik.md).


## Grid yönetimi

Pekin'in kentsel grid yönetimi örneği: şehir gerçek bina verisinden 500 m'lik 1.023 hücreye bölünür, her hücrenin bir
grid görevlisi vardır. Görevli hücresini dolaşır, sorunu vatandaş aramadan görüp telefondan fotoğrafla bildirir; kayıt
ilgili birime gider, birim "çözüldü" dediğinde aynı görevli yerinde teyit eder ya da yeniden açar. Ekran: Grid yönetimi,
telefon: `/saha.html?team=GRD-BG-01`. Ayrıntı: [docs/grid-yonetimi.md](docs/grid-yonetimi.md).

## Vatandaş uygulaması ve mahalle karnesi

`/vatandas.html`: talep aç ve takip et, sonucu puanla, e-belediye başvurusu ve randevu, mahalle uyarıları, en yakın
toplanma alanı. "Mahalle karnesi" ekranı her kaydın yanıt, çözüm ve memnuniyet sonucuyla mahalleleri ve birimleri
sıralar (Pekin 12345 modeli). Ayrıntı: [docs/vatandas-ve-mahalle-karnesi.md](docs/vatandas-ve-mahalle-karnesi.md).

## Mikro hava sensörleri, akıllı direkler, bağlantılı araç

"Akıllı sensörler" ekranı: 60 mikro hava sensörü sıcak noktayı bulup zabıta denetimini yönlendirir; 80 akıllı direk
uyarlanır LED, kamera, 5G ve acil çağrı butonu taşır; sinyalize kavşaklar bağlantılı araçlara faz ve yeşil dalga
bilgisi yayınlar, ambulansa öncelik verir. Ayrıntı: [docs/sensorler-direkler-v2x.md](docs/sensorler-direkler-v2x.md).
