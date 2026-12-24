"""Saha ekibi telefon uygulamasının API'si.

Kimlik: rol "ekip", kullanıcı = ekip kodu (ör. EK-BG-TMZ). Üretimde ekip telefonu Keycloak cihaz jetonu taşır.
Çevrimdışı çalışma: telefon her eylemi client_action_id (UUID) ile kuyruğa yazar, bağlantı gelince sırayla yollar.
Aynı eylem iki kez gelirse ilk sonucu döner (field_action). Eylem zamanı telefondaki gerçek zamandır (client_ts).
"""
import base64
import hashlib
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from .. import audit, city
from ..city import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/field", tags=["field"])

PHOTO_MAX_DISTANCE_M = int(os.environ.get("FIELD_PHOTO_MAX_DISTANCE_M", "300"))
PHOTO_MAX_BYTES = 3 * 1024 * 1024
DATA_URL = re.compile(r"^data:(image/(?:jpeg|png|webp));base64,(.+)$", re.S)
NOTICE = {
    "en_route": city.say("{id} numaralı talebiniz için ekibimiz yola çıktı.", "Our crew is on the way for your request {id}."),
    "resolved": city.say("{id} numaralı talebiniz çözüldü. Teşekkür ederiz. Memnun kalmadıysanız ALO 153'ü arayabilirsiniz.",
                         "Your request {id} was resolved. Thank you. If you are not satisfied, contact the call center."),
}


def _team(c, me: Identity) -> dict:
    if me.role != "ekip":
        raise HTTPException(403, "Bu uç yalnız saha ekibi rolüne açık")
    t = c.execute("SELECT id, name, unit, tenant_id, status FROM field_team WHERE id=%s", (me.user,)).fetchone()
    if not t:
        raise HTTPException(404, "Ekip bulunamadı (kullanıcı adı ekip kodu olmalı)")
    return t


