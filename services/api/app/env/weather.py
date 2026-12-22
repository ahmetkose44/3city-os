"""Open-Meteo (ECMWF IFS 9 km ve diğer modeller) saatlik tahmin ve belediye uyarı kuralları.

Ücretsiz uç ticari olmayan kullanım içindir; belediye üretim kullanımında OPENMETEO_API_KEY ile ücretli
"customer-" ucu kullanılır (bkz. docs/cevre-kaynaklari.md). Anahtar istemez, adres sabittir.
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from .. import config

HOURLY = ["temperature_2m", "precipitation", "snowfall", "wind_gusts_10m", "wind_speed_10m", "weather_code"]

# Belediye ekipleri için eşikler (24 saatlik pencere). Değerler MGM sarı uyarı düzeyine yakın seçildi.
RULES = {
    "kar": {"label": "Kar yağışı", "unit": "cm", "watch": 2.0, "alert": 10.0, "team": "Kar ve tuzlama ekipleri"},
    "buzlanma": {"label": "Buzlanma", "unit": "°C", "watch": 0.0, "alert": -5.0, "team": "Tuzlama, köprü ve rampalar"},
    "don": {"label": "Don (kuru)", "unit": "°C", "watch": -3.0, "alert": -10.0, "team": "Gölgeli yokuşlarda kırağı, su sayacı ve açıkta boru"},
    "ruzgar": {"label": "Kuvvetli rüzgâr", "unit": "km/sa", "watch": 50.0, "alert": 75.0, "team": "Ağaç, çatı, reklam panosu"},
    "yagis": {"label": "Kuvvetli yağış", "unit": "mm", "watch": 15.0, "alert": 30.0, "team": "Kanal, mazgal, dere yatakları"},
}


def url() -> str:
    if config.OPENMETEO_API_KEY:
        return "https://customer-api.open-meteo.com/v1/forecast"
    return config.OPENMETEO_URL


def fetch(points: list[dict]) -> list[dict]:
    """points: [{id, lat, lon}]. Dönen: noktaların saatlik satırları [{point_id, ts, ...}]."""
    params = {"latitude": ",".join(f"{p['lat']:.4f}" for p in points),
              "longitude": ",".join(f"{p['lon']:.4f}" for p in points),
              "hourly": ",".join(HOURLY), "forecast_days": 4, "past_days": 1, "timezone": "GMT",
              "wind_speed_unit": "kmh", "timeformat": "unixtime"}
    if config.OPENMETEO_MODELS:
        params["models"] = config.OPENMETEO_MODELS
    if config.OPENMETEO_API_KEY:
        params["apikey"] = config.OPENMETEO_API_KEY
    with httpx.Client(timeout=30, headers={"User-Agent": "3city-os/0.1"}) as c:
        r = c.get(url(), params=params)
        r.raise_for_status()
        data = r.json()
    return parse(data, points)


def parse(data, points: list[dict]) -> list[dict]:
    blocks = data if isinstance(data, list) else [data]
    out = []
    for p, b in zip(points, blocks):
        h = b.get("hourly") or {}
        times = h.get("time") or []
        for i, t in enumerate(times):
            ts = datetime.fromtimestamp(t, timezone.utc) if isinstance(t, (int, float)) else datetime.fromisoformat(str(t)).replace(tzinfo=timezone.utc)

            def v(k):
                arr = h.get(k) or []
                return arr[i] if i < len(arr) else None
            out.append({"point_id": p["id"], "ts": ts, "temp_c": v("temperature_2m"), "precip_mm": v("precipitation"),
                        "snow_cm": v("snowfall"), "gust_kmh": v("wind_gusts_10m"), "wind_kmh": v("wind_speed_10m"),
                        "code": v("weather_code")})
    return out


def assess(rows: list[dict]) -> list[dict]:
    """Bir noktanın önümüzdeki 24 saatlik satırlarından uyarılar. rows ts'ye göre sıralı olmalı."""
    if not rows:
        return []
    snow = sum(r["snow_cm"] or 0 for r in rows)
    rain = sum(r["precip_mm"] or 0 for r in rows)
    tmin = min((r["temp_c"] for r in rows if r["temp_c"] is not None), default=None)
    gust = max((r["gust_kmh"] or 0 for r in rows), default=0)
    wet_cold = any((r["temp_c"] is not None and r["temp_c"] <= 1 and (r["precip_mm"] or 0) > 0.1) for r in rows)
    out = []

    def add(key, value, when_ts, level):
        rule = RULES[key]
        out.append({"key": key, "label": rule["label"], "level": level, "value": round(value, 1), "unit": rule["unit"],
                    "team": rule["team"], "at": when_ts})

    def first(pred):
        return next((r["ts"] for r in rows if pred(r)), rows[0]["ts"])
    if snow >= RULES["kar"]["watch"]:
        add("kar", snow, first(lambda r: (r["snow_cm"] or 0) > 0), "alert" if snow >= RULES["kar"]["alert"] else "watch")
    if tmin is not None and wet_cold:          # sıfır altı ve ıslak zemin (yağış, kar, eriyen kar)
        add("buzlanma", tmin, first(lambda r: r["temp_c"] is not None and r["temp_c"] <= 1 and (r["precip_mm"] or 0) > 0.1),
            "alert" if tmin <= RULES["buzlanma"]["alert"] or snow >= RULES["kar"]["watch"] else "watch")
    elif tmin is not None and tmin <= RULES["don"]["watch"]:    # yağışsız soğuk: daha hafif uyarı
        add("don", tmin, first(lambda r: r["temp_c"] is not None and r["temp_c"] <= 0),
            "alert" if tmin <= RULES["don"]["alert"] else "watch")
    if gust >= RULES["ruzgar"]["watch"]:
        add("ruzgar", gust, first(lambda r: (r["gust_kmh"] or 0) >= RULES["ruzgar"]["watch"]),
            "alert" if gust >= RULES["ruzgar"]["alert"] else "watch")
    if rain - snow / 10 >= RULES["yagis"]["watch"]:      # kar suyu eşdeğeri yaklaşık 1 cm ≈ 1 mm
        add("yagis", rain, first(lambda r: (r["precip_mm"] or 0) > 1), "alert" if rain >= RULES["yagis"]["alert"] else "watch")
    return out
