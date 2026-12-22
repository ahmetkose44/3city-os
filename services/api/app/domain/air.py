"""Hava kalitesi indeksi (HKİ). Ulusal HKİ PM10 eşikleri (µg/m³, 24 saatlik)."""

PM10_BANDS = [
    (50, "İyi", "ok"),
    (100, "Orta", "warn"),
    (260, "Hassas", "crit"),
    (400, "Sağlıksız", "crit"),
    (520, "Kötü", "crit"),
    (float("inf"), "Tehlikeli", "crit"),
]


def hki_pm10(pm10: float) -> dict:
    for limit, label, level in PM10_BANDS:
        if pm10 <= limit:
            return {"label": label, "level": level}
    raise AssertionError("unreachable")
