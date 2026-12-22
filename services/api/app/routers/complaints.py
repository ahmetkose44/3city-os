"""İhbar ve şikâyet yönetimi: ALO 153, Beyaz Masa, web, mobil, CİMER, sosyal medya.

Entegrasyon noktası: çağrı merkezi / Beyaz Masa yazılımı her yeni kaydı POST /api/v1/complaints ile gönderir
(veya bir web kancası bu ucu çağırır). Vatandaşın adı ve telefonu burada tutulmaz; citizen_ref çağrı
merkezi kaydına referanstır (KVKK).
"""
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .. import audit
from ..city import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN
from .common import Ident, Identity, feature_collection, tenant_tx
from .. import config

router = APIRouter(prefix="/api/v1/complaints", tags=["complaints"])

CATEGORIES = {
    "su_ariza": ("Su arızası / kesinti", "su", 6), "kanalizasyon": ("Kanalizasyon", "su", 12),
    "yol_kaldirim": ("Yol / kaldırım", "fen", 72), "temizlik": ("Çöp / temizlik", "temizlik", 24),
    "aydinlatma": ("Sokak aydınlatma", "fen", 48), "gurultu": ("Gürültü", "zabita", 24),
    "zabita": ("Zabıta (işgal, seyyar)", "zabita", 24), "park": ("Park / bahçe", "park", 72),
    "ulasim": ("Toplu ulaşım", "ulasim", 48), "diger": ("Diğer", "fen", 72),
    "sosyal_ziyaret": ("Sosyal hizmet ziyareti", "sosyal", 24),
    "hava_kirliligi": ("Hava kirliliği / açık yakma", "zabita", 6),
}  # kod: (ad, birim, hedef çözüm süresi saat) TEMSİLİ SLA'lar, belediye hizmet standartlarıyla güncellenecek
# 5216: su, kanalizasyon ve toplu ulaşım Büyükşehir'in; diğerleri mahallenin bağlı olduğu ilçenin
METRO_UNITS = {"su", "ulasim"}
CHANNELS = {"alo153": "ALO 153", "beyaz_masa": "Beyaz Masa", "web": "Web", "mobil": "Mobil uygulama",
            "cimer": "CİMER", "sosyal_medya": "Sosyal medya", "e_posta": "E-posta",
            "sosyal_hizmet": "Sosyal hizmet kaydı", "grid": "Grid görevlisi", "sensor": "Sensör ağı"}
STATUS_TR = {"received": "Alındı", "assigned": "Ekip atandı", "in_progress": "Çalışılıyor", "resolved": "Çözüldü",
             "rejected": "Reddedildi"}
FLOW = ["received", "assigned", "in_progress", "resolved"]


class ComplaintIn(BaseModel):
    channel: str
    category: str
    description: str = Field(min_length=5, max_length=1000)
    lon: float | None = Field(default=None, ge=LON_MIN, le=LON_MAX)
    lat: float | None = Field(default=None, ge=LAT_MIN, le=LAT_MAX)
    priority: int = Field(default=2, ge=1, le=3)
    citizen_ref: str | None = Field(default=None, max_length=80)


def nearest_team(c, unit: str, owner: str, lon: float | None, lat: float | None) -> str | None:
    """Sorumlu belediyenin o birimdeki ekiplerinden: önce boşta olan, sonra en yakın, sonra en az işi olan."""
    r = c.execute("""
        SELECT t.id FROM field_team t WHERE t.unit=%(u)s AND t.tenant_id=%(o)s AND t.status <> 'off_duty'
        ORDER BY (t.status = 'available') DESC,
                 CASE WHEN %(x)s::float IS NULL THEN 0
                      ELSE ST_Distance(t.geom::geography, ST_SetSRID(ST_MakePoint(%(x)s, %(y)s), 4326)::geography) END,
                 (SELECT count(*) FROM complaint k WHERE k.team_id = t.id AND k.status IN ('assigned','in_progress'))
        LIMIT 1""", {"u": unit, "o": owner, "x": lon, "y": lat}).fetchone()
    return r["id"] if r else None


