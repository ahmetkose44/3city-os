"""Vatandaş süper uygulaması (Pekin'in "Jingtong" uygulaması ve 12345 hattı örneği).

Tek uygulamada: talep / şikâyet açma ve takip, sonucu puanlama, e-belediye başvuruları, randevu, mahalle uyarıları,
mahalle karnesi, yakındaki toplanma alanı, durak ve kurumlar.

Giriş: telefon + tek kullanımlık kod. Geliştirme kipinde kod yanıtta döner (CITIZEN_OTP_DEV=1); üretimde SMS sağlayıcısı
ya da e-Devlet Kapısı ile giriş kullanılır. Telefon numarası saklanmaz, tuzlu özeti tutulur (KVKK).
Vatandaş uçları kiracıdan bağımsızdır; her sorgu citizen_id ile süzülür.
"""
import hashlib
import os
import re
import secrets
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import audit, city
from ..city import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN
from .common import Ident, Identity, tenant_tx
from .complaints import CATEGORIES, STATUS_TR, ComplaintIn, create
from .performance import neighborhood_scores
from .. import config, demo

router = APIRouter(prefix="/api/v1/citizen", tags=["citizen"])
admin = APIRouter(prefix="/api/v1/citizen-admin", tags=["citizen"])

PEPPER = os.environ.get("CITIZEN_PEPPER", "3city-dev-pepper")
OTP_DEV = os.environ.get("CITIZEN_OTP_DEV", "1") == "1"
TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
PHONE = re.compile(r"^5\d{9}$")
demo.apply("routers.citizen", globals())
APP_STATUS_TR = {"received": "Alındı", "review": "İnceleniyor", "approved": "Onaylandı", "rejected": "Reddedildi",
                 "completed": "Tamamlandı"}
SLOT_MIN = 30
DAY_START, DAY_END = time(9, 0), time(16, 30)


def _phone(raw: str) -> str:
    d = re.sub(r"\D", "", raw)
    d = d[-10:] if len(d) >= 10 else d
    if not PHONE.match(d):
        raise HTTPException(422, "Cep telefonu 5XX XXX XX XX biçiminde olmalı")
    return d


def _h(s: str) -> str:
    return hashlib.sha256((PEPPER + s).encode()).hexdigest()


class OtpIn(BaseModel):
    phone: str = Field(max_length=20)


@router.post("/otp")
def otp(body: OtpIn):
    ph = _h(_phone(body.phone))
    code = "123456" if OTP_DEV else f"{secrets.randbelow(10**6):06d}"
    with tenant_tx(config.METRO) as c:
        c.execute("""INSERT INTO citizen_otp (phone_hash, code_hash, expires_at) VALUES (%s,%s, now() + interval '5 minutes')
                     ON CONFLICT (phone_hash) DO UPDATE SET code_hash=EXCLUDED.code_hash, expires_at=EXCLUDED.expires_at, attempts=0""",
                  (ph, _h(code)))
    # Üretimde kod SMS ile gider (notifier sağlayıcısı); geliştirmede ekranda gösterilir
    return {"sent": True, "expires_in_s": 300, **({"dev_code": code} if OTP_DEV else {})}


class VerifyIn(BaseModel):
    phone: str = Field(max_length=20)
    code: str = Field(pattern=r"^\d{6}$")
    consent: bool = False


@router.post("/verify")
def verify(body: VerifyIn):
    raw = _phone(body.phone)
    ph = _h(raw)
    with tenant_tx(config.METRO) as c:
        o = c.execute("SELECT * FROM citizen_otp WHERE phone_hash=%s FOR UPDATE", (ph,)).fetchone()
        if not o or o["expires_at"] < datetime.now(timezone.utc) or o["attempts"] >= 5:
            raise HTTPException(401, "Kodun süresi doldu, yeniden isteyin")
        if o["code_hash"] != _h(body.code):
            c.execute("UPDATE citizen_otp SET attempts=attempts+1 WHERE phone_hash=%s", (ph,))
            raise HTTPException(401, "Kod hatalı")
        c.execute("DELETE FROM citizen_otp WHERE phone_hash=%s", (ph,))
        ct = c.execute("SELECT id FROM citizen WHERE phone_hash=%s", (ph,)).fetchone()
        if not ct:
            if not body.consent:
                raise HTTPException(422, "İlk girişte KVKK aydınlatma metnini onaylayın")
            ct = c.execute("INSERT INTO citizen (phone_hash, phone_last4) VALUES (%s,%s) RETURNING id", (ph, raw[-4:])).fetchone()
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO citizen_session (token_hash, citizen_id, expires_at) VALUES (%s,%s, now() + interval '30 days')",
                  (_h(token), ct["id"]))
    return {"token": token, "citizen": _profile(ct["id"])}


