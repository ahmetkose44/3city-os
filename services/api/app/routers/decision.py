"""Karar destek modelleri API'si. Hesaplar app/domain/decision.py içinde; burada veriler toplanır."""
import math

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..domain import decision as D
from ..domain import water
from .common import Ident, Identity, tenant_tx
from .complaints import CATEGORIES
from .water import dma_rows

router = APIRouter(prefix="/api/v1/decision", tags=["decision-support"])


class Weights(BaseModel):
    sev: float = Field(8, ge=0, le=10)
    pop: float = Field(5, ge=0, le=10)
    svi: float = Field(6, ge=0, le=10)
    sla: float = Field(7, ge=0, le=10)
    dup: float = Field(4, ge=0, le=10)


NB_SQL = """SELECT n.id, n.name, n.population,
    coalesce((SELECT sum(male+female) FROM nb_demography d WHERE d.neighborhood_id=n.id AND age_band IN ('65-79','80+')),0)::float AS elderly,
    coalesce(s.disabled,0)::float AS disabled, coalesce(s.elderly_alone,0)::float AS elderly_alone, coalesce(s.care_dependent,0)::float AS care
  FROM neighborhood n LEFT JOIN nb_social s ON s.neighborhood_id=n.id WHERE n.population > 0"""


def vulnerability(nb: dict) -> float:
    """Kırılganlık 0-1: yaşlı oranı, engelli oranı, yalnız yaşayan yaşlı ve bakıma muhtaç yoğunluğu (TEMSİLİ ağırlıklar)."""
    p = nb["population"] or 1
    return min(1.0, 0.35 * min(1, (nb["elderly"] / p) / 0.16) + 0.25 * min(1, (nb["disabled"] / p) / 0.08)
               + 0.25 * min(1, (nb["elderly_alone"] / p * 1000) / 25) + 0.15 * min(1, (nb["care"] / p * 1000) / 12))


