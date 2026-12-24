"""Adds the Nassau hamlets that have no polygon in Overture, from US Census TIGER place boundaries (public domain).

The Census site is not needed: https://github.com/generalpiston/geojson-us-city-boundaries republishes TIGER places
as one GeoJSON file per place. Run after scripts/overture/admin_units.py and before scripts/overture/city_layers.py:

  python scripts/nassau/add_cdps.py /tmp/tiger
"""
import json
import pathlib
import sys
import urllib.error
import urllib.request

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

URL = "https://raw.githubusercontent.com/generalpiston/geojson-us-city-boundaries/master/cities/ny/{}.json"
GEO = pathlib.Path(__file__).resolve().parents[2] / "data/cities/nassau-ny/geo"
# Places named like their town, which Overture's list hides
SAME_AS_TOWN = [{"name": "Hempstead (village)", "class": "village", "parent": "Hempstead"},
                {"name": "Oyster Bay (hamlet)", "class": "hamlet", "parent": "Oyster Bay"}]
KM2 = 111.32 * 0.7576 * 110.57          # one square degree at 40.73 N


def fetch(name: str, cache: pathlib.Path) -> dict | None:
    slug = name.split(" (")[0].lower().replace(".", "").replace(" ", "-")
    p = cache / f"{slug}.json"
    if not p.exists():
        try:
            p.write_bytes(urllib.request.urlopen(URL.format(slug), timeout=30).read())
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return None
    return json.loads(p.read_text())["features"][0]


def main(cache: pathlib.Path):
    cache.mkdir(parents=True, exist_ok=True)
    report = json.loads((GEO / "admin_units_report.json").read_text())
    nb = json.loads((GEO / "neighborhoods.geojson").read_text())
    districts = {f["properties"]["n"]: (f["properties"]["d"], shape(f["geometry"]).buffer(0))
                 for f in json.loads((GEO / "districts.geojson").read_text())["features"]}
    taken = unary_union([shape(f["geometry"]).buffer(0) for f in nb["features"]])
    names = {f["properties"]["n"] for f in nb["features"]}
    left = []
    for u in SAME_AS_TOWN + report["units_without_polygon"]:
        f = None if u["name"] in names else fetch(u["name"], cache)
        g = shape(f["geometry"]).buffer(0) if f else None
        if g is not None:            # the parent name can be a village, so the town comes from the geometry
            code, town = max(districts.values(), key=lambda d: d[1].intersection(g).area)
            g = g.intersection(town).difference(taken)
        if g is None or g.area * KM2 < 0.05:
            left.append(u)
            continue
        g = unary_union([p for p in getattr(g, "geoms", [g]) if p.area * KM2 > 0.01]).simplify(0.00005)
        taken = taken.union(g)
        nb["features"].append({"type": "Feature", "geometry": mapping(g), "properties": {
            "d": code, "n": u["name"], "k": u["class"], "a": round(g.area * KM2, 3), "src": "US Census TIGER (CDP)"}})
    nb["features"].sort(key=lambda f: (f["properties"]["d"], f["properties"]["n"]))
    for i, f in enumerate(nb["features"], 1):
        f["properties"]["i"] = i
    report["units"], report["units_without_polygon"] = len(nb["features"]), left
    (GEO / "neighborhoods.geojson").write_text(json.dumps(nb, ensure_ascii=False))
    (GEO / "admin_units_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    county = unary_union([g for _, g in districts.values()])
    print(len(nb["features"]), "units;", len(left), "still without a boundary;", f"{100 * taken.area / county.area:.0f}% of the area")


main(pathlib.Path(sys.argv[1]))
