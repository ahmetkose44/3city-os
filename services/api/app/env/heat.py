"""Landsat 8-9 termal bant (B10, parlaklık sıcaklığı) ile yaz ısı adası: mahalle hücresi başına ortalama ve en yüksek.

CDSE'de Landsat yalnız Seviye-1'dir: B10 atmosfer üstü parlaklık sıcaklığıdır, gerçek yüzey sıcaklığından birkaç
derece sapar ama mahalleler arası sıralama (hangisi daha sıcak) için yeterlidir. Bulut ve gölge BQA ile maskelenir.
"""
from __future__ import annotations

import json
import logging
from datetime import date

from . import cdse

log = logging.getLogger("env")

EVAL = """//VERSION=3
function setup() { return { input: [{ bands: ["B10", "BQA", "dataMask"], units: ["BRIGHTNESS_TEMPERATURE", "DN", "DN"] }],
  output: [{ id: "default", bands: 1, sampleType: "FLOAT32" }, { id: "dataMask", bands: 1 }], mosaicking: "ORBIT" }; }
// Yaz boyunca bulutsuz geçişlerin ortalaması (tek sahne değil)
function evaluatePixel(samples) {
  var sum = 0, n = 0;
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (s.dataMask != 1) continue;
    var q = decodeL8C2Qa(s.BQA);
    if (q.cloud == 1 || q.cloudShadow == 1 || q.cirrus == 1 || q.dilatedCloud == 1 || q.snow == 1) continue;
    sum += s.B10 - 273.15; n++;
  }
  return { default: [n ? sum / n : 0], dataMask: [n ? 1 : 0] };
}"""


def summer(year: int) -> tuple[str, str, str]:
    """Haziran başı – eylül başı (en sıcak dönem)."""
    return f"{year}-yaz", f"{year}-06-01T00:00:00Z", f"{year}-09-01T00:00:00Z"


def latest_summer(today: date | None = None) -> int:
    t = today or date.today()
    return t.year if t.month >= 9 else t.year - 1


def missing(conn, year: int) -> int:
    period = summer(year)[0]
    return conn.execute("SELECT count(*) AS n FROM grid_cell g WHERE NOT EXISTS "
                        "(SELECT 1 FROM heat_lst h WHERE h.cell_id = g.id AND h.period = %s)", (period,)).fetchone()["n"]


def run(conn, year: int, force: bool = False) -> dict:
    period, start, end = summer(year)
    # alınmış hücreler (bulutsuz örneği hiç olmayanlar da: tekrar tekrar sorulmaz)
    done = {r["cell_id"] for r in conn.execute("SELECT cell_id FROM heat_lst WHERE period=%s", (period,)).fetchall()}
    cells = [c for c in conn.execute("SELECT id, ST_AsGeoJSON(geom) AS g FROM grid_cell ORDER BY id").fetchall()
             if force or c["id"] not in done]
    ok = err = 0
    for c in cells:
        if not cdse.take(conn, "landsat"):
            return {"period": period, "cells": len(cells), "ok": ok, "err": err, "stopped": "aylık CDSE bütçesi doldu"}
        req = cdse.body(json.loads(c["g"]), {"type": "landsat-ot-l1", "dataFilter": {"maxCloudCoverage": 40}},
                        EVAL, start, end, "P92D", 0.0006)       # ≈ 60 m (termal bant 100 m çekilir)
        try:
            rows = cdse.statistics(req)
            cdse.add_pu(conn, "landsat", cdse.PU_LAST["spent"])
        except (cdse.QuotaExceeded, cdse.RateLimited):
            raise
        except Exception as e:  # noqa: BLE001
            cdse.note(conn, "landsat", f"{type(e).__name__}: {e}")
            err += 1
            if err >= 3 and not ok:
                break
            continue
        r = rows[0] if rows else {"mean": None, "max": None, "samples": 0, "nodata": 0}
        conn.execute("""INSERT INTO heat_lst (period, cell_id, mean_c, max_c, samples, nodata) VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (period, cell_id) DO UPDATE SET mean_c=EXCLUDED.mean_c, max_c=EXCLUDED.max_c,
                        samples=EXCLUDED.samples, nodata=EXCLUDED.nodata, fetched_at=now()""",
                     (period, c["id"], r["mean"], r["max"], r["samples"], r["nodata"]))
        ok += 1
        if ok % 20 == 0:
            log.info("ısı adası %s: %s/%s hücre", period, ok, len(cells))
    if ok:
        cdse.note(conn, "landsat", None)
    return {"period": period, "cells": len(cells), "ok": ok, "err": err}
