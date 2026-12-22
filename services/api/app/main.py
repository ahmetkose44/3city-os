"""3City OS çekirdek API.

Modüler monolit: her router, mimari belgedeki bir servise karşılık gelir (water-service,
mobility-air-service, emergency-service, incident-service, audit-ledger, geo-service,
context-broker). Ayrı servislere bölme kararı için bkz. docs/adr/0001-moduler-monolit.md
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .redact import install_log_redaction
from .routers import (actions, alerts, audit_log, citizen, city, citypack, complaints, decision, emergency, ext, field, geo, intake, live, media, meta,
                      grid, env, mgmt, mobility, ngsi, ntl, performance, portal, real3d, sensors, social, stream, traffic, water)

install_log_redaction()   # httpx adres günlükleri ve hata metinleri anahtar sızdırmasın

app = FastAPI(title="3City OS API", version="0.1.0",
              description=f"Akıllı şehir platformu · şehir paketi: {config.CITY}")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (meta, citypack, portal, geo, real3d, live, water, mobility, city, emergency, stream, complaints, intake, field, social, media, decision, mgmt, ext, traffic, grid, ntl, env, performance, citizen, sensors,
          actions, alerts, audit_log, ngsi):
    app.include_router(r.router)
app.include_router(citizen.admin)


@app.on_event("startup")
def _warm_traffic_graph():
    """Yol grafını arka planda kur: ilk trafik isteği beklemesin."""
    import threading

    def warm():
        try:
            from .db import tenant_tx
            from .traffic import graph
            with tenant_tx(config.METRO) as c:
                graph.load(c)
        except Exception as e:  # veritabanı henüz hazır değilse ilk istekte kurulur
            print("Trafik grafı ön yüklenemedi:", e, flush=True)
    threading.Thread(target=warm, daemon=True).start()
