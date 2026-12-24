"""TomTom trafik işçisi: `python -m app.traffic.tomtom.worker`.

Anahtar ve kurumsal adres yoksa yalnız durumu günlüğe yazar ve bekler (temsili kamera akışı sürer).
Her iş kendi aylık bütçesine göre aralığını hesaplar; bütçe biterse o ay için durur.
"""
from __future__ import annotations

import base64
import json
import logging
import time
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row

from ... import city, config
from ...redact import install_log_redaction, redact
from .. import calibrate
from .. import graph as G
from . import client, conflate, datex, flowpb, mvt
from .fuse import poll_interval_s, rel_from_tile

log = logging.getLogger("tomtom")
TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
CITY_BBOX = G.BBOX                       # kent merkezi ve çevre yolları
INC_BBOX = city.area("traffic_incidents")  # olaylar için biraz daha geniş (kent girişleri)


def _night() -> bool:
    h = datetime.now(TR).hour
    return h >= 1 and h < 5


def _insert(conn, rows: list[tuple]):
    if rows:
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO traffic_speed_obs (ts, road_id, source, minutes_ahead, speed_kmh, free_flow_kmh, "
                            "rel_speed, travel_time_s, confidence, closure, match) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            rows)


# ---------------- ücretsiz katman ----------------
def poll_tiles(conn) -> int:
    tiles = mvt.tiles_for_bbox(CITY_BBOX, config.TOMTOM_FLOW_ZOOM)
    if not client.take(conn, "flow_tile", len(tiles)):
        return 0
    now, rows, best = datetime.now(timezone.utc), [], {}
    idx = None
    errs = 0
    for z, x, y in tiles:
        try:
            feats = mvt.decode(client.flow_tile(z, x, y), z, x, y, "Traffic flow")
        except client.NotEntitled:
            raise
        except Exception as e:  # noqa: BLE001
            client.note_error(conn, "flow_tile", str(e))
            errs += 1
            continue
        for f in feats:
            rel, closure = rel_from_tile(f["props"])
            if rel is None and not closure:
                continue
            spd = f["props"].get("absolute_speed")
            ol = f["props"].get("openlr")
            if ol:                                   # Orbis karosunda isteğe bağlı openlr: daha kesin eşleme
                idx = idx or conflate.NodeIndex(G.load(conn)[0])
                ids, score = conflate.by_openlr(conn, _b64(ol), idx)
                how = "openlr"
            else:
                ids, score = [], 0.0
                for line in f["lines"]:
                    i, s = conflate.by_geometry(conn, line)
                    ids += i
                    score = max(score, s)
                how = "geom"
            for rid in ids:
                cur = best.get(rid)
                if cur is None or (rel or 0) < cur[0]:   # iki yön ayrı çizilir; yavaş olan yön esas alınır
                    best[rid] = (rel if rel is not None else 0.0, closure, score, spd, how)
    for rid, (rel, closure, score, spd, how) in best.items():
        rows.append((now, rid, "tomtom_tile", 0, spd, None, rel, None, round(0.8 * score, 3), closure, how))
    _insert(conn, rows)
    if not errs:
        client.note_ok(conn, "flow_tile")
    return len(rows)


def _b64(v) -> bytes:
    return base64.b64decode(v) if isinstance(v, str) else bytes(v)


def poll_incidents(conn) -> int:
    if not client.take(conn, "incidents"):
        return 0
    try:
        incs = client.incidents(INC_BBOX)
    except client.NotEntitled:
        raise
    except Exception as e:  # noqa: BLE001
        client.note_error(conn, "incidents", str(e))
        return 0
    client.note_ok(conn, "incidents")
    seen = []
    for f in incs:
        p = client.incident_props(f)
        if not p["id"]:
            continue
        g = f.get("geometry") or {}
        ids = []
        if g.get("type") == "LineString" and len(g.get("coordinates", [])) >= 2:
            ids, _ = conflate.by_geometry(conn, [tuple(c) for c in g["coordinates"]])
        conn.execute("""INSERT INTO traffic_incident_ext (id, source, category, magnitude, description, from_name, to_name,
                          length_m, delay_s, start_time, end_time, road_ids, geom, seen_at)
                        VALUES (%(id)s,'tomtom',%(category)s,%(magnitude)s,%(description)s,%(from_name)s,%(to_name)s,
                          %(length_m)s,%(delay_s)s,%(start_time)s,%(end_time)s,%(ids)s,
                          ST_SetSRID(ST_GeomFromGeoJSON(%(geometry)s),4326), now())
                        ON CONFLICT (id) DO UPDATE SET magnitude=EXCLUDED.magnitude, description=EXCLUDED.description,
                          delay_s=EXCLUDED.delay_s, end_time=EXCLUDED.end_time, road_ids=EXCLUDED.road_ids,
                          geom=EXCLUDED.geom, seen_at=now()""", p | {"ids": ids})
        seen.append(p["id"])
    # son yoklamada görünmeyen olaylar bitmiş sayılır
    conn.execute("DELETE FROM traffic_incident_ext WHERE source='tomtom' AND NOT (id = ANY(%s))", (seen,))
    return len(seen)


def _approach_points(conn) -> list[dict]:
    """Kavşak kollarının ortası (kameralı kavşaklar), en yüklü olandan başlayarak."""
    return conn.execute("""
        SELECT DISTINCT ON (o.road_id) o.road_id, ST_X(ST_LineInterpolatePoint(r.geom, 0.5)) AS lon,
               ST_Y(ST_LineInterpolatePoint(r.geom, 0.5)) AS lat, o.occupancy
        FROM traffic_camera_obs o JOIN road r ON r.id = o.road_id
        WHERE o.ts > now() - interval '30 minutes'
        ORDER BY o.road_id, o.ts DESC""").fetchall() or _static_approach_points(conn)


def _static_approach_points(conn) -> list[dict]:
    """Yeniden başlatmadan hemen sonra kamera okuması yokken: kameralı kavşağa bağlanan yol parçaları."""
    return conn.execute("""
        SELECT DISTINCT ON (r.id) r.id AS road_id, ST_X(ST_LineInterpolatePoint(r.geom, 0.5)) AS lon,
               ST_Y(ST_LineInterpolatePoint(r.geom, 0.5)) AS lat, NULL::float AS occupancy
        FROM traffic_camera c JOIN road r ON ST_DWithin(r.geom::geography, c.geom::geography, 15)
        ORDER BY r.id""").fetchall()


_seg_turn = 0


def poll_segment(conn) -> int:
    """Her turda tek kol: en yüklü kollar sık, diğerleri sırayla."""
    global _seg_turn
    pts = sorted(_approach_points(conn), key=lambda r: -(r["occupancy"] or 0))
    if not pts:
        return 0
    hot = pts[: max(1, len(pts) // 4)]
    pick = hot[_seg_turn % len(hot)] if _seg_turn % 2 == 0 else pts[(_seg_turn // 2) % len(pts)]
    _seg_turn += 1
    if not client.take(conn, "flow_segment"):
        return 0
    try:
        d = client.flow_segment(pick["lat"], pick["lon"])
    except client.NotEntitled:
        raise
    except Exception as e:  # noqa: BLE001
        client.note_error(conn, "flow_segment", str(e))
        return 0
    client.note_ok(conn, "flow_segment")
    if not d:
        return 0
    line = [(c["longitude"], c["latitude"]) for c in (d.get("coordinates") or {}).get("coordinate", [])]
    ids, score = conflate.by_geometry(conn, line) if len(line) >= 2 else ([pick["road_id"]], 0.6)
    if pick["road_id"] not in ids:
        ids.append(pick["road_id"])
    cs, ff = d.get("currentSpeed"), d.get("freeFlowSpeed")
    rel = cs / ff if cs and ff else None
    conf = (d.get("confidence") or 0.5) * max(score, 0.6)
    now = datetime.now(timezone.utc)
    _insert(conn, [(now, rid, "tomtom_segment", 0, cs, ff, rel, d.get("currentTravelTime"), round(conf, 3),
                    bool(d.get("roadClosure")), "geom") for rid in ids])
    return len(ids)


def check_routes(conn) -> int:
    """Kameralı kavşaklar arası birkaç sabit koridor: TomTom canlı süre ile modelin süresi karşılaştırılır."""
    cams = conn.execute("SELECT id, node_key, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM traffic_camera ORDER BY id").fetchall()
    pairs = list(zip(cams, cams[1:]))[:4]
    if not pairs or not client.take(conn, "routing", len(pairs)):
        return 0
    from .. import engine                         # döngüsel içe aktarmayı önlemek için burada
    g, _, _, _ = engine.build_state(conn)
    n, errs = 0, 0
    for a, b in pairs:
        try:
            s = client.route((a["lon"], a["lat"]), (b["lon"], b["lat"]))
        except client.NotEntitled:
            raise
        except Exception as e:  # noqa: BLE001
            client.note_error(conn, "routing", str(e))
            errs += 1
            continue
        if not s:
            continue
        model_s, path = g.shortest(a["node_key"], b["node_key"])
        bd = calibrate.path_breakdown(g, path) if path else {}
        conn.execute("INSERT INTO traffic_route_check (corridor, tomtom_s, tomtom_delay_s, model_s, length_m, "
                     "model_len_m, model_ff_s, ff_by_class, n_junctions) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                     (f"{a['id']}→{b['id']}", s.get("travelTimeInSeconds"), s.get("trafficDelayInSeconds"),
                      model_s if model_s != float("inf") else None, s.get("lengthInMeters"),
                      bd.get("model_len_m"), bd.get("model_ff_s"),
                      json.dumps(bd["ff_by_class"]) if bd else None, bd.get("n_junctions")))
        n += 1
    if n:
        calibrate.refit(conn)
        conn.execute("DELETE FROM traffic_route_check WHERE ts < now() - interval '30 days'")
    if not errs:
        client.note_ok(conn, "routing")
    return n


# ---------------- kurumsal akış ----------------
def ingest_flow_group(conn, data: bytes, source: str = "tomtom_feed") -> int:
    meta, recs = flowpb.parse(data)
    created = datetime.fromtimestamp(meta["created_utc_s"], timezone.utc) if meta.get("created_utc_s") else datetime.now(timezone.utc)
    idx, rows = None, []
    for r in recs:
        hit = conflate.by_ids(conn, r.refs) if r.refs else None
        if hit:
            ids, how, score = hit[0], hit[1], 1.0
        elif r.openlr:
            idx = idx or conflate.NodeIndex(G.load(conn)[0])
            ids, score = conflate.by_openlr(conn, r.openlr, idx)
            how = "openlr"
        else:
            continue                              # yalnız TMC: Türkiye için konum tablosu yok
        for s in r.speeds:
            conf = (s.confidence if s.confidence is not None else 0.7) * score
            rows += [(created, rid, source, s.minutes_ahead, s.speed_kmh, None, s.rel_speed, s.travel_time_s,
                      round(conf, 3), s.closure, how) for rid in ids]
    _insert(conn, rows)
    return len(rows)


def ingest_datex(conn, data: bytes) -> int:
    idx, rows = None, []
    for r in datex.parse(data):
        ids, score = [], 0.0
        for lr in r["openlr"]:
            idx = idx or conflate.NodeIndex(G.load(conn)[0])
            got, sc = conflate.by_openlr(conn, lr, idx)
            ids += got
            score = max(score, sc)
        s = r["speed"]
        ts = r["time"] or datetime.now(timezone.utc)
        conf = (s.confidence if s.confidence is not None else 0.7) * score
        rows += [(ts, rid, "tomtom_datex", s.minutes_ahead, s.speed_kmh, r["free_flow_kmh"], s.rel_speed,
                  s.travel_time_s, round(conf, 3), s.closure, "openlr") for rid in ids]
    _insert(conn, rows)
    return len(rows)


# ---------------- döngü ----------------
PRODUCT_OF = {"tiles": "flow_tile", "incidents": "incidents", "segment": "flow_segment", "routes": "routing"}
def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s tomtom %(message)s")
    install_log_redaction()
    if not client.enabled() and not (config.TOMTOM_FEED_URL or config.TOMTOM_DATEX_URL):
        log.info("TOMTOM_API_KEY yok: TomTom kapalı, temsili kamera akışı kullanılıyor. Anahtar eklenince yeniden başlatın.")
        while True:
            time.sleep(3600)
    n_tiles = len(mvt.tiles_for_bbox(CITY_BBOX, config.TOMTOM_FLOW_ZOOM))
    every = {
        "tiles": poll_interval_s(n_tiles, config.TOMTOM_BUDGET["flow_tile"], config.TOMTOM_MIN_INTERVAL_S),
        "incidents": poll_interval_s(1, config.TOMTOM_BUDGET["incidents"], config.TOMTOM_MIN_INTERVAL_S),
        "segment": poll_interval_s(1, config.TOMTOM_BUDGET["flow_segment"], 60),
        "routes": poll_interval_s(4, config.TOMTOM_BUDGET["routing"], 900),
        "feed": config.TOMTOM_FEED_INTERVAL_S,
    }
    log.info("zum %s'te %s karo; aralıklar (sn): %s", config.TOMTOM_FLOW_ZOOM, n_tiles, every)
    last: dict[str, float] = {}
    jobs = []
    if client.enabled():
        jobs += [("tiles", poll_tiles), ("incidents", poll_incidents), ("segment", poll_segment), ("routes", check_routes)]
    if config.TOMTOM_FEED_URL:
        jobs.append(("feed", lambda c: ingest_flow_group(c, client.fetch_url(config.TOMTOM_FEED_URL))))
    if config.TOMTOM_DATEX_URL:
        jobs.append(("feed_datex", lambda c: ingest_datex(c, client.fetch_url(config.TOMTOM_DATEX_URL))))
    scrubbed = False
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                if not scrubbed:     # önceki sürümlerin kaydettiği hata metinlerinden anahtarı temizle
                    for r in conn.execute("SELECT provider, product, month, last_error FROM api_quota "
                                          "WHERE last_error IS NOT NULL").fetchall():
                        conn.execute("UPDATE api_quota SET last_error=%s WHERE provider=%s AND product=%s AND month=%s",
                                     (redact(r["last_error"]), r["provider"], r["product"], r["month"]))
                    scrubbed = True
                while True:
                    t = time.time()
                    for name, fn in list(jobs):
                        gap = every.get(name, every["feed"]) * (2 if _night() and name != "feed" else 1)
                        if gap and t - last.get(name, 0) >= gap:
                            last[name] = t
                            try:
                                n = fn(conn)
                                log.info("%s: %s kayıt", name, n)
                            except client.NotEntitled as e:
                                # anahtarın bu ürüne yetkisi yok: bir kez not düşülür, iş sessizce kapanır
                                jobs = [j for j in jobs if j[0] != name]
                                log.info("%s kapatıldı: anahtarın bu TomTom ürününe yetkisi yok", name)
                                client.note_error(conn, PRODUCT_OF.get(name, str(e)),
                                                  "Anahtarın bu ürüne yetkisi yok; iş kapatıldı (hata değil)")
                            except Exception as e:  # noqa: BLE001
                                log.warning("%s başarısız: %s", name, redact(e))
                    conn.execute("DELETE FROM traffic_speed_obs WHERE ts < now() - make_interval(hours => %s)",
                                 (config.TOMTOM_KEEP_HOURS,))
                    time.sleep(15)
        except psycopg.OperationalError as e:
            log.warning("veritabanı bağlantısı koptu: %s", e)
            time.sleep(10)


if __name__ == "__main__":
    main()
