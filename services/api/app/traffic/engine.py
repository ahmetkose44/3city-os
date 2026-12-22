"""Yol durumu, kısa vadeli tahmin ve karar önerileri.

Akış: kamera sayımları (son 5 dk) → ölçülen kollar; diğer yollar gün içi profil ile tahmini arka plan akışı →
onaylı planların etkisi → yük oranı (v/c). Tahmin: kol başına 5 dk'lık kovalar, Holt + profil karışımı.
Öneri: 15 dk içinde sınırı aşacak kol için geçen trafiği alternatiflere kaydırma (yayılma denetimli), sinyal
yeşil süresi yeniden dağıtımı (Webster) ve ağır araç kısıtı.
"""
from __future__ import annotations

import copy
import hashlib
import time
from datetime import datetime, timezone

from .. import city
from . import calibrate
from . import graph as G
from .feed import PEAK_DEMO, _noise, approaches
from .tomtom.fuse import fuse_x
from .model import PCU, ROAD_CLASS, VC_LIMIT, Graph, demand_hour, alternatives, blended_forecast, evaluate_shift, green_split, \
    load_ratio, tod_profile

TR = city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)
THROUGH_SHARE = 0.5     # kolu kullanan trafiğin kavşaktan geçip devam eden payı (TEMSİLİ; plaka/Bluetooth OD ile ölçülecek)
SHIFTS = (0.1, 0.2, 0.3, 0.4)
PLAN_TTL_MIN = 60
_rec_cache: dict = {}


def now_hour(ts: datetime | None = None) -> float:
    t = (ts or datetime.now(timezone.utc)).astimezone(TR)
    return demand_hour(t.hour + t.minute / 60, PEAK_DEMO)


def active_plans(c) -> list[dict]:
    rows = c.execute("SELECT key, value FROM control_setting WHERE key LIKE 'traffic_plan:%%' "
                     "AND (value->>'expires_at')::timestamptz > now()").fetchall()
    return [r["value"] | {"key": r["key"]} for r in rows]


def latest_obs(c) -> list[dict]:
    return c.execute("""
        SELECT DISTINCT ON (o.camera_id, o.road_id) o.camera_id, o.road_id, o.heading, o.ts, o.interval_s, o.cars,
               o.heavy, o.buses, o.motorcycles, o.queue_m, o.occupancy, o.is_mock, k.junction_id, k.name AS cam_name,
               k.node_key
        FROM traffic_camera_obs o JOIN traffic_camera k ON k.id = o.camera_id
        WHERE o.ts > now() - interval '5 minutes' ORDER BY o.camera_id, o.road_id, o.ts DESC""").fetchall()


def latest_speeds(c, minutes_ahead: int = 0) -> dict[int, dict]:
    """Yol parçası başına son 15 dakikadaki en güvenilir dış hız kaydı (TomTom)."""
    rows = c.execute("""
        SELECT DISTINCT ON (road_id) road_id, source, rel_speed, speed_kmh, confidence, closure, ts
        FROM traffic_speed_obs WHERE ts > now() - interval '15 minutes' AND minutes_ahead = %s
        ORDER BY road_id, confidence DESC NULLS LAST, ts DESC""", (minutes_ahead,)).fetchall()
    return {r["road_id"]: r for r in rows}


def pcu_h(o: dict) -> float:
    return sum(o[k] * w for k, w in PCU.items()) * 3600 / o["interval_s"]


