"""Public portal of a US county: transit, weather and coast, emergency information.

Open data only and no sign-in. Every block carries its own status (live, stale, unavailable); nothing is simulated.
"""
import time

from fastapi import APIRouter, HTTPException

from .. import city, db
from ..integrations import airports as air
from ..integrations import ny511, nws, us_hazards
from ..integrations.feed import Feed
from ..transit import board

router = APIRouter(prefix="/api/v1/portal", tags=["portal"])
PORTAL = city.PACK.get("portal")


def _nws_forecast(_client):
    p = next(p for p in city.WEATHER_POINTS if p["id"] == PORTAL["forecast_point"])
    return nws.forecast(p["lat"], p["lon"])


_NWS = "National Weather Service"
FEEDS = {f.name: f for f in [
    Feed("alerts", lambda _c: nws.fetch(city.BBOX), 60, 900, _NWS),
    Feed("forecast", _nws_forecast, 1800, 6 * 3600, _NWS),
    Feed("tides", us_hazards.load_tides, 360, 7200, "NOAA Tides & Currents"),
    Feed("water", us_hazards.load_usgs, 900, 21600, "U.S. Geological Survey. Provisional data are subject to revision."),
    Feed("disasters", us_hazards.load_fema, 86400, 7 * 86400,
         "OpenFEMA. FEMA and the federal government cannot vouch for data or analyses derived from it."),
]}


def _enabled():
    if not PORTAL:
        raise HTTPException(404, "This city pack has no public portal")


@router.get("/reference")
def reference():
    """What does not change during the day: stations, branches, track, boundary."""
    _enabled()
    r = us_hazards.reference("rail.json")
    point = next(p for p in city.WEATHER_POINTS if p["id"] == PORTAL["forecast_point"])
    return {"name": city.CITY["name"], "timezone": city.CITY["timezone"], "bbox": us_hazards.boundary()["bbox"],
            "default_station": PORTAL["default_station"], "forecast_place": point["name"].split(" (")[0],
            "stations": [{"id": k, **v} for k, v in r["stations"].items() if v["in_county"]],
            "routes": r["routes"], "lines": us_hazards.reference("rail_lines.geojson"),
            "boundary": us_hazards.boundary(), "towns": us_hazards.reference("districts.geojson")}


@router.get("/transit")
def transit():
    _enabled()
    return {"rail": board.rail(), "alerts": board.service_alerts(), "subway": board.subway()}


@router.get("/departures/{station}")
def departures(station: str):
    _enabled()
    s = us_hazards.reference("rail.json")["stations"].get(station)
    if not s:
        raise HTTPException(404, "Unknown station")
    r = board.FEEDS[PORTAL["rail_feed"]].get()
    d = r.pop("data")
    return {**r, "station": s["name"], "departures": board.departures(d, station, time.time()) if d else []}


@router.get("/airports")
def airports():
    """Airports with aircraft arriving and leaving now (estimated from positions) and FAA delays."""
    _enabled()
    if not air.ENABLED:
        raise HTTPException(404, "This city pack has no airports")
    return {**air.board(), "map": us_hazards.reference("airports.geojson")}


@router.get("/road-events")
def road_events():
    """Crashes, closures and roadwork from 511NY and TomTom, each event once, with its source and time."""
    _enabled()
    if not ny511.ENABLED:
        raise HTTPException(404, "This city pack has no road events")
    with db.pool().connection() as c:
        return ny511.board(c)


@router.get("/conditions")
def conditions():
    _enabled()
    return {k: f.get() for k, f in FEEDS.items()}
