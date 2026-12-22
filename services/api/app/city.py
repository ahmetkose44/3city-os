"""Şehir paketi: şehre özgü ayarlar app/cities/<CITY>/city.toml dosyasından okunur.

CITY ortam değişkeni paketi seçer (varsayılan malatya). Ortam değişkenleri pakettekini her zaman ezer;
böylece mevcut kurulumlar (.env) aynen çalışır. Yeni şehir eklemek: docs/yeni-sehir.md
"""
import os
import tomllib
from datetime import datetime, timezone, tzinfo
from functools import lru_cache

CITY_ID = os.environ.get("CITY", "malatya").strip() or "malatya"
PACKS_DIR = os.environ.get("CITIES_DIR", os.path.join(os.path.dirname(__file__), "cities"))


def available() -> list[str]:
    return sorted(d for d in os.listdir(PACKS_DIR) if os.path.isfile(os.path.join(PACKS_DIR, d, "city.toml")))


def load(city_id: str) -> dict:
    path = os.path.join(PACKS_DIR, city_id, "city.toml")
    if not os.path.isfile(path):
        raise RuntimeError(f"CITY={city_id!r} için şehir paketi yok ({path}). Mevcut: {', '.join(available())}")
    with open(path, "rb") as f:
        pack = tomllib.load(f)
    validate(pack)
    return pack


def validate(pack: dict) -> None:
    c = pack.get("city") or {}
    for k in ("id", "name", "locale", "timezone", "bbox", "center", "utm_epsg"):
        if k not in c:
            raise RuntimeError(f"şehir paketinde [city].{k} eksik")
    ids = [t["id"] for t in pack.get("tenants", [])]
    if c.get("metro") not in ids:
        raise RuntimeError("şehir paketinde metro, tenants içindeki bir kimlik olmalı")
    x0, y0, x1, y1 = c["bbox"]
    if not (x0 < x1 and y0 < y1):
        raise RuntimeError("bbox sırası minlon, minlat, maxlon, maxlat olmalı")


PACK = load(CITY_ID)
CITY = PACK["city"]
TENANTS_FULL = PACK["tenants"]
TENANT_IDS = tuple(t["id"] for t in TENANTS_FULL)
METRO = CITY["metro"]
ADMIN = PACK.get("admin", {})
HOTLINE = PACK.get("hotline", {})
ALERTS = PACK.get("alerts", {})
SOURCES = PACK.get("sources", {})
WEATHER_POINTS = PACK.get("weather_points", [])
AREAS = PACK.get("areas", {})
BBOX = tuple(CITY["bbox"])
# Kabul edilen koordinat sınırı (kayıt, ihbar, olay): pakette yoksa şehir kutusu + yarım derece
LON_MIN, LAT_MIN, LON_MAX, LAT_MAX = CITY.get("limits") or (BBOX[0] - 0.5, BBOX[1] - 0.5, BBOX[2] + 0.5, BBOX[3] + 0.5)
# Arayüzdeki ürün adı: name büyük, subtitle altında. Pakette yoksa 3City OS
BRAND = PACK.get("brand", {})
LOCALE = CITY["locale"]
DEMO = CITY.get("demo_seed", "")


@lru_cache
def tz() -> tzinfo:
    """Şehrin saat dilimi (yaz saati dahil). tzdata yoksa sabit fark yedeği."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(CITY["timezone"])
    except Exception:  # noqa: BLE001
        from datetime import timedelta
        return timezone(timedelta(hours=3)) if CITY["timezone"] == "Europe/Istanbul" else timezone.utc


def now_local() -> datetime:
    return datetime.now(tz())


def area(name: str, buffer_deg: float = 0.5) -> tuple[float, float, float, float]:
    """Bir dış kaynağın sorgu alanı (minlon, minlat, maxlon, maxlat): pakette [areas] yoksa bbox + tampon."""
    if name in AREAS:
        return tuple(AREAS[name])
    x0, y0, x1, y1 = BBOX
    return (x0 - buffer_deg, y0 - buffer_deg, x1 + buffer_deg, y1 + buffer_deg)


def has(source_group: str, name: str) -> bool:
    v = SOURCES.get(source_group)
    return name in v if isinstance(v, list) else v == name


def say(tr: str, en: str) -> str:
    """Sunucudan dışarı giden metin (SMS, e-posta, bildirim, uyarı): ekran sözlüğünden geçmediği için dili burada seçilir."""
    return tr if LOCALE == "tr" else en


def label(d, locale: str | None = None) -> str:
    """{tr: ..., en: ..., es: ...} ya da düz metin."""
    if isinstance(d, dict):
        return d.get(locale or LOCALE) or next(iter(d.values()), "")
    return d or ""


def public() -> dict:
    """Arayüzün okuduğu, gizli bilgi içermeyen şehir özeti."""
    return {"id": CITY["id"], "name": CITY["name"], "country": CITY.get("country"), "locale": LOCALE,
            "locales": CITY.get("locales", [LOCALE]), "timezone": CITY["timezone"], "currency": CITY.get("currency"),
            "currency_symbol": CITY.get("currency_symbol"), "units": CITY.get("units", "metric"),
            "bbox": list(BBOX), "center": CITY["center"], "zoom": CITY.get("zoom", 12),
            "metro": METRO, "brand": BRAND or None, "ui": PACK.get("ui", {}), "terms": PACK.get("terms", {}), "tenants": TENANTS_FULL, "demo": bool(DEMO),
            "label_real": CITY.get("label_real", "GERÇEK"), "label_mock": CITY.get("label_mock", "TEMSİLİ"),
            "admin": {"unit": ADMIN.get("unit"), "unit_label": ADMIN.get("unit_label"),
                      "officer_role": ADMIN.get("officer_role"), "officer_label": ADMIN.get("officer_label")},
            "hotline": HOTLINE, "alerts": {k: ALERTS.get(k) for k in ("standard", "gateway", "channels", "authority")},
            "sources": {k: v for k, v in SOURCES.items() if k not in ("transit_gtfs_rt", "transit_gtfs_static")},
            "transit_feeds": [{"id": f["id"], "name": f["name"]} for f in SOURCES.get("transit_gtfs_rt", [])]}