def build_state(c) -> tuple[Graph, dict, list[dict], list[dict]]:
    """Grafın bu anki kopyası: her kenarda akış (PCU/sa). Ölçülen kollar `measured`."""
    base, geoms = G.load(c)
    g = copy.copy(base)
    g.edges = {k: copy.copy(e) for k, e in base.edges.items()}
    calibrate.apply(g, calibrate.current(c))
    h = now_hour()
    prof = tod_profile(h)
    for e in g.edges.values():
        e.flow = e.cap * ROAD_CLASS[e.cls]["base"] * prof * (0.75 + 0.5 * _noise(e.id, e.u))
    # dış hız verisi (TomTom): kamerası olmayan yollar için gün içi profili düzeltir
    speeds = latest_speeds(c)
    for e in g.edges.values():
        s = speeds.get(e.id)
        if s and (s["rel_speed"] is not None or s["closure"]):
            e.flow = fuse_x(e.flow / e.cap, s["rel_speed"], s["confidence"], s["closure"]) * e.cap
            e.source, e.conf = s["source"], s["confidence"]
            if s["closure"]:
                e.obs_kmh = 3.0
            elif (s["confidence"] or 0) >= 0.5:
                e.obs_kmh = s["speed_kmh"] or (s["rel_speed"] * e.vf if s["rel_speed"] else None)
    obs = latest_obs(c)
    for o in obs:
        k = next(((u, v) for u, v in approaches(g, o["node_key"]) if g.edges[(u, v)].id == o["road_id"]), None)
        if not k:
            continue
        e = g.edges[k]
        x = load_ratio(pcu_h(o), e.cap, o["occupancy"])
        e.flow, e.measured, e.source, e.conf = x * e.cap, True, "kamera", 0.9
        o["edge"], o["x"] = k, x
    plans = active_plans(c)
    for p in plans:   # onaylı plan: koridordan alınan akış alternatiflere eklenir
        for k in p.get("alt_edges", []):
            kk = tuple(k)
            if kk in g.edges:
                g.edges[kk].flow += float(p.get("moved_pcu_h", 0)) * float(p.get("alt_share", 1.0))
    return g, geoms, [o for o in obs if "edge" in o], plans


def series(c, camera_id: str, road_id: int, cap: float) -> list[float]:
    rows = c.execute("""
        SELECT time_bucket('5 minutes', ts) AS b,
               avg((cars + 2.5*heavy + 2*buses + 0.4*motorcycles) * 3600.0 / interval_s)::float AS q,
               avg(occupancy)::float AS occ
        FROM traffic_camera_obs WHERE camera_id=%s AND road_id=%s AND ts > now() - interval '2 hours'
        GROUP BY 1 ORDER BY 1""", (camera_id, road_id)).fetchall()
    return [load_ratio(r["q"], cap, r["occ"]) for r in rows]


def forecast(c) -> list[dict]:
    g, _, obs, _ = build_state(c)
    h = now_hour()
    pred = {m: latest_speeds(c, m) for m in (15, 30)}
    out = []
    for o in obs:
        e = g.edges[o["edge"]]
        s = series(c, o["camera_id"], o["road_id"], e.cap)
        f = blended_forecast(s, 5, h)
        tt = {m: pred[m].get(o["road_id"]) for m in (15, 30)}
        for m, p in tt.items():           # TomTom tahmini varsa (kurumsal akış) güvenle ağırlıklı karıştır
            if p and p["rel_speed"] is not None:
                w = 0.5 * float(p["confidence"] or 0.6)
                f[m] = (1 - w) * f[m] + w * fuse_x(f[m], p["rel_speed"], 1.0, p["closure"])
        worst = max([o["x"], *f.values()])
        out.append({"camera_id": o["camera_id"], "junction": o["junction_id"], "junction_name": o["cam_name"],
                    "road_id": o["road_id"], "road": G.label(e), "heading": o["heading"], "cls": e.cls,
                    "x_now": round(o["x"], 2), "x_5": round(f[5], 2), "x_15": round(f[15], 2), "x_30": round(f[30], 2),
                    "queue_m": o["queue_m"], "occupancy": o["occupancy"],
                    "heavy_share": round(o["heavy"] / max(o["cars"] + o["heavy"] + o["buses"] + o["motorcycles"], 1), 3),
                    "flag": worst > VC_LIMIT, "trend": s[-12:], "is_mock": o["is_mock"],
                    "tomtom_forecast": any(v for v in tt.values())})
    out.sort(key=lambda r: -max(r["x_now"], r["x_15"]))
    return out


