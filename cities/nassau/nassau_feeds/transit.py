"""LIRR and New York City Subway from the MTA GTFS-realtime feeds."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import httpx
from google.transit import gtfs_realtime_pb2 as rt

from . import sources
from .fetch import get

DATA = Path(__file__).parent / "data"
POSITION_MAX_AGE_S = 600


@lru_cache
def reference() -> dict:
    """LIRR stations and branches, built from the MTA timetable by scripts/build_reference.py."""
    return json.loads((DATA / "lirr.json").read_text(encoding="utf-8"))


def _iso(epoch: int) -> str | None:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if epoch else None


def parse(raw: bytes) -> rt.FeedMessage:
    msg = rt.FeedMessage()
    msg.ParseFromString(raw)
    if not msg.IsInitialized() or not msg.header.gtfs_realtime_version:
        raise ValueError("not a GTFS-realtime message")
    return msg


def _event(update, kind: str) -> tuple[int, int | None]:
    """(epoch, delay in seconds or None when the feed does not state one)."""
    if not update.HasField(kind):
        return 0, None
    e = getattr(update, kind)
    return e.time, e.delay if e.HasField("delay") else None


def trips(msg: rt.FeedMessage) -> list[dict]:
    """One row per trip with its remaining stops. Cancelled trips stay in the list, marked."""
    out = []
    for ent in msg.entity:
        if not ent.HasField("trip_update"):
            continue
        tu = ent.trip_update
        stops = []
        for s in tu.stop_time_update:
            arr, arr_delay = _event(s, "arrival")
            dep, dep_delay = _event(s, "departure")
            stops.append({"stop_id": s.stop_id, "arrival": arr or None, "departure": dep or None,
                          "delay_s": dep_delay if dep_delay is not None else arr_delay,
                          "skipped": s.schedule_relationship == s.SKIPPED})
        out.append({"trip_id": tu.trip.trip_id, "route_id": tu.trip.route_id, "start_date": tu.trip.start_date,
                    "cancelled": tu.trip.schedule_relationship == tu.trip.CANCELED, "stops": stops})
    return out


def vehicles(msg: rt.FeedMessage) -> list[dict]:
    """Trains that report a position. Subway trains report a stop but no coordinates, so they are not here.

    LIRR leaves the route empty on positions and keeps finished trains in the feed with their last position, so the
    route comes from the trip and positions older than POSITION_MAX_AGE_S are dropped.
    """
    route = {e.trip_update.trip.trip_id: e.trip_update.trip.route_id for e in msg.entity if e.HasField("trip_update")}
    out = []
    for ent in msg.entity:
        if not ent.HasField("vehicle") or not ent.vehicle.HasField("position"):
            continue
        v = ent.vehicle
        if not (v.position.latitude and v.position.longitude):
            continue
        if v.timestamp and msg.header.timestamp - v.timestamp > POSITION_MAX_AGE_S:
            continue
        out.append({"trip_id": v.trip.trip_id, "route_id": v.trip.route_id or route.get(v.trip.trip_id, ""),
                    "stop_id": v.stop_id,
                    "lat": round(v.position.latitude, 5), "lon": round(v.position.longitude, 5),
                    "bearing": v.position.bearing if v.position.HasField("bearing") else None,
                    "at": _iso(v.timestamp)})
    return out


def _text(t) -> str:
    """English plain text; the feed also carries an HTML variant (en-html)."""
    by_lang = {x.language.lower(): x.text for x in t.translation}
    return (by_lang.get("en") or by_lang.get("") or next(iter(by_lang.values()), "")).strip()


def alerts(msg: rt.FeedMessage, now: float) -> list[dict]:
    """Alerts in force at `now`; planned work announced for later is left out."""
    out = []
    for ent in msg.entity:
        if not ent.HasField("alert"):
            continue
        a = ent.alert
        if a.active_period and not any((p.start or 0) <= now and (not p.end or now < p.end) for p in a.active_period):
            continue
        out.append({"id": ent.id, "title": _text(a.header_text), "description": _text(a.description_text),
                    "routes": sorted({i.route_id for i in a.informed_entity if i.route_id}),
                    "stops": sorted({i.stop_id for i in a.informed_entity if i.stop_id})})
    return out


def departures(rows: list[dict], stop_id: str, now: float, limit: int = 10) -> list[dict]:
    """Next trains leaving one LIRR station. A train that ends there is an arrival, not a departure."""
    ref = reference()
    out = []
    for t in rows:
        stops = [s for s in t["stops"] if not s["skipped"]]
        for i, s in enumerate(stops[:-1]):
            when = s["departure"] or s["arrival"]
            if s["stop_id"] != stop_id or not when or when < now:
                continue
            branch = ref["routes"].get(t["route_id"], {})
            dest = ref["stations"].get(stops[-1]["stop_id"], {})
            delay = s["delay_s"]
            out.append({"trip_id": t["trip_id"], "at": _iso(when), "branch": branch.get("name"),
                        "color": branch.get("color"), "destination": dest.get("name"), "cancelled": t["cancelled"],
                        "delay_min": None if delay is None else round(delay / 60)})
            break
    return sorted(out, key=lambda d: d["at"])[:limit]


def load_lirr(c: httpx.Client) -> dict:
    msg = parse(get(c, sources.LIRR_TRIPS).content)
    return {"feed_time": _iso(msg.header.timestamp), "trips": trips(msg), "vehicles": vehicles(msg)}


def load_subway(group: str):
    def load(c: httpx.Client) -> dict:
        msg = parse(get(c, sources.SUBWAY_TRIPS[group]).content)
        return {"feed_time": _iso(msg.header.timestamp), "trips": trips(msg)}
    return load


def load_alerts(url: str):
    def load(c: httpx.Client) -> list[dict]:
        return alerts(parse(get(c, url).content), datetime.now(timezone.utc).timestamp())
    return load
