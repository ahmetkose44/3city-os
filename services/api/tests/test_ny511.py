from datetime import datetime, timezone

import httpx

from app.integrations import ny511 as N

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def at(hours):
    return {"time": int((NOW.timestamp() + hours * 3600) * 1000), "utcOffset": -18000000, "timeZoneId": "America/New_York"}


def event(id="NY-1", code="accident", lon=-73.55, lat=40.79, start=-1, **detail):
    """Shaped after the published schema (CARSEvent)."""
    return {"event-id": id, "headline": {"category": "accidentsAndIncidents", "code": code}, "update-time": at(-0.5), "category": "CURRENT",
            "geometry": {"type": "Point", "coordinates": [lon, lat]}, "full-report-texts": [{"description": "Crash on I-495  at Exit 40", "report-medium": "CURRENT"}],
            "details": [{"access": "PUBLIC_DOMAIN", "duration-was-specified": False, "start-time": at(start), "end-time": at(5),
                         "lanes": [{"lanes-type": "THROUGH_LANES", "total-affected": 1, "total-original": 3}],
                         "locations": [{"location-type": "LinkLocation", "route-designator": "I-495", "link-alignment": "EASTBOUND"}], **detail}]}


def tomtom(category=1, lon=-73.5505, lat=40.7902, line=None):
    return N.from_tomtom([{"id": "x", "category": category, "from_name": "Exit 39", "to_name": "Exit 41", "start_time": None, "end_time": None,
                           "seen_at": NOW, "lon": lon, "lat": lat, "line": line or [[lon, lat]]}])


def parse(monkeypatch, *rows, kind="incident"):
    monkeypatch.setattr(N, "AREA", (-73.77, 40.54, -73.42, 40.92))
    return N.parse(list(rows), kind, NOW)


def test_parse_keeps_current_public_events_in_the_area(monkeypatch):
    shift = {"scheduleOccurrences": [{"startTime": at(8), "endTime": at(12)}]}
    [e] = parse(monkeypatch, event(), event("2", lat=42.6), event("3", start=9), event("4", access="ORIGINATING_AGENCY"), event("5", **shift))
    assert (e["kind"], e["road"], e["direction"], e["text"], e["lanes"]) == ("crash", "I-495", "Eastbound", "Crash on I-495 at Exit 40", "1 of 3 lanes affected")
    assert e["updated"] == "2026-12-22T11:30:00+00:00" and e["end"] is None       # no end was given, so none is claimed
    assert parse(monkeypatch, event(code="disabled-vehicle"))[0]["kind"] == "incident"


def test_same_event_from_both_sources_is_shown_once(monkeypatch):
    state = parse(monkeypatch, event())
    [e] = N.merge(state, tomtom())
    assert e["source"] == "511NY" and e["also"] == ["TomTom"]
    assert len(N.merge(state, tomtom(lat=40.80))) == 2                                  # a kilometre away
    assert len(N.merge(state, tomtom(category=9))) == 2                                 # roadwork next to a crash
    assert len(N.merge(state, tomtom(lon=-73.56, line=[[-73.57, 40.79], [-73.54, 40.79]]))) == 1   # long closed stretch passing the point
    assert N.from_tomtom([]) == [] and tomtom(category=6) == []                         # congestion is not an event


def test_password_goes_in_the_header_and_refusal_is_reported(monkeypatch):
    monkeypatch.setattr(N.config, "NY511_USER", "me")
    monkeypatch.setattr(N.config, "NY511_PASSWORD", "secret")
    asked = []

    def answer(req):
        asked.append(req)
        return httpx.Response(401)
    r = N.Feed("511ny", N._load, 60, 1800, "").get(httpx.Client(transport=httpx.MockTransport(answer)))
    assert r["status"] == "unavailable" and r["error"] == "HTTP 401" and "secret" not in str(r)
    assert asked[0].headers["authorization"].startswith("Basic ") and "secret" not in str(asked[0].url)
