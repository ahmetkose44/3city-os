import time

from app.intake import open311, security


def test_normalize_open311_with_code_and_address(monkeypatch):
    monkeypatch.setenv("INTAKE_CODE_MAP", "1201:su_ariza")
    n = open311.normalize({"service_request_id": "A-1", "service_code": "1201", "description": "Boru patladı",
                           "address": "Hidayet Mahallesi 12. Sokak", "requested_datetime": "2026-12-13T07:00:00+03:00"},
                          "alo153")
    assert n.category == "su_ariza" and n.channel == "alo153" and n.neighborhood == "Hidayet"
    assert n.priority == 3  # "patladı" acil sayılır
    assert n.created_at.utcoffset().total_seconds() == 3 * 3600 and n.status == "received"


def test_normalize_guesses_category_and_drops_out_of_area_coords():
    n = open311.normalize({"service_request_id": "B-2", "description": "Çöp KONTEYNERİ dolu", "lat": 41.0, "long": 29.0,
                           "status": "closed"}, "beyaz_masa")
    assert n.category == "temizlik" and n.lon is None and n.status == "resolved" and n.channel == "beyaz_masa"
    assert open311.normalize({"id": "C", "description": "Bilgi almak istiyorum"}, "x").category == "diger"


def test_normalize_rejects_missing_id():
    try:
        open311.normalize({"description": "su yok"}, "alo153")
        assert False
    except open311.InvalidRequest:
        pass


def test_signature(monkeypatch):
    monkeypatch.setenv("INTAKE_SECRETS", "alo153=gizli")
    body, ts = b'{"a":1}', str(int(time.time()))
    good = security.sign("gizli", ts, body)
    assert security.verify("alo153", ts, good, body) is None
    assert security.verify("alo153", ts, good, b'{"a":2}')            # gövde değişti
    assert security.verify("alo153", str(int(time.time()) - 900), security.sign("gizli", str(int(time.time()) - 900), body), body)
    assert security.verify("beyaz_masa", ts, good, body)                # anahtarı tanımsız kaynak
