"""Station departure boards, train positions and service alerts for the public portal.

Reads the pack's GTFS-Realtime feeds on request, through a short cache, with the shared decoder (gtfs_rt).
It needs no database, so the portal works without the transit worker.
"""
from __future__ import annotations

import time

from .. import city
from ..integrations.feed import Feed, get
from ..integrations.us_hazards import reference
from . import gtfs_rt

PORTAL = city.PACK.get("portal", {})
MTA = "Data from the MTA, stored and redistributed by this server. Not licensed or endorsed by the MTA."
POSITION_MAX_AGE_S = 600       # finished trains stay in the LIRR feed with their last position
LATE_S = 300


def _load(url: str):
    def load(c):
        d = gtfs_rt.parse(get(c, url).content, "en")
        if not d["version"]:
            raise ValueError("not a GTFS-realtime message")
        return d
    return load


FEEDS = {f["id"]: Feed(f["id"], _load(f["url"]), 60 if f["kind"] == "alerts" else 30, 3600 if f["kind"] == "alerts" else 600, MTA)
         for f in city.SOURCES.get("transit_gtfs_rt", [])}


def rail(now: float | None = None) -> dict:
    """Trains now running: how many, how many are late, and where they are."""
    now = now or time.time()
    r = FEEDS[PORTAL["rail_feed"]].get()
    d = r.pop("data")
    return {**r, **(summarize(d, now) if d else {"running": None, "late": None, "trains": []})}


def summarize(d: dict, now: float) -> dict:
    routes = reference("rail.json")["routes"]
    by_id = {t["trip_id"]: t for t in d["trips"]}
    running = late = 0
    for t in d["trips"]:
        at = [s["dep"] or s["arr"] for s in t["stop_times"] if s["dep"] or s["arr"]]
        if t.get("cancelled") or not at or not at[0] <= now <= at[-1]:
            continue
        running += 1
        late += (_delay(t, now) or 0) >= LATE_S
    trains = []
    for v in d["vehicles"]:
        if v["lat"] is None or (v["timestamp"] and now - v["timestamp"] > POSITION_MAX_AGE_S):
            continue
        t = by_id.get(v.get("trip_id"))
        branch = routes.get(v.get("route_id") or (t or {}).get("route_id"), {})     # LIRR leaves the route empty here
        delay = _delay(t, now) if t else None
        trains.append({"id": v["id"], "lat": round(v["lat"], 5), "lon": round(v["lon"], 5), "branch": branch.get("name"),
                       "color": branch.get("color"), "destination": _last_stop(t) if t else None,
                       "delay_min": None if delay is None else round(delay / 60)})
    return {"running": running, "late": late, "trains": trains}


def _delay(t: dict, now: float) -> int | None:
    """Delay at the next stop. The first stop in the list may already be behind the train."""
    return next((s["delay"] for s in t["stop_times"] if (s["dep"] or s["arr"] or 0) >= now), t.get("delay_s"))


def _last_stop(t: dict) -> str | None:
    if not t["stop_times"]:
        return None
    return reference("rail.json")["stations"].get(t["stop_times"][-1]["stop_id"], {}).get("name")


def departures(d: dict, stop_id: str, now: float, limit: int = 10) -> list[dict]:
    """Next trains leaving a station. A train that ends there is an arrival, so it is left out."""
    routes = reference("rail.json")["routes"]
    out = []
    for t in d["trips"]:
        for s in t["stop_times"][:-1]:
            when = s["dep"] or s["arr"]
            if s["stop_id"] != stop_id or not when or when < now:
                continue
            b = routes.get(t["route_id"], {})
            out.append({"trip_id": t["trip_id"], "time": when, "branch": b.get("name"), "color": b.get("color"),
                        "destination": _last_stop(t), "cancelled": bool(t.get("cancelled")),
                        "delay_min": None if s["delay"] is None else round(s["delay"] / 60)})
            break
    return sorted(out, key=lambda x: x["time"])[:limit]


def subway(now: float | None = None, limit: int = 4) -> list[dict]:
    """Next subway trains at the pack's hubs. These are predictions; the subway feed gives no delay."""
    now = now or time.time()
    ref = reference("rail.json")
    out = []
    for hub in PORTAL.get("subway_hubs", []):
        got = [FEEDS[f].get() for f in hub["feeds"]]
        rows = []
        for r in got:
            for t in (r["data"] or {}).get("trips", []):
                for s in t["stop_times"][:-1]:
                    when = s["dep"] or s["arr"]
                    if (s["stop_id"] or "")[:-1] == hub["stop"] and when and when >= now:
                        line = ref["subway_routes"].get(t["route_id"], {})
                        rows.append({"time": when, "line": line.get("name") or t["route_id"], "color": line.get("color"),
                                     "text_color": line.get("text_color"),
                                     "destination": ref["subway_stops"].get(t["stop_times"][-1]["stop_id"][:-1])})
                        break
        states = {r["status"] for r in got}
        out.append({"stop": hub["stop"], "name": hub["name"], "trains": sorted(rows, key=lambda x: x["time"])[:limit],
                    "status": next(s for s in ("unavailable", "stale", "live") if s in states)})
    return out


def in_force(alerts: list[dict], now: float) -> list[dict]:
    routes = reference("rail.json")["routes"]
    return [{"id": a["id"], "title": a["header"], "description": a["description"],
             "branches": [routes[r]["name"] for r in a["routes"] if r in routes]}
            for a in alerts if (a["start"] or 0) <= now and (not a["end"] or now < a["end"])]


def service_alerts(now: float | None = None) -> dict:
    now = now or time.time()
    got = [FEEDS[f].get() for f in PORTAL.get("alert_feeds", [])]
    ok = [r for r in got if r["data"]]
    return {"status": "live" if got and all(r["status"] == "live" for r in got) else "stale" if ok else "unavailable",
            "items": [a for r in ok for a in in_force(r["data"]["alerts"], now)]}
