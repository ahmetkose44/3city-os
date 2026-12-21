"""TomTom HTTP istemcisi ve aylık kota sayacı.

Uçlar (2026-12 belgeleri): Orbis ailesi `apiVersion=2` ister, anahtar `TomTom-Api-Key` başlığında gider.
- Akış karosu:  Orbis /maps/orbis/traffic/flow/vector/tile/{z}/{x}/{y}  (özellik: relative_speed, road_closure,
                road_category; isteğe bağlı absolute_speed, openlr)
                Eski  /traffic/map/4/tile/flow/relative/{z}/{x}/{y}.pbf  (özellik: traffic_level 0-1)
- Olaylar:      Orbis /maps/orbis/traffic/incidents/details?bbox=...      Eski /traffic/services/5/incidentDetails
- Segment:      /traffic/services/4/flowSegmentData/relative0/10/json?point=enlem,boylam (Orbis karşılığı yok)
- Güzergâh:     Orbis /maps/orbis/routing/calculateRoute/{a}:{b}/json?traffic=live
"""
from __future__ import annotations

import json
from datetime import date

import httpx

from ... import config
from ...redact import redact

INCIDENT_FIELDS = ("{incidents{type,geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,"
                   "events{description,code},startTime,endTime,from,to,length,delay,roadNumbers}}}")


def enabled() -> bool:
    return bool(config.TOMTOM_API_KEY)


def _client() -> httpx.Client:
    h = {"TomTom-Api-Key": config.TOMTOM_API_KEY, "Accept-Language": config.TOMTOM_LANG,
         "User-Agent": "3city-os-traffic/1.0"}
    return httpx.Client(base_url=config.TOMTOM_BASE_URL, headers=h, timeout=20)


_legacy_only: set[str] = set()   # Orbis ucu bu anahtarla çalışmıyorsa o iş için eski uca geçilir
_not_entitled: set[str] = set()  # eski uç da 401/403 verdi: anahtarın bu ürüne yetkisi yok, iş kapatılır


class NotEntitled(Exception):
    """Anahtarın bu TomTom ürününe yetkisi yok (Orbis ve eski uç 401/403)."""


def _orbis(product: str) -> bool:
    return config.TOMTOM_API_FAMILY == "orbis" and product not in _legacy_only


def _call(product: str, orbis_fn, legacy_fn, empty=None):
    """Önce Orbis; istek reddedilirse (400/401/403/404) ya da `empty(yanıt)` doğruysa eski uç denenir.
    Eski uç çalışırsa bu iş için hep eski uç kullanılır. İkisi de 401/403 verirse NotEntitled."""
    if product in _not_entitled:
        raise NotEntitled(product)
    if _orbis(product):
        try:
            r = orbis_fn()
            if empty is None or not empty(r):
                return r
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 401, 403, 404):
                raise
        try:
            r = legacy_fn()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                _not_entitled.add(product)
                raise NotEntitled(product) from None
            raise
        if empty is None or not empty(r):
            _legacy_only.add(product)
        return r
    try:
        return legacy_fn()
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (401, 403):
            _not_entitled.add(product)
            raise NotEntitled(product) from None
        raise


# ---------------- kota ----------------
def take(conn, product: str, n: int = 1) -> bool:
    """Bu ayın bütçesinden n istek düşer; bütçe biterse False (istek atılmaz)."""
    month = date.today().replace(day=1)
    budget = config.TOMTOM_BUDGET.get(product, 0)
    conn.execute("INSERT INTO api_quota (provider, product, month, used, budget) VALUES ('tomtom', %s, %s, 0, %s) "
                 "ON CONFLICT (provider, product, month) DO UPDATE SET budget = EXCLUDED.budget", (product, month, budget))
    r = conn.execute("UPDATE api_quota SET used = used + %s, last_at = now() WHERE provider='tomtom' AND product=%s "
                     "AND month=%s AND used + %s <= budget RETURNING used", (n, product, month, n)).fetchone()
    return r is not None


def note_error(conn, product: str, msg: str):
    conn.execute("UPDATE api_quota SET last_error = %s, last_error_at = now() WHERE provider='tomtom' AND product=%s "
                 "AND month = date_trunc('month', now())::date", (redact(msg)[:300], product))


