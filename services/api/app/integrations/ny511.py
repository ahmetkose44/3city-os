"""Road events: 511NY (New York State DOT) crashes, closures and roadwork, joined with the TomTom incidents we already hold.

511NY moved to a new system in 2026; the old key-based /api/getevents is gone. Access to the new feed is free, but NYSDOT
approves each request and then sends a user name and password (HTTP Basic). Terms: https://511ny.org/help/24. They ask for
the update time beside the data, "powered by 511NY" with a link, unchanged meaning and the disclaimer; the panel does that.
Schema: https://nysdot.carsprogram.org/carsapi_v1/console/carsapi-definition.json

Without the credentials only the TomTom records are listed and 511NY is reported as not configured.
"""
from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone

from .. import city, config
from .feed import Feed
from .us_hazards import near_county

log = logging.getLogger("ny511")
ENABLED = "511ny" in city.SOURCES.get("road_events", [])
AREA = city.area("traffic_incidents")
# The feed is asked once per class; an event in two classes keeps the first
CLASSES = [("incidents", "incident"), ("closures", "closure"), ("construction", "roadwork")]
# TomTom icon categories; congestion (6) and weather are not road events
TOMTOM_KIND = {1: "crash", 7: "lane", 8: "closure", 9: "roadwork", 14: "incident"}
SAME_M = {"roadwork": 500}      # one site is reported at either end of the work
SAME_DEFAULT_M = 300


def _time(v) -> datetime | None:
    t = (v or {}).get("time")
    return datetime.fromtimestamp(t / 1000 if t > 1e11 else t, timezone.utc) if t else None


def _links(ev: dict) -> list[dict]:
    return [x for d in ev.get("details") or [] for x in d.get("locations") or [] if x.get("location-type") == "LinkLocation"]


def _path(ev: dict) -> list[list[float]]:
    """The event's line or point, as [lon, lat] pairs."""
    pairs = []

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            pairs.append([float(c[0]), float(c[1])])
        else:
            for x in c or []:
                walk(x)
    walk((ev.get("geometry") or {}).get("coordinates"))
    if not pairs:
        for x in _links(ev):
            for end in ("primary-location", "secondary-location"):
                g = (x.get(end) or {}).get("geo-location")
                if g:
                    pairs.append([g["longitude"], g["latitude"]])
    return pairs


def _active(ev: dict, now: datetime) -> bool:
    """The feed also lists future work: something in the event must be going on now."""
    details = ev.get("details") or []
    for d in details:
        start, end = _time(d.get("start-time")), _time(d.get("end-time"))
        if (start and start > now) or (end and end < now and d.get("duration-was-specified")):
            continue
        shifts = d.get("scheduleOccurrences")
        if not shifts or any(_time(x["startTime"]) <= now <= _time(x["endTime"]) for x in shifts):
            return True
    return not details and ev.get("category") != "PLANNED"


def _text(ev: dict) -> str | None:
    for t in ev.get("full-report-texts") or []:
        if t.get("description") and (t.get("language-code") or "en").lower().startswith("en"):
            return " ".join(t["description"].split())
    for d in ev.get("details") or []:
        for x in d.get("descriptions") or []:
            if x.get("description-type") == "AdditionalTextDescription" and x.get("description"):
                return " ".join(x["description"].split())
    return ((ev.get("headline") or {}).get("code") or "").replace("-", " ").capitalize() or None


def _lanes(ev: dict) -> str | None:
    for d in ev.get("details") or []:
        for x in d.get("lanes") or []:
            if x.get("total-affected") and x.get("total-original"):
                return f"{x['total-affected']} of {x['total-original']} lanes affected"
    return None


