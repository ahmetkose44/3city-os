"""Açık dış kaynaklardan canlı katmanlar (OSIRIS projesindeki katman fikirlerinden esinlenildi; kod burada yazıldı).

- OpenSky Network: Malatya üstündeki canlı uçaklar (ADS-B) ve Malatya Havalimanı (LTAT) gelişleri.
  Anahtarsız kullanılabilir (düşük kota); OPENSKY_CLIENT_ID / OPENSKY_CLIENT_SECRET ile OAuth2 istemci kimliği.
  Geliş listesi (flights/arrival) kimlik ister ve OpenSky'da toplu işlendiği için birkaç saat gecikmeli gelir;
  anlık "yaklaşıyor / indi" bilgisi havalimanı çevresindeki alçalan uçaklardan çıkarılır.
- NASA FIRMS: uydudan aktif yangın noktaları (VIIRS, son 1-2 gün). FIRMS_API_KEY (ücretsiz MAP_KEY) gerekir.
- NASA EONET: açık doğal olaylar (yangın, fırtına, sel, volkan...), anahtarsız.
Hepsi önbellekli; kaynağa ulaşılamazsa boş liste ve durum döner. EXT_MOCK_FALLBACK=1 ise TEMSİLİ örnek gösterilir.
"""
import csv
import io
import math
import os
import time
from datetime import datetime, timedelta, timezone

import httpx

from .. import city, demo

TIMEOUT = 12
UA = {"User-Agent": "3CityOS/0.1 (+https://github.com/ahmetkose44/3city-os)"}
MOCK_FALLBACK = os.environ.get("EXT_MOCK_FALLBACK", "1") == "1"

# Sorgu alanları şehir paketinden ([areas])
_sky = city.area("air_traffic", 0.5)
SKY_BBOX = {"lamin": _sky[1], "lamax": _sky[3], "lomin": _sky[0], "lomax": _sky[2]}
FIRE_BBOX = city.area("fires", 0.8)           # batı, güney, doğu, kuzey
EONET_BBOX = (25.6, 42.2, 44.9, 35.8)         # Türkiye: min boylam, max enlem, max boylam, min enlem
LTAT = {"icao": "LTAT", "iata": "MLX", "lon": 38.0913, "lat": 38.4354}
AIRPORT_AT = "Malatya'ya"
# Dış kaynağa ulaşılamazsa gösterilen TEMSİLİ örnekler
MOCK_AIRCRAFT = [("THY2NE", "Turkey", 38.6, 38.9, 190, 9800), ("AJA7KM", "Turkey", 38.15, 38.5, 255, 1500),
                 ("PGT1MZ", "Turkey", 37.9, 38.2, 60, 11000), ("SXS4TM", "Turkey", 38.9, 38.75, 300, 10400)]
MOCK_FIRES = [{"id": "mf1", "lon": 38.62, "lat": 38.21, "frp_mw": 6.4, "confidence": "n", "acq": "TEMSİLİ", "satellite": "N", "daynight": "D"},
              {"id": "mf2", "lon": 37.95, "lat": 38.55, "frp_mw": 2.1, "confidence": "l", "acq": "TEMSİLİ", "satellite": "N", "daynight": "N"}]
MOCK_EVENTS = [{"id": "EONET_mock", "title": "Orman yangını, Adıyaman (TEMSİLİ)", "category": "Wildfires", "date": None,
                "lon": 38.27, "lat": 37.76, "link": None}]
demo.apply("integrations.external", globals())

_cache: dict[str, tuple[float, object]] = {}


def cached(key: str, ttl: float, fn):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (now, val)
    return val


def km(lon1, lat1, lon2, lat2) -> float:
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


# ---------- OpenSky ----------
OPENSKY = os.environ.get("OPENSKY_URL", "https://opensky-network.org/api")
OPENSKY_TOKEN_URL = os.environ.get(
    "OPENSKY_TOKEN_URL", "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token")


def _opensky_headers() -> dict:
    cid, sec = os.environ.get("OPENSKY_CLIENT_ID"), os.environ.get("OPENSKY_CLIENT_SECRET")
    if not cid or not sec:
        return dict(UA)

    def token():
        r = httpx.post(OPENSKY_TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": sec},
                       timeout=TIMEOUT, follow_redirects=True)
        r.raise_for_status()
        return r.json()["access_token"]
    return {**UA, "Authorization": f"Bearer {cached('opensky-token', 1500, token)}"}  # jeton 30 dk geçerli


def parse_states(js: dict) -> list[dict]:
    """OpenSky state vector dizisi: [icao24, callsign, origin_country, time_position, last_contact, lon, lat,
    baro_altitude, on_ground, velocity, true_track, vertical_rate, sensors, geo_altitude, squawk, spi, position_source]"""
    out = []
    for s in js.get("states") or []:
        if s[5] is None or s[6] is None:
            continue
        alt = s[13] if s[13] is not None else s[7]
        out.append({"id": s[0], "callsign": (s[1] or "").strip() or s[0], "country": s[2], "lon": s[5], "lat": s[6],
                    "alt_m": round(alt) if alt is not None else None, "on_ground": bool(s[8]),
                    "speed_kmh": round((s[9] or 0) * 3.6), "heading": round(s[10] or 0), "vrate_ms": s[11],
                    "squawk": s[14]})
    return out


