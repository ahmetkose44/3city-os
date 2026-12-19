"""Basit coğrafi yardımcılar (WGS84)."""
import math

R_EARTH_KM = 6371.0088


def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(math.sqrt(a))


def point_segment_km(px, py, ax, ay, bx, by) -> float:
    """Noktanın bir doğru parçasına yaklaşık uzaklığı (yerel düzlem yaklaşımı)."""
    kx = 111.32 * math.cos(math.radians(py))
    ky = 110.57
    x, y = (px - ax) * kx, (py - ay) * ky
    dx, dy = (bx - ax) * kx, (by - ay) * ky
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, (x * dx + y * dy) / L2))
    return math.hypot(x - t * dx, y - t * dy)


def point_line_km(px, py, line) -> float:
    return min(point_segment_km(px, py, *line[i], *line[i + 1]) for i in range(len(line) - 1))
