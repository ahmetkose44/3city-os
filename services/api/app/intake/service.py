"""Gelen kaydı işler: doğrula, dönüştür, tekrar ise atla, değilse oluştur ve en yakın ekibe yönlendir.

Web kancası da çekme işçisi de bu tek fonksiyonu kullanır; aynı kayıt iki yoldan gelse bile tek satır olur.
"""
import os
from datetime import datetime, timezone

from fastapi import HTTPException

from .. import audit
from ..routers.complaints import ComplaintIn, create
from .open311 import InvalidRequest, normalize
from .. import config

AUTO_ASSIGN = os.environ.get("INTAKE_AUTO_ASSIGN", "0") == "1"


def ingest(c, source: str, transport: str, sr: dict) -> dict:
    """c: Büyükşehir kiracısıyla açılmış işlem (RLS altında tüm kiracılara yazabilir)."""
    try:
        n = normalize(sr, source)
    except InvalidRequest as e:
        c.execute("INSERT INTO intake_log (source_system, transport, external_id, outcome, error) VALUES (%s,%s,%s,'rejected',%s)",
                  (source, transport, str(sr.get("service_request_id") or "")[:80] or None, str(e)))
        return {"service_request_id": sr.get("service_request_id"), "outcome": "rejected", "error": str(e)}

    now = datetime.now(timezone.utc)
    lag = int((now - n.created_at).total_seconds() * 1000) if n.created_at else None
    ex = c.execute("SELECT id, status FROM complaint WHERE source_system=%s AND external_id=%s FOR UPDATE",
                   (source, n.external_id)).fetchone()
    if ex:
        outcome = "duplicate"
        # Çağrı merkezinde kapatılan kayıt burada da kapanır (ör. vatandaş vazgeçti, mükerrer kayıt).
        if n.status in ("resolved", "rejected") and ex["status"] not in ("resolved", "rejected"):
            note = n.status_note or "Çağrı merkezinde kapatıldı"
            c.execute("UPDATE complaint SET status=%s, resolved_at=now(), resolution_note=%s WHERE id=%s",
                      (n.status, note, ex["id"]))
            c.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,%s,%s)",
                      (ex["id"], f"{source}.entegrasyon", n.status, note))
            outcome = "updated"
        c.execute("INSERT INTO intake_log (source_system, transport, external_id, complaint_id, outcome) VALUES (%s,%s,%s,%s,%s)",
                  (source, transport, n.external_id, ex["id"], outcome))
        return {"service_request_id": n.external_id, "complaint_id": ex["id"], "outcome": outcome}

    body = ComplaintIn(channel=n.channel, category=n.category, description=n.description if len(n.description) >= 5
                       else n.description + " (kısa kayıt)", lon=n.lon, lat=n.lat, priority=n.priority,
                       citizen_ref=n.citizen_ref)
    try:
        r = create(c, body, f"{source}.entegrasyon", source_system=source, external_id=n.external_id,
                   source_created_at=n.created_at, address=n.address, neighborhood_name=n.neighborhood,
                   auto_assign=AUTO_ASSIGN)
    except HTTPException as e:
        c.execute("INSERT INTO intake_log (source_system, transport, external_id, outcome, error) VALUES (%s,%s,%s,'rejected',%s)",
                  (source, transport, n.external_id, str(e.detail)))
        return {"service_request_id": n.external_id, "outcome": "rejected", "error": str(e.detail)}
    c.execute("INSERT INTO intake_log (source_system, transport, external_id, complaint_id, outcome, latency_ms) "
              "VALUES (%s,%s,%s,%s,'created',%s)", (source, transport, n.external_id, r["id"], lag))
    audit.append(c, f"{source}.entegrasyon", config.METRO, "complaint.intake",
                 {"id": r["id"], "external_id": n.external_id, "routed_to": r["tenant_id"], "team": r["suggested_team"]})
    return {"service_request_id": n.external_id, "complaint_id": r["id"], "outcome": "created",
            "routed_to": r["tenant_id"], "suggested_team": r["suggested_team"], "assigned": r["assigned"]}
