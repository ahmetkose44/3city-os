# Üçüncü taraf bildirimleri

## Kod ve fikirler

- **OSIRIS** (github.com/simplifaisoul/osiris, MIT Lisansı). Canlı uçak, yangın noktası, USGS deprem, EONET ve gece-gündüz
  katmanı fikirleri bu projeden alındı. 3City OS'taki karşılıkları (`services/api/app/integrations/external.py`,
  `apps/web/src/MapView.tsx` içindeki `nightPolygon`) baştan yazıldı; OSIRIS'ten kod kopyalanmadı. İleride kod alınırsa
  aşağıdaki MIT metni korunmalıdır.

  > Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
  > documentation files (the "Software"), to deal in the Software without restriction... The above copyright notice and
  > this permission notice shall be included in all copies or substantial portions of the Software.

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
| NWS, NOAA CO-OPS, USGS Water Data, OpenFEMA | Portal: hava, gelgit, su seviyesi, afet ilanları | Kamu malı (ABD hükümeti), atıf; OpenFEMA feragat metni gösterilir |
| Public Sans (`@fontsource-variable/public-sans`) | Portal yazı tipi | SIL OFL 1.1 |

## Noto Sans harita etiket yazı tipi

`apps/web/public/fonts/Noto Sans Regular/*.pbf`, MapLibre glif biçiminde, [protomaps/basemaps-assets](https://github.com/protomaps/basemaps-assets) deposundan alınmıştır. Yazı tipi telif hakkı The Noto Project Authors'a aittir ve SIL Open Font License 1.1 ile dağıtılır. Lisans metni: `apps/web/public/fonts/OFL.txt`.
