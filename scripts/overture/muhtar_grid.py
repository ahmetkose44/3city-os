"""Mahalle muhtarlıkları → grid hücreleri (data/geo/mahalle_grid.json).

Girdi:
  data/muhtar/battalgazi-muhtarlar.txt, data/muhtar/yesilyurt-muhtarlar.txt  ("MAHALLE | MUHTAR", belediye sitelerinden)
  data/geo/neighborhoods.geojson, data/geo/districts.geojson                (kentsel mahalle sınırları, ilçe sınırları)
  Overture divisions (division + division_area) parquet: scan.py/fetch.py ile indirilir.

Geometri önceliği: 1) kentsel mahalle sınırı (neighborhoods.geojson), 2) Overture mahalle/köy alanı (kentsel
mahallelerle çakışan kısım çıkarılır, ilçe sınırına kırpılır), 3) yalnız nokta varsa ilçe içinde Voronoi hücresi
(yaklaşık). Hiçbiri yoksa hücre üretilmez ve rapora yazılır.

Kullanım: python muhtar_grid.py /tmp/muh/div.parquet /tmp/muh/area.parquet
"""
import json
import re
import sys
from collections import defaultdict

import pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import MultiPoint, mapping, shape
from shapely.ops import unary_union, voronoi_diagram

ROOT = __file__.rsplit("/scripts/", 1)[0]
SOURCES = {"bg": ("https://www.battalgazi.bel.tr/mahalle-ve-muhtarlarimiz/", "battalgazi-muhtarlar.txt"),
           "ys": ("https://yesilyurt.bel.tr/muhtarlar", "yesilyurt-muhtarlar.txt")}
FETCHED = "2026-12-21"
DIST_NAME = {"bg": "Battalgazi", "ys": "Yeşilyurt"}
# Belediye listesindeki yazım ↔ harita adı farkları (normalleştirilmiş)
ALIAS = {"SEHITFEVZI": "SEHITFEYZI", "HACIHALILOGLUCIFLIGI": "HACIHALILOGLUCIFTLIGI"}
# Haritada aynı adla birden çok kayıt olan ya da adı farklı yazılan, elle karar verilenler
MANUAL = {("ys", "CUMHURIYETORNEKKOY"): ("locality", "CUMHURIYET")}   # köy (locality), kentsel Cumhuriyet'ten ayrı


def norm(s: str) -> str:
    s = s.replace("İ", "I").replace("ı", "i").upper()
    s = s.translate(str.maketrans("ÇĞÖŞÜÂÎÛ", "CGOSUAIU"))
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"MAHALLESI", "", s)
    s = s.replace("BUYUK ", "B.").replace("KUCUK ", "K.").replace("MERKEZ ", "M.")
    s = re.sub(r"[^A-Z]", "", s)
    return ALIAS.get(s, s)


def title(s: str) -> str:
    out = []
    for w in s.split():
        w = w.replace("I", "ı").replace("İ", "i").lower() if w.isupper() else w
        out.append(w[:1].replace("i", "İ").replace("ı", "I").upper() + w[1:])
    return " ".join(out)


