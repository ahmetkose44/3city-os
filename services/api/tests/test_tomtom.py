"""TomTom çözücüleri ve birleştirme hesapları (ağ ve veritabanı gerekmez)."""
import base64

from app.traffic.tomtom import datex, flowpb, fuse, mvt, openlr
from app.traffic.tomtom.wire import enc, enc_varint, zigzag


def test_openlr_whitepaper_example():
    # OpenLR Whitepaper 1.5, ikili çizgi konumu örneği (Lüksemburg)
    loc = openlr.decode("CwRbWyNG9RpsCQCb/jsbtAT/6/+jK1lE")
    assert len(loc.points) == 3
    p0, p1, p2 = loc.points
    assert abs(p0.lon - 6.12683) < 2e-5 and abs(p0.lat - 49.60852) < 2e-5
    assert abs(p1.lon - 6.12838) < 2e-5 and abs(p1.lat - 49.60399) < 2e-5
    assert abs(p2.lon - 6.12817) < 2e-5 and abs(p2.lat - 49.60305) < 2e-5
    assert p0.frc == 3 and p0.dnp_m > 500
    assert 0.25 < loc.pos_offset < 0.29 and loc.neg_offset == 0


def _speed(avg=None, tt=None, conf=None, rel=None, cond=None):
    b = b""
    if avg is not None:
        b += enc(1, avg)
    if tt is not None:
        b += enc(2, tt)
    if conf is not None:
        b += enc(3, conf)
    if rel is not None:
        b += enc(4, float(rel))
    if cond is not None:
        b += enc(5, cond)
    return b


def test_flow_group_gers_prediction_and_sections():
    gers_hi, gers_lo = 0x08F2A1B2C3D4E5F6, 0x0123456789ABCDEF
    seg_ids = enc(1, 2) + enc(2, enc(1, gers_lo) + enc(5, gers_hi) + enc(2, True))
    osm_ids = enc(1, 1) + enc(2, enc(1, 123456789))
    loc1 = enc(3, 420) + enc(4, seg_ids)
    loc2 = enc(2, base64.b64decode("CwRbWyNG9RpsCQCb/jsbtAT/6/+jK1lE")) + enc(3, 600) + enc(4, osm_ids)
    flow = enc(1, loc1) + enc(2, _speed(avg=32, tt=47, conf=88, rel=0.55, cond=3))
    pred = (enc(1, loc2) + enc(2, enc(1, 0) + enc(2, _speed(avg=40, rel=0.8, conf=70)))
            + enc(2, enc(1, 15) + enc(2, _speed(avg=20, rel=0.4, conf=60))) + enc(4, 25))
    sect = enc(1, enc(3, 1000)) + enc(2, enc(1, 30) + enc(2, enc(1, 0) + enc(2, _speed(avg=50, rel=1.0)))
                                      + enc(2, enc(1, 500) + enc(2, _speed(avg=10, rel=0.2)) + enc(3, True)))
    meta = enc(1, 1797800000) + enc(3, 12) + enc(4, "TUR-2026.12")
    data = enc(1, meta) + enc(2, flow) + enc(3, pred) + enc(4, sect)
    m, recs = flowpb.parse(data)
    assert m["created_utc_s"] == 1797800000 and m["format_version"] == 12
    r1, r2, r3 = recs
    assert r1.refs[0].type == "gers_id" and r1.refs[0].backwards
    assert r1.refs[0].gers_hex == "08f2a1b2c3d4e5f60123456789abcdef"
    assert r1.speeds[0].speed_kmh == 32 and r1.speeds[0].confidence == 0.88 and abs(r1.speeds[0].rel_speed - 0.55) < 1e-3
    assert r1.speeds[0].condition == "yogun"
    assert r2.openlr and r2.refs[0].type == "osm_way_id" and r2.refs[0].id == 123456789
    assert [s.minutes_ahead for s in r2.speeds] == [0, 15] and r2.speeds[1].rel_speed == 0.4
    assert r2.time_to_usual_min == 25
    s = r3.speeds[0]
    assert s.minutes_ahead == 30 and s.closure
    # 500 m @50 + 500 m @10 → 36 + 180 = 216 sn → harmonik ortalama 16,7 km/sa
    assert abs(s.speed_kmh - 16.7) < 0.1 and abs(s.rel_speed - 0.6) < 1e-3


