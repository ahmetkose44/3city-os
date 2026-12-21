"""Mapbox Vector Tile (v2) çözücü: TomTom akış karosu katmanı "Traffic flow".

Karo koordinatları (0..extent) → boylam/enlem (Web Mercator, XYZ şeması).
"""
from __future__ import annotations

import math

from .wire import f32, f64, fields, packed_varints, signed64, zigzag


def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    n = 2 ** z

    def lat(yy):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def lonlat_to_tile(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def tiles_for_bbox(bbox: tuple[float, float, float, float], z: int) -> list[tuple[int, int, int]]:
    x0, y1 = lonlat_to_tile(bbox[0], bbox[1], z)
    x1, y0 = lonlat_to_tile(bbox[2], bbox[3], z)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def _value(b: bytes):
    for no, _, v in fields(b):
        if no == 1:
            return v.decode()
        if no == 2:
            return f32(v)
        if no == 3:
            return f64(v)
        if no in (4, 5):
            return signed64(v)
        if no == 6:
            return zigzag(v)
        if no == 7:
            return bool(v)
    return None


def _geometry(cmds: list[int]) -> list[list[tuple[int, int]]]:
    """Komut akışı → parçalar (çizgi için). MoveTo yeni parça açar, LineTo ekler, ClosePath ilk noktayı ekler."""
    parts: list[list[tuple[int, int]]] = []
    x = y = i = 0
    while i < len(cmds):
        cmd, count = cmds[i] & 7, cmds[i] >> 3
        i += 1
        if cmd == 7:
            if parts and parts[-1]:
                parts[-1].append(parts[-1][0])
            continue
        for _ in range(count):
            x += zigzag(cmds[i])
            y += zigzag(cmds[i + 1])
            i += 2
            if cmd == 1:
                parts.append([(x, y)])
            elif parts:
                parts[-1].append((x, y))
    return parts


def decode(data: bytes, z: int, x: int, y: int, layer_name: str | None = None) -> list[dict]:
    """Karo → [{"layer", "props", "lines": [[(lon, lat), ...], ...]}]."""
    w, s, e, n = tile_bounds(z, x, y)
    my0, my1 = math.log(math.tan(math.pi / 4 + math.radians(s) / 2)), math.log(math.tan(math.pi / 4 + math.radians(n) / 2))
    out = []
    for no, _, lb in fields(data):
        if no != 3:
            continue
        name, keys, vals, feats, extent = "", [], [], [], 4096
        for lno, _, v in fields(lb):
            if lno == 1:
                name = v.decode()
            elif lno == 2:
                feats.append(v)
            elif lno == 3:
                keys.append(v.decode())
            elif lno == 4:
                vals.append(_value(v))
            elif lno == 5:
                extent = v
        if layer_name and name != layer_name:
            continue
        for fb in feats:
            tags, gtype, geom = [], 0, []
            for fno, _, v in fields(fb):
                if fno == 2:
                    tags = packed_varints(v)
                elif fno == 3:
                    gtype = v
                elif fno == 4:
                    geom = packed_varints(v)
            if gtype != 2:          # yalnız çizgiler
                continue
            props = {keys[tags[k]]: vals[tags[k + 1]] for k in range(0, len(tags) - 1, 2)}
            lines = []
            for part in _geometry(geom):
                pts = []
                for px, py in part:
                    lon = w + (e - w) * px / extent
                    my = my1 - (my1 - my0) * py / extent
                    lat = math.degrees(2 * math.atan(math.exp(my)) - math.pi / 2)
                    pts.append((round(lon, 6), round(lat, 6)))
                if len(pts) >= 2:
                    lines.append(pts)
            if lines:
                out.append({"layer": name, "props": props, "lines": lines})
    return out
