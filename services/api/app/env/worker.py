"""Çevre işçisi: `python -m app.env.worker`.

- Hava tahmini her saat (Open-Meteo, anahtarsız).
- CDSE hesabı varsa: NO₂ her gün (ilk çalışmada son 30 gün), SO₂ haftada bir, Landsat ısı adası son yaz için bir kez
  ve yaz aylarında ayda bir.
"""
from __future__ import annotations

import logging
import time
from datetime import date

import psycopg
from psycopg.rows import dict_row

from .. import city, config
from ..integrations import nws
from ..redact import install_log_redaction, redact
from . import air, cdse, heat, weather

log = logging.getLogger("env")


def weather_job(conn) -> int:
    rows = weather.fetch(config.WEATHER_POINTS)
    with conn.cursor() as cur:
        cur.executemany("""INSERT INTO weather_forecast (point_id, ts, temp_c, precip_mm, snow_cm, gust_kmh, wind_kmh, code, fetched_at)
                           VALUES (%(point_id)s, %(ts)s, %(temp_c)s, %(precip_mm)s, %(snow_cm)s, %(gust_kmh)s, %(wind_kmh)s, %(code)s, now())
                           ON CONFLICT (point_id, ts) DO UPDATE SET temp_c=EXCLUDED.temp_c, precip_mm=EXCLUDED.precip_mm,
                           snow_cm=EXCLUDED.snow_cm, gust_kmh=EXCLUDED.gust_kmh, wind_kmh=EXCLUDED.wind_kmh,
                           code=EXCLUDED.code, fetched_at=now()""", rows)
    conn.execute("DELETE FROM weather_forecast WHERE ts < now() - interval '7 days'")
    return len(rows)


def due(conn, sql: str, every_days: int) -> bool:
    last = conn.execute(sql).fetchone()["d"]
    return last is None or (date.today() - last).days >= every_days


def cdse_jobs(conn) -> dict:
    out = {"zones": air.ensure_zones(conn)}
    have = conn.execute("SELECT max(day) AS d FROM air_s5p WHERE gas='NO2' AND samples > 0").fetchone()["d"]
    if due(conn, "SELECT max(day) AS d FROM air_s5p WHERE gas='NO2'", 1):
        out["no2"] = air.run(conn, "NO2", 30 if have is None else 3)
    if due(conn, "SELECT max(day) AS d FROM air_s5p WHERE gas='SO2'", 7):
        out["so2"] = air.run(conn, "SO2", 7)
    y = heat.latest_summer()
    if heat.missing(conn, y):                    # yarım kalan dönem kaldığı yerden sürer
        out["heat"] = heat.run(conn, y)
    elif 6 <= date.today().month <= 8 and due(conn, f"SELECT max(fetched_at)::date AS d FROM heat_lst WHERE period='{date.today().year}-yaz'", 30):
        out["heat"] = heat.run(conn, date.today().year, force=True)
    return out


def nws_job(conn) -> int:
    rows = nws.fetch(city.BBOX)
    with conn.cursor() as cur:
        cur.executemany("""INSERT INTO weather_alert_ext (id, source, event, severity, urgency, level, headline, area, sender,
                                                          instruction, url, onset, expires, updated_at)
                           VALUES (%(id)s,'nws',%(event)s,%(severity)s,%(urgency)s,%(level)s,%(headline)s,%(area)s,%(sender)s,
                                   %(instruction)s,%(url)s,%(onset)s,%(expires)s, now())
                           ON CONFLICT (id) DO UPDATE SET severity=EXCLUDED.severity, level=EXCLUDED.level,
                           headline=EXCLUDED.headline, expires=EXCLUDED.expires, updated_at=now()""", rows)
        cur.execute("DELETE FROM weather_alert_ext WHERE source='nws' AND (expires < now() - interval '1 day' "
                    "OR updated_at < now() - interval '1 hour')")
    return len(rows)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s env %(message)s")
    install_log_redaction()
    log.info("hava tahmini %s; CDSE (Sentinel-5P, Landsat) %s", "açık" if config.OPENMETEO_ENABLED else "kapalı",
             "açık" if cdse.enabled() else "kapalı: CDSE_CLIENT_ID / CDSE_CLIENT_SECRET yok")
    last_cdse = last_nws = 0.0
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                if config.OPENMETEO_ENABLED:
                    try:
                        log.info("hava tahmini: %s satır", weather_job(conn))
                    except Exception as e:  # noqa: BLE001
                        log.warning("hava tahmini alınamadı: %s", redact(e))
                if city.has("weather_alerts", "nws") and time.time() - last_nws > 300:
                    last_nws = time.time()
                    try:
                        log.info("NWS uyarıları: %s", nws_job(conn))
                    except Exception as e:  # noqa: BLE001
                        log.warning("NWS uyarıları alınamadı: %s", redact(e))
                if cdse.enabled() and time.time() - last_cdse > 6 * 3600:
                    last_cdse = time.time()
                    try:
                        log.info("CDSE: %s · bu ay %.1f PU", cdse_jobs(conn), cdse.pu_used(conn))
                    except cdse.QuotaExceeded as e:
                        log.warning("%s", e)
                    except cdse.RateLimited as e:
                        last_cdse = time.time() - 5 * 3600     # bir saat sonra kaldığı yerden
                        log.warning("%s; bir saat sonra devam", e)
                    except Exception as e:  # noqa: BLE001
                        log.warning("CDSE turu başarısız: %s", redact(e))
        except Exception as e:  # noqa: BLE001
            log.warning("tur başarısız: %s", redact(e))
        time.sleep(config.WEATHER_INTERVAL_S)


if __name__ == "__main__":
    main()
