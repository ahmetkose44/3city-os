"""İtfaiye kapsama analizi ve sevk önerisi."""
from .geo import haversine_km

# Kent içi ortalama müdahale hızı (km/sa) ve yol dolambaç katsayısı. TEMSİLİ:
# üretimde OSRM ile gerçek yol ağı üzerinden süre hesaplanır.
RESPONSE_SPEED_KMH = 32.0
DETOUR_FACTOR = 1.3
TARGET_MIN = 8.0  # hedef ulaşma süresi (dk)


def travel_min(lon1, lat1, lon2, lat2) -> float:
    return haversine_km(lon1, lat1, lon2, lat2) * DETOUR_FACTOR / RESPONSE_SPEED_KMH * 60.0


def coverage(stations: list[dict], areas: list[dict], target_min: float = TARGET_MIN) -> dict:
    """stations: [{id, lon, lat}], areas: [{id, lon, lat, population}] -> nüfus kapsaması."""
    covered = 0
    total = 0
    uncovered = []
    for a in areas:
        best = min((travel_min(s["lon"], s["lat"], a["lon"], a["lat"]) for s in stations), default=1e9)
        total += a["population"]
        if best <= target_min:
            covered += a["population"]
        else:
            uncovered.append({"id": a["id"], "name": a.get("name"), "minutes": round(best, 1),
                              "population": a["population"]})
    uncovered.sort(key=lambda x: -x["population"])
    return {
        "target_min": target_min,
        "population_total": total,
        "population_covered": covered,
        "coverage_pct": round(covered / total * 100, 1) if total else 0.0,
        "uncovered": uncovered,
        "model": f"Kuş uçuşu × {DETOUR_FACTOR}, {RESPONSE_SPEED_KMH} km/sa (OSRM ile değiştirilecek)",
    }


def best_new_station(stations: list[dict], areas: list[dict], candidates: list[dict]) -> dict | None:
    """Kapsamayı en çok artıran aday noktayı seçer (açgözlü arama)."""
    base = coverage(stations, areas)["population_covered"]
    best = None
    for c in candidates:
        cov = coverage(stations + [c], areas)["population_covered"]
        if best is None or cov > best["population_covered"]:
            best = {**c, "population_covered": cov, "gain": cov - base}
    return best


def nearest_station(stations: list[dict], lon: float, lat: float) -> dict | None:
    ranked = sorted(stations, key=lambda s: travel_min(s["lon"], s["lat"], lon, lat))
    if not ranked:
        return None
    s = ranked[0]
    return {**s, "eta_min": round(travel_min(s["lon"], s["lat"], lon, lat), 1)}
