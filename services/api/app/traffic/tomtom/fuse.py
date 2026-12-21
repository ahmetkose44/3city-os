"""Saf hesaplar (birim testli): hızdan yük oranı, kaynak birleştirme, kota aralığı."""
from __future__ import annotations

import math

# Hızdan yük oranına geçişte BPR'nin kent içi kalibrasyonu. Klasik α=0.15 otoyol içindir ve kavşak gecikmesini
# içermez; kent arterlerinde serbest akışın %50'si civarı kapasiteye karşılık gelir (α=1). TEMSİLİ: kamera
# sayımlarıyla aynı yolda TomTom hızı karşılaştırılarak ayarlanacak.
ALPHA, BETA = 1.0, 4.0


def x_from_rel(rel: float, closure: bool = False) -> float:
    """BPR tersinden yük oranı: t/t0 = 1/r = 1 + α·x⁴  →  x = ((1/r − 1)/α)^(1/4).
    α=1 ile r=0.7 → 0.81, r=0.5 → 1.0, r=0.2 → 1.41; en çok 1.6. Kapalı yol 2.0 (sınır dışı, haritada kırmızı)."""
    if closure:
        return 2.0
    r = min(max(rel, 0.05), 1.0)
    return min(((1 / r - 1) / ALPHA) ** (1 / BETA), 1.6)


def fuse_x(profile_x: float, rel: float | None, conf: float | None, closure: bool = False) -> float:
    """Gün içi profil tahmini ile TomTom hızını birleştirir. Akıcı yolda (r ≥ 0.9) hız akışı söylemez
    (boş da olabilir, kapasiteye yakın da), bu yüzden profil 0.75 ile sınırlanır; yavaşlamada BPR tersi
    güvenle ağırlıklanır."""
    if rel is None:
        return profile_x
    if closure:
        return 2.0
    c = min(max(conf if conf is not None else 0.6, 0.0), 1.0)
    tt = min(profile_x, 0.75) if rel >= 0.9 else max(x_from_rel(rel), 0.75)
    return c * tt + (1 - c) * profile_x


def poll_interval_s(requests_per_poll: int, monthly_budget: int, min_s: int = 300) -> int:
    """Bütçeyi ay boyunca eşit yayan yoklama aralığı (30 günlük ay)."""
    if monthly_budget <= 0 or requests_per_poll <= 0:
        return 0
    return max(min_s, math.ceil(requests_per_poll * 30 * 86400 / monthly_budget))


def rel_from_tile(props: dict) -> tuple[float | None, bool]:
    """Orbis: relative_speed; eski karo: traffic_level (göreli stilde 0-1). Kapalı yol bayrağı her ikisinde."""
    closure = bool(props.get("road_closure"))
    for k in ("relative_speed", "traffic_level"):
        v = props.get(k)
        if v is not None:
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            return (min(max(v, 0.0), 1.0), closure)
    return (None, closure)
