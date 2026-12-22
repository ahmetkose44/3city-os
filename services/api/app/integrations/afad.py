"""AFAD Deprem Dairesi açık olay servisi (gerçek veri).

Kaynak: https://deprem.afad.gov.tr/apiv2/event/filter  (anahtar gerektirmez)
Şehir paketindeki alan ([areas].quakes_afad), son 7 gün.
NOT: Bu entegrasyon geliştirme ortamında canlı test edilemedi (ağ kısıtı). Yanıt biçimi
AFAD belgelerine göre yazıldı; ilk çalıştırmada kayıtları kontrol edin.
"""
import logging
from datetime import datetime, timedelta, timezone

import httpx

from .. import city, config
from .external import insert_quakes

log = logging.getLogger("afad")
_a = city.area("quakes_afad", 0.8)
BBOX = {"minlat": _a[1], "maxlat": _a[3], "minlon": _a[0], "maxlon": _a[2]}


def fetch(days: int = 7) -> list[dict]:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    params = {**BBOX, "start": start.strftime("%Y-%m-%dT%H:%M:%S"), "end": end.strftime("%Y-%m-%dT%H:%M:%S"),
              "format": "json", "orderby": "timedesc"}
    # AFAD adresini zaman zaman taşıyor (2026-12: eski adres yeni adrese yönlendiriyor); yönlendirme izlenir,
    # kalıcı taşınma günlüğe yazılır ki AFAD_URL güncellenebilsin.
    r = httpx.get(config.AFAD_URL, params=params, timeout=15, follow_redirects=True,
                  headers={"Accept": "application/json", "User-Agent": "3city-os/1.0"})
    r.raise_for_status()
    if r.history:
        log.warning("AFAD adresi yönlendirildi: %s → %s (AFAD_URL güncellenebilir)", config.AFAD_URL,
                    str(r.url).split("?")[0])
    data = r.json()
    if isinstance(data, dict):          # yeni sürümlerde liste bir nesnenin içinde gelebilir
        data = data.get("result") or data.get("data") or data.get("events") or []
    out = []
    for e in data:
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
        insert_quakes(cur, events, "afad")  # USGS'den önce yazılmış aynı deprem tekrar yazılmaz
    conn.commit()
    print(f"AFAD: {len(events)} olay")
    return len(events)
