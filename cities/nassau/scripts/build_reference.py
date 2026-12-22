"""Rebuild nassau_feeds/data from the MTA LIRR timetable and the Overture county boundary.

    pip install -e ".[geo]"
    python scripts/build_reference.py 2026-12-16.0
"""
import csv
import io
import json
import sys
import zipfile
from pathlib import Path

import httpx
import pyarrow.fs as pf
import pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import Point, mapping

sys.path.insert(0, str(Path(__file__).parents[1]))
from nassau_feeds import sources  # noqa: E402

OUT = Path(__file__).parents[1] / "nassau_feeds" / "data"
INSIDE = (-73.59, 40.73)     # a point in the middle of the county


def county(release: str):
    s3 = pf.S3FileSystem(anonymous=True, region="us-west-2")
    base = f"overturemaps-us-west-2/release/{release}/theme=divisions/type=division_area"
    x, y = INSIDE
    for info in s3.get_file_info(pf.FileSelector(base)):
        f = pq.ParquetFile(info.path, filesystem=s3)
        cols = [f.metadata.schema.column(i).path for i in range(f.metadata.num_columns)]
        ix = {k: cols.index(f"bbox.{k}") for k in ("xmin", "xmax", "ymin", "ymax")}
        for g in range(f.num_row_groups):
            st = {k: f.metadata.row_group(g).column(i).statistics for k, i in ix.items()}
            if not (st["xmin"].min <= x <= st["xmax"].max and st["ymin"].min <= y <= st["ymax"].max):
                continue
            for n, r in enumerate(f.read_row_group(g, columns=["subtype", "class", "names", "region"]).to_pylist()):
                if (r["region"], r["subtype"], r["class"], r["names"]["primary"]) == \
                        ("US-NY", "county", "land", "Nassau County"):
                    return wkb.loads(f.read_row_group(g, columns=["geometry"]).column(0)[n].as_py())
    raise SystemExit("Nassau County not found in this Overture release")


def main(release: str) -> None:
    area = county(release)
    OUT.mkdir(parents=True, exist_ok=True)
    geo = {"type": "Feature", "bbox": [round(v, 4) for v in area.bounds],
           "properties": {"name": "Nassau County", "source": f"Overture Maps {release} / OpenStreetMap, ODbL"},
           "geometry": mapping(area.simplify(0.0001))}
    (OUT / "county.geojson").write_text(json.dumps(geo, separators=(",", ":")) + "\n", encoding="utf-8")

    r = httpx.get(sources.LIRR_STATIC, timeout=60)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))

    def rows(name):
        return list(csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig")))
    ref = {"feed_version": rows("feed_info.txt")[0]["feed_version"],
           "routes": {x["route_id"]: {"name": x["route_long_name"], "color": "#" + x["route_color"],
                                      "text_color": "#" + x["route_text_color"]} for x in rows("routes.txt")},
           "stations": {s["stop_id"]: {
               "name": s["stop_name"], "code": s["stop_code"], "lat": round(float(s["stop_lat"]), 5),
               "lon": round(float(s["stop_lon"]), 5), "accessible": s["wheelchair_boarding"] == "1",
               # ~100 m buffer: some platforms sit on the county line
               "in_county": area.buffer(0.001).contains(Point(float(s["stop_lon"]), float(s["stop_lat"])))}
               for s in sorted(rows("stops.txt"), key=lambda s: s["stop_name"])}}
    (OUT / "lirr.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(sum(s["in_county"] for s in ref["stations"].values()), "LIRR stations in the county")


if __name__ == "__main__":
    main(sys.argv[1])
