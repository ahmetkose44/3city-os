"""ALO 153 / Beyaz Masa anlık entegrasyonu (Open311 GeoReport v2).

Tercih sırası (bkz. docs/adr/0003-alo153-anlik-entegrasyon.md):
 1. Web kancası: çağrı merkezi yazılımı kayıt açılır açılmaz POST /api/v1/intake/{kaynak}/requests (imzalı).
 2. Veritabanı değişiklik yakalama (Debezium): web kancası yazılamıyorsa, aynı uca Kafka Connect HTTP sink ile.
 3. Çekme: app.intake.poller her 30 sn'de dış API'yi sorgular.
"""
from fastapi import APIRouter, HTTPException, Request

from ..intake import open311, security
from ..intake.service import ingest
from .common import Ident, Identity, tenant_tx
from .. import config

router = APIRouter(prefix="/api/v1/intake", tags=["intake"])
MAX_BATCH = 200


@router.get("/services")
def services():
    """Open311 kategori listesi. Çağrı merkezi kendi kodlarını bunlara eşler (veya INTAKE_CODE_MAP)."""
    return open311.services()


@router.post("/{source}/requests")
async def receive(source: str, request: Request):
    """Bir kayıt (nesne) ya da toplu kayıt (dizi) alır. Aynı service_request_id ikinci kez gelirse yeni satır açılmaz."""
    raw = await request.body()
    err = security.verify(source, request.headers.get("x-3city-timestamp"), request.headers.get("x-3city-signature"), raw)
    if err:
        raise HTTPException(401, err)
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, "Gövde JSON değil")
    items = data if isinstance(data, list) else [data]
    if not items or len(items) > MAX_BATCH or not all(isinstance(i, dict) for i in items):
        raise HTTPException(422, f"1 ile {MAX_BATCH} arasında ServiceRequest nesnesi bekleniyor")
    out = []
    with tenant_tx(config.METRO) as c:
        for sr in items:
            with c.transaction():  # her kayıt ayrı kayıt noktası: biri bozuksa diğerleri yine yazılır
                out.append(ingest(c, source, "webhook", sr))
    return out if isinstance(data, list) else out[0]


@router.get("/health")
def health(me: Identity = Ident):
    """Bağlantı sağlığı: kaynak başına son kayıt zamanı, 24 saatteki sayılar ve gecikme."""
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT source_system, max(ts) AS last_seen, round(extract(epoch FROM now() - max(ts)))::int AS seconds_ago,
                   count(*) FILTER (WHERE outcome='created') AS created_24h,
                   count(*) FILTER (WHERE outcome IN ('duplicate','updated')) AS duplicate_24h,
                   count(*) FILTER (WHERE outcome='rejected') AS rejected_24h,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE latency_ms IS NOT NULL) AS p50_latency_ms,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE latency_ms IS NOT NULL) AS p95_latency_ms,
                   (array_agg(transport ORDER BY ts DESC))[1] AS last_transport,
                   (array_agg(error ORDER BY ts DESC) FILTER (WHERE error IS NOT NULL))[1] AS last_error
            FROM intake_log WHERE ts > now() - interval '24 hours' GROUP BY 1 ORDER BY 1""").fetchall()
    return {"sources": rows, "configured": sorted(security.secrets())}
