"""Public county portal: open-data adapters, station board and honest source status."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app import city, config
from app.integrations import nws, us_hazards
from app.integrations.feed import Feed
from app.traffic.tomtom.wire import enc
from app.transit import board, gtfs_rt

NOW = 1_800_000_000
MINEOLA, HICKSVILLE, RONKONKOMA = "132", "92", "179"


@pytest.fixture(autouse=True)
def nassau(monkeypatch):
    monkeypatch.setattr(config, "GEO_DIR", str(Path(__file__).parents[3] / "data" / "cities" / "nassau-ny" / "geo"))
    monkeypatch.setattr(us_hazards, "AREA", city.load("nassau-ny")["hazards"])
    us_hazards.reference.cache_clear()
    yield
    us_hazards.reference.cache_clear()


def trip(tid, stops, delay=None, cancelled=False):
    ev = b"" if delay is None else enc(1, delay)
    head = enc(1, tid) + (enc(4, 3) if cancelled else b"") + enc(5, "4")
    return enc(2, enc(1, tid) + enc(3, enc(1, head) + b"".join(enc(2, enc(3, ev + enc(2, at)) + enc(4, s)) for s, at in stops)))


def feed(*entities):
    return gtfs_rt.parse(enc(1, enc(1, "2.0") + enc(3, NOW)) + b"".join(entities))


def test_departures_order_delay_and_terminus():
    d = feed(trip("late", [(MINEOLA, NOW + 600), (RONKONKOMA, NOW + 4000)], 300),
             trip("soon", [(MINEOLA, NOW + 60), (HICKSVILLE, NOW + 700)]),
             trip("gone", [(MINEOLA, NOW - 60), (HICKSVILLE, NOW + 500)]),
             trip("ends-here", [(HICKSVILLE, NOW + 10), (MINEOLA, NOW + 90)]),
             trip("off", [(MINEOLA, NOW + 900), (HICKSVILLE, NOW + 1500)], cancelled=True))
    r = board.departures(d, MINEOLA, NOW)
    assert [x["trip_id"] for x in r] == ["soon", "late", "off"]
    assert r[0]["delay_min"] is None                       # unknown is not "on time"
    assert (r[1]["delay_min"], r[1]["destination"], r[1]["branch"]) == (5, "Ronkonkoma", "Ronkonkoma Branch")
    assert r[2]["cancelled"]


def test_running_and_late_counts():
    d = feed(trip("a", [(MINEOLA, NOW - 60), (HICKSVILLE, NOW + 500)], 400), trip("b", [(MINEOLA, NOW - 60), (HICKSVILLE, NOW + 500)], 0),
             trip("later", [(MINEOLA, NOW + 60), (HICKSVILLE, NOW + 500)], 900))
    d["vehicles"] = [{"id": i, "trip_id": "a", "route_id": None, "lat": 40.74, "lon": -73.64, "timestamp": at}
                     for i, at in (("now", NOW), ("finished", NOW - 1800))]
    s = board.summarize(d, NOW)
    assert (s["running"], s["late"]) == (2, 1)
    assert [(t["id"], t["branch"], t["destination"]) for t in s["trains"]] == [("now", "Ronkonkoma Branch", "Hicksville")]


def test_alert_text_prefers_plain_and_only_in_force():
    def al(i, start):
        text = enc(1, enc(1, "Delays") + enc(2, "en")) + enc(1, enc(1, "<p>Delays</p>") + enc(2, "en-html"))
        return enc(2, enc(1, i) + enc(5, enc(1, enc(1, start)) + enc(5, enc(2, "4")) + enc(10, text)))
    r = board.in_force(feed(al("now", NOW - 10), al("later", NOW + 10))["alerts"], NOW)
    assert [(a["id"], a["title"], a["branches"]) for a in r] == [("now", "Delays", ["Ronkonkoma Branch"])]


def test_pack_hubs_and_stations_exist():
    pack, ref = city.load("nassau-ny"), us_hazards.reference("rail.json")
    feeds = {f["id"] for f in pack["sources"]["transit_gtfs_rt"]}
    for h in pack["portal"]["subway_hubs"]:
        assert h["stop"] in ref["subway_stops"] and set(h["feeds"]) <= feeds
    assert ref["stations"][pack["portal"]["default_station"]]["in_county"]
    assert not ref["stations"]["102"]["in_county"]                    # Jamaica is in Queens
    assert not us_hazards.near_county(-73.4257, 40.8682)              # Huntington, inside the feed's box
    west = min(us_hazards.boundary()["geometry"]["coordinates"][0])
    assert us_hazards.near_county(west[0] - .002, west[1]) and not us_hazards.near_county(west[0] - .01, west[1])
    assert us_hazards.in_county(-73.64, 40.74) and not us_hazards.in_county(-73.98, 40.75)


def test_nws_asks_for_every_zone(monkeypatch):
    seen = {}

    def fake(url, params, **_):
        seen.update(params)
        return httpx.Response(200, json={"features": []}, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", fake)
    monkeypatch.setitem(city.SOURCES, "nws_zones", ["NYC059", "NYZ177", "NYZ179"])
    nws.fetch((-73.77, 40.54, -73.42, 40.92))
    assert seen == {"zone": "NYC059,NYZ177,NYZ179"}


def test_tide_above_prediction():
    obs = {"data": [{"t": "2026-12-22 02:42", "v": "9.10"}, {"t": "2026-12-22 02:48", "v": ""}]}
    t = us_hazards.parse_tides(obs, {"predictions": [{"t": "2026-12-22 02:42", "v": "7.000"}]})
    assert t["level_ft"] == 9.1 and t["above_predicted_ft"] == 2.1 and t["at"] == "2026-12-22T02:42:00+00:00"
    with pytest.raises(ValueError):
        us_hazards.parse_tides({"error": {"message": "No data"}}, {})


def test_usgs_drops_old_and_outside():
    now = datetime(2026, 12, 22, 3, tzinfo=timezone.utc)

    def f(site, lon, age_h):
        return {"geometry": {"type": "Point", "coordinates": [lon, 40.74]}, "properties": {
            "monitoring_location_id": site, "parameter_code": "00065", "value": "1.5", "unit_of_measure": "ft",
            "time": (now - timedelta(hours=age_h)).isoformat(), "approval_status": "Provisional"}}
    out = us_hazards.parse_usgs({"features": [f("USGS-01302205", -73.64, 1), f("retired", -73.64, 9000), f("queens", -73.85, 1)]}, now)
    assert [(r["name"], r["value"]) for r in out] == [("Manhasset Bay at Port Washington North", 1.5)]


def test_fema_one_row_per_disaster():
    r = {"disasterNumber": 4085, "declarationType": "DR", "incidentType": "Hurricane", "declarationTitle": "HURRICANE SANDY",
         "declarationDate": "2012-10-30T00:00:00.000Z", "incidentBeginDate": "2012-10-27T00:00:00.000Z"}
    out = us_hazards.parse_fema({"DisasterDeclarationsSummaries": [r, r]})
    assert len(out) == 1 and out[0]["declared"] == "2012-10-30" and out[0]["ended"] is None


def test_feed_live_stale_unavailable():
    up, calls = [True], []

    def load(_):
        calls.append(1)
        if not up[0]:
            raise httpx.ConnectError("down")
        return ["x"]
    f, c = Feed("t", load, ttl_s=30, max_stale_s=100, attribution=""), httpx.Client()
    assert f.get(c, 1000)["status"] == "live"
    f.get(c, 1010)
    assert len(calls) == 1                                    # from the cache
    up[0] = False
    r = f.get(c, 1040)
    assert r["status"] == "stale" and r["data"] == ["x"]
    f.get(c, 1045)
    assert len(calls) == 2                                    # waits before retrying
    assert f.get(c, 1200)["status"] == "unavailable" and f.get(c, 1201)["data"] is None
    up[0] = True
    assert f.get(c, 1300)["status"] == "live"
