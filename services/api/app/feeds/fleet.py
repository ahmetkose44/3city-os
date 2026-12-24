"""TEMSİLİ canlı araç akışı: trambüs ve otobüsler gerçek güzergâhlarında, zabıta, itfaiye, hizmet ve tuzlama
araçları gerçek yol ağında hareket eder. Gerçek kurulumda araç takip sistemi (GPS/AVL) bu tabloyu besler.

Çalıştırma: python -m app.feeds.fleet  (FLEET_INTERVAL_S, varsayılan 3 sn)
"""
import math
import os
import random
import time
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

from .. import city, config

INTERVAL = float(os.environ.get("FLEET_INTERVAL_S", "3"))
TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
SPEED = {"tram": 24, "bus": 20, "zabita": 22, "itfaiye": 45, "hizmet": 14, "tuzlama": 28}   # km/sa ortalama
KX, KY = math.cos(math.radians(city.CITY["center"][1])) * 111.32, 110.57


def seglen(a, b):
    return math.hypot((a[0] - b[0]) * KX, (a[1] - b[1]) * KY)


class Path:
    """Bir çoklu çizgi üzerinde km cinsinden konum."""
    def __init__(self, coords):
        self.c = coords
        self.cum = [0.0]
        for a, b in zip(coords, coords[1:], strict=False):
            self.cum.append(self.cum[-1] + seglen(a, b))
        self.km = self.cum[-1] or 0.001

    def at(self, d):
        d = max(0.0, min(self.km, d))
        for i in range(1, len(self.cum)):
            if self.cum[i] >= d:
                a, b = self.c[i - 1], self.c[i]
                t = (d - self.cum[i - 1]) / ((self.cum[i] - self.cum[i - 1]) or 1)
                hd = (math.degrees(math.atan2((b[0] - a[0]) * KX, (b[1] - a[1]) * KY)) + 360) % 360
                return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, hd
        x, y = self.c[-1]
        return x, y, 0.0


def load(conn):
    lines = {r["id"]: (Path(r["c"]["coordinates"]), r["vehicles"]) for r in conn.execute(
        "SELECT id, vehicles, ST_AsGeoJSON(geom)::json AS c FROM transit_line").fetchall()}
    stops = {}
    for r in conn.execute("SELECT line_id, name, at_km FROM transit_stop WHERE name IS NOT NULL ORDER BY line_id, at_km").fetchall():
        stops.setdefault(r["line_id"], []).append((r["at_km"], r["name"]))
    roads = [Path(r["c"]["coordinates"]) for r in conn.execute(
        """SELECT ST_AsGeoJSON(ST_GeometryN(ST_Multi(ST_LineMerge(ST_Collect(geom))), 1))::json AS c FROM road
           WHERE class IN ('primary','secondary','tertiary') AND name IS NOT NULL GROUP BY name
           HAVING ST_Length(ST_Collect(geom)::geography) > 1500""").fetchall()]
    vehicles = conn.execute("SELECT id, kind, tenant_id, line_id, fuel_pct, salt_t FROM vehicle WHERE is_mock").fetchall()
    return lines, stops, roads, vehicles


LIVE_RAIL = bool(city.PACK.get("portal", {}).get("rail_feed"))
RAIL_INTERVAL_S = 30


def sync_trains(conn):
    """Canlı tren konumları (GTFS-Realtime, ör. LIRR): gerçek kayıt, is_mock = false. Akış yoksa trenler haritadan kalkar."""
    from ..transit import board
    x0, y0, x1, y1 = city.LON_MIN, city.LAT_MIN, city.LON_MAX, city.LAT_MAX
    lines = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM transit_line WHERE mode = 'tram'").fetchall()}
    seen = []
    for t in board.rail()["trains"]:
        if not (x0 <= t["lon"] <= x1 and y0 <= t["lat"] <= y1):
            continue
        vid = f"RT-{t['id']}"
        seen.append(vid)
        conn.execute("""INSERT INTO vehicle (id, tenant_id, kind, name, line_id, status, delay_min, next_stop, is_mock, geom)
                        VALUES (%s,%s,'tram',%s,%s,'seferde',%s,%s,false, ST_SetSRID(ST_MakePoint(%s,%s),4326))
                        ON CONFLICT (id) DO UPDATE SET line_id=EXCLUDED.line_id, delay_min=EXCLUDED.delay_min, next_stop=EXCLUDED.next_stop,
                          name=EXCLUDED.name, geom=EXCLUDED.geom, updated_at=now(),
                          heading=CASE WHEN ST_Equals(vehicle.geom, EXCLUDED.geom) THEN vehicle.heading
                                       ELSE coalesce(degrees(ST_Azimuth(vehicle.geom, EXCLUDED.geom)), 0) END""",
                     (vid, config.METRO, f"{t['branch'] or 'Train'} → {t['destination'] or '?'}", lines.get(f"LIRR {t['branch']}"),
                      t["delay_min"], t["destination"], t["lon"], t["lat"]))
    conn.execute("DELETE FROM vehicle WHERE kind = 'tram' AND NOT is_mock AND NOT (id = ANY(%s))", (seen,))


