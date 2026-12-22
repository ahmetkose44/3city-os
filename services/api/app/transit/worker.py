"""GTFS-Realtime işçisi: `python -m app.transit.worker`.

Şehir paketindeki sources.transit_gtfs_rt akışlarını (varsayılan 60 sn'de bir) okur ve transit_rt_* tablolarına
yazar. Akış yoksa (ör. Malatya) bekler ve hiçbir istek atmaz.
"""
import logging
import os
import time
from datetime import datetime, timezone

import httpx
import psycopg
from psycopg.rows import dict_row

from .. import city, config
from ..redact import redact
from . import gtfs_rt

log = logging.getLogger("transit")
INTERVAL_S = int(os.environ.get("TRANSIT_RT_INTERVAL_S", "60"))
KEEP_MIN = int(os.environ.get("TRANSIT_RT_KEEP_MIN", "20"))
UA = {"User-Agent": "3CityOS/0.1 (+https://github.com/ahmetkose44/3city-os)"}


def _ts(v):
    return datetime.fromtimestamp(v, timezone.utc) if v else None


def store(conn, feed: dict, d: dict) -> int:
    f = feed["id"]
    with conn.cursor() as cur:
        cur.executemany("""INSERT INTO transit_rt_trip (feed, trip_id, route_id, start_date, delay_s, next_stop, next_time, stops, updated_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s, now())
                           ON CONFLICT (feed, trip_id) DO UPDATE SET route_id=EXCLUDED.route_id, start_date=EXCLUDED.start_date,
                           delay_s=EXCLUDED.delay_s, next_stop=EXCLUDED.next_stop, next_time=EXCLUDED.next_time,
                           stops=EXCLUDED.stops, updated_at=now()""",
                        [(f, t["trip_id"] or t["id"], t["route_id"], t["start_date"], t["delay_s"], t["next_stop"],
                          _ts(t["next_time"]), t["stops"]) for t in d["trips"]])
        cur.executemany("""INSERT INTO transit_rt_vehicle (feed, vehicle_id, trip_id, route_id, stop_id, status, bearing, ts, geom, updated_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s, CASE WHEN %s::float IS NULL THEN NULL
                                   ELSE ST_SetSRID(ST_MakePoint(%s, %s), 4326) END, now())
                           ON CONFLICT (feed, vehicle_id) DO UPDATE SET trip_id=EXCLUDED.trip_id, route_id=EXCLUDED.route_id,
                           stop_id=EXCLUDED.stop_id, status=EXCLUDED.status, bearing=EXCLUDED.bearing, ts=EXCLUDED.ts,
                           geom=EXCLUDED.geom, updated_at=now()""",
                        [(f, v["id"], v["trip_id"], v["route_id"], v["stop_id"], v["status"], v["bearing"], _ts(v["timestamp"]),
                          v["lat"], v["lon"], v["lat"]) for v in d["vehicles"]])
        cur.executemany("""INSERT INTO transit_rt_alert (feed, id, header, description, effect, routes, stops, starts_at, ends_at, updated_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
                           ON CONFLICT (feed, id) DO UPDATE SET header=EXCLUDED.header, description=EXCLUDED.description,
                           effect=EXCLUDED.effect, routes=EXCLUDED.routes, stops=EXCLUDED.stops, starts_at=EXCLUDED.starts_at,
                           ends_at=EXCLUDED.ends_at, updated_at=now()""",
                        [(f, a["id"], a["header"], a["description"], gtfs_rt.EFFECT.get(a["effect"]), a["routes"], a["stops"],
                          _ts(a["start"]), _ts(a["end"])) for a in d["alerts"]])
        for t in ("transit_rt_trip", "transit_rt_vehicle", "transit_rt_alert"):
            cur.execute(f"DELETE FROM {t} WHERE feed=%s AND updated_at < now() - make_interval(mins => %s)", (f, KEEP_MIN))
        n = len(d["trips"]) + len(d["vehicles"]) + len(d["alerts"])
        cur.execute("""INSERT INTO transit_rt_feed (feed, name, kind, last_ok, feed_ts, entities) VALUES (%s,%s,%s, now(), %s, %s)
                       ON CONFLICT (feed) DO UPDATE SET name=EXCLUDED.name, kind=EXCLUDED.kind, last_ok=now(),
                       feed_ts=EXCLUDED.feed_ts, entities=EXCLUDED.entities, last_error=NULL""",
                    (f, feed.get("name"), feed.get("kind"), _ts(d["timestamp"]), n))
    return n


def note_error(conn, feed: dict, err: str):
    conn.execute("""INSERT INTO transit_rt_feed (feed, name, kind, last_error, last_error_at) VALUES (%s,%s,%s,%s, now())
                    ON CONFLICT (feed) DO UPDATE SET last_error=EXCLUDED.last_error, last_error_at=now()""",
                 (feed["id"], feed.get("name"), feed.get("kind"), redact(err)[:300]))


def cycle(conn, feeds: list[dict]) -> dict:
    out = {}
    with httpx.Client(timeout=20, headers=UA, follow_redirects=True) as c:
        for feed in feeds:
            try:
                r = c.get(feed["url"])
                r.raise_for_status()
                out[feed["id"]] = store(conn, feed, gtfs_rt.parse(r.content, city.LOCALE))
            except Exception as e:  # noqa: BLE001
                note_error(conn, feed, f"{type(e).__name__}: {e}")
                out[feed["id"]] = f"hata: {type(e).__name__}"
    return out


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s transit %(message)s")
    feeds = city.SOURCES.get("transit_gtfs_rt") or []
    if not feeds:
        log.info("Şehir paketinde (%s) GTFS-RT akışı yok; bekleniyor.", city.CITY_ID)
    while True:
        if feeds:
            try:
                with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                    log.info("%s", cycle(conn, feeds))
            except psycopg.OperationalError as e:
                log.warning("veritabanı: %s", e)
        time.sleep(INTERVAL_S if feeds else 3600)


if __name__ == "__main__":
    main()
