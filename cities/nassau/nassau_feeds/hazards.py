"""Weather alerts (NWS), tides (NOAA), water levels (USGS) and disaster declarations (FEMA)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import httpx

from . import sources
from .fetch import get
from .transit import DATA

SEVERITY = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3}


@lru_cache
def boundary() -> dict:
    return json.loads((DATA / "county.geojson").read_text(encoding="utf-8"))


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


# --- National Weather Service
def parse_nws(j: dict) -> list[dict]:
    out = []
    for f in j["features"]:
        p = f["properties"]
        if p.get("status") != "Actual" or p.get("messageType") == "Cancel":     # tests and drills are not alerts
            continue
        out.append({"id": p["id"], "event": p["event"], "severity": p.get("severity"), "urgency": p.get("urgency"),
                    "headline": p.get("headline"), "description": p.get("description"),
                    "instruction": p.get("instruction"), "area": p.get("areaDesc"),
                    "starts": p.get("onset") or p.get("effective"), "ends": p.get("ends") or p.get("expires"),
                    "geometry": f.get("geometry")})
    return sorted(out, key=lambda a: SEVERITY.get(a["severity"], 4))


def load_nws(c: httpx.Client) -> list[dict]:
    return parse_nws(get(c, sources.NWS_ALERTS, zone=",".join(sources.NWS_ZONES)).json())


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
    return {"station": sources.TIDE_STATION, "at": last["t"].replace(" ", "T") + ":00+00:00",
            "level_ft": round(level, 2), "predicted_ft": expected, "datum": "MLLW",
            "above_predicted_ft": None if expected is None else round(level - expected, 2)}


def load_tides(c: httpx.Client) -> dict:
    now = datetime.now(timezone.utc)
    common = {"station": sources.TIDE_STATION["id"], "datum": "MLLW", "units": "english", "time_zone": "gmt",
              "format": "json", "application": "3city_os",
              "begin_date": (now - timedelta(hours=2)).strftime("%Y%m%d %H:%M"), "end_date": now.strftime("%Y%m%d %H:%M")}
    return parse_tides(get(c, sources.NOAA_TIDES, product="water_level", **common).json(),
                       get(c, sources.NOAA_TIDES, product="predictions", interval="6", **common).json())


# --- USGS water levels
def parse_usgs(j: dict, now: datetime, max_age_h: float = 6) -> list[dict]:
    """Readings inside the county. "Latest" can be years old for a retired gauge, so old ones are dropped."""
    out = []
    for f in j["features"]:
        p, g = f["properties"], f.get("geometry")
        name = sources.USGS_PARAMETERS.get(p["parameter_code"])
        if not name or not g or p.get("value") in (None, ""):
            continue
        lon, lat = g["coordinates"][:2]
        at = datetime.fromisoformat(p["time"].replace("Z", "+00:00"))
        if now - at > timedelta(hours=max_age_h) or not in_county(lon, lat):
            continue
        out.append({"site": p["monitoring_location_id"], "measure": name, "value": float(p["value"]),
                    "unit": p.get("unit_of_measure"), "at": at.isoformat(), "lon": lon, "lat": lat,
                    "provisional": p.get("approval_status") != "Approved"})
    return sorted(out, key=lambda r: (r["site"], r["measure"]))


def load_usgs(c: httpx.Client) -> list[dict]:
    rows = []
    for code in sources.USGS_PARAMETERS:
        j = get(c, sources.USGS_LATEST, bbox=",".join(map(str, boundary()["bbox"])), parameter_code=code,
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
    return parse_fema(get(c, sources.FEMA_DECLARATIONS, **{
        "$filter": f"fipsStateCode eq '{sources.STATE_FIPS}' and fipsCountyCode eq '{sources.COUNTY_FIPS}'",
        "$orderby": "declarationDate desc", "$top": 1000}).json())
