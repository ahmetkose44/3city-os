"""Adres ve sokak dosyasını üretir: data/cities/nassau-ny/geo/addresses.json.gz

    python build_addresses.py addr.parquet

Girdi: Overture Maps `addresses` teması (ABD için kaynak National Address Database, US DOT, kamu malı). Yalnız kapı
numarası, sokak, posta kenti ve posta kodu alınır; kişi bilgisi yoktur. Biçim:
{"o": [boylam, enlem], "s": 1e5, "streets": [[ad, kent, posta kodu, [no, x, y, no, dx, dy, ...]], ...]}
"""
import collections
import gzip
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq
import shapely

GEO = Path(__file__).parents[2] / "data/cities/nassau-ny/geo"
O, S = (-73.8, 40.5), 1e5


def main(src):
    t = pq.read_table(src, columns=["number", "street", "postcode", "postal_city", "geometry"])
    pts = shapely.from_wkb(t["geometry"].to_numpy(zero_copy_only=False))
    area = shapely.union_all([shapely.geometry.shape(f["geometry"])
                              for f in json.loads((GEO / "districts.geojson").read_text())["features"]])
    shapely.prepare(area)
    streets = collections.defaultdict(dict)
    zips = collections.defaultdict(collections.Counter)
    for r, inside, (x, y) in zip(t.drop(["geometry"]).to_pylist(), shapely.contains(area, pts),
                                 shapely.get_coordinates(pts).tolist(), strict=True):
        if not inside or not r["street"] or not r["number"] or not r["postal_city"]:
            continue
        k = (" ".join(r["street"].split()), r["postal_city"])
        streets[k].setdefault(" ".join(r["number"].split()), (round((x - O[0]) * S), round((y - O[1]) * S)))
        zips[k][r["postcode"] or ""] += 1
    out = []
    for k in sorted(streets):
        flat, px, py = [], 0, 0
        for no, (x, y) in sorted(streets[k].items(), key=lambda i: (len(i[0]), i[0])):
            flat += [int(no) if no.isdigit() and str(int(no)) == no else no, x - px, y - py]
            px, py = x, y
        out.append([*k, zips[k].most_common(1)[0][0], flat])
    raw = json.dumps({"o": O, "s": S, "streets": out}, separators=(",", ":")).encode()
    (GEO / "addresses.json.gz").write_bytes(gzip.compress(raw, 9, mtime=0))
    print(len(out), "sokak,", sum(len(s[3]) // 3 for s in out), "adres,", (GEO / "addresses.json.gz").stat().st_size // 1024, "KB")


main(sys.argv[1])
