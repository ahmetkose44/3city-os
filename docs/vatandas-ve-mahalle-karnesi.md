# Vatandaş uygulaması ve mahalle karnesi

Pekin'in iki uygulamasının karşılığı: tek şikâyet hattı 12345 ile her kaydın sonucuna göre mahalle ve sokak
yönetimlerinin sıralanması, ve belediye hizmetlerini tek yerde toplayan vatandaş uygulaması.

## Malatya Belediyem (`/vatandas.html`)

| Bölüm | Ne yapar |
|---|---|
| Giriş | Cep telefonu ve tek kullanımlık kod. Geliştirmede kod 123456 (`CITIZEN_OTP_DEV=1`); üretimde SMS ya da e-Devlet. Numara saklanmaz, tuzlu özeti ve son 4 hanesi tutulur (`CITIZEN_PEPPER`). |
| Ana sayfa | Mahalle karnesi (puan, sıra, şehir ortalaması), mahalleye gönderilen uyarılar, yakındaki yol çalışmaları, açık talepler, yaklaşan randevu. |
| Bildir | Konu, açıklama, isteğe bağlı fotoğraf ve konum. Kayıt `mobil` kanalından açılır, 5216'ya göre doğru belediyeye ve birime gider. |
| Taleplerim | Alındı, ekip atandı, çalışılıyor, çözüldü adımları; grid görevlisinin teyidi; çözülen talebe 1-5 puan. 2 ve altı puan amire düşer. |
| Hizmetler | e-Belediye başvuruları (su aboneliği, imar durumu, işyeri ruhsatı, sosyal yardım, evde bakım, cenaze, ağaç budama) ve randevular (nikâh, imar görüşmesi, halk günü). Kapsam Büyükşehir ya da mahallenin ilçesi. |
| Yakınımda | En yakın deprem toplanma alanı, duraklar, sağlık, emniyet, belediye, okul, park, ibadethane. |

Belediye tarafı: panoda "Vatandaş uygulaması" ekranı. Başvuruların durumunu değiştirme (incele, onayla, reddet,
tamamla), yaklaşan randevular, memnun olmayan vatandaşlar ve canlı telefon önizlemesi.

API: `/api/v1/citizen/*` (vatandaş, `X-Citizen-Token`), `/api/v1/citizen-admin/*` (belediye personeli).

## Mahalle karnesi

Son 7/30/90 gün, mahalle başına:

| Bileşen | Ağırlık | Ölçü |
|---|---|---|
| Hedef sürede çözüm | %35 | SLA içinde çözülen kayıtların payı |
| Çözüm hızı | %25 | çözüm süresi / hedef süre oranının medyanı (hedefte bitti = 0,5) |
| İlk yanıt | %15 | kayıttan ekip atamasına medyan süre (120 dk = 0) |
| Vatandaş puanı | %15 | 1-5 ortalaması (puan yoksa 0,6 varsayılır) |
| Yeniden açılmama | %10 | teyitte ya da vatandaş itirazıyla yeniden açılmayan pay |

En az 5 kayıt olmayan mahalle puanlanmaz. Tüm kanallar (ALO 153, Beyaz Masa, CİMER, uygulama, grid görevlisi) ve tüm
kurumların işleri mahallesine göre sayılır. Önceki dönemle fark eğilim olarak gösterilir. Birim ve ekip sıralaması
aynı hesapla yapılır. Ekran: "Mahalle karnesi"; harita mahalleleri puana göre renklendirir.

API: `GET /api/v1/performance/neighborhoods?days=30`, `GET /api/v1/performance/units?days=30`.

## Temsili olanlar

60 günlük geçmiş kayıtlar ve puanları, toplanma alanları ve randevu takvimindeki dolu saatlerin bir kısmı temsilidir.
Mahalleler arasındaki hız farkı demo için sabit bir çarpanla üretilir.
