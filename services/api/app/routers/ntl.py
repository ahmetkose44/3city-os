"""NASA Black Marble gece ışığı: mahalle hücrelerinde olası elektrik kesintisi (bkz. docs/nasa-gece-isigi.md)."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from fastapi import APIRouter, HTTPException

from .. import config
from ..ntl import analyze as A
from ..ntl.analyze import LABELS
from .common import Ident, Identity, feature_collection, tenant_tx

router = APIRouter(tags=["gece ışığı"])
WINDOW = 120                       # karşılaştırma için okunacak gün (arşiv ≈ 7 hafta geriden gelir, NRT bugünü verir)


def _assess_all(c, night: str | None = None) -> dict[str, dict]:
    rows = c.execute("""SELECT n.night, n.product, n.cell_id, n.radiance, n.valid_frac, n.snow_frac
                        FROM ntl_night n JOIN grid_cell g ON g.id = n.cell_id
                        WHERE n.night > (SELECT max(night) FROM ntl_night) - %s::int""", (WINDOW,)).fetchall()
    by = defaultdict(list)
    for r in rows:
        r["night"] = r["night"].isoformat()
        by[r["cell_id"]].append(r)
    return {cid: A.assess(h, night) for cid, h in by.items()}


def _status(c) -> dict:
    g = c.execute("""SELECT count(*) FILTER (WHERE status='ok') AS ok, count(*) FILTER (WHERE status<>'ok') AS err,
                            max(fetched_at) FILTER (WHERE status='ok') AS last_ok,
                            (SELECT error FROM ntl_granule WHERE status<>'ok' ORDER BY fetched_at DESC LIMIT 1) AS last_error,
                            (SELECT max(fetched_at) FROM ntl_granule WHERE status<>'ok') AS last_error_at
                     FROM ntl_granule""").fetchone()
    nights = c.execute("SELECT count(DISTINCT night) AS n, max(night) AS last FROM ntl_night").fetchone()
    src = c.execute("""SELECT (right(product, 4) = '_NRT') AS nrt, count(*) FILTER (WHERE status='ok') AS ok,
                              max(night) FILTER (WHERE status='ok') AS last_night,
                              (array_agg(error ORDER BY fetched_at DESC) FILTER (WHERE status<>'ok'))[1] AS last_error,
                              max(fetched_at) FILTER (WHERE status<>'ok') AS err_at, max(fetched_at) FILTER (WHERE status='ok') AS ok_at
                       FROM ntl_granule GROUP BY 1""").fetchall()
    by = {("nrt" if r["nrt"] else "archive"): r for r in src}
    sources = {}
    for k, label in (("nrt", "Hızlı (NRT, ≈ 3 saat)"), ("archive", "Arşiv (standart, haftalar sonra)")):
        r = by.get(k) or {}
        sources[k] = {"label": label, "ok": r.get("ok") or 0, "last_night": r.get("last_night"),
                      "error": r.get("last_error") if r.get("err_at") and (not r.get("ok_at") or r["err_at"] > r["ok_at"]) else None}
    nrt_ok = bool(sources["nrt"]["ok"])
    # Arşiv yalnız karşılaştırma tabanını kurar; bugünkü kesinti için NRT gerekir
    stale_days = (date.today() - nights["last"]).days if nights["last"] else None
    return {"enabled": bool(config.EARTHDATA_TOKEN), "products": config.NTL_PRODUCTS, "granules_ok": g["ok"],
            "granules_err": g["err"], "last_ok": g["last_ok"], "nights": nights["n"], "last_night": nights["last"],
            "sources": sources, "nrt_ok": nrt_ok, "stale_days": stale_days,
            "last_error": g["last_error"] if (g["last_error_at"] and (not g["last_ok"] or g["last_error_at"] > g["last_ok"])) else None}


@router.get("/api/v1/ntl/status")
def status(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        return _status(c)


@router.get("/api/v1/ntl/cells")
def cells(night: str | None = None, me: Identity = Ident):
    """Mahalle hücreleri ve son gecenin (ya da verilen gecenin) karşılaştırması. GeoJSON."""
    with tenant_tx(me.tenant) as c:
        res = _assess_all(c, night)
        rows = c.execute("""SELECT g.id, coalesce(g.name, nb.name) AS name, g.tenant_id, g.population_est,
                                   ST_AsGeoJSON(g.geom, 5)::json AS geom
                            FROM grid_cell g LEFT JOIN neighborhood nb ON nb.id = g.neighborhood_id""").fetchall()
    for r in rows:
        a = res.get(r["id"]) or {"status": "veri_yok"}
        r.update({k: a.get(k) for k in ("status", "night", "radiance", "baseline", "ratio", "valid_frac", "product")})
        r["label"] = LABELS.get(r["status"], r["status"])
    return feature_collection(rows)


@router.get("/api/v1/ntl/summary")
def summary(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        st = _status(c)
        res = _assess_all(c)
        names = {r["id"]: r for r in c.execute(
            """SELECT g.id, coalesce(g.name, nb.name) AS name, g.tenant_id, g.population_est,
                      ST_X(ST_Centroid(g.geom)) AS lon, ST_Y(ST_Centroid(g.geom)) AS lat
               FROM grid_cell g LEFT JOIN neighborhood nb ON nb.id = g.neighborhood_id""").fetchall()}
    counts = defaultdict(int)
    for a in res.values():
        counts[a["status"]] += 1
    flagged = sorted(([cid, a] for cid, a in res.items() if a["status"] in ("olasi_kesinti", "dusus") and cid in names),
                     key=lambda x: x[1]["ratio"])
    night = max((a.get("night") or "" for a in res.values()), default=None) or None
    return {**st, "night": night, "counts": dict(counts), "labels": LABELS,
            "flagged": [{**names[cid], **a, "label": LABELS[a["status"]]} for cid, a in flagged[:40]],
            "affected_pop": sum(names[cid]["population_est"] or 0 for cid, a in flagged if a["status"] == "olasi_kesinti"),
            "rules": {"min_valid": A.MIN_VALID, "outage": A.OUTAGE, "drop": A.DROP, "base_nights": A.BASE_NIGHTS,
                      "min_base_nights": A.MIN_BASE_NIGHTS, "min_base_rad": A.MIN_BASE_RAD}}


@router.get("/api/v1/ntl/cell/{cell_id}")
def cell(cell_id: str, me: Identity = Ident):
    """Bir hücrenin son gecelerdeki ışığı (grafik için) ve son değerlendirme."""
    with tenant_tx(me.tenant) as c:
        meta = c.execute("SELECT g.id, coalesce(g.name, nb.name) AS name FROM grid_cell g "
                         "LEFT JOIN neighborhood nb ON nb.id = g.neighborhood_id WHERE g.id = %s", (cell_id,)).fetchone()
        if not meta:
            raise HTTPException(404, "hücre yok")
        rows = c.execute("SELECT night, product, cell_id, radiance, valid_frac, snow_frac FROM ntl_night "
                         "WHERE cell_id = %s AND night > current_date - 90 ORDER BY night", (cell_id,)).fetchall()
    for r in rows:
        r["night"] = r["night"].isoformat()
    best = A.best_per_night(rows)
    series = [{"night": n, "radiance": r["radiance"], "valid_frac": r["valid_frac"], "good": A.good(r), "product": r["product"]}
              for n, r in sorted(best.items())]
    a = A.assess(rows)
    return {**meta, "series": series, "assessment": {**a, "label": LABELS.get(a["status"], a["status"])}}
