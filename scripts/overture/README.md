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

## Şehir paketinin yönetim birimleri (admin_units.py)

Herhangi bir şehir paketi için ilçe (town/district) ve en küçük birim (mahalle/village) sınırlarını Overture
divisions verisinden üretir. Örnek, Nassau County:

```
BB=-73.77,40.54,-73.42,40.92
python scan.py "theme=divisions/type=division" $BB > /tmp/nas/division.json
python scan.py "theme=divisions/type=division_area" $BB > /tmp/nas/division_area.json
python fetch.py /tmp/nas/division.json $BB /tmp/nas/div.parquet id,names,subtype,class,hierarchies,parent_division_id,region,country
python fetch.py /tmp/nas/division_area.json $BB /tmp/nas/area.parquet id,division_id,names,subtype,class,geometry,is_land,is_territorial,region,country
python admin_units.py nassau-ny /tmp/nas/div.parquet /tmp/nas/area.parquet
```

2026-11-18.0 sürümünde Nassau için: 5 ilçe (3 town, 2 city) ve 65 poligonlu birim (36 village, 2 city, 19 CDP,
8 hamlet). 79 birimin Overture'da poligonu yok; liste `admin_units_report.json` içinde. Bunlar US Census TIGER
(County Subdivisions ve Places, ücretsiz) ile tamamlanmalı.
