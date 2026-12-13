from fastapi import APIRouter

from ..auth import ROLES
from ..db import pool
from .common import Ident, Identity, tenant_tx

router = APIRouter(tags=["meta"])


@router.get("/health")
def health():
    with pool().connection() as c:
        c.execute("SELECT 1")
    return {"ok": True}


@router.get("/api/v1/meta")
def meta(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        tenants = c.execute("SELECT id, name, short_name, kind, district_code FROM tenant ORDER BY kind DESC, id").fetchall()
    return {"tenants": tenants, "roles": ROLES, "me": me.__dict__,
            "attribution": "Harita verisi: Overture Maps Foundation, © OpenStreetMap katkıcıları (ODbL). "
                           "Arazi: AWS Terrain Tiles (Mapzen)."}