def test_datex_travel_time_value():
    lr = "CwRbWyNG9RpsCQCb/jsbtAT/6/+jK1lE"
    xml = f"""<?xml version="1.0"?>
<d2LogicalModel xmlns="http://datex2.eu/schema/1_0/1_0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
 <payloadPublication xsi:type="ElaboratedDataPublication">
  <publicationTime>2026-12-21T06:00:00Z</publicationTime>
  <elaboratedData id="E1"><forecast>false</forecast>
   <basicDataValue xsi:type="TravelTimeValue">
    <supplierCalculatedDataQuality>0.9</supplierCalculatedDataQuality>
    <time>2026-12-21T06:00:00Z</time>
    <affectedLocation xsi:type="Linear"><locationExtension><openlr><binary>{lr}</binary></openlr></locationExtension></affectedLocation>
    <travelTime>90</travelTime><freeFlowSpeed>50</freeFlowSpeed><freeFlowTravelTime>45</freeFlowTravelTime>
    <travelTimeValueExtension><averageSpeed>25</averageSpeed></travelTimeValueExtension>
   </basicDataValue></elaboratedData>
  <elaboratedData id="E2"><forecast>true</forecast>
   <basicDataValue xsi:type="TravelTimeValue"><accuracy>70</accuracy><time>2026-12-21T06:15:00Z</time>
    <travelTime>60</travelTime><freeFlowTravelTime>45</freeFlowTravelTime>
    <travelTimeValueExtension><roadClosure/></travelTimeValueExtension>
   </basicDataValue></elaboratedData>
 </payloadPublication></d2LogicalModel>""".encode()
    a, b = datex.parse(xml)
    assert a["id"] == "E1" and a["openlr"] and a["free_flow_kmh"] == 50
    assert a["speed"].speed_kmh == 25 and a["speed"].rel_speed == 0.5 and a["speed"].confidence == 0.9
    assert b["speed"].minutes_ahead == 15 and b["speed"].closure and b["speed"].confidence == 0.7
    assert abs(b["speed"].rel_speed - 0.75) < 1e-3


def _mvt_tile():
    def cmd(c, n):
        return (n << 3) | c
    geom = [cmd(1, 1), zigzag_enc(100), zigzag_enc(200), cmd(2, 2), zigzag_enc(1000), 0, zigzag_enc(0), zigzag_enc(500)]
    packed = b"".join(enc_varint(v) for v in geom)
    tags = b"".join(enc_varint(v) for v in [0, 0, 1, 1])
    feat = enc(2, tags) + enc(3, 2) + enc(4, packed)
    layer = (enc(15, 2) + enc(1, "Traffic flow") + enc(2, feat) + enc(3, "relative_speed") + enc(3, "road_category")
             + enc(4, enc(3, b"\x00\x00\x00\x00\x00\x00\xe0\x3f")) + enc(4, enc(1, "primary")) + enc(5, 4096))
    return enc(3, layer)


def zigzag_enc(n):
    return (n << 1) ^ (n >> 63)


def test_mvt_decode_and_tiles():
    z, (x, y) = 13, mvt.lonlat_to_tile(38.31, 38.35, 13)
    feats = mvt.decode(_mvt_tile(), z, x, y, "Traffic flow")
    assert len(feats) == 1
    f = feats[0]
    assert f["props"] == {"relative_speed": 0.5, "road_category": "primary"}
    pts = f["lines"][0]
    assert len(pts) == 3
    w, s, e, n = mvt.tile_bounds(z, x, y)
    assert w <= pts[0][0] <= e and s <= pts[0][1] <= n
    assert pts[1][0] > pts[0][0] and pts[2][1] < pts[1][1]   # doğuya, sonra güneye (y aşağı artar)
    assert fuse.rel_from_tile(f["props"]) == (0.5, False)
    assert fuse.rel_from_tile({"traffic_level": 0.3, "road_closure": True}) == (0.3, True)
    tiles = mvt.tiles_for_bbox((38.22, 38.30, 38.42, 38.40), 13)
    assert 10 <= len(tiles) <= 30
    assert zigzag(zigzag_enc(-7)) == -7


