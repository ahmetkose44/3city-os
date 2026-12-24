"""Airports of a U.S. city pack: live aircraft (adsb.lol) and FAA delay status (NAS Status). No keys needed.

The airport list is a file of the pack (airports.geojson), built from FAA data by scripts/nassau/build_airports.py.
Nothing here is simulated: when a source fails, the last good data is returned as "stale", then "unavailable".
"""
from __future__ import annotations

import math
import os
import xml.etree.ElementTree as ET

import httpx

from .. import city
from .feed import Feed, get
from .us_hazards import reference

ADSB_POINT = os.environ.get("ADSB_POINT_URL", "https://api.adsb.lol/v2/point")
FAA_STATUS = os.environ.get("FAA_STATUS_URL", "https://nasstatus.faa.gov/api/airport-status-information")
ENABLED = city.SOURCES.get("aircraft") == "adsb.lol"
AREA = city.area("air_traffic", 0.5)          # west, south, east, north
NM_KM = 1.852
NEAR_NM, LOW_FT, RATE_FPM, OFF_COURSE_DEG = 12, 5000, 250, 60   # what counts as arriving at or leaving an airport


def airports() -> list[dict]:
    """Airports only (the file also holds their runways)."""
    return [{**f["properties"], "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]}
            for f in reference("airports.geojson")["features"] if f["geometry"]["type"] == "Point"]


def distance_nm(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 6880.13 * math.asin(math.sqrt(a))


def bearing(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p = math.pi / 180
    y = math.sin((lon2 - lon1) * p) * math.cos(lat2 * p)
    x = math.cos(lat1 * p) * math.sin(lat2 * p) - math.sin(lat1 * p) * math.cos(lat2 * p) * math.cos((lon2 - lon1) * p)
    return math.degrees(math.atan2(y, x)) % 360


def phase(a: dict, fields: list[dict]) -> tuple[str | None, dict | None, float]:
    """An estimate from position, height, climb rate and course. It is not a flight schedule."""
    near = sorted(((distance_nm(a["lon"], a["lat"], f["lon"], f["lat"]), i) for i, f in enumerate(fields)))
    if a["on_ground"]:
        return ("ground", fields[near[0][1]], near[0][0]) if near and near[0][0] < 2.5 else (None, None, 0)
    if a["alt_ft"] is None or a["alt_ft"] > LOW_FT or a["heading"] is None:
        return None, None, 0
    for d, i in near:
        if d > NEAR_NM:
            break
        to = bearing(a["lon"], a["lat"], fields[i]["lon"], fields[i]["lat"])
        off = abs((a["heading"] - to + 180) % 360 - 180)
        if a["rate_fpm"] <= -RATE_FPM and (off < OFF_COURSE_DEG or d < 1):
            return "arriving", fields[i], d
        if a["rate_fpm"] >= RATE_FPM and (off > 180 - OFF_COURSE_DEG or d < 1):
            return "departing", fields[i], d
    return None, None, 0


def parse_aircraft(js: dict) -> list[dict]:
    """ADSBexchange v2 format: alt_baro in feet or "ground", gs in knots, baro_rate in feet per minute."""
    w, s, e, n = AREA
    out = []
    for a in js["ac"]:
        lat, lon = a.get("lat"), a.get("lon")
        if lat is None or lon is None or not (w <= lon <= e and s <= lat <= n) or a.get("seen_pos", 0) > 60:
            continue
        ground = a.get("alt_baro") == "ground"
        alt = None if ground or a.get("alt_baro") is None else float(a["alt_baro"])
        rate = float(a.get("baro_rate") or a.get("geom_rate") or 0)
        head = a.get("track", a.get("true_heading"))
        out.append({"id": a["hex"], "callsign": (a.get("flight") or "").strip() or a.get("r") or a["hex"].upper(),
                    "registration": a.get("r"), "model": a.get("t"), "lon": lon, "lat": lat, "on_ground": ground,
                    "alt_ft": alt, "alt_m": 0 if ground else None if alt is None else round(alt * 0.3048),
                    "speed_kmh": round(float(a.get("gs") or 0) * NM_KM), "heading": None if head is None else round(head),
                    "rate_fpm": rate, "vrate_ms": round(rate * 0.00508, 1), "squawk": a.get("squawk")})
    return out


def load_aircraft(client: httpx.Client) -> list[dict]:
    w, s, e, n = AREA
    lon, lat = (w + e) / 2, (s + n) / 2
    radius = math.ceil(distance_nm(lon, lat, e, n))
    items = parse_aircraft(get(client, f"{ADSB_POINT}/{lat:.4f}/{lon:.4f}/{radius}").json())
    fields = [f for f in airports() if f["kind"] == "airport"]
    for a in items:
        a["phase"], f, d = phase(a, fields)
        a["airport"] = f["code"] if f else None
        a["distance_km"] = round(d * NM_KM, 1) if f else None
        a["approach"] = f"{f['code']} iniş yaklaşmasında · {d * NM_KM:.0f} km" if a["phase"] == "arriving" else None
    return items


def _text(e: ET.Element, tag: str) -> str | None:
    v = e.findtext(tag)
    return v.strip() if v and v.strip() else None


def parse_faa(xml: str) -> dict:
    """Current ground stops, delay programs, delays and closures by airport code. No entry means FAA reports nothing."""
    root = ET.fromstring(xml)
    if root.tag != "AIRPORT_STATUS_INFORMATION":
        raise ValueError("unexpected FAA format")
    out: dict[str, list[dict]] = {}
    for p in (e for e in root.iter() if e.find("ARPT") is not None):
        code, base = _text(p, "ARPT"), {"reason": _text(p, "Reason")}
        if p.tag == "Program":
            ev = {"type": "ground_stop", "until": _text(p, "End_Time")}
        elif p.tag == "Ground_Delay":
            ev = {"type": "ground_delay", "average": _text(p, "Avg"), "max": _text(p, "Max")}
        elif p.tag == "Airport":
            ev = {"type": "closure", "start": _text(p, "Start"), "until": _text(p, "Reopen")}
        elif p.tag == "Delay":
            for d in p.findall("Arrival_Departure"):
                out.setdefault(code, []).append({**base, "type": (d.get("Type") or "").lower() + "_delay",
                                                 "min": _text(d, "Min"), "max": _text(d, "Max"), "trend": _text(d, "Trend")})
            continue
        else:
            ev = {"type": "other", "name": p.tag.replace("_", " ")}
        out.setdefault(code, []).append({**base, **ev})
    return {"updated": _text(root, "Update_Time"), "airports": out}


AIRCRAFT = Feed("aircraft", load_aircraft, 8, 120, "adsb.lol (ADS-B), Open Database License")
FAA = Feed("faa", lambda c: parse_faa(get(c, FAA_STATUS).text), 60, 1800, "FAA National Airspace System Status")


def board() -> dict:
    air, faa = AIRCRAFT.get(), FAA.get()
    planes, events = air.pop("data"), faa.pop("data")
    out = []
    for f in airports():
        mine = [a for a in planes or [] if a["airport"] == f["code"]]
        pick = {k: sorted((a for a in mine if a["phase"] == k), key=lambda a: a["distance_km"]) for k in ("arriving", "departing", "ground")}
        out.append({**f, "arriving": pick["arriving"], "departing": pick["departing"], "on_ground": len(pick["ground"]),
                    # FAA publishes delay programs for towered commercial airports; for the small ones nothing can be concluded
                    "faa": events["airports"].get(f["code"], []) if events and f["faa_status"] else None})
    return {"airports": out, "aircraft": {**air, "count": None if planes is None else len(planes)},
            "faa": {**faa, "updated": events and events["updated"]}}