def approach_status(a: dict) -> str | None:
    """Malatya Havalimanı'na yaklaşan ya da yeni inen uçak (25 km içinde, alçak ve alçalan veya yerde)."""
    d = km(a["lon"], a["lat"], LTAT["lon"], LTAT["lat"])
    if d > 25:
        return None
    if a["on_ground"]:
        return "Havalimanında (yerde)"
    if (a["alt_m"] or 9999) < 3000 and (a["vrate_ms"] or 0) < -1:
        return f"{AIRPORT_AT} iniş yaklaşmasında · {d:.0f} km"
    return None


def _mock_aircraft() -> list[dict]:
    t = time.time()
    base = MOCK_AIRCRAFT
    out = []
    for i, (cs, c, lon, lat, hd, alt) in enumerate(base):
        k = (t / 60 + i * 3) % 20 / 20
        r = hd * math.pi / 180
        out.append({"id": f"mock{i}", "callsign": cs, "country": c, "lon": lon + math.sin(r) * k * 0.4,
                    "lat": lat + math.cos(r) * k * 0.3, "alt_m": alt, "on_ground": False, "speed_kmh": 780 if alt > 5000 else 290,
                    "heading": hd, "vrate_ms": -5 if alt < 3000 else 0, "squawk": None})
    return out


def aircraft() -> dict:
    def load():
        try:
            r = httpx.get(f"{OPENSKY}/states/all", params=SKY_BBOX, headers=_opensky_headers(), timeout=TIMEOUT, follow_redirects=True)
            r.raise_for_status()
            return {"items": parse_states(r.json()), "status": "ok", "mock": False}
        except Exception as e:
            if MOCK_FALLBACK:
                return {"items": _mock_aircraft(), "status": f"OpenSky'a ulaşılamadı ({type(e).__name__}), TEMSİLİ", "mock": True}
            return {"items": [], "status": f"OpenSky'a ulaşılamadı: {type(e).__name__}", "mock": False}
    d = cached("aircraft", 10, load)
    for a in d["items"]:
        a["approach"] = approach_status(a)
    return {**d, "source": "OpenSky Network (ADS-B). Ücretsiz erişim araştırma ve kâr amacı gütmeyen kullanım içindir; belediye kurulumunda OpenSky ile sözleşme ya da ticari ADS-B sağlayıcısı gerekir"}


def airport_arrivals() -> dict:
    """LTAT'a son 2 günde inen uçuşlar (OpenSky flights/arrival; kimlik ister, toplu işlendiği için gecikmeli)."""
    def load():
        if not os.environ.get("OPENSKY_CLIENT_ID"):
            return {"items": [], "status": "OpenSky kimliği tanımlı değil (OPENSKY_CLIENT_ID/SECRET)"}
        end = int(time.time())
        try:
            r = httpx.get(f"{OPENSKY}/flights/arrival", params={"airport": LTAT["icao"], "begin": end - 2 * 86400, "end": end},
                          headers=_opensky_headers(), timeout=TIMEOUT, follow_redirects=True)
            if r.status_code == 404:
                return {"items": [], "status": "ok"}
            r.raise_for_status()
            items = [{"callsign": (f.get("callsign") or "").strip(), "from_icao": f.get("estDepartureAirport"),
                      "arrived_at": datetime.fromtimestamp(f["lastSeen"], timezone.utc).isoformat()} for f in r.json()]
            items.sort(key=lambda x: x["arrived_at"], reverse=True)
            return {"items": items, "status": "ok"}
        except Exception as e:
            return {"items": [], "status": f"OpenSky'a ulaşılamadı: {type(e).__name__}"}
    return cached("ltat-arrivals", 900, load)


# ---------- NASA FIRMS ----------
FIRMS = os.environ.get("FIRMS_URL", "https://firms.modaps.eosdis.nasa.gov/api/area/csv")


def parse_firms(text: str) -> list[dict]:
    out = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text))):
        try:
            out.append({"id": f"f{i}-{r['acq_date']}-{r['acq_time']}", "lon": float(r["longitude"]), "lat": float(r["latitude"]),
                        "frp_mw": float(r.get("frp") or 0), "confidence": r.get("confidence"),
                        "acq": f"{r['acq_date']} {r['acq_time'][:2]}:{r['acq_time'][2:]} UTC", "satellite": r.get("satellite"),
                        "daynight": r.get("daynight")})
        except (KeyError, ValueError):
            continue
    return out


