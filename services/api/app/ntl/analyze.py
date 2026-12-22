"""Gece ışığı karşılaştırması: bu gece, aynı hücrenin son 30 iyi gecesinin ortancasıyla kıyaslanır.

Kurallar (docs/nasa-gece-isigi.md):
- geçerli piksel oranı < %60 ise "bulutlu" (karar verilmez)
- en az 5 iyi gece yoksa "veri_az"; ortanca ışık < 5 nW ise "karanlik" (kırsal hücrelerde oran gürültülü)
- oran < 0,5 ise "olasi_kesinti", < 0,75 ise "dusus", yoksa "normal"
"""
from __future__ import annotations

from statistics import median

MIN_VALID = 0.6
MAX_SNOW = 0.3
MIN_BASE_NIGHTS = 5
MIN_BASE_RAD = 5.0
BASE_NIGHTS = 30
OUTAGE = 0.5
DROP = 0.75


def best_per_night(rows: list[dict]) -> dict[str, dict]:
    """Aynı gece birden çok uydu varsa her hücre için geçerli oranı en yüksek olanı seç. Anahtar: tarih (ISO)."""
    best: dict[str, dict] = {}
    for r in rows:
        k = str(r["night"])
        if k not in best or (r["valid_frac"], r["radiance"] is not None) > (best[k]["valid_frac"], best[k]["radiance"] is not None):
            best[k] = r
    return best


def good(r: dict) -> bool:
    return r["radiance"] is not None and r["valid_frac"] >= MIN_VALID and (r.get("snow_frac") or 0) <= MAX_SNOW


def assess(history: list[dict], night: str | None = None) -> dict:
    """history: bir hücrenin gece kayıtları (her ürün). night verilmezse en son gece değerlendirilir."""
    best = best_per_night(history)
    if not best:
        return {"status": "veri_yok"}
    nights = sorted(best)
    night = night or nights[-1]
    cur = best.get(night)
    if cur is None:
        return {"status": "veri_yok", "night": night}
    base_vals = [best[n]["radiance"] for n in nights if n < night and good(best[n])][-BASE_NIGHTS:]
    base = median(base_vals) if base_vals else None
    out = {"night": night, "product": cur["product"], "radiance": cur["radiance"], "valid_frac": cur["valid_frac"],
           "snow_frac": cur.get("snow_frac") or 0, "baseline": round(base, 3) if base is not None else None,
           "base_nights": len(base_vals), "ratio": None}
    if not good(cur):
        out["status"] = "karli" if (cur.get("snow_frac") or 0) > MAX_SNOW and cur["valid_frac"] >= MIN_VALID else "bulutlu"
        return out
    if base is None or len(base_vals) < MIN_BASE_NIGHTS:
        out["status"] = "veri_az"
        return out
    if base < MIN_BASE_RAD:             # kırsal ya da seyrek yerleşim: oran gürültülü
        out["status"] = "karanlik"
        return out
    ratio = cur["radiance"] / base
    out["ratio"] = round(ratio, 3)
    out["status"] = "olasi_kesinti" if ratio < OUTAGE else ("dusus" if ratio < DROP else "normal")
    return out


LABELS = {"olasi_kesinti": "Olası kesinti", "dusus": "Işıkta düşüş", "normal": "Normal", "bulutlu": "Bulutlu, karar yok",
          "karli": "Karlı, karar yok", "veri_az": "Karşılaştırma için gece az", "karanlik": "Işık çok az, karar yok", "veri_yok": "Veri yok"}
