"""Su modülü: DMA dengesi, MNF, kaçak adayları, basınç senaryosu."""
import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import city, config
from ..domain import water
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/water", tags=["water"])


def dma_rows(c):
    return c.execute("""
        SELECT a.id, a.name, a.props, a.district_code, ST_X(a.geom) AS lon, ST_Y(a.geom) AS lat,
          (SELECT min(v) FROM (SELECT avg(value) AS v FROM observation o
              WHERE o.entity_id=a.id AND o.attr='flow' AND o.ts > now() - interval '24 hours'
                AND extract(hour FROM o.ts AT TIME ZONE %(tz)s) BETWEEN 2 AND 4
              GROUP BY time_bucket('15 minutes', o.ts)) m) AS mnf,
          (SELECT avg(value) FROM observation o WHERE o.entity_id=a.id AND o.attr='flow'
              AND o.ts > now() - interval '24 hours') AS inflow_avg,
          (SELECT avg(value) FROM observation o WHERE o.entity_id=a.id AND o.attr='pressure'
              AND o.ts > now() - interval '24 hours') AS pressure_avg
        FROM asset a WHERE a.type='WaterNetwork' ORDER BY a.id""", {"tz": city.CITY["timezone"]}).fetchall()


@router.get("/dmas")
def dmas(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = dma_rows(c)
    out = []
    for r in rows:
        p = r["props"]
        if r["mnf"] is None:
            continue
        bal = water.night_balance(r["mnf"], p["connections"], r["inflow_avg"] * 24)
        out.append({
            "id": r["id"], "code": p["code"], "name": r["name"], "lon": r["lon"], "lat": r["lat"],
            "neighborhoods": p["neighborhoods"], "new_network_ebrd": p["new_network_ebrd"],
            "inflow_m3_day": round(bal.inflow_m3_day), "mnf_m3_h": round(bal.mnf_m3_h, 1),
            "legit_night_m3_h": round(bal.legit_night_m3_h, 1), "leak_m3_h": round(bal.leak_m3_h, 1),
            "nrw_pct": round(bal.nrw_pct, 1), "pressure_avg_bar": round(r["pressure_avg"], 2),
            "critical_node_bar": round(r["pressure_avg"] - p["critical_node_offset_bar"], 2),
            "leak_alert": bal.nrw_pct > 25,
            "mock": True,
        })
    return {"dmas": out, "method": "IWA su dengesi, MNF (02:00-04:00), yasal gece tüketimi "
                                   f"{water.LEGIT_NIGHT_L_PER_CONN_H} L/bağlantı/sa"}


class PressureIn(BaseModel):
    dma_id: str
    reduction_bar: float = Field(ge=0.1, le=2.0)


@router.post("/pressure-scenario")
def pressure_scenario(body: PressureIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = {r["id"]: r for r in dma_rows(c)}
        r = rows.get(body.dma_id)
        if not r or r["mnf"] is None:
            raise HTTPException(404, "DMA bulunamadı veya veri yok")
        p = r["props"]
        bal = water.night_balance(r["mnf"], p["connections"], r["inflow_avg"] * 24)
        res = water.pressure_scenario(bal.leak_m3_h, r["pressure_avg"], r["pressure_avg"] - p["critical_node_offset_bar"],
                                      body.reduction_bar, config.WATER_UNIT_COST_TL)
        c.execute("INSERT INTO scenario (tenant_id, kind, params, result, model, created_by) "
                  "VALUES (%s,'pressure',%s::jsonb,%s::jsonb,%s,%s)",
                  (me.tenant, body.model_dump_json(), json.dumps(res), res["model"], me.user))
    return {"dma": p["code"], **res}