def fires(days: int = 2) -> dict:
    key = os.environ.get("FIRMS_API_KEY")

    def load():
        if key:
            try:
                bbox = ",".join(str(v) for v in FIRE_BBOX)
                r = httpx.get(f"{FIRMS}/{key}/VIIRS_SNPP_NRT/{bbox}/{days}", headers=UA, timeout=TIMEOUT, follow_redirects=True)
                r.raise_for_status()
                return {"items": parse_firms(r.text), "status": "ok", "mock": False}
            except Exception as e:
                status = f"NASA FIRMS'e ulaşılamadı: {type(e).__name__}"
        else:
            status = "FIRMS_API_KEY tanımlı değil (ücretsiz anahtar: firms.modaps.eosdis.nasa.gov/api/map_key)"
        if MOCK_FALLBACK:
            return {"items": MOCK_FIRES, "status": status + ", TEMSİLİ", "mock": True}
        return {"items": [], "status": status, "mock": False}
    return {**cached("fires", 600, load), "source": "NASA FIRMS VIIRS (375 m), yakın gerçek zamanlı; tarla yakma da görünür"}


# ---------- NASA EONET ----------
EONET = os.environ.get("EONET_URL", "https://eonet.gsfc.nasa.gov/api/v3/events")


def parse_eonet(js: dict) -> list[dict]:
    out = []
    for e in js.get("events") or []:
        geo = (e.get("geometry") or [])[-1:]  # en son konum
        if not geo or geo[0].get("type") != "Point":
            continue
        lon, lat = geo[0]["coordinates"][:2]
        out.append({"id": e["id"], "title": e.get("title"), "category": ", ".join(c.get("title", "") for c in e.get("categories") or []),
                    "date": geo[0].get("date"), "lon": lon, "lat": lat, "link": e.get("link")})
    return out


def eonet() -> dict:
    def load():
        try:
            r = httpx.get(EONET, params={"status": "open", "days": 30, "bbox": ",".join(str(v) for v in EONET_BBOX)},
                          headers=UA, timeout=TIMEOUT, follow_redirects=True)
            r.raise_for_status()
            return {"items": parse_eonet(r.json()), "status": "ok", "mock": False}
        except Exception as e:
            if MOCK_FALLBACK:
                return {"items": MOCK_EVENTS,
                        "status": f"EONET'e ulaşılamadı ({type(e).__name__}), TEMSİLİ", "mock": True}
            return {"items": [], "status": f"EONET'e ulaşılamadı: {type(e).__name__}", "mock": False}
    return {**cached("eonet", 1800, load), "source": "NASA EONET v3 (açık doğal olaylar, son 30 gün, Türkiye)"}


# ---------- USGS ----------
USGS = os.environ.get("USGS_URL", "https://earthquake.usgs.gov/fdsnws/event/1/query")
_q = city.area("quakes_usgs", 1.3)
USGS_BBOX = {"minlatitude": _q[1], "maxlatitude": _q[3], "minlongitude": _q[0], "maxlongitude": _q[2]}
DEDUPE_S, DEDUPE_KM = 90, 30   # AFAD ile aynı deprem: 90 sn ve 30 km içinde


def parse_usgs(js: dict) -> list[dict]:
    out = []
    for f in js.get("features") or []:
        p, g = f["properties"], f["geometry"]["coordinates"]
        out.append({"id": f"usgs-{f['id']}", "ts": datetime.fromtimestamp(p["time"] / 1000, timezone.utc),
                    "magnitude": float(p["mag"]), "depth_km": float(g[2] or 0), "location": p.get("place"), "lon": g[0], "lat": g[1]})
    return out


def usgs_fetch(days: int = 7) -> list[dict]:
    start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    r = httpx.get(USGS, params={"format": "geojson", "minmagnitude": 2.5, "starttime": start, **USGS_BBOX}, headers=UA, timeout=TIMEOUT, follow_redirects=True)
    r.raise_for_status()
    return parse_usgs(r.json())


INSERT_DEDUPED = """
INSERT INTO earthquake_event (id, ts, magnitude, depth_km, location, source, geom)
SELECT %(id)s, %(ts)s, %(magnitude)s, %(depth_km)s, %(location)s, %(source)s, ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)
WHERE NOT EXISTS (SELECT 1 FROM earthquake_event e WHERE e.source <> 'mock' AND e.source <> %(source)s
                  AND abs(extract(epoch FROM e.ts - %(ts)s)) < %(ds)s
                  AND ST_DWithin(e.geom::geography, ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)::geography, %(dm)s))
ON CONFLICT (id) DO NOTHING"""


def insert_quakes(cur, events: list[dict], source: str) -> int:
    """Aynı depremi iki kaynaktan iki kez yazmaz (uyarı servisi de iki kez uyarmaz). İlk gelen kayıt kalır."""
    n = 0
    for ev in events:
        cur.execute(INSERT_DEDUPED, {**ev, "source": source, "ds": DEDUPE_S, "dm": DEDUPE_KM * 1000})
        n += cur.rowcount
    return n


def usgs_sync(conn) -> int | None:
    try:
        events = usgs_fetch()
    except Exception as e:
        print("USGS akışına ulaşılamadı:", type(e).__name__, e)
        return None
    with conn.cursor() as cur:
        if events:
            cur.execute("DELETE FROM earthquake_event WHERE source='mock'")
        n = insert_quakes(cur, events, "usgs")
    conn.commit()
    print(f"USGS: {len(events)} olay, {n} yeni (AFAD ile tekrarlar atlandı)")
    return n
