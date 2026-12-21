"""Black Marble (VNP46A2 ve NRT eşleri) HDF5 dosyasından Malatya penceresini okur.

Dosyalar 10°×10° karolardır (2400×2400 piksel, 15 yay saniyesi ≈ 460 m). Malatya h21v05 karosundadır
(30–40° D, 30–40° K). Veri kümesi adları sürüme göre farklı gruplarda durduğu için ada göre aranır.
"""
from __future__ import annotations

import re

import numpy as np

PIX = 240                       # derece başına piksel
TILE_RE = re.compile(r"\.h(\d{2})v(\d{2})\.")
DATE_RE = re.compile(r"\.A(\d{4})(\d{3})\.")

RADIANCE = ("DNB_BRDF-Corrected_NTL",)          # boşluk doldurulmamış: kesintiyi geçmiş gecelerle örtmez
QUALITY = ("Mandatory_Quality_Flag",)
SNOW = ("Snow_Flag",)
GOOD_QF = (0, 1)                 # 0: yüksek kalite kalıcı ışık, 1: yüksek kalite geçici ışık; 2: zayıf, 255: veri yok


def tile_of(name: str) -> tuple[int, int] | None:
    m = TILE_RE.search(name)
    return (int(m.group(1)), int(m.group(2))) if m else None


def night_of(name: str):
    """Dosya adındaki AYYYYDDD tarihini döndürür (gece = o UTC günü, geçiş ≈ 22:30 UTC / 01:30 TSİ)."""
    from datetime import date, timedelta
    m = DATE_RE.search(name)
    if not m:
        return None
    return date(int(m.group(1)), 1, 1) + timedelta(days=int(m.group(2)) - 1)


def tiles_for_bbox(bbox: tuple[float, float, float, float]) -> list[str]:
    w, s, e, n = bbox
    out = []
    for h in range(int((w + 180) // 10), int((e + 180) // 10) + 1):
        for v in range(int((90 - n) // 10), int((90 - s) // 10) + 1):
            out.append(f"h{h:02d}v{v:02d}")
    return out


def window(tile: tuple[int, int], bbox: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    """Karonun içinde bbox'u kapsayan satır/sütun aralığı: (r0, r1, c0, c1), uçlar dahil değil."""
    h, v = tile
    lon0, lat0 = -180 + h * 10, 90 - v * 10
    w, s, e, n = bbox
    c0 = max(0, int(np.floor((w - lon0) * PIX)))
    c1 = min(10 * PIX, int(np.ceil((e - lon0) * PIX)))
    r0 = max(0, int(np.floor((lat0 - n) * PIX)))
    r1 = min(10 * PIX, int(np.ceil((lat0 - s) * PIX)))
    return r0, r1, c0, c1


def pixel_centres(tile: tuple[int, int], win: tuple[int, int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    h, v = tile
    lon0, lat0 = -180 + h * 10, 90 - v * 10
    r0, r1, c0, c1 = win
    cols = np.arange(c0, c1)
    rows = np.arange(r0, r1)
    lon = lon0 + (cols + 0.5) / PIX
    lat = lat0 - (rows + 0.5) / PIX
    lon2, lat2 = np.meshgrid(lon, lat)
    return lon2.ravel(), lat2.ravel()


def _find(f, names: tuple[str, ...]):
    found = []

    def visit(path, obj):
        if hasattr(obj, "shape") and path.rsplit("/", 1)[-1] in names:
            found.append(obj)
    f.visititems(visit)
    return found[0] if found else None


def _attr(ds, *keys):
    for k in keys:
        if k in ds.attrs:
            v = ds.attrs[k]
            v = v[0] if hasattr(v, "__len__") and not isinstance(v, (str, bytes)) and len(v) else v
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
    return None


def read(path: str, name: str, bbox) -> dict:
    """Pencereyi okur. Dönen: lon, lat, rad (NaN = geçersiz), good (bool), snow (bool) dizileri, düz."""
    import h5py
    tile = tile_of(name)
    if tile is None:
        raise ValueError(f"dosya adında karo yok: {name}")
    win = window(tile, bbox)
    r0, r1, c0, c1 = win
    with h5py.File(path, "r") as f:
        ds = _find(f, RADIANCE)
        if ds is None:
            raise ValueError("DNB_BRDF-Corrected_NTL veri kümesi bulunamadı")
        raw = ds[r0:r1, c0:c1].astype("float64")
        fill = _attr(ds, "_FillValue", "_fillvalue")
        scale = _attr(ds, "scale_factor") or 1.0
        offset = _attr(ds, "add_offset") or 0.0
        rad = raw * scale + offset
        bad = ~np.isfinite(raw)
        if fill is not None:
            bad |= np.isclose(raw, fill)
        qd = _find(f, QUALITY)
        qf = qd[r0:r1, c0:c1] if qd is not None else np.zeros(raw.shape, dtype="uint8")
        sd = _find(f, SNOW)
        snow = (sd[r0:r1, c0:c1] == 1) if sd is not None else np.zeros(raw.shape, dtype=bool)
    good = np.isin(qf, GOOD_QF) & ~bad & (rad >= 0)
    rad = np.where(good, rad, np.nan)
    lon, lat = pixel_centres(tile, win)
    return {"lon": lon, "lat": lat, "rad": rad.ravel(), "good": good.ravel(), "snow": snow.ravel()}


def aggregate(cell_idx: np.ndarray, rad: np.ndarray, good: np.ndarray, snow: np.ndarray,
              cell_ids: list[str]) -> list[dict]:
    """Piksel → hücre eşlemesine göre hücre başına ortalama ışık ve oranlar. cell_idx -1 = hücre dışı."""
    out = []
    inside = cell_idx >= 0
    idx = cell_idx[inside]
    r, g, s = rad[inside], good[inside], snow[inside]
    n = np.bincount(idx, minlength=len(cell_ids))
    ng = np.bincount(idx, weights=g.astype(float), minlength=len(cell_ids))
    ns = np.bincount(idx, weights=s.astype(float), minlength=len(cell_ids))
    sr = np.bincount(idx, weights=np.where(g, r, 0.0), minlength=len(cell_ids))
    for i, cid in enumerate(cell_ids):
        if n[i] == 0:
            continue
        out.append({"cell_id": cid, "pixels": int(n[i]), "valid_frac": round(float(ng[i] / n[i]), 3),
                    "snow_frac": round(float(ns[i] / n[i]), 3),
                    "radiance": round(float(sr[i] / ng[i]), 3) if ng[i] else None})
    return out
