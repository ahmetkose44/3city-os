"""TEMSİLİ (MOCK) VERİ AKIŞI.

Gerçek sensörler bağlanana kadar hava, trafik ve su ölçümlerini üretir. Tüm satırlar source='mock'
ile yazılır ve arayüzde "temsili" olarak işaretlenir. Onaylanan işlemler (uyarlanabilir sinyal,
basınç hedefi) control_setting tablosundan okunur ve ölçümlere yansır: kapalı döngü gösterimi.

Ayrıca AFAD_ENABLED=1 ise AFAD'ın açık deprem servisinden Malatya çevresindeki gerçek depremleri çeker.
Çalıştırma: python -m app.feeds.mock_feed
"""
import math
import os
import random
import time
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row

from .. import city, config, demo
from ..integrations import afad, external
from ..grid import feed as grid_feed
from ..sensors import feed as sensor_feed
from ..traffic import feed as traffic_feed
from ..traffic import graph as traffic_graph
from . import mock_complaints

TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
# Günlük su talebi deseni (saat başına çarpan)
DEMAND = [.42, .36, .33, .32, .35, .48, .8, 1.18, 1.32, 1.22, 1.12, 1.08, 1.1, 1.05, 1.0, 1.02, 1.1, 1.22,
          1.3, 1.32, 1.25, 1.08, .85, .6]
D_MIN, D_MEAN = min(DEMAND), sum(DEMAND) / len(DEMAND)
# Trafik deseni
TRAFFIC = [.15, .1, .08, .08, .12, .3, .65, 1.0, .95, .75, .7, .72, .78, .75, .74, .8, .92, 1.0, .98, .8,
           .6, .45, .33, .22]

MOCK_QUAKES = [("Pütürge (Malatya)", 38.87, 38.20), ("Doğanşehir (Malatya)", 37.88, 38.09),
               ("Kale (Malatya)", 38.75, 38.40), ("Yeşilyurt (Malatya)", 38.22, 38.28)]
demo.apply("feeds.mock_feed", globals())


def noise(seed: float, t: float) -> float:
    return math.sin(seed * 12.9898 + t * 0.0007) * 0.5 + math.sin(seed * 3.1 + t * 0.00031) * 0.5


def cdist(h: float, c: float) -> float:
    d = abs(h - c) % 24
    return min(d, 24 - d)


def frac_hour(ts: datetime) -> float:
    lt = ts.astimezone(TR)
    return lt.hour + lt.minute / 60


def interp(pattern, h):
    i = int(h) % 24
    f = h - int(h)
    return pattern[i] * (1 - f) + pattern[(i + 1) % 24] * f


def generate(assets, settings, ts: datetime):
    """Bir zaman damgası için tüm mock ölçümleri döndürür: (entity, attr, ts, value, quality, tenant)."""
    h = frac_hour(ts)
    t = ts.timestamp()
    adaptive = settings.get("signal_plan:adaptive", {}).get("on", False)
    rows = []
    q = 0.97  # mock veri kalite skoru (gerçekte stream-processor hesaplar)
    for a in assets:
        p = a["props"]
        seed = sum(ord(c) for c in a["id"]) / 100.0
        if a["type"] == "AirQualityObserved":
            # Akşam ısınma (21:00) ve sabah trafik (08:00) tepeleri
            heating = 1.0 + 0.55 * math.exp(-cdist(h, 21) ** 2 / 8) + 0.35 * math.exp(-cdist(h, 8) ** 2 / 4)
            pm10 = max(5, p["pm10_base"] * heating * (1 + 0.12 * noise(seed, t)))
            rows += [(a["id"], "pm10", pm10), (a["id"], "pm25", pm10 * 0.62), (a["id"], "no2", 18 + 30 * interp(TRAFFIC, h)
                     * (1 + 0.1 * noise(seed + 1, t))), (a["id"], "o3", max(5, 35 + 25 * math.sin((h - 9) / 24 * 6.28)))]
        elif a["type"] == "TrafficFlowObserved":
            f = interp(TRAFFIC, h)
            vol = p["volume_base"] * f * (1 + 0.06 * noise(seed, t))
            delay = p["delay_base"] * (0.35 + 0.9 * f ** 2) * (1 + 0.08 * noise(seed + 2, t))
            if adaptive:
                delay *= 1 - 0.18
            rows += [(a["id"], "volume", vol), (a["id"], "delay", delay)]
        elif a["type"] == "WaterNetwork":
            setpoint = settings.get(f"pressure_setpoint:{p['code']}", {}).get("reduction_bar", 0.0)
            p0 = p["pressure_avg_bar"]
            leak = p["leak_m3_h"] * ((p0 - setpoint) / p0) ** 1.15
            # Giriş = kaçak + yasal gece tüketimi + gündüz tüketimi. Günlük ortalama ≈ inflow_avg,
            # gece minimumu ≈ kaçak + yasal gece tüketimi (MNF analizinin varsaydığı gibi).
            legit = p["connections"] * 1.7 / 1000.0
            d = interp(DEMAND, h)
            day = (p["inflow_avg_m3_h"] - p["leak_m3_h"] - legit) * (d - D_MIN) / (D_MEAN - D_MIN)
            flow = leak + legit + max(0.0, day)
            pres = p0 - setpoint - (d - 1) * 0.6 + 0.05 * noise(seed, t)
            rows += [(a["id"], "flow", flow * (1 + 0.03 * noise(seed + 3, t))), (a["id"], "pressure", pres)]
        elif a["type"] == "Tank":
            lvl = 62 + 18 * math.sin(h / 24 * 6.28 + seed) + 4 * noise(seed, t)
            rows.append((a["id"], "level_pct", min(98, max(20, lvl))))
        else:
            continue
    return [(e, attr, ts, float(v), q, config.METRO) for e, attr, v in rows]