def create(c, body: ComplaintIn, actor: str, is_mock: bool = False, *, source_system: str | None = None,
           external_id: str | None = None, source_created_at=None, address: str | None = None,
           neighborhood_name: str | None = None, auto_assign: bool = False, owner: str | None = None,
           social_person_id: str | None = None) -> dict:
    if body.channel not in CHANNELS or body.category not in CATEGORIES:
        raise HTTPException(422, "Geçersiz kanal veya kategori")
    nb, lon, lat = None, body.lon, body.lat
    if lon is not None and lat is not None:
        nb = c.execute("SELECT id, tenant_id FROM neighborhood WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                       (lon, lat)).fetchone()
    elif neighborhood_name:  # çağrı merkezi çoğu zaman yalnız mahalle adı verir: mahallenin iç noktasına konur
        nb = c.execute("""SELECT id, tenant_id, ST_X(ST_PointOnSurface(geom)) AS x, ST_Y(ST_PointOnSurface(geom)) AS y
                          FROM neighborhood WHERE lower(name) = lower(%s) OR lower(name) = lower(%s) || ' mahallesi'
                          ORDER BY population DESC NULLS LAST LIMIT 1""", (neighborhood_name, neighborhood_name)).fetchone()
        if nb:
            lon, lat = nb["x"], nb["y"]
    unit, sla_h = CATEGORIES[body.category][1], CATEGORIES[body.category][2]
    owner = owner or (config.METRO if unit in METRO_UNITS or not nb else nb["tenant_id"])
    if body.priority == 3:
        sla_h = min(sla_h, 4)
    team = nearest_team(c, unit, owner, lon, lat)
    cid = "IHB-" + str(c.execute("SELECT nextval('complaint_seq') AS n").fetchone()["n"])
    c.execute("""INSERT INTO complaint (id, tenant_id, channel, category, description, citizen_ref, priority, neighborhood_id,
                 geom, sla_due, is_mock, source_system, external_id, source_created_at, address, suggested_team_id, created_at,
                 social_person_id)
                 VALUES (%(id)s,%(t)s,%(ch)s,%(cat)s,%(d)s,%(ref)s,%(p)s,%(nb)s,
                 CASE WHEN %(x)s::float IS NULL THEN NULL ELSE ST_SetSRID(ST_MakePoint(%(x)s,%(y)s),4326) END,
                 coalesce(%(sc)s, now()) + make_interval(hours => %(sla)s), %(mock)s, %(ss)s, %(ext)s, %(sc)s, %(addr)s,
                 %(team)s, coalesce(%(sc)s, now()), %(sp)s)""",
              {"id": cid, "t": owner, "ch": body.channel, "cat": body.category, "d": body.description,
               "ref": body.citizen_ref, "p": body.priority, "nb": nb["id"] if nb else None, "x": lon, "y": lat,
               "sla": sla_h, "mock": is_mock, "ss": source_system, "ext": external_id, "sc": source_created_at,
               "addr": address, "team": team, "sp": social_person_id})
    c.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,'received',%s)",
              (cid, actor, CHANNELS[body.channel] + (f" #{external_id}" if external_id else "")))
    if auto_assign and team:
        c.execute("UPDATE complaint SET team_id=%s, status='assigned', assigned_at=now() WHERE id=%s", (team, cid))
        c.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,'otomatik.yonlendirme','assigned',%s)",
                  (cid, team))
    return {"id": cid, "tenant_id": owner, "unit": unit, "suggested_team": team, "assigned": bool(auto_assign and team)}


@router.post("", status_code=201)
def receive(body: ComplaintIn, me: Identity = Ident):
    # Büyükşehir yetkisindeki kayıt ilçeden gelse de Büyükşehir'e yazılır: yönetici kimliğiyle değil,
    # RLS'in izin verdiği kiracı olarak yazabilmek için kaydı açan Büyükşehir olarak işlenir.
    with tenant_tx(config.METRO) as c:
        r = create(c, body, me.user)
        audit.append(c, me.user, me.tenant, "complaint.receive", {"id": r["id"], "routed_to": r["tenant_id"]})
    return r


