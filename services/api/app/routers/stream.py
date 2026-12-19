"""Panoya anlık itme (Server-Sent Events).

Veritabanındaki tetikleyici her yeni ihbarda ve durum değişikliğinde pg_notify('complaint') yollar.
Tek bir arka plan iş parçacığı LISTEN eder ve bağlı tüm panolara dağıtır; her pano yalnız kendi
kiracısının (Büyükşehir hepsini) olaylarını alır.
"""
import asyncio
import json
import threading

import psycopg
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from .. import auth, config

router = APIRouter(prefix="/api/v1/complaints", tags=["complaints"])

_subs: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue, str]] = set()
_lock = threading.Lock()
_thread: threading.Thread | None = None


def _listen():
    while True:
        try:
            with psycopg.connect(config.DATABASE_URL, autocommit=True) as conn:
                conn.execute("LISTEN complaint")
                while True:
                    for n in conn.notifies(timeout=10):
                        _fanout(n.payload)
        except Exception as e:  # bağlantı koptu: yeniden bağlan
            print("complaint dinleyici hatası:", e, flush=True)
            threading.Event().wait(3)


def _fanout(payload: str):
    try:
        ev = json.loads(payload)
    except ValueError:
        return
    with _lock:
        subs = list(_subs)
    for loop, q, tenant in subs:
        if tenant == config.METRO or ev.get("tenant") == tenant:
            loop.call_soon_threadsafe(q.put_nowait, payload)


def _ensure_thread():
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_listen, daemon=True, name="complaint-listen")
            _thread.start()


@router.get("/stream")
async def stream(request: Request, tenant: str = Query(config.METRO), access_token: str | None = Query(None)):
    """EventSource başlık gönderemediği için kiracı ve (oidc kipinde) jeton sorgu parametresiyle gelir.
    Jeton yalnız bağlantı açılırken denetlenir; süresi dolunca tarayıcı yeni jetonla yeniden bağlanır."""
    if config.AUTH_MODE == "oidc":
        tenant = auth.identity_from_claims(auth.decode_token(access_token or ""), tenant, None).tenant
    if tenant not in config.TENANTS:
        raise HTTPException(400, "Bilinmeyen kiracı")
    _ensure_thread()
    loop, q = asyncio.get_running_loop(), asyncio.Queue(maxsize=500)
    sub = (loop, q, tenant)
    with _lock:
        _subs.add(sub)

    async def gen():
        try:
            yield "retry: 3000\nevent: hello\ndata: {}\n\n"
            while not await request.is_disconnected():
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"event: complaint\ndata: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": canli\n\n"  # bağlantıyı açık tutar
        finally:
            with _lock:
                _subs.discard(sub)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
