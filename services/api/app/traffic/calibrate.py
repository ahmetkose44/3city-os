"""Model ↔ TomTom güzergâh kalibrasyonu.

Her güzergâh kontrolünde modelin seçtiği yolun sınıf bazında serbest akış süreleri (kalibrasyonsuz) ve
sinyalize kavşak sayısı saklanır. Biriken ölçümlerden şu doğrusal model sönümlü en küçük karelerle oturtulur:

    TomTom serbest akış süresi ≈ Σ_sınıf f_sınıf · t_sınıf + D · kavşak_sayısı

f: sınıfın süre çarpanı (>1: model o sınıfta fazla hızlı), D: boş yolda kavşak başına gecikme (sn).
Az ölçümde çarpanlar 1'e, D önsel değere çekilir (sönüm), böylece tek ölçüm modeli savurmaz.
Yolun uzunluğu TomTom'unkinden %10'dan fazla farklıysa iki taraf aynı yolu gitmemiştir (tek yön, kapalı yol,
farklı kavşak noktası): o ölçüm dışarıda bırakılır ve sayılır.
"""
from __future__ import annotations

import json
import math
import time

from .model import ROAD_CLASS, junction_delay

D_PRIOR = round(junction_delay(0.0, 1800.0), 1)   # boş yolda HCM d1 ≈ 13,6 sn
F_MIN, F_MAX = 0.5, 3.0
D_MIN, D_MAX = 0.0, 90.0
LEN_TOL = 0.10          # uzunluk farkı bundan büyükse yol eşleşmedi (aynı yolu gitmemiş sayılır)
LAMBDA = 0.2            # sönüm (ortalama bir ölçümün 0,2 katı); ölçüm sayısı arttıkça etkisi azalır
TARGET_MAPE = 15.0      # bunun altında ve yeterli ölçümle "kalibre"
MIN_SAMPLES = 8


def path_breakdown(g, path) -> dict:
    """Modelin yolu: uzunluk, sınıf bazında kalibrasyonsuz serbest akış süresi, kavşak sayısı."""
    by: dict[str, float] = {}
    length, nj = 0.0, 0
    for k in path:
        e = g.edges[k]
        length += e.length_m
        by[e.cls] = by.get(e.cls, 0.0) + e.length_m / (ROAD_CLASS[e.cls]["vf"] / 3.6)
        nj += 1 if e.junction else 0
    return {"model_len_m": round(length, 1), "ff_by_class": {c: round(s, 1) for c, s in by.items()},
            "model_ff_s": round(sum(by.values()), 1), "n_junctions": nj}


def matched(s: dict) -> bool:
    return bool(s.get("model_len_m") and s.get("length_m")) and \
        abs(s["model_len_m"] / s["length_m"] - 1.0) <= LEN_TOL


def predict(s: dict, factors: dict, d: float) -> float:
    return sum(factors.get(c, 1.0) * t for c, t in (s.get("ff_by_class") or {}).items()) + d * (s.get("n_junctions") or 0)


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gauss eleme (küçük, simetrik pozitif tanımlı sistem)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        if abs(m[i][i]) < 1e-12:
            continue
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]
                for c in range(i, n + 1):
                    m[r][c] -= f * m[i][c]
    return [m[i][n] / m[i][i] if abs(m[i][i]) > 1e-12 else 0.0 for i in range(n)]


def fit(samples: list[dict]) -> dict:
    """samples: {ff_by_class, n_junctions, tomtom_ff_s, model_len_m, length_m}. Göreli hata kareleriyle."""
    use = [s for s in samples if matched(s) and s.get("tomtom_ff_s") and s.get("ff_by_class")]
    corridors = {s.get("corridor") for s in use}
    n_cls = len({c for s in use for c in s["ff_by_class"]})
    if len(use) < MIN_SAMPLES or len(corridors) < n_cls + 2:
        # sınıf çarpanlarını ayırmak için farklı koridor gerekir (aynı koridorun tekrarı yeni bilgi vermez)
        # az ölçümde sınıf ayrımı belirsiz kalır: tek ortak çarpan oturt, tüm sınıflara uygula
        present = sorted({c for s in use for c in s["ff_by_class"]})
        use_all = [s | {"ff_by_class": {"_all": sum(s["ff_by_class"].values())}} for s in use]
        r = fit_classes(use_all, samples)
        f = r["factors"].pop("_all", 1.0)
        r["factors"] = {c: f for c in present}
        r["mode"] = "ortak çarpan"
        return r
    r = fit_classes(use, samples)
    r["mode"] = "sınıf bazında"
    return r


