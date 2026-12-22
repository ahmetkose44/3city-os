"""Karar destek modelleri (saf fonksiyonlar, test edilebilir).

1. Olay önceliklendirme: beş ölçüt, ayarlanabilir ağırlık, her puanın bileşenleri görünür.
2. Saha personeli kapasitesi: 24 saatlik iş yükü tahmini ile ekip kapasitesi, senaryo çarpanları.
3. Su kayıp-kaçak: bölge başına dört müdahale, bütçe kısıtlı en hızlı geri dönen paket.
4. Elektrik tüketimi ve maliyet: üç zamanlı tarife, LED, pompayı geceye kaydırma, güneş santrali.
5. Hizmet süresi ve gecikme: atama bekleme, yol, sahada çözüm aşamaları.
Katsayılar TEMSİLİDİR; belediye verisiyle kalibre edilecektir.
"""
import math
import random

# ---------- 1. önceliklendirme ----------
PRIORITY_FACTORS = {"sev": "Ciddiyet", "pop": "Etkilenen nüfus", "svi": "Kırılgan nüfus", "sla": "Süre aşımı",
                    "dup": "Tekrar eden ihbar"}
DEFAULT_WEIGHTS = {"sev": 8, "pop": 5, "svi": 6, "sla": 7, "dup": 4}


def priority_score(factors: dict[str, float], weights: dict[str, float]) -> tuple[float, dict[str, float]]:
    """Ölçütler 0-1 aralığında; puan 0-100. Bileşenlerin toplamı puana eşittir."""
    w = {k: max(0.0, float(weights.get(k, 0))) for k in PRIORITY_FACTORS}
    total = sum(w.values()) or 1.0
    parts = {k: round(min(1.0, max(0.0, factors.get(k, 0.0))) * w[k] / total * 100, 2) for k in PRIORITY_FACTORS}
    return round(sum(parts.values()), 1), parts


# ---------- 2. kapasite ----------
JOB_HOURS = {"fen": 3, "temizlik": 1.2, "su": 4, "zabita": 1.5, "park": 2.5, "ulasim": 1.5, "sosyal": 2}  # iş başına ekip-saat
UNIT_NAMES = {"fen": "Fen İşleri", "temizlik": "Temizlik", "su": "MASKİ", "zabita": "Zabıta", "park": "Park ve Bahçeler",
              "ulasim": "Ulaşım", "sosyal": "Sosyal hizmetler"}
SCENARIOS = {"normal": ("Normal gün", {}), "kar": ("Kar yağışı", {"fen": 2.6, "temizlik": 1.3, "su": 1.4, "ulasim": 1.5}),
             "bayram": ("Bayram", {"temizlik": 1.8, "zabita": 1.6, "park": 1.4})}
SHIFT_H, SHIFTS, UTIL = 8, 2, 0.75
ROUTINE_H_PER_TEAM = 2.5  # günlük rutin iş (devriye, planlı bakım)


def capacity(units: dict[str, dict], scenario: str) -> dict:
    """units: {birim: {"teams": n, "jobs_24h": m}}"""
    mult = SCENARIOS.get(scenario, SCENARIOS["normal"])[1]
    rows = []
    for u, v in units.items():
        dem = (v["jobs_24h"] * JOB_HOURS.get(u, 2) + v["teams"] * ROUTINE_H_PER_TEAM) * mult.get(u, 1)
        cap = v["teams"] * SHIFTS * SHIFT_H * UTIL
        rows.append({"unit": u, "name": UNIT_NAMES.get(u, u), "teams": v["teams"], "jobs_24h": v["jobs_24h"],
                     "demand_h": round(dem), "capacity_h": round(cap), "load": round(dem / max(1, cap), 2)})
    over = sorted([r for r in rows if r["load"] > 1], key=lambda r: -r["load"])
    slack = sorted([r for r in rows if r["load"] < 0.6 and r["teams"] > 1], key=lambda r: r["load"])
    recs = []
    for o in over:
        need = math.ceil((o["demand_h"] - o["capacity_h"]) / (SHIFT_H * UTIL * 2))
        s = next((x for x in slack if x["unit"] != o["unit"]), None)
        recs.append(f"{o['name']}: {need} ekip-gün açığı. " + (
            f"{s['name']} biriminden {min(need, s['teams'] - 1)} ekip geçici kaydırılabilir, kalanı fazla mesaiyle."
            if s else "Fazla mesai veya yüklenici desteği gerekir."))
    return {"scenario": scenario, "rows": sorted(rows, key=lambda r: -r["load"]),
            "recommendations": recs or ["Tüm birimler kapasite içinde. Boş kapasite planlı bakım işlerine ayrılabilir."]}