def parse(rows: list[dict], kind: str, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    out, withheld = [], 0
    for ev in rows:
        details = ev.get("details") or []
        if details and not any(d.get("access") == "PUBLIC_DOMAIN" for d in details):
            withheld += 1           # shared between agencies, not with the public
            continue
        path = _path(ev)
        mid = path[len(path) // 2] if path else None
        if not mid or not (AREA[0] <= mid[0] <= AREA[2] and AREA[1] <= mid[1] <= AREA[3]) or not _active(ev, now):
            continue
        head, link = ev.get("headline") or {}, next(iter(_links(ev)), {})
        crash = kind == "incident" and re.search(r"crash|accident(?!sAndIncidents)|collision|overturn", head.get("code") or "", re.I)
        ends = [_time(d.get("end-time")) for d in details if d.get("duration-was-specified")]
        end = _time(ev.get("estimated-re-opening-time")) or max((e for e in ends if e), default=None)
        out.append({"id": f"511ny:{ev['event-id']}", "source": "511NY", "kind": "crash" if crash else kind, "road": link.get("route-designator"),
                    "direction": (link.get("link-alignment") or "").replace("_", " ").capitalize() or None, "text": _text(ev), "lanes": _lanes(ev),
                    "start": _iso(min((t for d in details if (t := _time(d.get("start-time")))), default=None)), "end": _iso(end),
                    "updated": _iso(_time(ev.get("update-time"))), "lon": mid[0], "lat": mid[1]})
    if withheld:
        log.info("511NY %s: %s of %s events are not public and are left out", kind, withheld, len(rows))
    return out


def _load(client) -> list[dict]:
    seen: dict[str, dict] = {}
    for name, kind in CLASSES:
        r = client.get(config.NY511_EVENTS_URL, params={"eventClassifications": name}, auth=(config.NY511_USER, config.NY511_PASSWORD))
        r.raise_for_status()
        for e in parse(r.json(), kind):
            seen.setdefault(e["id"], e)
    return list(seen.values())


FEED = Feed("511ny", _load, 300, 3600, "New York State Department of Transportation")


def from_tomtom(rows: list[dict]) -> list[dict]:
    return [{"id": f"tomtom:{r['id']}", "source": "TomTom", "kind": TOMTOM_KIND[r["category"]], "road": None, "direction": None,
             "text": " – ".join(x for x in (r["from_name"], r["to_name"]) if x) or None, "lanes": None,
             "start": _iso(r["start_time"]), "end": _iso(r["end_time"]), "updated": _iso(r["seen_at"]), "lon": r["lon"], "lat": r["lat"],
             "line": r["line"]} for r in rows if r["category"] in TOMTOM_KIND]


def _iso(t) -> str | None:
    return t.isoformat() if t else None


def _metres(lon, lat, path) -> float:
    """Distance from a point to a line, flat projection (fine over a few hundred metres)."""
    kx, ky = 111320 * math.cos(math.radians(lat)), 110540
    pts = [((x - lon) * kx, (y - lat) * ky) for x, y in path]
    best = math.hypot(*pts[0])
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy))) if dx or dy else 0.0
        best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def _alike(a: str, b: str) -> bool:
    shut = {"closure", "lane"}
    # a crash or roadwork that shuts the road is often a "closure" in the other source
    return a == b or {a, b} <= {"crash", "incident"} or (a in shut or b in shut) and "event" not in (a, b)


def merge(state: list[dict], tomtom: list[dict]) -> list[dict]:
    """One line per event. The state record wins: it says what happened and is newer; TomTom is noted as also reporting it."""
    out, rest = [{**e, "also": []} for e in state], []
    for t in tomtom:
        near = [(d, e) for e in out if _alike(e["kind"], t["kind"])
                and (d := _metres(e["lon"], e["lat"], t["line"])) < SAME_M.get(t["kind"], SAME_DEFAULT_M)]
        if near:
            e = min(near, key=lambda x: x[0])[1]
            e["also"] = ["TomTom"]
        else:
            rest.append({k: v for k, v in t.items() if k != "line"} | {"also": []})
    order = {"crash": 0, "incident": 1, "closure": 2, "lane": 3, "roadwork": 4, "event": 5}
    # newest first inside each kind
    return sorted(sorted(out + rest, key=lambda e: e["updated"] or "", reverse=True), key=lambda e: order[e["kind"]])


def board(conn) -> dict:
    rows = conn.execute("""SELECT id, category, from_name, to_name, start_time, end_time, seen_at, ST_X(p) AS lon, ST_Y(p) AS lat,
                                  CASE WHEN GeometryType(geom) = 'LINESTRING' THEN ST_AsGeoJSON(geom, 6)::json->'coordinates' END AS line
                           FROM (SELECT *, CASE WHEN GeometryType(geom) = 'LINESTRING' THEN ST_LineInterpolatePoint(geom, 0.5)
                                                ELSE ST_PointOnSurface(geom) END AS p
                                 FROM traffic_incident_ext WHERE source = 'tomtom' AND geom IS NOT NULL
                                   AND seen_at > now() - interval '6 hours') q""").fetchall()
    tomtom = from_tomtom([{**r, "line": r["line"] or [[r["lon"], r["lat"]]]} for r in rows])
    if config.NY511_USER and config.NY511_PASSWORD:
        r = FEED.get()
        state = r.pop("data")
    else:
        r, state = {"source": "511ny", "attribution": FEED.attribution, "error": None, "status": "not_configured", "fetched_at": None}, None
    # both sources cover a box around the county; joined first, so a pair on either side of the border stays one event
    events = [e for e in merge(state or [], tomtom) if near_county(e["lon"], e["lat"])]
    r["data_shown"] = state is not None
    return {"state": r, "tomtom": {"count": sum("TomTom" in (e["source"], *e["also"]) for e in events), "updated": max((e["updated"] for e in tomtom), default=None)}, "events": events,
            "map": {"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {k: e[k] for k in ("id", "kind", "source", "road", "text", "updated")},
                 "geometry": {"type": "Point", "coordinates": [e["lon"], e["lat"]]}} for e in events]}}