@router.get("/jobs")
def jobs(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        t = _team(c, me)
        cols = """k.id, k.category, k.description, k.priority, k.status, k.channel, k.created_at, k.sla_due, k.en_route_at,
                  k.arrived_at, k.address, n.name AS neighborhood, ST_X(k.geom) AS lon, ST_Y(k.geom) AS lat,
                  (SELECT count(*) FROM complaint_photo p WHERE p.complaint_id = k.id) AS photos"""
        mine = c.execute(f"""SELECT {cols} FROM complaint k LEFT JOIN neighborhood n ON n.id = k.neighborhood_id
                             WHERE k.team_id=%s AND k.status IN ('assigned','in_progress')
                             ORDER BY k.priority DESC, k.created_at""", (t["id"],)).fetchall()
        queue = c.execute(f"""SELECT {cols} FROM complaint k LEFT JOIN neighborhood n ON n.id = k.neighborhood_id
                              WHERE k.status='received' AND k.tenant_id=%s AND k.team_id IS NULL
                                AND k.category = ANY(%s) ORDER BY k.priority DESC, k.created_at LIMIT 20""",
                          (t["tenant_id"], [code for code, v in _cats().items() if v[1] == t["unit"]])).fetchall()
        for j in mine:  # sosyal hizmet ziyaretinde kişi bilgisi yalnız atanan ekibe
            if j["category"] == "sosyal_ziyaret":
                j["visit"] = c.execute("SELECT * FROM social_visit_detail(%s,%s)", (j["id"], t["id"])).fetchone()
        done = c.execute("SELECT count(*) AS n FROM complaint WHERE team_id=%s AND resolved_at > now() - interval '24 hours'",
                         (t["id"],)).fetchone()["n"]
    return {"team": t, "jobs": mine, "queue": queue, "done_24h": done, "photo_max_distance_m": PHOTO_MAX_DISTANCE_M}


def _cats():
    from .complaints import CATEGORIES
    return CATEGORIES


class ActionIn(BaseModel):
    client_action_id: uuid.UUID
    action: str = Field(pattern="^(accept|en_route|arrived|photo|close)$")
    client_ts: datetime | None = None
    lon: float | None = Field(default=None, ge=LON_MIN, le=LON_MAX)
    lat: float | None = Field(default=None, ge=LAT_MIN, le=LAT_MAX)
    photo: str | None = Field(default=None, max_length=5_000_000)   # data:image/jpeg;base64,...
    note: str | None = Field(default=None, max_length=500)


def _when(c, k: dict, ts: datetime | None) -> datetime:
    """Çevrimdışı yapılan eylemin gerçek zamanı: atama ile şimdi arasındaysa telefon saati, değilse sunucu saati."""
    now = datetime.now(timezone.utc)
    if ts is None:
        return now
    ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    lo = (k["assigned_at"] or k["created_at"]) - timedelta(minutes=1)
    return ts if lo <= ts <= now + timedelta(minutes=2) else now


def _distance(c, cid: str, lon: float | None, lat: float | None) -> int | None:
    if lon is None or lat is None:
        return None
    r = c.execute("""SELECT round(ST_Distance(geom::geography, ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography))::int AS d
                     FROM complaint WHERE id=%s AND geom IS NOT NULL""", (lon, lat, cid)).fetchone()
    return r["d"] if r else None


@router.post("/jobs/{cid}/action")
def action(cid: str, body: ActionIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        t = _team(c, me)
        prev = c.execute("SELECT result FROM field_action WHERE client_action_id=%s", (body.client_action_id,)).fetchone()
        if prev:
            return {**prev["result"], "replayed": True}
        k = c.execute("SELECT * FROM complaint WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        if not k:
            raise HTTPException(404, "İş bulunamadı")
        if k["status"] in ("resolved", "rejected"):
            raise HTTPException(409, "İş kapalı")
        a = body.action
        if a != "accept" and k["team_id"] != t["id"]:
            raise HTTPException(403, "Bu iş bu ekibe atanmamış")
        when = _when(c, k, body.client_ts)
        res: dict = {"id": cid, "action": a}

        if a == "accept":
            if k["team_id"] and k["team_id"] != t["id"]:
                raise HTTPException(409, "İş başka ekibe atanmış")
            c.execute("UPDATE complaint SET team_id=%s, status='assigned', assigned_at=coalesce(assigned_at,%s) WHERE id=%s",
                      (t["id"], when, cid))
            _event(c, cid, t["id"], "assigned", "Ekip işi telefondan üstlendi", when)
        elif a == "en_route":
            c.execute("UPDATE complaint SET en_route_at=coalesce(en_route_at,%s) WHERE id=%s", (when, cid))
            c.execute("UPDATE field_team SET status='en_route', updated_at=now() WHERE id=%s", (t["id"],))
            _event(c, cid, t["id"], "en_route", "Yola çıktı", when)
            _notice(c, cid, "en_route")
        elif a == "arrived":
            d = _distance(c, cid, body.lon, body.lat)
            c.execute("""UPDATE complaint SET status='in_progress', arrived_at=coalesce(arrived_at,%s),
                         started_at=coalesce(started_at,%s), arrival_distance_m=%s WHERE id=%s""", (when, when, d, cid))
            upd = "UPDATE field_team SET status='on_site', updated_at=now()"
            if body.lon is not None and body.lat is not None:
                c.execute(upd + ", geom=ST_SetSRID(ST_MakePoint(%s,%s),4326) WHERE id=%s", (body.lon, body.lat, t["id"]))
            else:
                c.execute(upd + " WHERE id=%s", (t["id"],))
            _event(c, cid, t["id"], "in_progress", f"Sahaya vardı{f' ({d} m)' if d is not None else ''}", when)
            res["distance_m"] = d
        elif a == "photo":
            res.update(_photo(c, k, t, body, when))
        elif a == "close":
            ok = c.execute("SELECT count(*) AS n FROM complaint_photo WHERE complaint_id=%s", (cid,)).fetchone()["n"]
            if not ok:
                raise HTTPException(422, "İş fotoğrafsız kapatılamaz: konumlu ve saatli en az bir fotoğraf ekleyin")
            note = body.note or "Saha ekibi çözdü"
            c.execute("""UPDATE complaint SET status='resolved', resolved_at=%s, resolution_note=%s,
                         started_at=coalesce(started_at,%s) WHERE id=%s""", (when, note, when, cid))
            c.execute("UPDATE field_team SET status='available', updated_at=now() WHERE id=%s", (t["id"],))
            _event(c, cid, t["id"], "resolved", note, when)
            _notice(c, cid, "resolved")
            audit.append(c, t["id"], me.tenant, "complaint.resolved.field", {"id": cid, "photos": ok})
        c.execute("INSERT INTO field_action (client_action_id, complaint_id, team_id, action, client_ts, result) "
                  "VALUES (%s,%s,%s,%s,%s,%s)", (body.client_action_id, cid, t["id"], a, body.client_ts, Jsonb(res)))
    return res


def _event(c, cid, actor, status, note, ts):
    c.execute("INSERT INTO complaint_event (complaint_id, ts, actor, status, note) VALUES (%s,%s,%s,%s,%s)",
              (cid, ts, actor, status, note))


def _notice(c, cid, kind):
    c.execute("INSERT INTO citizen_notice (complaint_id, kind, text) VALUES (%s,%s,%s)",
              (cid, kind, NOTICE[kind].format(id=cid)))


def _photo(c, k, t, body: ActionIn, when) -> dict:
    if not body.photo:
        raise HTTPException(422, "Fotoğraf eksik")
    if body.lon is None or body.lat is None:
        raise HTTPException(422, "Fotoğrafın konumu yok: telefonda konum izni gerekli")
    m = DATA_URL.match(body.photo)
    if not m:
        raise HTTPException(422, "Fotoğraf JPEG, PNG ya da WEBP olmalı")
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except ValueError:
        raise HTTPException(422, "Fotoğraf okunamadı")
    if len(raw) > PHOTO_MAX_BYTES:
        raise HTTPException(413, "Fotoğraf 3 MB'tan büyük")
    d = _distance(c, k["id"], body.lon, body.lat)
    if d is not None and d > PHOTO_MAX_DISTANCE_M:
        raise HTTPException(422, f"Fotoğraf iş yerinden {d} m uzakta çekilmiş (en çok {PHOTO_MAX_DISTANCE_M} m)")
    digest = hashlib.sha256(raw).hexdigest()
    r = c.execute("""INSERT INTO complaint_photo (complaint_id, team_id, taken_at, geom, distance_m, mime, sha256, bytes)
                     VALUES (%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326), %s,%s,%s,%s) RETURNING id""",
                  (k["id"], t["id"], when, body.lon, body.lat, d if d is not None else -1, m.group(1), digest, raw)).fetchone()
    return {"photo_id": r["id"], "distance_m": d, "sha256": digest, "taken_at": when.isoformat()}