# ---------- 3. su kayıp-kaçak ----------
FAVAD_N1 = 1.15
WATER_UNIT_TL = 18.0     # TL/m³ (TEMSİLİ, üretim + kaçırılan gelir)
REAL_LOSS_RECOVERY = 0.6  # fiziki kaybın geri kazanılan payı (ölçüm belirsizliği)
INTERVENTIONS = {"bas": ("Basınç yönetimi (PRV)", 1.4), "akt": ("Aktif kaçak tespiti", 0.45),
                 "hat": ("Hat yenileme", 7.5), "say": ("Sayaç yenileme", 0.9)}  # ad, maliyet M TL


def water_options(dmas: list[dict], unit_tl: float = WATER_UNIT_TL) -> list[dict]:
    """dmas: {id, name, leak_m3_h, apparent_m3_h, pressure_bar, new_network}"""
    out = []
    for d in dmas:
        p0 = d["pressure_bar"]
        p1 = max(2.0, p0 - 0.6)
        opts = [("bas", d["leak_m3_h"] * (1 - (p1 / p0) ** FAVAD_N1), 0.0), ("akt", d["leak_m3_h"] * 0.22, 0.0)]
        if not d["new_network"]:
            opts.append(("hat", d["leak_m3_h"] * 0.6, 0.0))
        opts.append(("say", 0.0, d["apparent_m3_h"] * 0.5))
        for k, d_real, d_app in opts:
            m3 = (d_real * REAL_LOSS_RECOVERY + d_app) * 8760
            tl = m3 * unit_tl / 1e6
            cost = INTERVENTIONS[k][1]
            out.append({"dma": d["id"], "dma_name": d["name"], "kind": k, "name": INTERVENTIONS[k][0], "cost_m_tl": cost,
                        "m3_year": round(m3), "benefit_m_tl": round(tl, 2), "payback_years": round(cost / max(0.01, tl), 1),
                        "loss_cut_m3_h": round(d_real * REAL_LOSS_RECOVERY + d_app, 1)})
    return sorted(out, key=lambda o: o["payback_years"])


def water_package(dmas: list[dict], budget_m_tl: float, unit_tl: float = WATER_UNIT_TL) -> dict:
    opts = water_options(dmas, unit_tl)
    left = budget_m_tl
    for o in opts:  # açgözlü: en hızlı geri dönen önce (bütçe sığdıkça)
        o["selected"] = o["cost_m_tl"] <= left
        if o["selected"]:
            left -= o["cost_m_tl"]
    sel = [o for o in opts if o["selected"]]
    inflow = sum(d["inflow_m3_h"] for d in dmas) or 1
    loss0 = sum(d["leak_m3_h"] + d["apparent_m3_h"] for d in dmas)
    cut = sum(o["loss_cut_m3_h"] for o in sel)
    benefit = sum(o["benefit_m_tl"] for o in sel)
    spent = budget_m_tl - left
    return {"options": opts, "budget_m_tl": budget_m_tl, "spent_m_tl": round(spent, 2),
            "loss_pct_before": round(100 * loss0 / inflow, 1), "loss_pct_after": round(100 * (loss0 - cut) / inflow, 1),
            "m3_year": sum(o["m3_year"] for o in sel), "benefit_m_tl": round(benefit, 2),
            "payback_years": round(spent / max(0.01, benefit), 1) if sel else None, "unit_tl": unit_tl}


# ---------- 4. enerji ----------
def tariff(h: int) -> float:
    """Üç zamanlı tarife TL/kWh (TEMSİLİ): gündüz 06-17, puant 17-22, gece 22-06."""
    return 3.2 if 6 <= h < 17 else 4.9 if 17 <= h < 22 else 1.9


def energy_profile(led_pct: float, pump_shift_pct: float, ges_mw: float) -> list[dict]:
    rows = []
    for h in range(24):
        night = h < 7 or h >= 18
        rows.append({"h": h, "pump": 1800 * (1.1 if 7 <= h < 23 else 0.75),
                     "light": 900 * (1 - led_pct / 100 * 0.55) if night else 0.0,
                     "building": 650 if 8 <= h < 18 else 220,
                     "tram": (820 if (7 <= h < 9 or 17 <= h < 19) else 560) if h >= 6 else 0,
                     "solar": max(0.0, math.sin((h - 6) / 12 * math.pi)) * ges_mw * 1000 * 0.78})
    day = [r for r in rows if 6 <= r["h"] < 22]
    night_rows = [r for r in rows if not (6 <= r["h"] < 22)]
    moved = sum(r["pump"] for r in day) * pump_shift_pct / 100
    for r in day:
        r["pump"] *= 1 - pump_shift_pct / 100
    for r in night_rows:
        r["pump"] += moved / len(night_rows)
    for r in rows:
        r["total_kw"] = round(max(0.0, r["pump"] + r["light"] + r["building"] + r["tram"] - r["solar"]), 1)
        r["cost_tl"] = round(r["total_kw"] * tariff(r["h"]), 1)
        r["tariff"] = tariff(r["h"])
        for k in ("pump", "light", "building", "tram", "solar"):
            r[k] = round(r[k], 1)
    return rows


