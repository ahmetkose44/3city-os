# Mikro hava sensörleri, akıllı direkler ve bağlantılı araç

## Hava kalitesi mikro sensör ağı

Pekin binlerce düşük maliyetli PM2.5 sensörüyle kirliliği sokak düzeyinde izler. Kaynak bulununca denetim ekibi oraya
gider. 3City OS'te:

- 60 mikro sensör, en yoğun yapılaşmış grid hücrelerine yayılmış (konumlar gerçek, ölçümler TEMSİLİ). PM2.5, PM10 ve
  NO₂ değerleri 5 dakikada bir okunur. Bakanlığın referans istasyonları (ÇŞB) kalibrasyon için kullanılır.
- **Sıcak nokta kuralı:** sensör, 2,5 km içindeki sensörlerin medyanının 1,6 katını ve 55 µg/m³'ü aşarsa yerel bir kaynak
  vardır. Olası kaynak saat ve NO₂'ye göre önerilir: akşam ve gece kömür ya da katı yakıtla ısınma, gündüz açık alanda
  yakma ya da inşaat tozu, NO₂ yüksekse trafik.
- **Denetim:** operatör "Denetim gönder" der ya da 150 µg/m³ üstünde kendiliğinden gider. Kayıt `sensor` kanalından,
  "Hava kirliliği / açık yakma" konusuyla, mahallenin zabıtasına atanır. Değer çevresine inince sıcak nokta kapanır.

API: `GET /api/v1/sensors/air`, `GET /api/v1/sensors/air/{id}`, `POST /api/v1/sensors/air/hotspots/{id}/dispatch`.

## Akıllı aydınlatma direkleri

80 TEMSİLİ direk, ana yollarda gerçek konumlarda. Her direkte LED armatür ve donanım karışımı: kamera, hava ve gürültü
sensörü, 5G küçük hücre, araç şarjı, acil çağrı butonu.

- **Uyarlanır aydınlatma:** gün batımından 23:00'e %100, gece %40 (hareket algılanınca %100), gündüz kapalı. Bugünkü
  tüketim eski 250 W sodyum armatürle karşılaştırılır.
- **Olaylar:** acil çağrı (kamera görüntüsü ve iki yönlü ses operatöre açılır), arıza, gece gürültüsü, kalabalık.
  Operatör acil çağrıda olay kaydı açar (zabıta ve 112 bilgilendirilir) ya da yanlış alarm olarak kapatır.

API: `GET /api/v1/sensors/poles`, `POST /api/v1/sensors/poles/events/{id}/handle` (`dispatch`, `false_alarm`, `repair`).

## Bağlantılı araç (V2X)

Kavşak kameralı sinyalize kavşaklar için SAE J2735 SPaT/MAP iletisinin sadeleştirilmiş JSON karşılığı: her yönün anlık
fazı, değişime kalan süre ve 250 m geriden gelen araca yeşil dalga hız önerisi. Ambulans ve itfaiye için 2 dakika,
otobüs ve trambüs için 20 saniye öncelik verilir (`control_setting` içinde `v2x_priority:<kavşak>`).

Gerçekte faz bilgisi kavşak denetleyicisinden (NTCIP) okunur ve yol kenarı birimiyle (RSU, ETSI ITS-G5 ya da C-V2X)
yayınlanır. Bu kurulumdaki sinyal planları temsilidir.

API: `GET /api/v1/v2x/spat`, `POST /api/v1/v2x/priority`.

## Kent beyni

Komuta ekranındaki "Kent beyni" bölümü grid kapsamasını, mahalle karnesini, hava sıcak noktalarını, akıllı direk acil
çağrılarını ve görevlinin bulduğu kayıt payını tek satırda toplar; her kutu ilgili ekrana götürür. Dijital ikiz ve
senaryo çalıştırma (deprem, su, trafik) mevcut ekranlarda yer alır.
