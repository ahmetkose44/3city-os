"""Gece ışığı işçisi: `python -m app.ntl.worker`.

EARTHDATA_TOKEN yoksa bekler. Varsa birkaç saatte bir NASA CMR'de Malatya karosunun yeni dosyalarını arar,
indirir, mahalle hücrelerine göre ortalama ışığı yazar ve dosyayı siler. İlk çalışmada son NTL_BACKFILL_DAYS
geceyi doldurur (karşılaştırma için en az 5 iyi gece gerekir).
"""
from __future__ import annotations

import logging
import os
import time
from urllib.parse import urlparse
from datetime import date, datetime, timedelta, timezone

import numpy as np
import psycopg
from psycopg.rows import dict_row

from .. import config
from ..redact import install_log_redaction, redact
from . import blackmarble as bm
from . import client

log = logging.getLogger("ntl")


def satellite(product: str) -> str:
    return product[:3]          # VNP (Suomi NPP), VJ1 (NOAA-20), VJ2 (NOAA-21)


def city_bbox(conn) -> tuple[float, float, float, float] | None:
    r = conn.execute("SELECT ST_XMin(e) w, ST_YMin(e) s, ST_XMax(e) e, ST_YMax(e) n "
                     "FROM (SELECT ST_Extent(geom) e FROM grid_cell) x").fetchone()
    if not r or r["w"] is None:
        return None
    pad = 0.01
    return (r["w"] - pad, r["s"] - pad, r["e"] + pad, r["n"] + pad)


_MAP: dict[tuple, tuple[np.ndarray, list[str], dict[int, list[int]]]] = {}


def cell_map(conn, key: tuple, lon: np.ndarray, lat: np.ndarray):
    """Her piksel merkezinin düştüğü hücre (PostGIS, bir kez hesaplanır). -1 = hücre dışı."""
    if key in _MAP and len(_MAP[key][0]) == len(lon):
        return _MAP[key]
    rows = conn.execute(
        "SELECT p.i, g.id FROM unnest(%s::float8[], %s::float8[]) WITH ORDINALITY AS p(lon, lat, i) "
        "JOIN grid_cell g ON ST_Contains(g.geom, ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326))",
        (lon.tolist(), lat.tolist())).fetchall()
    # Piksel merkezi düşmeyecek kadar küçük mahalleler (≈ 460 m'den dar): merkezine en yakın pikseli paylaşsın
    hit = {r["id"] for r in rows}
    small = [r for r in conn.execute("SELECT id, ST_X(ST_PointOnSurface(geom)) x, ST_Y(ST_PointOnSurface(geom)) y "
                                     "FROM grid_cell").fetchall() if r["id"] not in hit]
    ids = sorted(hit | {r["id"] for r in small})
    pos = {c: i for i, c in enumerate(ids)}
    idx = np.full(len(lon), -1, dtype=np.int64)
    for r in rows:
        idx[r["i"] - 1] = pos[r["id"]]
    extra = {}
    for r in small:
        j = int(np.argmin((lon - r["x"]) ** 2 + (lat - r["y"]) ** 2))
        extra.setdefault(j, []).append(pos[r["id"]])
    _MAP[key] = (idx, ids, extra)
    return _MAP[key]


def ingest_file(conn, path: str, g: dict, bbox) -> int:
    d = bm.read(path, g["name"], bbox)
    key = (bm.tile_of(g["name"]), bbox, conn.execute("SELECT count(*) n FROM grid_cell").fetchone()["n"])
    idx, ids, extra = cell_map(conn, key, d["lon"], d["lat"])
    if extra:                       # küçük mahalleler için en yakın pikselin kopyası
        js = [j for j, cs in extra.items() for _ in cs]
        idx = np.concatenate([idx, [c for cs in extra.values() for c in cs]])
        d = {k: np.concatenate([d[k], d[k][js]]) for k in ("rad", "good", "snow")}
    stats = bm.aggregate(idx, d["rad"], d["good"], d["snow"], ids)
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO ntl_night (night, product, cell_id, radiance, pixels, valid_frac, snow_frac) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (night, product, cell_id) DO UPDATE SET "
            "radiance=EXCLUDED.radiance, pixels=EXCLUDED.pixels, valid_frac=EXCLUDED.valid_frac, snow_frac=EXCLUDED.snow_frac",
            [(g["night"], g["product"], s["cell_id"], s["radiance"], s["pixels"], s["valid_frac"], s["snow_frac"])
             for s in stats])
    return len(stats)


