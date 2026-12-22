from datetime import datetime, timedelta, timezone

import httpx
import pytest
from google.transit import gtfs_realtime_pb2 as rt

from nassau_feeds import hazards, sources, transit
from nassau_feeds.catalog import FEEDS
from nassau_feeds.fetch import Feed

NOW = 1_800_000_000
MINEOLA, HICKSVILLE, RONKONKOMA = "132", "92", "179"


def message() -> rt.FeedMessage:
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version = "2.0"
    m.header.timestamp = NOW
    return m


def add_trip(m, trip_id, stops, delay=None, cancelled=False):
    e = m.entity.add(id=trip_id)
    e.trip_update.trip.trip_id, e.trip_update.trip.route_id = trip_id, "4"
    if cancelled:
        e.trip_update.trip.schedule_relationship = rt.TripDescriptor.CANCELED
    for stop, at in stops:
        s = e.trip_update.stop_time_update.add(stop_id=stop)
        s.departure.time = at
        if delay is not None:
            s.departure.delay = delay


def test_departures_order_delay_and_terminus():
    m = message()
    add_trip(m, "late", [(MINEOLA, NOW + 600), (RONKONKOMA, NOW + 4000)], delay=300)
    add_trip(m, "soon", [(MINEOLA, NOW + 60), (HICKSVILLE, NOW + 700)])
    add_trip(m, "gone", [(MINEOLA, NOW - 60), (HICKSVILLE, NOW + 500)])
    add_trip(m, "ends-here", [(HICKSVILLE, NOW + 10), (MINEOLA, NOW + 90)])
    add_trip(m, "off", [(MINEOLA, NOW + 900), (HICKSVILLE, NOW + 1500)], cancelled=True)
    d = transit.departures(transit.trips(transit.parse(m.SerializeToString())), MINEOLA, NOW)
    assert [x["trip_id"] for x in d] == ["soon", "late", "off"]
    assert d[0]["delay_min"] is None                 # unknown is not "on time"
    assert d[1]["delay_min"] == 5 and d[1]["destination"] == "Ronkonkoma" and d[1]["branch"] == "Ronkonkoma Branch"
    assert d[2]["cancelled"]


def test_vehicles_need_coordinates():
    m = message()
    m.entity.add(id="a").vehicle.stop_id = "101N"
    add_trip(m, "t", [(MINEOLA, NOW)])
    for key, at in (("b", NOW), ("finished", NOW - 1800)):
        v = m.entity.add(id=key).vehicle
        v.trip.trip_id = "t"
        v.position.latitude, v.position.longitude, v.timestamp = 40.74, -73.64, at
    assert [(x["lat"], x["bearing"], x["route_id"]) for x in transit.vehicles(m)] == [(40.74, None, "4")]


def test_alerts_only_in_force_and_plain_text():
    m = message()
    for key, start in (("now", NOW - 10), ("later", NOW + 10)):
        a = m.entity.add(id=key).alert
        a.active_period.add(start=start)
        a.informed_entity.add(route_id="4")
        a.header_text.translation.add(text="<p>x</p>", language="en-html")
        a.header_text.translation.add(text="Delays", language="en")
    assert transit.alerts(m, NOW) == [
        {"id": "now", "title": "Delays", "description": "", "routes": ["4"], "stops": []}]


def test_html_error_page_is_not_a_feed():
    with pytest.raises(Exception):
        transit.parse(b"<html>error</html>")
    with pytest.raises(Exception):
        transit.parse(b"")


def test_reference_and_boundary():
    st = transit.reference()["stations"]
    assert st[MINEOLA]["name"] == "Mineola" and st[MINEOLA]["in_county"]
    assert not st["102"]["in_county"] and st["102"]["name"] == "Jamaica"
    assert hazards.in_county(-73.64, 40.74) and not hazards.in_county(-73.98, 40.75)


def test_nws_skips_tests_and_sorts_by_severity():
    def f(i, **k):
        return {"geometry": None, "properties": {"id": i, "event": i, "status": "Actual", "messageType": "Alert", **k}}
    out = hazards.parse_nws({"features": [f("minor", severity="Minor"), f("test", status="Test"),
                                          f("cancel", messageType="Cancel"), f("severe", severity="Severe", ends="E")]})
    assert [a["id"] for a in out] == ["severe", "minor"] and out[0]["ends"] == "E"


def test_tide_surge():
    obs = {"data": [{"t": "2026-12-22 02:42", "v": "9.10"}, {"t": "2026-12-22 02:48", "v": ""}]}
    t = hazards.parse_tides(obs, {"predictions": [{"t": "2026-12-22 02:42", "v": "7.000"}]})
    assert t["level_ft"] == 9.1 and t["above_predicted_ft"] == 2.1 and t["at"] == "2026-12-22T02:42:00+00:00"
    with pytest.raises(ValueError):
        hazards.parse_tides({"error": {"message": "No data"}}, {})


def test_usgs_drops_old_and_outside():
    now = datetime(2026, 12, 22, 3, tzinfo=timezone.utc)

    def f(site, lon, age_h):
        return {"geometry": {"type": "Point", "coordinates": [lon, 40.74]}, "properties": {
            "monitoring_location_id": site, "parameter_code": "00065", "value": "1.5", "unit_of_measure": "ft",
            "time": (now - timedelta(hours=age_h)).isoformat(), "approval_status": "Provisional"}}
    out = hazards.parse_usgs({"features": [f("ok", -73.64, 1), f("retired", -73.64, 9000), f("queens", -73.85, 1)]}, now)
    assert [r["site"] for r in out] == ["ok"] and out[0]["value"] == 1.5 and out[0]["provisional"]


def test_fema_one_row_per_disaster():
    r = {"disasterNumber": 4085, "declarationType": "DR", "incidentType": "Hurricane", "declarationTitle": "SANDY",
         "declarationDate": "2012-10-30T00:00:00.000Z", "incidentBeginDate": "2012-10-27T00:00:00.000Z"}
    out = hazards.parse_fema({"DisasterDeclarationsSummaries": [r, r]})
    assert len(out) == 1 and out[0]["declared"] == "2012-10-30" and out[0]["ended"] is None


def test_feed_live_stale_unavailable():
    up, calls = [True], []

    def load(_):
        calls.append(1)
        if not up[0]:
            raise httpx.ConnectError("down")
        return ["x"]
    f = Feed("t", load, ttl_s=30, max_stale_s=100, attribution="")
    c = httpx.Client()
    assert f.get(c, 1000)["status"] == "live"
    f.get(c, 1010)
    assert len(calls) == 1                                    # served from cache
    up[0] = False
    r = f.get(c, 1040)
    assert r["status"] == "stale" and r["data"] == ["x"] and r["fetched_at"].startswith("1970-01-01T00:16:40")
    f.get(c, 1045)
    assert len(calls) == 2                                    # waits before retrying
    r = f.get(c, 1200)
    assert r["status"] == "unavailable" and r["data"] is None
    up[0] = True
    assert f.get(c, 1300)["status"] == "live"


def test_requests_sent():
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=message().SerializeToString()) if "mta.info" in req.url.host \
            else httpx.Response(200, json={"features": []})
    c = httpx.Client(transport=httpx.MockTransport(handler))
    assert FEEDS["lirr"].load(c)["trips"] == []
    assert seen[-1].endswith("/lirr%2Fgtfs-lirr")             # the encoded slash must survive
    hazards.load_nws(c)
    assert httpx.URL(seen[-1]).params["zone"] == ",".join(sources.NWS_ZONES)