@router.get("")
def list_complaints(hours: int = Query(72, le=24 * 30), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT k.id, k.tenant_id, k.channel, k.category, k.description, k.priority, k.status, k.team_id, t.name AS team,
                   k.suggested_team_id, st.name AS suggested_team, k.en_route_at, k.arrived_at,
                   (SELECT count(*) FROM complaint_photo ph WHERE ph.complaint_id = k.id) AS photos, k.source_system, k.external_id, k.address,
                   n.name AS neighborhood, k.sla_due, k.created_at, k.assigned_at, k.resolved_at, k.resolution_note, k.is_mock,
                   (k.status NOT IN ('resolved','rejected') AND k.sla_due < now())
                     OR (k.resolved_at IS NOT NULL AND k.resolved_at > k.sla_due) AS sla_breached,
                   round(extract(epoch FROM coalesce(k.resolved_at, now()) - k.created_at) / 3600, 1) AS age_h,
                   ST_AsGeoJSON(k.geom, 6) AS geom
            FROM complaint k LEFT JOIN field_team t ON t.id = k.team_id LEFT JOIN field_team st ON st.id = k.suggested_team_id
            LEFT JOIN neighborhood n ON n.id = k.neighborhood_id
            WHERE k.created_at > now() - make_interval(hours => %s) OR k.status NOT IN ('resolved','rejected')
            ORDER BY (k.status IN ('resolved','rejected')), k.priority DESC, k.created_at DESC LIMIT 300""", (hours,)).fetchall()
        stats = c.execute("""
            SELECT count(*) FILTER (WHERE status NOT IN ('resolved','rejected')) AS open,
                   count(*) FILTER (WHERE status = 'received') AS waiting,
                   count(*) FILTER (WHERE status NOT IN ('resolved','rejected') AND sla_due < now()) AS overdue,
                   count(*) FILTER (WHERE resolved_at > now() - interval '24 hours') AS resolved_24h,
                   count(*) FILTER (WHERE created_at > now() - interval '24 hours') AS new_24h,
                   round((avg(extract(epoch FROM resolved_at - created_at)) FILTER (WHERE resolved_at > now() - interval '7 days')
                          / 3600)::numeric, 1) AS avg_resolve_h,
                   round((100.0 * count(*) FILTER (WHERE resolved_at IS NOT NULL AND resolved_at <= sla_due)
                          / nullif(count(*) FILTER (WHERE resolved_at IS NOT NULL), 0))::numeric, 1) AS sla_met_pct
            FROM complaint WHERE created_at > now() - interval '7 days' OR status NOT IN ('resolved','rejected')""").fetchone()
        by_cat = c.execute("""SELECT category, count(*) AS n, count(*) FILTER (WHERE status NOT IN ('resolved','rejected')) AS open
                              FROM complaint WHERE created_at > now() - interval '7 days' GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        by_ch = c.execute("""SELECT channel, count(*) AS n FROM complaint WHERE created_at > now() - interval '7 days'
                             GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        hourly = c.execute("""SELECT time_bucket('2 hours', created_at) AS t, count(*) AS n FROM complaint
                              WHERE created_at > now() - interval '48 hours' GROUP BY 1 ORDER BY 1""").fetchall()
    for r in rows:
        r["status_tr"] = STATUS_TR[r["status"]]
        r["category_tr"] = CATEGORIES.get(r["category"], (r["category"],))[0]
        r["channel_tr"] = CHANNELS.get(r["channel"], r["channel"])
    fc = feature_collection([r for r in rows if r["geom"]])     # adlar haritadaki ipucunda da görünür
    for r in rows:
        r.pop("geom", None)
    return {"complaints": rows, "map": fc, "stats": stats, "by_category": by_cat, "by_channel": by_ch, "timeline": hourly,
            "catalog": {"categories": {k: v[0] for k, v in CATEGORIES.items()}, "channels": CHANNELS}}


@router.get("/teams")
def teams(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT t.id, t.name, t.unit, t.status, t.tenant_id, t.updated_at, t.is_mock, ST_AsGeoJSON(t.geom, 6) AS geom,
                   (SELECT count(*) FROM complaint k WHERE k.team_id = t.id AND k.status IN ('assigned','in_progress')) AS active,
                   (SELECT count(*) FROM complaint k WHERE k.team_id = t.id AND k.resolved_at > now() - interval '24 hours') AS done_24h,
                   (SELECT k.id || ' · ' || k.description FROM complaint k WHERE k.team_id = t.id
                      AND k.status IN ('assigned','in_progress') ORDER BY k.priority DESC, k.created_at LIMIT 1) AS current_job
            FROM field_team t WHERE t.unit NOT IN ('grid', 'muhtar') ORDER BY t.unit, t.name""").fetchall()
    return feature_collection(rows)


class AssignIn(BaseModel):
    team_id: str


@router.post("/{cid}/assign")
def assign(cid: str, body: AssignIn, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        k = c.execute("SELECT status FROM complaint WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        t = c.execute("SELECT id FROM field_team WHERE id=%s", (body.team_id,)).fetchone()
        if not k or not t:
            raise HTTPException(404, "Kayıt veya ekip bulunamadı (ya da bu kiracıya kapalı)")
        if k["status"] in ("resolved", "rejected"):
            raise HTTPException(409, "Kayıt kapalı")
        c.execute("UPDATE complaint SET team_id=%s, status='assigned', assigned_at=coalesce(assigned_at, now()) WHERE id=%s",
                  (body.team_id, cid))
        c.execute("UPDATE field_team SET status='en_route', updated_at=now() WHERE id=%s", (body.team_id,))
        c.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,'assigned',%s)",
                  (cid, me.user, body.team_id))
        audit.append(c, me.user, me.tenant, "complaint.assign", {"id": cid, "team": body.team_id})
    return {"id": cid, "status": "assigned"}


class StatusIn(BaseModel):
    status: str
    note: str | None = Field(default=None, max_length=500)


@router.post("/{cid}/status")
def set_status(cid: str, body: StatusIn, me: Identity = Ident):
    if body.status not in ("in_progress", "resolved", "rejected"):
        raise HTTPException(422, "Geçersiz durum")
    with tenant_tx(me.tenant) as c:
        k = c.execute("SELECT status, team_id FROM complaint WHERE id=%s FOR UPDATE", (cid,)).fetchone()
        if not k:
            raise HTTPException(404, "Kayıt bulunamadı")
        if k["status"] in ("resolved", "rejected"):
            raise HTTPException(409, "Kayıt kapalı")
        c.execute("""UPDATE complaint SET status=%(s)s, resolution_note=coalesce(%(n)s, resolution_note),
                     started_at = CASE WHEN %(s)s='in_progress' THEN now() ELSE started_at END,
                     resolved_at = CASE WHEN %(s)s IN ('resolved','rejected') THEN now() ELSE resolved_at END WHERE id=%(id)s""",
                  {"s": body.status, "n": body.note, "id": cid})
        if k["team_id"]:
            c.execute("UPDATE field_team SET status=%s, updated_at=now() WHERE id=%s",
                      ("on_site" if body.status == "in_progress" else "available", k["team_id"]))
        c.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,%s,%s)",
                  (cid, me.user, body.status, body.note))
        audit.append(c, me.user, me.tenant, f"complaint.{body.status}", {"id": cid})
    return {"id": cid, "status": body.status}


