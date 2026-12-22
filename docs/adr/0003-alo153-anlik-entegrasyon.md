# ADR 0003: ALO 153 ve Beyaz Masa kayıtlarının anlık alınması

**Durum:** Kabul edildi (2026-12-13)

## Bağlam
Ahmet Bey, ALO 153'e gelen ihbar ve şikâyetlerin 3City OS panosuna kayıt açıldığı an düşmesini istedi.
Çağrı merkezi ve Beyaz Masa yazılımı belediyenin mevcut sistemi; hangi firmanın ürünü olduğu ve
hangi arayüzleri sunduğu henüz bilinmiyor.

## Karar
Tek bir giriş noktası ve tek bir veri biçimi: **Open311 GeoReport v2 ServiceRequest**.
Kayıt nasıl gelirse gelsin `app/intake/service.py: ingest()` üzerinden geçer: doğrulanır, 3City kategorisine
çevrilir, 5216'ya göre sorumlu belediyeye yönlendirilir, en yakın uygun ekip önerilir.
`(kaynak, dış kayıt no)` benzersizdir; aynı kayıt iki kez gelse de tek satır olur.

Bağlantı yolları, tercih sırasıyla:

| Sıra | Yol | Gecikme | Ne gerekir |
|---|---|---|---|
| 1 | **Web kancası**: çağrı merkezi yazılımı kayıt açılınca `POST /api/v1/intake/alo153/requests` | < 1 sn | Firmanın küçük bir geliştirmesi (HMAC imzalı HTTP isteği) |
| 2 | **Değişiklik yakalama (Debezium)**: çağrı merkezi veritabanındaki tablo değişiklikleri Kafka'ya, oradan HTTP sink ile aynı uca | 1-3 sn | Veritabanına okuma yetkisi, Kafka Connect; firma geliştirmesi gerekmez |
| 3 | **Çekme**: `intake-poller` her 30 sn'de firmanın API'sini `updated_after` ile sorgular | ≤ 30 sn | Firmanın kayıt listeleyen bir API'si |

Panoya itme: `complaint` tablosundaki tetikleyici `pg_notify` yollar, API bunu Server-Sent Events ile
(`/api/v1/complaints/stream`) panoya aktarır. Her pano yalnız kendi kiracısının olaylarını alır.

## Güvenlik ve KVKK
- İstekler HMAC-SHA256 ile imzalanır, 5 dakikadan eski istek reddedilir. Üretimde ayrıca IP kısıtı ve mTLS önerilir.
- Vatandaşın adı ve telefonu 3City'ye gelmez; `citizen_ref` çağrı merkezi kaydına referanstır.
- Her alınan kayıt denetim zincirine (`complaint.intake`) ve `intake_log`'a yazılır.

## Sonuçlar
- Firma Open311 dışında bir biçim gönderiyorsa, dönüştürme `open311.normalize()` içinde ya da Debezium tarafında yapılır.
- Kategori kodları `INTAKE_CODE_MAP` ile eşlenir; eşlenmezse metinden tahmin edilir (`diger` son çare).
- Açık konu: 3City'de değişen durumun (ekip atandı, çözüldü) çağrı merkezine geri bildirilmesi, böylece vatandaş
  153'ü tekrar aradığında operatör durumu görebilir. Firmanın geri çağrı adresi öğrenilince eklenecek.
