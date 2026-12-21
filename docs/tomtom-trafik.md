# TomTom canlı trafik verisi

Kavşak kameraları yalnız kameralı kavşakların kollarını ölçer. Kentin geri kalanında yol hızını TomTom'dan alırız.
Bu bağlantı akıllı yönlendirme motorunun kullandığı yol durumunu besler: hangi yolun ne kadar yüklü olduğu,
alternatif güzergâhların süresi ve yayılma (taşma) denetimi.

Anahtar yoksa hiçbir istek atılmaz; sistem temsili kamera akışı ve gün içi profille çalışır.

## Kurulum (ücretsiz katman)

1. developer.tomtom.com'da hesap açın, bir API anahtarı oluşturun.
2. `.env` dosyasına `TOMTOM_API_KEY=...` yazın.
3. `docker compose up -d` (yalnız `traffic-feed` ve `api` yeniden başlar).
4. Hava ve trafik ekranının altındaki **Veri kaynakları** kartında TomTom "açık" görünür; kota kullanımı, canlı hız
   gelen yol sayısı ve güzergâh kontrolü burada izlenir. Aynı bilgi: `GET /api/v1/traffic/sources`.

Varsayılan uçlar TomTom'un yeni **Orbis** ailesidir (`apiVersion=2`, anahtar `TomTom-Api-Key` başlığında).
Orbis ucu isteği reddederse (400, 401, 403, 404) ya da olaylar boş dönerse o iş kendiliğinden eski uca (Traffic
v4/v5, Routing v1) geçer; ücretsiz anahtarlarda bu sık görülür (ör. Orbis olay ucu `Attributes` başlığı ister). Eski uç
da 401/403 verirse anahtarın o ürüne yetkisi yoktur: iş sessizce kapanır, Veri kaynakları kartında tek satırlık not
görünür (ör. ücretsiz anahtarda güzergâh kontrolü).

Güvenlik: eski uçlar anahtarı adreste taşır. Hata kayıtları, günlükler ve `/api/v1/traffic/sources` yanıtı anahtarı
`key=***` olarak gizler; httpx'in her isteği adresle yazan günlükleri kapalıdır. Hep eski uçları kullanmak için `TOMTOM_API_FAMILY=legacy`. Adres
`TOMTOM_BASE_URL` ile değiştirilebilir.

## Neler çekilir ve kota

Ücretsiz aylık haklar (TomTom fiyat sayfası, Aralık 2026): akış ve olay karosu 200 bin, olay ayrıntısı 2.500,
akış segment verisi 20 bin. Bütçeyi biz daha düşük tutarız; aralıklar bütçeyi ay boyunca eşit yayacak şekilde
kendiliğinden hesaplanır, gece (01.00-05.00) yarı hızda çalışır. Bütçe biterse o iş ay sonuna kadar durur,
sistem gün içi profile döner.

| İş | Uç | Varsayılan aylık bütçe | Yaklaşık aralık |
|---|---|---|---|
| Akış karosu (kent merkezi, zum 13, 24 karo) | Orbis `/maps/orbis/traffic/flow/vector/tile/{z}/{x}/{y}` | 60.000 | 17 dk |
| Olaylar (kaza, kapanma, yol çalışması) | Orbis `/maps/orbis/traffic/incidents/details` | 2.200 | 20 dk |
| Kavşak kolu hızı (en yüklü kollar önce) | `/traffic/services/4/flowSegmentData` | 15.000 | 3 dk, tek kol |
| Güzergâh çapraz kontrolü (4 koridor) | Orbis `/maps/orbis/routing/calculateRoute` | 2.000 | 1,5 sa |

Daha sık karo için bütçeyi artırın (`TOMTOM_FLOW_TILE_BUDGET`, ücretsiz sınır 200 bin) ya da zumu düşürün
(`TOMTOM_FLOW_ZOOM=12`, 6 karo, ana yollar). Ayarların hepsi `.env.example` dosyasındadır.

Güzergâh kontrolü kameralı kavşaklar arasındaki dört koridorda TomTom'un canlı süresini bizim modelin süresiyle
karşılaştırır. "Model / TomTom" oranı 1'den belirgin sapıyorsa modelin kapasite ve gecikme varsayımları
ayarlanmalıdır.

## Yol eşleme

TomTom verisi bizim yol parçalarımıza (Overture/OSM, `road` tablosu) üç yoldan oturtulur:

1. **Kimlik:** Kurumsal akış `segmentIds` içinde Overture **GERS** ya da **OSM yol** kimliği verirse doğrudan eşlenir
   (`road.gers_id`, `road.osm_way_id`). Bizim yol verimiz de Overture'dan geldiği için GERS en sağlam yoldur. Bu
   sütunlar şimdilik boştur: kurumsal akış başlamadan önce Overture verisi GERS kimlikleriyle yeniden yüklenmelidir.
2. **OpenLR:** Konum referans noktaları kendi grafımızda en yakın düğüme (yön uyumuyla) oturtulur, ardışık noktalar
   arası en kısa yol alınır.
3. **Geometri:** Karo çizgileri ve segment verisi için 12 m tampon içinde kalan ve çizgiye paralel uzanan parçalar.
   Sahte TomTom sunucusuyla yapılan denemede yavaş gösterilen bulvarın parçalarının %97'si doğru eşlendi;
   birkaç kısa, adsız bağlantı yolu da eşleşti.

