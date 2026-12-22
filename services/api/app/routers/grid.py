"""Grid (hücre) yönetimi.

Her mahalle bir hücredir (GRID_MODE=mahalle, varsayılan), sorumlusu mahalle muhtarıdır; GRID_MODE=kare ile 500 m'lik
hücreler ve TEMSİLİ grid görevlileri kullanılır. Kapalı döngü yedi adımdır:
1 bulma (görevli ya da vatandaş), 2 kayıt, 3 sevk (ilgili birime), 4 işlem, 5 çözüm, 6 teyit (hücrenin görevlisi
yerinde bakar), 7 kapanış. Teyitte sorun sürüyorsa kayıt yeniden açılır.

Kent yönetim merkezi uçları /api/v1/grid altında, görevlinin telefon uçları /api/v1/field/grid altındadır.
"""
import base64
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import audit, city
from ..city import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN
from ..grid import feed as grid_feed
from .common import Ident, Identity, feature_collection, tenant_tx
from .complaints import CATEGORIES, STATUS_TR, ComplaintIn, create
from .field import DATA_URL, PHOTO_MAX_BYTES, _team
from .. import config

router = APIRouter(tags=["grid"])
TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)

# Hücre durumu: devriye aralığı ve açık iş durumuna göre
PATROL_WATCH_H = 8      # 8 saattir uğranmadıysa izlenecek
PATROL_ALERT_H = 24     # 24 saattir uğranmadıysa uyarı
STEPS = ["Bulma", "Kayıt", "Sevk", "İşlem", "Çözüm", "Teyit", "Kapanış"]

CELL_STATS = """
  WITH p AS (SELECT cell_id, max(started_at) AS last, count(*) FILTER (WHERE started_at > now() - interval '24 hours') AS n24,
                    bool_or(ended_at IS NULL) AS now_
             FROM grid_patrol WHERE started_at > now() - interval '7 days' GROUP BY 1),
  k AS (SELECT grid_cell_id AS cell_id,
               count(*) FILTER (WHERE status NOT IN ('resolved','rejected')) AS open,
               count(*) FILTER (WHERE status NOT IN ('resolved','rejected') AND sla_due < now()) AS overdue,
               count(*) FILTER (WHERE channel='grid' AND created_at > now() - interval '24 hours') AS reports24,
               count(*) FILTER (WHERE created_at > now() - interval '7 days') AS n7,
               count(*) FILTER (WHERE verify_status='pending') AS verify,
               count(*) FILTER (WHERE is_mock) AS mock_n
        FROM complaint WHERE grid_cell_id IS NOT NULL AND (status NOT IN ('resolved','rejected')
             OR created_at > now() - interval '7 days' OR verify_status='pending') GROUP BY 1)
  SELECT g.id, g.tenant_id, g.officer_id, t.name AS officer, t.status AS officer_status,
         coalesce(g.name, n.name) AS neighborhood, g.kind, g.geom_source, t.person_name AS muhtar, t.phone AS officer_phone,
         t.source_url AS officer_source, t.source_date AS officer_source_date,
         g.buildings, g.population_est, p.last AS last_patrol, coalesce(p.n24, 0) AS patrols_24h, coalesce(p.now_, false) AS patrolling,
         round((extract(epoch FROM now() - p.last) / 3600)::numeric, 1)::float AS hours_since,
         coalesce(k.open, 0) AS open, coalesce(k.overdue, 0) AS overdue, coalesce(k.reports24, 0) AS reports_24h,
         coalesce(k.n7, 0) AS complaints_7d, coalesce(k.verify, 0) AS pending_verify, coalesce(k.mock_n, 0) > 0 AS metrics_mock, t.unit AS officer_unit {extra}
  FROM grid_cell g LEFT JOIN p ON p.cell_id = g.id LEFT JOIN k ON k.cell_id = g.id
  LEFT JOIN field_team t ON t.id = g.officer_id LEFT JOIN neighborhood n ON n.id = g.neighborhood_id
  {where}"""


