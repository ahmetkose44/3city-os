"""Coğrafi katmanlar: ilçe ve mahalle sınırları (GeoJSON), binalar/yollar/su (Mapbox Vector Tile)."""
from fastapi import APIRouter, HTTPException, Query, Response

from .. import addresses, city
from ..db import pool
from .common import Ident, Identity, feature_collection, tenant_tx

router = APIRouter(prefix="/api/v1/geo", tags=["geo"])


@router.get("/districts")
def districts(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT d.code AS id, d.name, d.tenant_id, ST_AsGeoJSON(d.geom, 5) AS geom, "
                         "(SELECT sum(population) FROM neighborhood n WHERE n.tenant_id = d.tenant_id) AS population "
                         "FROM district d").fetchall()
    return feature_collection(rows)


@router.get("/neighborhoods")
def neighborhoods(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT n.id, n.name, n.tenant_id, n.population, round(n.area_km2::numeric, 3) AS area_km2,
                   round((n.population / nullif(n.area_km2, 0))::numeric) AS density,
                   (SELECT count(*) FROM building b WHERE b.neighborhood_id = n.id) AS buildings,
                   (SELECT round(avg(CASE WHEN risk_class IN ('C','D') THEN 1 ELSE 0 END)::numeric, 3)
                      FROM building b WHERE b.neighborhood_id = n.id) AS risky_share,
                   ST_AsGeoJSON(n.geom, 5) AS geom
            FROM neighborhood n""").fetchall()
    # Resmî sınırı olmayan semtler, içinde bulundukları birimin bilgisinde görünür
    includes = city.ADMIN.get("includes", {})
    return feature_collection([{**r, "includes": ", ".join(includes.get(r["name"], [])) or None} for r in rows])


@router.get("/poi")
def poi():
    """Kurum noktaları (gerçek, Overture Places / OSM, ODbL): okul, sağlık, emniyet, kamu, valilik, belediye, park, ibadethane."""
    with pool().connection() as c:
        rows = c.execute("SELECT id, category, name, ST_AsGeoJSON(geom, 6) AS geom FROM poi").fetchall()
    return feature_collection(rows)


@router.get("/search")
def search(q: str = Query(min_length=2, max_length=100)):
    """Adres, sokak, yerleşim ve kurum araması. Yalnız yerel veri kullanılır; aranan metin dışarı gönderilmez."""
    with pool().connection() as c:
        return addresses.find(c, q)


LAYERS = {
    "buildings": ("SELECT id, class, height_m AS h, height_estimated AS est, risk_class AS risk, name, "
                  "neighborhood_id AS nb, ST_AsMVTGeom(ST_Transform(geom, 3857), b.env, 4096, 64, true) AS geom "
                  "FROM building, bounds b WHERE geom && b.env4326", 13),
    "roads": ("SELECT class, name, ST_AsMVTGeom(ST_Transform(geom, 3857), b.env, 4096, 64, true) AS geom "
              "FROM road, bounds b WHERE geom && b.env4326 AND (%(z)s >= 13 OR class IN "
              "('motorway','trunk','primary','secondary','tertiary','rail'))", 8),
    # Sokak adı etiketleri: aynı adlı parçalar birleştirilir ki ad sığacak uzunlukta çizgi olsun
    "streets": ("SELECT class, name, ST_AsMVTGeom(ST_Transform(ST_LineMerge(ST_Collect(geom)), 3857), b.env, 4096, 64, true) AS geom "
                "FROM road, bounds b WHERE geom && b.env4326 AND name IS NOT NULL AND class <> 'rail' AND (%(z)s >= 14 OR class IN "
                "('motorway','trunk','primary') OR (%(z)s = 13 AND class IN ('secondary','tertiary'))) GROUP BY class, name, b.env", 11),
    "water": ("SELECT subtype, name, ST_AsMVTGeom(ST_Transform(geom, 3857), b.env, 4096, 64, true) AS geom "
              "FROM water_body, bounds b WHERE geom && b.env4326", 6),
}


@router.get("/tiles/{layer}/{z}/{x}/{y}.pbf")
def tile(layer: str, z: int, x: int, y: int):
    """Vektör karo. Kamuya açık temel veri olduğundan kiracı filtresi uygulanmaz."""
    if layer not in LAYERS:
        raise HTTPException(404, "Bilinmeyen katman")
    sql, minzoom = LAYERS[layer]
    if z < minzoom or z > 18:
        return Response(b"", media_type="application/vnd.mapbox-vector-tile")
    q = (f"WITH bounds AS (SELECT ST_TileEnvelope(%(z)s,%(x)s,%(y)s) AS env, "
         f"ST_Transform(ST_TileEnvelope(%(z)s,%(x)s,%(y)s), 4326) AS env4326), "
         f"mvt AS ({sql}) SELECT ST_AsMVT(mvt.*, %(layer)s, 4096, 'geom') FROM mvt")
    with pool().connection() as c:
        data = c.execute(q, {"z": z, "x": x, "y": y, "layer": layer}).fetchone()
    blob = list(data.values())[0] if isinstance(data, dict) else data[0]
    return Response(bytes(blob or b""), media_type="application/vnd.mapbox-vector-tile",
                    headers={"Cache-Control": "public, max-age=3600"})
