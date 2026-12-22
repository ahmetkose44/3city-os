"""ABD Ulusal Hava Servisi (NWS) etkin uyarıları: https://api.weather.gov/alerts/active (anahtarsız).

NWS her istekte tanıtıcı bir User-Agent ister. Kişisel bilgi konmaz; NWS_USER_AGENT ile kurum adresi verilebilir.
Şehir paketinde sources.weather_alerts = ["nws"] ise env-feed beş dakikada bir alanı sorar.
"""
import os
from datetime import datetime

import httpx

from .. import city

URL = os.environ.get("NWS_ALERTS_URL", "https://api.weather.gov/alerts/active")
UA = os.environ.get("NWS_USER_AGENT", "3CityOS/0.1 (+https://github.com/ahmetkose44/3city-os)")
LEVEL = {"Extreme": "alert", "Severe": "alert", "Moderate": "watch", "Minor": "watch"}


def fetch(bbox: tuple[float, float, float, float]) -> list[dict]:
    """Etkin uyarılar: pakette nws_zones varsa o bölgeler, yoksa alanın merkez noktası.

    Merkez noktası tek bir tahmin bölgesine düşer; ör. Nassau'da kıyı taşkını yalnız güney bölgeye verildiğinde
    nokta sorgusu bunu kaçırır. Bu yüzden ilçe kodu ile bütün tahmin bölgeleri birlikte sorulur.
    """
    zones = city.SOURCES.get("nws_zones")
    lon, lat = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    r = httpx.get(URL, params={"zone": ",".join(zones)} if zones else {"point": f"{lat:.4f},{lon:.4f}"}, timeout=15,
                  headers={"User-Agent": UA, "Accept": "application/geo+json"})
    r.raise_for_status()
    return parse(r.json())


def _ts(v):
    return datetime.fromisoformat(v) if v else None


def parse(js: dict) -> list[dict]:
    out = []
    for f in js.get("features") or []:
        p = f.get("properties") or {}
        if p.get("status") not in (None, "Actual") or p.get("messageType") == "Cancel":
            continue
        out.append({"id": p.get("id") or f.get("id"), "event": p.get("event"), "severity": p.get("severity"),
                    "urgency": p.get("urgency"), "level": LEVEL.get(p.get("severity"), "watch"),
                    "headline": p.get("headline"), "area": p.get("areaDesc"), "sender": p.get("senderName"),
                    "onset": _ts(p.get("onset") or p.get("effective")), "expires": _ts(p.get("ends") or p.get("expires")),
                    "instruction": p.get("instruction"), "url": p.get("@id") or f.get("id")})
    return out


def forecast(lat: float, lon: float) -> list[dict]:
    """NWS tahmini, 12 saatlik dönemler (ABD birimleri)."""
    base = URL.split("/alerts")[0]
    with httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/geo+json"}) as c:
        p = c.get(f"{base}/points/{lat:.4f},{lon:.4f}")
        p.raise_for_status()
        f = c.get(p.json()["properties"]["forecast"])
        f.raise_for_status()
    return parse_forecast(f.json())


def parse_forecast(js: dict) -> list[dict]:
    return [{"name": x["name"], "day": x["isDaytime"], "temp": x["temperature"], "unit": x["temperatureUnit"],
             "wind": f"{x.get('windSpeed') or ''} {x.get('windDirection') or ''}".strip(), "short": x["shortForecast"],
             "rain_pct": (x.get("probabilityOfPrecipitation") or {}).get("value")} for x in js["properties"]["periods"]]
