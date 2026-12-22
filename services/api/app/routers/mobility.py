"""Hava ve trafik modülü: istasyonlar, kavşak hizmet düzeyi, uyarlanabilir sinyal faydası."""
from fastapi import APIRouter

from .. import config
from ..domain import traffic
from ..domain.air import PM10_BANDS
from .common import Ident, Identity, tenant_tx
from .live import assets_for

router = APIRouter(prefix="/api/v1/mobility", tags=["mobility-air"])


@router.get("/air")
def air(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        st = assets_for(c, ["AirQualityObserved"])
    return {"stations": [{k: s[k] for k in ("id", "name", "values", "status", "is_mock")} for s in st],
            "bands": [{"max": b[0] if b[0] != float("inf") else None, "label": b[1]} for b in PM10_BANDS],
            "source": "Ulusal HKİ PM10 eşikleri; ölçümler TEMSİLİ (Çevre Bakanlığı SİM entegrasyonu bekleniyor)"}


@router.get("/junctions")
def junctions(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        jn = assets_for(c, ["TrafficFlowObserved"])
        s = c.execute("SELECT value FROM control_setting WHERE key='signal_plan:adaptive'").fetchone()
    adaptive = bool(s and s["value"].get("on"))
    out = []
    for j in jn:
        v = j["values"]
        if "delay" not in v:
            continue
        base_delay = v["delay"] / (1 - traffic.ADAPTIVE_DELAY_REDUCTION) if adaptive else v["delay"]
        out.append({"id": j["id"], "name": j["name"], "volume_veh_h": round(v["volume"]), "delay_s": round(v["delay"], 1),
                    "los": traffic.los(v["delay"]),
                    "adaptive_benefit": traffic.adaptive_benefit(v["volume"], base_delay, config.VALUE_OF_TIME_TL_H)})
    total = {k: sum(o["adaptive_benefit"][k] for o in out) for k in ("tl_saved_year", "co2_t_saved_year", "veh_hours_saved_year")}
    return {"adaptive_on": adaptive, "junctions": out, "adaptive_total": total,
            "model": f"HCM LOS; uyarlanabilir plan gecikme azaltımı %{traffic.ADAPTIVE_DELAY_REDUCTION * 100:.0f} "
                     f"(TEMSİLİ, SUMO ile kalibre edilecek); zaman değeri {config.VALUE_OF_TIME_TL_H} TL/araç-sa"}
