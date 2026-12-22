"""Hava kalitesi mikro sensör ağı, akıllı aydınlatma direkleri ve bağlantılı araç (V2X) kavşak yayını."""
import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import audit, city
from ..sensors import feed as sensor_feed
from .common import Ident, Identity, tenant_tx
from .. import config

router = APIRouter(tags=["sensors"])
TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
# PM2.5 bantları (µg/m³, 24 saat ortalamasına göre WHO / ABD EPA): iyi, orta, hassas gruplar, sağlıksız, çok sağlıksız
BANDS = [(15, "iyi", "İyi"), (35, "orta", "Orta"), (55, "hassas", "Hassas gruplar için sağlıksız"),
         (150, "sagliksiz", "Sağlıksız"), (1e9, "cok", "Çok sağlıksız")]


def band(pm25: float) -> tuple[str, str]:
    for lim, k, t in BANDS:
        if pm25 <= lim:
            return k, t
    return BANDS[-1][1], BANDS[-1][2]


@router.get("/api/v1/sensors/air")
def air(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
          SELECT s.id, s.tenant_id, n.name AS neighborhood, s.grid_cell_id, ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat,
                 r.ts, r.pm25, r.pm10, r.no2,
                 (SELECT round(avg(pm25)::numeric, 1)::float FROM air_reading x WHERE x.sensor_id = s.id AND x.ts > now() - interval '24 hours') AS pm25_24h
          FROM air_sensor s LEFT JOIN neighborhood n ON n.id = s.neighborhood_id
          LEFT JOIN LATERAL (SELECT ts, pm25, pm10, no2 FROM air_reading WHERE sensor_id = s.id ORDER BY ts DESC LIMIT 1) r ON true
          ORDER BY s.id""").fetchall()
        hourly = c.execute("""SELECT date_trunc('hour', ts) AS h, round(percentile_cont(0.5) WITHIN GROUP (ORDER BY pm25)::numeric, 1)::float AS med,
                                     round(max(pm25)::numeric, 1)::float AS max
                              FROM air_reading WHERE ts > now() - interval '24 hours' GROUP BY 1 ORDER BY 1""").fetchall()
        hot = c.execute("""SELECT h.id, h.sensor_id, h.detected_at, h.pm25, h.background, h.likely_source, h.status, h.complaint_id,
                                  n.name AS neighborhood, k.status AS complaint_status, ST_X(s.geom) AS lon, ST_Y(s.geom) AS lat
                           FROM air_hotspot h JOIN air_sensor s ON s.id = h.sensor_id LEFT JOIN neighborhood n ON n.id = s.neighborhood_id
                           LEFT JOIN complaint k ON k.id = h.complaint_id
                           WHERE h.status <> 'closed' OR h.detected_at > now() - interval '24 hours'
                           ORDER BY (h.status = 'closed'), h.detected_at DESC LIMIT 20""").fetchall()
    feats = []
    for r in rows:
        if r["pm25"] is not None:
            r["level"], r["level_tr"] = band(r["pm25"])
        feats.append({"type": "Feature", "id": r["id"], "properties": {k: v for k, v in r.items() if k not in ("lon", "lat")},
                      "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}})
    vals = sorted(r["pm25"] for r in rows if r["pm25"] is not None)
    med = vals[len(vals) // 2] if vals else None
    return {"sensors": {"type": "FeatureCollection", "features": feats}, "hourly": hourly, "hotspots": hot,
            "city_median": med, "city_level": band(med)[1] if med is not None else None,
            "bands": [{"max": b[0] if b[0] < 1e8 else None, "key": b[1], "label": b[2]} for b in BANDS],
            "rules": {"ratio": sensor_feed.HOT_RATIO, "min": sensor_feed.HOT_MIN, "auto": sensor_feed.AUTO_DISPATCH,
                      "radius_m": sensor_feed.NEIGHBOR_M},
            "note": "Sensörler ve ölçümler TEMSİLİ. Konumlar gerçek yoğun yapılaşma hücrelerinde; referans istasyonlar ÇŞB ağıdır."}


@router.get("/api/v1/sensors/air/{sid}")
def air_series(sid: str, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        return c.execute("""SELECT ts, pm25, pm10, no2 FROM air_reading WHERE sensor_id=%s AND ts > now() - interval '24 hours'
                            ORDER BY ts""", (sid,)).fetchall()


@router.post("/api/v1/sensors/air/hotspots/{hid}/dispatch")
def dispatch(hid: int, me: Identity = Ident):
    with tenant_tx(config.METRO) as c:
        h = c.execute("SELECT status FROM air_hotspot WHERE id=%s FOR UPDATE", (hid,)).fetchone()
        if not h:
            raise HTTPException(404, "Sıcak nokta bulunamadı")
        if h["status"] != "open":
            raise HTTPException(409, "Bu sıcak noktaya zaten denetim gönderildi ya da kapandı")
        cid = sensor_feed.dispatch(c, hid, me.user)
        audit.append(c, me.user, me.tenant, "air.hotspot.dispatch", {"hotspot": hid, "complaint": cid})
    return {"complaint_id": cid}


# ---------------- akıllı direkler ----------------

def dim_pct(pole_id: str, ts: datetime) -> int:
    """Uyarlanır aydınlatma (Aralık, Malatya): gün batımı 16:45 ile 23:00 arası %100, gece %40 (hareket algılanınca %100),
    05:30-07:30 %100, gündüz kapalı."""
    t = ts.astimezone(TR)
    m = t.hour * 60 + t.minute
    if 7 * 60 + 30 <= m < 16 * 60 + 45:
        return 0
    if m >= 23 * 60 or m < 5 * 60 + 30:
        motion = int(hashlib.md5(f"{pole_id}{t:%Y%m%d%H}{t.minute // 10}".encode()).hexdigest()[:2], 16) < 40
        return 100 if motion else 40
    return 100


def energy_today(led_w: int, pole_id: str, now: datetime) -> tuple[float, float]:
    """Bugün 00:00'dan şimdiye kadarki tüketim ve eski 250 W sodyum armatürün aynı sürede harcayacağı enerji (kWh)."""
    t0 = now.astimezone(TR).replace(hour=0, minute=0, second=0, microsecond=0)
    used = old = 0.0
    t = t0
    while t < now:
        p = dim_pct(pole_id, t)
        used += led_w * p / 100 * (10 / 60) / 1000
        old += (250 if p else 0) * (10 / 60) / 1000
        t += timedelta(minutes=10)
    return round(used, 2), round(old, 2)


EV_TR = {"sos": "Acil çağrı", "fault": "Arıza", "noise": "Gürültü", "crowd": "Kalabalık", "ev": "Şarj"}


@router.get("/api/v1/sensors/poles")
def poles(me: Identity = Ident):
    now = datetime.now(timezone.utc)
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT *, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM smart_pole ORDER BY id").fetchall()
        ev = c.execute("""SELECT e.id, e.pole_id, e.ts, e.kind, e.detail, e.status, e.handled_by, e.incident_id, p.road_name
                          FROM pole_event e JOIN smart_pole p ON p.id = e.pole_id
                          WHERE e.status='open' OR e.ts > now() - interval '24 hours' ORDER BY (e.status='handled'), e.ts DESC LIMIT 30""").fetchall()
    used = old = 0.0
    feats = []
    for r in rows:
        r.pop("geom")
        r["dim_pct"] = dim_pct(r["id"], now) if r["status"] == "ok" else 0
        u, o = energy_today(r["led_w"], r["id"], now)
        used += u
        old += o
        r["kwh_today"] = u
        feats.append({"type": "Feature", "id": r["id"], "properties": {k: v for k, v in r.items() if k not in ("lon", "lat")},
                      "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}})
    for e in ev:
        e["kind_tr"] = EV_TR[e["kind"]]
    cap = {k: sum(1 for r in rows if r[f"has_{k}"]) for k in ("camera", "air", "noise", "5g", "ev", "sos")}
    return {"poles": {"type": "FeatureCollection", "features": feats}, "events": ev, "capabilities": cap,
            "on": sum(1 for r in rows if r["dim_pct"]), "fault": sum(1 for r in rows if r["status"] != "ok"),
            "kwh_today": round(used, 1), "kwh_old_today": round(old, 1),
            "saving_pct": round(100 * (1 - used / old)) if old else 0,
            "note": "Direkler ve olaylar TEMSİLİ; konumlar gerçek ana yollar üzerinde. Eski armatür varsayımı 250 W sodyum."}


class HandleIn(BaseModel):
    action: str = Field(pattern="^(dispatch|false_alarm|repair)$")


@router.post("/api/v1/sensors/poles/events/{eid}/handle")
def handle(eid: int, body: HandleIn, me: Identity = Ident):
    with tenant_tx(config.METRO) as c:
        e = c.execute("""SELECT e.*, p.road_name, ST_X(p.geom) AS x, ST_Y(p.geom) AS y FROM pole_event e
                         JOIN smart_pole p ON p.id = e.pole_id WHERE e.id=%s FOR UPDATE OF e""", (eid,)).fetchone()
        if not e:
            raise HTTPException(404, "Olay bulunamadı")
        if e["status"] != "open":
            raise HTTPException(409, "Olay zaten ele alındı")
        inc = None
        if body.action == "dispatch":
            inc = f"urn:ngsi-ld:3city:Incident:direk-{eid}"
            c.execute("""INSERT INTO incident (id, tenant_id, assignees, type, title, description, severity, state, dispatched_unit, is_mock, geom)
                         VALUES (%s,%s,'{}','other',%s,%s,3,'assigned','Zabıta + 112 bilgilendirildi',%s,
                         ST_SetSRID(ST_MakePoint(%s,%s),4326))""",
                      (inc, config.METRO, f"Akıllı direk acil çağrısı: {e['road_name'] or e['pole_id']}", e["detail"], e["is_mock"], e["x"], e["y"]))
        if body.action == "repair":
            c.execute("UPDATE smart_pole SET status='ok' WHERE id=%s", (e["pole_id"],))
        c.execute("UPDATE pole_event SET status='handled', handled_by=%s, handled_at=now(), incident_id=%s WHERE id=%s",
                  (me.user, inc, eid))
        audit.append(c, me.user, me.tenant, f"pole.event.{body.action}", {"event": eid, "pole": e["pole_id"], "incident": inc})
    return {"ok": True, "incident_id": inc}


# ---------------- bağlantılı araç (V2X) kavşak yayını ----------------
# SAE J2735 SPaT (sinyal fazı ve zamanlama) ile MAP mesajlarının sadeleştirilmiş JSON karşılığı. Gerçekte kavşak
# denetleyicisinden RSU (yol kenarı birimi) ile 10 Hz yayınlanır; burada temsili sabit plan üzerinden hesaplanır.
CYCLE_S = 90
PRIORITY_S = 120


def spat(junction: str, now: datetime, priority: dict | None = None) -> dict:
    off = int(hashlib.md5(junction.encode()).hexdigest()[:4], 16) % CYCLE_S
    green_ns = 42 + int(hashlib.md5((junction + "s").encode()).hexdigest()[:2], 16) % 10   # K-G yönü yeşil süresi
    t = (int(now.timestamp()) + off) % CYCLE_S
    yellow = 3
    if priority:
        phase = priority["approach"]
        remaining = max(1, int((datetime.fromisoformat(priority["until"]) - now).total_seconds()))
        return {"phase": {"KG": "yeşil" if phase == "KG" else "kırmızı", "DB": "yeşil" if phase == "DB" else "kırmızı"},
                "change_in_s": remaining, "priority": priority}
    if t < green_ns:
        ph, ch = ("yeşil", "kırmızı"), green_ns - t
    elif t < green_ns + yellow:
        ph, ch = ("sarı", "kırmızı"), green_ns + yellow - t
    elif t < CYCLE_S - yellow:
        ph, ch = ("kırmızı", "yeşil"), CYCLE_S - yellow - t
    else:
        ph, ch = ("kırmızı", "sarı"), CYCLE_S - t
    return {"phase": {"KG": ph[0], "DB": ph[1]}, "change_in_s": ch, "cycle_s": CYCLE_S, "green_ns_s": green_ns}


def glosa(state: str, change_in_s: int, dist_m: float = 250, vmax: float = 50) -> dict:
    """Yeşil dalga hız önerisi: kavşağa yeşilde varmak için önerilen hız (km/sa)."""
    if state == "yeşil":
        need = dist_m / max(change_in_s, 1) * 3.6
        return {"advice": "devam" if need <= vmax else "dur", "speed_kmh": min(vmax, max(30, round(need))) if need <= vmax else None}
    v = dist_m / max(change_in_s, 1) * 3.6
    return {"advice": "yavaşla" if v >= 20 else "dur", "speed_kmh": round(min(vmax, v)) if v >= 20 else None}


@router.get("/api/v1/v2x/spat")
def v2x(me: Identity = Ident):
    now = datetime.now(timezone.utc)
    with tenant_tx(me.tenant) as c:
        cams = c.execute("SELECT junction_id, name, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM traffic_camera ORDER BY junction_id").fetchall()
        pr = {r["key"].split(":")[1]: r["value"] for r in c.execute(
            "SELECT key, value FROM control_setting WHERE key LIKE 'v2x_priority:%%' AND (value->>'until')::timestamptz > now()").fetchall()}
    out = []
    for j in cams:
        s = spat(j["junction_id"], now, pr.get(j["junction_id"]))
        out.append({**j, **s, "glosa": {k: glosa(v, s["change_in_s"]) for k, v in s["phase"].items()}})
    return {"ts": now.isoformat(), "junctions": out, "standard": "SAE J2735 SPaT/MAP (sadeleştirilmiş JSON), ETSI ITS-G5 / C-V2X",
            "note": "Sinyal planları TEMSİLİ; gerçek değerler kavşak denetleyicisinden (NTCIP) okunur."}


class PriorityIn(BaseModel):
    junction_id: str = Field(max_length=20)
    vehicle: str = Field(pattern="^(ambulans|itfaiye|otobus|trambus)$")
    approach: str = Field(pattern="^(KG|DB)$")


@router.post("/api/v1/v2x/priority")
def priority(body: PriorityIn, me: Identity = Ident):
    """Acil araç ya da gecikmeli toplu taşıma aracı için kavşakta öncelik (yeşil uzatma / erken yeşil)."""
    from psycopg.types.json import Jsonb
    until = datetime.now(timezone.utc) + timedelta(seconds=PRIORITY_S if body.vehicle in ("ambulans", "itfaiye") else 20)
    with tenant_tx(config.METRO) as c:
        if not c.execute("SELECT 1 FROM traffic_camera WHERE junction_id=%s", (body.junction_id,)).fetchone():
            raise HTTPException(404, "Kavşak bulunamadı")
        val = {"vehicle": body.vehicle, "approach": body.approach, "until": until.isoformat(), "by": me.user}
        c.execute("""INSERT INTO control_setting (key, tenant_id, value, updated_by) VALUES (%s,%s,%s,%s)
                     ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_by=EXCLUDED.updated_by, updated_at=now()""",
                  (f"v2x_priority:{body.junction_id}", config.METRO, Jsonb(val), me.user))
        audit.append(c, me.user, me.tenant, "v2x.priority", {"junction": body.junction_id, **val})
    return {"granted": True, **val}