def load_state(cur):
    cur.execute("SELECT id, type, props FROM asset WHERE type IN "
                "('AirQualityObserved','TrafficFlowObserved','WaterNetwork','Tank')")
    assets = [{"id": r[0], "type": r[1], "props": r[2]} for r in cur.fetchall()]
    cur.execute("SELECT key, value FROM control_setting")
    settings = dict(cur.fetchall())
    return assets, settings


def write(cur, rows):
    with cur.copy("COPY observation (entity_id, attr, ts, value, quality, source, tenant_id) FROM STDIN") as cp:
        for e, attr, ts, v, q, tenant in rows:
            cp.write_row((e, attr, ts, v, q, "mock", tenant))


def backfill(conn, hours=48, step_min=15):
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM observation WHERE source='mock' AND ts > now() - interval '2 hours'")
        if cur.fetchone()[0]:
            return
        assets, settings = load_state(cur)
        now = datetime.now(timezone.utc)
        start = now - timedelta(hours=hours)
        rows = []
        ts = start
        while ts < now:
            rows += generate(assets, settings, ts)
            ts += timedelta(minutes=step_min)
        write(cur, rows)
    conn.commit()
    print(f"Geçmiş {hours} saat mock veri yazıldı ({len(rows)} satır).")


def seed_mock_quakes(conn):
    """AFAD kapalıysa veya ulaşılamıyorsa gösterim için birkaç TEMSİLİ küçük deprem."""
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM earthquake_event")
        if cur.fetchone()[0]:
            return
        rnd = random.Random(44)
        now = datetime.now(timezone.utc)
        for i, (loc, x, y) in enumerate(MOCK_QUAKES):
            cur.execute("INSERT INTO earthquake_event VALUES (%s,%s,%s,%s,%s,'mock', ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                        (f"mock-{i}", now - timedelta(minutes=40 + 200 * i), round(1.8 + rnd.random() * 1.5, 1),
                         round(5 + rnd.random() * 6, 1), loc, x, y))
    conn.commit()


def traffic_tick(conn, backfill: bool = False):
    """TEMSİLİ kavşak kamera sayımları (gerçek kamera analitiği bağlanınca MOCK_TRAFFIC_CAMERAS=0)."""
    if os.environ.get("MOCK_TRAFFIC_CAMERAS", "1") != "1":
        return
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            g, _ = traffic_graph.load(cur)
            cur.execute("SELECT value FROM control_setting WHERE key LIKE 'traffic_plan:%%' "
                        "AND (value->>'expires_at')::timestamptz > now()")
            plans = [r["value"] for r in cur.fetchall()]
            if backfill:
                cur.execute("SELECT count(*) AS n FROM traffic_camera_obs WHERE ts > now() - interval '30 minutes'")
                if cur.fetchone()["n"]:
                    return
        traffic_feed.step(conn, g, plans, backfill_hours=2 if backfill else 0)
    except Exception as e:  # trafik akışı hatası diğer akışları durdurmasın
        conn.rollback()
        print("Trafik kamera akışı hatası:", e, flush=True)


def grid_tick(conn, backfill: bool = False):
    for on, mod, name in ((config.MOCK_GRID, grid_feed, "Grid devriye"), (config.MOCK_SENSORS, sensor_feed, "Mikro sensör")):
        if not on:
            continue
        try:
            mod.step(conn, backfill_first=backfill)
        except Exception as e:  # bir akışın hatası diğerlerini durdurmasın
            conn.rollback()
            print(f"{name} akışı hatası:", e, flush=True)


def main():
    print("Mock veri akışı başladı. Aralık:", config.MOCK_INTERVAL_S, "sn")
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL) as conn:
                backfill(conn)
                traffic_tick(conn, backfill=True)
                if config.MOCK_COMPLAINTS:
                    mock_complaints.step(conn, backfill=True)
                grid_tick(conn, backfill=True)
                last_afad = 0.0
                while True:
                    with conn.cursor() as cur:
                        assets, settings = load_state(cur)
                        write(cur, generate(assets, settings, datetime.now(timezone.utc)))
                    conn.commit()
                    traffic_tick(conn)
                    if config.MOCK_COMPLAINTS:
                        mock_complaints.step(conn)
                    grid_tick(conn)
                    if (config.AFAD_ENABLED or config.USGS_ENABLED) and time.time() - last_afad > 300:
                        last_afad = time.time()
                        n = afad.sync(conn) if config.AFAD_ENABLED else None
                        u = external.usgs_sync(conn) if config.USGS_ENABLED else None
                        if n is None and u is None and city.DEMO:
                            seed_mock_quakes(conn)
                    elif not (config.AFAD_ENABLED or config.USGS_ENABLED) and city.DEMO:
                        seed_mock_quakes(conn)
                    time.sleep(config.MOCK_INTERVAL_S)
        except psycopg.OperationalError as e:
            print("Veritabanına bağlanılamadı, 5 sn sonra tekrar:", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
