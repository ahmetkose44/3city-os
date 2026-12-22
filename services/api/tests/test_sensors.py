"""Mikro hava sensörü, akıllı direk ve V2X hesapları."""
from datetime import datetime, timedelta, timezone

from app.routers.sensors import band, dim_pct, energy_today, glosa, spat
from app.sensors.feed import likely_source, reading

TR = timezone(timedelta(hours=3))


def test_pm25_bands():
    assert band(10)[0] == "iyi" and band(30)[0] == "orta" and band(50)[0] == "hassas"
    assert band(100)[0] == "sagliksiz" and band(300)[0] == "cok"


def test_evening_heating_is_worse_than_noon_and_bias_matters():
    s = {"id": "HK-999", "source_bias": 1.0}
    noon = reading(s, datetime(2026, 12, 20, 12, 3, tzinfo=TR))[0]
    eve = reading(s, datetime(2026, 12, 20, 19, 3, tzinfo=TR))[0]
    assert eve > noon
    hot = reading({**s, "source_bias": 2.0}, datetime(2026, 12, 20, 19, 3, tzinfo=TR))[0]
    assert hot > eve * 1.5


def test_likely_source():
    assert "trafik" in likely_source(datetime(2026, 12, 20, 12, tzinfo=TR), 60).lower()
    assert "ısınma" in likely_source(datetime(2026, 12, 20, 21, tzinfo=TR), 20)
    assert "yakma" in likely_source(datetime(2026, 12, 20, 11, tzinfo=TR), 20)


def test_adaptive_lighting_and_saving():
    assert dim_pct("AD-1", datetime(2026, 12, 20, 12, tzinfo=TR)) == 0
    assert dim_pct("AD-1", datetime(2026, 12, 20, 19, tzinfo=TR)) == 100
    assert dim_pct("AD-1", datetime(2026, 12, 20, 2, tzinfo=TR)) in (40, 100)
    used, old = energy_today(120, "AD-1", datetime(2026, 12, 20, 23, 50, tzinfo=TR))
    assert 0 < used < old * 0.6


def test_spat_cycle_and_priority():
    now = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    s = spat("J1", now)
    assert set(s["phase"]) == {"KG", "DB"} and 0 < s["change_in_s"] <= 90
    assert not (s["phase"]["KG"] == "yeşil" and s["phase"]["DB"] == "yeşil")
    p = spat("J1", now, {"approach": "DB", "vehicle": "ambulans", "until": (now + timedelta(seconds=60)).isoformat()})
    assert p["phase"] == {"KG": "kırmızı", "DB": "yeşil"} and p["change_in_s"] == 60


def test_glosa():
    assert glosa("yeşil", 30)["advice"] == "devam"
    assert glosa("yeşil", 5)["advice"] == "dur"            # 250 m'yi 5 sn'de geçmek hız sınırını aşar
    assert glosa("kırmızı", 25)["advice"] == "yavaşla"
