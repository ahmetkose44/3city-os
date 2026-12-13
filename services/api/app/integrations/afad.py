"""AFAD Deprem Dairesi açık olay servisi (gerçek veri).

Kaynak: https://deprem.afad.gov.tr/apiv2/event/filter  (anahtar gerektirmez)
Malatya çevresi (yaklaşık 37.5-39.5 D, 37.6-39.2 K) son 7 gün.
NOT: Bu entegrasyon geliştirme ortamında canlı test edilemedi (ağ kısıtı). Yanıt biçimi
AFAD belgelerine göre yazıldı; ilk çalıştırmada kayıtları kontrol edin.
"""
from datetime import datetime, timedelta, timezone

import httpx

from .. import config

BBOX = {"minlat": 37.6, "maxlat": 39.2, "minlon": 37.5, "maxlon": 39.5}


def fetch(days: int = 7) -> list[dict]:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    params = {**BBOX, "start": start.strftime("%Y-%m-%dT%H:%M:%S"), "end": end.strftime("%Y-%m-%dT%H:%M:%S"),
              "format": "json", "orderby": "timedesc"}
    r = httpx.get(config.AFAD_URL, params=params, timeout=15)
    r.raise_for_status()
    out = []
    for e in r.json():
        try:
            ts = datetime.fromisoformat(str(e["date"]).replace("Z", "")).replace(tzinfo=timezone.utc)
            out.append({"id": f"afad-{e['eventID']}", "ts": ts, "magnitude": float(e["magnitude"]),
                        "depth_km": float(e.get("depth") or 0), "location": e.get("location") or e.get("province"),
                        "lon": float(e["longitude"]), "lat": float(e["latitude"])})
        except (KeyError, ValueError, TypeError):
            continue
    return out


def sync(conn) -> int | None:
    """Yeni olayları yazar. AFAD'a ulaşılamazsa None döner (çağıran mock'a düşer)."""
    try:
        events = fetch()
    except Exception as e:  # ağ, zaman aşımı, biçim
        print("AFAD akışına ulaşılamadı:", type(e).__name__, e)
        return None
    with conn.cursor() as cur:
        if events:
            cur.execute("DELETE FROM earthquake_event WHERE source='mock'")
        for ev in events:
            cur.execute("INSERT INTO earthquake_event VALUES (%s,%s,%s,%s,%s,'afad', ST_SetSRID(ST_MakePoint(%s,%s),4326)) "
                        "ON CONFLICT (id) DO NOTHING",
                        (ev["id"], ev["ts"], ev["magnitude"], ev["depth_km"], ev["location"], ev["lon"], ev["lat"]))
    conn.commit()
    print(f"AFAD: {len(events)} olay")
    return len(events)