def main(div_path: str, area_path: str):
    dists = {f["properties"]["d"]: shape(f["geometry"]) for f in json.load(open(f"{ROOT}/data/geo/districts.geojson"))["features"]}
    urban = {}
    for f in json.load(open(f"{ROOT}/data/geo/neighborhoods.geojson"))["features"]:
        urban[(f["properties"]["d"], norm(f["properties"]["n"]))] = (f["properties"]["n"], shape(f["geometry"]))
    urban_union = unary_union([g for _, g in urban.values()])
    area = {r["division_id"]: r for r in pq.read_table(area_path).to_pylist()}
    cands = defaultdict(list)
    for r in pq.read_table(div_path).to_pylist():
        if r["subtype"] not in ("macrohood", "neighborhood", "locality", "microhood"):
            continue
        d = None
        for hh in r["hierarchies"] or []:
            ns = [x["name"] for x in hh]
            d = "bg" if "Battalgazi" in ns else "ys" if "Yeşilyurt" in ns else d
        if d:
            cands[(d, norm((r["names"] or {}).get("primary") or ""))].append(r)

    rows, report = [], {"geometri_yok": [], "yaklasik": [], "muhtarsiz_harita_mahallesi": []}
    for d, (url, fn) in SOURCES.items():
        for line in open(f"{ROOT}/data/muhtar/{fn}", encoding="utf-8"):
            if "|" not in line:
                continue
            mah, muh = [x.strip() for x in line.split("|")]
            k = norm(mah)
            alt = norm(mah.split("(")[1].rstrip(")")) if "(" in mah else None
            row = {"district": d, "mahalle": title(mah), "mahalle_kaynak": mah, "muhtar": title(muh),
                   "kaynak": url, "kaynak_tarihi": FETCHED, "harita_adi": None, "geom_kaynagi": None, "geom": None}
            if (d, k) in urban:
                row["harita_adi"], g = urban[(d, k)]
                row["geom_kaynagi"] = "kentsel mahalle sınırı (Overture)"
            else:
                sub, key = MANUAL.get((d, k), (None, k))
                c = [r for r in cands.get((d, key), []) + (cands.get((d, alt), []) if alt else []) if not sub or r["subtype"] == sub]
                c.sort(key=lambda r: ("macrohood", "neighborhood", "locality", "microhood").index(r["subtype"]))
                g = None
                for r in c:
                    if r["id"] in area:
                        g = wkb.loads(area[r["id"]]["geometry"]).buffer(0).intersection(dists[d]).difference(urban_union)
                        row["geom_kaynagi"] = f"Overture {r['subtype']} alanı"
                        if not g.is_empty:
                            break
                        g = None
                if g is None and c:
                    row["_pt"] = wkb.loads(c[0]["geometry"]).centroid
                    row["geom_kaynagi"] = "yaklaşık (köy noktasından Voronoi)"
                if (d, k) in MANUAL:
                    report["yaklasik"].append(f"{DIST_NAME[d]} / {row['mahalle']}: haritadaki Cumhuriyet köyü noktası ile eşlendi (doğrulanmalı)")
            if g is not None:
                row["geom"] = g
            rows.append(row)
    # çakışmaları gider: önce kentsel, sonra büyükten küçüğe
    taken = None
    for r in sorted([r for r in rows if r["geom"] is not None], key=lambda r: (r["geom_kaynagi"].startswith("Overture"), -r["geom"].area)):
        if taken is not None and r["geom_kaynagi"].startswith("Overture"):
            r["geom"] = r["geom"].difference(taken)
        taken = r["geom"] if taken is None else unary_union([taken, r["geom"]])
    # yalnız noktası olanlar: ilçenin boş kalan kısmında Voronoi
    for d in SOURCES:
        pts = [r for r in rows if r["district"] == d and r["geom"] is None and "_pt" in r]
        if not pts:
            continue
        free = dists[d].difference(taken) if taken is not None else dists[d]
        vor = voronoi_diagram(MultiPoint([r["_pt"] for r in pts]), envelope=dists[d].envelope)
        for r in pts:
            cell = next((v for v in vor.geoms if v.contains(r["_pt"])), None)
            # boş alanın tamamını yutmasın: noktanın ~1,5 km çevresiyle sınırlı
            r["geom"] = cell.intersection(free).intersection(r["_pt"].buffer(0.015)) if cell is not None else None
            report["yaklasik"].append(f"{DIST_NAME[d]} / {r['mahalle']}: sınır yok, köy noktasından yaklaşık hücre")
    for r in rows:
        if r["geom"] is None or r["geom"].is_empty:
            r["geom"], r["geom_kaynagi"] = None, None
            report["geometri_yok"].append(f"{DIST_NAME[r['district']]} / {r['mahalle']}")
        else:
            g = r["geom"].simplify(0.0002, preserve_topology=True)
            r["geom"] = mapping(g if g.geom_type in ("Polygon", "MultiPolygon") else unary_union(
                [p for p in getattr(g, "geoms", []) if p.geom_type in ("Polygon", "MultiPolygon")]))
        r.pop("_pt", None)
    used = {(r["district"], norm(r["harita_adi"])) for r in rows if r["harita_adi"]}
    report["muhtarsiz_harita_mahallesi"] = [f"{DIST_NAME[d]} / {n}" for (d, k), (n, _) in urban.items() if (d, k) not in used]
    out = {"kaynaklar": {DIST_NAME[d]: u for d, (u, _) in SOURCES.items()}, "alindi": FETCHED,
           "not": "Muhtar adları belediye sitelerinden okundu; seçim ya da değişiklik sonrası güncellenmeli.",
           "rapor": report, "mahalleler": rows}
    json.dump(out, open(f"{ROOT}/data/geo/mahalle_grid.json", "w"), ensure_ascii=False, separators=(",", ":"))
    print(len(rows), "mahalle;", json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
