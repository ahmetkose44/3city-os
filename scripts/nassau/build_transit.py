"""Builds data/cities/nassau-ny/geo/transit.json (LIRR branches and NICE bus routes) from the published timetables.

  python scripts/nassau/build_transit.py /tmp/lirr.zip /tmp/nice.zip

LIRR: https://rrgtfsfeeds.s3.amazonaws.com/gtfslirr.zip   NICE: MobilityData catalog, mdb-521.
Each line is the longest trip shape of the route, cut to the county and its Queens approach.
Same format as data/geo/transit.json: s = [km along the line, lon, lat, stop name, 1 = named stop].
"""
import csv
import io
import json
import math
import pathlib
import sys
import zipfile

from shapely.geometry import LineString, Point, box

OUT = pathlib.Path(__file__).resolve().parents[2] / "data/cities/nassau-ny/geo/transit.json"
AREA = box(-73.84, 40.50, -73.40, 40.95)
KX, KY = math.cos(math.radians(40.73)) * 111.32, 110.57
# Route, simulated buses on it: the busiest local routes, so the map stays readable
NICE = {"n6": 6, "n4": 5, "n20H": 4, "n22": 4, "n24": 4, "n40": 4, "n41": 3, "n15": 4, "n31": 3, "n33": 2, "n35": 3, "n49": 3, "n54": 3,
        "n1": 2, "n16": 3, "n21": 2, "n23": 2, "n25": 3, "n48": 3, "n70": 2, "n78": 2, "n80": 2}
LIRR = {"1": "BAB", "2": "HEM", "3": "OYS", "4": "RON", "5": "MTK", "6": "LBH", "7": "FAR", "8": "WHM", "9": "PWB", "10": "PJF"}


def km(coords):
    return sum(math.hypot((a[0] - b[0]) * KX, (a[1] - b[1]) * KY) for a, b in zip(coords, coords[1:]))


def clip(coords):
    """Longest run of points inside the area. (A geometric cut would also split the line where it crosses itself.)"""
    runs, run = [], []
    for c in coords:
        if AREA.contains(Point(c)):
            run.append(c)
        elif run:
            runs.append(run)
            run = []
    runs.append(run)
    return max(runs, key=lambda r: km(r) if len(r) > 1 else 0)


def feed(path, wanted):
    """Per route: the trip with the most stops, on the shape that passes them. NICE's shape_id often names another
    route's shape (May 2026 file), so the shape is chosen by distance to the stops, not by its id."""
    z = zipfile.ZipFile(path)
    rows = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8-sig"))  # noqa: E731
    routes = {r["route_id"]: r for r in rows("routes.txt") if r["route_id"] in wanted}
    route_of = {t["trip_id"]: t["route_id"] for t in rows("trips.txt") if t["route_id"] in routes}
    calls = {}
    for s in rows("stop_times.txt"):
        if s["trip_id"] in route_of:
            calls.setdefault(s["trip_id"], []).append((int(s["stop_sequence"]), s["stop_id"]))
    stops = {s["stop_id"]: (float(s["stop_lon"]), float(s["stop_lat"]), s["stop_name"]) for s in rows("stops.txt")}
    best = {}
    for t, c in calls.items():
        here = [stops[i] for _, i in sorted(c) if AREA.contains(Point(stops[i][:2]))]
        if len(here) > len(best.get(route_of[t], [])):
            best[route_of[t]] = here
    pts = {}
    for p in rows("shapes.txt"):
        pts.setdefault(p["shape_id"], []).append((int(p["shape_pt_sequence"]), float(p["shape_pt_lon"]), float(p["shape_pt_lat"])))
    shapes = [LineString(c) for v in pts.values() if len(c := clip([(x, y) for _, x, y in sorted(v)])) > 1]
    for rid, called in best.items():
        ends = [Point(called[0][:2]), Point(called[-1][:2])]
        def misfit(g):
            far = max(g.distance(Point(p[:2])) for p in called)
            return far, sum(e.distance(Point(q)) for e, q in zip(ends, (g.coords[0], g.coords[-1])))  # noqa: B023
        line = min(shapes, key=lambda g: (round(misfit(g)[0], 3), misfit(g)[1]))
        if misfit(line)[0] > 0.004:
            print(routes[rid]["route_short_name"] or rid, "no matching shape: drawn from stop to stop")
            line = LineString([p[:2] for p in called])
        c = [(round(x, 5), round(y, 5)) for x, y in line.simplify(0.00004).coords]
        line, length = LineString(c), km(c)
        out = sorted([round(line.project(Point(x, y)) / line.length * length, 3), round(x, 5), round(y, 5), n, 1] for x, y, n in called)
        yield routes[rid], c, round(length, 2), out


def main(lirr, nice):
    lines = []
    for r, c, length, stops in feed(lirr, LIRR):
        lines.append({"id": LIRR[r["route_id"]], "n": f"LIRR {r['route_long_name']}", "t": "tram", "col": "#" + r["route_color"], "km": length,
                      "veh": 0, "real": True, "c": c, "s": stops})
    for r, c, length, stops in feed(nice, NICE):
        lines.append({"id": r["route_short_name"], "n": f"{r['route_short_name']} {r['route_long_name']}", "t": "bus", "col": "#" + r["route_color"],
                      "km": length, "veh": NICE[r["route_id"]], "real": True, "c": c, "s": stops})
    OUT.write_text(json.dumps(lines, ensure_ascii=False, separators=(",", ":")))
    print(len(lines), "lines", OUT.stat().st_size // 1024, "KB")
    for ln in lines:
        print(ln["id"], ln["n"], ln["km"], "km", len(ln["s"]), "stops", len(ln["c"]))


main(*sys.argv[1:3])