def test_fuse_and_budget():
    assert fuse.x_from_rel(1.0) == 0
    assert abs(fuse.x_from_rel(0.5) - 1.0) < 1e-9                         # serbest akışın yarısı ≈ kapasite
    assert 0.78 < fuse.x_from_rel(0.7) < 0.84
    assert fuse.x_from_rel(0.01) == 1.6                                    # üst sınır
    assert fuse.x_from_rel(0.8, closure=True) == 2.0
    # akıcı yolda (r ≥ 0.9) yüksek profil 0.75'e çekilir, düşük profil korunur
    assert abs(fuse.fuse_x(0.95, 0.95, 1.0) - 0.75) < 1e-9
    assert abs(fuse.fuse_x(0.3, 0.95, 1.0) - 0.3) < 1e-9
    # yavaşlamada güven arttıkça TomTom ağır basar
    lo, hi = fuse.fuse_x(0.4, 0.5, 0.2), fuse.fuse_x(0.4, 0.5, 0.9)
    assert 0.4 < lo < hi <= 1.6
    assert fuse.fuse_x(0.5, None, None) == 0.5
    # 20 karo, 60 bin bütçe → 20·30·86400/60000 = 864 sn
    assert fuse.poll_interval_s(20, 60000) == 864
    assert fuse.poll_interval_s(1, 2200) == 1179
    assert fuse.poll_interval_s(2, 10**9) == 300


def test_edge_time_uses_observed_speed():
    from app.traffic.model import Edge
    e = Edge(1, "a", "b", "primary", "X", 500.0, 2600, 50, flow=2600 * 0.9, junction=True)
    model_t = e.time()
    e.obs_kmh = 15.0
    from app.traffic.model import junction_delay
    assert abs(e.time() - 500 / (15 / 3.6) - junction_delay(e.x(), e.cap)) < 1e-6   # ölçülen süre + kavşak bekleme
    assert e.time() > model_t
    assert e.time(300) > e.time()                           # eklenen akış süreyi yine artırır


def test_orbis_falls_back_to_legacy_on_403(monkeypatch):
    import httpx
    from app.traffic.tomtom import client
    calls = []

    def fake_get(path, params):
        calls.append(path)
        if path.startswith("/maps/orbis"):
            raise httpx.HTTPStatusError("yasak", request=httpx.Request("GET", "http://x" + path),
                                        response=httpx.Response(403))
        return httpx.Response(200, json={"routes": [{"summary": {"travelTimeInSeconds": 300}}]})
    monkeypatch.setattr(client, "_get", fake_get)
    monkeypatch.setattr(client.config, "TOMTOM_API_FAMILY", "orbis")
    client._legacy_only.clear()
    assert client.route((38.3, 38.35), (38.31, 38.36))["travelTimeInSeconds"] == 300
    assert client.route((38.3, 38.35), (38.31, 38.36))["travelTimeInSeconds"] == 300
    assert [c.split("/")[1] for c in calls] == ["maps", "routing", "routing"]   # Orbis bir kez denendi


def test_redact_keys_everywhere(monkeypatch):
    import logging
    from app.redact import RedactFilter, redact
    monkeypatch.setenv("TOMTOM_API_KEY", "AbCdEf123456SECRET")
    monkeypatch.setenv("FIRMS_API_KEY", "firmsmapkey987")
    err = ("Client error '403 Forbidden' for url 'https://api.tomtom.com/traffic/services/4/flowSegmentData/relative0/10/"
           "json?key=AbCdEf123456SECRET&point=38.35,38.31&unit=kmph'")
    out = redact(err)
    assert "AbCdEf123456SECRET" not in out and "key=***" in out and "point=38.35" in out
    assert "firmsmapkey987" not in redact("https://firms.modaps.eosdis.nasa.gov/api/area/csv/firmsmapkey987/VIIRS/1")
    assert "zzz999" not in redact("GET /x?access_token=zzz999&b=1") and "b=1" in redact("GET /x?access_token=zzz999&b=1")
    assert "tok123" not in redact("{'Authorization': 'Bearer tok123'}")
    assert "AbCdEf123456SECRET" not in redact("headers: TomTom-Api-Key: AbCdEf123456SECRET")
    assert redact(None) is None
    rec = logging.LogRecord("httpx", logging.INFO, __file__, 1, 'HTTP Request: GET %s "200 OK"',
                            ("https://api.tomtom.com/x?key=AbCdEf123456SECRET",), None)
    RedactFilter().filter(rec)
    assert "AbCdEf123456SECRET" not in rec.getMessage()


