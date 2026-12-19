from fastapi import APIRouter, Header

from .. import auth, config
from ..auth import ROLES
from ..db import pool
from .common import Ident, Identity, tenant_tx

router = APIRouter(tags=["meta"])


@router.get("/health")
def health():
    with pool().connection() as c:
        c.execute("SELECT 1")
    return {"ok": True}


@router.get("/api/v1/auth/config")
def auth_config():
    """Arayüzün oturum kipini öğrendiği açık uç. Gizli bilgi içermez."""
    return {"mode": config.AUTH_MODE, "url": config.OIDC_PUBLIC_URL, "realm": config.OIDC_REALM,
            "client_id": config.OIDC_CLIENT_ID}


@router.get("/api/v1/meta")
def meta(me: Identity = Ident, authorization: str | None = Header(default=None)):
    with tenant_tx(me.tenant) as c:
        tenants = c.execute("SELECT id, name, short_name, kind, district_code FROM tenant ORDER BY kind DESC, id").fetchall()
    if config.AUTH_MODE == "oidc":
        claims = auth.decode_token(auth.bearer(authorization))
        have = set((claims.get("realm_access") or {}).get("roles") or [])
        my_roles = [r for r in auth.ROLE_PRIORITY if r in have]
        groups = [str(g).strip("/").split("/")[-1] for g in claims.get("groups") or []]
        home = next((g for g in groups if g in config.TENANTS), me.tenant)
        my_tenants = list(config.TENANTS) if home == config.METRO else [home]
        name = claims.get("name") or me.user
    else:
        my_roles, my_tenants, name = list(ROLES), list(config.TENANTS), me.user
    return {"tenants": tenants, "roles": ROLES, "me": me.__dict__, "auth_mode": config.AUTH_MODE,
            "my_roles": my_roles, "my_tenants": my_tenants, "display_name": name,
            "attribution": "Harita verisi: Overture Maps Foundation, © OpenStreetMap katkıcıları (ODbL). "
                           "Arazi: AWS Terrain Tiles (Mapzen)."}
