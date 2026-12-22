"""Akıllı yönlendirme hesapları: atama, yayılma denetimi, sinyal bölüşümü, tahmin."""
import pytest

from app.traffic.model import Edge, Graph, alternatives, blended_forecast, bpr_time, evaluate_shift, green_split, \
    holt_forecast, load_ratio, msa_assign

CAP = {"primary": 2600, "residential": 600, "secondary": 1800}
VF = {"primary": 50, "residential": 30, "secondary": 50}


def road(g, rid, u, v, cls, length=500, flow=0.0, sens=None, name=None):
    for a, b in ((u, v), (v, u)):
        g.add(Edge(rid, a, b, cls, name or f"{cls}-{rid}", length, CAP[cls], VF[cls], sens, flow))


def net(res_flow=100.0, art_flow=600.0):
    """O ─(koridor, sıkışık)─ J ─ D; kuzeyde ana yol alternatifi (A1-A2), güneyde mahalle içi kestirme (R)."""
    g = Graph()
    road(g, 1, "O", "J", "primary", 600, flow=3300, name="Koridor")
    road(g, 2, "J", "D", "primary", 600, flow=3100, name="Koridor")
    road(g, 3, "O", "A1", "secondary", 500, flow=art_flow, name="Kuzey Bulvarı")
    road(g, 4, "A1", "A2", "secondary", 700, flow=art_flow, name="Kuzey Bulvarı")
    road(g, 5, "A2", "D", "secondary", 500, flow=art_flow, name="Kuzey Bulvarı")
    road(g, 6, "O", "R", "residential", 300, flow=res_flow, sens="mahalle", name="Okul Sokağı")
    road(g, 7, "R", "D", "residential", 300, flow=res_flow, sens="okul", name="Okul Sokağı")
    return g


def test_bpr_and_load_ratio():
    assert bpr_time(60, 0, 1000) == 60
    assert bpr_time(60, 1000, 1000) == pytest.approx(69)            # v/c=1 → %15 artış
    assert load_ratio(900, 1800) == 0.5
    assert load_ratio(600, 1800, occupancy=0.6) == 1.2                # akış çökmüş ama doluluk yüksek → sıkışık


def test_msa_splits_equal_parallel_paths_evenly():
    g = Graph()
    road(g, 1, "A", "B", "secondary", 1000)
    road(g, 2, "A", "C", "secondary", 500)
    road(g, 3, "C", "B", "secondary", 500)
    y = msa_assign(g, [[("A", "B")], [("A", "C"), ("C", "B")]], 2000, iters=30)
    assert sum(y) == pytest.approx(2000)
    assert y[0] == pytest.approx(1000, rel=0.15)


def test_alternatives_avoid_congested_edge():
    g = net()
    paths = alternatives(g, "O", "D", avoid={("O", "J")}, k=3)
    assert paths and all(("O", "J") not in p for p in paths)
    assert len(paths) == 2                                            # kuzey bulvarı ve mahalle içi kestirme


def test_spillover_rejects_school_street_accepts_arterial():
    g = net()
    corridor = [("O", "J"), ("J", "D")]
    paths = alternatives(g, "O", "D", avoid={("O", "J")}, k=3)
    school = next(p for p in paths if ("O", "R") in p)
    arterial = next(p for p in paths if ("O", "A1") in p)
    bad = evaluate_shift(g, corridor, [school], through=1250, shift=0.3)
    assert not bad.ok
    assert any(v["sensitive"] in ("okul", "mahalle") and v["limit"] == 0.70 for v in bad.violations)
    good = evaluate_shift(g, corridor, [arterial], through=1250, shift=0.3)
    assert good.ok and good.saving_veh_h > 0
    assert good.corridor_x_after < good.corridor_x_before


def test_spillover_rejects_when_receiving_arterial_would_overflow():
    g = net(art_flow=1400)                                            # kuzey bulvarı zaten %78 dolu
    corridor = [("O", "J"), ("J", "D")]
    arterial = next(p for p in alternatives(g, "O", "D", avoid={("O", "J")}) if ("O", "A1") in p)
    r = evaluate_shift(g, corridor, [arterial], through=1250, shift=0.3)
    assert not r.ok and all(v["limit"] == 0.85 for v in r.violations)


def test_green_split_follows_demand_and_keeps_cycle():
    sp = green_split([{"flow": 1500, "sat": 1800}, {"flow": 500, "sat": 1800}], cycle=90, lost=12)
    assert sp[0]["green_new"] > sp[0]["green_now"] > sp[1]["green_new"]
    assert sum(a["green_new"] for a in sp) == 78
    assert sp[0]["delay_new"] < sp[0]["delay_now"]


def test_forecast_follows_trend():
    up = [0.5, 0.55, 0.6, 0.65, 0.7, 0.75]
    f = holt_forecast(up, [1, 3])
    assert f[3] > f[1] > 0.7
    b = blended_forecast(up, 5, now_hour=7.0)
    assert set(b) == {5, 15, 30} and b[15] > 0.7                      # sabah zirvesine doğru artış


def test_junction_delay_grows_sharply_past_capacity():
    from app.traffic.model import junction_delay
    d = [junction_delay(x, 1800) for x in (0.3, 0.8, 1.0, 1.2)]
    assert d[0] < d[1] < d[2] < d[3]
    assert d[3] - d[2] > 3 * (d[1] - d[0])          # kapasite üstünde kuyruk birikir


def test_congested_junction_makes_detour_worthwhile():
    g = net()
    for k in (("O", "J"),):
        g.edges[k].junction = True                    # darboğaz kavşak
    g.edges[("O", "J")].flow = 3000                   # x ≈ 1.15
    corridor = [("O", "J"), ("J", "D")]
    arterial = next(p for p in alternatives(g, "O", "D", avoid={("O", "J")}) if ("O", "A1") in p)
    r = evaluate_shift(g, corridor, [arterial], through=1500, shift=0.2)
    assert r.ok and r.saving_veh_h > 5 and r.per_vehicle_min > 0


def test_neighbourhood_street_cannot_absorb_large_through_flow_even_below_ratio_limit():
    g = net(res_flow=20)                               # boş sokak: oran sınırı tek başına durdurmaz
    g.edges[("O", "R")].cap = g.edges[("R", "O")].cap = 1200
    corridor = [("O", "J"), ("J", "D")]
    school = next(p for p in alternatives(g, "O", "D", avoid={("O", "J")}) if ("O", "R") in p)
    r = evaluate_shift(g, corridor, [school], through=1250, shift=0.3)   # +375 PCU/sa
    assert not r.ok and any("en fazla" in v.get("rule", "") for v in r.violations)
