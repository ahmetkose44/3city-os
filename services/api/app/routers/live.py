"""Canlı varlıklar, son ölçümler, zaman serileri ve komuta ekranı göstergeleri."""
from fastapi import APIRouter, Query

from ..domain.air import hki_pm10
from ..domain.traffic import los
from .common import Ident, Identity, feature_collection, tenant_tx

router = APIRouter(prefix="/api/v1", tags=["live"])

LATEST = """
SELECT a.id, a.type, a.name, a.tenant_id, a.district_code, a.props, a.is_mock,
       ST_AsGeoJSON(a.geom, 6) AS geom,
       (SELECT jsonb_object_agg(attr, jsonb_build_object('v', value, 'ts', ts, 'src', source))
          FROM (SELECT DISTINCT ON (attr) attr, value, ts, source FROM observation o
                WHERE o.entity_id = a.id AND o.ts > now() - interval '6 hours' ORDER BY attr, ts DESC) l) AS latest
FROM asset a {where} ORDER BY a.id
"""


def enrich(r: dict) -> dict:
    lt = r.get("latest") or {}
    v = {k: x["v"] for k, x in lt.items()}
    if r["type"] == "AirQualityObserved" and "pm10" in v:
        r["status"] = hki_pm10(v["pm10"])
    elif r["type"] == "TrafficFlowObserved" and "delay" in v:
        g = los(v["delay"])
        r["status"] = {"label": f"LOS {g}", "level": "ok" if g in "ABC" else "warn" if g == "D" else "crit"}
    r["values"] = v
    return r


def assets_for(c, types: list[str] | None = None) -> list[dict]:
    where, params = "", []
    if types:
        where, params = "WHERE a.type = ANY(%s)", [types]
    return [enrich(dict(r)) for r in c.execute(LATEST.format(where=where), params).fetchall()]


@router.get("/assets")
def assets(type: list[str] | None = Query(default=None), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = assets_for(c, type)
    return feature_collection(rows)


@router.get("/timeseries")
def timeseries(entity: str, attr: str, hours: int = Query(24, le=24 * 30), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute(
            "SELECT time_bucket('15 minutes', ts) AS t, avg(value) AS v, min(source) AS src FROM observation "
            "WHERE entity_id=%s AND attr=%s AND ts > now() - make_interval(hours => %s) GROUP BY 1 ORDER BY 1",
            (entity, attr, hours)).fetchall()
    return {"entity": entity, "attr": attr, "points": rows}


@router.get("/kpis")
def kpis(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        all_assets = assets_for(c)
        inc = c.execute("SELECT count(*) FILTER (WHERE state <> 'closed') AS open, "
                        "count(*) FILTER (WHERE state <> 'closed' AND severity >= 3) AS critical FROM incident").fetchone()
        pending = c.execute("SELECT count(*) AS n FROM action_request WHERE status='pending' AND tenant_id=%s",
                            (me.tenant,)).fetchone()["n"]
        pop = c.execute("SELECT coalesce(sum(population),0) AS p FROM neighborhood "
                        "WHERE is_metro(%s) OR tenant_id=%s", (me.tenant, me.tenant)).fetchone()["p"]
        bld = c.execute("SELECT count(*) AS n FROM building WHERE (SELECT is_metro(%s)) OR tenant_id=%s",
                        (me.tenant, me.tenant)).fetchone()["n"]
        quakes = c.execute("SELECT count(*) AS n, max(magnitude) AS mmax, min(source) AS src FROM earthquake_event "
                           "WHERE ts > now() - interval '24 hours'").fetchone()
        cmp = c.execute("SELECT count(*) FILTER (WHERE status NOT IN ('resolved','rejected')) AS open, "
                        "count(*) FILTER (WHERE status NOT IN ('resolved','rejected') AND sla_due < now()) AS overdue "
                        "FROM complaint").fetchone()
        med = c.execute("SELECT count(*) AS n, count(*) FILTER (WHERE sentiment < -0.2) AS neg FROM media_post "
                        "WHERE published_at > now() - interval '24 hours'").fetchone()
    aq = [a for a in all_assets if a["type"] == "AirQualityObserved" and "pm10" in a["values"]]
    worst = max(aq, key=lambda a: a["values"]["pm10"], default=None)
    jn = [a for a in all_assets if a["type"] == "TrafficFlowObserved" and "delay" in a["values"]]
    dmas = [a for a in all_assets if a["type"] == "WaterNetwork" and "flow" in a["values"]]
    return {
        "tenant": me.tenant,
        "population": pop,
        "buildings": bld,
        "incidents_open": inc["open"],
        "incidents_critical": inc["critical"],
        "approvals_pending": pending,
        "air_worst": {"name": worst["name"], "pm10": round(worst["values"]["pm10"]), **worst["status"]} if worst else None,
        "traffic_avg_delay_s": round(sum(a["values"]["delay"] for a in jn) / len(jn), 1) if jn else None,
        "water_inflow_m3_h": round(sum(a["values"]["flow"] for a in dmas)) if dmas else None,
        "quakes_24h": quakes["n"], "quake_max_24h": quakes["mmax"], "quake_source": quakes["src"],
        "complaints_open": cmp["open"], "complaints_overdue": cmp["overdue"],
        "media_24h": med["n"], "media_negative_24h": med["neg"],
        "mock": True,
    }