def record(conn, g: dict, status: str, cells: int = 0, error: str | None = None):
    conn.execute("INSERT INTO ntl_granule (granule, product, night, status, cells, error, fetched_at) "
                 "VALUES (%s,%s,%s,%s,%s,%s,now()) ON CONFLICT (granule) DO UPDATE SET status=EXCLUDED.status, "
                 "cells=EXCLUDED.cells, error=EXCLUDED.error, fetched_at=now()",
                 (g["name"], g["product"], g["night"], status, cells, redact(error)[:500] if error else None))


def todo(conn, found: list[dict]) -> list[dict]:
    """İndirilecekler: daha önce başarıyla alınmamış, aynı uydunun o gecesi başka üründen gelmemiş,
    hatalıysa 12 saat geçmiş. En yeni geceler önce."""
    done = conn.execute("SELECT granule, product, night, status, fetched_at FROM ntl_granule").fetchall()
    ok = {r["granule"] for r in done if r["status"] == "ok"}
    covered = {(satellite(r["product"]), r["night"]) for r in done if r["status"] == "ok"}
    recent_err = {r["granule"] for r in done if r["status"] != "ok"
                  and r["fetched_at"] > datetime.now(timezone.utc) - timedelta(hours=12)}
    out = []
    for g in sorted(found, key=lambda x: (x["night"], x["product"].endswith("_NRT")), reverse=True):
        k = (satellite(g["product"]), g["night"])
        if g["name"] in ok or g["name"] in recent_err or k in covered:
            continue
        covered.add(k)
        out.append(g)
    return out


def cycle(conn) -> dict:
    bbox = city_bbox(conn)
    if bbox is None:
        return {"error": "grid hücresi yok"}
    days = config.NTL_BACKFILL_DAYS          # CMR araması ucuz; alınmış dosyalar todo() ile elenir
    end = date.today()
    start = end - timedelta(days=days)
    tiles = set(bm.tiles_for_bbox(bbox))
    found = []
    for p in config.NTL_PRODUCTS:
        try:
            found += [g for g in client.search(p, bbox, start, end) if f"h{bm.tile_of(g['name'])[0]:02d}v{bm.tile_of(g['name'])[1]:02d}" in tiles]
        except Exception as e:  # noqa: BLE001
            log.warning("CMR araması başarısız (%s): %s", p, redact(e))
    jobs = todo(conn, found)
    n_ok, n_try, refused = 0, 0, {}
    for g in jobs:
        host = urlparse(g["url"]).hostname or ""
        if host in refused:            # bu sunucu bu turda reddetti: diğer kaynaklarla devam
            continue
        if n_try >= config.NTL_MAX_PER_CYCLE:
            break
        n_try += 1
        path = None
        try:
            path = client.download(g["url"])
            cells = ingest_file(conn, path, g, bbox)
            record(conn, g, "ok", cells)
            n_ok += 1
            log.info("%s: %s hücre", g["name"], cells)
        except client.AuthError as e:
            msg = str(e) + (f" ({e.link})" if e.link else "")
            record(conn, g, "hata", error=msg)
            log.error("%s", msg)
            refused[host] = msg                     # aynı sunucu bu turda bir daha denenmez
        except Exception as e:  # noqa: BLE001
            record(conn, g, "hata", error=f"{type(e).__name__}: {e}")
            log.warning("%s alınamadı: %s", g["name"], redact(e))
        finally:
            if path and os.path.exists(path):
                os.unlink(path)
    conn.execute("DELETE FROM ntl_night WHERE night < current_date - %s::int", (config.NTL_KEEP_DAYS,))
    return {"found": len(found), "todo": len(jobs), "tried": n_try, "ok": n_ok, "refused": list(refused)}


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s ntl %(message)s")
    install_log_redaction()
    if not client.enabled():
        log.info("EARTHDATA_TOKEN yok: gece ışığı katmanı kapalı. .env dosyasına ekleyip yeniden başlatın.")
        while True:
            time.sleep(3600)
    log.info("ürünler: %s, aralık %s sn", ",".join(config.NTL_PRODUCTS), config.NTL_INTERVAL_S)
    try:   # yeniden başlatma (sürüm güncellemesi, yeni jeton, lisans onayı) sonrası hatalı dosyalar hemen yeniden denenir
        with psycopg.connect(config.ADMIN_DATABASE_URL, autocommit=True) as conn:
            conn.execute("DELETE FROM ntl_granule WHERE status <> 'ok'")
    except Exception as e:  # noqa: BLE001
        log.warning("hata kayıtları temizlenemedi: %s", redact(e))
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                log.info("tur: %s", cycle(conn))
        except Exception as e:  # noqa: BLE001
            log.warning("tur başarısız: %s", redact(e))
        time.sleep(config.NTL_INTERVAL_S)


if __name__ == "__main__":
    main()
