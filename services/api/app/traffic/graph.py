"""PostGIS yol ağından yönlü graf. Overture yol parçaları kavşak noktalarında bölünmüş olduğundan uç noktalar
5 ondalık basamağa (~1 m) yuvarlanarak düğüm yapılır. Tek yön bilgisi tabloda yok: her parça iki yönlü kabul edilir
(belediye yol envanteri gelince düzeltilecek)."""
from __future__ import annotations

import json
import threading

from .. import city
from .model import ROAD_CLASS, Edge, Graph

BBOX = city.area("traffic")          # kent merkezi ve çevre yolları (lon_min, lat_min, lon_max, lat_max)
MAJOR = {"trunk", "primary", "secondary", "tertiary"}
CLASS_TR = {"trunk": "çevre yolu", "primary": "ana cadde", "secondary": "cadde", "tertiary": "bağlantı yolu",
            "unclassified": "yol", "residential": "mahalle sokağı", "living_street": "yaya öncelikli sokak"}

_lock = threading.Lock()
_cache: dict = {}


def node_key(x: float, y: float) -> str:
    return f"{x:.5f},{y:.5f}"


GRAPH_SQL = """
SELECT r.id, r.class, r.name, ST_Length(r.geom::geography) AS len,
       ST_X(ST_StartPoint(r.geom)) AS ax, ST_Y(ST_StartPoint(r.geom)) AS ay,
       ST_X(ST_EndPoint(r.geom)) AS bx, ST_Y(ST_EndPoint(r.geom)) AS by,
       ST_AsGeoJSON(r.geom, 5) AS gj,
       EXISTS (SELECT 1 FROM poi p WHERE p.category = 'okul'
               AND ST_DWithin(p.geom, r.geom, 0.0016)) AS school   -- ~150 m (derece; uzamsal indeks kullanır)
FROM road r
WHERE r.class = ANY(%(classes)s) AND r.geom && ST_MakeEnvelope(%(x0)s, %(y0)s, %(x1)s, %(y1)s, 4326)
"""


JUNCTION_MIN_LEGS = 4


def build(rows) -> tuple[Graph, dict]:
    g, geoms = Graph(), {}
    for r in rows:
        c = ROAD_CLASS[r["class"]]
        u, v = node_key(r["ax"], r["ay"]), node_key(r["bx"], r["by"])
        if u == v or r["len"] < 1:
            continue
        sens = "okul" if r["school"] and r["class"] not in MAJOR - {"tertiary"} else (
            "mahalle" if r["class"] in ("residential", "living_street") else None)
        for a, b in ((u, v), (v, u)):
            g.add(Edge(r["id"], a, b, r["class"], r["name"], float(r["len"]), c["cap"], c["vf"], sens))
        geoms[r["id"]] = json.loads(r["gj"])["coordinates"]
    # sinyalize kavşak varsayımı: en az 4 ana yol kolunun buluştuğu düğüm (dört kollu ana yol kavşağı); oraya giren
    # kenara kavşak gecikmesi eklenir. 3 kollu T kavşakların çoğu sinyalsizdir: TomTom güzergâh karşılaştırmasında
    # 3 kolla sayım km başına 2-5 kavşak verip süreyi şişiriyordu. Gerçek sinyal envanteri gelince ona bağlanmalı.
    deg: dict[str, int] = {}
    for (a, b), e in g.edges.items():
        if e.cls in MAJOR:
            deg[b] = deg.get(b, 0) + 1
    for (a, b), e in g.edges.items():
        if deg.get(b, 0) >= JUNCTION_MIN_LEGS and e.cls in MAJOR | {"unclassified", "residential"}:
            e.junction = True
    return g, geoms


def load(conn) -> tuple[Graph, dict]:
    """Graf bir kez kurulur ve bellekte tutulur (yaklaşık 16 bin parça, ~1 sn)."""
    with _lock:
        if "g" not in _cache:
            rows = conn.execute(GRAPH_SQL, {"classes": list(ROAD_CLASS), "x0": BBOX[0], "y0": BBOX[1],
                                            "x1": BBOX[2], "y1": BBOX[3]}).fetchall()
            _cache["g"], _cache["geoms"] = build(rows)
        return _cache["g"], _cache["geoms"]


def label(e: Edge) -> str:
    return e.name or CLASS_TR.get(e.cls, e.cls)


def route_name(g: Graph, path) -> str:
    names: list[str] = []
    for k in path:
        e = g.edges[k]
        if e.length_m < 40 and not e.name:
            continue
        n = label(e)
        if not names or names[-1] != n:
            names.append(n)
    # çok uzun adları kısalt: ilk, en uzun kullanılan ve son ad
    return " → ".join(names if len(names) <= 4 else [names[0], "…", *names[-2:]])