def test_incidents_fall_back_on_400_and_routing_not_entitled(monkeypatch):
    import httpx
    import pytest
    from app.traffic.tomtom import client

    def resp(code, path, body=None):
        if code >= 400:
            raise httpx.HTTPStatusError("x", request=httpx.Request("GET", "http://x" + path), response=httpx.Response(code))
        return httpx.Response(code, json=body or {})

    def fake_get(path, params):
        if "orbis/traffic/incidents" in path:
            return resp(400, path)                    # Attributes başlığı ister
        if "incidentDetails" in path:
            return resp(200, path, {"incidents": [{"type": "Feature", "properties": {"id": "a"}}]})
        if "calculateRoute" in path:
            return resp(403, path)                    # güzergâh yetkisi yok (Orbis ve v1)
        raise AssertionError(path)
    monkeypatch.setattr(client, "_get", fake_get)
    monkeypatch.setattr(client.config, "TOMTOM_API_FAMILY", "orbis")
    client._legacy_only.clear()
    client._not_entitled.clear()
    assert len(client.incidents((38.0, 38.2, 38.6, 38.5))) == 1
    assert "incidents" in client._legacy_only
    with pytest.raises(client.NotEntitled):
        client.route((38.3, 38.35), (38.31, 38.36))
    with pytest.raises(client.NotEntitled):          # ikinci kez istek bile atılmaz
        client.route((38.3, 38.35), (38.31, 38.36))


def test_success_clears_old_error(monkeypatch):
    """Yedek uç çalışınca eski hata satırı silinir; hata olursa yazılır."""
    from app.traffic.tomtom import client, worker

    class R:
        def fetchall(self): return []
        def fetchone(self): return None

    class Conn:
        def __init__(self): self.sql = []
        def execute(self, q, p=None):
            self.sql.append(q)
            return R()

    calls = []
    monkeypatch.setattr(client, "take", lambda conn, product, n=1: True)
    monkeypatch.setattr(client, "note_ok", lambda conn, product: calls.append(("ok", product)))
    monkeypatch.setattr(client, "note_error", lambda conn, product, msg: calls.append(("err", product)))

    def boom(bbox):
        raise RuntimeError("400")
    monkeypatch.setattr(client, "incidents", boom)
    worker.poll_incidents(Conn())
    monkeypatch.setattr(client, "incidents", lambda bbox: [])
    worker.poll_incidents(Conn())
    assert calls == [("err", "incidents"), ("ok", "incidents")]


def test_calibration_fit_recovers_factors():
    """Model birincil yollarda 1,6 kat hızlı, kavşak başına 25 sn eksik: biriken ölçümle bulunur."""
    from app.traffic import calibrate
    true_f, true_d = {"primary": 1.6, "secondary": 1.2}, 25.0
    samples = []
    for i in range(12):
        ff = {"primary": 200.0 + 30 * i, "secondary": 120.0 + 17 * (i % 5)}
        nj = 3 + i % 4
        tt = sum(true_f[c] * t for c, t in ff.items()) + true_d * nj
        samples.append({"ff_by_class": ff, "n_junctions": nj, "tomtom_ff_s": tt, "model_len_m": 5000, "length_m": 5100,
                        "corridor": f"K{i}"})
    samples.append({"ff_by_class": {"primary": 100.0}, "n_junctions": 1, "tomtom_ff_s": 900,
                    "model_len_m": 2000, "length_m": 7400})          # yol tutmuyor: dışarıda
    r = calibrate.fit(samples)
    assert r["n_samples"] == 12 and r["n_mismatch"] == 1
    assert abs(r["factors"]["primary"] - 1.6) < 0.2 and abs(r["factors"]["secondary"] - 1.2) < 0.3
    assert abs(r["junction_delay_s"] - 25) < 8
    assert r["mape_after"] < 3 < r["mape_before"]


def test_calibration_single_sample_is_damped():
    from app.traffic import calibrate
    r = calibrate.fit([{"ff_by_class": {"primary": 300.0}, "n_junctions": 2, "tomtom_ff_s": 900,
                        "model_len_m": 5000, "length_m": 5000}])
    assert 1.0 < r["factors"]["primary"] < 3.0 and r["n_samples"] == 1


def test_migrate_pending_skips_baseline():
    from app import migrate
    files = ["/x/001_a.sql", "/x/014_b.sql", "/x/015_c.sql", "/x/016_d.sql"]
    assert [f[-9:] for f in migrate.pending({"015_c.sql"}, files)] == ["016_d.sql"]


def test_calibration_repeated_corridors_use_common_factor():
    from app.traffic import calibrate
    base = [{"ff_by_class": {"primary": 300.0, "secondary": 100.0}, "n_junctions": 5, "tomtom_ff_s": 700,
             "model_len_m": 6000, "length_m": 6100, "corridor": "A"},
            {"ff_by_class": {"primary": 200.0, "secondary": 250.0}, "n_junctions": 8, "tomtom_ff_s": 800,
             "model_len_m": 7000, "length_m": 7100, "corridor": "B"}]
    r = calibrate.fit(base * 6)
    assert r["mode"] == "ortak çarpan" and r["factors"]["primary"] == r["factors"]["secondary"]
