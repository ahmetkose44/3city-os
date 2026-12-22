# NASA gece ışığı ile olası elektrik kesintisi

Kaynak: NASA Black Marble günlük gece ışığı ürünleri (VIIRS gündüz-gece bandı, 15 yay saniyesi ≈ 460 m).
Uydular her gece yaklaşık 01:30 (TSİ) civarında geçer. Ay ışığı ve yüzey yansıması düzeltilmiş ışık kullanılır.

| Ürün | Uydu | Gecikme |
|---|---|---|
| VNP46A2_NRT, VJ146A2_NRT, VJ246A2_NRT | Suomi NPP, NOAA-20, NOAA-21 | yaklaşık 3 saat (LANCE) |
| VNP46A2, VJ146A2 | aynı | yaklaşık 1 hafta (standart, geçmişi doldurmak için) |

Malatya **h21v05** karosundadır (30–40° D, 30–40° K). h21v04 karosu 40° K'nin kuzeyini kapsar, Malatya'yı içermez.

## Kurulum

1. https://urs.earthdata.nasa.gov adresinde oturum açın, **Profile > Generate Token** ile jeton üretin.
2. **Applications > Authorized Apps** bölümünde **LAADS DAAC** uygulamasına izin verin.
3. `.env` dosyasına `EARTHDATA_TOKEN=...` satırını ekleyin (depoya girmez, günlüklerde `***` görünür).
4. `docker compose up -d --build`. `night-lights` servisi ilk çalışmada son 40 geceyi indirir.

Jeton yoksa servis bekler, pano "jeton eklenmemiş" der. Jetonun geçerlilik süresi yaklaşık 60 gündür.

**Hızlı (NRT) dosyalar için lisans:** LANCE sunucuları (nrt3/nrt4.modaps.eosdis.nasa.gov) ilk indirmede Earthdata
hesabında veri lisansının onaylanmasını ister. Pano bu durumda "lisansı onayla" bağlantısını gösterir; bağlantıyı
açıp aynı hesapla oturum açın ve kabul edin. Lisans onaylanmadan yalnız arşiv indirilir. Arşiv yaklaşık 7 hafta
geriden geldiği için yalnız karşılaştırma tabanını kurar; bugünkü kesinti için NRT gerekir.

Bir sunucu reddederse işçi o turda yalnız o sunucuyu atlar, diğer kaynaklarla devam eder. Reddedilen dosyalar
12 saat sonra yeniden denenir.

## Nasıl çalışır

1. CMR'de (cmr.earthdata.nasa.gov) kent sınırına değen yeni dosyalar aranır (3 saatte bir).
2. Dosya indirilir (jeton yalnız NASA alanlarına gider, imzalı CloudFront adreslerine gönderilmez), yalnız Malatya penceresi okunur, dosya silinir. Aynı uydunun aynı gecesi iki kez alınmaz.
3. Geçerli piksel: `Mandatory_Quality_Flag` 0 ya da 1 ve dolgu değeri değil. Boşluk doldurulmuş ışık
   (`Gap_Filled_...`) kullanılmaz, çünkü kesinti gecesini eski gecelerle örter.
4. Her mahalle hücresi için ortalama ışık, geçerli piksel oranı ve kar oranı `ntl_night` tablosuna yazılır.
   Pikselden küçük mahalleler en yakın pikseli kullanır.
5. Karar (app/ntl/analyze.py): o gecenin ışığı, aynı hücrenin son 30 açık gecesinin ortancasıyla kıyaslanır.
   - Açık gök < %60: **bulutlu**, karar yok. Kar > %30: **karlı**, karar yok.
   - 5'ten az açık gece: **gece az**. Ortanca < 5 nW: **ışık çok az, karar yok** (kırsal mahallelerde oran gürültülüdür).
   - Oran < 0,5: **olası kesinti**. Oran < 0,75: **ışıkta düşüş**. Yoksa **normal**.
   - Aynı gece birden çok uydu varsa açık gök oranı en yüksek olan seçilir.

Uç noktalar: `GET /api/v1/ntl/status`, `/api/v1/ntl/summary`, `/api/v1/ntl/cells` (GeoJSON), `/api/v1/ntl/cell/{id}` (90 günlük seri).

## Sınırlar

- Ölçüm gecede bir kez, 01:30 civarındadır. Gündüz ya da gece yarısından önce biten kesintiler görünmez.
- Bulut, kar, dolunay ve bayram ya da ramazan gibi davranış değişiklikleri ışığı etkiler. Sonuç bir uyarıdır;
  kesinti teyidi Fırat EDAŞ arıza kaydıyla (OMS) yapılmalıdır.
- 460 m çözünürlükte sokak düzeyinde değil, mahalle düzeyinde karar verilir.
- Veri NASA'nın açık veri politikasıyla ücretsizdir; kaynak belirtilerek kullanılmalıdır.