def _why(v: dict) -> str:
    where = "okul bölgesi" if v["sensitive"] == "okul" else "mahalle içi" if v["sensitive"] else "ana yol"
    name = v["name"] or G.CLASS_TR.get(v["cls"], v["cls"])
    if v.get("rule", "").startswith("mahalle"):
        return f"{name} ({where}) +{v['added_pcu_h']} PCU/sa alır, {v['rule']}"
    return f"{name} ({where}) yük oranı {v['x_before']:.2f} → {v['x_after']:.2f}, sınır {v['limit']:.2f}"


def _named(rows: list[dict]) -> list[dict]:
    return [r | {"name": r["name"] or G.CLASS_TR.get(r["cls"], r["cls"])} for r in rows]


def _rid(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _xy(n: str) -> tuple[float, float]:
    x, y = n.split(",")
    return float(x), float(y)


def _od_for(g: Graph, edge: tuple[str, str]) -> tuple[str, str, list] | None:
    """Bu koldan girip kavşaktan düz devam eden geçen trafik için koridor:
    köken = kolun 0,6-1,4 km gerisi (kavşaktan geçmeden), varış = kavşağın 0,6-1,4 km ilerisinde, giriş
    doğrultusuna en yakın açıdaki düğüm. Koridor = köken→kol + kol + kavşak→varış (bugün bu kolu kullanan akış)."""
    import math
    u, j = edge
    up = g.within(u, 1400, G.MAJOR, avoid_node=j)
    down = g.within(j, 1400, G.MAJOR, avoid_node=u)
    origins = sorted((n for n, d in up.items() if d >= 600 and n not in down), key=lambda n: -up[n])[:5]
    (ux, uy), (jx, jy) = _xy(u), _xy(j)
    hdg = math.atan2(jy - uy, jx - ux)

    def dev(n):
        x, y = _xy(n)
        a = math.atan2(y - jy, x - jx) - hdg
        return abs((a + math.pi) % (2 * math.pi) - math.pi)
    dests = sorted((n for n, d in down.items() if d >= 600 and n not in up), key=dev)[:5]
    ban_j = {(n, j) for n in g.adj.get(j, ())}
    for o in origins:
        _, p1 = g.shortest(o, u, banned=ban_j, classes=G.MAJOR)
        if not p1:
            continue
        for d in dests:
            if dev(d) > math.radians(50):
                break
            _, p2 = g.shortest(j, d, banned={(j, u)}, classes=G.MAJOR)
            if p2 and not ({n for n, _ in p2} & {n for n, _ in p1}):
                return o, d, p1 + [edge] + p2
    return None


def _avoid_junction(g: Graph, j: str) -> set:
    """Darboğaz kavşağın kendisi: ona giren bütün kenarlar alternatif aramasında kapalı."""
    return {(n, j) for n in g.adj.get(j, ())}


def recommendations(c, force: bool = False) -> dict:
    if not force and _rec_cache.get("t", 0) > time.time() - 30:
        return _rec_cache["v"]
    t0 = time.time()
    g, geoms, obs, plans = build_state(c)
    fc = {(f["camera_id"], f["road_id"]): f for f in forecast(c)}
    recs, considered = [], []
    planned_roads = {rid for p in plans for rid in p.get("corridor_road_ids", [])}
    by_cam: dict[str, list[dict]] = {}
    for o in obs:
        by_cam.setdefault(o["camera_id"], []).append(o)
    for o in obs:
        f = fc.get((o["camera_id"], o["road_id"]))
        if not f or not f["flag"] or o["road_id"] in planned_roads:
            continue
        e = g.edges[o["edge"]]
        considered.append(f"{o['cam_name']} · {G.label(e)} ({o['heading']})")
        # 1) yönlendirme
        od = _od_for(g, o["edge"])
        if od:
            src, dst, corridor = od
            through = e.flow * THROUGH_SHARE
            paths = alternatives(g, src, dst, avoid=_avoid_junction(g, o["edge"][1]), k=3)
            usable, rejected = [], []
            for p in paths:
                r = evaluate_shift(g, corridor, [p], through, 0.15)
                (usable if r.ok else rejected).append((p, r))
            best = None
            if usable:
                ps = [p for p, _ in usable]
                for s in SHIFTS:
                    r = evaluate_shift(g, corridor, ps, through, s)
                    if r.ok and r.saving_veh_h > 0 and (best is None or r.saving_veh_h > best[1].saving_veh_h):
                        best = (ps, r)
            rej = [{"route": G.route_name(g, p), "reason": "; ".join(_why(v) for v in r.violations[:2])}
                   for p, r in rejected]
            if best:
                ps, r = best
                routes = [{"name": G.route_name(g, p), "share": round(f_ / r.moved, 2) if r.moved else 0,
                           "km": round(sum(g.edges[k].length_m for k in p) / 1000, 1),
                           "coords": [geoms[g.edges[k].id] for k in p]} for p, f_ in zip(ps, r.split) if f_ > 1]
                recs.append({
                    "id": _rid("reroute", o["camera_id"], o["road_id"], r.shift), "kind": "reroute",
                    "title": f"{G.label(e)} yoğunluğunu alternatiflere yönlendir (%{round(r.shift * 100)})",
                    "junction": o["junction_id"], "junction_name": o["cam_name"], "road_id": o["road_id"],
                    "road": G.label(e), "heading": o["heading"],
                    "x_now": round(o["x"], 2), "x_15": f["x_15"], "corridor_x_after": round(r.corridor_x_after, 2),
                    "shift_pct": round(r.shift * 100), "moved_pcu_h": round(r.moved),
                    "saving_veh_h": round(r.saving_veh_h, 1), "per_vehicle_min": round(r.per_vehicle_min, 1),
                    "routes": routes, "receiving": _named(r.receiving[:6]), "rejected": rej,
                    "corridor_road_ids": sorted({g.edges[k].id for k in corridor}),
                    "corridor_coords": [geoms[g.edges[k].id] for k in corridor],
                    "alt_edges": [list(k) for p in ps for k in p],
                    "message": f"{G.label(e)} yoğun. {routes[0]['name'] if routes else ''} güzergâhını kullanın.",
                    "score": r.saving_veh_h})
            elif rej:
                recs.append({"id": _rid("noreroute", o["camera_id"], o["road_id"]), "kind": "info",
                             "title": f"{G.label(e)}: yönlendirme önerilmiyor",
                             "junction": o["junction_id"], "junction_name": o["cam_name"], "road": G.label(e),
                             "x_now": round(o["x"], 2), "x_15": f["x_15"], "rejected": rej,
                             "detail": "Bütün alternatifler mahalle, okul ya da dolu ana yollara taşma yaratıyor. "
                                       "Sinyal süresi ve ağır araç önerilerine bakın.", "score": 0})
        # 3) ağır araç kısıtı
        if f["heavy_share"] >= 0.10 and o["x"] > 0.9:
            heavy_pcu = o["heavy"] * 2.5 * 3600 / o["interval_s"]
            x_after = (e.flow - heavy_pcu * 0.8) / e.cap
            recs.append({"id": _rid("heavy", o["camera_id"], o["road_id"]), "kind": "heavy",
                         "title": f"{G.label(e)}: zirve saatlerde ağır araç kısıtı",
                         "junction": o["junction_id"], "junction_name": o["cam_name"], "road_id": o["road_id"],
                         "road": G.label(e), "x_now": round(o["x"], 2), "x_after": round(x_after, 2),
                         "heavy_share": f["heavy_share"],
                         "detail": f"Ağır araç payı %{round(f['heavy_share'] * 100)}. 07:00-09:30 ve 17:00-19:30 arası "
                                   f"kamyonların %80'i çevre yoluna alınırsa yük oranı {o['x']:.2f} → {x_after:.2f}.",
                         "score": max(0.0, (o["x"] - x_after) * e.cap * 0.05)})
    # 2) sinyal: kavşak başına bir kez
    for cam, os_ in by_cam.items():
        if len(os_) < 2 or not any(fc.get((o["camera_id"], o["road_id"]), {}).get("flag") for o in os_):
            continue
        appr = [{"road": G.label(g.edges[o["edge"]]), "heading": o["heading"], "road_id": o["road_id"],
                 "flow": g.edges[o["edge"]].flow, "sat": g.edges[o["edge"]].cap * 1.0} for o in os_]
        sp = green_split(appr)
        d_now = sum(a["delay_now"] * a["flow"] for a in sp) / 3600
        d_new = sum(a["delay_new"] * a["flow"] for a in sp) / 3600
        if max(abs(a["green_new"] - a["green_now"]) for a in sp) >= 5 and d_now - d_new > 0.5:
            recs.append({"id": _rid("signal", cam, *[a["green_new"] for a in sp]), "kind": "signal",
                         "title": f"{os_[0]['cam_name']}: yeşil süreleri yoğunluğa göre yeniden dağıt",
                         "junction": os_[0]["junction_id"], "junction_name": os_[0]["cam_name"],
                         "approaches": [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in a.items()} for a in sp],
                         "cycle_s": 90, "saving_veh_h": round(d_now - d_new, 1),
                         "detail": "Webster eşit doygunluk ilkesi, 90 sn devir, 12 sn kayıp süre. "
                                   "Mevcut plan eşit bölünmüş varsayıldı (sinyal kontrolcüsü bağlanınca gerçek plan okunur).",
                         "score": d_now - d_new})
    recs.sort(key=lambda r: -r["score"])
    v = {"generated_at": datetime.now(timezone.utc).isoformat(), "compute_ms": round((time.time() - t0) * 1000),
         "considered": considered, "active_plans": [{k: p.get(k) for k in ("key", "title", "expires_at", "shift_pct")}
                                                    for p in plans],
         "recommendations": recs, "is_mock": any(o["is_mock"] for o in obs),
         "calibration": _cal_summary(c),
         "method": "BPR gecikme + Greenshields yoğunluk, Holt + gün içi profil tahmini, k=3 alternatif güzergâh, "
                   "MSA atama ile yayılma denetimi (ana yol 0,85, mahalle/okul 0,70 sınırı), Webster sinyal bölüşümü. "
                   "Geçen trafik payı %50 varsayıldı (TEMSİLİ); tek yön bilgisi yok, yollar iki yönlü kabul edildi."}
    _rec_cache.update(t=time.time(), v=v)
    return v