Eşlemeler `traffic_ref_map` tablosunda önbelleklenir; karo geometrisi değişmedikçe yeniden hesaplanmaz.

## Motorla birleştirme

- Kayıtlar `traffic_speed_obs` zaman serisinde tutulur: kaynak, hız, göreli hız (hız / serbest akış), güven (TomTom
  güveni × eşleme puanı), kapanış, tahmin dakikası.
- Kamerası olmayan yolda yük oranı gün içi profil ile TomTom hızının güvenle ağırlıklı karışımıdır. Hızdan yük
  oranına BPR'nin tersiyle geçilir; kent içi için α=1 kullanılır (serbest akışın yarısı ≈ kapasite). Bu katsayı
  TEMSİLİDİR; gerçek kamera sayımlarıyla aynı yoldaki TomTom hızı karşılaştırılarak ayarlanmalıdır.
- Güveni 0,5 ve üstü olan yolda yolculuk süresi doğrudan ölçülen hızdan hesaplanır; yönlendirme denemesinde
  eklenen trafiğin etkisi bunun üstüne eklenir.
- Kamera sayımı olan kolda kamera esastır.
- Kurumsal akıştaki 15 ve 30 dakikalık TomTom tahminleri, kamera kollarının kendi tahminine güvenle ağırlıklı
  karıştırılır (`tomtom_forecast` alanı).
- `GET /api/v1/traffic/state` her yol için `source` (kamera, tomtom_tile, tomtom_segment, tomtom_feed,
  tomtom_datex, model) ve `confidence` döner; `summary.by_source` ve `incidents` (TomTom olayları) eklendi.

## Kurumsal akış (sözleşme sonrası)

TomTom ile sözleşme yapılınca verilen adresleri girin:

- `TOMTOM_FEED_URL`: protobuf `TrafficFlowGroup` (ProtobufTrafficFlow v12). Anlık hız, güven, göreli hız, trafik
  durumu, bölüm bazlı hızlar ve `minutesInFuture` tahmin adımları okunur. Sıkıştırılmış (gzip) yanıt desteklenir.
- `TOMTOM_DATEX_URL`: DATEX II (TomTom sürüm 13 şeması). `TravelTimeValue` kayıtlarından yolculuk süresi,
  serbest akış hızı, ortalama hız, göreli hız, kapanış ve güven; konum OpenLR ile.

Çözücüler bağımlılıksızdır ve TomTom'un gönderdiği şemalarla birim testlidir (`tests/test_tomtom.py`). Yalnız TMC
konumlu kayıtlar atlanır, çünkü Türkiye için TMC konum tablosu elimizde yok.

## Saklama ve kullanım koşulları

TomTom'un kullanım koşulları API'den alınan verinin önbelleğe alınmasını ve saklanmasını sınırlar; ücretsiz
değerlendirme hesabı ticari kullanım için değildir. Koşulların güncel metnini bu çalışma sırasında açamadık, bu yüzden
temkinli davranıyoruz:

- Ham yanıt saklanmaz; yalnız yol parçası başına türetilmiş hız tutulur.
- Hız kayıtları 48 saat sonra silinir (`TOMTOM_KEEP_HOURS`). Geçmiş trafik analizi için uzun süreli saklama
  gerekiyorsa bu, TomTom sözleşmesinde açıkça yazılmalıdır.
- TomTom verisi haritada gösterilirken TomTom adı kaynak olarak belirtilir.

Belediye adına canlı kullanıma geçmeden önce TomTom ile ticari lisans (ve gerekiyorsa saklama izni) yazılı olarak
netleştirilmelidir.

## Model kalibrasyonu (TomTom güzergâh süreleriyle)

Güzergâh kontrolü (kameralı kavşaklar arası 4 koridor) her çalıştığında modelin seçtiği yol, sınıf bazında serbest akış süresi ve kavşak sayısı `traffic_route_check` tablosuna yazılır. Biriken ölçümlerden şu model oturtulur:

`TomTom serbest akış süresi ≈ Σ çarpan(sınıf) × model süresi(sınıf) + kavşak gecikmesi × kavşak sayısı`

- Az ölçümde ya da koridor sayısı az iken tek ortak çarpan kullanılır; farklı koridor arttıkça sınıf bazında çarpanlara geçilir. Sönüm, tek ölçümün modeli savurmasını önler.
- Model yolunun uzunluğu TomTom'unkinden %10'dan fazla farklıysa iki taraf aynı yolu gitmemiştir (tek yön, kapalı yol). Bu ölçüm dışarıda bırakılır ve panoda "farklı yol" olarak görünür.
- Sonuç `traffic_calibration` tablosunda saklanır (30 gün) ve trafik motoruna uygulanır: sınıf hızı ve kavşak gecikmesi.
- "Veri kaynakları" kartı canlı model ↔ TomTom hatasını (son 48 saat) gösterir. Hata %15'in altına inene ve en az 8 ölçüm birikene kadar karar önerilerindeki kazançlar "kalibre edilmedi" diye işaretlenir.
- Yeni şema göçleri (015 ve sonrası) mevcut veritabanına her açılışta seed tarafından uygulanır (`schema_migration` tablosu); veritabanını silmek gerekmez.
