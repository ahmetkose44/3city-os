"""TEMSİLİ grid devriyesi: görevliler hücrelerini dolaşır, sorun görünce fotoğraflı bildirir, çözülen işleri teyit eder.

Gerçek kullanımda bu kayıtlar saha telefonundan gelir (/api/v1/field/grid/*); akış MOCK_GRID=0 ile kapanır.
"""
import hashlib
import random
from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row

from .. import city
from ..routers.complaints import ComplaintIn, create

TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
REPORTS = {  # görevlinin gözle göreceği sorunlar
    "temizlik": ["Konteyner taşmış, çevreye çöp saçılmış", "Moloz dökülmüş", "Kaldırımda biriken yaprak ve çöp"],
    "yol_kaldirim": ["Asfaltta çökme var", "Kaldırım taşı yerinden çıkmış", "Rögar kapağı yol seviyesinin altında"],
    "aydinlatma": ["Direk lambası gündüz yanıyor", "Lamba armatürü sarkıyor"],
    "zabita": ["Kaldırım işgali, yayalar yola iniyor", "Ruhsatsız tabela"],
    "park": ["Oyun parkında kırık kaydırak", "Bank kırık", "Çim sulama borusu patlak"],
    "su_ariza": ["Vana odasından su sızıyor", "Yolda su birikintisi, boru kaçağı olabilir"],
    "kanalizasyon": ["Izgara tıkalı, yağmur suyu birikiyor"],
}
WEIGHTS = {"temizlik": 5, "yol_kaldirim": 4, "aydinlatma": 2, "zabita": 3, "park": 2, "su_ariza": 1, "kanalizasyon": 1}
PATROL_MIN = (18, 45)
REPORTS_PER_HOUR = 4.0
VERIFY_AFTER_MIN = (15, 90)
REOPEN_P = 0.08


def _h(s: str) -> float:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def on_duty(officer_id: str, ts: datetime) -> bool:
    """Gündüz (07-23) görevlilerin %90'ı, gece üçte biri sahada. Aynı gün aynı kişi aynı sonucu verir."""
    t = ts.astimezone(TR)
    day = t.strftime("%Y%m%d")
    if _h(officer_id + day + "izin") < 0.06:  # izinli / raporlu
        return False
    return 7 <= t.hour < 23 or _h(officer_id + day + "gece") < 0.33


def _cells(cur):
    rows = cur.execute("""SELECT g.id, g.officer_id, ST_X(ST_Centroid(g.geom)) AS x, ST_Y(ST_Centroid(g.geom)) AS y,
                                 (SELECT max(started_at) FROM grid_patrol p WHERE p.cell_id = g.id) AS last
                          FROM grid_cell g JOIN field_team t ON t.id = g.officer_id
                          WHERE t.is_mock""").fetchall()   # gerçek kişiler (muhtarlar) adına temsili devriye üretilmez
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["officer_id"], []).append(r)
    return by


def _next_cell(cells: list, last: dict, rnd: random.Random):
    """En uzun süredir uğranmayan hücrelerden birini seç (biraz rastgelelik: görevli rotayı ezberletmez)."""
    far = datetime(2000, 1, 1, tzinfo=timezone.utc)
    ranked = sorted(cells, key=lambda c: last.get(c["id"]) or far)
    return rnd.choice(ranked[:3])


def _point(c, rnd):
    return c["x"] + (rnd.random() - .5) * 0.005, c["y"] + (rnd.random() - .5) * 0.004


