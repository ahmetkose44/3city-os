"""TEMSİLİ mikro sensör ve akıllı direk akışı. Gerçek cihazlar NGSI-LD / MQTT ile bağlanınca MOCK_SENSORS=0."""
import hashlib
import random
from datetime import datetime, timedelta, timezone

from psycopg.rows import dict_row

from .. import city
from ..routers.complaints import ComplaintIn, create

TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
READ_EVERY = timedelta(minutes=5)
HEAT = [0.6, 0.55, 0.5, 0.5, 0.55, 0.65, 0.8, 0.9, 0.75, 0.5, 0.4, 0.35, 0.35, 0.35, 0.38, 0.45, 0.6, 0.85, 1.0, 1.0, 0.95, 0.85, 0.75, 0.65]
TRAFFIC = [0.1, 0.05, 0.05, 0.05, 0.1, 0.25, 0.6, 0.95, 0.9, 0.6, 0.55, 0.6, 0.65, 0.6, 0.6, 0.65, 0.8, 1.0, 0.9, 0.6, 0.45, 0.35, 0.25, 0.15]
HOT_RATIO = 1.6       # çevresinin 1,6 katı
HOT_MIN = 55.0        # µg/m³ PM2.5 (sağlıksız sınırı)
AUTO_DISPATCH = 150.0  # bunun üstü denetim kendiliğinden gider
NEIGHBOR_M = 2500


def _h(s: str) -> float:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def reading(s: dict, ts: datetime) -> tuple[float, float, float]:
    t = ts.astimezone(TR)
    h = t.hour + t.minute / 60
    heat = HEAT[t.hour] + (HEAT[(t.hour + 1) % 24] - HEAT[t.hour]) * (h - t.hour)
    episode = 2.6 if _h(f"{s['id']}{t:%Y%m%d}{t.hour // 2}") < 0.05 else 1.0   # açık alanda yakma, inşaat tozu
    wobble = 1 + 0.12 * (_h(f"{s['id']}{ts:%Y%m%d%H%M}") - 0.5)
    pm25 = max(4.0, (12 + 48 * heat) * s["source_bias"] * episode * wobble)
    return round(pm25, 1), round(pm25 * (1.6 + 0.3 * _h(s["id"] + "c")), 1), round(15 + 35 * TRAFFIC[t.hour] * wobble, 1)


def likely_source(ts: datetime, no2: float) -> str:
    h = ts.astimezone(TR).hour
    if no2 > 45:
        return "Yoğun trafik (NO₂ de yüksek)"
    if h >= 17 or h < 8:
        return "Kömür / katı yakıtla ısınma"
    return "Açık alanda atık yakma ya da inşaat tozu"


def _write(cur, sensors, ts):
    rows = [(ts, s["id"], *reading(s, ts)) for s in sensors]
    cur.executemany("INSERT INTO air_reading (ts, sensor_id, pm25, pm10, no2) VALUES (%s,%s,%s,%s,%s)", rows)
    return {r[1]: r for r in rows}


