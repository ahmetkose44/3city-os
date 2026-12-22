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


class _Resp:
    def __init__(self, code, headers=None, body=None, text=""):
        self.status_code, self.headers, self._b, self.text = code, headers or {}, body or {}, text

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def _client(seq, sleeps, monkeypatch):
    it = iter(seq)

    class C:
        def __init__(self, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k): return next(it)
    monkeypatch.setattr(cdse.httpx, "Client", C)
    monkeypatch.setattr(cdse, "token", lambda: "t")
    monkeypatch.setattr(cdse.time, "sleep", lambda s: sleeps.append(s))
    cdse._window.clear()


OK = {"data": [{"interval": {"from": "2026-07-01T00:00:00Z", "to": "2026-10-01T00:00:00Z"},
                "outputs": {"default": {"bands": {"B0": {"stats": {"sampleCount": 10, "noDataCount": 2, "mean": 31.5, "max": 40}}}}}}]}


def test_statistics_retries_after_429(monkeypatch):
    sleeps = []
    _client([_Resp(429, {"retry-after": "7"}), _Resp(200, {"x-processingunits-spent": "1.5"}, OK)], sleeps, monkeypatch)
    rows = cdse.statistics({})
    assert rows[0]["mean"] == 31.5 and 7 in sleeps and cdse.PU_LAST["spent"] == 1.5


def test_statistics_gives_up_as_rate_limited(monkeypatch):
    sleeps = []
    _client([_Resp(429)] * 5, sleeps, monkeypatch)
    try:
        cdse.statistics({})
        raise AssertionError("beklenmedi")
    except cdse.RateLimited:
        pass
    assert [s for s in sleeps if s >= 5][:3] == [5, 10, 20]   # Retry-After yoksa üstel bekleme


def test_statistics_monthly_quota(monkeypatch):
    _client([_Resp(403, text="INSUFFICIENT_PROCESSING_UNITS")], [], monkeypatch)
    try:
        cdse.statistics({})
        raise AssertionError("beklenmedi")
    except cdse.QuotaExceeded:
        pass


def test_pace_waits_when_minute_full(monkeypatch):
    sleeps = []
    _client([], sleeps, monkeypatch)
    now = cdse.time.time()
    cdse._window.extend([(now - 30, 2.0)] * cdse.config.CDSE_REQ_PER_MIN)
    t = iter([now, now + 31, now + 31, now + 31])
    monkeypatch.setattr(cdse.time, "time", lambda: next(t, now + 31))
    cdse._pace()
    assert sleeps and sleeps[0] >= 30
