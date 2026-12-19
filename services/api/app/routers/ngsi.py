"""NGSI-LD uyumlu salt okunur uç (ETSI GS CIM 009 alt kümesi).

Üretimde bu uç Orion-LD / Scorpio bağlam aracısına taşınır; istemciler değişmeden çalışır.
Kiracı: NGSILD-Tenant başlığı (yoksa X-Tenant).
"""
from fastapi import APIRouter, Header, HTTPException, Query

from .. import auth, config
from ..db import tenant_tx

router = APIRouter(prefix="/ngsi-ld/v1", tags=["ngsi-ld"])

CONTEXT = ["https://raw.githubusercontent.com/smart-data-models/dataModel.Environment/master/context.jsonld",
           "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.8.jsonld"]
UNITS = {"pm10": "GQ", "pm25": "GQ", "no2": "GQ", "o3": "GQ", "flow": "MQH", "pressure": "BAR", "level_pct": "P1"}


def to_ngsi(r: dict) -> dict:
    e = {"id": r["id"], "type": r["type"], "name": {"type": "Property", "value": r["name"]},
         "location": {"type": "GeoProperty", "value": r["geom"]},
         "dataProvider": {"type": "Property", "value": "mock" if r["is_mock"] else "3city"}}
    for attr, obs in (r["latest"] or {}).items():
        p = {"type": "Property", "value": round(obs["v"], 3), "observedAt": obs["ts"]}
        if attr in UNITS:
            p["unitCode"] = UNITS[attr]
        e[attr] = p
    e["@context"] = CONTEXT
    return e


@router.get("/entities")
def entities(type: str | None = None, id: str | None = None, limit: int = Query(100, le=1000),
             ngsild_tenant: str | None = Header(default=None), x_tenant: str | None = Header(default=None),
             authorization: str | None = Header(default=None)):
    tenant = ngsild_tenant or x_tenant or config.METRO
    if config.AUTH_MODE == "oidc":
        tenant = auth.identity_from_claims(auth.decode_token(auth.bearer(authorization)), tenant, None).tenant
    if tenant not in config.TENANTS:
        raise HTTPException(400, "Bilinmeyen NGSILD-Tenant")
    with tenant_tx(tenant) as c:
        rows = c.execute("""
            SELECT a.id, a.type, a.name, a.is_mock, ST_AsGeoJSON(a.geom, 6)::jsonb AS geom,
              (SELECT jsonb_object_agg(attr, jsonb_build_object('v', value, 'ts', ts)) FROM
                 (SELECT DISTINCT ON (attr) attr, value, ts FROM observation o WHERE o.entity_id=a.id
                  AND o.ts > now() - interval '6 hours' ORDER BY attr, ts DESC) l) AS latest
            FROM asset a WHERE (%(type)s::text IS NULL OR a.type=%(type)s) AND (%(id)s::text IS NULL OR a.id=%(id)s)
            ORDER BY a.id LIMIT %(limit)s""", {"type": type, "id": id, "limit": limit}).fetchall()
    return [to_ngsi(dict(r)) for r in rows]