def current(x_citizen_token: str | None = Header(default=None)) -> int:
    if not x_citizen_token:
        raise HTTPException(401, "Giriş gerekli")
    with tenant_tx(config.METRO) as c:
        r = c.execute("SELECT citizen_id FROM citizen_session WHERE token_hash=%s AND expires_at > now()",
                      (_h(x_citizen_token),)).fetchone()
    if not r:
        raise HTTPException(401, "Oturum süresi doldu, yeniden giriş yapın")
    return r["citizen_id"]


Citizen = Depends(current)


def _profile(cid: int) -> dict:
    with tenant_tx(config.METRO) as c:
        return c.execute("""SELECT c.id, c.full_name, c.phone_last4, c.neighborhood_id, n.name AS neighborhood, n.tenant_id,
                                   ST_X(ST_PointOnSurface(n.geom)) AS lon, ST_Y(ST_PointOnSurface(n.geom)) AS lat
                            FROM citizen c LEFT JOIN neighborhood n ON n.id = c.neighborhood_id WHERE c.id=%s""", (cid,)).fetchone()


@router.get("/me")
def me(cid: int = Citizen):
    return _profile(cid)


class MeIn(BaseModel):
    full_name: str | None = Field(default=None, max_length=80)
    neighborhood_id: str | None = Field(default=None, max_length=80)