@router.post("/priority")
def priority(w: Weights, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        nbs = {r["id"]: dict(r) for r in c.execute(NB_SQL).fetchall()}
        cmp = c.execute("""SELECT k.id, k.category, k.priority, k.channel, k.neighborhood_id, n.name AS nb_name,
                 (extract(epoch FROM now()-k.created_at)/3600)::float AS age_h,
                 (extract(epoch FROM k.sla_due-k.created_at)/3600)::float AS sla_h,
                 (SELECT count(*) FROM complaint x WHERE x.id<>k.id AND x.category=k.category AND x.neighborhood_id=k.neighborhood_id
                    AND x.status NOT IN ('resolved','rejected')) AS dup
               FROM complaint k LEFT JOIN neighborhood n ON n.id=k.neighborhood_id
               WHERE k.status NOT IN ('resolved','rejected')""").fetchall()
        inc = c.execute("""SELECT i.id, i.title, i.severity, i.neighborhood_id, n.name AS nb_name,
                 (extract(epoch FROM now()-i.opened_at)/60)::float AS age_min FROM incident i
                 LEFT JOIN neighborhood n ON n.id=i.neighborhood_id WHERE i.state <> 'closed'""").fetchall()
    maxpop = max((n["population"] for n in nbs.values()), default=1)
    items = []
    for k in cmp:
        nb = nbs.get(k["neighborhood_id"])
        f = {"sev": (k["priority"] + 1) / 4, "pop": math.sqrt(nb["population"] / maxpop) * 0.6 if nb else 0.2,
             "svi": vulnerability(nb) if nb else 0.3, "sla": min(1.5, k["age_h"] / max(1, k["sla_h"])) / 1.5,
             "dup": min(1, k["dup"] / 3)}
        s, parts = D.priority_score(f, w.model_dump())
        items.append({"id": k["id"], "kind": "complaint", "title": f"{CATEGORIES.get(k['category'], (k['category'],))[0]} · "
                      f"{k['nb_name'] or 'konum yok'}", "source": k["channel"], "score": s, "parts": parts})
    for i in inc:
        nb = nbs.get(i["neighborhood_id"])
        f = {"sev": i["severity"] / 4, "pop": math.sqrt(nb["population"] / maxpop) if nb else 0.4,
             "svi": vulnerability(nb) if nb else 0.3, "sla": min(1, i["age_min"] / 60), "dup": 0}
        s, parts = D.priority_score(f, w.model_dump())
        items.append({"id": i["id"], "kind": "incident", "title": f"{i['title']} · {i['nb_name'] or ''}", "source": "Olay",
                      "score": s, "parts": parts})
    items.sort(key=lambda x: -x["score"])
    return {"items": items[:40], "total": len(items), "factors": D.PRIORITY_FACTORS, "weights": w.model_dump(),
            "method": "Ölçütler 0-1'e ölçeklenir, ağırlıkla çarpılıp 0-100 puana çevrilir; her bileşen görünür."}


@router.get("/capacity")
def capacity(scenario: str = Query("normal", pattern="^(normal|kar|bayram)$"), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        teams = c.execute("SELECT unit, count(*) AS n FROM field_team WHERE unit NOT IN ('grid', 'muhtar') GROUP BY 1").fetchall()
        jobs = c.execute("SELECT category, count(*) AS n FROM complaint WHERE created_at > now() - interval '24 hours' GROUP BY 1").fetchall()
    units = {t["unit"]: {"teams": t["n"], "jobs_24h": 0} for t in teams if t["unit"] in D.JOB_HOURS}
    for j in jobs:
        u = CATEGORIES.get(j["category"], (None, "fen"))[1]
        if u in units:
            units[u]["jobs_24h"] += j["n"]
    out = D.capacity(units, scenario)
    out["scenarios"] = {k: v[0] for k, v in D.SCENARIOS.items()}
    out["method"] = (f"İş yükü = son 24 saatteki ihbar × birim iş süresi + ekip başına {D.ROUTINE_H_PER_TEAM} sa rutin, "
                     f"senaryo çarpanıyla. Kapasite = ekip × {D.SHIFTS} vardiya × {D.SHIFT_H} sa × %{D.UTIL * 100:.0f} verim.")
    return out


class WaterIn(BaseModel):
    budget_m_tl: float = Field(10, ge=0, le=200)
    unit_tl: float = Field(D.WATER_UNIT_TL, gt=0, le=200)


@router.post("/water-loss")
def water_loss(body: WaterIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = dma_rows(c)
    dmas = []
    for r in rows:
        if r["mnf"] is None:
            continue
        p = r["props"]
        bal = water.night_balance(r["mnf"], p["connections"], r["inflow_avg"] * 24)
        dmas.append({"id": r["id"], "name": r["name"], "leak_m3_h": bal.leak_m3_h, "apparent_m3_h": r["inflow_avg"] * 0.035,
                     "pressure_bar": r["pressure_avg"], "new_network": p["new_network_ebrd"], "inflow_m3_h": r["inflow_avg"]})
    out = D.water_package(dmas, body.budget_m_tl, body.unit_tl)
    out["method"] = ("Fiziki kayıp gece minimum debisinden (MNF); basınç etkisi FAVAD N1=1,15; kaçak tespiti %22, hat "
                     "yenileme %60 azaltım; sayaç yenileme görünür kaybın yarısı. Paket: bütçeye sığan en hızlı geri dönenler.")
    return out


class EnergyIn(BaseModel):
    led_pct: float = Field(40, ge=0, le=100)
    pump_shift_pct: float = Field(0, ge=0, le=60)
    ges_mw: float = Field(2, ge=0, le=20)


@router.post("/energy")
def energy(body: EnergyIn, me: Identity = Ident):
    out = D.energy(body.led_pct, body.pump_shift_pct, body.ges_mw)
    out["method"] = ("Yükler: su pompaları, sokak aydınlatması, hizmet binaları, trambüs; GES üretimi güneş eğrisiyle. "
                     "Pompa kaydırma sınırı depo hacmidir (Kent işletmesi ekranı). Gerçek veri: EDAŞ saatlik sayaç, MASKİ SCADA.")
    return out


@router.get("/service-time")
def service_time(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""SELECT category,
                 (extract(epoch FROM assigned_at-created_at)/3600)::float AS a, (extract(epoch FROM started_at-assigned_at)/3600)::float AS y,
                 (extract(epoch FROM resolved_at-started_at)/3600)::float AS s
               FROM complaint WHERE resolved_at > now() - interval '30 days'
                 AND assigned_at IS NOT NULL AND started_at IS NOT NULL""").fetchall()
    real: dict[str, list] = {}
    for r in rows:
        real.setdefault(r["category"], []).append((max(0, r["a"]), max(0, r["y"]), max(0, r["s"])))
    stats = D.service_stats(CATEGORIES, real)
    total = sum(s["count"] for s in stats) or 1
    worst = stats[0] if stats else None
    stage, advice = D.bottleneck(worst) if worst else (None, None)
    return {"rows": stats, "total": total, "sla_met_pct": round(sum(s["sla_met_pct"] * s["count"] for s in stats) / total, 1),
            "worst": worst and worst["name"], "bottleneck": stage, "advice": worst and f"{worst['name']}: en uzun aşama "
            f"\"{stage}\". {advice}", "method": "Son 30 günde kapanan işler: atama bekleme, yol, sahada çözüm. 20'den az gerçek "
            "kayıt olan kategoride TEMSİLİ geçmiş gösterilir (mock=true)."}
