# ADR 0002: Harita MapLibre + Overture/OSM + kendi vektör karolarımız

**Durum:** Kabul edildi (v0.1) · **Tarih:** 2026-12-13

## Karar
- Web haritası MapLibre GL JS (açık kaynak, anahtar gerektirmez). 3D binalar `fill-extrusion`, arazi AWS Terrarium karoları.
- Bina, yol ve su verisi PostGIS'te tutulur ve API `ST_AsMVT` ile vektör karo olarak sunar. Dış harita sağlayıcısına bağımlılık yok; belediye sunucusunda (on-prem) çalışır.
- Ahmet Bey'in tercihi: Mapy.com yerine prototipteki Overture/OSM tabanlı 3D harita.

## Açık konular
- Etiket fontları (Noto Sans Regular, SIL OFL 1.1) `apps/web/public/fonts/` altında projeyle birlikte gelir; kapalı ağda da dış sunucu gerekmez. Türkçe karakterler 0-511 aralığındadır.
- Fotogerçekçi görünüm için CesiumJS + Google Photorealistic 3D Tiles veya belediyenin kendi hava fotogrametrisi (LOD2/LOD3, CityGML) ikinci aşamada değerlendirilecek.
- OSM'de yalnızca 1.293 binanın gerçek yüksekliği var; diğerleri taban alanından tahmin. Belediye yapı envanteri gelince düzelir.
