# Akıllı trafik yönlendirme

Kavşak kamera analitiğinden gelen sayımlarla yol ağının durumunu kestirir, 5/15/30 dakika sonrasını tahmin eder ve
sıkışacak kollar için **yan etkisi denetlenmiş** kararlar önerir. Hiçbir karar kendiliğinden uygulanmaz: öneri →
iki aşamalı onay (öneren ve onaylayan farklı kişi) → 60 dakikalık plan, hepsi denetim zincirinde.

## Akış

1. **Kamera sayımı** (`traffic_camera_obs`, 60 sn): kavşak kolu başına araç sınıfı (otomobil, ağır araç, otobüs,
   motosiklet), kuyruk uzunluğu, doluluk. Kol, PostGIS yol ağındaki kenara eşlenir. Şimdilik TEMSİLİ akış
   (`MOCK_TRAFFIC_CAMERAS=1`); gerçek kamera analitik yazılımı aynı tabloya yazar.
2. **Yol durumu**: PCU/sa akış (otomobil 1, ağır araç 2,5, otobüs 2, motosiklet 0,4). Yük oranı
   x = max(q/c, 2·doluluk): akış çökmüş ama kuyruk varsa sıkışık rejim doğru yakalanır (Greenshields).
   Kameranın olmadığı yollarda gün içi profil ile tahmini arka plan akışı.
3. **Tahmin**: kol başına 5 dk'lık kovalar, Holt (seviye + eğilim) ile gün içi profilin karışımı. 15 dk içinde
   %85'i aşacak kol işaretlenir.
4. **Yayılma etkisi**: sıkışan kolu kullanan geçen trafik için koridor kurulur (≈1 km geri → kol → ≈1 km düz devam).
   Darboğaz kavşağa hiç girmeyen 3 alternatif güzergâh bulunur (mahalle/okul yolları aramada 3 kat pahalı).
   Trafiğin %10-40'ı alternatiflere MSA ile dağıtılır; her alıcı yolun yük oranı yeniden hesaplanır.
   **Reddedilir**: ana yolda %85'i, mahalle içi ve okul bölgesinde (okula 150 m) %70'i aşan ya da mahalle/okul
   yoluna 150 PCU/sa'ten fazla ekleyen her seçenek. En çok araç-saat kazandıran geçerli oran önerilir.
5. **Süre modeli**: yol parçasında BPR, ana kavşaklarda HCM 2000 sinyalize kavşak gecikmesi (d1 + d2). Kentte
   sıkışıklığın asıl kaynağı kavşak olduğu için kazanç hesabı bununla anlamlı olur.
6. **Öneri türleri**: yönlendirme (değişken mesaj panosu ve belediye uygulaması mesajı), sinyal yeşil sürelerinin
   yoğunluğa göre yeniden dağıtımı (Webster), zirve saatte ağır araç kısıtı.

## API

| Uç | Ne yapar |
|---|---|
| `GET /api/v1/traffic/state` | Yük oranına göre renklendirilmiş yollar, kameralar, özet |
| `GET /api/v1/traffic/forecast` | Kol başına şimdi / 5 / 15 / 30 dk yük oranı, kuyruk, ağır araç payı |
| `POST /api/v1/traffic/scenario` | Ne olur: `{road_id, shift_pct, camera_id}`; kazanç, aşan yollar, güzergâhlar |
| `GET /api/v1/traffic/recommendations` | Sıralı öneriler, elenen alternatifler ve elenme nedeni |
| `POST /api/v1/traffic/recommendations/{id}/propose` | Öneriyi onay kuyruğuna gönderir (`traffic_plan`) |
| `GET /api/v1/traffic/stream` | 30 sn'de bir özet (SSE) |

Onay `POST /api/v1/actions/{id}/approve` ile verilir (Vardiya amiri / Başkan, öneren kişi onaylayamaz).

## Bilinen varsayımlar (gerçek veriyle değişecek)

- Geçen trafik payı %50 kabul edildi; plaka tanıma veya Bluetooth/Wi-Fi eşleştirmeyle köken-varış ölçülecek.
- Yol tablosunda tek yön bilgisi yok, yollar iki yönlü kabul edildi; belediye yol envanteri (şerit, tek yön,
  sinyal planı) bağlanınca kapasite ve yönler düzelir.
- Mevcut sinyal planı eşit bölünmüş varsayıldı; sinyal kontrolcüsü bağlanınca gerçek plan okunur.
- `MOCK_TRAFFIC_PEAK` temsili kameralar için: `1` akşam zirvesinde tutar (gösterim), `0` gün içi profil, `auto` (varsayılan) TomTom anahtarı varsa `0`.
- Sinyalize kavşak varsayımı: en az 4 ana yol kolunun buluştuğu düğüm. Gerçek sinyal envanteri gelince ona bağlanmalı.
