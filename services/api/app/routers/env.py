"""Ücretsiz çevre kaynakları: hava tahmini ve belediye uyarıları, Sentinel-5P hava kirliliği, Landsat ısı adası."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from statistics import median

from fastapi import APIRouter

from .. import config
from ..env import cdse, weather
from .common import Ident, Identity, feature_collection, tenant_tx

router = APIRouter(tags=["çevre"])
UMOL = 1e6        # mol/m² → µmol/m²


@router.get("/api/v1/env/status")
def status(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        q = c.execute("""SELECT product, used, budget, last_error FROM api_quota WHERE provider='cdse'
                         AND month = date_trunc('month', now())::date""").fetchall()
        w = c.execute("SELECT max(fetched_at) AS last FROM weather_forecast").fetchone()
        pu = cdse.pu_used(c)
    return {"weather": {"enabled": config.OPENMETEO_ENABLED, "last": w["last"],
                        "licence": "ticari" if config.OPENMETEO_API_KEY else "ücretsiz (ticari olmayan)"},
            "cdse": {"enabled": cdse.enabled(), "budget": config.CDSE_BUDGET, "used": sum(r["used"] for r in q),
                     "pu_used": round(pu, 1), "pu_budget": config.CDSE_PU_BUDGET,
                     "errors": {r["product"]: r["last_error"] for r in q if r["last_error"]}}}


@router.get("/api/v1/env/weather")
def forecast(me: Identity = Ident):
    """Nokta başına önümüzdeki 72 saat (3 saatlik adım) ve 24 saatlik belediye uyarıları."""
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""SELECT point_id, ts, temp_c, precip_mm, snow_cm, gust_kmh, wind_kmh, code, fetched_at
                            FROM weather_forecast WHERE ts >= date_trunc('hour', now()) AND ts < now() + interval '72 hours'
                            ORDER BY point_id, ts""").fetchall()
    by = defaultdict(list)
    for r in rows:
        by[r["point_id"]].append(r)
    points, warnings = [], []
    for p in config.WEATHER_POINTS:
        h = by.get(p["id"], [])
        if not h:
            continue
        w24 = weather.assess(h[:24])
        for w in w24:
            warnings.append({**w, "point": p["name"], "point_id": p["id"]})
        days = defaultdict(list)
        for r in h:
            days[(r["ts"].hour + 3) // 24 + r["ts"].toordinal()].append(r)   # TSİ günü
        points.append({**p, "fetched_at": h[0]["fetched_at"], "warnings": w24,
                       "now": {k: h[0][k] for k in ("temp_c", "precip_mm", "snow_cm", "gust_kmh", "code")},
                       "hours": [{k: r[k] for k in ("ts", "temp_c", "precip_mm", "snow_cm", "gust_kmh", "code")} for r in h[::3]],
                       "days": [{"date": date.fromordinal(d).isoformat(),
                                 "tmin": min(x["temp_c"] for x in v if x["temp_c"] is not None),
                                 "tmax": max(x["temp_c"] for x in v if x["temp_c"] is not None),
                                 "snow_cm": round(sum(x["snow_cm"] or 0 for x in v), 1),
                                 "precip_mm": round(sum(x["precip_mm"] or 0 for x in v), 1),
                                 "gust_kmh": max(x["gust_kmh"] or 0 for x in v)} for d, v in sorted(days.items())]})
    order = {"alert": 0, "watch": 1}
    warnings.sort(key=lambda w: (order[w["level"]], w["at"]))
    return {"points": points, "warnings": warnings, "rules": weather.RULES,
            "source": "Open-Meteo (ECMWF ve ulusal modeller), CC BY 4.0"}


@router.get("/api/v1/env/air")
def air(gas: str = "NO2", me: Identity = Ident):
    """Sentinel-5P bölgeleri: son geçerli günün değeri ve son 30 günün ortancasına oranı. GeoJSON + kent serisi."""
    gas = "SO2" if gas.upper() == "SO2" else "NO2"
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""SELECT day, zone_id, mean FROM air_s5p WHERE gas=%s AND mean IS NOT NULL
                            AND day > current_date - 45 ORDER BY day""", (gas,)).fetchall()
        zones = c.execute("SELECT id, ST_AsGeoJSON(geom, 4)::json AS geom FROM air_zone").fetchall()
        cov = c.execute("""SELECT count(*) AS asked, count(mean) AS valued, count(DISTINCT day) FILTER (WHERE mean IS NOT NULL) AS days,
                                  count(DISTINCT day) AS days_asked
                           FROM air_s5p WHERE gas=%s AND day > current_date - 30""", (gas,)).fetchone()
    by = defaultdict(list)
    for r in rows:
        by[r["zone_id"]].append(r)
    last_day = max((r["day"] for r in rows), default=None)
    for z in zones:
        h = by.get(z["id"], [])
        cur = next((r for r in reversed(h) if r["day"] == last_day), None)
        base = [r["mean"] for r in h if r["day"] != last_day][-30:]
        b = median(base) if len(base) >= 5 else None
        z.update(value=round(cur["mean"] * UMOL, 1) if cur else None, baseline=round(b * UMOL, 1) if b else None,
                 ratio=round(cur["mean"] / b, 2) if cur and b and b > 0 else None)
    series = defaultdict(list)
    for r in rows:
        series[r["day"]].append(r["mean"])
    return {"gas": gas, "day": last_day, "unit": "µmol/m²",
            "zones": feature_collection(zones),
            "coverage": {"asked": cov["asked"], "valued": cov["valued"], "days": cov["days"], "days_asked": cov["days_asked"],
                         "pct": round(100 * cov["valued"] / cov["asked"]) if cov["asked"] else None},
            "series": [{"day": d, "mean": round(sum(v) / len(v) * UMOL, 1), "zones": len(v)} for d, v in sorted(series.items())],
            "note": "Sentinel-5P TROPOMI troposferik kolon, ≈ 5 km çözünürlük, geçiş ≈ 13:30. Bulut, kar ve düşük kaliteli ölçümler elenir (NO₂ kalite ≥ 0,75, SO₂ ≥ 0,5); "
                    "kışın kar örtüsü ve bulut yüzünden boş gün çok olur, ölçüm olan günler güvenilirdir."}


@router.get("/api/v1/env/heat")
def heat(me: Identity = Ident):
    """En son yaz bileşimi: mahalle başına ortalama parlaklık sıcaklığı ve kent ortalamasından farkı."""
    with tenant_tx(me.tenant) as c:
        period = c.execute("SELECT max(period) AS p FROM heat_lst WHERE mean_c IS NOT NULL").fetchone()["p"]
        rows = c.execute("""SELECT g.id, coalesce(g.name, nb.name) AS name, g.tenant_id, h.mean_c, h.max_c,
                                   ST_AsGeoJSON(g.geom, 5)::json AS geom, ST_X(ST_Centroid(g.geom)) AS lon, ST_Y(ST_Centroid(g.geom)) AS lat
                            FROM grid_cell g LEFT JOIN neighborhood nb ON nb.id = g.neighborhood_id
                            LEFT JOIN heat_lst h ON h.cell_id = g.id AND h.period = %s""", (period,)).fetchall()
    vals = [r["mean_c"] for r in rows if r["mean_c"] is not None]
    city = round(sum(vals) / len(vals), 1) if vals else None
    for r in rows:
        r["anomaly"] = round(r["mean_c"] - city, 1) if r["mean_c"] is not None and city is not None else None
        r["mean_c"] = round(r["mean_c"], 1) if r["mean_c"] is not None else None
    ranked = sorted((r for r in rows if r["anomaly"] is not None), key=lambda r: -r["anomaly"])
    lean = lambda r: {k: r[k] for k in ("id", "name", "tenant_id", "mean_c", "anomaly", "lon", "lat")}  # noqa: E731
    return {"period": period, "city_mean_c": city, "measured": len(vals), "total": len(rows), "cells": feature_collection([{k: v for k, v in r.items() if k not in ("lon", "lat")} for r in rows]),
            "hottest": [lean(r) for r in ranked[:10]], "coolest": [lean(r) for r in ranked[-5:][::-1]],
            "note": "Landsat 8-9 termal bant (parlaklık sıcaklığı), haziran-ağustos bulutsuz geçişlerin ortalaması. "
                    "Mutlak değer yüzey sıcaklığından birkaç derece sapabilir; mahalleler arası fark güvenilirdir."}
