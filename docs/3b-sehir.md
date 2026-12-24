# Gerçekçi 3B şehir

Haritanın sağ üstünde iki düğme vardır. Normal harita aynen durur; düğme yalnız 3B paketi olan şehirde görünür.

| Düğme | Kaynak | Ücret |
|---|---|---|
| Gerçekçi 3D | Kendi verimiz: USGS lazer ölçümünden çatı, yükseklik ve ağaçlar; New York Eyaleti hava fotoğrafı | Yok |
| Fotoğraf 3D | Google Photorealistic 3D Tiles; anahtar yoksa düğme görünmez | Ayda ilk 1.000 açılış ücretsiz, sonra 1.000 açılış 6 dolar |

Şimdilik yalnız Syosset vardır.

## Ne gerçek, ne temsili
- **Ölçülmüş:** bina yüksekliği, çatı biçimi, ağaçların yeri ve boyu (USGS 3DEP, 2014). 2014'ten sonra yapılan değişiklikler görünmez.
- **Gerçek fotoğraf:** zemin ve çatı renkleri. Tarayıcı bunları eyaletin açık sunucusundan alır; bizde saklanmaz.
- **Temsili:** duvar rengi, pencereler, ağaç türü. Bina taban çizgileri Overture/OSM'dendir.

## Yeni yer eklemek
```
pip install numpy scipy shapely pyproj laspy lazrs pillow
python scripts/nassau/build_3d.py "Woodbury"
```
Yer adı `neighborhoods.geojson` içindeki addır. Syosset için indirme ve hesap birkaç dakika, çıktı yaklaşık 1 MB tutar.
Başka bir şehir için `EPT` adresini o bölgenin USGS lazer paketine çevirin ve `city.toml` içine `[ui.real3d]` ekleyin.

## Google görünümünü açmak
1. console.cloud.google.com adresinde proje açın ve faturalamayı (kart) bağlayın.
2. **Map Tiles API**'yi etkinleştirin.
3. Bir API anahtarı oluşturun; "API restrictions" altında yalnız Map Tiles API'yi seçin.
4. `.env` dosyasına `GOOGLE_MAPS_API_KEY=...` yazın ve `docker compose up -d api` çalıştırın.

Anahtar tarayıcıya gitmez; istekler API'den geçer. `GOOGLE_3D_MONTHLY_CAP` (varsayılan 900) dolunca görünüm ay başına kadar durur.
Ücretli birim, sayfada görünümün ilk açılışıdır; bir oturum en çok üç saat sürer.

Google koşulları: karolar saklanamaz, üzerinden çizim ya da ölçüm yapılamaz, Google adı ve kaynak satırı görünür kalmalıdır.
Kendi canlı katmanlarımızı üstüne koymak serbesttir.
