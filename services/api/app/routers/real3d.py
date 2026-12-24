"""Gerçekçi 3B görünüm: ölçülmüş çatı ve ağaç karoları (scripts/nassau/build_3d.py) ve isteğe bağlı Google fotoğraf görünümü."""
import asyncio
import json
import os
from datetime import date

import httpx
import psycopg
from fastapi import APIRouter, HTTPException, Query, Request, Response

from .. import city, config
from ..db import pool

router = APIRouter(prefix="/api/v1/geo", tags=["geo"])
GOOGLE = "https://tile.googleapis.com"
ROOT = "v1/3dtiles/root.json"
_client: httpx.AsyncClient | None = None


def _dir() -> str:
    return os.path.join(config.GEO_DIR, "3d")


def _used() -> int:
    with pool().connection() as c:
        r = c.execute("SELECT used FROM api_quota WHERE provider='google' AND product='3dtiles_root' "
                      "AND month = date_trunc('month', now())::date").fetchone()
    return r["used"] if r else 0


@router.get("/3d")
def index():
    """3B paketi olan yerler ve Google görünümünün durumu. Paket yoksa boş liste."""
    path = os.path.join(_dir(), "index.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"places": {}}
    code = {t.get("district_code"): t["id"] for t in city.TENANTS_FULL}
    for p in data["places"].values():      # vektör karolardaki mahalle kimliği: eski bina kutuları burada gizlenir
        p["nb"] = f"urn:ngsi-ld:3city:Neighborhood:{code.get(p['d'])}:{p['n']}"
    on = bool(config.GOOGLE_MAPS_API_KEY)
    return {**data, "photo": {"enabled": on, "used": _used() if on else 0, "cap": config.GOOGLE_3D_MONTHLY_CAP}}


@router.get("/3d/{z}/{x}/{y}")
def tile(z: int, x: int, y: int):
    path = os.path.join(_dir(), f"{z}_{x}_{y}.json.gz")
    if not os.path.exists(path):
        raise HTTPException(404, "Karo yok")
    with open(path, "rb") as f:
        return Response(f.read(), media_type="application/json", headers={"Content-Encoding": "gzip", "Cache-Control": "public, max-age=3600"})


@router.get("/building")
def building(lon: float = Query(ge=-180, le=180), lat: float = Query(ge=-90, le=90)):
    """Noktadaki (ya da 5 m yakınındaki) bina kaydı; 3B görünümde tıklanan binanın bilgisi."""
    with pool().connection() as c:
        r = c.execute("""WITH p AS (SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326) AS g)
                         SELECT id, class, height_m AS h, height_estimated AS est, risk_class AS risk, name, neighborhood_id AS nb
                         FROM building, p WHERE geom && ST_Expand(p.g, 0.0001) ORDER BY geom <-> p.g LIMIT 1""", (lon, lat)).fetchone()
    if not r:
        raise HTTPException(404, "Bina bulunamadı")
    return r


def _take_root() -> bool:
    """Aylık üst sınırdan bir açılış düşer; sınır dolduysa False (Google'a istek gitmez)."""
    month = date.today().replace(day=1)
    with psycopg.connect(config.ADMIN_DATABASE_URL, autocommit=True) as c:   # app_user bu tabloyu yalnız okur
        c.execute("INSERT INTO api_quota (provider, product, month, used, budget) VALUES ('google', '3dtiles_root', %s, 0, %s) "
                  "ON CONFLICT (provider, product, month) DO UPDATE SET budget = EXCLUDED.budget", (month, config.GOOGLE_3D_MONTHLY_CAP))
        r = c.execute("UPDATE api_quota SET used = used + 1, last_at = now() WHERE provider='google' AND product='3dtiles_root' "
                      "AND month=%s AND used < budget RETURNING used", (month,)).fetchone()
    return r is not None


@router.get("/photo/{path:path}")
async def photo(path: str, request: Request):
    """Google 3B karoları: anahtar sunucuda kalır, karolar saklanmaz (Google koşulu), aylık sınır burada uygulanır."""
    global _client
    if not config.GOOGLE_MAPS_API_KEY:
        raise HTTPException(404, "Google görünümü kapalı")
    if not path.startswith("v1/3dtiles/") or ".." in path:
        raise HTTPException(404, "Karo yok")
    if path == ROOT and not await asyncio.to_thread(_take_root):
        raise HTTPException(429, "Bu ayın Google 3B sınırı doldu")
    params = [(k, v) for k, v in request.query_params.multi_items() if k == "session"]
    _client = _client or httpx.AsyncClient(base_url=GOOGLE, timeout=30)
    try:
        r = await _client.get("/" + path, params=params, headers={"X-GOOG-API-KEY": config.GOOGLE_MAPS_API_KEY})
    except httpx.HTTPError:
        raise HTTPException(502, "Google 3B sunucusuna ulaşılamadı") from None
    if r.status_code != 200:
        raise HTTPException(r.status_code if r.status_code in (400, 403, 404, 429) else 502, "Google 3B isteği reddedildi")
    keep = {k: r.headers[k] for k in ("cache-control", "etag", "expires") if k in r.headers}
    return Response(r.content, media_type=r.headers.get("content-type"), headers=keep)
