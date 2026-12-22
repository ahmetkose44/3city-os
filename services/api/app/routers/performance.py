"""Mahalle performans puanı (Pekin 12345 modeli).

Pekin, tek şikâyet hattına (12345) gelen her kaydın "yanıt, çözüm, memnuniyet" sonuçlarıyla mahalle ve sokak
yönetimlerini her ay sıralar. Burada aynı mantık: son N gün, mahalle başına
  - SLA içinde çözülen pay (%35)
  - çözüm hızı: çözüm süresinin hedef süreye oranının medyanı (%25)
  - ilk yanıt: kayıttan ekip atamasına kadar geçen sürenin medyanı (%15)
  - vatandaş puanı 1-5 (%15)
  - yeniden açılmayan pay (%10)
En az MIN_N kayıt yoksa puan verilmez. Kayıtlar mahalleye göre toplanır; su ve kanal gibi Büyükşehir işleri de mahallenin
puanına girer (vatandaş açısından hizmet tek). İlçe kullanıcısı yalnız kendi mahallelerini görür.
"""
from statistics import median

from fastapi import APIRouter, Query

from .common import Ident, Identity, tenant_tx
from .complaints import CATEGORIES
from .. import config

router = APIRouter(prefix="/api/v1/performance", tags=["performance"])
MIN_N = 5
WEIGHTS = {"sla": 0.35, "speed": 0.25, "response": 0.15, "rating": 0.15, "reopen": 0.10}
RESPONSE_TARGET_MIN = 120


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def score(rows: list[dict]) -> dict:
    """rows: bir mahallenin kayıtları (created_at, assigned_at, resolved_at, sla_h, rating, reopen_count). Saf fonksiyon."""
    n = len(rows)
    done = [r for r in rows if r["resolve_h"] is not None]
    out = {"n": n, "resolved": len(done)}
    if n < MIN_N or not done:
        return {**out, "score": None}
    sla = sum(1 for r in done if r["resolve_h"] <= r["sla_h"]) / len(done)
    ratio = median(r["resolve_h"] / max(r["sla_h"], 0.5) for r in done)
    resp_list = [r["assign_min"] for r in rows if r["assign_min"] is not None]
    resp = median(resp_list) if resp_list else None
    ratings = [r["rating"] for r in rows if r["rating"]]
    reopen = sum(1 for r in rows if r["reopen_count"]) / n
    parts = {
        "sla": sla,
        "speed": clamp(1 - ratio / 2),               # hedefte bitti = 0,5; hedefin iki katı = 0
        "response": clamp(1 - resp / RESPONSE_TARGET_MIN) if resp is not None else 0.5,
        "rating": (sum(ratings) / len(ratings) - 1) / 4 if ratings else 0.6,
        "reopen": 1 - reopen,
    }
    s = 100 * sum(WEIGHTS[k] * v for k, v in parts.items())
    return {**out, "score": round(s), "sla_pct": round(100 * sla), "resolve_median_h": round(median(r["resolve_h"] for r in done), 1),
            "response_median_min": round(resp) if resp is not None else None,
            "rating": round(sum(ratings) / len(ratings), 2) if ratings else None, "ratings": len(ratings),
            "reopen_pct": round(100 * reopen), "parts": {k: round(v, 2) for k, v in parts.items()}}


ROWS = """
  SELECT k.neighborhood_id AS nb, k.category, k.team_id,
         extract(epoch FROM k.assigned_at - k.created_at) / 60 AS assign_min,
         extract(epoch FROM k.resolved_at - k.created_at) / 3600 AS resolve_h,
         extract(epoch FROM k.sla_due - k.created_at) / 3600 AS sla_h,
         k.citizen_rating AS rating, k.reopen_count, (k.created_at >= now() - make_interval(days => %(d)s)) AS cur
  FROM complaint k WHERE k.neighborhood_id IS NOT NULL AND k.status <> 'rejected'
    AND k.created_at >= now() - make_interval(days => %(d)s * 2) AND k.category <> 'sosyal_ziyaret'"""


def _load(days: int):
    with tenant_tx(config.METRO) as c:   # toplulaştırılmış: tüm kurumların kayıtları mahalleye göre
        rows = c.execute(ROWS, {"d": days}).fetchall()
        nbs = c.execute("SELECT id, name, tenant_id, population FROM neighborhood").fetchall()
    for r in rows:
        for k in ("assign_min", "resolve_h", "sla_h"):
            r[k] = float(r[k]) if r[k] is not None else None
    return rows, nbs


def neighborhood_scores(days: int, tenant: str | None = None) -> list[dict]:
    rows, nbs = _load(days)
    by: dict[str, list] = {}
    prev: dict[str, list] = {}
    for r in rows:
        (by if r["cur"] else prev).setdefault(r["nb"], []).append(r)
    out = []
    for nb in nbs:
        if tenant and tenant != config.METRO and nb["tenant_id"] != tenant:
            continue
        s = score(by.get(nb["id"], []))
        p = score(prev.get(nb["id"], []))
        cats: dict[str, int] = {}
        for r in by.get(nb["id"], []):
            cats[r["category"]] = cats.get(r["category"], 0) + 1
        top = max(cats, key=cats.get) if cats else None
        out.append({"id": nb["id"], "name": nb["name"], "tenant_id": nb["tenant_id"], "population": nb["population"], **s,
                    "per_1000": round(1000 * s["n"] / nb["population"], 1) if nb["population"] else None,
                    "trend": (s["score"] - p["score"]) if s["score"] is not None and p["score"] is not None else None,
                    "top_category": CATEGORIES[top][0] if top in CATEGORIES else None})
    ranked = sorted((o for o in out if o["score"] is not None), key=lambda o: -o["score"])
    for i, o in enumerate(ranked, 1):
        o["rank"] = i
    return sorted(out, key=lambda o: (o.get("rank") is None, o.get("rank") or 0, o["name"]))


@router.get("/neighborhoods")
def neighborhoods(days: int = Query(30, ge=7, le=90), me: Identity = Ident):
    L = neighborhood_scores(days, me.tenant)
    scored = [o for o in L if o["score"] is not None]
    return {"days": days, "weights": WEIGHTS, "min_n": MIN_N, "neighborhoods": L,
            "values": {o["id"]: o["score"] for o in scored},
            "city": {"score": round(sum(o["score"] for o in scored) / len(scored)) if scored else None,
                     "complaints": sum(o["n"] for o in L), "scored": len(scored), "unscored": len(L) - len(scored)},
            "note": "Puan kayıtların gerçek akışından hesaplanır; bu kurulumda kayıtlar TEMSİLİ."}


@router.get("/units")
def units(days: int = Query(30, ge=7, le=90), me: Identity = Ident):
    rows, _ = _load(days)
    with tenant_tx(me.tenant) as c:
        teams = {t["id"]: t for t in c.execute("SELECT id, name, unit, tenant_id FROM field_team WHERE unit NOT IN ('grid', 'muhtar')").fetchall()}
    by: dict[str, list] = {}
    for r in rows:
        if r["cur"] and r["team_id"] in teams:
            by.setdefault(r["team_id"], []).append(r)
    out = [{**teams[t], **score(L)} for t, L in by.items()]
    return sorted(out, key=lambda o: -(o["score"] if o["score"] is not None else -1))
