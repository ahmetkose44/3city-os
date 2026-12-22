"""Su kayıpları: DMA su dengesi, gece minimum debisi (MNF) ve basınç yönetimi.

Yöntemler gerçektir (IWA su dengesi, MNF analizi, FAVAD). Girdi değerleri mock akıştan gelir.
"""
from dataclasses import dataclass

# Yasal gece tüketimi varsayımı: bağlantı başına litre/saat (IWA tipik aralığı 1-3 L/bağlantı/sa)
LEGIT_NIGHT_L_PER_CONN_H = 1.7
# FAVAD üssü: karışık (sert + esnek) borular için tipik değer
FAVAD_N1 = 1.15
# Hizmet basıncı alt sınırı (bar). Yüksek katlı binalar için belediye kuralıyla değişebilir.
MIN_SERVICE_PRESSURE_BAR = 2.0


@dataclass
class DmaBalance:
    inflow_m3_day: float
    mnf_m3_h: float
    legit_night_m3_h: float
    leak_m3_h: float
    nrw_pct: float


def night_balance(mnf_m3_h: float, connections: int, inflow_m3_day: float,
                  apparent_loss_pct: float = 4.0) -> DmaBalance:
    """Gece minimum debisinden fiziksel kaçağı, oradan gelir getirmeyen su oranını tahmin eder.

    Kaçak gün boyunca basınca bağlı değişir; burada gece-gündüz faktörü 20 sa/gün (tipik) kullanılır.
    """
    legit = connections * LEGIT_NIGHT_L_PER_CONN_H / 1000.0
    leak = max(0.0, mnf_m3_h - legit)
    ndf_hours = 20.0  # gece-gündüz faktörü (sa/gün), basınç profilinden hesaplanacak
    real_loss_day = leak * ndf_hours
    apparent = inflow_m3_day * apparent_loss_pct / 100.0
    nrw = (real_loss_day + apparent) / inflow_m3_day * 100.0 if inflow_m3_day > 0 else 0.0
    return DmaBalance(inflow_m3_day, mnf_m3_h, legit, leak, nrw)


def favad_leak(leak0_m3_h: float, p0_bar: float, p1_bar: float, n1: float = FAVAD_N1) -> float:
    """FAVAD: L1 = L0 * (P1/P0)^N1"""
    if p0_bar <= 0 or p1_bar <= 0:
        raise ValueError("Basınç pozitif olmalı")
    return leak0_m3_h * (p1_bar / p0_bar) ** n1


def pressure_scenario(leak0_m3_h: float, avg_pressure_bar: float, critical_node_bar: float,
                      reduction_bar: float, unit_cost_tl: float, ndf_hours: float = 20.0) -> dict:
    """Basınç düşürme senaryosu: yıllık su ve TL tasarrufu, kritik düğüm kontrolü."""
    p1 = avg_pressure_bar - reduction_bar
    crit1 = critical_node_bar - reduction_bar
    leak1 = favad_leak(leak0_m3_h, avg_pressure_bar, p1)
    saved_m3_year = (leak0_m3_h - leak1) * ndf_hours * 365
    return {
        "leak_before_m3_h": round(leak0_m3_h, 1),
        "leak_after_m3_h": round(leak1, 1),
        "saved_m3_year": round(saved_m3_year),
        "saved_tl_year": round(saved_m3_year * unit_cost_tl),
        "critical_node_bar": round(crit1, 2),
        "feasible": crit1 >= MIN_SERVICE_PRESSURE_BAR,
        "model": f"FAVAD N1={FAVAD_N1}, gece-gündüz faktörü {ndf_hours} sa/gün, birim maliyet {unit_cost_tl} TL/m³",
        "note": "Üretimde EPANET/WNTR modeli kalibre edilerek kritik düğüm basıncı hidrolik olarak hesaplanır.",
    }
