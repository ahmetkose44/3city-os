"""Şehir paketi: iki paketin yüklenmesi, Malatya değerlerinin aynı kalması, GTFS-RT / NWS / IPAWS bağdaştırıcıları."""
import json
import re
import struct
from pathlib import Path

import pytest

from app import addresses, city
from app.notify import cap, ipaws
from app.integrations import nws
from app.traffic.tomtom.wire import enc
from app.transit import gtfs_rt


def test_both_packs_load_and_validate():
    assert set(city.available()) >= {"malatya", "nassau-ny"}
    m, n = city.load("malatya"), city.load("nassau-ny")
    assert m["city"]["metro"] == "malatya-bb" and m["city"]["utm_epsg"] == 32637
    assert [t["id"] for t in m["tenants"]] == ["malatya-bb", "battalgazi", "yesilyurt"]
    assert n["city"]["metro"] == "nassau-county" and n["city"]["timezone"] == "America/New_York"
    assert len([t for t in n["tenants"] if t["kind"] == "district"]) == 5      # 3 town + 2 city
    # 311 Nassau'da yürürlükte değil (Şubat 2026'da yalnızca öneriydi); numara gösterilmez
    assert n["hotline"]["number"] == "" and n["alerts"]["gateway"] == "ipaws"


def test_malatya_defaults_unchanged():
    # Varsayılan paket Malatya: eski sabitlerle birebir
    assert city.CITY_ID == "malatya"
    from app import config
    assert config.TENANTS == ("malatya-bb", "battalgazi", "yesilyurt") and config.METRO == "malatya-bb"
    assert config.TOMTOM_LANG == "tr-TR" and config.AFAD_ENABLED and config.USGS_ENABLED
    assert [p["id"] for p in config.WEATHER_POINTS] == ["merkez", "battalgazi", "yesilyurt", "havalimani", "gunduzbey"]
    from app.integrations import afad, external
    assert afad.BBOX == {"minlat": 37.6, "maxlat": 39.2, "minlon": 37.5, "maxlon": 39.5}
    assert external.FIRE_BBOX == (37.3, 37.6, 39.4, 39.2)
    from datetime import datetime
    assert datetime(2026, 7, 1, tzinfo=city.tz()).utcoffset().total_seconds() == 3 * 3600


def test_validate_rejects_bad_pack():
    with pytest.raises(RuntimeError):
        city.validate({"city": {"id": "x", "name": "x", "locale": "en", "timezone": "UTC", "bbox": [1, 1, 0, 0],
                                "center": [0, 0], "utm_epsg": 32601, "metro": "a"}, "tenants": [{"id": "a"}]})
    with pytest.raises(RuntimeError):
        city.validate({"city": {"id": "x", "name": "x", "locale": "en", "timezone": "UTC", "bbox": [0, 0, 1, 1],
                                "center": [0, 0], "utm_epsg": 32601, "metro": "zzz"}, "tenants": [{"id": "a"}]})


def _ts(text, lang="en"):
    return enc(1, enc(1, text) + enc(2, lang))


def test_gtfs_rt_trip_vehicle_alert():
    trip = enc(1, "T123") + enc(3, "20261222") + enc(5, "Babylon")
    stu = enc(1, 5) + enc(2, enc(1, -60 & 0xFFFFFFFFFFFFFFFF) + enc(2, 1797900000)) + enc(4, "MIN")
    tu = enc(1, trip) + enc(2, stu)
    pos = (b"\x0d" + struct.pack("<f", 40.75) + b"\x15" + struct.pack("<f", -73.64))
    vp = enc(1, trip) + enc(2, pos) + enc(5, 1797899990) + enc(8, enc(1, "LIRR-7"))
    sel = enc(2, "Babylon") + enc(5, "MIN")
    al = enc(1, enc(1, 1797800000)) + enc(5, sel) + enc(7, 3) + enc(10, _ts("Delays on Babylon branch"))
    msg = (enc(1, enc(1, "2.0") + enc(3, 1797900005))
           + enc(2, enc(1, "e1") + enc(3, tu)) + enc(2, enc(1, "e2") + enc(4, vp)) + enc(2, enc(1, "e3") + enc(5, al)))
    d = gtfs_rt.parse(msg)
    assert d["timestamp"] == 1797900005
    t = d["trips"][0]
    assert t["trip_id"] == "T123" and t["route_id"] == "Babylon" and t["delay_s"] == -60 and t["next_stop"] == "MIN"
    v = d["vehicles"][0]
    assert v["id"] == "LIRR-7" and abs(v["lat"] - 40.75) < 1e-4 and abs(v["lon"] + 73.64) < 1e-4
    a = d["alerts"][0]
    assert a["header"] == "Delays on Babylon branch" and a["routes"] == ["Babylon"] and gtfs_rt.EFFECT[a["effect"]] == "SIGNIFICANT_DELAYS"


