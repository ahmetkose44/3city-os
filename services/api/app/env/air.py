"""Sentinel-5P (TROPOMI) troposferik NO₂ ve SO₂: kent üzerinde 0,1°'lik bölgelerde günlük ortalama.

Uydu pikseli ≈ 5,5 × 3,5 km ve geçiş öğleden sonra ≈ 13:30'dur. Sonuç sokak değil semt ölçeğindedir; bakanlık
istasyonlarının arasını doldurmak ve kış kömür dumanı gibi geniş örüntüleri görmek içindir.
"""
from __future__ import annotations

import json
import logging
from datetime import date, timedelta

from . import cdse

log = logging.getLogger("env")

STEP = 0.1
GASES = {"NO2": "NO2", "SO2": "SO2"}
# Kalite eşiği (qa_value × 100): NO₂ için ESA önerisi 75 (bulut, kar ve buzu eler); SO₂ 50.
# Zaman filtresi yok: hızlı (NRTI) ve sonradan işlenen (OFFL) ürünler birlikte kullanılır, boş gün azalır.
MIN_QA = {"NO2": 75, "SO2": 50}

EVAL = """//VERSION=3
function setup() { return { input: [{ bands: ["%(band)s", "dataMask"] }],
  output: [{ id: "default", bands: 1, sampleType: "FLOAT32" }, { id: "dataMask", bands: 1 }] }; }
function evaluatePixel(s) { return { default: [s.%(band)s], dataMask: [s.dataMask] }; }"""


def ensure_zones(conn) -> int:
    n = conn.execute("SELECT count(*) AS n FROM air_zone").fetchone()["n"]
    if n:
        return n
    conn.execute("""
      INSERT INTO air_zone (id, geom)
      SELECT format('Z%%s_%%s', round(x*10)::int, round(y*10)::int), ST_MakeEnvelope(x, y, x + %(s)s, y + %(s)s, 4326)
      FROM (SELECT ST_Extent(geom) e FROM grid_cell) b,
           LATERAL (SELECT gx::float8 AS x FROM generate_series((floor(ST_XMin(b.e)*10)/10)::numeric, ST_XMax(b.e)::numeric, %(s)s::numeric) gx) xs,
           LATERAL (SELECT gy::float8 AS y FROM generate_series((floor(ST_YMin(b.e)*10)/10)::numeric, ST_YMax(b.e)::numeric, %(s)s::numeric) gy) ys
      WHERE EXISTS (SELECT 1 FROM grid_cell g WHERE ST_Intersects(g.geom, ST_MakeEnvelope(x, y, x + %(s)s, y + %(s)s, 4326)))
      ON CONFLICT DO NOTHING""", {"s": STEP})
    return conn.execute("SELECT count(*) AS n FROM air_zone").fetchone()["n"]


def run(conn, gas: str, days: int) -> dict:
    """Son `days` günün günlük ortalamalarını her bölge için tek istekle alır."""
    zones = conn.execute("SELECT id, ST_AsGeoJSON(geom) AS g FROM air_zone ORDER BY id").fetchall()
    end = date.today() + timedelta(days=1)
    start = end - timedelta(days=days)
    ok = err = 0
    for z in zones:
        if not cdse.take(conn, "s5p"):
            return {"zones": len(zones), "ok": ok, "err": err, "stopped": "aylık CDSE bütçesi doldu"}
        req = cdse.body(json.loads(z["g"]), {"type": "sentinel-5p-l2", "dataFilter": {"minQa": MIN_QA[gas]}},
                        EVAL % {"band": GASES[gas]}, f"{start}T00:00:00Z", f"{end}T00:00:00Z", "P1D", 0.02)
        try:
            rows = cdse.statistics(req)
            cdse.add_pu(conn, "s5p", cdse.PU_LAST["spent"])
        except (cdse.QuotaExceeded, cdse.RateLimited):
            raise
        except Exception as e:  # noqa: BLE001
            cdse.note(conn, "s5p", f"{type(e).__name__}: {e}")
            err += 1
            if err >= 3 and not ok:
                break
            continue
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO air_s5p (day, zone_id, gas, mean, samples, nodata) VALUES (%s,%s,%s,%s,%s,%s)
                               ON CONFLICT (day, zone_id, gas) DO UPDATE SET mean=EXCLUDED.mean, samples=EXCLUDED.samples,
                               nodata=EXCLUDED.nodata""",
                            [(r["from"], z["id"], gas, r["mean"], r["samples"], r["nodata"]) for r in rows])
        ok += 1
        if ok % 10 == 0:
            log.info("%s: %s/%s bölge", gas, ok, len(zones))
    if ok:
        cdse.note(conn, "s5p", None)
    return {"zones": len(zones), "ok": ok, "err": err}
