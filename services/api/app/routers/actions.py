"""Kritik işlemler için iki aşamalı onay.

Kural: 1) İşlemi öneren ile onaylayan farklı kişi olmalı. 2) Onaylayan 'amir' veya 'baskan' rolünde olmalı.
3) Su, ulaşım ve itfaiye işlemleri 5216 sayılı Kanun gereği Büyükşehir yetkisindedir: ilçe kullanıcısı
önerirse işlem Büyükşehir KOM kuyruğuna talep olarak düşer. Her adım denetim zincirine yazılır.
"""
import json

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, Field

from .. import audit, config
from ..notify import service
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/actions", tags=["actions"])
UuidStr = Annotated[str, Path(pattern=r"^[0-9a-fA-F-]{36}$")]

ACTIONS = {
    "signal_plan": "Uyarlanabilir sinyal planı",
    "pressure_setpoint": "DMA basınç hedefi değişikliği",
    "dispatch": "Ekip / araç sevki",
    "mass_alert": "Vatandaş uyarısı (SMS / uygulama / e-posta, CAP)",
    "traffic_plan": "Trafik yönlendirme / sinyal / ağır araç planı",
}
# 5216: su, ulaşım, itfaiye Büyükşehir yetkisinde. Vatandaş uyarısını ilçe kendi sınırı için yayınlayabilir.
METRO_ONLY = {"signal_plan", "pressure_setpoint", "dispatch", "traffic_plan"}


class ActionIn(BaseModel):
    action: str
    target: str = Field(min_length=1, max_length=200)
    params: dict = Field(default_factory=dict)
    reason: str = Field(min_length=3, max_length=500)


@router.get("")
def list_actions(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT * FROM action_request ORDER BY created_at DESC LIMIT 100").fetchall()
    for r in rows:
        r["action_tr"] = ACTIONS.get(r["action"], r["action"])
        r["can_decide"] = (r["status"] == "pending" and r["tenant_id"] == me.tenant and me.can_approve
                           and r["proposed_by"] != me.user)
    return {"actions": rows, "catalog": ACTIONS}


@router.post("", status_code=202)
def propose(body: ActionIn, me: Identity = Ident):
    if body.action not in ACTIONS:
        raise HTTPException(422, "Bilinmeyen işlem")
    if body.action == "mass_alert":
        p = body.params
        if p.get("event") not in service.EVENTS or p.get("severity") not in service.SEVERITIES \
                or not p.get("headline") or not p.get("body") or not set(p.get("channels") or []) <= service.CHANNELS:
            raise HTTPException(422, "Uyarı için olay türü, önem, başlık, metin ve kanal gerekli")
    owner = config.METRO if body.action in METRO_ONLY else me.tenant
    with tenant_tx(me.tenant) as c:
        r = c.execute("INSERT INTO action_request (tenant_id, origin_tenant, action, target, params, reason, proposed_by) "
                      "VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s) RETURNING id, status",
                      (owner, me.tenant, body.action, body.target, json.dumps(body.params), body.reason, me.user)).fetchone()
        audit.append(c, me.user, me.tenant, "action.propose",
                     {"id": str(r["id"]), "action": body.action, "target": body.target, "routed_to": owner})
    routed = owner != me.tenant
    return {"id": r["id"], "status": "pending_approval", "routed_to": owner,
            "message": ("Bu işlem Büyükşehir yetkisinde; talep KOM kuyruğuna gönderildi." if routed
                        else "İkinci onay bekleniyor.")}


def apply_effect(c, me: Identity, a: dict):
    """Onaylanan işlemin etkisi. Gerçek sistemde OT komut kapısına (IEC 62443) gider."""
    p = a["params"] or {}
    if a["action"] == "signal_plan":
        c.execute("INSERT INTO control_setting (key, tenant_id, value, updated_by) VALUES "
                  "('signal_plan:adaptive', %s, %s::jsonb, %s) ON CONFLICT (key) DO UPDATE "
                  "SET value=EXCLUDED.value, updated_by=EXCLUDED.updated_by, updated_at=now()",
                  (me.tenant, json.dumps({"on": bool(p.get("on", True))}), me.user))
    elif a["action"] == "pressure_setpoint":
        c.execute("INSERT INTO control_setting (key, tenant_id, value, updated_by) VALUES (%s, %s, %s::jsonb, %s) "
                  "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_by=EXCLUDED.updated_by, updated_at=now()",
                  (f"pressure_setpoint:{a['target']}", me.tenant,
                   json.dumps({"reduction_bar": float(p.get("reduction_bar", 0.5))}), me.user))
    elif a["action"] == "dispatch":
        c.execute("UPDATE incident SET dispatched_unit=%s, state=CASE WHEN state IN ('detected','verified') "
                  "THEN 'assigned' ELSE state END WHERE id=%s", (p.get("unit"), a["target"]))
    elif a["action"] == "traffic_plan":
        # Plan 60 dk geçerli. Yönlendirme: değişken mesaj panoları ve belediye uygulaması; sinyal: kontrolcüye yeni
        # yeşil süreler (OT kapısı); ağır araç: zabıta ve navigasyon servislerine bildirim. Bu sürümde kayıt + etki modeli.
        from datetime import datetime, timedelta, timezone
        exp = (datetime.now(timezone.utc) + timedelta(minutes=60)).isoformat()
        alt = p.get("alt_edges") or []
        c.execute("INSERT INTO control_setting (key, tenant_id, value, updated_by) VALUES (%s, %s, %s::jsonb, %s) "
                  "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_by=EXCLUDED.updated_by, updated_at=now()",
                  (f"traffic_plan:{p.get('id', a['id'])}", me.tenant,
                   json.dumps(p | {"expires_at": exp, "alt_share": 1.0 / max(1, len(p.get("routes") or [1])) if alt else 0,
                                   "approved_by": me.user}), me.user))
        from ..traffic import engine as traffic_engine
        traffic_engine._rec_cache.clear()   # öneri listesi yeni planı hemen hesaba katsın
    elif a["action"] == "mass_alert":
        # Uyarı kuyruğa girer; bildirim işçisi SMS / push / e-posta ile gönderir
        service.create_alert(c, a["tenant_id"], me.user, p, action_id=a["id"])


@router.post("/{action_id}/{decision}")
def decide(action_id: UuidStr, decision: str, me: Identity = Ident):
    if decision not in ("approve", "reject"):
        raise HTTPException(404)
    with tenant_tx(me.tenant) as c:
        a = c.execute("SELECT * FROM action_request WHERE id=%s FOR UPDATE", (action_id,)).fetchone()
        if not a:
            raise HTTPException(404, "Talep bulunamadı")
        if a["status"] != "pending":
            raise HTTPException(409, "Talep zaten karara bağlanmış")
        if a["tenant_id"] != me.tenant:
            raise HTTPException(403, "Bu talebi yalnızca yetkili kiracı karara bağlayabilir")
        if not me.can_approve:
            raise HTTPException(403, "Onay için vardiya amiri veya başkan rolü gerekir")
        if a["proposed_by"] == me.user:
            raise HTTPException(403, "Öneren kişi kendi talebini onaylayamaz (iki aşamalı onay)")
        status = "approved" if decision == "approve" else "rejected"
        c.execute("UPDATE action_request SET status=%s, approved_by=%s, decided_at=now() WHERE id=%s",
                  (status, me.user, action_id))
        if status == "approved":
            apply_effect(c, me, a)
        audit.append(c, me.user, me.tenant, f"action.{decision}",
                     {"id": action_id, "action": a["action"], "target": a["target"]})
    return {"id": action_id, "status": status}
