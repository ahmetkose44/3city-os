"""Puts the official school names into the pack's poi.geojson.

Usage: build_schools.py <EDGE_GEOCODE_PUBLICSCH_2425.TXT> <EDGE_GEOCODE_PRIVATESCH_2324.dbf>
Source: National Center for Education Statistics, EDGE school geocodes (public domain):
https://nces.ed.gov/programs/edge/Geographic/SchoolLocations

Every NCES school in the county becomes a point with "o": 1 (official). An Overture point that is the same school
(close by, and sharing a distinctive word of the name) is dropped; the other Overture points (nurseries, colleges) stay.
"""
import json
import math
import re
import struct
import sys
from pathlib import Path

GEO = Path(__file__).resolve().parents[2] / "data/cities/nassau-ny/geo"
COUNTY = "36059"
SAME_M = 350
WORDS = {"SCH": "School", "SCHL": "School", "ELEM": "Elementary", "HS": "High School", "MS": "Middle School", "ACAD": "Academy",
         "CTR": "Center", "CNTR": "Center", "ST": "St.", "INC": "", "JR": "Jr.", "SR": "Sr.", "MT": "Mt."}
NOT_SCHOOL = re.compile(r"\b(MD|LLC|PTA|PTSA|Carvajal|School Dist(rict)?|Public School Dist)\b")      # doctors, firms, offices tagged as schools
KEEP = {"MHS", "BOCES", "NY", "USA", "II", "III", "LI", "HANC", "HAFTR", "HALB", "SKA", "PS", "YWCA", "YMCA", "CP", "TLC", "JCC", "UCP"}
SMALL = {"of", "the", "and", "at", "for", "in"}
COMMON = set("school schools elementary middle high junior senior academy center ctr the of and at for nursery preschool early childhood "
             "learning day kindergarten st saint new long island nassau county north south east west intermediate primary".split())


def nice(name: str) -> str:
    """Private school names come in capitals with abbreviations. Names already in mixed case are left alone."""
    name = " ".join(name.split())
    if name != name.upper():
        return name
    out = []
    for i, w in enumerate(name.split(" ")):
        bare = w.strip(".,")
        if bare in WORDS:
            w = WORDS[bare]
        elif bare not in KEEP:
            w = w.lower() if i and w.lower() in SMALL else re.sub(r"[A-Z]+('S\b)?", lambda m: m[0].capitalize(), w)
        out.append(w)
    return " ".join(x for x in out if x).strip(" ,")


def public(path):
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        c = line.split("|")
        if c[9] == COUNTY:
            yield nice(c[2]), float(c[13]), float(c[12])


def private(path):
    b = Path(path).read_bytes()
    n, head, size = struct.unpack("<IHH", b[4:12])
    fields, at = {}, 1
    for i in range((head - 33) // 32):
        d = b[32 + i * 32:64 + i * 32]
        fields[d[:11].split(b"\0")[0].decode()] = (at, at + d[16])
        at += d[16]
    for r in range(n):
        rec = b[head + r * size:head + (r + 1) * size]
        v = {k: rec[x:y].decode("utf-8", "replace").strip() for k, (x, y) in fields.items()}
        if v["CNTY"] in (COUNTY, COUNTY[2:]) and v["STFIP"] == COUNTY[:2]:
            yield nice(v["NAME"]), float(v["LON"]), float(v["LAT"])


def tokens(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", name.lower().replace("'", "")) if len(w) > 1 or w.isdigit()} - COMMON


def metres(a, b) -> float:
    return math.hypot((a[0] - b[0]) * 84500, (a[1] - b[1]) * 111000)


def main(pub, priv):
    path = GEO / "poi.geojson"
    data = json.loads(path.read_text())
    official = {(n, round(x, 6), round(y, 6)) for n, x, y in [*public(pub), *private(priv)]}
    near = [((x, y), tokens(n)) for n, x, y in official]
    keep, dropped = [], []
    for f in data["features"]:
        p = f["properties"]
        if p.get("o"):
            continue           # from an earlier run
        if p["c"] == "okul" and (NOT_SCHOOL.search(p["n"]) or any(metres(f["geometry"]["coordinates"], at) < SAME_M and tokens(p["n"]) & t for at, t in near)):
            dropped.append(p["n"])
            continue
        keep.append(f)
    data["features"] = keep + [{"type": "Feature", "properties": {"c": "okul", "n": n, "o": 1}, "geometry": {"type": "Point", "coordinates": [x, y]}}
                               for n, x, y in sorted(official)]
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(len(official), "official schools,", len(dropped), "duplicates removed,", sum(f["properties"]["c"] == "okul" for f in keep), "other places kept")


main(*sys.argv[1:3])