@router.get("/{cid}/history")
def history(cid: str, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        if not c.execute("SELECT 1 FROM complaint WHERE id=%s", (cid,)).fetchone():
            raise HTTPException(404, "Kayıt bulunamadı")
        return {"events": c.execute("SELECT ts, actor, status, note FROM complaint_event WHERE complaint_id=%s ORDER BY ts",
                                    (cid,)).fetchall()}


@router.get("/{cid}/photos")
def photos(cid: str, me: Identity = Ident):
    """Kapatma kanıtı fotoğraflarının bilgileri (konum, saat, kayda uzaklık, özet)."""
    with tenant_tx(me.tenant) as c:
        return c.execute("""SELECT p.id, p.team_id, p.taken_at, p.distance_m, p.sha256, p.uploaded_at,
                                   ST_X(p.geom) AS lon, ST_Y(p.geom) AS lat
                            FROM complaint_photo p WHERE p.complaint_id=%s ORDER BY p.id""", (cid,)).fetchall()


@router.get("/{cid}/photos/{pid}")
def photo(cid: str, pid: int, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        r = c.execute("SELECT mime, bytes FROM complaint_photo WHERE complaint_id=%s AND id=%s", (cid, pid)).fetchone()
    if not r:
        raise HTTPException(404, "Fotoğraf yok")
    return Response(bytes(r["bytes"]), media_type=r["mime"], headers={"Cache-Control": "private, max-age=86400"})
