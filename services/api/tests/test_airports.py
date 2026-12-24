from app.integrations import airports as A

JFK = {"code": "JFK", "lon": -73.7787, "lat": 40.6399}
LGA = {"code": "LGA", "lon": -73.8726, "lat": 40.7772}
FAA = """<AIRPORT_STATUS_INFORMATION><Update_Time>Tue Dec 22 04:56:10 2026 GMT</Update_Time>
<Delay_type><Name>Ground Stop Programs</Name><Ground_Stop_List><Program><ARPT>JFK</ARPT><Reason>snow or ice</Reason><End_Time>9:45 pm EST</End_Time></Program></Ground_Stop_List></Delay_type>
<Delay_type><Name>Ground Delay Programs</Name><Ground_Delay_List><Ground_Delay><ARPT>LGA</ARPT><Reason>wind</Reason><Avg>31 minutes</Avg><Max>2 hours</Max></Ground_Delay></Ground_Delay_List></Delay_type>
<Delay_type><Name>General Arrival/Departure Delay Info</Name><Arrival_Departure_Delay_List><Delay><ARPT>LGA</ARPT><Reason>volume</Reason><Arrival_Departure Type="Departure"><Min>16 minutes</Min><Max>30 minutes</Max><Trend>Increasing</Trend></Arrival_Departure></Delay></Arrival_Departure_Delay_List></Delay_type>
</AIRPORT_STATUS_INFORMATION>"""


def plane(**k):
    return {"lon": -73.70, "lat": 40.60, "on_ground": False, "alt_ft": 2000, "heading": 304, "rate_fpm": -800, **k}


def test_faa_events_by_airport():
    d = A.parse_faa(FAA)
    assert d["updated"].startswith("Tue Dec 22")
    assert d["airports"]["JFK"] == [{"reason": "snow or ice", "type": "ground_stop", "until": "9:45 pm EST"}]
    assert [e["type"] for e in d["airports"]["LGA"]] == ["ground_delay", "departure_delay"]


def test_phase_from_position_and_course():
    assert A.phase(plane(), [LGA, JFK])[0:2] == ("arriving", JFK)
    assert A.phase(plane(heading=124, rate_fpm=1500), [LGA, JFK])[0:2] == ("departing", JFK)
    assert A.phase(plane(alt_ft=30000), [LGA, JFK])[0] is None          # overflying
    assert A.phase(plane(heading=124), [LGA, JFK])[0] is None           # descending away from both
    assert A.phase({**plane(), "on_ground": True, "lon": JFK["lon"], "lat": JFK["lat"]}, [LGA, JFK])[0:2] == ("ground", JFK)


def test_aircraft_units_and_old_positions(monkeypatch):
    monkeypatch.setattr(A, "AREA", (-74.0, 40.45, -73.05, 41.0))
    ac = {"hex": "a1", "flight": "JBU12  ", "r": "N1", "t": "A320", "lat": 40.6, "lon": -73.7, "alt_baro": 1000, "gs": 100, "track": 10.4, "baro_rate": -640, "seen_pos": 1}
    out = A.parse_aircraft({"ac": [ac, {**ac, "seen_pos": 90}, {**ac, "lon": -75}, {**ac, "hex": "b2", "flight": "", "alt_baro": "ground"}]})
    assert [(a["callsign"], a["alt_m"], a["speed_kmh"], a["heading"]) for a in out] == [("JBU12", 305, 185, 10), ("N1", 0, 185, 10)]
