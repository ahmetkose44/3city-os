"""Grid = mahalle, görevli = mahalle muhtarı.

data/geo/mahalle_grid.json (scripts/overture/muhtar_grid.py üretir) her mahalle için sınır ve belediye sitesinde
yayımlanan muhtar adını, kaynağı ve tarihi taşır. Telefonlar depoda tutulmaz: varsa MUHTAR_CONTACTS_FILE
(varsayılan /data/private/muhtar-iletisim.csv; ilce, mahalle, telefon, kaynak, tarih) okunur.

Mevcut kurulumda 500 m kare hücreler varsa bir kez dönüştürülür: devriyeler, sensörler ve şikâyetler yeni mahalle
hücresine konumla taşınır, kare hücreler silinir. Muhtarlar gerçek kişidir: TEMSİLİ devriye ve bildirim üretilmez.
"""
import csv
import json
import os
import re

from .. import config

TENANT = {"bg": "battalgazi", "ys": "yesilyurt"}
CODE = {"bg": "BG", "ys": "YS"}
DIST_NAME = {"Battalgazi": "bg", "Yeşilyurt": "ys"}


def slug(s: str) -> str:
    s = s.replace("İ", "I").replace("ı", "i").upper().translate(str.maketrans("ÇĞÖŞÜÂÎÛ", "CGOSUAIU"))
    return re.sub(r"[^A-Z0-9]+", "-", re.sub(r"\(.*?\)", "", s)).strip("-")


def contacts_path() -> str:
    return os.environ.get("MUHTAR_CONTACTS_FILE", "/data/private/muhtar-iletisim.csv")


def load_contacts() -> dict:
    p = contacts_path()
    if not os.path.exists(p):
        return {}
    out = {}
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            d = DIST_NAME.get(r.get("ilce", "").strip())
            if d and r.get("telefon"):
                out[(d, slug(r["mahalle"]))] = (r["telefon"].strip(), r.get("kaynak"), r.get("tarih") or None)
    return out


def _one(cur, q, p=None):
    cur.execute(q, p)
    r = cur.fetchone()
    return (r[0] if not isinstance(r, dict) else next(iter(r.values()))) if r else None


def seed(cur) -> None:
    path = os.path.join(config.GEO_DIR, "mahalle_grid.json")
    if not os.path.exists(path):
        print("mahalle_grid.json yok; grid kare hücrelerle kalıyor.")
        return
    if not _one(cur, "SELECT count(*) FROM grid_cell WHERE kind = 'mahalle'"):
        _convert(cur, json.load(open(path, encoding="utf-8")))
    n = update_contacts(cur)
    print(f"Muhtar iletişim bilgisi: {n} kayıt" if n else "Muhtar iletişim dosyası yok; telefonlar boş.")


def _convert(cur, data: dict) -> None:
    rows = [r for r in data["mahalleler"] if r.get("geom")]
    print(f"Grid mahalle hücrelerine çevriliyor: {len(rows)} mahalle...")
    for r in rows:
        d, s = r["district"], slug(r["mahalle_kaynak"])
        cell_id, oid, tenant = f"M-{CODE[d]}-{s}", f"MHT-{CODE[d]}-{s}", TENANT[d]
        gj = json.dumps(r["geom"])
        cur.execute("""INSERT INTO field_team (id, tenant_id, name, unit, is_mock, person_name, source_url, source_date, geom)
                       VALUES (%s,%s,%s,'muhtar',false,%s,%s,%s, ST_PointOnSurface(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)))
                       ON CONFLICT (id) DO UPDATE SET person_name = EXCLUDED.person_name, name = EXCLUDED.name,
                         source_url = EXCLUDED.source_url, source_date = EXCLUDED.source_date""",
                    (oid, tenant, f"{r['mahalle']} Muhtarı {r['muhtar']}", r["muhtar"], r["kaynak"], r["kaynak_tarihi"], gj))
        nb = None
        if r.get("harita_adi"):
            nb = _one(cur, "SELECT id FROM neighborhood WHERE name = %s AND tenant_id = %s LIMIT 1", (r["harita_adi"], tenant))
        cur.execute("""INSERT INTO grid_cell (id, tenant_id, neighborhood_id, officer_id, buildings, population_est, geom,
                                              kind, name, geom_source)
                       SELECT %(id)s, %(t)s, %(nb)s, %(o)s,
                              (SELECT count(*) FROM building b WHERE ST_Contains(g.geom, ST_Centroid(b.geom))),
                              coalesce((SELECT population FROM neighborhood WHERE id = %(nb)s), 0),
                              g.geom, 'mahalle', %(name)s, %(src)s
                       FROM (SELECT ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%(gj)s),4326)), 3)) AS geom) g
                       ON CONFLICT (id) DO NOTHING""",
                    {"id": cell_id, "t": tenant, "nb": nb, "o": oid, "gj": gj, "name": r["mahalle"], "src": r["geom_kaynagi"]})
    # eski kare hücrelere bağlı kayıtları konumla taşı (TEMSİLİ devriyeler taşınmaz, silinir: muhtar adına görünmesin)
    cur.execute("DELETE FROM grid_patrol WHERE is_mock AND cell_id IN (SELECT id FROM grid_cell WHERE kind <> 'mahalle')")
    cur.execute("""UPDATE grid_patrol p SET cell_id = coalesce(
                     (SELECT m.id FROM grid_cell m WHERE m.kind = 'mahalle'
                      AND ST_Contains(m.geom, coalesce(p.geom, (SELECT ST_PointOnSurface(o.geom) FROM grid_cell o WHERE o.id = p.cell_id)))
                      LIMIT 1),
                     (SELECT m.id FROM grid_cell m WHERE m.kind = 'mahalle'
                      ORDER BY m.geom <-> (SELECT ST_PointOnSurface(o.geom) FROM grid_cell o WHERE o.id = p.cell_id) LIMIT 1))
                   WHERE p.cell_id IN (SELECT id FROM grid_cell WHERE kind <> 'mahalle')""")
    cur.execute("""UPDATE air_sensor s SET grid_cell_id = (SELECT m.id FROM grid_cell m WHERE m.kind = 'mahalle'
                   AND ST_Contains(m.geom, s.geom) LIMIT 1) WHERE s.grid_cell_id IS NOT NULL""")
    cur.execute("""UPDATE complaint k SET grid_cell_id = (SELECT m.id FROM grid_cell m WHERE m.kind = 'mahalle'
                   AND ST_Contains(m.geom, k.geom) LIMIT 1) WHERE k.geom IS NOT NULL""")
    cur.execute("DELETE FROM grid_cell WHERE kind <> 'mahalle'")
    print("Kare hücreler kaldırıldı; devriye, sensör ve şikâyet kayıtları mahalle hücrelerine taşındı.")


def update_contacts(cur) -> int:
    c = load_contacts()
    n = 0
    for (d, s), (tel, src, dt) in c.items():
        cur.execute("UPDATE field_team SET phone = %s WHERE id = %s", (tel, f"MHT-{CODE[d]}-{s}"))
        n += cur.rowcount or 0
    return n
