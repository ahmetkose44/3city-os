"""Rebuild the portal's static files in data/cities/nassau-ny/geo:

county.geojson    county boundary (Overture / OpenStreetMap)
rail.json         LIRR stations and branches, subway stop names (MTA timetables)
rail_lines.geojson LIRR track by branch (MTA timetable shapes)
gauges.json       readable names of the USGS gauges in the county

    pip install httpx pyarrow shapely
    python scripts/nassau/build_reference.py 2026-12-16.0
"""
import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import httpx
import pyarrow.fs as pf
import pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import LineString, Point, mapping
from shapely.ops import unary_union

OUT = Path(__file__).parents[2] / "data" / "cities" / "nassau-ny" / "geo"
LIRR = "https://rrgtfsfeeds.s3.amazonaws.com/gtfslirr.zip"
SUBWAY = "https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip"
USGS = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/monitoring-locations/items"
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


def timetable(url: str):
    r = httpx.get(url, timeout=60)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return lambda name: list(csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig")))


def lines(rows, routes: dict) -> dict:
    """One simplified geometry per branch."""
    pts: dict[str, list] = {}
    for p in rows("shapes.txt"):
        pts.setdefault(p["shape_id"], []).append((int(p["shape_pt_sequence"]), float(p["shape_pt_lon"]), float(p["shape_pt_lat"])))
    shapes: dict[str, set] = {}
    for t in rows("trips.txt"):
        shapes.setdefault(t["route_id"], set()).add(t["shape_id"])
    feats = []
    for rid, ids in shapes.items():
        # Same track, many trips: snap to ~10 m so the union removes repeats
        geo = unary_union([LineString([(round(x, 4), round(y, 4)) for _, x, y in sorted(pts[i])]).simplify(0.0002)
                           for i in ids if len(pts.get(i, [])) > 1])
        feats.append({"type": "Feature", "properties": {"id": rid, **routes[rid]}, "geometry": mapping(geo)})
    return {"type": "FeatureCollection", "features": feats}


def title(name: str) -> str:
    """USGS writes MANHASSET BAY AT PORT WASHINGTON NORTH NY."""
    s = re.sub(r"[ ,]+N\.?Y\.?$", "", name.strip(), flags=re.I).title()
    s = re.sub(r"\bNwr\b", "near", s)
    return re.sub(r"\b(At|Of|Near|Nr|On|And|The|In)\b", lambda m: m[0].lower(), s)


def dump(name: str, data) -> None:
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main(release: str) -> None:
    area = county(release)
    geo = {"type": "Feature", "bbox": [round(v, 4) for v in area.bounds],
           "properties": {"name": "Nassau County", "source": f"Overture Maps {release} / OpenStreetMap, ODbL"},
           "geometry": mapping(area.simplify(0.0001))}
    dump("county.geojson", geo)

    rows = timetable(LIRR)
    ref = {"feed_version": rows("feed_info.txt")[0]["feed_version"],
           "routes": {x["route_id"]: {"name": x["route_long_name"], "color": "#" + x["route_color"],
                                      "text_color": "#" + x["route_text_color"]} for x in rows("routes.txt")},
           "stations": {s["stop_id"]: {
               "name": s["stop_name"], "code": s["stop_code"], "lat": round(float(s["stop_lat"]), 5),
               "lon": round(float(s["stop_lon"]), 5), "accessible": s["wheelchair_boarding"] == "1",
               # ~100 m buffer: some platforms sit on the county line
               "in_county": area.buffer(0.001).contains(Point(float(s["stop_lon"]), float(s["stop_lat"])))}
               for s in sorted(rows("stops.txt"), key=lambda s: s["stop_name"])}}
    sub = timetable(SUBWAY)
    ref["subway_stops"] = {x["stop_id"]: x["stop_name"] for x in sub("stops.txt") if x["location_type"] == "1"}
    ref["subway_routes"] = {x["route_id"]: {"name": x["route_short_name"], "color": "#" + (x["route_color"] or "808183"),
                                            "text_color": "#" + (x["route_text_color"] or "FFFFFF")} for x in sub("routes.txt")}
    dump("rail.json", ref)
    dump("rail_lines.geojson", lines(rows, ref["routes"]))
    r = httpx.get(USGS, timeout=60, params={"f": "json", "state_code": "36", "county_code": "059", "limit": 10000,
                                            "skipGeometry": "true", "properties": "monitoring_location_name,site_type_code"})
    r.raise_for_status()
    dump("gauges.json", {f["id"]: title(f["properties"]["monitoring_location_name"]) for f in r.json()["features"]
                         if not f["properties"]["site_type_code"].startswith("GW")})      # wells are not surface water
    print(sum(s["in_county"] for s in ref["stations"].values()), "LIRR stations in the county")


if __name__ == "__main__":
    main(sys.argv[1])