def detect(cur, latest: dict, now: datetime):
    """Sensör, 2,5 km içindeki sensörlerin medyanının 1,6 katını ve 55 µg/m³'ü aşarsa sıcak nokta açılır."""
    nb = cur.execute(f"""SELECT a.id, array_agg(b.id) AS n FROM air_sensor a JOIN air_sensor b
                         ON a.id <> b.id AND ST_DWithin(a.geom::geography, b.geom::geography, {NEIGHBOR_M}) GROUP BY a.id""").fetchall()
    opened = {r["sensor_id"]: r for r in cur.execute("SELECT id, sensor_id, background FROM air_hotspot WHERE status <> 'closed'").fetchall()}
    for r in nb:
        vals = sorted(latest[i][2] for i in r["n"] if i in latest)
        if not vals or r["id"] not in latest:
            continue
        bg = vals[len(vals) // 2]
        pm25, no2 = latest[r["id"]][2], latest[r["id"]][4]
        h = opened.get(r["id"])
        if h and pm25 < bg * 1.2:
            cur.execute("UPDATE air_hotspot SET status='closed', closed_at=%s WHERE id=%s", (now, h["id"]))
        elif not h and pm25 > HOT_MIN and pm25 > HOT_RATIO * bg:
            hid = cur.execute("""INSERT INTO air_hotspot (sensor_id, detected_at, pm25, background, likely_source)
                                 VALUES (%s,%s,%s,%s,%s) RETURNING id""", (r["id"], now, pm25, bg, likely_source(now, no2))).fetchone()["id"]
            if pm25 > AUTO_DISPATCH:
                dispatch(cur, hid, "sensor.otomatik")


def dispatch(cur, hid: int, actor: str) -> str:
    h = cur.execute("""SELECT h.*, ST_X(s.geom) AS x, ST_Y(s.geom) AS y FROM air_hotspot h JOIN air_sensor s ON s.id = h.sensor_id
                       WHERE h.id=%s""", (hid,)).fetchone()
    body = ComplaintIn(channel="sensor", category="hava_kirliligi", priority=3 if h["pm25"] > AUTO_DISPATCH else 2,
                       description=f"{h['sensor_id']} sensörü PM2.5 {h['pm25']:.0f} µg/m³ ölçtü (çevresi {h['background']:.0f}). "
                                   f"Olası kaynak: {h['likely_source']}. Yerinde denetim.", lon=h["x"], lat=h["y"])
    r = create(cur, body, actor, is_mock=True, auto_assign=True)
    cur.execute("UPDATE air_hotspot SET status='dispatched', complaint_id=%s WHERE id=%s", (r["id"], hid))
    return r["id"]


POLE_EVENTS = [("sos", 0.25, "Acil çağrı butonuna basıldı; kamera görüntüsü ve iki yönlü ses operatöre açıldı"),
               ("fault", 0.2, "LED sürücü arızası: armatür yanmıyor"),
               ("noise", 0.35, "Gece gürültü eşiği aşıldı (72 dB)"),
               ("crowd", 0.2, "Kamera analitiği: durakta yoğun kalabalık")]


def step(conn, backfill_first: bool = False, interval_s: int = 30):
    cur = conn.cursor(row_factory=dict_row)
    now = datetime.now(timezone.utc)
    sensors = cur.execute("SELECT id, source_bias FROM air_sensor").fetchall()
    if not sensors:
        return
    last = cur.execute("SELECT max(ts) AS t FROM air_reading").fetchone()["t"]
    if backfill_first:
        if last is None or now - last > timedelta(hours=2):
            t = now - timedelta(hours=24)
            while t < now:
                _write(cur, sensors, t)
                t += timedelta(minutes=10)
            rnd = random.Random(5)
            for i in range(8):  # geçmiş direk olayları; sonuncusu açık acil çağrı
                kind, _, text = POLE_EVENTS[i % len(POLE_EVENTS)] if i < 7 else POLE_EVENTS[0]
                pole = cur.execute("SELECT id FROM smart_pole ORDER BY md5(id || %s) LIMIT 1", (str(i),)).fetchone()
                ts = now - timedelta(minutes=12) if i == 7 else now - timedelta(hours=rnd.uniform(1, 23))
                cur.execute("""INSERT INTO pole_event (pole_id, ts, kind, detail, status, handled_by, handled_at)
                               VALUES (%s,%s,%s,%s,%s,%s,%s)""", (pole["id"], ts, kind, text, "open" if i == 7 else "handled",
                                                                 None if i == 7 else "operatör", None if i == 7 else ts + timedelta(minutes=9)))
            conn.commit()
            print("Geçmiş 24 saat TEMSİLİ mikro sensör ölçümü üretildi.", flush=True)
        return
    if last is None or now - last >= READ_EVERY:
        latest = _write(cur, sensors, now)
        detect(cur, latest, now)
    rnd = random.Random()
    if rnd.random() < interval_s / 2400:   # ≈ 40 dakikada bir direk olayı
        kind, _, text = rnd.choices(POLE_EVENTS, weights=[e[1] for e in POLE_EVENTS])[0]
        pole = cur.execute(f"""SELECT id FROM smart_pole WHERE {'has_sos' if kind == 'sos' else 'has_noise' if kind == 'noise'
                               else 'has_camera' if kind == 'crowd' else 'true'} ORDER BY random() LIMIT 1""").fetchone()
        if pole:
            cur.execute("INSERT INTO pole_event (pole_id, kind, detail) VALUES (%s,%s,%s)", (pole["id"], kind, text))
            if kind == "fault":
                cur.execute("UPDATE smart_pole SET status='fault' WHERE id=%s", (pole["id"],))
    # kendiliğinden kapananlar: gürültü ve kalabalık 20 dk sonra, arıza 3 saatte onarılır
    cur.execute("""UPDATE pole_event SET status='handled', handled_by='otomatik', handled_at=now()
                   WHERE status='open' AND is_mock AND ((kind IN ('noise','crowd') AND ts < now() - interval '20 minutes')
                     OR (kind = 'fault' AND ts < now() - interval '3 hours'))""")
    cur.execute("""UPDATE smart_pole SET status='ok' WHERE status='fault' AND NOT EXISTS
                   (SELECT 1 FROM pole_event e WHERE e.pole_id = smart_pole.id AND e.kind='fault' AND e.status='open')""")
    conn.commit()
