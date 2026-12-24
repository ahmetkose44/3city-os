# Yeni şehir ekleme (şehir paketi)

3City OS tek kod tabanıdır. Şehre özgü her şey bir **şehir paketinde** durur ve `CITY` ayarıyla seçilir:

```
services/api/app/cities/<şehir>/city.toml     ayarlar (bu belge)
data/cities/<şehir>/geo/                      coğrafi dosyalar (Malatya'nınki tarihsel olarak data/geo)
```

Mevcut paketler: `malatya` (tam, varsayılan) ve `nassau-ny` (iskelet: belediyeler, 5 ilçe, 65 yönetim birimi, kaynak listesi).

## 1. Paketi kopyala ve doldur

`services/api/app/cities/nassau-ny/city.toml` iyi bir başlangıçtır. Bölümler:

| Bölüm | Ne içerir |
|---|---|
| `[city]` | kimlik, ad, ülke, dil (`locale`, `locales`), saat dilimi, para birimi, birimler, `bbox` (minlon, minlat, maxlon, maxlat), harita merkezi ve yakınlığı, metre hesapları için `utm_epsg`, `geo_dir`, `metro` (her şeyi gören üst yönetim), `demo_seed`, gerçek/temsili etiketleri |
| `[[tenants]]` | belediyeler: `id`, `name`, `short_name`, `kind` (`metropolitan` ya da `district`), `district_code` (coğrafi dosyadaki ilçe kodu) |
| `[admin]` | en küçük birimin ve sorumlusunun adı (mahalle/muhtar, village/village official), `overture` alanı (içe aktarma ayarı) |
| `[areas]` | dış kaynakların sorgu alanları (deprem, uçak, yangın). Yoksa `bbox` biraz genişletilir |
| `[hotline]` | belediye hattı (153, 311) |
| `[alerts]` | CAP 1.2; ağ geçidi `cap` (kendi SMS/push/e-posta kanallarımız) ya da `ipaws` (ABD, FEMA), yetkili kurum, otomatik deprem uyarısı eşiği (0 = kapalı) |
| `[sources]` | hangi bağdaştırıcılar açık: `quakes` (afad, usgs), `weather` (open-meteo), `weather_alerts` (nws), `traffic` (tomtom) ve `tomtom_lang`, `satellite`, `hydro`, `transit_gtfs_rt` (GTFS-Realtime akışları), `transit_gtfs_static` |
| `[[weather_points]]` | hava tahmini ve ekip uyarısı noktaları |

Ortam değişkenleri pakettekini her zaman ezer (ör. `AFAD_ENABLED=0`, `ALERT_AUTO_SEND_QUAKE_M=6`). Paket açılışta
doğrulanır: eksik alan, ters `bbox` ya da `tenants` içinde olmayan `metro` hata verir.

## 2. Yönetim birimlerini üret

```
cd scripts/overture
python scan.py "theme=divisions/type=division" <bbox> > /tmp/x/division.json
python scan.py "theme=divisions/type=division_area" <bbox> > /tmp/x/division_area.json
python fetch.py ... (bkz. scripts/overture/README.md)
python admin_units.py <şehir> /tmp/x/div.parquet /tmp/x/area.parquet
```

Çıktı `districts.geojson`, `neighborhoods.geojson` ve poligonu bulunmayan birimlerin listesidir
(`admin_units_report.json`). ABD'de eksikler US Census TIGER (County Subdivisions ve Places) ile tamamlanmalı.
Bina, yol ve su dosyaları isteğe bağlıdır: yoksa seed bunları atlar. Overture'dan üretmek için `process.py`.

## 3. Çalıştır

```
# .env
CITY=nassau-ny
CITY_GEO=data/cities/nassau-ny/geo
docker compose up -d --build
docker compose --profile transit up -d transit-feed      # GTFS-Realtime akışları varsa
```

`CITY` ve `CITY_GEO` mutlaka `.env` dosyasında dursun: komutu bunlar olmadan yeniden çalıştırmak servisleri aynı veritabanı üzerinde Malatya ayarıyla açar.

Her şehir kendi veritabanıyla çalışır (ayrı kurulum ya da ayrı `docker compose -p <ad>` projesi).

Yeni bir veritabanında seed şunları yapar: göçleri uygular, paketteki belediyeleri yazar, sınırları yükler ve her
yönetim birimini bir grid hücresi yapar (görevli atanmaz). `demo_seed = "malatya"` dışındaki şehirlerde TEMSİLİ
gösterim verisi (sensör, ekip, olay) üretilmez. Ekranlar gerçek kaynak bağlanana kadar "veri yok" gösterir.

## 4. Kod tarafında nelere dikkat

