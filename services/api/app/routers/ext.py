"""Dış canlı katmanlar: uçaklar (OpenSky), yangın noktaları (NASA FIRMS), doğal olaylar (NASA EONET).
Kaynak çağrıları önbelleklidir; kiracıdan bağımsız, herkese açık veridir."""
from fastapi import APIRouter

from ..integrations import external as X
from .common import Ident, Identity

router = APIRouter(prefix="/api/v1/ext", tags=["external-live"])


def fc(items: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": i["id"], "properties": {k: v for k, v in i.items() if k not in ("lon", "lat")},
         "geometry": {"type": "Point", "coordinates": [i["lon"], i["lat"]]}} for i in items]}


@router.get("/aircraft")
def aircraft(me: Identity = Ident):
    d = X.aircraft()
    return {**fc(d["items"]), "status": d["status"], "mock": d["mock"], "source": d["source"],
            "approaching": [a for a in d["items"] if a.get("approach")], "airport": X.LTAT}


@router.get("/fires")
def fires(me: Identity = Ident):
    d = X.fires()
    return {**fc(d["items"]), "status": d["status"], "mock": d["mock"], "source": d["source"]}


@router.get("/eonet")
def eonet(me: Identity = Ident):
    d = X.eonet()
    return {**fc(d["items"]), "status": d["status"], "mock": d["mock"], "source": d["source"]}


@router.get("/status")
def status(me: Identity = Ident):
    return {"aircraft": X.aircraft()["status"], "fires": X.fires()["status"], "eonet": X.eonet()["status"],
            "airport_arrivals": X.airport_arrivals()["status"]}