def main():
    rnd = random.Random(7)
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                lines, stops, roads, vehicles = load(conn)
                if not vehicles:
                    print("Araç yok (seed bekleniyor)")
                    time.sleep(10)
                    continue
                state = {}
                per_line = {}
                for v in vehicles:
                    if v["line_id"]:
                        k = per_line.get(v["line_id"], 0)
                        per_line[v["line_id"]] = k + 1
                        p, n = lines[v["line_id"]]
                        state[v["id"]] = {"path": p, "d": p.km * 2 * k / n, "delay": rnd.uniform(-1, 4), "load": rnd.uniform(20, 80)}
                    else:
                        state[v["id"]] = {"path": rnd.choice(roads), "d": 0.0, "dir": 1, "moving": v["kind"] != "itfaiye" or rnd.random() < 0.3,
                                           "crit": v["kind"] == "tuzlama" and rnd.random() < 0.3}  # gündüz de köprü/rampa nöbeti
                        state[v["id"]]["d"] = rnd.uniform(0, state[v["id"]]["path"].km)
                print(f"Araç akışı: {len(vehicles)} araç, {len(roads)} yol güzergâhı", flush=True)
                last, last_rail = time.time(), 0.0
                while True:
                    now = time.time()
                    dt_h = (now - last) / 3600
                    last = now
                    hour = datetime.now(TR).hour
                    if LIVE_RAIL and now - last_rail > RAIL_INTERVAL_S:
                        last_rail = now
                        try:
                            sync_trains(conn)
                        except psycopg.OperationalError:
                            raise
                        except Exception as e:  # tren akışı hatası araç akışını durdurmasın
                            print("Canlı tren akışı hatası:", type(e).__name__, e, flush=True)
                    rows = []
                    for v in vehicles:
                        s = state[v["id"]]
                        p = s["path"]
                        kind = v["kind"]
                        if v["line_id"]:
                            s["d"] = (s["d"] + SPEED[kind] * dt_h * rnd.uniform(0.6, 1.3)) % (2 * p.km)
                            d = s["d"] if s["d"] <= p.km else 2 * p.km - s["d"]       # gidiş-dönüş
                            x, y, hd = p.at(d)
                            if s["d"] > p.km:
                                hd = (hd + 180) % 360
                            s["delay"] = max(-2, min(15, s["delay"] + rnd.uniform(-0.3, 0.3) - 0.03 * (s["delay"] - 1.5)))  # ortalamaya döner
                            peak = 1.35 if hour in (7, 8, 17, 18) else 1
                            s["load"] = max(5, min(100, s["load"] + rnd.uniform(-6, 6) * peak))
                            st = stops.get(v["line_id"], [])
                            nxt = next((n for k, n in st if k > d), st[-1][1] if st else None) if s["d"] <= p.km else \
                                next((n for k, n in reversed(st) if k < d), st[0][1] if st else None)
                            rows.append((x, y, hd, SPEED[kind], s["load"], s["delay"], nxt, "seferde", None, v["id"], SPEED[kind] * dt_h))
                            continue
                        status = {"zabita": "devriyede", "itfaiye": "görevde" if s["moving"] else "istasyonda",
                                  "hizmet": "görevde", "tuzlama": "tuzlamada" if (hour >= 20 or hour < 9 or s.get("crit")) else "nöbette"}[kind]
                        moving = s["moving"] and not (kind == "tuzlama" and status == "nöbette" and rnd.random() < 0.7)
                        step = SPEED[kind] * dt_h * rnd.uniform(0.5, 1.4) if moving else 0
                        s["d"] += step * s["dir"]
                        if s["d"] >= p.km or s["d"] <= 0:
                            s["dir"] *= -1
                            if rnd.random() < 0.3:
                                s["path"] = rnd.choice(roads)
                                s["d"] = 0
                                s["dir"] = 1
                                p = s["path"]
                        x, y, hd = p.at(s["d"])
                        if s["dir"] < 0:
                            hd = (hd + 180) % 360
                        salt = None
                        if kind == "tuzlama":
                            salt = (v["salt_t"] or 0) - (step * 0.012 if status == "tuzlamada" else 0)   # ~12 kg/km
                            if salt < 0.8:   # depoya dönüp doldurur
                                salt = 9.0
                                conn.execute("UPDATE salt_depot SET stock_t = greatest(0, stock_t - 8.2) WHERE tenant_id=%s", (v["tenant_id"],))
                            v["salt_t"] = salt
                        rows.append((x, y, hd, SPEED[kind] if moving else 0, None, None, None, status, salt, v["id"], step))
                    with conn.cursor() as cur:
                        cur.executemany("""UPDATE vehicle SET geom=ST_SetSRID(ST_MakePoint(%s,%s),4326), heading=%s, speed_kmh=%s,
                            load_pct=%s, delay_min=%s, next_stop=%s, status=%s, salt_t=coalesce(%s, salt_t),
                            km_today = km_today + %s, fuel_l_today = fuel_l_today + %s * CASE WHEN kind IN ('tram') THEN 0 ELSE 0.32 END,
                            fuel_pct = CASE WHEN kind='tram' THEN NULL ELSE greatest(8, coalesce(fuel_pct,60) - %s * 0.08) END,
                            updated_at=now() WHERE id=%s""",
                                        [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[10], r[10], r[10], r[9]) for r in rows])
                    time.sleep(INTERVAL)
        except psycopg.OperationalError as e:
            print("Veritabanı yok, 5 sn sonra:", e, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
