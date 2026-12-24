"""Kavşak kameraları: kurulum (varlıktaki kavşağı gerçek bir ana yol kavşağına oturtma) ve TEMSİLİ sayım akışı.

Gerçek sistemde kamera analitik yazılımı (ör. ONVIF + video analitik sunucusu) her 30-60 sn'de kol bazında
araç sınıfı sayımı, kuyruk uzunluğu ve doluluk yollar; bu modül aynı tabloya aynı biçimde yazar.
"""
from __future__ import annotations

import hashlib
import math
import os
import random
from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row

from .. import city
from .graph import BBOX, node_key
from .model import ROAD_CLASS, demand_hour, tod_profile

TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
# 1: temsili kameralar akşam zirvesinde tutulur (gösterim); 0: gün içi profil; auto: TomTom anahtarı varsa 0, yoksa 1
_peak = os.environ.get("MOCK_TRAFFIC_PEAK", "auto")
PEAK_DEMO = _peak == "1" or (_peak == "auto" and not os.environ.get("TOMTOM_API_KEY"))
INTERVAL_S = 60
# Hangi kavşak ne kadar yüklü (TEMSİLİ): J1 merkez ve J2 Turgut Özal zirvede sınırı aşar
HOT = {"J1": 1.6, "J2": 1.5, "J3": 1.2}
HEADINGS = ["K", "KD", "D", "GD", "G", "GB", "B", "KB"]

SNAP_SQL = """
WITH ends AS (
  SELECT ST_StartPoint(geom) AS p FROM road WHERE class IN ('trunk','primary','secondary')
  UNION ALL SELECT ST_EndPoint(geom) FROM road WHERE class IN ('trunk','primary','secondary')
), nodes AS (
  SELECT ST_SnapToGrid(p, 0.00001) AS p, count(*) AS deg FROM ends GROUP BY 1 HAVING count(*) >= 3
)
SELECT ST_X(n.p) AS x, ST_Y(n.p) AS y FROM nodes n
WHERE n.p && ST_MakeEnvelope(%(x0)s, %(y0)s, %(x1)s, %(y1)s, 4326)
ORDER BY n.p <-> ST_SetSRID(ST_MakePoint(%(x)s, %(y)s), 4326), n.deg DESC LIMIT 8
"""


