# Overture Maps'ten Malatya verisini yeniden üretmek

`data/geo/` altındaki dosyalar bu betiklerle üretildi (Overture sürümü `2026-11-18.0`).

```bash
pip install pyarrow shapely
# 1) Hangi parquet satır gruplarının Malatya kutusuna düştüğünü bul
python scan.py theme=buildings/type=building 38.16,38.26,38.44,38.44 > bld-hits.json
python scan.py theme=divisions/type=division_area 37.9,38.1,38.8,38.6 > div-hits.json
python scan.py theme=transportation/type=segment 37.9,38.1,38.8,38.6 > seg-hits.json
python scan.py theme=base/type=water 37.9,38.1,38.8,38.6 > water-hits.json
# 2) Satırları indir (anonim S3)
python fetch.py bld-hits.json 38.16,38.26,38.44,38.44 /tmp/overture/bld.parquet id,geometry,height,num_floors,class,subtype
# ... diğer temalar için aynı şekilde (div, seg, water)
# 3) GeoJSON ve kompakt bina dosyasını üret
SRC=/tmp/overture/ OUT=data/geo-raw/ python process.py
```

Kolon listeleri Overture şemasına göre ayarlanmalıdır. Atıf: Overture Maps Foundation, © OpenStreetMap katkıcıları (ODbL).
