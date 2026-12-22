"""Şehir paketinin yönetim birimlerini (ilçe/town ve mahalle/village) Overture divisions verisinden üretir.

Çıktı, seed'in okuduğu biçimdir (paketteki geo_dir altına):
  districts.geojson      ilçe düzeyi (properties: d = district_code, n = ad)
  neighborhoods.geojson  en küçük birim (properties: d, i = sıra no, n = ad, a = km², k = Overture sınıfı, src)
  admin_units_report.json  poligonu olmayan birimlerin listesi (TIGER gibi başka kaynaktan tamamlanmalı)

Kullanım (önce scan.py + fetch.py ile division ve division_area parquet indirilir, bkz. README.md):
  python admin_units.py nassau-ny /tmp/nas/div.parquet /tmp/nas/area.parquet

Eşleme: paketteki [admin].overture.county altındaki birimler. Birimin hiyerarşisindeki ilçe adı (ör. "Hempstead")
paketteki belediyenin short_name'i ile eşleşir; hiyerarşide ilçe yoksa birimin merkezinin düştüğü ilçe poligonu alınır.
"""
import json
import os
import sys
import tomllib

import pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import mapping
from shapely.ops import unary_union

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SIMPLIFY_DEG = 0.00008     # ≈ 7 m; depo boyutu için


def main(city_id: str, div_path: str, area_path: str):
    pack = tomllib.load(open(os.path.join(ROOT, "services/api/app/cities", city_id, "city.toml"), "rb"))
    ov = pack["admin"]["overture"]
    county = ov["county"]
    by_short = {t["short_name"]: t for t in pack["tenants"] if t.get("district_code")}
    divs = {r["id"]: r for r in pq.read_table(div_path).to_pylist()}
    polys: dict[str, list] = {}
    for a in pq.read_table(area_path).to_pylist():
        if a.get("class") in (None, "land"):
            polys.setdefault(a["division_id"], []).append(wkb.loads(a["geometry"]))

    def path(d):
        return [x["name"] for x in (d.get("hierarchies") or [[]])[0]]

    def geom(d):
        g = polys.get(d["id"])
        return unary_union(g).buffer(0) if g else None

    # ilçe düzeyi: county'nin doğrudan altındaki, pakette belediyesi olan birimler
    districts = {}
    for d in divs.values():
        p = path(d)
        if len(p) >= 2 and p[-2] == county and p[-1] in by_short and geom(d) is not None:
            districts[by_short[p[-1]]["district_code"]] = (p[-1], geom(d))
    missing_d = sorted(set(t["district_code"] for t in by_short.values()) - set(districts))

    units, no_poly = [], []
    for d in divs.values():
        p = path(d)
        if county not in p or d["subtype"] not in ("locality", "localadmin") or p[-1] == county:
            continue
        if p[-1] in by_short and len(p) == p.index(county) + 2 and by_short[p[-1]]["kind"] == "district" \
                and not by_short[p[-1]]["id"].startswith("city-"):
            continue                       # town'ın kendisi birim değil (city'ler hem ilçe hem birim)
        g = geom(d)
        if g is None:
            no_poly.append({"name": p[-1], "class": d.get("class"), "parent": p[-2]})
            continue
        parent = p[p.index(county) + 1]
        code = by_short[parent]["district_code"] if parent in by_short else None
        if code is None or parent == p[-1] and parent not in by_short:
            c = g.representative_point()
            code = next((k for k, (_, dg) in districts.items() if dg.contains(c)), None)
        if code is None:
            no_poly.append({"name": p[-1], "class": d.get("class"), "parent": parent, "reason": "ilçe bulunamadı"})
            continue
        units.append((code, p[-1], d.get("class"), g))

    geo_dir = os.path.join(ROOT, pack["city"]["geo_dir"])
    os.makedirs(geo_dir, exist_ok=True)

    def feat(props, g):
        return {"type": "Feature", "properties": props, "geometry": mapping(g.simplify(SIMPLIFY_DEG, preserve_topology=True))}

    dfc = {"type": "FeatureCollection", "features": [feat({"d": k, "n": n}, g) for k, (n, g) in sorted(districts.items())]}
    units.sort(key=lambda u: (u[0], u[1]))
    nfc = {"type": "FeatureCollection", "features": [
        feat({"d": code, "i": i + 1, "n": name, "k": cls, "a": round(area_km2(g), 3), "src": "Overture divisions"}, g)
        for i, (code, name, cls, g) in enumerate(units)]}
    json.dump(dfc, open(os.path.join(geo_dir, "districts.geojson"), "w"), ensure_ascii=False)
    json.dump(nfc, open(os.path.join(geo_dir, "neighborhoods.geojson"), "w"), ensure_ascii=False)
    report = {"districts": len(districts), "districts_missing": missing_d, "units": len(units),
              "units_by_class": {c: sum(1 for u in units if u[2] == c) for c in sorted({str(u[2]) for u in units})},
              "units_without_polygon": sorted(no_poly, key=lambda x: (x["parent"], x["name"])),
              "source": "Overture Maps divisions (OSM, ODbL; US Census TIGER ile tamamlanmalı)"}
    json.dump(report, open(os.path.join(geo_dir, "admin_units_report.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != "units_without_polygon"}, ensure_ascii=False),
          f"poligonsuz: {len(no_poly)}")


def area_km2(g) -> float:
    lat = g.centroid.y
    import math
    return g.area * (111.32 ** 2) * math.cos(math.radians(lat))


if __name__ == "__main__":
    main(*sys.argv[1:4])
