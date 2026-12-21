"""Çevre kaynakları: Open-Meteo ayrıştırma ve uyarı kuralları, CDSE istatistik yanıtı."""
from datetime import datetime, timedelta, timezone

from app.env import air, cdse, heat, weather

T0 = 1797800400   # 2026-12-21 ... UTC, saat başı


def _om(temp, snow, rain, gust, n=24):
    return {"hourly": {"time": [T0 + 3600 * i for i in range(n)], "temperature_2m": [temp] * n, "snowfall": [snow] * n,
                       "precipitation": [rain] * n, "wind_gusts_10m": [gust] * n, "wind_speed_10m": [5] * n,
                       "weather_code": [71] * n}}


def test_parse_multi_location():
    pts = [{"id": "a"}, {"id": "b"}]
    rows = weather.parse([_om(1, 0, 0, 10, 3), _om(-3, 0, 0, 10, 3)], pts)
    assert len(rows) == 6 and rows[0]["point_id"] == "a" and rows[-1]["temp_c"] == -3
    assert rows[1]["ts"] - rows[0]["ts"] == timedelta(hours=1) and rows[0]["ts"].tzinfo == timezone.utc


def test_assess_snow_and_ice():
    rows = weather.parse(_om(-2, 0.5, 0.5, 20), [{"id": "a"}])      # 24 saatte 12 cm kar, -2 °C, yağışlı
    keys = {w["key"]: w for w in weather.assess(rows)}
    assert keys["kar"]["level"] == "alert" and keys["kar"]["value"] == 12.0
    assert keys["buzlanma"]["level"] == "alert"                       # sıfır altı ve ıslak zemin
    assert "ruzgar" not in keys


def test_assess_wind_and_rain_no_snow():
    rows = weather.parse(_om(12, 0, 1.0, 80), [{"id": "a"}])
    keys = {w["key"]: w for w in weather.assess(rows)}
    assert keys["ruzgar"]["level"] == "alert" and keys["yagis"]["level"] == "watch" and "kar" not in keys


def test_dry_frost_is_not_icing():
    keys = {w["key"]: w for w in weather.assess(weather.parse(_om(-4, 0, 0, 10), [{"id": "a"}]))}
    assert "buzlanma" not in keys and keys["don"]["level"] == "watch"


def test_assess_quiet_day():
    assert weather.assess(weather.parse(_om(8, 0, 0, 20), [{"id": "a"}])) == []


def test_cdse_parse():
    j = {"data": [
        {"interval": {"from": "2026-12-19T00:00:00Z", "to": "2026-12-20T00:00:00Z"},
         "outputs": {"default": {"bands": {"B0": {"stats": {"min": 1e-5, "max": 9e-5, "mean": 4.2e-5, "sampleCount": 25, "noDataCount": 3}}}}}},
        {"interval": {"from": "2026-12-20T00:00:00Z", "to": "2026-12-21T00:00:00Z"},
         "outputs": {"default": {"bands": {"B0": {"stats": {"mean": "NaN", "sampleCount": 25, "noDataCount": 25}}}}}},
    ], "status": "OK"}
    r = cdse.parse(j)
    assert r[0]["from"] == "2026-12-19" and r[0]["mean"] == 4.2e-5 and r[0]["samples"] == 25
    assert r[1]["mean"] is None


def test_request_bodies():
    b = cdse.body({"type": "Polygon", "coordinates": []}, {"type": "sentinel-5p-l2"}, air.EVAL % {"band": "NO2"},
                  "2026-12-01T00:00:00Z", "2026-12-04T00:00:00Z", "P1D", 0.02)
    assert b["aggregation"]["aggregationInterval"]["of"] == "P1D" and "s.NO2" in b["aggregation"]["evalscript"]
    assert "decodeL8C2Qa" in heat.EVAL and "ORBIT" in heat.EVAL


def test_latest_summer():
    from datetime import date
    assert heat.latest_summer(date(2026, 12, 21)) == 2026
    assert heat.latest_summer(date(2027, 7, 1)) == 2026
    _ = datetime