@router.patch("/me")
def update_me(body: MeIn, cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        if body.neighborhood_id and not c.execute("SELECT 1 FROM neighborhood WHERE id=%s", (body.neighborhood_id,)).fetchone():
            raise HTTPException(422, "Mahalle bulunamadı")
        c.execute("UPDATE citizen SET full_name=coalesce(%s, full_name), neighborhood_id=coalesce(%s, neighborhood_id) WHERE id=%s",
                  (body.full_name, body.neighborhood_id, cid))
    return _profile(cid)


@router.post("/logout")
def logout(x_citizen_token: str | None = Header(default=None)):
    if x_citizen_token:
        with tenant_tx(config.METRO) as c:
            c.execute("DELETE FROM citizen_session WHERE token_hash=%s", (_h(x_citizen_token),))
    return {"ok": True}


@router.get("/neighborhoods")
def neighborhoods():
    with tenant_tx(config.METRO) as c:
        return c.execute("""SELECT n.id, n.name, t.name AS district FROM neighborhood n JOIN tenant t ON t.id = n.tenant_id
                            ORDER BY n.name""").fetchall()


@router.get("/home")
def home(cid: int = Citizen):
    p = _profile(cid)
    out: dict = {"me": p, "mahallem": None, "alerts": [], "works": []}
    with tenant_tx(config.METRO) as c:
        out["open_requests"] = c.execute("""SELECT count(*) AS n FROM complaint WHERE citizen_id=%s
                                            AND status NOT IN ('resolved','rejected')""", (cid,)).fetchone()["n"]
        out["to_rate"] = c.execute("""SELECT count(*) AS n FROM complaint WHERE citizen_id=%s AND status='resolved'
                                      AND citizen_rating IS NULL""", (cid,)).fetchone()["n"]
        out["next_appointment"] = c.execute("""SELECT a.id, a.slot_at, e.name FROM citizen_appointment a JOIN eservice e ON e.code = a.service_code
                                               WHERE a.citizen_id=%s AND a.status='booked' AND a.slot_at > now() ORDER BY a.slot_at LIMIT 1""",
                                            (cid,)).fetchone()
        if p and p["neighborhood_id"]:
            out["alerts"] = c.execute("""SELECT id, event, severity, headline, body, created_at FROM alert
                                         WHERE created_at > now() - interval '72 hours' AND status IN ('sending','sent')
                                           AND (%s = ANY(neighborhoods) OR (cardinality(neighborhoods) = 0 AND (tenant_id = %s OR is_metro(tenant_id))))
                                         ORDER BY created_at DESC LIMIT 5""", (p["neighborhood_id"], p["tenant_id"])).fetchall()
            out["works"] = c.execute("""SELECT w.work, w.road_name, w.owner_org, w.kind, w.ends_on,
                                               round(ST_Distance(w.geom::geography, ST_PointOnSurface(n.geom)::geography))::int AS m
                                        FROM road_work w, neighborhood n WHERE n.id=%s AND w.ends_on >= current_date
                                          AND ST_DWithin(w.geom::geography, ST_PointOnSurface(n.geom)::geography, 2500)
                                        ORDER BY m LIMIT 4""", (p["neighborhood_id"],)).fetchall()
    if p and p["neighborhood_id"]:
        L = neighborhood_scores(30)
        nb = next((o for o in L if o["id"] == p["neighborhood_id"]), None)
        if nb:
            scored = [o for o in L if o["score"] is not None]
            out["mahallem"] = {k: nb.get(k) for k in ("name", "score", "rank", "n", "sla_pct", "resolve_median_h", "rating", "trend")}
            out["mahallem"]["of"] = len(scored)
            out["mahallem"]["city"] = round(sum(o["score"] for o in scored) / len(scored)) if scored else None
    return out


# ---------- talepler ----------

class RequestIn(BaseModel):
    category: str
    description: str = Field(min_length=5, max_length=1000)
    lon: float | None = Field(default=None, ge=LON_MIN, le=LON_MAX)
    lat: float | None = Field(default=None, ge=LAT_MIN, le=LAT_MAX)
    photo: str | None = Field(default=None, max_length=5_000_000)


@router.get("/categories")
def categories():
    return [{"code": k, "name": v[0], "sla_h": v[2]} for k, v in CATEGORIES.items() if k != "sosyal_ziyaret"]


@router.post("/requests", status_code=201)
def new_request(body: RequestIn, cid: int = Citizen):
    if body.category not in CATEGORIES or body.category == "sosyal_ziyaret":
        raise HTTPException(422, "Geçersiz konu")
    p = _profile(cid)
    lon, lat = body.lon, body.lat
    if lon is None and p and p["neighborhood_id"]:
        lon, lat = p["lon"], p["lat"]
    with tenant_tx(config.METRO) as c:
        r = create(c, ComplaintIn(channel="mobil", category=body.category, description=body.description, lon=lon, lat=lat,
                                  citizen_ref=f"VAT-{cid}"), f"vatandas:{cid}")
        c.execute("UPDATE complaint SET citizen_id=%s WHERE id=%s", (cid, r["id"]))
        if body.photo:
            from .grid import _store_photo
            ph = _store_photo(c, r["id"], None, datetime.now(timezone.utc), lon or 0, lat or 0, body.photo)
            c.execute("UPDATE complaint_photo SET uploaded_by=%s WHERE id=%s", (f"vatandas:{cid}", ph["photo_id"]))
        c.execute("INSERT INTO citizen_notice (complaint_id, kind, text) VALUES (%s,'received',%s)",
                  (r["id"], city.say(f"{r['id']} numaralı talebiniz alındı.", f"Your request {r['id']} was received.")))
    return {"id": r["id"], "unit": r["unit"], "sla_h": CATEGORIES[body.category][2]}


@router.get("/requests")
def my_requests(cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        rows = c.execute("""SELECT k.id, k.category, k.description, k.status, k.created_at, k.sla_due, k.resolved_at, k.resolution_note,
                                   k.citizen_rating, k.verify_status, n.name AS neighborhood
                            FROM complaint k LEFT JOIN neighborhood n ON n.id = k.neighborhood_id
                            WHERE k.citizen_id=%s ORDER BY k.created_at DESC LIMIT 50""", (cid,)).fetchall()
        ev = c.execute("""SELECT complaint_id, ts, status, note FROM complaint_event
                          WHERE complaint_id = ANY(%s) ORDER BY ts""", ([r["id"] for r in rows],)).fetchall()
    steps: dict[str, list] = {}
    for e in ev:  # vatandaşa iç not ve ekip kodu gösterilmez, yalnız adım ve zaman
        steps.setdefault(e["complaint_id"], []).append({"ts": e["ts"], "status": e["status"], "label": STATUS_TR.get(e["status"], e["status"]),
                                                        "verified": bool(e["note"] and "teyit" in e["note"].lower())})
    for r in rows:
        r["category_tr"] = CATEGORIES.get(r["category"], (r["category"],))[0]
        r["status_tr"] = STATUS_TR.get(r["status"], r["status"])
        r["timeline"] = steps.get(r["id"], [])
    return rows


class RateIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=500)


@router.post("/requests/{rid}/rate")
def rate(rid: str, body: RateIn, cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        k = c.execute("SELECT status, citizen_rating FROM complaint WHERE id=%s AND citizen_id=%s FOR UPDATE", (rid, cid)).fetchone()
        if not k:
            raise HTTPException(404, "Talep bulunamadı")
        if k["status"] != "resolved":
            raise HTTPException(409, "Talep çözülünce puanlanabilir")
        if k["citizen_rating"]:
            raise HTTPException(409, "Bu talep zaten puanlandı")
        c.execute("UPDATE complaint SET citizen_rating=%s, citizen_comment=%s, rated_at=now() WHERE id=%s",
                  (body.rating, body.comment, rid))
        if body.rating <= 2:  # memnun değilse kayıt amire düşer
            c.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,'resolved',%s)",
                      (rid, f"vatandas:{cid}", f"Vatandaş memnun değil ({body.rating}/5): {body.comment or 'açıklama yok'}"))
    return {"ok": True}