def fit_classes(use: list[dict], samples: list[dict]) -> dict:
    classes = sorted({c for s in use for c in s["ff_by_class"]})
    p = len(classes) + 1
    ata = [[0.0] * p for _ in range(p)]
    atb = [0.0] * p
    for s in use:
        w = 1.0 / s["tomtom_ff_s"] ** 2                       # göreli hata
        x = [s["ff_by_class"].get(c, 0.0) for c in classes] + [float(s.get("n_junctions") or 0)]
        for i in range(p):
            atb[i] += w * x[i] * s["tomtom_ff_s"]
            for j in range(p):
                ata[i][j] += w * x[i] * x[j]
    # sönüm: f → 1, D → önsel. Ağırlık, ortalama bir ölçümün o parametreye verdiği bilginin LAMBDA katı
    # (ölçekten bağımsız): tek ölçüm yarı yarıya çekilir, onlarca ölçümde sönüm önemsizleşir.
    prior = [1.0] * len(classes) + [D_PRIOR]
    for i in range(p):
        k = LAMBDA * max(ata[i][i] / max(len(use), 1), 1e-9)
        ata[i][i] += k
        atb[i] += k * prior[i]
    sol = _solve(ata, atb) if use else prior
    factors = {c: round(min(F_MAX, max(F_MIN, sol[i])), 3) for i, c in enumerate(classes)}
    d = round(min(D_MAX, max(D_MIN, sol[-1])), 1)

    def mape(fn) -> float | None:
        errs = [abs(fn(s) - s["tomtom_ff_s"]) / s["tomtom_ff_s"] for s in use]
        return round(100 * sum(errs) / len(errs), 1) if errs else None
    return {"factors": factors, "junction_delay_s": d, "n_samples": len(use),
            "n_mismatch": sum(1 for s in samples if not matched(s)),
            "mape_before": mape(lambda s: predict(s, {}, D_PRIOR)),
            "mape_after": mape(lambda s: predict(s, factors, d))}


def live_mape(rows: list[dict]) -> float | None:
    errs = [abs(r["model_s"] - r["tomtom_s"]) / r["tomtom_s"] for r in rows
            if r.get("model_s") and r.get("tomtom_s") and matched(r)]
    return round(100 * sum(errs) / len(errs), 1) if errs else None


def refit(conn) -> dict:
    """Son 30 günün güzergâh kontrollerinden yeniden oturtur ve kaydeder."""
    rows = conn.execute("""SELECT corridor, tomtom_s, tomtom_delay_s, model_s, length_m, model_len_m, ff_by_class, n_junctions, ts
                           FROM traffic_route_check WHERE ts > now() - interval '30 days'
                           AND ff_by_class IS NOT NULL""").fetchall()
    samples = [dict(r) | {"tomtom_ff_s": (r["tomtom_s"] or 0) - (r["tomtom_delay_s"] or 0)} for r in rows]
    res = fit(samples)
    recent = [r for r in rows if r["ts"].timestamp() > time.time() - 48 * 3600]
    res["live_mape"] = live_mape(recent)
    err = res["live_mape"] if res["live_mape"] is not None else math.inf
    res["calibrated"] = res["n_samples"] >= MIN_SAMPLES and err < TARGET_MAPE
    conn.execute("""INSERT INTO traffic_calibration (factors, junction_delay_s, n_samples, n_mismatch, mape_before,
                    mape_after, live_mape, calibrated) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (json.dumps(res["factors"]), res["junction_delay_s"], res["n_samples"], res["n_mismatch"],
                  res["mape_before"], res["mape_after"], res["live_mape"], res["calibrated"]))
    conn.execute("DELETE FROM traffic_calibration WHERE ts < now() - interval '30 days'")
    _cache.clear()
    return res


_cache: dict = {}


def current(conn) -> dict | None:
    """Son kalibrasyon (60 sn önbellek). Yoksa None: model varsayılan değerlerle çalışır."""
    if _cache.get("t", 0) > time.time() - 60:
        return _cache["v"]
    r = conn.execute("""SELECT ts, factors, junction_delay_s, n_samples, n_mismatch, mape_before, mape_after,
                        live_mape, calibrated FROM traffic_calibration ORDER BY ts DESC LIMIT 1""").fetchone()
    v = dict(r) if r else None
    _cache.update(t=time.time(), v=v)
    return v


def apply(g, cal: dict | None):
    """Kalibrasyonu grafın kopyasına uygular: sınıf hızı ve kavşak gecikmesi ölçeği. Yalnız ölçüm yeterliyse."""
    if not cal or cal["n_samples"] < 3:
        return
    f = cal["factors"] or {}
    js = (cal["junction_delay_s"] or D_PRIOR) / D_PRIOR
    for e in g.edges.values():
        e.vf = ROAD_CLASS[e.cls]["vf"] / f.get(e.cls, 1.0)
        e.jd_scale = js
