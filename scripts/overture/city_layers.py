"""Bir şehir paketinin bina, yol, su, kurum ve altyapı katmanlarını üretir (seed.py'nin okuduğu biçimde).

    python city_layers.py nassau-ny /tmp/ov        # /tmp/ov: fetch.py çıktıları (bld, seg, water, poi, infra .parquet)

Sınırlar paketteki districts.geojson ve neighborhoods.geojson'dan gelir (admin_units.py). Bina kaydındaki ilçe
numarası, districts.geojson'daki sıradır (1'den başlar). Yüksekliği bilinmeyen binada kat sayısı tahmin edilir ve
e=1 yazılır; sınıfı bilinmeyen küçük binalar (≤ 350 m²) konut (house) sayılır.
Garaj, baraka ve 45 m² altındaki yapılar dosyayı küçük tutmak için alınmaz.
"""
import collections
import gzip
import json
import math
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import shapely
from shapely.geometry import mapping, shape

PACK, SRC = sys.argv[1], Path(sys.argv[2])
GEO = Path(__file__).parents[2] / "data" / "cities" / PACK / "geo"
KC = {"apartments": 1, "residential": 1, "dormitory": 1, "school": 2, "university": 2, "kindergarten": 2, "college": 2,
      "mosque": 3, "church": 3, "synagogue": 3, "temple": 3, "chapel": 3, "industrial": 4, "warehouse": 4, "factory": 4,
      "hospital": 5, "commercial": 6, "retail": 6, "office": 6, "supermarket": 6, "hotel": 6, "house": 7, "detached": 7,
      "semidetached_house": 7, "terrace": 7, "garage": 8, "garages": 8, "shed": 8, "carport": 8, "public": 9, "civic": 9,
      "government": 9, "fire_station": 9}
ROADS = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}
MINOR = {"residential", "unclassified", "living_street"}
POI = {"okul": {"elementary_school", "high_school", "middle_school", "preschool", "college_university"},
       "saglik": {"hospital", "general_hospital", "specialty_hospital", "urgent_care_clinic"},
       "emniyet": {"police_station"}, "kamu": {"government_office", "government_department", "library", "courthouse"},
       "belediye": {"fire_station"}, "park": {"park", "dog_park", "beach", "national_park"},
       "ibadet": {"christian_place_of_worship", "jewish_place_of_worship", "muslim_place_of_worship", "hindu_place_of_worship",
                  "buddhist_place_of_worship", "place_of_worship"}}
INFRA = {"power_line": "pl", "minor_line": "pl", "substation": "ss", "plant": "pp", "generator": "gen", "communication_tower": "ct",
         "mobile_phone_tower": "ct", "power_tower": "pt", "railway_station": "rs", "dam": "dam", "pipeline": "pi", "bus_station": "bs", "traffic_signals": "sig"}


def read(name, cols):
    t = pq.read_table(SRC / f"{name}.parquet", columns=[*cols, "geometry"])
    return t.select(cols).to_pylist(), shapely.from_wkb(t.column("geometry").to_numpy(zero_copy_only=False))