def cell_state(r: dict) -> str:
    h = r["hours_since"]
    if r.get("kind") == "mahalle":
        # muhtar devriye kaydı tutmaz: durum yalnız açık ve geciken işlere bakar
        return "alert" if r["overdue"] else "watch" if r["open"] or r.get("pending_verify") else "ok"
    if r["overdue"] or h is None or h > PATROL_ALERT_H:
        return "alert"
    if r["open"] or h > PATROL_WATCH_H:
        return "watch"
    return "ok"


def _cells(c, where: str = "", params=(), geom: bool = False, center: bool = False):
    extra = ", ST_AsGeoJSON(g.geom, 6)::json AS geom" if geom else ""
    if center:
        extra += ", ST_X(ST_Centroid(g.geom)) AS lon, ST_Y(ST_Centroid(g.geom)) AS lat"
    rows = c.execute(CELL_STATS.format(extra=extra, where=where), params).fetchall()
    any_mock = c.execute("SELECT EXISTS (SELECT 1 FROM complaint WHERE is_mock) AS m").fetchone()["m"]
    for r in rows:
        r["state"] = cell_state(r)
        r["metrics_mock"] = r["metrics_mock"] or any_mock   # sıfır sayısı da temsili veri kümesinin parçası
        hide_person(r)
    return rows


def hide_person(r: dict) -> dict:
    """Gerçek kişinin (muhtar) adı TEMSİLİ iş sayılarıyla yan yana çıkmasın: sayılar temsili kayıt içeriyorsa
    hücrede ad, unvan ve telefon gizlenir. İletişim bilgisi sayı içermeyen muhtar rehberinde kalır."""
    if r.get("officer_unit") == "muhtar" and r.get("metrics_mock"):
        r.update(muhtar=None, officer=None, officer_phone=None, person_hidden=True)
    return r