def _cal_summary(c) -> dict:
    """Kazanç rakamlarının güvenilirliği: model TomTom güzergâh sürelerine göre kalibre mi?"""
    cal = calibrate.current(c)
    if not cal:
        return {"calibrated": False, "live_mape": None, "n_samples": 0,
                "note": "Kalibre edilmedi: henüz TomTom güzergâh ölçümü yok. Kazançlar göreli karşılaştırma içindir."}
    note = None if cal["calibrated"] else (
        f"Kalibre edilmedi: model ↔ TomTom hatası %{cal['live_mape'] if cal['live_mape'] is not None else '?'}, "
        f"{cal['n_samples']} ölçüm (hedef <%{calibrate.TARGET_MAPE:.0f}, en az {calibrate.MIN_SAMPLES}). "
        "Kazançlar göreli karşılaştırma içindir.")
    return {"calibrated": cal["calibrated"], "live_mape": cal["live_mape"], "n_samples": cal["n_samples"], "note": note}


def scenario(c, road_id: int, shift_pct: float, camera_id: str | None = None) -> dict:
    """Ne olur: seçilen kolun geçen trafiğinin %shift kadarı alternatiflere kayarsa."""
    g, geoms, obs, _ = build_state(c)
    o = next((o for o in obs if o["road_id"] == road_id and (camera_id is None or o["camera_id"] == camera_id)), None)
    if not o:
        return {"error": "Bu yol için güncel kamera ölçümü yok"}
    e = g.edges[o["edge"]]
    od = _od_for(g, o["edge"])
    if not od:
        return {"error": "Bu kol için uygun köken-varış bulunamadı"}
    src, dst, corridor = od
    paths = alternatives(g, src, dst, avoid=_avoid_junction(g, o["edge"][1]), k=3)
    r = evaluate_shift(g, corridor, paths, e.flow * THROUGH_SHARE, shift_pct / 100)
    return {"road": G.label(e), "junction_name": o["cam_name"], "shift_pct": shift_pct, "ok": r.ok,
            "calibration": _cal_summary(c),
            "moved_pcu_h": round(r.moved), "saving_veh_h": round(r.saving_veh_h, 1),
            "per_vehicle_min": round(r.per_vehicle_min, 1), "corridor_x_before": round(r.corridor_x_before, 2),
            "corridor_x_after": round(r.corridor_x_after, 2), "violations": _named(r.violations),
            "violation_text": [_why(v) for v in r.violations[:4]], "receiving": _named(r.receiving),
            "routes": [{"name": G.route_name(g, p), "pcu_h": round(f), "coords": [geoms[g.edges[k].id] for k in p]}
                       for p, f in zip(paths, r.split)],
            "corridor_coords": [geoms[g.edges[k].id] for k in corridor]}


