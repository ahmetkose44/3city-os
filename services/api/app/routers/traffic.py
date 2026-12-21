"""Akıllı trafik yönlendirme API'si. Kararlar doğrudan uygulanmaz: öneri → iki aşamalı onay → plan (60 dk)."""
import asyncio
import json

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import auth, config
from ..redact import redact
from ..traffic import calibrate, engine
from .actions import ActionIn, propose
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/traffic", tags=["traffic"])


def _metro():
    # Yol durumu kent geneli ve kamuya açık bilgidir; hesap Büyükşehir verisiyle yapılır, her kiracı okur.
    return tenant_tx(config.METRO)


@router.get("/state")
def state(min_x: float = Query(0.6, ge=0, le=2), me: Identity = Ident):
    with _metro() as c:
        return engine.state_geojson(c, min_x)


@router.get("/forecast")
def forecast(me: Identity = Ident):
    with _metro() as c:
        return {"horizons_min": [5, 15, 30], "limit": 0.85, "approaches": engine.forecast(c)}


@router.get("/sources")
def sources(me: Identity = Ident):
    """Veri kaynakları: kamera (temsili ya da gerçek), TomTom (açık mı, kota, son yoklama), güzergâh çapraz kontrolü."""
    with _metro() as c:
        quota = c.execute("""SELECT product, used, budget, last_at, last_error, last_error_at FROM api_quota
                             WHERE provider='tomtom' AND month = date_trunc('month', now())::date ORDER BY product""").fetchall()
        recent = c.execute("""SELECT source, count(DISTINCT road_id) AS roads, max(ts) AS last_ts,
                                     round(avg(confidence)::numeric, 2)::float AS mean_conf
                              FROM traffic_speed_obs WHERE ts > now() - interval '15 minutes' AND minutes_ahead = 0
                              GROUP BY source ORDER BY source""").fetchall()
        cams = c.execute("""SELECT count(*) AS cameras, bool_and(is_mock) AS all_mock FROM traffic_camera""").fetchone()
        checks = c.execute("""SELECT DISTINCT ON (corridor) corridor, ts, tomtom_s, tomtom_delay_s, model_s, length_m,
                                     model_len_m, n_junctions,
                                     round((model_s / NULLIF(tomtom_s, 0))::numeric, 2)::float AS model_vs_tomtom
                              FROM traffic_route_check ORDER BY corridor, ts DESC""").fetchall()
        for ch in checks:
            ch["path_matched"] = calibrate.matched(ch) if ch.get("model_len_m") else None
        cal = calibrate.current(c)
        incs = c.execute("SELECT count(*) AS n FROM traffic_incident_ext").fetchone()["n"]
    for q in quota:
        q["used_pct"] = round(100 * q["used"] / q["budget"], 1) if q["budget"] else None
        q["last_error"] = redact(q["last_error"])         # eski kayıtlarda adresle birlikte anahtar olabilir
    return {"camera": cams | {"note": "temsili kamera akışı" if cams["all_mock"] else "gerçek kamera"},
            "tomtom": {"enabled": bool(config.TOMTOM_API_KEY), "family": config.TOMTOM_API_FAMILY,
                       "enterprise_feed": bool(config.TOMTOM_FEED_URL or config.TOMTOM_DATEX_URL),
                       "quota_month": quota, "recent": recent, "incidents": incs},
            "route_checks": checks,
            "calibration": (cal | {"target_mape": calibrate.TARGET_MAPE, "min_samples": calibrate.MIN_SAMPLES}) if cal else None}


class ScenarioIn(BaseModel):
    road_id: int
    shift_pct: float = Field(ge=0, le=60)
    camera_id: str | None = None


@router.post("/scenario")
def scenario(body: ScenarioIn, me: Identity = Ident):
    with _metro() as c:
        r = engine.scenario(c, body.road_id, body.shift_pct, body.camera_id)
    if "error" in r:
        raise HTTPException(404, r["error"])
    return r


@router.get("/recommendations")
def recommendations(me: Identity = Ident):
    with _metro() as c:
        return engine.recommendations(c)


@router.post("/recommendations/{rid}/propose", status_code=202)
def propose_rec(rid: str, me: Identity = Ident):
    with _metro() as c:
        recs = engine.recommendations(c)["recommendations"]
    r = next((x for x in recs if x["id"] == rid), None)
    if not r or r["kind"] == "info":
        raise HTTPException(404, "Öneri artık geçerli değil (durum değişti); listeyi yenileyin")
    keep = ("id", "kind", "title", "junction", "junction_name", "road", "road_id", "shift_pct", "moved_pcu_h",
            "saving_veh_h", "per_vehicle_min", "corridor_road_ids", "alt_edges", "message", "approaches", "x_now",
            "x_after", "corridor_x_after", "detail")
    params = {k: r[k] for k in keep if k in r} | {"routes": [x["name"] for x in r.get("routes", [])]}
    reason = (f"{r['title']}. Tahmini kazanç {r.get('saving_veh_h', 0)} araç-saat/saat."
              if r.get("saving_veh_h") is not None else r["title"])
    return propose(ActionIn(action="traffic_plan", target=f"{r['junction_name']} · {r.get('road') or ''}"[:200],
                            params=params, reason=reason[:500]), me)


@router.get("/stream")
async def stream(request: Request, tenant: str = Query(config.METRO), access_token: str | None = Query(None)):
    """30 sn'de bir özet: aşım sayısı, en yüklü kollar, öneri sayısı. EventSource için jeton sorguda."""
    if config.AUTH_MODE == "oidc":
        auth.identity_from_claims(auth.decode_token(access_token or ""), tenant, None)

    def snap():
        with _metro() as c:
            fc = engine.forecast(c)
            rec = engine.recommendations(c)
        return {"top": [{k: f[k] for k in ("junction_name", "road", "heading", "x_now", "x_15", "flag")} for f in fc[:5]],
                "flagged": sum(1 for f in fc if f["flag"]), "recommendations": len(rec["recommendations"]),
                "generated_at": rec["generated_at"]}

    async def gen():
        yield "retry: 5000\nevent: hello\ndata: {}\n\n"
        while not await request.is_disconnected():
            data = await asyncio.to_thread(snap)
            yield f"event: traffic\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
            for _ in range(30):
                if await request.is_disconnected():
                    return
                await asyncio.sleep(1)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
