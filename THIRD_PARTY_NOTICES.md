# Üçüncü taraf bildirimleri

## Kod ve fikirler

- **OSIRIS** (github.com/simplifaisoul/osiris, MIT Lisansı). Canlı uçak, yangın noktası, USGS deprem, EONET ve gece-gündüz
  katmanı fikirleri bu projeden alındı. 3City OS'taki karşılıkları (`services/api/app/integrations/external.py`,
  `apps/web/src/MapView.tsx` içindeki `nightPolygon`) baştan yazıldı; OSIRIS'ten kod kopyalanmadı. İleride kod alınırsa
  aşağıdaki MIT metni korunmalıdır.

  > Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
  > documentation files (the "Software"), to deal in the Software without restriction... The above copyright notice and
  > this permission notice shall be included in all copies or substantial portions of the Software.

- **three.js** (MIT) ve **3DTilesRendererJS** (NASA-AMMOS, Apache 2.0): gerçekçi 3B görünüm. **Draco** çözücüsü
  (`apps/web/public/draco/`, Google, Apache 2.0) three.js paketinden alınmıştır.

## Veri kaynakları ve kullanım koşulları

| Kaynak | Ne için | Koşul |
|---|---|---|
| Overture Maps / OpenStreetMap | Binalar, yollar, sınırlar, altyapı, kurumlar | ODbL, atıf zorunlu |
| AWS Terrain Tiles (Terrarium) | Arazi modeli | Açık veri, atıf |
| AFAD Deprem Dairesi | Depremler | Açık servis |
| USGS Earthquake Hazards | Depremler (ikinci kaynak) | Kamu malı (ABD hükümeti) |
| OpenSky Network | Canlı uçaklar, Malatya Havalimanı gelişleri | Ücretsiz erişim araştırma ve kâr amacı gütmeyen kullanım için; belediye kurulumunda OpenSky ile sözleşme ya da ticari ADS-B sağlayıcısı gerekir |
| NASA FIRMS | Aktif yangın noktaları | Açık veri, ücretsiz MAP_KEY, atıf |
| NASA EONET | Doğal olaylar | Açık veri, atıf |
| MTA (LIRR, metro) | Portal: seferler, duyurular, durak ve hat bilgisi | Ücretsiz; "MTA lisanslı" denemez, logo ve haritalar ayrı lisans ister, veri kendi sunucumuzdan verilir |
| USGS 3DEP lidar (NY_LongIsland_Z18_2014) | 3B görünüm: çatı, yükseklik, ağaç | Kamu malı (ABD hükümeti), atıf |
| NYS ITS Geospatial Services hava fotoğrafı | 3B görünümde zemin ve çatı rengi (tarayıcı doğrudan alır) | Olduğu gibi sunulur, atıf |
| Google Photorealistic 3D Tiles (isteğe bağlı) | Fotoğraftan 3B görünüm | Google Maps Platform koşulları: saklama ve türev veri yasak, atıf zorunlu |
| NWS, NOAA CO-OPS, USGS Water Data, OpenFEMA | Portal: hava, gelgit, su seviyesi, afet ilanları | Kamu malı (ABD hükümeti), atıf; OpenFEMA feragat metni gösterilir |

## Noto Sans harita etiket yazı tipi

`apps/web/public/fonts/Noto Sans Regular/*.pbf`, MapLibre glif biçiminde, [protomaps/basemaps-assets](https://github.com/protomaps/basemaps-assets) deposundan alınmıştır. Yazı tipi telif hakkı The Noto Project Authors'a aittir ve SIL Open Font License 1.1 ile dağıtılır. Lisans metni: `apps/web/public/fonts/OFL.txt`.
