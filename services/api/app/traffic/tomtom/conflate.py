"""Dış konum referanslarını kendi yol parçalarımıza (road.id) oturtma.

1. Kimlik: GERS (Overture) ya da OSM yol kimliği road tablosunda varsa doğrudan eşlenir.
2. OpenLR: konum referans noktaları kendi grafımızda en yakın düğüme oturtulur, ardışık noktalar arası en kısa
   yol alınır (OpenLR çözme yönteminin sadeleştirilmiş hali; yön ve sınıf uyumu puanla denetlenir).
3. Geometri (karo çizgileri, segment verisi): 12 m tampon içinde kalan ve çizgiye paralel uzanan parçalar
   (yolun en az %60'ı tamponda ve çizgi boyunca izdüşümü uzunluğunun en az %70'i).
Sonuç traffic_ref_map'te önbelleklenir; karo geometrisi değişmedikçe yeniden hesaplanmaz.
"""
from __future__ import annotations

import hashlib
import json
import math

from .. import graph as G
from . import openlr

GEOM_SQL = """
WITH l AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%(gj)s), 4326) AS g),
c AS (
  SELECT r.id, ST_Length(r.geom::geography) AS len,
         ST_Length(ST_Intersection(r.geom, ST_Buffer(l.g::geography, 12)::geometry)::geography) AS inside,
         abs(ST_LineLocatePoint(l.g, ST_EndPoint(r.geom)) - ST_LineLocatePoint(l.g, ST_StartPoint(r.geom)))
           * ST_Length(l.g::geography) AS along
  FROM road r, l
  WHERE r.geom && ST_Expand(l.g, 0.0003) AND ST_DWithin(r.geom::geography, l.g::geography, 12)
    AND r.class = ANY(%(classes)s)
)
SELECT id, inside / NULLIF(len, 0) AS cover FROM c
WHERE len > 0 AND inside >= 0.6 * len AND along >= 0.7 * len
"""
CLASSES = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential"]


def _key(prefix: str, payload: bytes) -> str:
    return prefix + hashlib.sha1(payload).hexdigest()[:24]


def _cached(conn, ref: str):
    r = conn.execute("SELECT road_ids, score FROM traffic_ref_map WHERE ref=%s", (ref,)).fetchone()
    if r is None:
        return None
    return (list(r["road_ids"]), float(r["score"])) if isinstance(r, dict) else (list(r[0]), float(r[1]))


def _store(conn, ref: str, ids: list[int], score: float):
    conn.execute("INSERT INTO traffic_ref_map (ref, road_ids, score) VALUES (%s,%s,%s) ON CONFLICT (ref) DO UPDATE "
                 "SET road_ids=EXCLUDED.road_ids, score=EXCLUDED.score, created_at=now()", (ref, ids, score))


def by_geometry(conn, line: list[tuple[float, float]]) -> tuple[list[int], float]:
    pts = [(round(x, 5), round(y, 5)) for x, y in line]
    ref = _key("g:", json.dumps(pts).encode())
    hit = _cached(conn, ref)
    if hit is not None:
        return hit
    rows = conn.execute(GEOM_SQL, {"gj": json.dumps({"type": "LineString", "coordinates": pts}),
                                   "classes": CLASSES}).fetchall()
    ids = [(r["id"] if isinstance(r, dict) else r[0]) for r in rows]
    covers = [float(r["cover"] if isinstance(r, dict) else r[1]) for r in rows]
    score = round(sum(covers) / len(covers), 3) if covers else 0.0
    _store(conn, ref, ids, score)
    return ids, score


def by_ids(conn, refs) -> tuple[list[int], str] | None:
    """flowpb.SegRef listesi → road.id (GERS ya da OSM)."""
    gers = [r.gers_hex for r in refs if r.type == "gers_id"]
    osm = [abs(r.id) for r in refs if r.type == "osm_way_id"]
    if gers:
        rows = conn.execute("SELECT id FROM road WHERE replace(lower(gers_id), '-', '') = ANY(%s)", (gers,)).fetchall()
        if rows:
            return [(r["id"] if isinstance(r, dict) else r[0]) for r in rows], "gers"
    if osm:
        rows = conn.execute("SELECT id FROM road WHERE osm_way_id = ANY(%s)", (osm,)).fetchall()
        if rows:
            return [(r["id"] if isinstance(r, dict) else r[0]) for r in rows], "osm"
    return None


class NodeIndex:
    """Graf düğümleri için ~110 m'lik ızgara dizini."""
    def __init__(self, g):
        self.g, self.cells = g, {}
        for n in g.adj:
            x, y = map(float, n.split(","))
            self.cells.setdefault((int(x * 1000), int(y * 1000)), []).append((n, x, y))

    def near(self, lon: float, lat: float, max_m: float = 40.0) -> list[tuple[float, str]]:
        cx, cy, out = int(lon * 1000), int(lat * 1000), []
        kx = 111320 * math.cos(math.radians(lat))
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for n, x, y in self.cells.get((cx + i, cy + j), ()):
                    d = math.hypot((x - lon) * kx, (y - lat) * 110540)
                    if d <= max_m:
                        out.append((d, n))
        return sorted(out)


def _bearing(a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = (b[0] - a[0]) * math.cos(math.radians(a[1]))
    return (math.degrees(math.atan2(dx, b[1] - a[1])) + 360) % 360


def by_openlr(conn, data: bytes, idx: NodeIndex | None = None) -> tuple[list[int], float]:
    ref = _key("o:", data)
    hit = _cached(conn, ref)
    if hit is not None:
        return hit
    g, _ = G.load(conn)
    idx = idx or NodeIndex(g)
    try:
        loc = openlr.decode(data)
    except ValueError:
        _store(conn, ref, [], 0.0)
        return [], 0.0
    nodes, pen = [], 0.0
    for p in loc.points:
        cands = idx.near(p.lon, p.lat)
        if not cands:
            _store(conn, ref, [], 0.0)
            return [], 0.0
        best, best_s = None, math.inf
        for d, n in cands[:6]:
            # uzaklık + yön uyumu. OpenLR'de yön LRP'den çizgi boyunca ~20 m ileriye (son noktada geriye) ölçülür;
            # graf iki yönlü olduğundan her iki durumda da düğümden komşulara bakmak yeterli.
            nx, ny = map(float, n.split(","))
            outs = [tuple(map(float, m.split(","))) for m in g.adj.get(n, ())]
            if not outs:
                continue
            diff = min(abs((_bearing((nx, ny), o) - p.bearing + 180) % 360 - 180) for o in outs)
            s = d + diff * 0.5
            if s < best_s:
                best, best_s = n, s
        nodes.append(best)
        pen += best_s
    ids: list[int] = []
    for a, b in zip(nodes, nodes[1:]):
        if a == b:
            continue
        _, path = g.shortest(a, b)
        if not path:
            _store(conn, ref, [], 0.0)
            return [], 0.0
        for k in path:
            rid = g.edges[k].id
            if not ids or ids[-1] != rid:
                ids.append(rid)
    score = round(max(0.3, 1 - pen / (60 * len(nodes))), 3)
    _store(conn, ref, ids, score)
    return ids, score
