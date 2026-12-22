"""OpenLR ikili çizgi konum referansı çözücü (sürüm 3, OpenLR Whitepaper 1.5 bölüm 6).

Yalnız konum referans noktalarını (LRP) çıkarır; yol ağına oturtma `conflate.openlr_to_roads` ile, kendi
grafımızda ardışık LRP'ler arasında en kısa yol bulunarak yapılır (TomTom'un harita sürümüne bağımlılık yok).
"""
from __future__ import annotations

import base64
from dataclasses import dataclass


@dataclass
class LRP:
    lon: float
    lat: float
    frc: int            # işlevsel yol sınıfı 0 (otoyol) .. 7
    fow: int            # yol biçimi
    bearing: float      # derece, sektör ortası
    lfrcnp: int | None  # sonraki noktaya kadar en düşük FRC
    dnp_m: float | None # sonraki noktaya uzaklık (m)


@dataclass
class LineLocation:
    points: list[LRP]
    pos_offset: float   # ilk parçanın oranı (0-1)
    neg_offset: float


def _int(b: bytes) -> int:
    return int.from_bytes(b, "big", signed=True)


def _abs(v: int) -> float:
    s = 1 if v > 0 else -1 if v < 0 else 0
    return (v - s * 0.5) * 360.0 / (1 << 24)


def decode(data: bytes | str) -> LineLocation:
    if isinstance(data, str):
        data = base64.b64decode(data)
    if len(data) < 16:
        raise ValueError("OpenLR verisi çok kısa")
    status = data[0]
    version, has_attr, is_point, area = status & 7, (status >> 3) & 1, (status >> 5) & 1, ((status >> 4) & 1) | ((status >> 5) & 2)
    if version not in (2, 3) or not has_attr or is_point or area:
        raise ValueError("yalnız çizgi konumu (line location) desteklenir")
    lon, lat = _abs(_int(data[1:4])), _abs(_int(data[4:7]))
    a1, a2, a3 = data[7], data[8], data[9]
    pts = [LRP(round(lon, 6), round(lat, 6), (a1 >> 3) & 7, a1 & 7, (a2 & 31) * 11.25 + 5.625, (a2 >> 5) & 7, (a3 + 0.5) * 58.6)]
    # son LRP'nin konumu: uzunluktan ofset baytlarını çıkararak bulunur (ofset bayrakları son LRP'nin 4. özniteliğinde)
    for off in (0, 1, 2):
        rest = len(data) - 10 - off - 6
        if rest >= 0 and rest % 7 == 0:
            a4 = data[10 + rest + 5]
            if ((a4 >> 6) & 1) + ((a4 >> 5) & 1) == off:
                break
    else:
        raise ValueError("OpenLR uzunluğu tutarsız")
    i = 10
    for _ in range(rest // 7):
        lon += _int(data[i:i + 2]) / 100000.0
        lat += _int(data[i + 2:i + 4]) / 100000.0
        b1, b2, b3 = data[i + 4], data[i + 5], data[i + 6]
        pts.append(LRP(round(lon, 6), round(lat, 6), (b1 >> 3) & 7, b1 & 7, (b2 & 31) * 11.25 + 5.625, (b2 >> 5) & 7,
                       (b3 + 0.5) * 58.6))
        i += 7
    lon += _int(data[i:i + 2]) / 100000.0
    lat += _int(data[i + 2:i + 4]) / 100000.0
    b1, b4 = data[i + 4], data[i + 5]
    pts.append(LRP(round(lon, 6), round(lat, 6), (b1 >> 3) & 7, b1 & 7, (b4 & 31) * 11.25 + 5.625, None, None))
    i += 6
    pos = neg = 0.0
    if (b4 >> 6) & 1:
        pos = (data[i] + 0.5) / 256
        i += 1
    if (b4 >> 5) & 1:
        neg = (data[i] + 0.5) / 256
    return LineLocation(pts, pos, neg)