def test_nws_parse():
    js = {"features": [
        {"id": "u1", "properties": {"id": "u1", "status": "Actual", "messageType": "Alert", "event": "Winter Storm Warning",
                                    "severity": "Severe", "urgency": "Expected", "headline": "Winter Storm Warning until 6 PM",
                                    "areaDesc": "Southern Nassau", "onset": "2026-12-22T10:00:00-05:00",
                                    "ends": "2026-12-22T18:00:00-05:00"}},
        {"id": "u2", "properties": {"id": "u2", "status": "Test", "event": "Test"}}]}
    rows = nws.parse(js)
    assert len(rows) == 1 and rows[0]["level"] == "alert" and rows[0]["expires"].hour == 18


def test_ipaws_profile_and_locale():
    x = cap.build("a1", "nassau-county@3city.nassau-ny", "flood", "Severe", "Coastal flood", "Move to higher ground",
                  "Long Beach", ["40.58,-73.66 40.60,-73.64 40.58,-73.64 40.58,-73.66"], locale="en")
    assert "<language>en-US</language>" in x and "<event>Flood</event>" in x
    p = ipaws.profile(x, "Coastal flood warning, Long Beach")
    assert "<code>IPAWSv1.0</code>" in p and "<valueName>SAME</valueName><value>036059</value>" in p
    assert p.index("<parameter>") < p.index("<area>") and ipaws.submit(p)["status"] == "not_configured"


def test_nassau_brand_and_sections():
    n, m = city.load("nassau-ny"), city.load("malatya")
    assert n["brand"]["parts"] == [["Nass", "#EF4A66"], ["AI", "#5C93F5"]]
    assert n["brand"]["subtitle"] == "Cognitive City OS" and "Not an official" in n["brand"]["notice"]
    assert n["ui"]["split_weather_traffic"] is True
    assert "brand" not in m and "ui" not in m      # Malatya kendi adını ve tek "Hava ve trafik" bölümünü korur


def test_nassau_places_without_boundary_belong_to_a_unit():
    geo = Path(__file__).resolve().parents[3] / "data/cities/nassau-ny/geo"
    units = {f["properties"]["n"] for f in json.loads((geo / "neighborhoods.geojson").read_text())["features"]}
    left = {u["name"] for u in json.loads((geo / "admin_units_report.json").read_text())["units_without_polygon"]}
    inc = city.load("nassau-ny")["admin"]["includes"]
    assert set(inc) <= units and {x for v in inc.values() for x in v} == left


def test_nassau_languages_are_english_and_spanish():
    web = Path(__file__).resolve().parents[3] / "apps/web/src/i18n"
    en, es = (json.loads((web / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "es"))
    slots = lambda s: set(re.findall(r"\{\w+\}", s))  # noqa: E731
    assert not set(en) - set(es)
    assert [k for k in en if slots(en[k]) != slots(es[k])] == []
    n, m = city.load("nassau-ny"), city.load("malatya")
    assert n["city"]["locales"] == ["en", "es"] and m["city"]["locales"] == ["tr", "en"]
    assert set(n["terms"]["en"]) == set(n["terms"]["es"])


def test_address_query():
    assert addresses.parse("100 Main Street, Mineola, New York 11501") == ("100", ["main", "street", "mineola", "11501"])
    assert addresses.parse("Old Country Rd") == (None, ["old", "country", "rd"])
    assert addresses.parse("38-12 Oak Ave NY")[0] == "38-12"
    text = addresses.search_text("South Franklin Street", "Hempstead", "11550")
    for q in ("s franklin st", "south frank", "franklin street hempstead", "FRANKLIN 11550"):
        assert all(f" {w}" in text for w in addresses.parse(q)[1]), q
