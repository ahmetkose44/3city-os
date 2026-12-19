from datetime import datetime, timezone

import pytest

from app import audit
from app.domain import air, emergency, quake, traffic, water


def test_hki_bands():
    assert air.hki_pm10(30)["label"] == "İyi"
    assert air.hki_pm10(50)["label"] == "İyi"
    assert air.hki_pm10(51)["label"] == "Orta"
    assert air.hki_pm10(300)["label"] == "Sağlıksız"
    assert air.hki_pm10(900)["label"] == "Tehlikeli"


def test_los():
    assert [traffic.los(d) for d in (5, 15, 30, 50, 70, 100)] == list("ABCDEF")


def test_favad_reduces_leak():
    assert water.favad_leak(100, 5, 5) == pytest.approx(100)
    assert water.favad_leak(100, 5, 4) == pytest.approx(100 * (4 / 5) ** 1.15)


def test_pressure_scenario_feasibility():
    ok = water.pressure_scenario(100, 5.0, 3.5, 0.5, 12)
    assert ok["feasible"] and ok["saved_m3_year"] > 0
    bad = water.pressure_scenario(100, 5.0, 2.3, 0.5, 12)
    assert not bad["feasible"]


def test_night_balance():
    b = water.night_balance(mnf_m3_h=120, connections=10000, inflow_m3_day=9000)
    assert b.legit_night_m3_h == pytest.approx(17)
    assert b.leak_m3_h == pytest.approx(103)
    assert 0 < b.nrw_pct < 100


def test_coverage_and_dispatch():
    st = [{"id": "S1", "lon": 38.31, "lat": 38.35}]
    areas = [{"id": "near", "lon": 38.315, "lat": 38.352, "population": 1000},
             {"id": "far", "lon": 38.60, "lat": 38.50, "population": 500}]
    cov = emergency.coverage(st, areas)
    assert cov["population_covered"] == 1000 and cov["uncovered"][0]["id"] == "far"
    best = emergency.best_new_station(st, areas, [{"id": "c", "lon": 38.60, "lat": 38.50}])
    assert best["gain"] == 500
    assert emergency.nearest_station(st, 38.32, 38.36)["eta_min"] < 8


def test_quake_monotonic_in_magnitude():
    nb = [{"id": "n", "name": "N", "lon": 38.3, "lat": 38.35, "units": {"A": 100, "B": 100, "C": 100, "D": 100}}]
    small = quake.run(5.5, "malatya", nb)
    big = quake.run(7.5, "malatya", nb)
    assert big["heavy_damage_units"] > small["heavy_damage_units"]
    with pytest.raises(ValueError):
        quake.run(9.5, "malatya", nb)


def test_audit_chain_detects_tampering():
    rows, prev = [], audit.GENESIS
    for i in range(1, 4):
        ts = datetime(2026, 12, 13, 1, i, tzinfo=timezone.utc)
        h = audit.compute_hash(prev, i, ts, "u", "malatya-bb", "x", {"i": i})
        rows.append({"seq": i, "ts": ts, "actor": "u", "tenant_id": "malatya-bb", "action": "x", "payload": {"i": i},
                     "prev_hash": prev, "hash": h})
        prev = h
    assert audit.verify(rows)["ok"]
    rows[1]["payload"] = {"i": 99}
    res = audit.verify(rows)
    assert not res["ok"] and res["broken_at"] == 2
