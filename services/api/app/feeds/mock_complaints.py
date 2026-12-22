"""TEMSİLİ ihbar / şikâyet akışı: yeni kayıtlar üretir, ekip atar, çözer, ekipleri hareket ettirir.

Gerçek çağrı merkezi (ALO 153 / Beyaz Masa) bağlanınca kapatılır: MOCK_COMPLAINTS=0.
"""
import random
from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row

from ..routers.complaints import CATEGORIES, METRO_UNITS
from .. import config, demo

TEXTS = {
    "su_ariza": ["Sokakta su borusu patladı, su akıyor", "Sabahtan beri su yok", "Su basıncı çok düşük"],
    "kanalizasyon": ["Kanalizasyon taştı, koku var", "Rögar kapağı kırık"],
    "yol_kaldirim": ["Yolda büyük çukur var", "Kaldırım taşları sökülmüş", "Asfalt bozuk, araçlar zarar görüyor"],
    "temizlik": ["Çöp konteyneri 3 gündür boşaltılmadı", "Pazar yeri sonrası çöpler toplanmadı"],
    "aydinlatma": ["Sokak lambası yanmıyor", "Parktaki aydınlatma arızalı"],
    "gurultu": ["Gece geç saatte inşaat gürültüsü", "İş yerinden yüksek müzik"],
    "zabita": ["Kaldırım işgali var, yürünmüyor", "Seyyar satıcı yolu kapatıyor"],
    "park": ["Parktaki salıncak kırık", "Ağaç dalı tellere değiyor"],
    "ulasim": ["Otobüs durakta durmadan geçti", "Sefer saatlerine uyulmuyor"],
}
WEIGHTS = {"su_ariza": 5, "kanalizasyon": 2, "yol_kaldirim": 4, "temizlik": 5, "aydinlatma": 3, "gurultu": 2,
           "zabita": 2, "park": 2, "ulasim": 2}
CHANNELS = ["alo153"] * 6 + ["beyaz_masa"] * 2 + ["mobil"] * 3 + ["web", "cimer", "sosyal_medya", "e_posta"]
NOTES = ["Arıza giderildi", "Bölge temizlendi", "Onarım tamamlandı", "Vatandaş bilgilendirildi"]

demo.apply("feeds.mock_complaints", globals())


def _new(cur, ts: datetime, status: str | None = None):
    cat = random.choices(list(WEIGHTS), weights=list(WEIGHTS.values()))[0]
    nb = cur.execute("SELECT id, tenant_id, ST_X(p) AS x, ST_Y(p) AS y FROM (SELECT id, tenant_id, "
                     "ST_PointOnSurface(geom) AS p, population FROM neighborhood WHERE population > 0) n "
                     "ORDER BY random() * (1 + population / 5000.0) DESC LIMIT 1").fetchone()
    unit, sla_h = CATEGORIES[cat][1], CATEGORIES[cat][2]
    owner = config.METRO if unit in METRO_UNITS else nb["tenant_id"]
    prio = 3 if random.random() < 0.1 else 2 if random.random() < 0.7 else 1
    if prio == 3:
        sla_h = min(sla_h, 4)
    cid = "IHB-" + str(cur.execute("SELECT nextval('complaint_seq') AS n").fetchone()["n"])
    x, y = nb["x"] + (random.random() - .5) * 0.004, nb["y"] + (random.random() - .5) * 0.003
    cur.execute("""INSERT INTO complaint (id, tenant_id, channel, category, description, priority, neighborhood_id, geom,
                   sla_due, is_mock, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326), %s, true, %s)""",
                (cid, owner, random.choice(CHANNELS), cat, random.choice(TEXTS[cat]), prio, nb["id"], x, y,
                 ts + timedelta(hours=sla_h), ts))
    cur.execute("INSERT INTO complaint_event (complaint_id, ts, actor, status, note) VALUES (%s,%s,'cagri.merkezi','received',NULL)",
                (cid, ts))
    if status == "resolved":  # geçmiş kayıt: çözülmüş olarak
        a = ts + timedelta(minutes=random.randint(10, 90))
        r = a + timedelta(hours=random.uniform(0.5, sla_h * 1.2))
        team = cur.execute("SELECT id FROM field_team WHERE unit=%s AND tenant_id=%s ORDER BY random() LIMIT 1",
                           (unit, owner)).fetchone()
        if r < datetime.now(timezone.utc) and team:
            cur.execute("UPDATE complaint SET status='resolved', team_id=%s, assigned_at=%s, started_at=%s, resolved_at=%s, "
                        "resolution_note=%s WHERE id=%s", (team["id"], a, a, r, random.choice(NOTES), cid))
            for st, t in (("assigned", a), ("resolved", r)):
                cur.execute("INSERT INTO complaint_event (complaint_id, ts, actor, status) VALUES (%s,%s,'ekip',%s)", (cid, t, st))