def write(name, data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    (GEO / name).write_bytes(gzip.compress(raw, 9, mtime=0) if name.endswith(".gz") else raw)
    print(name, (GEO / name).stat().st_size // 1024, "KB")


def feat(g, props, n=5):
    m = mapping(shapely.set_precision(g, 10 ** -n, mode="pointwise"))
    return {"type": "Feature", "properties": props, "geometry": m}


def fc(fs):
    return {"type": "FeatureCollection", "features": fs}


def main():
    ds = [shape(f["geometry"]) for f in json.loads((GEO / "districts.geojson").read_text())["features"]]
    nbf = json.loads((GEO / "neighborhoods.geojson").read_text())["features"]
    dt, nt = shapely.STRtree(ds), shapely.STRtree([shape(f["geometry"]) for f in nbf])
    area = shapely.union_all(ds)
    shapely.prepare(area)
    x0, y0, _, _ = area.bounds
    kx, ky = math.cos(math.radians(y0 + 0.2)) * 111320, 110570
    origin, scale = (round(x0 - 0.01, 2), round(y0 - 0.01, 2)), 1e5

    def owner(tree, pts):
        out = np.full(len(pts), -1)
        i, j = tree.query(pts, predicate="within")
        out[i[::-1]] = j[::-1]
        return out

    # Kurum noktaları
    rows, geo = read("poi", ["names", "basic_category", "confidence"])
    inside, cat_of, pois = shapely.contains(area, geo), {t: c for c, ts in POI.items() for t in ts}, []
    for r, g, ok in zip(rows, geo, inside, strict=True):
        c = cat_of.get(r["basic_category"])
        if ok and c and (r["confidence"] or 0) >= 0.6:
            pois.append((c, (r["names"] or {}).get("primary") or "", g))
    write("poi.geojson", fc([feat(g, {"c": c, "n": n}, 6) for c, n, g in pois]))
    print(collections.Counter(c for c, _, _ in pois))

    # Binalar
    rows, geo = read("bld", ["height", "num_floors", "class"])
    multi = shapely.get_type_id(geo) == 6
    geo[multi] = [max(g.geoms, key=lambda p: p.area) for g in geo[multi]]
    m2, c = shapely.area(geo) * kx * ky, shapely.point_on_surface(geo)
    d, nb = owner(dt, c), owner(nt, c)
    kind = np.array([KC.get(r["class"] or "", 0) for r in rows])
    bt = shapely.STRtree(geo)
    big = [p for p in pois if p[0] in ("okul", "saglik", "ibadet")]
    for i, j in zip(*bt.query([p[2] for p in big], predicate="within"), strict=True):
        if kind[j] == 0:
            kind[j] = {"okul": 2, "saglik": 5, "ibadet": 3}[big[i][0]]
    kind[(kind == 0) & (m2 <= 350)] = 7
    simple = shapely.simplify(geo, 0.000008)
    out, known = [], 0
    for i in np.nonzero((d >= 0) & (m2 >= 45) & (kind != 8))[0]:
        ring = np.round((shapely.get_coordinates(simple[i].exterior)[:-1] - origin) * scale).astype(int)
        if len(ring) < 3:
            continue
        r, k = rows[i], int(kind[i])
        h, est = r["height"] or (r["num_floors"] or 0) * 3.1, 0
        if h:
            known += 1
        else:
            est, h = 1, 7.0 if k == 7 else 9.0 if k in (2, 3, 6) else 12.0 if k in (1, 5) else 6.5
        flat = np.vstack([ring[:1], np.diff(ring, axis=0)]).ravel().tolist()
        out.append([round(float(h), 1), k * 2 + est, int(d[i]) + 1, int(nb[i]) if nb[i] < 0 else nbf[nb[i]]["properties"]["i"], *flat])
    write("buildings.compact.json.gz", {"o": origin, "s": scale, "b": out})
    print(len(out), "bina,", known, "yüksekliği biliniyor")

    # Yollar ve demiryolu
    rows, geo = read("seg", ["class", "subtype", "names"])
    near, fs = shapely.intersects(area, geo), []
    for r, g, ok in zip(rows, shapely.simplify(geo, 0.00002), near, strict=True):
        k = "rail" if r["subtype"] == "rail" and r["class"] == "standard_gauge" else r["class"]
        if not ok or (k != "rail" and k not in ROADS):
            continue
        name = (r["names"] or {}).get("primary")
        fs.append(feat(g, {"c": k, **({"n": name} if name and k not in MINOR else {})}))
    write("roads.geojson.gz", fc(fs))
    print(len(fs), "yol parçası")

    # Su yüzeyleri
    rows, geo = read("water", ["subtype", "class", "names"])
    clip = shapely.box(-73.80, 40.52, -73.38, 40.98) if PACK == "nassau-ny" else shapely.box(*area.buffer(0.03).bounds)
    fs = []
    for r, g in zip(rows, geo, strict=True):
        if r["class"] == "swimming_pool" or r["subtype"] in ("human_made", "spring", "physical"):
            continue
        g = shapely.make_valid(shapely.intersection(shapely.make_valid(g), clip))
        name = (r["names"] or {}).get("primary")
        polygon = g.geom_type in ("Polygon", "MultiPolygon")
        if g.is_empty or g.geom_type not in ("Polygon", "MultiPolygon", "LineString", "MultiLineString"):
            continue
        if (polygon and g.area * kx * ky < 1500) or (not polygon and not name):
            continue
        fs.append(feat(shapely.simplify(g, 0.00006), {"s": r["subtype"], **({"n": name} if name else {})}))
    write("water.geojson", fc(fs))

    # Altyapı: enerji hatları, trafo, santral, haberleşme kulesi
    rows, geo = read("infra", ["class", "names"])
    near, fs = shapely.intersects(area, geo), []
    for r, g, ok in zip(rows, geo, near, strict=True):
        k = INFRA.get(r["class"])
        if not ok or not k:
            continue
        if k not in ("pl", "pi"):
            g = shapely.point_on_surface(g)
        name = (r["names"] or {}).get("primary")
        fs.append(feat(shapely.simplify(g, 0.00005), {"k": k, **({"n": name} if name else {})}))
    write("infra.geojson", fc(fs))
    print(collections.Counter(f["properties"]["k"] for f in fs))


if __name__ == "__main__":
    main()