def note_ok(conn, product: str):
    """Başarılı çağrıdan sonra eski hatayı siler (ör. Orbis 400 sonrası v5 yedeği çalıştıysa kart hata göstermesin)."""
    conn.execute("UPDATE api_quota SET last_error = NULL, last_error_at = NULL WHERE provider='tomtom' AND product=%s "
                 "AND last_error IS NOT NULL", (product,))


# ---------------- uçlar ----------------
def _get(path: str, params: dict) -> httpx.Response:
    with _client() as c:
        r = c.get(path, params=params)
        r.raise_for_status()
        return r


def flow_tile(z: int, x: int, y: int) -> bytes:
    params = {"apiVersion": 2} | ({"attributes": config.TOMTOM_FLOW_ATTRIBUTES} if config.TOMTOM_FLOW_ATTRIBUTES else {})
    return _call("flow_tile",
                 lambda: _get(f"/maps/orbis/traffic/flow/vector/tile/{z}/{x}/{y}", params).content,
                 lambda: _get(f"/traffic/map/4/tile/flow/relative/{z}/{x}/{y}.pbf",
                              {"key": config.TOMTOM_API_KEY, "tags": "[road_category,road_closure]"}).content)


def incidents(bbox: tuple[float, float, float, float]) -> list[dict]:
    b = ",".join(f"{v:.5f}" for v in bbox)
    r = _call("incidents",
              lambda: _get("/maps/orbis/traffic/incidents/details", {"apiVersion": 2, "bbox": b, "timeValidity": "present"}),
              lambda: _get("/traffic/services/5/incidentDetails",
                           {"key": config.TOMTOM_API_KEY, "bbox": b, "fields": INCIDENT_FIELDS,
                            "language": config.TOMTOM_LANG, "timeValidityFilter": "present"}),
              empty=lambda r: not (r.json().get("incidents") or []))
    return r.json().get("incidents") or []


def flow_segment(lat: float, lon: float) -> dict:
    r = _get("/traffic/services/4/flowSegmentData/relative0/10/json",
             {"key": config.TOMTOM_API_KEY, "point": f"{lat:.6f},{lon:.6f}", "unit": "kmph"})
    return r.json().get("flowSegmentData") or {}


def route(a: tuple[float, float], b: tuple[float, float]) -> dict:
    """a, b: (boylam, enlem). Dönen: summary (travelTimeInSeconds, trafficDelayInSeconds, lengthInMeters)."""
    loc = f"{a[1]:.6f},{a[0]:.6f}:{b[1]:.6f},{b[0]:.6f}"
    r = _call("routing",
              lambda: _get(f"/maps/orbis/routing/calculateRoute/{loc}/json",
                           {"apiVersion": 2, "traffic": "live", "routeType": "fast"}),
              lambda: _get(f"/routing/1/calculateRoute/{loc}/json",
                           {"key": config.TOMTOM_API_KEY, "traffic": "true", "routeType": "fastest"}))
    routes = r.json().get("routes") or []
    return routes[0]["summary"] if routes else {}


def fetch_url(url: str) -> bytes:
    """Kurumsal akış: sözleşmede verilen adres (anahtar adrese gömülü olabilir)."""
    with httpx.Client(timeout=60, headers={"Accept-Encoding": "gzip"}) as c:
        r = c.get(url)
        r.raise_for_status()
        return r.content


def incident_props(f: dict) -> dict:
    """Orbis (lengthInMeters, delayInSeconds) ve v5 (length, delay) adlarını birleştirir."""
    p = f.get("properties") or {}
    ev = p.get("events") or []
    return {"id": p.get("id"), "category": p.get("iconCategory"), "magnitude": p.get("magnitudeOfDelay"),
            "description": "; ".join(e.get("description", "") for e in ev if e.get("description")) or None,
            "from_name": p.get("from"), "to_name": p.get("to"),
            "length_m": p.get("lengthInMeters", p.get("length")), "delay_s": p.get("delayInSeconds", p.get("delay")),
            "start_time": p.get("startTime"), "end_time": p.get("endTime"),
            "roads": p.get("roadNumbers") or [], "geometry": json.dumps(f.get("geometry"))}
