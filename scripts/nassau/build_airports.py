"""Builds airports.geojson of the Nassau pack from the FAA's 28-day airport data (NASR, APT_CSV).

Usage: build_airports.py <folder with APT_BASE.csv and APT_RWY_END.csv>
Source: https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/ (public domain)
Kept: open, public-use airports and seaplane bases in the pack's air_traffic area. Of the
private heliports only the police and hospital ones in Nassau County are kept.
"""
import csv
import json
import sys
from pathlib import Path

AREA = (-74.0, 40.45, -73.05, 41.0)     # city.toml [areas] air_traffic
FAA_STATUS = {"JFK", "LGA", "ISP"}            # airports with FAA delay programs
HELIPORTS = {"8NY9": "Nassau County Police Heliport", "0NK4": "Nassau University Medical Center Heliport",
             "7NY3": "North Shore University Hospital Heliport", "6NK3": "North Shore University Hospital Heliport 2",
             "NK37": "NYU Langone Hospital Long Island Heliport"}
KIND = {"A": "airport", "C": "seaplane"}
NAMES = {"6N6": "Evers Seaplane Base", "6N7": "New York Skyports Seaplane Base", "ISP": "Long Island MacArthur Airport", "JFK": "John F. Kennedy International Airport", "LGA": "LaGuardia Airport", "FRG": "Republic Airport"}
OUT = Path(__file__).resolve().parents[2] / "data/cities/nassau-ny/geo/airports.geojson"


def rows(folder, name):
    with open(Path(folder) / name, encoding="utf-8-sig", errors="replace", newline="") as f:
        yield from csv.DictReader(f)


def main(folder):
    sites, features = {}, []
    for r in rows(folder, "APT_BASE.csv"):
        code = r["ARPT_ID"]
        public = r["SITE_TYPE_CODE"] in KIND and r["FACILITY_USE_CODE"] == "PU"
        if r["ARPT_STATUS"] != "O" or not (public or code in HELIPORTS):
            continue
        lon, lat = float(r["LONG_DECIMAL"]), float(r["LAT_DECIMAL"])
        if not (AREA[0] <= lon <= AREA[2] and AREA[1] <= lat <= AREA[3]):
            continue
        sites[r["SITE_NO"]] = code
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]}, "properties": {
            "code": code, "icao": r["ICAO_ID"] or None, "name": {**NAMES, **HELIPORTS}.get(code, r["ARPT_NAME"].title()), "city": r["CITY"].title(),
            "county": r["COUNTY_NAME"].title(), "kind": KIND.get(r["SITE_TYPE_CODE"], "heliport"), "faa_status": code in FAA_STATUS,
            "faa_effective": r["EFF_DATE"]}})
    ends = {}
    for r in rows(folder, "APT_RWY_END.csv"):
        if r["SITE_NO"] in sites and r["LAT_DECIMAL"] and r["LONG_DECIMAL"]:
            ends.setdefault((sites[r["SITE_NO"]], r["RWY_ID"]), []).append([round(float(r["LONG_DECIMAL"]), 6), round(float(r["LAT_DECIMAL"]), 6)])
    for (code, rwy), pts in sorted(ends.items()):
        if len(pts) == 2:
            features.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": pts}, "properties": {"code": code, "runway": rwy}})
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")) + "\n")
    for f in features:
        print(f["properties"], f["geometry"]["coordinates"])


main(sys.argv[1])