@router.get("/api/v1/grid/cells")
def cells(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        return feature_collection(_cells(c, geom=True))


@router.get("/api/v1/grid/summary")
def summary(me: Identity = Ident):
    now = datetime.now(timezone.utc)
    day0 = now.astimezone(TR).replace(hour=0, minute=0, second=0, microsecond=0)
    with tenant_tx(me.tenant) as c:
        rows = _cells(c)
        n = len(rows) or 1
        off = c.execute("""SELECT count(*) AS n, count(*) FILTER (WHERE status <> 'off_duty') AS duty
                           FROM field_team t WHERE unit IN ('grid','muhtar')
                             AND EXISTS (SELECT 1 FROM grid_cell g WHERE g.officer_id = t.id)""").fetchone()
        k = c.execute("""
          SELECT count(*) FILTER (WHERE created_at > now() - interval '24 hours') AS new24,
                 count(*) FILTER (WHERE channel='grid' AND created_at > now() - interval '24 hours') AS grid24,
                 count(*) FILTER (WHERE channel='grid' AND created_at >= %(d)s) AS grid_today,
                 percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM assigned_at - created_at) / 60)
                   FILTER (WHERE channel='grid' AND assigned_at IS NOT NULL AND created_at > now() - interval '7 days') AS dispatch_min,
                 count(*) FILTER (WHERE verify_status='pending') AS pending,
                 count(*) FILTER (WHERE verify_status='confirmed' AND verified_at > now() - interval '24 hours') AS verified24,
                 count(*) FILTER (WHERE verify_status IN ('confirmed','reopened') AND verified_at > now() - interval '7 days') AS checked7,
                 count(*) FILTER (WHERE reopen_count > 0 AND created_at > now() - interval '7 days') AS reopened7,
                 count(*) FILTER (WHERE grid_cell_id IS NOT NULL AND status='resolved' AND resolved_at > now() - interval '7 days') AS resolved7,
                 count(*) FILTER (WHERE verify_status='confirmed' AND resolved_at > now() - interval '7 days') AS closed7
          FROM complaint WHERE created_at > now() - interval '8 days' OR verify_status='pending'""", {"d": day0}).fetchone()
        loop = c.execute("""
          SELECT count(*) AS bulma, count(*) AS kayit, count(assigned_at) AS sevk, count(started_at) AS islem,
                 count(resolved_at) AS cozum, count(*) FILTER (WHERE verify_status IN ('confirmed','reopened')) AS teyit,
                 count(*) FILTER (WHERE verify_status='confirmed') AS kapanis
          FROM complaint WHERE created_at >= %s AND grid_cell_id IS NOT NULL""", (day0,)).fetchone()
        league = c.execute("""
          SELECT t.id, t.name, t.tenant_id, t.status, t.unit, t.person_name, count(DISTINCT g.id) AS cells,
                 count(DISTINCT p.cell_id) AS covered, count(DISTINCT p.id) AS patrols,
                 (SELECT count(*) FROM complaint WHERE reported_by=t.id AND created_at > now() - interval '24 hours') AS reports,
                 (SELECT count(*) FROM complaint WHERE verified_by=t.id AND verified_at > now() - interval '24 hours') AS verified
          FROM field_team t JOIN grid_cell g ON g.officer_id = t.id
          LEFT JOIN grid_patrol p ON p.cell_id = g.id AND p.officer_id = t.id AND p.started_at > now() - interval '24 hours'
          WHERE t.unit = 'grid' GROUP BY t.id ORDER BY t.id""").fetchall()   # muhtarlar sıralanmaz (gerçek kişi)
    for o in league:
        o["coverage"] = round(100 * o["covered"] / o["cells"]) if o["cells"] else 0
    league.sort(key=lambda o: (-o["coverage"], -o["reports"]))
    covered24 = sum(1 for r in rows if r["hours_since"] is not None and r["hours_since"] <= 24)
    covered8 = sum(1 for r in rows if r["hours_since"] is not None and r["hours_since"] <= 8)
    states = {s: sum(1 for r in rows if r["state"] == s) for s in ("ok", "watch", "alert")}
    lean = lambda r: {key: r[key] for key in ("id", "neighborhood", "officer", "hours_since", "open", "overdue", "state", "metrics_mock")}  # noqa: E731
    stale = sorted(rows, key=lambda r: -(r["hours_since"] if r["hours_since"] is not None else 1e9))[:8]
    hot = sorted((r for r in rows if r["open"]), key=lambda r: (-r["overdue"], -r["open"]))[:8]
    return {
        "cells": len(rows), "officers": off["n"], "on_duty": off["duty"],
        "patrolling": sum(1 for r in rows if r["patrolling"]),
        "coverage_24h": round(100 * covered24 / n), "coverage_8h": round(100 * covered8 / n), "states": states,
        "grid_reports_today": k["grid_today"], "grid_reports_24h": k["grid24"], "new_24h": k["new24"],
        "proactive_share": round(100 * k["grid24"] / k["new24"]) if k["new24"] else 0,
        "dispatch_median_min": round(k["dispatch_min"]) if k["dispatch_min"] is not None else None,
        "pending_verify": k["pending"], "verified_24h": k["verified24"],
        "reopen_rate": round(100 * k["reopened7"] / k["checked7"]) if k["checked7"] else 0,
        "closed_loop_rate": round(100 * k["closed7"] / k["resolved7"]) if k["resolved7"] else 0,
        "loop_today": [{"step": s, "n": loop[key]} for s, key in zip(STEPS, loop.keys())],
        "stale_cells": [lean(r) for r in stale], "hot_cells": [lean(r) for r in hot],
        "league_top": league[:6], "league_bottom": [o for o in league[-6:] if o not in league[:6]][::-1],
        "rules": {"watch_h": PATROL_WATCH_H, "alert_h": PATROL_ALERT_H},
        "metrics_mock": any(r["metrics_mock"] for r in rows),
        "mode": "mahalle" if rows and rows[0].get("kind") == "mahalle" else "kare",
        "note": ("Her mahalle bir hücre; sorumlu, belediye sitesinde yayımlanan muhtar (kaynak ve tarih hücrede). "
                 "Sınırlar Overture/OSM; muhtar adına devriye ve bildirim üretilmez."
                 if rows and rows[0].get("kind") == "mahalle" else
                 "Hücreler gerçek bina verisinden (Overture/OSM) üretildi; görevliler, devriye ve bildirimler TEMSİLİ."),
    }


@router.get("/api/v1/grid/cells/{cell_id}")
def cell(cell_id: str, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        r = _cells(c, "WHERE g.id = %s", (cell_id,))
        if not r:
            raise HTTPException(404, "Hücre bulunamadı")
        out = r[0]
        out["patrols"] = c.execute("""SELECT p.started_at, p.ended_at, p.officer_id, t.name AS officer FROM grid_patrol p
                                      JOIN field_team t ON t.id = p.officer_id WHERE p.cell_id=%s
                                      AND p.started_at > now() - interval '48 hours' ORDER BY p.started_at DESC LIMIT 20""",
                                   (cell_id,)).fetchall()
        out["complaints"] = c.execute("""SELECT id, category, channel, status, verify_status, priority, created_at, sla_due,
                                         description, reported_by, reopen_count FROM complaint WHERE grid_cell_id=%s
                                         ORDER BY (status IN ('resolved','rejected')), created_at DESC LIMIT 25""",
                                      (cell_id,)).fetchall()
        out["by_category_30d"] = c.execute("""SELECT category, count(*) AS n FROM complaint WHERE grid_cell_id=%s
                                              AND created_at > now() - interval '30 days' GROUP BY 1 ORDER BY 2 DESC""",
                                           (cell_id,)).fetchall()
    for k in out["complaints"]:
        k["category_tr"] = CATEGORIES.get(k["category"], (k["category"],))[0]
        k["status_tr"] = STATUS_TR.get(k["status"], k["status"])
    for k in out["by_category_30d"]:
        k["category_tr"] = CATEGORIES.get(k["category"], (k["category"],))[0]
    return out


@router.get("/api/v1/grid/officers")
def officers(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
          SELECT t.id, t.name, t.tenant_id, t.status, t.unit, t.person_name, t.phone, t.source_url, t.source_date,
                 ST_X(t.geom) AS lon, ST_Y(t.geom) AS lat,
                 (SELECT count(*) FROM grid_cell g WHERE g.officer_id = t.id) AS cells,
                 (SELECT CASE WHEN g.id LIKE 'U-%%' THEN coalesce(n.name, g.id) ELSE g.id END FROM grid_patrol p JOIN grid_cell g ON g.id = p.cell_id
                  LEFT JOIN neighborhood n ON n.id = g.neighborhood_id WHERE p.officer_id = t.id AND p.ended_at IS NULL
                  ORDER BY p.started_at DESC LIMIT 1) AS current_cell
          FROM field_team t WHERE t.unit IN ('grid','muhtar')
            AND EXISTS (SELECT 1 FROM grid_cell g WHERE g.officer_id = t.id) ORDER BY t.id""").fetchall()
    for r in rows:
        r["geom"] = {"type": "Point", "coordinates": [r.pop("lon"), r.pop("lat")]}
    return feature_collection(rows)


# ---------------- grid görevlisinin telefonu ----------------

def _officer(c, me: Identity) -> dict:
    t = _team(c, me)
    if t["unit"] not in ("grid", "muhtar"):
        raise HTTPException(403, "Bu uç yalnız grid görevlilerine ve muhtarlara açık")
    return t


def _replay(c, action_id) -> dict | None:
    r = c.execute("SELECT result FROM field_action WHERE client_action_id=%s", (action_id,)).fetchone()
    return {**r["result"], "replayed": True} if r else None


def _remember(c, action_id, ref: str, team: str, action: str, ts, res: dict):
    c.execute("INSERT INTO field_action (client_action_id, complaint_id, team_id, action, client_ts, result) "
              "VALUES (%s,%s,%s,%s,%s,%s)", (action_id, ref, team, action, ts, Jsonb(res)))


@router.get("/api/v1/field/grid")
def my_grid(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        t = _officer(c, me)
        rows = _cells(c, "WHERE g.officer_id = %s", (t["id"],), center=True)
        rows.sort(key=lambda r: -(r["hours_since"] if r["hours_since"] is not None else 1e9))
        cur = c.execute("""SELECT id, cell_id, started_at FROM grid_patrol WHERE officer_id=%s AND ended_at IS NULL
                           ORDER BY started_at DESC LIMIT 1""", (t["id"],)).fetchone()
        reports = c.execute("""SELECT count(*) AS n FROM complaint WHERE reported_by=%s
                               AND created_at > now() - interval '24 hours'""", (t["id"],)).fetchone()["n"]
    with tenant_tx(config.METRO) as c:  # su/kanal işi Büyükşehir'in kaydıdır; görevli kendi hücresindekini görür
        verify = c.execute("""SELECT k.id, k.category, k.description, k.resolved_at, k.resolution_note, k.grid_cell_id,
                                     ST_X(k.geom) AS lon, ST_Y(k.geom) AS lat, tm.name AS team
                              FROM complaint k JOIN grid_cell g ON g.id = k.grid_cell_id LEFT JOIN field_team tm ON tm.id = k.team_id
                              WHERE g.officer_id = %s AND k.verify_status = 'pending' ORDER BY k.resolved_at""",
                           (t["id"],)).fetchall()
    for k in verify:
        k["category_tr"] = CATEGORIES.get(k["category"], (k["category"],))[0]
    covered = sum(1 for r in rows if r["hours_since"] is not None and r["hours_since"] <= 24)
    return {"officer": t, "cells": rows, "current": cur, "verify": verify, "reports_24h": reports,
            "coverage_24h": round(100 * covered / len(rows)) if rows else 0,
            "categories": [{"code": k, "name": v[0]} for k, v in CATEGORIES.items() if k != "sosyal_ziyaret"]}


class CheckIn(BaseModel):
    client_action_id: uuid.UUID
    lon: float = Field(ge=LON_MIN, le=LON_MAX)
    lat: float = Field(ge=LAT_MIN, le=LAT_MAX)
    client_ts: datetime | None = None


@router.post("/api/v1/field/grid/checkin")
def checkin(body: CheckIn, me: Identity = Ident):
    """Görevli bulunduğu hücreye giriş yapar; açık devriye kapanır, yenisi başlar."""
    with tenant_tx(me.tenant) as c:
        t = _officer(c, me)
        if (prev := _replay(c, body.client_action_id)):
            return prev
        g = c.execute("SELECT id, officer_id FROM grid_cell WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                      (body.lon, body.lat)).fetchone()
        if not g:
            raise HTTPException(422, "Bu konum hiçbir grid hücresinde değil")
        if g["officer_id"] != t["id"]:
            raise HTTPException(422, f"{g['id']} hücresi size bağlı değil")
        when = _ts(body.client_ts)
        c.execute("UPDATE grid_patrol SET ended_at=%s WHERE officer_id=%s AND ended_at IS NULL", (when, t["id"]))
        p = c.execute("""INSERT INTO grid_patrol (cell_id, officer_id, started_at, geom)
                         VALUES (%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326)) RETURNING id""",
                      (g["id"], t["id"], when, body.lon, body.lat)).fetchone()
        c.execute("UPDATE field_team SET status='available', geom=ST_SetSRID(ST_MakePoint(%s,%s),4326), updated_at=now() "
                  "WHERE id=%s", (body.lon, body.lat, t["id"]))
        res = {"cell_id": g["id"], "patrol_id": p["id"], "started_at": when.isoformat()}
        _remember(c, body.client_action_id, g["id"], t["id"], "grid_checkin", body.client_ts, res)
    return res


class ReportIn(BaseModel):
    client_action_id: uuid.UUID
    category: str
    description: str = Field(min_length=5, max_length=1000)
    lon: float = Field(ge=LON_MIN, le=LON_MAX)
    lat: float = Field(ge=LAT_MIN, le=LAT_MAX)
    photo: str = Field(max_length=5_000_000)
    priority: int = Field(default=2, ge=1, le=3)
    client_ts: datetime | None = None


def _ts(ts: datetime | None) -> datetime:
    now = datetime.now(timezone.utc)
    if ts is None:
        return now
    ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    return ts if now - timedelta(hours=12) <= ts <= now + timedelta(minutes=2) else now


def _store_photo(c, cid: str, team: str, when, lon: float, lat: float, data_url: str, distance: int = 0) -> dict:
    m = DATA_URL.match(data_url)
    if not m:
        raise HTTPException(422, "Fotoğraf JPEG, PNG ya da WEBP olmalı")
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except ValueError:
        raise HTTPException(422, "Fotoğraf okunamadı")
    if len(raw) > PHOTO_MAX_BYTES:
        raise HTTPException(413, "Fotoğraf 3 MB'tan büyük")
    digest = hashlib.sha256(raw).hexdigest()
    r = c.execute("""INSERT INTO complaint_photo (complaint_id, team_id, taken_at, geom, distance_m, mime, sha256, bytes)
                     VALUES (%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326), %s,%s,%s,%s) RETURNING id""",
                  (cid, team, when, lon, lat, distance, m.group(1), digest, raw)).fetchone()
    return {"photo_id": r["id"], "sha256": digest}


@router.post("/api/v1/field/grid/report", status_code=201)
def report(body: ReportIn, me: Identity = Ident):
    """Görevli sorunu yerinde görür, fotoğrafını çekip bildirir. Kayıt ilgili birime (ilçe ya da Büyükşehir) gider."""
    if body.category not in CATEGORIES or body.category == "sosyal_ziyaret":
        raise HTTPException(422, "Geçersiz kategori")
    with tenant_tx(me.tenant) as c:
        t = _officer(c, me)
        if (prev := _replay(c, body.client_action_id)):
            return prev
    when = _ts(body.client_ts)
    with tenant_tx(config.METRO) as c:  # Büyükşehir yetkisindeki iş (su, kanal) de açılabilsin
        r = create(c, ComplaintIn(channel="grid", category=body.category, description=body.description, lon=body.lon,
                                  lat=body.lat, priority=body.priority), t["id"], source_created_at=when)
        c.execute("UPDATE complaint SET reported_by=%s WHERE id=%s", (t["id"], r["id"]))
        ph = _store_photo(c, r["id"], t["id"], when, body.lon, body.lat, body.photo)
        cell_ = c.execute("SELECT grid_cell_id FROM complaint WHERE id=%s", (r["id"],)).fetchone()["grid_cell_id"]
        res = {**r, "grid_cell_id": cell_, **ph}
        audit.append(c, t["id"], me.tenant, "grid.report", {"id": r["id"], "cell": cell_, "photo": ph["sha256"]})
        _remember(c, body.client_action_id, r["id"], t["id"], "grid_report", body.client_ts, res)
    return res


class VerifyIn(BaseModel):
    client_action_id: uuid.UUID
    result: str = Field(pattern="^(confirm|reopen)$")
    note: str | None = Field(default=None, max_length=500)
    lon: float | None = Field(default=None, ge=LON_MIN, le=LON_MAX)
    lat: float | None = Field(default=None, ge=LAT_MIN, le=LAT_MAX)
    photo: str | None = Field(default=None, max_length=5_000_000)
    client_ts: datetime | None = None


@router.post("/api/v1/field/grid/verify/{cid}")
def verify(cid: str, body: VerifyIn, me: Identity = Ident):
    """Çözüldü denen işi hücrenin görevlisi yerinde teyit eder ya da yeniden açar."""
    if body.result == "reopen" and not (body.note and len(body.note.strip()) >= 5):
        raise HTTPException(422, "Yeniden açmak için ne gördüğünüzü yazın")
    with tenant_tx(me.tenant) as c:
        t = _officer(c, me)
        if (prev := _replay(c, body.client_action_id)):
            return prev
    with tenant_tx(config.METRO) as c:
        k = c.execute("""SELECT k.id, k.verify_status, g.officer_id FROM complaint k JOIN grid_cell g ON g.id = k.grid_cell_id
                         WHERE k.id=%s FOR UPDATE OF k""", (cid,)).fetchone()
        if not k or k["officer_id"] != t["id"]:
            raise HTTPException(404, "Bu iş sizin hücrenizde değil")
        if k["verify_status"] != "pending":
            raise HTTPException(409, "Bu iş teyit beklemiyor")
        res: dict = {"id": cid, "result": body.result}
        if body.photo:
            if body.lon is None or body.lat is None:
                raise HTTPException(422, "Fotoğrafın konumu yok: telefonda konum izni gerekli")
            res.update(_store_photo(c, cid, t["id"], _ts(body.client_ts), body.lon, body.lat, body.photo))
        if body.result == "confirm":
            grid_feed.confirm(c, cid, t["id"], body.note)
        else:
            grid_feed.reopen(c, cid, t["id"], body.note.strip())
        audit.append(c, t["id"], me.tenant, f"grid.verify.{body.result}", {"id": cid})
        _remember(c, body.client_action_id, cid, t["id"], "grid_verify", body.client_ts, res)
    return res