def state_geojson(c, min_x: float = 0.6) -> dict:
    """Haritada renklendirme: ölçülen kollar her zaman, diğer yollar yük oranı min_x üstündeyse."""
    g, geoms, obs, plans = build_state(c)
    seen: dict[int, dict] = {}
    for e in g.edges.values():
        x = e.x()
        ext = e.source.startswith("tomtom")
        if not e.measured and not ext and (x < min_x or e.cls in ("residential", "living_street", "unclassified")):
            continue
        cur = seen.get(e.id)
        if cur is None or x > cur["x"]:
            seen[e.id] = {"x": round(x, 2), "measured": e.measured, "name": G.label(e), "cls": e.cls,
                          "sensitive": e.sensitive, "speed_kmh": round(e.length_m / e.time() * 3.6),
                          "source": e.source, "confidence": round(e.conf, 2) if e.conf is not None else None}
    feats = [{"type": "Feature", "id": rid, "properties": p | {"road_id": rid},
              "geometry": {"type": "LineString", "coordinates": geoms[rid]}} for rid, p in seen.items()]
    cams = c.execute("SELECT id, junction_id, name, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM traffic_camera").fetchall()
    xs = [e.x() for e in g.edges.values() if e.cls in G.MAJOR]
    by_src: dict[str, int] = {}
    for f in feats:
        by_src[f["properties"]["source"]] = by_src.get(f["properties"]["source"], 0) + 1
    incs = c.execute("""SELECT id, category, magnitude, description, from_name, to_name, delay_s, length_m, road_ids,
                               ST_AsGeoJSON(geom, 5)::json AS geometry FROM traffic_incident_ext
                        ORDER BY magnitude DESC NULLS LAST, delay_s DESC NULLS LAST LIMIT 50""").fetchall()
    return {"type": "FeatureCollection", "features": feats, "cameras": cams,
            "summary": {"edges": len(g.edges) // 2, "measured_approaches": len(obs),
                        "over_limit": sum(1 for f in feats if f["properties"]["x"] > VC_LIMIT),
                        "major_mean_x": round(sum(xs) / max(len(xs), 1), 2), "active_plans": len(plans),
                        "by_source": by_src},
            "incidents": incs}