def seed_cameras(cur):
    """Her TrafficFlowObserved kavşağına bir kamera: en yakın, en az 3 ana yol parçasının buluştuğu düğüm."""
    cur.execute("SELECT count(*) FROM traffic_camera")
    row = cur.fetchone()
    if (row["count"] if isinstance(row, dict) else row[0]) > 0:
        print("Kameralar zaten yüklü, atlanıyor.")
        return
    cur.execute("SELECT props->>'code' AS code, name, ST_X(geom) AS x, ST_Y(geom) AS y FROM asset "
                "WHERE type='TrafficFlowObserved' ORDER BY id")
    used = []
    for j in cur.fetchall():
        cur.execute(SNAP_SQL, {"x": j["x"] if isinstance(j, dict) else j[2], "y": j["y"] if isinstance(j, dict) else j[3], **dict(zip(("x0", "y0", "x1", "y1"), BBOX, strict=True))})
        cands = [((r["x"], r["y"]) if isinstance(r, dict) else tuple(r)) for r in cur.fetchall()]
        # iki kamera aynı kavşağa (ya da 150 m yakınına) düşmesin
        free = [p for p in cands if all(abs(p[0] - u[0]) + abs(p[1] - u[1]) > 0.0015 for u in used)]
        if not free:
            continue
        x, y = free[0]
        code, name = (j["code"], j["name"]) if isinstance(j, dict) else (j[0], j[1])
        used.append((x, y))
        cur.execute("INSERT INTO traffic_camera (id, junction_id, name, node_key, is_mock, geom) "
                    "VALUES (%s,%s,%s,%s,true,ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                    (f"KAM-{code}", code, name, node_key(x, y), x, y))


def _noise(*parts) -> float:
    h = hashlib.sha1("|".join(map(str, parts)).encode()).digest()
    return h[0] / 255.0


def heading(g, u: str, v: str) -> str:
    (x1, y1), (x2, y2) = (map(float, u.split(",")), map(float, v.split(",")))
    ang = (math.degrees(math.atan2(x1 - x2, y1 - y2)) + 360) % 360  # kavşağa hangi yönden geliniyor
    return HEADINGS[int((ang + 22.5) // 45) % 8]


def approaches(g, node: str) -> list[tuple[str, str]]:
    """Kavşağa giren yönlü kenarlar (n → kavşak). Kısa bağlantı parçaları ve mahalle sokakları sayılmaz."""
    out = []
    for n in g.adj.get(node, ()):
        e = g.edges.get((n, node))
        if e and e.cls in ("trunk", "primary", "secondary", "tertiary"):
            out.append((n, node))
    return out[:6]


def observation(e, junction: str, ts: datetime, plan_relief: float = 0.0, rnd: random.Random | None = None) -> dict:
    """Tek kol için bir sayım. Talep → ölçülen akış (kapasiteyi aşamaz) ve doluluk (sıkışıkta yükselir)."""
    rnd = rnd or random.Random()
    h = ts.astimezone(TR)
    hour = demand_hour(h.hour + h.minute / 60, PEAK_DEMO)
    c = ROAD_CLASS[e.cls]
    demand_x = c["base"] * 1.4 * tod_profile(hour) * HOT.get(junction, 1.0) * (0.85 + 0.3 * _noise(e.id, e.u))
    demand_x = max(0.05, demand_x * (1 + rnd.gauss(0, 0.05)) - plan_relief / e.cap)
    flow = min(demand_x, 0.98) * e.cap                                   # PCU/sa
    occ = demand_x / 2 if demand_x < 0.95 else min(0.95, 0.475 + (demand_x - 0.95) * 0.9)
    heavy_share = (0.13 if e.cls == "trunk" else 0.08) * (0.7 + 0.6 * _noise("h", e.id))
    pcu = flow * INTERVAL_S / 3600
    # PCU'yu sınıflara böl: araç sayısı = pcu / ortalama PCU
    shares = {"cars": 1 - heavy_share - 0.07, "heavy": heavy_share, "buses": 0.03, "motorcycles": 0.04}
    avg_pcu = shares["cars"] + 2.5 * shares["heavy"] + 2.0 * shares["buses"] + 0.4 * shares["motorcycles"]
    veh = pcu / avg_pcu
    return {"cars": round(veh * shares["cars"]), "heavy": round(veh * shares["heavy"]),
            "buses": round(veh * shares["buses"]), "motorcycles": round(veh * shares["motorcycles"]),
            "queue_m": round(max(0.0, demand_x - 0.7) * 320 * (1 + rnd.random() * 0.2), 1),
            "occupancy": round(occ, 3)}


def step(conn, g, plans: list[dict], ts: datetime | None = None, backfill_hours: float = 0):
    """Tüm kameralar için bir (ya da geriye dönük birçok) ölçüm yazar."""
    ts = ts or datetime.now(timezone.utc)
    cams = conn.cursor(row_factory=dict_row).execute("SELECT id, junction_id, node_key FROM traffic_camera").fetchall()
    relief: dict[int, float] = {}
    for p in plans:   # onaylanmış yönlendirme planları koridordan trafiği alır
        for rid in p.get("corridor_road_ids", []):
            relief[rid] = relief.get(rid, 0.0) + float(p.get("moved_pcu_h", 0))
    times = [ts] if not backfill_hours else [ts - timedelta(seconds=INTERVAL_S * i)
                                             for i in range(int(backfill_hours * 3600 / INTERVAL_S), 0, -1)]
    rows = []
    rnd = random.Random()
    for t in times:
        for cam in cams:
            for k in approaches(g, cam["node_key"]):
                e = g.edges[k]
                o = observation(e, cam["junction_id"], t, relief.get(e.id, 0.0), rnd)
                rows.append((t, cam["id"], e.id, heading(g, *k), INTERVAL_S, o["cars"], o["heavy"], o["buses"],
                             o["motorcycles"], o["queue_m"], o["occupancy"]))
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO traffic_camera_obs (ts, camera_id, road_id, heading, interval_s, cars, heavy, "
                        "buses, motorcycles, queue_m, occupancy, is_mock) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)",
                        rows)
        cur.execute("DELETE FROM traffic_camera_obs WHERE ts < now() - interval '3 days'")
    conn.commit()
    return len(rows)
