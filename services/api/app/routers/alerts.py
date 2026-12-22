"""Vatandaş uyarıları: hedef kitle önizleme, gönderilen uyarılar, CAP iletisi."""
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from ..notify import service
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/alerts", tags=["notification"])


class AudienceIn(BaseModel):
    neighborhoods: list[str] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=lambda: ["sms", "push", "email"])


@router.post("/audience")
def audience(body: AudienceIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        return service.audience(c, me.tenant, body.neighborhoods, body.channels)


@router.get("")
def list_alerts(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT a.id, a.tenant_id, a.event, a.severity, a.headline, a.body, a.channels, a.status, a.created_by,
                   a.created_at, a.sent_at, cardinality(a.neighborhoods) AS nb_count,
                   (SELECT jsonb_object_agg(k, n) FROM (SELECT channel || ':' || status AS k, count(*) AS n
                      FROM alert_delivery d WHERE d.alert_id = a.id GROUP BY 1) s) AS stats
            FROM alert a ORDER BY a.created_at DESC LIMIT 50""").fetchall()
        subs = c.execute("SELECT count(*) AS n, count(*) FILTER (WHERE 'sms' = ANY(channels)) AS sms, "
                         "count(*) FILTER (WHERE 'push' = ANY(channels)) AS push, "
                         "count(*) FILTER (WHERE 'email' = ANY(channels)) AS email FROM subscriber").fetchone()
    return {"alerts": rows, "subscribers": subs, "templates": TEMPLATES}


@router.get("/{alert_id}/cap", response_class=Response)
def cap_xml(alert_id: str, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        r = c.execute("SELECT cap_xml FROM alert WHERE id=%s", (alert_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Uyarı bulunamadı")
    return Response(r["cap_xml"], media_type="application/cap+xml")


TEMPLATES = [
    {"event": "earthquake", "severity": "Severe", "headline": "Deprem uyarısı",
     "body": "Sakin olun, asansör kullanmayın, en yakın toplanma alanına gidin. Hasar ihbarı: 112 / ALO 153."},
    {"event": "water_outage", "severity": "Minor", "headline": "Planlı su kesintisi",
     "body": "Şebeke çalışması nedeniyle bugün 10:00-16:00 arası su verilemeyecektir. Anlayışınız için teşekkürler."},
    {"event": "air", "severity": "Moderate", "headline": "Hava kirliliği uyarısı",
     "body": "PM10 seviyesi yüksek. Hassas gruplar dış ortamda uzun süre kalmasın; sobalı ısınmada kaliteli yakıt kullanın."},
    {"event": "fire", "severity": "Severe", "headline": "Yangın uyarısı",
     "body": "Bölgede yangın müdahalesi sürüyor. Pencerelerinizi kapalı tutun, itfaiye araçlarına yol verin."},
    {"event": "flood", "severity": "Moderate", "headline": "Sağanak ve sel uyarısı",
     "body": "Kuvvetli yağış bekleniyor. Bodrum katlarda eşya bırakmayın, dere yataklarından uzak durun."},
]