- Üst yönetim yetkisi veritabanında `is_metro()` ile verilir (tenant.kind = 'metropolitan'). Kodda kiracı kimliği yazmayın; `config.METRO` kullanın.
- Saat dilimi `city.tz()`, metre hesapları `city.CITY["utm_epsg"]`, sorgu alanları `city.area("...")`.
- Kaynak seçimi `city.has("quakes", "usgs")` gibi. Yeni bağdaştırıcı ekleyince pakette bir anahtar açın.
- Arayüz ve API metinleri Türkçe yazılır; ekrana çizilirken `apps/web/src/i18n/en.json` sözlüğünden çevrilir (`src/jsx/jsx-runtime.ts`). Değişen parçalar anahtarda `{0}`, `{1}` olur. Eksikleri `node scripts/i18n/extract.cjs` listeler. Şehre özgü sözcükler (ör. Trambüs → LIRR train) paketin `[terms]` bölümündedir.
- Marka: pakette `[brand]` varsa logo, ad ve alt başlık oradan gelir; yoksa 3City OS. `[ui] split_weather_traffic` hava ve trafiği iki bölüme ayırır.
- Ölçüler kaynakta metriktir; pakette `units = "imperial"` ise ekrana yazılırken mil, fit, °F ve psi olur (`apps/web/src/units.ts`).
- Gerçek olmayan her değer arayüzde TEMSİLİ (İngilizcede SIMULATED) etiketi taşır.

### Dil ve harita ayarları

- Diller: Türkçe metin anahtardır; karşılıkları `apps/web/src/i18n/en.json` ve `es.json` içindedir.
- Yeni metin ekleyince `node scripts/i18n/extract.cjs` ve `python scripts/i18n/extract_api.py` çalıştırın. Eksik çeviride hata verirler, CI de bunları çalıştırır.
- `city.toml` `[ui]`: `section_layers` (bölüm yalnız kendi katmanını gösterir), `airports` (havaalanı bölümü).
- `[sources]`: `aircraft = "adsb.lol"`, `airport_status`.
- Nassau veri üretimi: `scripts/nassau/build_airports.py` (FAA) ve `build_schools.py` (NCES).

## ABD canlı kaynakları

`/api/v1/portal/*` uçları (LIRR, metro, MTA duyuruları, NWS, NOAA, USGS, FEMA) Ulaşım, Su, Hava ve Acil panellerindeki kartları besler
(`apps/web/src/panels/LiveUS.tsx`). Durağan dosyaları (`county.geojson`, `rail.json`, `rail_lines.geojson`, `gauges.json`)
`scripts/nassau/build_reference.py`, hat ve durakları (`transit.json`) `scripts/nassau/build_transit.py` üretir.
MTA koşulları: veri ziyaretçiye bizim sunucumuzdan gider, güncel değilse kart bunu yazar.

## Nassau County durumu (2026-12-22)

| Konu | Durum |
|---|---|
| Belediyeler | Nassau County (metro), Hempstead, North Hempstead, Oyster Bay (town), Glen Cove, Long Beach (city) |
| Yönetim birimleri | 133 yerleşim. Resmî sınırı olmayan 13 semt `[admin.includes]` ile içinde bulunduğu birime bağlıdır. Overture ve Census TIGER (`scripts/nassau/add_cdps.py`) |
| Toplu taşıma | MTA GTFS-RT LIRR, LIRR uyarıları, A C E ve B D F M hatları (anahtarsız, Mac'te doğrulandı). NICE hat ve durakları gerçek (GTFS mdb-521), araç konumları Simulated. MTA verisi ücretsiz, logo ve haritalar lisans ister |
| Hava | Open-Meteo tahmini, NWS etkin uyarıları |
| Deprem | USGS |
| Halka uyarı | CAP 1.2, IPAWS profili hazır; gönderim için FEMA COG kimliği, sertifika ve anlaşma (MOA) gerekir |
| Su ve kıyı | USGS su seviyeleri ve NOAA Kings Point gelgiti: `integrations/us_hazards.py`, Su panelinde canlı |
| Afet | OpenFEMA afet ilanları: `integrations/us_hazards.py`, Acil panelinde |
| Marka | NassAI, alt başlık Cognitive City OS; bayrak renklerinin koyu zemin için açılmış tonları #EF4A66 ve #5C93F5 |
| Gösterim verisi | `app/demo/nassau.py`; hepsi SIMULATED etiketli |
| 911 / acil olaylar | Açık veri yok; ilçe polisi ve OEM ile anlaşma gerekir. O zamana kadar Simulated |
| Bina, yol | 405.076 bina, yollar, sular ve kurumlar Overture'dan (`scripts/overture/city_layers.py`) |
| Arayüz dili | İngilizce varsayılan; bütün paneller çevrili |
