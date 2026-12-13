from datetime import date, datetime, timedelta, timezone

from app.domain import decision as D
from app.routers.city import arrivals_at, conflicts, salt_need
from app.routers.mgmt import TENDERS, contract_score, rule_brief, tender_risks


def test_priority_parts_sum_to_score():
    s, parts = D.priority_score({"sev": 1, "pop": 0.5, "svi": 0.2, "sla": 1, "dup": 0}, D.DEFAULT_WEIGHTS)
    assert abs(sum(parts.values()) - s) < 0.2
    assert 0 <= s <= 100
    # tek ölçüte ağırlık verilince puan o ölçüte eşit olur
    s2, _ = D.priority_score({"sev": 0.75}, {"sev": 5})
    assert s2 == 75


def test_capacity_scenario_raises_load_and_recommends():
    units = {"fen": {"teams": 2, "jobs_24h": 6}, "temizlik": {"teams": 4, "jobs_24h": 2}}
    normal = {r["unit"]: r for r in D.capacity(units, "normal")["rows"]}
    kar = D.capacity(units, "kar")
    assert {r["unit"]: r for r in kar["rows"]}["fen"]["load"] > normal["fen"]["load"]
    assert normal["fen"]["capacity_h"] == 2 * 2 * 8 * 0.75
    assert any("Fen İşleri" in r for r in kar["recommendations"])


def test_water_package_respects_budget_and_skips_renewal_on_new_network():
    dmas = [{"id": "A", "name": "A", "leak_m3_h": 100, "apparent_m3_h": 10, "pressure_bar": 5.5, "new_network": False, "inflow_m3_h": 400},
            {"id": "B", "name": "B", "leak_m3_h": 40, "apparent_m3_h": 8, "pressure_bar": 4.5, "new_network": True, "inflow_m3_h": 300}]
    out = D.water_package(dmas, 5)
    assert out["spent_m_tl"] <= 5
    assert not any(o["dma"] == "B" and o["kind"] == "hat" for o in out["options"])
    assert out["loss_pct_after"] < out["loss_pct_before"]
    paybacks = [o["payback_years"] for o in out["options"]]
    assert paybacks == sorted(paybacks)


def test_energy_led_and_shift_save_money():
    base = D.energy(40, 0, 2)
    assert abs(base["saving_m_tl"]) < 0.01
    better = D.energy(100, 40, 6)
    assert better["saving_m_tl"] > 0 and better["gwh_year"] < base["gwh_year"]
    assert D.tariff(18) > D.tariff(10) > D.tariff(2)


def test_service_stats_uses_real_rows_when_enough():
    cats = {"su_ariza": ("Su", "su", 6), "x": ("X", "yok", 6)}
    real = {"su_ariza": [(0.5, 0.5, 1.0)] * 25}
    rows = D.service_stats(cats, real)
    assert len(rows) == 1 and rows[0]["mock"] is False and rows[0]["sla_met_pct"] == 100
    assert D.service_stats(cats)[0]["mock"] is True


def test_aykome_conflicts():
    t = date(2027, 3, 1)
    works = [{"id": "1", "owner_org": "Fen", "work": "Asfalt yenileme", "road_name": "İnönü", "starts_on": t, "ends_on": t + timedelta(5)},
             {"id": "2", "owner_org": "Gaz", "work": "Hat", "road_name": "İnönü", "starts_on": t + timedelta(30), "ends_on": t + timedelta(40)},
             {"id": "3", "owner_org": "MASKİ", "work": "Hat", "road_name": "Kışla", "starts_on": t, "ends_on": t + timedelta(10)},
             {"id": "4", "owner_org": "Fiber", "work": "Kanal", "road_name": "Kışla", "starts_on": t + timedelta(5), "ends_on": t + timedelta(8)}]
    c = conflicts(works)
    assert {x["level"] for x in c} == {"crit", "warn"}
    assert salt_need(1) > salt_need(0)


