"""US open data for a county: tides (NOAA), water levels (USGS) and disaster declarations (FEMA). No keys needed.

Which station and county comes from the city pack ([hazards]); the boundary and gauge names come from GEO_DIR.
"""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import httpx

from .. import city, config
from .feed import get

NOAA_TIDES = os.environ.get("NOAA_TIDES_URL", "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter")
# waterservices.usgs.gov is being shut down in early 2027, so this uses its replacement.
USGS_LATEST = os.environ.get(
    "USGS_LATEST_URL", "https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous/items")
USGS_PARAMETERS = {"00065": "Gage height", "00060": "Streamflow", "62620": "Tidal elevation (NAVD88)"}
FEMA_DECLARATIONS = os.environ.get(
    "FEMA_DECLARATIONS_URL", "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries")
AREA = city.PACK.get("hazards", {})


@lru_cache
def reference(name: str) -> dict:
    """A static file of the city pack, built by scripts/nassau/build_reference.py."""
    with open(os.path.join(config.GEO_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def boundary() -> dict:
    return reference("county.geojson")


def _in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_county(lon: float, lat: float) -> bool:
    g = boundary()["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return any(_in_ring(lon, lat, p[0]) and not any(_in_ring(lon, lat, h) for h in p[1:]) for p in polys)


def near_county(lon: float, lat: float, metres: float = 300) -> bool:
    """Inside the county, or on a road that runs along its border."""
    if in_county(lon, lat):
        return True
    kx, ky = 111320 * math.cos(math.radians(lat)), 110540
    g = boundary()["geometry"]
    for ring in (r for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]) for r in p):
        pts = [((x - lon) * kx, (y - lat) * ky) for x, y in ring]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy))) if dx or dy else 0.0
            if math.hypot(ax + t * dx, ay + t * dy) <= metres:
                return True
    return False


# --- NOAA tides
def parse_tides(observed: dict, predicted: dict) -> dict:
    """Latest level, and how far it is above the astronomical prediction for the same minute (the surge)."""
    if "error" in observed:
        raise ValueError("NOAA returned an error")
    last = next((r for r in reversed(observed["data"]) if r.get("v")), None)
    if last is None:
        raise ValueError("no observation")
    level = float(last["v"])
    pred = {r["t"]: float(r["v"]) for r in predicted.get("predictions", []) if r.get("v")}
    expected = pred.get(last["t"])
    return {"station": AREA["tide_station"], "at": last["t"].replace(" ", "T") + ":00+00:00",
            "level_ft": round(level, 2), "predicted_ft": expected, "datum": "MLLW",
            "above_predicted_ft": None if expected is None else round(level - expected, 2)}


def load_tides(c: httpx.Client) -> dict:
    now = datetime.now(timezone.utc)
    common = {"station": AREA["tide_station"]["id"], "datum": "MLLW", "units": "english", "time_zone": "gmt",
              "format": "json", "application": "3city_os",
              "begin_date": (now - timedelta(hours=2)).strftime("%Y%m%d %H:%M"), "end_date": now.strftime("%Y%m%d %H:%M")}
    return parse_tides(get(c, NOAA_TIDES, product="water_level", **common).json(),
                       get(c, NOAA_TIDES, product="predictions", interval="6", **common).json())


# --- USGS water levels
def parse_usgs(j: dict, now: datetime, max_age_h: float = 6) -> list[dict]:
    """Readings inside the county. "Latest" can be years old for a retired gauge, so old ones are dropped."""
    names = reference("gauges.json")
    out = []
    for f in j["features"]:
        p, g = f["properties"], f.get("geometry")
        name = USGS_PARAMETERS.get(p["parameter_code"])
        if not name or not g or p.get("value") in (None, ""):
            continue
        lon, lat = g["coordinates"][:2]
        at = datetime.fromisoformat(p["time"].replace("Z", "+00:00"))
        if now - at > timedelta(hours=max_age_h) or not in_county(lon, lat):
            continue
        site = p["monitoring_location_id"]
        out.append({"site": site, "name": names.get(site, site), "measure": name, "value": float(p["value"]),
                    "unit": p.get("unit_of_measure"), "at": at.isoformat(), "lon": lon, "lat": lat,
                    "provisional": p.get("approval_status") != "Approved"})
    return sorted(out, key=lambda r: (r["site"], r["measure"]))


def load_usgs(c: httpx.Client) -> list[dict]:
    rows = []
    for code in USGS_PARAMETERS:
        j = get(c, USGS_LATEST, bbox=",".join(map(str, boundary()["bbox"])), parameter_code=code,
                limit=1000, f="json").json()
        rows += j["features"]
    return parse_usgs({"features": rows}, datetime.now(timezone.utc))


# --- FEMA
def parse_fema(j: dict) -> list[dict]:
    """One row per disaster; FEMA repeats a disaster for each designated area."""
    out = {}
    for r in j["DisasterDeclarationsSummaries"]:
        out.setdefault(r["disasterNumber"], {
            "number": r["disasterNumber"], "type": r["declarationType"], "incident": r["incidentType"],
            "title": r["declarationTitle"], "declared": r["declarationDate"][:10],
            "began": (r.get("incidentBeginDate") or "")[:10] or None, "ended": (r.get("incidentEndDate") or "")[:10] or None,
            "url": f"https://www.fema.gov/disaster/{r['disasterNumber']}"})
    return sorted(out.values(), key=lambda d: d["declared"], reverse=True)


def load_fema(c: httpx.Client) -> list[dict]:
    return parse_fema(get(c, FEMA_DECLARATIONS, **{
        "$filter": f"fipsStateCode eq '{AREA['state_fips']}' and fipsCountyCode eq '{AREA['county_fips']}'",
        "$orderby": "declarationDate desc", "$top": 1000}).json())
