"""Deprem senaryosu: KABA GÖSTERİM MODELİ.

Yer hareketi ve kırılganlık katsayıları temsilidir; karar için kullanılamaz.
Üretimde OpenQuake (AFAD TDTH, yerel zemin büyütmesi, bina envanteri) ile değiştirilecek.
"""
import math

from .. import demo
from .geo import point_line_km

# Kaynak faylar (yaklaşık izler, lon/lat). Konumlar MTA diri fay haritasıyla doğrulanmalı.
FAULTS = {
    "puturge": {"name": "DAFZ Pütürge segmenti", "line": [[38.70, 38.18], [38.87, 38.20], [39.05, 38.30]]},
    "erkenek": {"name": "DAFZ Erkenek segmenti", "line": [[37.95, 37.95], [38.20, 38.05], [38.40, 38.10]]},
    "malatya": {"name": "Malatya Fayı", "line": [[38.10, 38.10], [38.18, 38.30], [38.22, 38.55]]},
}

demo.apply("domain.quake", globals())

# Bina sınıfı kırılganlık eğrileri: (ağır hasar medyan PGA [g], beta). TEMSİLİ.
FRAGILITY = {"A": (1.2, 0.6), "B": (0.8, 0.62), "C": (0.45, 0.65), "D": (0.25, 0.7)}


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def pga_g(magnitude: float, distance_km: float, site_amp: float = 1.0) -> float:
    """Basit azalım ilişkisi (gösterim amaçlı)."""
    return math.exp(0.6 * magnitude - math.log(distance_km + 12) - 2.4) * site_amp


def damage_probs(pga: float, cls: str) -> tuple[float, float]:
    med, beta = FRAGILITY[cls]
    heavy = phi(math.log(pga / med) / beta)
    moderate_or_worse = phi(math.log(pga / (med * 0.45)) / beta)
    return heavy, max(0.0, moderate_or_worse - heavy)


def run(magnitude: float, fault: str, neighborhoods: list[dict]) -> dict:
    """neighborhoods: [{id, name, lon, lat, units: {A:n,B:n,C:n,D:n}, population}]"""
    if fault not in FAULTS:
        raise ValueError(f"Bilinmeyen fay: {fault}")
    if not 4.5 <= magnitude <= 8.0:
        raise ValueError("Büyüklük 4.5-8.0 aralığında olmalı")
    line = FAULTS[fault]["line"]
    per = []
    heavy_total = moderate_total = 0.0
    for n in neighborhoods:
        d = point_line_km(n["lon"], n["lat"], line) + 5.0  # +5 km: ortalama odak derinliği etkisi
        pga = pga_g(magnitude, d)
        h = m = 0.0
        for cls, count in n["units"].items():
            ph, pm = damage_probs(pga, cls)
            h += count * ph
            m += count * pm
        units = sum(n["units"].values()) or 1
        per.append({"id": n["id"], "name": n["name"], "pga_g": round(pga, 3),
                    "heavy_units": round(h), "moderate_units": round(m), "heavy_ratio": round(h / units, 4)})
        heavy_total += h
        moderate_total += m
    persons_per_unit = 3.3  # TÜİK ortalama hane büyüklüğü (yaklaşık)
    displaced = heavy_total * persons_per_unit + moderate_total * persons_per_unit * 0.35
    per.sort(key=lambda x: -x["heavy_ratio"])
    return {
        "magnitude": magnitude,
        "fault": FAULTS[fault]["name"],
        "fault_line": line,
        "pga_max_g": max((p["pga_g"] for p in per), default=0),
        "heavy_damage_units": round(heavy_total),
        "moderate_damage_units": round(moderate_total),
        "displaced_people": round(displaced),
        "injured_rough": round(heavy_total * persons_per_unit * 0.035),
        "neighborhoods": per,
        "model": "quake-demo-0.1 (kaba gösterim, OpenQuake ile değiştirilecek)",
    }