@router.get("/notices")
def notices(cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        return c.execute("""SELECT n.id, n.complaint_id, n.kind, n.text, n.created_at FROM citizen_notice n
                            JOIN complaint k ON k.id = n.complaint_id WHERE k.citizen_id=%s ORDER BY n.created_at DESC LIMIT 30""",
                         (cid,)).fetchall()


# ---------- e-hizmetler ve randevu ----------

@router.get("/services")
def services():
    with tenant_tx(config.METRO) as c:
        return c.execute("SELECT * FROM eservice ORDER BY kind, name").fetchall()


def _service(c, code: str, cid: int) -> tuple[dict, str]:
    s = c.execute("SELECT * FROM eservice WHERE code=%s", (code,)).fetchone()
    if not s:
        raise HTTPException(404, "Hizmet bulunamadı")
    if s["scope"] == "bb":
        return s, config.METRO
    p = c.execute("SELECT n.tenant_id FROM citizen c JOIN neighborhood n ON n.id = c.neighborhood_id WHERE c.id=%s", (cid,)).fetchone()
    if not p:
        raise HTTPException(422, "Bu hizmet ilçe belediyesinden verilir: önce mahallenizi seçin")
    return s, p["tenant_id"]


class ApplicationIn(BaseModel):
    service_code: str
    payload: dict = Field(default_factory=dict)


@router.post("/applications", status_code=201)
def apply(body: ApplicationIn, cid: int = Citizen):
    if len(str(body.payload)) > 4000:
        raise HTTPException(413, "Form çok uzun")
    with tenant_tx(config.METRO) as c:
        s, tenant = _service(c, body.service_code, cid)
        if s["kind"] != "application":
            raise HTTPException(422, "Bu hizmet başvuru almıyor")
        aid = "BSV-" + str(c.execute("SELECT nextval('citizen_application_seq') AS n").fetchone()["n"])
        c.execute("""INSERT INTO citizen_application (id, citizen_id, service_code, tenant_id, payload, due_at)
                     VALUES (%s,%s,%s,%s,%s, now() + make_interval(days => %s))""",
                  (aid, cid, s["code"], tenant, Jsonb({k: str(v)[:300] for k, v in body.payload.items()}), s["sla_days"]))
    return {"id": aid, "tenant_id": tenant, "sla_days": s["sla_days"]}


@router.get("/applications")
def my_applications(cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        rows = c.execute("""SELECT a.id, a.service_code, e.name AS service, e.unit, a.status, a.note, a.created_at, a.updated_at, a.due_at
                            FROM citizen_application a JOIN eservice e ON e.code = a.service_code
                            WHERE a.citizen_id=%s ORDER BY a.created_at DESC""", (cid,)).fetchall()
    for r in rows:
        r["status_tr"] = APP_STATUS_TR[r["status"]]
    return rows


def _busy_demo(code: str, tenant: str, slot: datetime) -> bool:
    """Takvim boş görünmesin: TEMSİLİ olarak slotların yaklaşık üçte biri dolu."""
    return int(hashlib.md5(f"{code}{tenant}{slot.isoformat()}".encode()).hexdigest()[:4], 16) / 0xFFFF < 0.33


@router.get("/appointments/slots")
def slots(service: str, day: date = Query(...), cid: int = Citizen):
    today = datetime.now(TR).date()
    if day < today or day > today + timedelta(days=30):
        raise HTTPException(422, "Randevu bugünden itibaren 30 gün içinde alınabilir")
    with tenant_tx(config.METRO) as c:
        s, tenant = _service(c, service, cid)
        if s["kind"] != "appointment":
            raise HTTPException(422, "Bu hizmet randevu ile verilmiyor")
        taken = {r["slot_at"] for r in c.execute("""SELECT slot_at FROM citizen_appointment WHERE service_code=%s AND tenant_id=%s
                                                    AND status='booked' AND slot_at::date BETWEEN %s AND %s""",
                                                 (service, tenant, day - timedelta(days=1), day + timedelta(days=1))).fetchall()}
    out = []
    if day.weekday() < 5:
        t = datetime.combine(day, DAY_START, TR)
        now = datetime.now(TR)
        while t.time() <= DAY_END:
            if t.time() < time(12, 0) or t.time() >= time(13, 0):   # öğle arası
                free = t > now + timedelta(minutes=30) and t not in taken and not _busy_demo(service, tenant, t)
                out.append({"slot_at": t.isoformat(), "free": free})
            t += timedelta(minutes=SLOT_MIN)
    return {"service": s["name"], "tenant_id": tenant, "day": day.isoformat(), "slots": out}


class BookIn(BaseModel):
    service_code: str
    slot_at: datetime


@router.post("/appointments", status_code=201)
def book(body: BookIn, cid: int = Citizen):
    slot = body.slot_at if body.slot_at.tzinfo else body.slot_at.replace(tzinfo=TR)
    with tenant_tx(config.METRO) as c:
        s, tenant = _service(c, body.service_code, cid)
        if s["kind"] != "appointment":
            raise HTTPException(422, "Bu hizmet randevu ile verilmiyor")
        local = slot.astimezone(TR)
        if (local.weekday() >= 5 or not (DAY_START <= local.time() <= DAY_END) or local.minute % SLOT_MIN
                or slot < datetime.now(timezone.utc) or _busy_demo(s["code"], tenant, local)):
            raise HTTPException(409, "Bu saat uygun değil")
        if c.execute("""SELECT 1 FROM citizen_appointment WHERE citizen_id=%s AND service_code=%s AND status='booked'
                        AND slot_at > now()""", (cid, s["code"])).fetchone():
            raise HTTPException(409, "Bu hizmet için zaten ileri tarihli randevunuz var")
        try:
            with c.transaction():
                r = c.execute("""INSERT INTO citizen_appointment (citizen_id, service_code, tenant_id, slot_at)
                                 VALUES (%s,%s,%s,%s) RETURNING id""", (cid, s["code"], tenant, slot)).fetchone()
        except Exception:
            raise HTTPException(409, "Bu saat az önce doldu, başka saat seçin")
    return {"id": r["id"], "service": s["name"], "slot_at": local.isoformat(), "tenant_id": tenant}


@router.get("/appointments")
def my_appointments(cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        return c.execute("""SELECT a.id, a.service_code, e.name AS service, e.unit, a.slot_at, a.status, a.tenant_id
                            FROM citizen_appointment a JOIN eservice e ON e.code = a.service_code
                            WHERE a.citizen_id=%s ORDER BY a.slot_at DESC LIMIT 30""", (cid,)).fetchall()


@router.post("/appointments/{aid}/cancel")
def cancel(aid: int, cid: int = Citizen):
    with tenant_tx(config.METRO) as c:
        r = c.execute("""UPDATE citizen_appointment SET status='cancelled' WHERE id=%s AND citizen_id=%s AND status='booked'
                         AND slot_at > now() RETURNING id""", (aid, cid)).fetchone()
    if not r:
        raise HTTPException(404, "İptal edilecek randevu yok")
    return {"ok": True}


# ---------- yakınımda ----------

@router.get("/nearby")
def nearby(lon: float = Query(ge=LON_MIN, le=LON_MAX), lat: float = Query(ge=LAT_MIN, le=LAT_MAX), cid: int = Citizen):
    pt = "ST_SetSRID(ST_MakePoint(%(x)s,%(y)s),4326)"
    q = {"x": lon, "y": lat}
    with tenant_tx(config.METRO) as c:
        assembly = c.execute(f"""SELECT name, ST_X(ST_Centroid(geom)) AS lon, ST_Y(ST_Centroid(geom)) AS lat,
                                        round(ST_Distance(geom::geography, {pt}::geography))::int AS m
                                 FROM asset WHERE type='AssemblyArea' ORDER BY geom <-> {pt} LIMIT 2""", q).fetchall()
        stops = c.execute(f"""SELECT s.name, s.line_id, l.name AS line, ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat,
                                     round(ST_Distance(s.geom::geography, {pt}::geography))::int AS m
                              FROM transit_stop s JOIN transit_line l ON l.id = s.line_id WHERE s.name IS NOT NULL ORDER BY s.geom <-> {pt} LIMIT 3""", q).fetchall()
        poi = c.execute(f"""SELECT DISTINCT ON (category) category, name, ST_X(geom) AS lon, ST_Y(geom) AS lat,
                                   round(ST_Distance(geom::geography, {pt}::geography))::int AS m
                            FROM poi WHERE name IS NOT NULL AND category IN ('saglik','emniyet','belediye','okul','park','ibadet')
                              AND ST_DWithin(geom::geography, {pt}::geography, 5000)
                            ORDER BY category, geom <-> {pt}""", q).fetchall()
    return {"assembly": assembly, "stops": stops, "poi": sorted(poi, key=lambda r: r["m"]),
            "note": "Toplanma alanları bu kurulumda TEMSİLİ; AFAD toplanma alanı listesiyle değişecek."}


# ---------- belediye tarafı ----------

@admin.get("/summary")
def summary(me: Identity = Ident):
    with tenant_tx(config.METRO) as c:
        t = None if me.tenant == config.METRO else me.tenant
        cit = c.execute("""SELECT count(*) AS n, count(*) FILTER (WHERE created_at > now() - interval '7 days') AS new7 FROM citizen c
                           LEFT JOIN neighborhood n ON n.id = c.neighborhood_id WHERE %(t)s::text IS NULL OR n.tenant_id = %(t)s""",
                        {"t": t}).fetchone()
        req = c.execute("""SELECT count(*) FILTER (WHERE channel='mobil' AND created_at > now() - interval '30 days') AS app30,
                                  count(*) FILTER (WHERE citizen_rating IS NOT NULL AND rated_at > now() - interval '30 days') AS rated30,
                                  round(avg(citizen_rating) FILTER (WHERE rated_at > now() - interval '30 days'), 2)::float AS rating30,
                                  count(*) FILTER (WHERE citizen_rating <= 2 AND rated_at > now() - interval '30 days') AS unhappy30
                           FROM complaint WHERE (%(t)s::text IS NULL OR tenant_id = %(t)s)""", {"t": t}).fetchone()
        apps = c.execute("""SELECT a.id, e.name AS service, a.status, a.created_at, a.due_at, a.tenant_id, a.note
                            FROM citizen_application a JOIN eservice e ON e.code = a.service_code
                            WHERE %(t)s::text IS NULL OR a.tenant_id = %(t)s ORDER BY a.created_at DESC LIMIT 30""", {"t": t}).fetchall()
        appts = c.execute("""SELECT a.id, e.name AS service, a.slot_at, a.status, a.tenant_id FROM citizen_appointment a
                             JOIN eservice e ON e.code = a.service_code WHERE a.status='booked' AND a.slot_at > now()
                               AND (%(t)s::text IS NULL OR a.tenant_id = %(t)s) ORDER BY a.slot_at LIMIT 20""", {"t": t}).fetchall()
        unhappy = c.execute("""SELECT id, category, citizen_rating, citizen_comment, rated_at FROM complaint
                               WHERE citizen_rating <= 2 AND rated_at > now() - interval '30 days'
                                 AND (%(t)s::text IS NULL OR tenant_id = %(t)s) ORDER BY rated_at DESC LIMIT 10""", {"t": t}).fetchall()
    for a in apps:
        a["status_tr"] = APP_STATUS_TR[a["status"]]
    for k in unhappy:
        k["category_tr"] = CATEGORIES.get(k["category"], (k["category"],))[0]
    return {"citizens": cit["n"], "new_citizens_7d": cit["new7"], **req, "applications": apps, "appointments": appts,
            "unhappy": unhappy}


class AppStatusIn(BaseModel):
    status: str = Field(pattern="^(review|approved|rejected|completed)$")
    note: str | None = Field(default=None, max_length=500)


@admin.post("/applications/{aid}/status")
def set_status(aid: str, body: AppStatusIn, me: Identity = Ident):
    with tenant_tx(config.METRO) as c:
        a = c.execute("SELECT tenant_id FROM citizen_application WHERE id=%s", (aid,)).fetchone()
        if not a or (me.tenant != config.METRO and a["tenant_id"] != me.tenant):
            raise HTTPException(404, "Başvuru bulunamadı")
        c.execute("UPDATE citizen_application SET status=%s, note=coalesce(%s, note), updated_at=now() WHERE id=%s",
                  (body.status, body.note, aid))
        audit.append(c, me.user, me.tenant, "citizen.application.status", {"id": aid, "status": body.status})
    return {"ok": True}
