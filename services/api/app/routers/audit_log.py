from fastapi import APIRouter, Query

from .. import audit
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("")
def list_audit(limit: int = Query(50, le=500), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT seq, ts, actor, tenant_id, action, payload, hash FROM audit_log "
                         "ORDER BY seq DESC LIMIT %s", (limit,)).fetchall()
    return {"entries": rows}


@router.get("/verify")
def verify(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT * FROM audit_chain()").fetchall()
    return audit.verify(rows)
