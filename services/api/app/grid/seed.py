"""Grid hücrelerini ve TEMSİLİ grid görevlilerini üretir.

Hücre: UTM 37K'da 500 m x 500 m kare, içinde en az 15 bina varsa kentsel sayılır (yaklaşık 1.000 hücre).
Görevli: ilçe başına yaklaşık 12 hücreye bir kişi (Pekin'de bir görevli 1-2 hücreye bakar; burada devriye
bölgesi daha geniş tutuldu, kadro netleşince GRID_CELLS_PER_OFFICER ile değişir). Hücreler k-ortalamalar ile
komşu gruplara ayrılır, her grup bir görevliye verilir.
"""
import os

from .. import city, demo

UTM = int(city.CITY["utm_epsg"])

CELL_M = 500
MIN_BUILDINGS = 15
CELLS_PER_OFFICER = int(os.environ.get("GRID_CELLS_PER_OFFICER", "12"))
CODE = {"battalgazi": "BG", "yesilyurt": "YS", "malatya-bb": "BB"}
FIRST = ["Ayşe", "Mehmet", "Fatma", "Ali", "Zeynep", "Mustafa", "Elif", "Hüseyin", "Emine", "İbrahim", "Hatice", "Yusuf",
         "Merve", "Ömer", "Büşra", "Hasan"]
LAST = "YKDŞÇAÖADKAKTEGB"
OFFICER = "Grid görevlisi {first} {last}."
demo.apply("grid.seed", globals())


def seed_grid(cur):
    if os.environ.get("GRID_MODE", "mahalle") == "mahalle":
        from . import mahalle
        mahalle.seed(cur)
        cur.execute("SELECT count(*) FROM grid_cell WHERE kind = 'mahalle'")
        if cur.fetchone()[0]:
            return
        if city.DEMO != "malatya":          # her yönetim birimi (village, mahalle) bir hücre; görevli yalnız TEMSİLİ gösterimde
            _cells_from_units(cur)
            if city.DEMO:
                _assign_officers(cur)
            return
    cur.execute("SELECT count(*), count(officer_id) FROM grid_cell")
    cells, assigned = cur.fetchone()
    if cells and assigned:
        return
    if not cells:
        _make_cells(cur)
    _assign_officers(cur)


def _cells_from_units(cur):
    cur.execute("""INSERT INTO grid_cell (id, tenant_id, neighborhood_id, buildings, population_est, geom, kind, name, geom_source)
                   SELECT 'U-' || n.id, n.tenant_id, n.id,
                          (SELECT count(*) FROM building b WHERE b.neighborhood_id = n.id), coalesce(n.population, 0),
                          n.geom, 'mahalle', n.name, 'Overture divisions'
                   FROM neighborhood n ON CONFLICT (id) DO NOTHING""")
    print(f"Grid: {cur.rowcount} yönetim birimi hücre yapıldı.")


def _make_cells(cur):
    cur.execute(f"""
      CREATE TEMP TABLE _b ON COMMIT DROP AS
        SELECT floor(ST_X(c)/{CELL_M})::int AS i, floor(ST_Y(c)/{CELL_M})::int AS j, neighborhood_id AS nb
        FROM (SELECT ST_Transform(ST_Centroid(geom), {UTM}) AS c, neighborhood_id FROM building) x;
      CREATE TEMP TABLE _c ON COMMIT DROP AS
        SELECT i, j, count(*)::int AS n FROM _b GROUP BY 1, 2 HAVING count(*) >= {MIN_BUILDINGS};""")
    cur.execute("SELECT min(i), min(j) FROM _c")
    i0, j0 = cur.fetchone()
    cur.execute(f"""
      WITH nbb AS (SELECT nb, count(*) AS n FROM _b WHERE nb IS NOT NULL GROUP BY 1),
      pop AS (SELECT b.i, b.j, sum(coalesce(h.population, 0)::float / nbb.n) AS p
              FROM _b b JOIN nbb ON nbb.nb = b.nb JOIN neighborhood h ON h.id = b.nb GROUP BY 1, 2),
      cell AS (SELECT c.i, c.j, c.n, coalesce(p.p, 0) AS p,
                      ST_Transform(ST_MakeEnvelope(c.i*{CELL_M}, c.j*{CELL_M}, (c.i+1)*{CELL_M}, (c.j+1)*{CELL_M}, {UTM}), 4326) AS g
               FROM _c c LEFT JOIN pop p ON p.i = c.i AND p.j = c.j)
      INSERT INTO grid_cell (id, tenant_id, neighborhood_id, buildings, population_est, geom)
      SELECT format('G-%%s-%%s', lpad((cell.i - %s)::text, 2, '0'), lpad((cell.j - %s)::text, 2, '0')),
             h.tenant_id, h.id, cell.n, round(cell.p)::int, ST_Multi(cell.g)
      FROM cell CROSS JOIN LATERAL (
        SELECT id, tenant_id FROM neighborhood ORDER BY geom <-> ST_Centroid(cell.g) LIMIT 1) h""", (i0, j0))


def _assign_officers(cur):
    """Görevli grupları: ilçe içinde komşu hücreler (--reset-mock sonrası da yeniden atanır)."""
    cur.execute("SELECT tenant_id, count(*) FROM grid_cell GROUP BY 1 ORDER BY 1")
    k = 0
    for tenant, n in cur.fetchall():
        groups = max(1, round(n / CELLS_PER_OFFICER))
        cur.execute("""
          WITH c AS (SELECT id, ST_ClusterKMeans(ST_Centroid(geom), %s) OVER () AS g FROM grid_cell WHERE tenant_id = %s)
          SELECT g, array_agg(id ORDER BY id) FROM c GROUP BY g ORDER BY min(id)""", (groups, tenant))
        for no, (_, cells) in enumerate(cur.fetchall(), 1):
            oid = f"GRD-{CODE.get(tenant, 'XX')}-{no:02d}"
            name = OFFICER.format(first=FIRST[k % len(FIRST)], last=LAST[(k * 5) % len(LAST)])
            k += 1
            cur.execute("""INSERT INTO field_team (id, tenant_id, name, unit, geom)
                           SELECT %s, %s, %s, 'grid', ST_Centroid(geom) FROM grid_cell WHERE id = %s
                           ON CONFLICT DO NOTHING""", (oid, tenant, name, cells[len(cells) // 2]))
            cur.execute("UPDATE grid_cell SET officer_id = %s WHERE id = ANY(%s)", (oid, cells))


def reset_grid(cur):
    # hücreler kalır (gerçek şikâyet ve sensörler onlara bağlı); yalnız TEMSİLİ devriyeler ve görevli atamaları gider
    cur.execute("DELETE FROM grid_patrol WHERE is_mock")
    cur.execute("UPDATE grid_cell SET officer_id = NULL WHERE officer_id IN (SELECT id FROM field_team WHERE is_mock)")