def _nb_factor(nb_id: str) -> float:
    """Mahalleye özgü TEMSİLİ hizmet hızı çarpanı (0,55 hızlı ... 1,9 yavaş): puan sıralamasında fark görünsün."""
    import hashlib
    h = int(hashlib.md5(nb_id.encode()).hexdigest()[:6], 16) / 0xFFFFFF
    return 0.55 + 1.35 * h ** 1.6


def history(cur, days: int = 60, per_day: int = 110):
    """Mahalle puanı için geçmiş 60 günlük çözülmüş kayıtlar (TEMSİLİ). Bir kez çalışır."""
    if cur.execute("SELECT count(*) AS n FROM complaint WHERE is_mock AND created_at < now() - interval '7 days'").fetchone()["n"]:
        return 0
    nbs = cur.execute("SELECT id, tenant_id, population, ST_X(ST_PointOnSurface(geom)) AS x, ST_Y(ST_PointOnSurface(geom)) AS y "
                      "FROM neighborhood WHERE population > 0").fetchall()
    teams: dict = {}
    for t in cur.execute("SELECT id, unit, tenant_id FROM field_team WHERE unit NOT IN ('grid', 'muhtar')").fetchall():
        teams.setdefault((t["unit"], t["tenant_id"]), []).append(t["id"])
    now = datetime.now(timezone.utc)
    rnd = random.Random(7)
    rows = []
    for _ in range(days * per_day):
        nb = rnd.choices(nbs, weights=[n["population"] for n in nbs])[0]
        f = _nb_factor(nb["id"])
        cat = rnd.choices(list(WEIGHTS), weights=list(WEIGHTS.values()))[0]
        unit, sla_h = CATEGORIES[cat][1], CATEGORIES[cat][2]
        owner = config.METRO if unit in METRO_UNITS else nb["tenant_id"]
        team = rnd.choice(teams.get((unit, owner)) or [None])
        ts = now - timedelta(days=rnd.uniform(7, days))
        a = ts + timedelta(minutes=rnd.uniform(5, 60) * f)
        ratio = rnd.lognormvariate(-0.6, 0.55) * f
        z = ts + timedelta(hours=sla_h * ratio)
        rating = None
        if rnd.random() < 0.4:
            base = 5 if ratio < 0.4 else 4 if ratio < 0.8 else 3 if ratio < 1.1 else 2 if ratio < 1.6 else 1
            rating = max(1, min(5, base + rnd.choice([-1, 0, 0, 0, 1])))
        reopen = 1 if rnd.random() < 0.03 * f else 0
        x, y = nb["x"] + (rnd.random() - .5) * 0.004, nb["y"] + (rnd.random() - .5) * 0.003
        cid = "IHB-" + str(cur.execute("SELECT nextval('complaint_seq') AS n").fetchone()["n"])
        rows.append((cid, owner, rnd.choice(CHANNELS), cat, rnd.choice(TEXTS[cat]), 2, nb["id"], x, y, ts + timedelta(hours=sla_h),
                     ts, team, a, a, z, rnd.choice(NOTES), rating, z + timedelta(hours=2) if rating else None, reopen))
    cur.executemany("""INSERT INTO complaint (id, tenant_id, channel, category, description, priority, neighborhood_id, geom, sla_due,
                       is_mock, created_at, status, team_id, assigned_at, started_at, resolved_at, resolution_note, citizen_rating,
                       rated_at, reopen_count, verify_status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326), %s, true, %s, 'resolved', %s,%s,%s,%s,%s,%s,%s,%s,
                       'confirmed')""", rows)
    return len(rows)