def energy(led_pct: float, pump_shift_pct: float, ges_mw: float) -> dict:
    base, sc = energy_profile(40, 0, 2), energy_profile(led_pct, pump_shift_pct, ges_mw)
    y = lambda rows, k: sum(r[k] for r in rows) * 365 / 1e6  # noqa: E731
    peak = sum(r["cost_tl"] for r in sc if 17 <= r["h"] < 22) / max(1, sum(r["cost_tl"] for r in sc))
    return {"baseline": base, "scenario": sc, "gwh_year": round(y(sc, "total_kw"), 2), "gwh_year_base": round(y(base, "total_kw"), 2),
            "cost_m_tl": round(y(sc, "cost_tl"), 2), "cost_m_tl_base": round(y(base, "cost_tl"), 2),
            "saving_m_tl": round(y(base, "cost_tl") - y(sc, "cost_tl"), 2), "peak_cost_share_pct": round(100 * peak, 1),
            "co2_t_year_saved": round((y(base, "total_kw") - y(sc, "total_kw")) * 1e3 * 0.44, 0),
            "tariff": "06-17 3,2 · 17-22 4,9 · 22-06 1,9 TL/kWh (TEMSİLİ)"}


# ---------- 5. hizmet süresi ----------
STAGE_SPLIT = {"fen": (0.32, 0.08, 0.38), "temizlik": (0.12, 0.1, 0.3), "su": (0.08, 0.1, 0.7), "zabita": (0.1, 0.15, 0.25),
               "park": (0.3, 0.05, 0.25), "ulasim": (0.4, 0.02, 0.35), "sosyal": (0.2, 0.1, 0.3)}


def service_stats(categories: dict[str, tuple], real: dict[str, list[tuple]] | None = None, seed: int = 7) -> list[dict]:
    """categories: {kod: (ad, birim, sla_saat)}. real: {kod: [(atama, yol, saha), ...]} yeterli gerçek kayıt varsa
    onu kullanır (≥20 kapanmış iş), yoksa 30 günlük TEMSİLİ geçmiş üretir."""
    rng = random.Random(seed)
    ln = lambda: math.exp((rng.random() + rng.random() + rng.random() - 1.5) * 0.9)  # noqa: E731
    out = []
    for k, (name, unit, sla) in categories.items():
        if unit not in STAGE_SPLIT:
            continue
        rows = (real or {}).get(k) or []
        mock = len(rows) < 20
        if mock:
            f = STAGE_SPLIT[unit]
            rows = [(sla * f[0] * ln(), min(sla * f[1] * ln(), 2.5), sla * f[2] * ln()) for _ in range(40 + rng.randrange(90))]
        tot = sorted(a + y + s for a, y, s in rows)
        n = len(rows)
        out.append({"category": k, "name": name, "unit": unit, "sla_h": sla, "count": n, "median_h": round(tot[n // 2], 1),
                    "assign_h": round(sum(r[0] for r in rows) / n, 2), "travel_h": round(sum(r[1] for r in rows) / n, 2),
                    "onsite_h": round(sum(r[2] for r in rows) / n, 2),
                    "sla_met_pct": round(100 * sum(1 for t in tot if t <= sla) / n, 1), "mock": mock})
    return sorted(out, key=lambda r: r["sla_met_pct"])


def bottleneck(row: dict) -> tuple[str, str]:
    stage = max((("atama", row["assign_h"]), ("yol", row["travel_h"]), ("sahada çözüm", row["onsite_h"])), key=lambda x: x[1])[0]
    advice = {"atama": "Otomatik atama ve vardiya devrinde boşluk kontrol edilmeli.",
              "yol": "Ekip üsleri talep yoğunluğuna göre yeniden konumlanmalı.",
              "sahada çözüm": "Malzeme ve ekipman eksikliği incelenmeli; ilk ziyarette çözüm oranı izlenmeli."}[stage]
    return stage, advice