def backfill(cur, now: datetime):
    if cur.execute("SELECT count(*) AS n FROM grid_patrol WHERE ended_at > now() - interval '6 hours'").fetchone()["n"]:
        return False
    rnd = random.Random(42)
    for oid, cells in _cells(cur).items():
        last: dict = {}
        t = now - timedelta(hours=24)
        while t < now - timedelta(minutes=PATROL_MIN[1]):
            if not on_duty(oid, t):
                t += timedelta(minutes=30)
                continue
            c = _next_cell(cells, last, rnd)
            dur = timedelta(minutes=rnd.uniform(*PATROL_MIN))
            x, y = _point(c, rnd)
            cur.execute("""INSERT INTO grid_patrol (cell_id, officer_id, started_at, ended_at, is_mock, geom)
                           VALUES (%s,%s,%s,%s,true, ST_SetSRID(ST_MakePoint(%s,%s),4326))""", (c["id"], oid, t, t + dur, x, y))
            last[c["id"]] = t
            t += dur + timedelta(minutes=rnd.uniform(4, 15))
    # geçmiş görevli bildirimleri (son 24 saat)
    for _ in range(int(REPORTS_PER_HOUR * 6)):
        _report(cur, now - timedelta(hours=random.uniform(0.3, 23.5)), history=True)
    # geçmişte çözülmüş kayıtların teyidi yapılmış sayılır
    cur.execute("""UPDATE complaint SET verify_status='confirmed', verified_by=g.officer_id,
                   verified_at=resolved_at + make_interval(mins => 15 + (random()*70)::int)
                   FROM grid_cell g JOIN field_team t ON t.id = g.officer_id AND t.is_mock
                   WHERE g.id = complaint.grid_cell_id AND complaint.status='resolved'
                     AND complaint.verify_status='pending' AND complaint.resolved_at < now() - interval '90 minutes'""")
    return True


def _report(cur, ts: datetime, history: bool = False, officer: dict | None = None):
    cat = random.choices(list(WEIGHTS), weights=list(WEIGHTS.values()))[0]
    if officer is None:
        officer = cur.execute("""SELECT p.officer_id, p.cell_id, ST_X(p.geom) AS x, ST_Y(p.geom) AS y FROM grid_patrol p
                                 WHERE p.started_at <= %s AND coalesce(p.ended_at, now()) >= %s AND p.geom IS NOT NULL
                                 ORDER BY random() LIMIT 1""", (ts, ts)).fetchone()
    if not officer:
        return None
    body = ComplaintIn(channel="grid", category=cat, description=random.choice(REPORTS[cat]),
                       lon=officer["x"], lat=officer["y"], priority=3 if random.random() < 0.05 else 2)
    r = create(cur, body, officer["officer_id"], is_mock=True, source_created_at=ts)
    cur.execute("UPDATE complaint SET reported_by=%s, grid_cell_id=coalesce(grid_cell_id, %s) WHERE id=%s",
                (officer["officer_id"], officer["cell_id"], r["id"]))
    if history:
        cur.execute("UPDATE complaint_event SET ts=%s WHERE complaint_id=%s", (ts, r["id"]))
    if history:
        team = cur.execute("SELECT suggested_team_id FROM complaint WHERE id=%s", (r["id"],)).fetchone()["suggested_team_id"]
        a = ts + timedelta(minutes=random.uniform(3, 25))
        z = a + timedelta(hours=random.uniform(0.4, 8))
        now = datetime.now(timezone.utc)
        if team and a < now:
            cur.execute("UPDATE complaint SET status='assigned', team_id=%s, assigned_at=%s WHERE id=%s", (team, a, r["id"]))
            cur.execute("INSERT INTO complaint_event (complaint_id, ts, actor, status) VALUES (%s,%s,'kom.sevk','assigned')",
                        (r["id"], a))
            if z < now:
                cur.execute("UPDATE complaint SET status='resolved', started_at=%s, resolved_at=%s, resolution_note='Giderildi' "
                            "WHERE id=%s", (a, z, r["id"]))
                cur.execute("INSERT INTO complaint_event (complaint_id, ts, actor, status) VALUES (%s,%s,'ekip','resolved')",
                            (r["id"], z))
    return r["id"]


