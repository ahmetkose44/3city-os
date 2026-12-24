"""Deprem ve acil durum modülü: olaylar, sevk, itfaiye kapsaması, deprem senaryosu, AFAD depremleri."""
import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import audit
from ..city import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN
from ..domain import emergency, quake
from .common import Ident, Identity, feature_collection, tenant_tx
from .. import config

router = APIRouter(prefix="/api/v1/emergency", tags=["emergency"])

STATES = ["detected", "verified", "assigned", "responding", "closed"]
STATE_TR = {"detected": "Tespit", "verified": "Doğrulandı", "assigned": "Atandı", "responding": "Müdahalede",
            "closed": "Kapandı"}


def stations(c):
    return [dict(r) for r in c.execute("SELECT id, name, props, ST_X(geom) AS lon, ST_Y(geom) AS lat "
                                       "FROM asset WHERE type='FireStation'").fetchall()]


def areas(c):
    return [dict(r) for r in c.execute(
        "SELECT id, name, tenant_id, population, ST_X(ST_PointOnSurface(geom)) AS lon, "
        "ST_Y(ST_PointOnSurface(geom)) AS lat FROM neighborhood WHERE population > 0 "
        "AND (is_metro(app_tenant()) OR tenant_id=app_tenant())").fetchall()]


@router.get("/incidents")
def incidents(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT i.id, i.type, i.title, i.description, i.severity, i.state, i.assignees, i.tenant_id,
                   i.dispatched_unit, i.is_mock, i.opened_at, n.name AS neighborhood,
                   round(extract(epoch FROM now() - i.opened_at) / 60) AS age_min, ST_AsGeoJSON(i.geom, 6) AS geom
            FROM incident i LEFT JOIN neighborhood n ON n.id = i.neighborhood_id
            WHERE i.state <> 'closed' OR i.closed_at > now() - interval '12 hours'
            ORDER BY i.severity DESC, i.opened_at""").fetchall()
    fc = feature_collection(rows)
    for f in fc["features"]:
        f["properties"]["state_tr"] = STATE_TR[f["properties"]["state"]]
    return fc


@router.post("/incidents/{incident_id:path}/advance")
def advance(incident_id: str, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        r = c.execute("SELECT state FROM incident WHERE id=%s FOR UPDATE", (incident_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Olay bulunamadı veya bu kiracıya kapalı")
        i = STATES.index(r["state"])
        if i == len(STATES) - 1:
            raise HTTPException(409, "Olay zaten kapalı")
        nxt = STATES[i + 1]
        c.execute("UPDATE incident SET state=%s, closed_at=CASE WHEN %s='closed' THEN now() END WHERE id=%s",
                  (nxt, nxt, incident_id))
        audit.append(c, me.user, me.tenant, "incident.advance", {"incident": incident_id, "from": r["state"], "to": nxt})
    return {"id": incident_id, "state": nxt, "state_tr": STATE_TR[nxt]}


@router.get("/incidents/{incident_id:path}/dispatch-suggestion")
def dispatch_suggestion(incident_id: str, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        r = c.execute("SELECT ST_X(geom) AS lon, ST_Y(geom) AS lat FROM incident WHERE id=%s", (incident_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Olay bulunamadı")
        st = stations(c)
    ranked = sorted((emergency.nearest_station([s], r["lon"], r["lat"]) for s in st), key=lambda s: s["eta_min"])
    return {"incident": incident_id, "suggestions": [{"id": s["id"], "name": s["name"], "eta_min": s["eta_min"]}
                                                     for s in ranked[:3]],
            "model": "Kuş uçuşu × 1,3 / 32 km/sa (OSRM ile değiştirilecek)"}


class IncidentIn(BaseModel):
    type: str = Field(pattern="^(fire|pipe_burst|traffic|air|earthquake|flood|other)$")
    title: str = Field(min_length=3, max_length=120)
    description: str | None = None
    severity: int = Field(ge=1, le=4)
    lon: float = Field(ge=LON_MIN, le=LON_MAX)
    lat: float = Field(ge=LAT_MIN, le=LAT_MAX)


@router.post("/incidents", status_code=201)
def create_incident(body: IncidentIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        nb = c.execute("SELECT id, tenant_id FROM neighborhood WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                       (body.lon, body.lat)).fetchone()
        seq = c.execute("SELECT nextval('incident_seq') AS n").fetchone()["n"]
        iid = f"urn:ngsi-ld:3city:Incident:OLY-{seq}"
        assignees = sorted({me.tenant, config.METRO} | ({nb["tenant_id"]} if nb else set()))
        c.execute("INSERT INTO incident (id, tenant_id, assignees, type, title, description, severity, is_mock, geom, "
                  "neighborhood_id) VALUES (%s,%s,%s,%s,%s,%s,%s,false, ST_SetSRID(ST_MakePoint(%s,%s),4326), %s)",
                  (iid, me.tenant, assignees, body.type, body.title, body.description, body.severity, body.lon, body.lat,
                   nb["id"] if nb else None))
        audit.append(c, me.user, me.tenant, "incident.create", {"incident": iid, **body.model_dump()})
    return {"id": iid, "assignees": assignees}


@router.get("/coverage")
def coverage(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        st, ar = stations(c), areas(c)
    res = emergency.coverage(st, ar)
    cands = [{"id": a["id"], "name": a["name"], "lon": a["lon"], "lat": a["lat"]} for a in ar]
    best = emergency.best_new_station(st, ar, cands)
    res["recommended_new_station"] = best and {**best, "coverage_pct_after": round(best["population_covered"] /
                                                                                   res["population_total"] * 100, 1)}
    res["stations"] = [{"id": s["id"], "name": s["name"], "lon": s["lon"], "lat": s["lat"],
                        "radius_km": round(emergency.TARGET_MIN / 60 * emergency.RESPONSE_SPEED_KMH /
                                           emergency.DETOUR_FACTOR, 2)} for s in st]
    return res


class QuakeIn(BaseModel):
    magnitude: float = Field(ge=4.5, le=8.0)
    fault: str = "puturge"


@router.get("/faults")
def faults():
    return {"faults": [{"id": k, "name": v["name"], "line": v["line"]} for k, v in quake.FAULTS.items()],
            "note": "Fay izleri yaklaşıktır; MTA diri fay haritası ile doğrulanacak."}


@router.post("/quake-scenario")
def quake_scenario(body: QuakeIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        # Bağımsız bölüm sayısı = mahalle nüfusu / 3,3; risk sınıfı payları konut kat alanından (TEMSİLİ)
        rows = c.execute("""
            WITH fa AS (
                SELECT neighborhood_id, risk_class, sum(greatest(1, round(height_m/3.0)) * ST_Area(geom::geography)) AS a
                FROM building WHERE neighborhood_id IS NOT NULL AND coalesce(class,'apartments') IN ('apartments','house')
                GROUP BY 1, 2),
            sh AS (SELECT neighborhood_id, risk_class, a / sum(a) OVER (PARTITION BY neighborhood_id) AS share FROM fa)
            SELECT n.id, n.name, n.population, ST_X(ST_PointOnSurface(n.geom)) AS lon, ST_Y(ST_PointOnSurface(n.geom)) AS lat,
                   jsonb_object_agg(sh.risk_class, round(n.population / 3.3 * sh.share)) AS units
            FROM neighborhood n JOIN sh ON sh.neighborhood_id = n.id
            WHERE n.population > 0 AND (is_metro(app_tenant()) OR n.tenant_id=app_tenant())
            GROUP BY n.id""").fetchall()
        try:
            res = quake.run(body.magnitude, body.fault, [dict(r) for r in rows])
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        cap = c.execute("SELECT coalesce(sum((props->>'capacity_people')::int),0) AS cap FROM asset "
                        "WHERE type='AssemblyArea'").fetchone()["cap"]
        res["assembly_capacity"] = cap
        res["units_note"] = "Bağımsız bölüm = mahalle nüfusu / 3,3; risk sınıfları TEMSİLİ (yapı envanteri ile değişecek)"
        c.execute("INSERT INTO scenario (tenant_id, kind, params, result, model, created_by) VALUES "
                  "(%s,'quake',%s::jsonb,%s::jsonb,%s,%s)",
                  (me.tenant, body.model_dump_json(), json.dumps({k: v for k, v in res.items() if k != "neighborhoods"}),
                   res["model"], me.user))
        audit.append(c, me.user, me.tenant, "scenario.quake", body.model_dump())
    return res


@router.get("/earthquakes")
def earthquakes(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT id, ts, magnitude, depth_km, location, source, ST_AsGeoJSON(geom, 4) AS geom "
                         "FROM earthquake_event WHERE ts > now() - interval '7 days' ORDER BY ts DESC LIMIT 200").fetchall()
    return feature_collection(rows)