def test_arrivals_deterministic_and_statuses():
    now = datetime(2026, 12, 13, 15, 0, tzinfo=timezone(timedelta(hours=3)))
    a, b = arrivals_at(now), arrivals_at(now)
    assert a == b
    assert len(a["flights"]) == 10 and len(a["buses"]) == 34
    assert any(f["landed"] for f in a["flights"]) and any(not f["landed"] for f in a["flights"])
    assert all(n["kind"] in ("ucak", "otobus") for n in a["news"])


def test_contract_score_and_rule_brief():
    assert contract_score(0.5, 0.5, 0, 0) == 100
    assert contract_score(0.9, 0.74, 22, 2) < 60
    snap = {"olaylar": [], "sikayet": {"open": 3, "late": 1, "new_24h": 2}, "su_depolari": [{"ad": "T-1", "doluluk_pct": 30, "yeter_saat": 4}],
            "kis": {"tuz_stok_t": 4000, "kac_gece_yeter": 18, "tuzlama_yolda": 5, "tuzlama_toplam": 14},
            "yol": {"acil_tamirat": [], "kazi_cakismasi": []}, "memnuniyet_en_dusuk": [], "butce_uyarilari": ["a", "b"]}
    txt = rule_brief(snap)
    assert "T-1 %30" in txt and "4000 ton" in txt


def test_tender_risks():
    assert tender_risks(34, 2, 33.9, "Açık ihale") == ["2 veya daha az teklif: rekabet zayıf",
                                                       "en düşük teklif yaklaşık maliyete çok yakın (%100)"]
    assert tender_risks(46, 6, 39.8, "Açık ihale") == []
    assert any("aşırı düşük" in r for r in tender_risks(100, 5, 50, "Açık ihale"))
    assert any("pazarlık" in r for r in tender_risks(12, 3, 9.4, "Pazarlık (21/b)"))
    assert len(TENDERS) == 8


def test_external_parsers_and_merge():
    from app.integrations import external as X
    from app.routers.city import merge_live_flights
    st = X.parse_states({"states": [["4b1805", "THY2NE  ", "Turkey", 1, 1, 38.12, 38.42, 900, False, 80, 250, -4, None, 920, "1234", False, 0],
                                    ["abc", None, "X", 1, 1, None, None, 0, False, 0, 0, 0, None, None, None, False, 0]]})
    assert len(st) == 1 and st[0]["callsign"] == "THY2NE" and st[0]["speed_kmh"] == 288
    st[0]["approach"] = X.approach_status(st[0])
    assert st[0]["approach"].startswith("Malatya'ya iniş")
    f = X.parse_firms("latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight\n"
                      "38.2,38.6,330,0.4,0.4,2026-12-13,1042,N,n,2.0NRT,290,5.5,D\n")
    assert f[0]["frp_mw"] == 5.5 and f[0]["acq"] == "2026-12-13 10:42 UTC"
    e = X.parse_eonet({"events": [{"id": "E1", "title": "Fire", "categories": [{"title": "Wildfires"}], "link": "l",
                                   "geometry": [{"type": "Point", "date": "d", "coordinates": [38.0, 38.0]}]}]})
    assert e[0]["category"] == "Wildfires"
    q = X.parse_usgs({"features": [{"id": "us1", "properties": {"time": 1765600000000, "mag": 3.1, "place": "Malatya"},
                                    "geometry": {"coordinates": [38.3, 38.3, 7]}}]})
    assert q[0]["id"] == "usgs-us1" and q[0]["depth_km"] == 7
    out = merge_live_flights({"flights": [], "news": [], "source": ""}, {"mock": False, "status": "ok", "items": st},
                             {"status": "ok", "items": [{"callsign": "THY2NE", "from_icao": "LTFM", "arrived_at": "2026-12-13T10:00:00+00:00"}]})
    assert out["flights_live"] and out["flights"][0]["eta"] == "13:00" and out["news"][0]["live"]
