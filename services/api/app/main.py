"""3City OS çekirdek API.

Modüler monolit: her router, mimari belgedeki bir servise karşılık gelir (water-service,
mobility-air-service, emergency-service, incident-service, audit-ledger, geo-service,
context-broker). Ayrı servislere bölme kararı için bkz. docs/adr/0001-moduler-monolit.md
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import (actions, alerts, audit_log, city, complaints, decision, emergency, ext, field, geo, intake, live, media, meta,
                      mgmt, mobility, ngsi, social, stream, water)

app = FastAPI(title="3City OS API", version="0.1.0",
              description="Malatya Büyükşehir, Battalgazi ve Yeşilyurt için akıllı şehir platformu")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (meta, geo, live, water, mobility, city, emergency, stream, complaints, intake, field, social, media, decision, mgmt, ext,
          actions, alerts, audit_log, ngsi):
    app.include_router(r.router)
