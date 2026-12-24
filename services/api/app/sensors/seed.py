"""TEMSİLİ mikro hava sensörleri (60) ve akıllı direkler (80). Konumlar gerçek: yoğun yapılaşmış grid hücreleri ve ana yollar."""
import hashlib

from .. import city

AIR_N = 60
POLE_N = 80


def _h(s: str) -> float:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def seed_sensors(cur):
    cur.execute("SELECT count(*) FROM air_sensor")
    if not cur.fetchone()[0]:
        # en yoğun 320 hücreyi 60 komşu gruba ayır, her gruptan en yoğun hücreye bir sensör
        cur.execute(f"""
          WITH top AS (SELECT id, tenant_id, neighborhood_id, buildings, ST_Centroid(geom) AS c FROM grid_cell ORDER BY buildings DESC LIMIT 320),
          k AS (SELECT *, ST_ClusterKMeans(c, {AIR_N}) OVER () AS g FROM top)
          SELECT DISTINCT ON (g) id, tenant_id, neighborhood_id, ST_X(c), ST_Y(c) FROM k ORDER BY g, buildings DESC""")
        for no, (cell, tenant, nb, x, y) in enumerate(sorted(cur.fetchall()), 1):
            sid = f"HK-{no:03d}"
            r = _h(sid)
            bias = 1.9 + 0.4 * r if r > 0.95 else 0.75 + 0.55 * r   # birkaç sensörün çevresinde güçlü yerel kaynak
            cur.execute("""INSERT INTO air_sensor (id, tenant_id, neighborhood_id, grid_cell_id, source_bias, geom)
                           VALUES (%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326))""",
                        (sid, tenant, nb, cell, bias, x + (_h(sid + "x") - .5) * 0.002, y + (_h(sid + "y") - .5) * 0.002))
    cur.execute("SELECT count(*) FROM smart_pole")
    if not cur.fetchone()[0]:
        cur.execute(f"""
          SELECT r.name, ST_X(p), ST_Y(p) FROM (
            SELECT id, name, ST_LineInterpolatePoint(ST_GeometryN(ST_Multi(geom), 1), 0.5) AS p FROM road
            WHERE class IN ('trunk','primary','secondary') AND name IS NOT NULL AND ST_Length(geom::geography) > 120) r
          WHERE EXISTS (SELECT 1 FROM grid_cell g WHERE ST_Contains(g.geom, r.p))
          ORDER BY md5(r.id::text) LIMIT {POLE_N}""")
        for no, (road, x, y) in enumerate(cur.fetchall(), 1):
            pid = f"AD-{no:03d}"
            f = lambda k, p: _h(pid + k) < p  # noqa: E731
            cur.execute("""INSERT INTO smart_pole (id, tenant_id, road_name, has_camera, has_air, has_noise, has_5g, has_ev, has_sos, led_w, geom)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326))""",
                        (pid, city.METRO, road, f("cam", .6), f("air", .4), f("noise", .4), f("5g", .25), f("ev", .15), f("sos", .5),
                         [90, 120, 150][int(_h(pid + "w") * 3)], x, y))


def reset_sensors(cur):
    cur.execute("DELETE FROM pole_event WHERE pole_id IN (SELECT id FROM smart_pole WHERE is_mock)")
    cur.execute("DELETE FROM smart_pole WHERE is_mock")
    cur.execute("DELETE FROM air_hotspot WHERE sensor_id IN (SELECT id FROM air_sensor WHERE is_mock)")
    cur.execute("DELETE FROM air_reading WHERE sensor_id IN (SELECT id FROM air_sensor WHERE is_mock)")
    cur.execute("DELETE FROM air_sensor WHERE is_mock")