def step(conn, backfill: bool = False):
    cur = conn.cursor(row_factory=dict_row)
    now = datetime.now(timezone.utc)
    if backfill:
        n = history(cur)
        if n:
            conn.commit()
            print(f"Mahalle puanı için {n} geçmiş TEMSİLİ kayıt üretildi (60 gün).", flush=True)
        if cur.execute("SELECT count(*) AS n FROM complaint WHERE is_mock AND created_at > now() - interval '7 days'").fetchone()["n"]:
            return
        for _ in range(90):
            _new(cur, now - timedelta(hours=random.uniform(0.2, 48)), "resolved" if random.random() < 0.75 else None)
        conn.commit()
        print("Geçmiş 48 saat TEMSİLİ ihbar kaydı üretildi.")
        return
    if random.random() < 0.2:  # 30 sn'de bir çalışırsa ≈ saatte 24 yeni kayıt
        _new(cur, now)
    # Atama: bekleyen kayıtları uygun boş ekibe ver (5 dk sonra)
    for k in cur.execute("""SELECT k.id, k.tenant_id, k.category FROM complaint k WHERE k.is_mock AND k.status='received'
                            AND k.created_at < now() - interval '5 minutes' ORDER BY k.priority DESC, k.created_at LIMIT 3""").fetchall():
        unit = CATEGORIES[k["category"]][1]
        t = cur.execute("""SELECT id FROM field_team WHERE unit=%s AND tenant_id=%s AND status='available'
                           ORDER BY random() LIMIT 1""", (unit, k["tenant_id"])).fetchone()
        if t:
            cur.execute("UPDATE complaint SET status='assigned', team_id=%s, assigned_at=now() WHERE id=%s", (t["id"], k["id"]))
            cur.execute("UPDATE field_team SET status='en_route', updated_at=now() WHERE id=%s", (t["id"],))
            cur.execute("INSERT INTO complaint_event (complaint_id, actor, status, note) VALUES (%s,'kom.otomatik','assigned',%s)",
                        (k["id"], t["id"]))
    # Ekipler hedefe ilerler; varınca çalışmaya başlar, bir süre sonra çözer
    for k in cur.execute("""SELECT k.id, k.status, k.team_id, k.started_at, ST_X(k.geom) AS x, ST_Y(k.geom) AS y,
                                   ST_X(t.geom) AS tx, ST_Y(t.geom) AS ty FROM complaint k JOIN field_team t ON t.id=k.team_id
                            WHERE k.is_mock AND k.status IN ('assigned','in_progress')""").fetchall():
        if k["status"] == "assigned":
            dx, dy = k["x"] - k["tx"], k["y"] - k["ty"]
            if abs(dx) + abs(dy) < 0.003:
                cur.execute("UPDATE complaint SET status='in_progress', started_at=now() WHERE id=%s", (k["id"],))
                cur.execute("UPDATE field_team SET status='on_site', geom=%s::geometry, updated_at=now() WHERE id=%s",
                            (f"SRID=4326;POINT({k['x']} {k['y']})", k["team_id"]))
                cur.execute("INSERT INTO complaint_event (complaint_id, actor, status) VALUES (%s,'ekip','in_progress')", (k["id"],))
            else:
                f = min(1.0, 0.004 / (abs(dx) + abs(dy)))
                cur.execute("UPDATE field_team SET geom=ST_SetSRID(ST_MakePoint(%s,%s),4326), updated_at=now() WHERE id=%s",
                            (k["tx"] + dx * f, k["ty"] + dy * f, k["team_id"]))
        elif k["started_at"] < now - timedelta(minutes=random.uniform(8, 40)):
            cur.execute("UPDATE complaint SET status='resolved', resolved_at=now(), resolution_note=%s WHERE id=%s",
                        (random.choice(NOTES), k["id"]))
            if random.random() < 0.4:  # vatandaşın bir kısmı sonucu puanlar (TEMSİLİ)
                cur.execute("""UPDATE complaint SET citizen_rating = CASE WHEN resolved_at - created_at < (sla_due - created_at) / 2 THEN 5
                               WHEN resolved_at <= sla_due THEN 4 ELSE 2 END, rated_at = now() WHERE id=%s AND citizen_id IS NULL""",
                            (k["id"],))
            cur.execute("UPDATE field_team SET status='available', updated_at=now() WHERE id=%s", (k["team_id"],))
            cur.execute("INSERT INTO complaint_event (complaint_id, actor, status) VALUES (%s,'ekip','resolved')", (k["id"],))
    conn.commit()