def step(conn, backfill_first: bool = False):
    cur = conn.cursor(row_factory=dict_row)
    now = datetime.now(timezone.utc)
    if backfill_first:
        if backfill(cur, now):
            conn.commit()
            print("Geçmiş 24 saat TEMSİLİ grid devriyesi üretildi.", flush=True)
        return
    rnd = random.Random()
    open_ = {r["officer_id"]: r for r in cur.execute(
        "SELECT id, officer_id, cell_id, started_at FROM grid_patrol WHERE ended_at IS NULL").fetchall()}
    cells = _cells(cur)
    for oid, cl in cells.items():
        p = open_.get(oid)
        duty = on_duty(oid, now)
        if p and (not duty or now - p["started_at"] > timedelta(minutes=PATROL_MIN[0] + _h(str(p["id"])) * 27)):
            cur.execute("UPDATE grid_patrol SET ended_at=now() WHERE id=%s", (p["id"],))
            p = None
        if not duty:
            cur.execute("UPDATE field_team SET status='off_duty', updated_at=now() WHERE id=%s AND status<>'off_duty'", (oid,))
            continue
        if not p:
            c = _next_cell(cl, {c["id"]: c["last"] for c in cl}, rnd)
            x, y = _point(c, rnd)
            cur.execute("""INSERT INTO grid_patrol (cell_id, officer_id, started_at, is_mock, geom)
                           VALUES (%s,%s,now(),true, ST_SetSRID(ST_MakePoint(%s,%s),4326))""", (c["id"], oid, x, y))
            cur.execute("UPDATE field_team SET status='available', geom=ST_SetSRID(ST_MakePoint(%s,%s),4326), updated_at=now() "
                        "WHERE id=%s", (x, y, oid))
        else:  # hücre içinde yürür
            c = next((c for c in cl if c["id"] == p["cell_id"]), None)
            if c:
                x, y = _point(c, rnd)
                cur.execute("UPDATE field_team SET status='available', geom=ST_SetSRID(ST_MakePoint(%s,%s),4326), "
                            "updated_at=now() WHERE id=%s", (x, y, oid))
    from .. import config
    if rnd.random() < REPORTS_PER_HOUR * config.MOCK_INTERVAL_S / 3600:
        _report(cur, now)
    # teyit: çözülen işe hücrenin görevlisi bakar; çoğu onaylanır, bir kısmı yeniden açılır
    for k in cur.execute("""SELECT k.id, k.resolved_at, g.officer_id FROM complaint k JOIN grid_cell g ON g.id = k.grid_cell_id
                            JOIN field_team t ON t.id = g.officer_id AND t.is_mock
                            WHERE k.verify_status='pending' AND k.is_mock
                              AND k.resolved_at < now() - interval '15 minutes' LIMIT 20""").fetchall():
        if now - k["resolved_at"] < timedelta(minutes=VERIFY_AFTER_MIN[0] + _h(k["id"]) * (VERIFY_AFTER_MIN[1] - VERIFY_AFTER_MIN[0])):
            continue
        if _h(k["id"] + "ret") < REOPEN_P:
            reopen(cur, k["id"], k["officer_id"], "Yerinde bakıldı, sorun sürüyor")
        else:
            confirm(cur, k["id"], k["officer_id"], None)
    conn.commit()


def confirm(cur, cid: str, officer: str, note: str | None):
    cur.execute("UPDATE complaint SET verify_status='confirmed', verified_at=now(), verified_by=%s WHERE id=%s", (officer, cid))
    cur.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,'resolved',%s)",
                (cid, officer, "Grid görevlisi yerinde teyit etti" + (f": {note}" if note else "")))


def reopen(cur, cid: str, officer: str, note: str):
    cur.execute("""UPDATE complaint SET verify_status='reopened', verified_at=now(), verified_by=%s, status='assigned',
                   resolved_at=NULL, reopen_count=reopen_count+1, assigned_at=now(), started_at=NULL WHERE id=%s""", (officer, cid))
    cur.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,%s,'assigned',%s)",
                (cid, officer, "Teyitte yeniden açıldı: " + note))
