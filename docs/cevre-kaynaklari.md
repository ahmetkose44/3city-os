# Ücretsiz çevre kaynakları

Servis: `env-feed` (`python -m app.env.worker`). Uç noktalar: `/api/v1/env/status`, `/weather`, `/air?gas=NO2|SO2`, `/heat`.
Pano: Hava ve trafik ekranı. Harita: Katmanlar > Canlı akışlar > "Uydudan hava kirliliği", "Yaz ısı adası".

## Hava tahmini (Open-Meteo, anahtarsız)

- Saatte bir, 5 nokta (merkez, Battalgazi, Yeşilyurt, Erhaç, Gündüzbey) için 4 günlük saatlik tahmin.
  Model: Open-Meteo en iyi eşleşme (ECMWF IFS 9 km dahil); `OPENMETEO_MODELS=ecmwf_ifs` ile sabitlenebilir.
- Ekip uyarıları (önümüzdeki 24 saat, app/env/weather.py): kar ≥ 2 cm (≥ 10 cm kırmızı), sıfır altı ve ıslak zemin ya da
  ıslak zeminde sıfır altı buzlanma (≤ -5 °C ya da karla kırmızı), yağışsız ≤ -3 °C kuru don (≤ -10 °C kırmızı), rüzgâr hamlesi ≥ 50 km/sa (≥ 75 kırmızı), yağış ≥ 15 mm (≥ 30 kırmızı).
- **Lisans:** ücretsiz uç ticari olmayan kullanım içindir. Belediye üretimde kullanacaksa Open-Meteo ticari
  aboneliği alınıp `OPENMETEO_API_KEY` girilmeli (adres kendiliğinden `customer-api` olur). Veri CC BY 4.0.

## Copernicus Data Space hesabı (Sentinel-5P ve Landsat için)

1. https://dataspace.copernicus.eu adresinde ücretsiz hesap açın.
2. Sentinel Hub panelinde **User settings > OAuth clients > Create** ile istemci oluşturun.
3. `.env`: `CDSE_CLIENT_ID=...` ve `CDSE_CLIENT_SECRET=...` (gizli anahtar yalnız bir kez gösterilir).
4. `docker compose up -d --build env-feed`.

Ücretsiz hesap ayda 10.000 istek ve 10.000 işlem birimi verir. Sistem `CDSE_BUDGET` (varsayılan 8.000) aşılmadan durur;
kullanım `api_quota` tablosunda (provider `cdse`) ve kartta görünür. Tahmini kullanım ayda ≈ 2.500 istek.

## Hava kirliliği (Sentinel-5P TROPOMI)

- Troposferik NO₂ her gün (ilk çalışmada son 30 gün), SO₂ haftada bir; hızlı (NRTI) ürün.
- Kent 0,1°'lik karelere bölünür (≈ 38 bölge); uydu pikseli ≈ 5,5 × 3,5 km olduğu için mahalle ölçeği anlamsızdır.
- Kart: kent ortalaması serisi ve son günün değeri / 30 gün ortancası oranı en yüksek bölgeler (×1,2 sarı, ×1,5 kırmızı).
- Sınır: bulutlu günlerde değer yoktur; geçiş ≈ 13:30 olduğu için sabah ve akşam ısınma doruğunu tam görmez.

## Yaz ısı adası (Landsat 8-9)

- Her mahalle için haziran-ağustos bulutsuz geçişlerin ortalaması (BQA ile bulut, gölge, kar maskesi), ≈ 60 m örnekleme.
- CDSE'de Landsat yalnız Seviye-1'dir: B10 parlaklık sıcaklığı yüzey sıcaklığından birkaç derece sapar; mahalleler arası
  fark ve sıralama güvenilirdir. Son yaz bir kez, yaz aylarında ayda bir güncellenir.

## Zemin ve bina hareketi (Sentinel-1 radar) — henüz yok

Türkiye için hazır ve ücretsiz bir hız ürünü yok: Avrupa Zemin Hareketi Servisi (EGMS) Türkiye'yi kapsamıyor,
NASA OPERA yalnız Kuzey Amerika. COMET LiCSAR (Leeds) Türkiye dahil ham Sentinel-1 interferogramlarını ücretsiz verir
(≈ 100 m, OGL v3) ama bina ölçeğinde hız için LiCSBAS ya da benzeri zaman serisi işlemesi gerekir (ayrı sunucu, günler).
Seçenekler: üniversite işbirliği (ör. ODTÜ, İTÜ InSAR grupları), ticari InSAR hizmeti ya da kendi işleme hattı.


## Copernicus hız sınırı ve kota (2026-12-22)

- Ücretsiz hesap: dakikada 300 istek ve 300 işlem birimi (PU), ayda 10.000 istek ve 10.000 PU.
- İstemci istekleri aralıklı gönderir (varsayılan dakikada 100 istek ve 200 PU: `CDSE_REQ_PER_MIN`, `CDSE_PU_PER_MIN`).
- 429 gelirse `Retry-After` kadar, başlık yoksa 5, 10, 20, 40 sn bekleyip tekrar dener. 5 denemede geçmezse tur bırakılır ve bir saat sonra kaldığı yerden devam eder.
- Aylık sınır (403 INSUFFICIENT…) ayrı ele alınır: o ay başka istek atılmaz. Harcanan PU `x-processingunits-spent` başlığından okunur, `api_quota.pu` sütununda tutulur (bütçe `CDSE_PU_BUDGET`, varsayılan 8.000).
- Isı adası yarım kaldıysa eksik mahalleler sonraki turda alınır.
- Sentinel-5P kalite eşiği: NO₂ ≥ 0,75, SO₂ ≥ 0,5. Hızlı (NRTI) ve sonradan işlenen (OFFL) ürünler birlikte kullanılır. Kışın bulut ve kar yüzünden günlerin yarısından fazlası boş gelebilir; kart kapsama oranını gösterir.
