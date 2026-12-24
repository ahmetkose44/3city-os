"""Veritabanını ilk kez doldurur: gerçek coğrafi veri + TEMSİLİ (mock) varlıklar.

Çalıştırma: python -m app.seed   (yönetici bağlantısıyla, RLS'i atlar)
Her açılışta çalışır ve güvenlidir: veri varsa atlanır, hiçbir şey silinmez.
TEMSİLİ veriyi sıfırlamak için (elle): python -m app.seed --reset-mock. Yalnız is_mock kayıtları ve onlara bağlı satırlar silinir.
"""
import gzip
import hashlib
import io
import json
import os
import sys

import psycopg

from .grid import seed as grid_seed
from .sensors import seed as sensor_seed
from .traffic import feed as traffic_feed

from . import addresses, city, config, demo
from . import migrate

CLASS_CODES = {0: None, 1: "apartments", 2: "school", 3: "mosque", 4: "industrial", 5: "hospital",
               6: "commercial", 7: "house", 8: "shelter", 9: "public"}
DISTRICT_TENANT = {t["district_code"]: t["id"] for t in city.TENANTS_FULL if t.get("district_code")}
DISTRICT_OF_TENANT = {v: k for k, v in DISTRICT_TENANT.items()}
# 2025 ADNKS ilçe nüfusları ve kentsel pay varsayımı (kentsel pay TEMSİLİ)
DISTRICT_POP = {"ys": 374827, "bg": 309779}
URBAN_SHARE = {"ys": 0.80, "bg": 0.85}


def geo_path(name: str) -> str:
    return os.path.join(config.GEO_DIR, name)


def load_json(name: str):
    p = geo_path(name)
    opener = gzip.open if p.endswith(".gz") else open
    with opener(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def nb_id(d: str, i: int) -> str:
    return f"urn:ngsi-ld:3city:Neighborhood:{DISTRICT_TENANT[d]}:{i}"


def stable_rand(key: str) -> float:
    """Tekrarlanabilir 0-1 sayı (mock değerler her kurulumda aynı olsun)."""
    return int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def decode_buildings(data, district_by_num):
    """Kompakt bina biçimini çözer: [h, k*2+e, d, m, x0, y0, dx1, dy1, ...]; d = ilçenin districts.geojson sırası (1'den)"""
    ox, oy = data["o"]
    s = data["s"]
    for b in data["b"]:
        h, ke, d, m = b[0], b[1], b[2], b[3]
        xs, ys_ = b[4::2], b[5::2]
        x = y = 0
        ring = []
        for dx, dy in zip(xs, ys_):
            x += dx
            y += dy
            ring.append((ox + x / s, oy + y / s))
        if len(ring) < 3:
            continue
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        if len(ring) < 4:
            continue
        yield {"h": float(h), "k": CLASS_CODES.get(ke // 2), "e": bool(ke % 2),
               "d": district_by_num.get(d), "m": m, "ring": ring}


def risk_class(b, idx: int) -> str:
    """TEMSİLİ yapı risk sınıfı. Gerçekte yapı envanteri ve ruhsat yılından gelir."""
    r = stable_rand(f"bld{idx}")
    if b["h"] >= 30:  # yüksek yapılar çoğunlukla yeni
        return "A" if r < 0.7 else "B"
    return "A" if r < 0.22 else "B" if r < 0.45 else "C" if r < 0.8 else "D"


def seed_tenants(cur):
    """Şehir paketindeki belediyeleri yazar (varsa günceller)."""
    for t in city.TENANTS_FULL:
        cur.execute("""INSERT INTO tenant (id, name, short_name, kind, district_code) VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, short_name=EXCLUDED.short_name, kind=EXCLUDED.kind,
                       district_code=EXCLUDED.district_code""",
                    (t["id"], t["name"], t["short_name"], t["kind"], t.get("district_code")))


def has_geo(name: str) -> bool:
    return os.path.exists(geo_path(name))


def seed_geo(cur):
    cur.execute("SELECT count(*) FROM district")
    if cur.fetchone()[0]:
        print("Coğrafi veri zaten yüklü, atlanıyor.")
        return
    print("İlçe sınırları...")
    districts = load_json("districts.geojson")["features"]
    for f in districts:
        d = f["properties"]["d"]
        cur.execute("INSERT INTO district VALUES (%s,%s,%s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)))",
                    (d, DISTRICT_TENANT[d], f["properties"]["n"], json.dumps(f["geometry"])))
    print("Mahalle sınırları...")
    nbs = load_json("neighborhoods.geojson")["features"]
    for f in nbs:
        p = f["properties"]
        cur.execute("INSERT INTO neighborhood (id, tenant_id, name, area_km2, geom) VALUES "
                    "(%s,%s,%s,%s, ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326))))",
                    (nb_id(p["d"], p["i"]), DISTRICT_TENANT[p["d"]], p["n"], p.get("a"), json.dumps(f["geometry"])))
    nb_by_index = {f["properties"]["i"]: f["properties"] for f in nbs}

    if not has_geo("buildings.compact.json.gz"):
        print("Bina dosyası yok (şehir paketi iskelet); binalar, yollar ve su atlanıyor.")
        return
    print("Binalar...")
    by_num = {i: f["properties"]["d"] for i, f in enumerate(districts, 1)}
    buf = io.StringIO()
    n = 0
    for idx, b in enumerate(decode_buildings(load_json("buildings.compact.json.gz"), by_num)):
        nbp = nb_by_index.get(b["m"])
        nid = nb_id(nbp["d"], nbp["i"]) if nbp else None
        tenant = DISTRICT_TENANT.get(b["d"]) if b["d"] else None
        wkt = "POLYGON((" + ",".join(f"{x:.6f} {y:.6f}" for x, y in b["ring"]) + "))"
        buf.write("\t".join([tenant or "\\N", nid or "\\N", b["k"] or "\\N", f"{b['h']:.1f}",
                             "t" if b["e"] else "f", risk_class(b, idx), "SRID=4326;" + wkt]) + "\n")
        n += 1
    buf.seek(0)
    with cur.copy("COPY building (tenant_id, neighborhood_id, class, height_m, height_estimated, risk_class, geom) "
                  "FROM STDIN") as cp:
        cp.write(buf.read())
    print(f"  {n} bina")
    # Taban alanı ağırlığı: bina alanını SQL'de hesaplayıp kat sayısıyla çarp
    cur.execute("""
        SELECT neighborhood_id, sum(ST_Area(geom::geography) * greatest(1, round(height_m/3.0))) AS fa
        FROM building WHERE neighborhood_id IS NOT NULL AND coalesce(class,'apartments') IN ('apartments','house')
        GROUP BY 1""")
    fa = dict(cur.fetchall())
    print("Mahalle nüfusları (TEMSİLİ: konut kat alanından dağıtılır, TÜİK ile değişecek)...")
    for d in (DISTRICT_POP if city.DEMO else ()):
        ids = [nb_id(d, p["i"]) for p in nb_by_index.values() if p["d"] == d]
        tot = sum(fa.get(i, 0) for i in ids) or 1
        urban = DISTRICT_POP[d] * URBAN_SHARE[d]
        for i in ids:
            cur.execute("UPDATE neighborhood SET population=%s WHERE id=%s", (round(urban * fa.get(i, 0) / tot), i))

    print("Yollar...")
    buf = io.StringIO()
    for f in load_json("roads.geojson.gz")["features"]:
        g = f["geometry"]
        lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        for ln in lines:
            if len(ln) < 2:
                continue
            wkt = "LINESTRING(" + ",".join(f"{x} {y}" for x, y in ln) + ")"
            name = (f["properties"].get("n") or "\\N").replace("\t", " ")
            buf.write(f"{f['properties']['c']}\t{name}\tSRID=4326;{wkt}\n")
    buf.seek(0)
    with cur.copy("COPY road (class, name, geom) FROM STDIN") as cp:
        cp.write(buf.read())
    print("Su yüzeyleri...")
    for f in load_json("water.geojson")["features"]:
        cur.execute("INSERT INTO water_body (subtype, name, geom) VALUES (%s,%s, ST_SetSRID(ST_GeomFromGeoJSON(%s),4326))",
                    (f["properties"].get("s"), f["properties"].get("n"), json.dumps(f["geometry"])))


def seed_streets(cur):
    """Adresler ve sokak adları. Eski veritabanına da işler: yolları silmeden eksik adları doldurur."""
    if has_geo("addresses.json.gz"):
        cur.execute("SELECT EXISTS (SELECT 1 FROM street)")
        if not cur.fetchone()[0]:
            print("Adresler: %d sokak, %d kapı numarası" % addresses.load(cur, load_json("addresses.json.gz")))
    cur.execute("SELECT EXISTS (SELECT 1 FROM road WHERE class='residential' AND name IS NOT NULL), count(*) FROM road")
    named, n = cur.fetchone()
    if named or not n:
        return
    names = [(f["properties"]["c"], f["properties"].get("n")) for f in load_json("roads.geojson.gz")["features"]
             for ln in ([f["geometry"]["coordinates"]] if f["geometry"]["type"] == "LineString" else f["geometry"]["coordinates"])
             if len(ln) >= 2]
    if len(names) != n or not any(c == "residential" and x for c, x in names):
        return
    cur.execute("CREATE TEMP TABLE road_name (rn bigint, class text, name text) ON COMMIT DROP")
    with cur.copy("COPY road_name FROM STDIN") as cp:
        for i, (c, x) in enumerate(names, 1):
            cp.write_row((i, c, x))
    cur.execute("""UPDATE road r SET name = t.name FROM (SELECT id, class, row_number() OVER (ORDER BY id) AS rn FROM road) o
                   JOIN road_name t ON t.rn = o.rn AND t.class = o.class WHERE r.id = o.id AND r.name IS NULL AND t.name IS NOT NULL""")
    print("Sokak adları eklendi:", cur.rowcount)


# ----------------------------------------------------------------------------------------------
# TEMSİLİ (mock) saha varlıkları. Konumlar gerçek mahalle merkezlerine yerleştirilir, ama
# varlıkların kendisi (sensör, DMA, istasyon...) uydurmadır. Gerçek envanter geldikçe silinir.
# ----------------------------------------------------------------------------------------------
DMAS = [  # id, ad, mahalleler, ortalama giriş m³/sa, gece kaçağı m³/sa, ort. basınç bar, bağlantı, yeni şebeke
    ("DMA-01", "Tecde", ["Tecde", "Bostanbaşı"], 420, 118, 5.2, 9800, False),
    ("DMA-02", "Yakınca", ["Yakınca", "Gedik"], 310, 62, 4.6, 7400, True),
    ("DMA-03", "Çavuşoğlu", ["Çavuşoğlu", "Turgut Özal"], 380, 131, 5.8, 8900, False),
    ("DMA-04", "Dilek–Üniversite", ["Üniversite", "Yarımcahan"], 290, 58, 4.4, 6100, True),
    ("DMA-05", "Kernek–Konak", ["Kernek", "Konak"], 350, 96, 5.0, 8200, False),
]
TANKS = [("T-1", "Depo T-1 Yeşilyurt", "Çilesiz", 20000), ("T-2", "Depo T-2 Merkez", "Kiltepe", 30000),
         ("T-3", "Depo T-3 Battalgazi", "Hidayet", 15000)]
AQ_STATIONS = [("A1", "Merkez", "Saray", 62), ("A2", "Yeşilyurt", "Çilesiz", 48), ("A3", "Battalgazi", "Battalgazi", 55),
               ("A4", "Bostanbaşı", "Bostanbaşı", 76), ("A5", "Kuzey", "Karakavak", 58),
               ("A6", "İnönü Üniversitesi", "Üniversite", 39)]
JUNCTIONS = [("J1", "Merkez Kavşağı (İnönü Cd.)", "Saray", 2400, 52), ("J2", "Turgut Özal Bulvarı", "Turgut Özal", 1900, 41),
             ("J3", "Battalgazi ayrımı", "Hidayet", 1500, 36), ("J4", "Kuzey Çevre Yolu batı", "Karakavak", 1700, 29),
             ("J5", "Kuzey Çevre Yolu merkez", "Yıldıztepe", 2100, 47), ("J6", "İnönü Cd. batı", "İnönü", 1300, 24),
             ("J7", "Elazığ yönü çıkışı", "Fırat", 1600, 33), ("J8", "Yeşilyurt girişi", "Çilesiz", 1100, 22)]
FIRE_STATIONS = [("S1", "Merkez İtfaiye", "Saray", 9, 42), ("S2", "Yeşilyurt Grup", "Çilesiz", 5, 24),
                 ("S3", "Battalgazi Grup", "Battalgazi", 5, 22), ("S4", "Kuzey Grup", "Karakavak", 4, 18)]
ASSEMBLY = [("TA-1", "Kernek", 6000), ("TA-2", "Turgut Özal", 9000), ("TA-3", "Üniversite", 12000),
            ("TA-4", "Hidayet", 7000), ("TA-5", "Tecde", 5000), ("TA-6", "Saray", 10000)]
INCIDENTS = [  # tip, başlık, açıklama, şiddet, aşama, mahalle, ek atanan ilçe
    ("fire", "Konut yangını", "3. kat balkon yangını, ihbar 112 üzerinden", 3, "assigned", "Kernek", None),
    ("pipe_burst", "Ana hat patlağı", "Ø300 dökme demir hat, cadde su altında", 3, "verified", "Konak", "battalgazi"),
    ("traffic", "Zincirleme kaza", "Kuzey Çevre Yolu, 3 araç", 2, "responding", "Karakavak", None),
    ("air", "PM10 eşik aşımı", "Isınma kaynaklı, inversiyon bekleniyor", 2, "detected", "Bostanbaşı", None),
]
AQ_NAME, ASSEMBLY_NAME = "Hava istasyonu {name}", "Toplanma alanı {id} ({place})"


def seed_mock(cur):
    cur.execute("SELECT count(*) FROM asset")
    if cur.fetchone()[0]:
        print("Mock varlıklar zaten yüklü, atlanıyor.")
        return
    cur.execute("SELECT name, id, tenant_id, ST_X(ST_PointOnSurface(geom)), ST_Y(ST_PointOnSurface(geom)) "
                "FROM neighborhood")
    nb = {}
    for name, nid, tenant, x, y in cur.fetchall():
        nb.setdefault(name, (nid, tenant, x, y))

    def at(name, key):
        nid, tenant, x, y = nb[name]
        # küçük, tekrarlanabilir kayma: aynı mahalledeki varlıklar üst üste binmesin
        return nid, tenant, x + (stable_rand(key + "x") - 0.5) * 0.004, y + (stable_rand(key + "y") - 0.5) * 0.003

    def district_of(tenant):
        return DISTRICT_OF_TENANT[tenant]

    def add(aid, typ, owner, district, name, props, x, y):
        cur.execute("INSERT INTO asset (id, type, tenant_id, district_code, name, props, is_mock, geom) "
                    "VALUES (%s,%s,%s,%s,%s,%s::jsonb,true, ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                    (aid, typ, owner, district, name, json.dumps(props, ensure_ascii=False), x, y))

    for did, name, cells, q, leak, p, conns, new in DMAS:
        pts = [at(c, did + c) for c in cells]
        x = sum(pt[2] for pt in pts) / len(pts)
        y = sum(pt[3] for pt in pts) / len(pts)
        districts = sorted({district_of(pt[1]) for pt in pts})
        add(f"urn:ngsi-ld:WaterNetwork:maski:{did}", "WaterNetwork", config.METRO, districts[0], f"{did} {name}",
            {"code": did, "neighborhoods": cells, "districts": districts, "inflow_avg_m3_h": q,
             "leak_m3_h": leak, "pressure_avg_bar": p, "critical_node_offset_bar": 1.1,
             "connections": conns, "new_network_ebrd": new}, x, y)
    for tid, name, cell, cap in TANKS:
        _, t, x, y = at(cell, tid)
        add(f"urn:ngsi-ld:Tank:maski:{tid}", "Tank", config.METRO, district_of(t), name, {"capacity_m3": cap}, x, y)
    for sid, name, cell, base in AQ_STATIONS:
        _, t, x, y = at(cell, sid)
        add(f"urn:ngsi-ld:AirQualityObserved:malatya:{sid}", "AirQualityObserved", config.METRO, district_of(t),
            AQ_NAME.format(name=name), {"code": sid, "pm10_base": base}, x, y)
    for jid, name, cell, vol, delay in JUNCTIONS:
        _, t, x, y = at(cell, jid)
        add(f"urn:ngsi-ld:TrafficFlowObserved:malatya:{jid}", "TrafficFlowObserved", config.METRO, district_of(t),
            name, {"code": jid, "volume_base": vol, "delay_base": delay}, x, y)
    for sid, name, cell, vehicles, crew in FIRE_STATIONS:
        _, t, x, y = at(cell, sid)
        add(f"urn:ngsi-ld:3city:FireStation:{sid}", "FireStation", config.METRO, district_of(t), name,
            {"code": sid, "vehicles": vehicles, "crew_per_shift": crew}, x, y)
    for aid, cell, cap in ASSEMBLY:
        _, t, x, y = at(cell, aid)
        add(f"urn:ngsi-ld:3city:AssemblyArea:{aid}", "AssemblyArea", t, district_of(t), ASSEMBLY_NAME.format(id=aid, place=cell),
            {"capacity_people": cap}, x, y)
    for k, (typ, title, desc, sev, state, cell, extra) in enumerate(INCIDENTS, start=1):
        nid, t, x, y = at(cell, f"inc{k}")
        assignees = sorted({t, config.METRO} | ({extra} if extra else set()))
        cur.execute("INSERT INTO incident (id, tenant_id, assignees, type, title, description, severity, state, is_mock, "
                    "geom, neighborhood_id, opened_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,true, "
                    "ST_SetSRID(ST_MakePoint(%s,%s),4326), %s, now() - make_interval(mins => %s))",
                    (f"urn:ngsi-ld:3city:Incident:OLY-{2040 + k}", t, assignees, typ, f"{title} · {cell}", desc, sev,
                     state, x, y, nid, 10 + k * 17))
    seed_subscribers(cur)
    seed_teams(cur)
    print("Mock varlıklar, olaylar ve aboneler yüklendi.")


TEAMS = [  # id, ad, birim, kiracı, başlangıç mahallesi (TEMSİLİ)
    ("EK-SU-1", "MASKİ Arıza 1", "su", "malatya-bb", "Saray"), ("EK-SU-2", "MASKİ Arıza 2", "su", "malatya-bb", "Çilesiz"),
    ("EK-SU-3", "MASKİ Kanal", "su", "malatya-bb", "Hidayet"), ("EK-UL-1", "Ulaşım Denetim", "ulasim", "malatya-bb", "Saray"),
    ("EK-BG-FEN", "Battalgazi Fen İşleri", "fen", "battalgazi", "Battalgazi"),
    ("EK-BG-TMZ", "Battalgazi Temizlik", "temizlik", "battalgazi", "Hidayet"),
    ("EK-BG-ZAB", "Battalgazi Zabıta", "zabita", "battalgazi", "Fırat"),
    ("EK-BG-PRK", "Battalgazi Park Bahçe", "park", "battalgazi", "Kernek"),
    ("EK-YS-FEN", "Yeşilyurt Fen İşleri", "fen", "yesilyurt", "Çilesiz"),
    ("EK-YS-TMZ", "Yeşilyurt Temizlik", "temizlik", "yesilyurt", "Bostanbaşı"),
    ("EK-YS-ZAB", "Yeşilyurt Zabıta", "zabita", "yesilyurt", "Tecde"),
    ("EK-YS-PRK", "Yeşilyurt Park Bahçe", "park", "yesilyurt", "Yakınca"),
    ("EK-BB-SOS1", "Büyükşehir Sosyal Hizmetler 1", "sosyal", "malatya-bb", "Saray"),
    ("EK-BB-SOS2", "Büyükşehir Sosyal Hizmetler 2", "sosyal", "malatya-bb", "Bostanbaşı"),
    ("EK-BG-SOS", "Battalgazi Sosyal Yardım", "sosyal", "battalgazi", "Hidayet"),
    ("EK-YS-SOS", "Yeşilyurt Sosyal Yardım", "sosyal", "yesilyurt", "Tecde"),
]


def seed_teams(cur):
    for tid, name, unit, tenant, cell in TEAMS:
        cur.execute("INSERT INTO field_team (id, tenant_id, name, unit, geom) SELECT %s,%s,%s,%s, ST_PointOnSurface(geom) "
                    "FROM neighborhood WHERE name=%s LIMIT 1 ON CONFLICT DO NOTHING", (tid, tenant, name, unit, cell))


FIRST = ["Ayşe", "Mehmet", "Fatma", "Ali", "Zeynep", "Mustafa", "Elif", "Hüseyin", "Emine", "İbrahim", "Hatice", "Yusuf"]
LAST = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Aydın", "Özdemir", "Arslan", "Doğan", "Kılıç", "Aslan", "Koç"]


def seed_subscribers(cur):
    """TEMSİLİ uyarı aboneleri: her 1000 kişiye 1 kayıt. Telefonlar +90555000xxxx, e-postalar example.com."""
    cur.execute("SELECT id, tenant_id, population FROM neighborhood WHERE population > 0 ORDER BY id")
    k = 0
    for nid, tenant, pop in cur.fetchall():
        for _ in range(max(1, pop // 1000)):
            k += 1
            r = stable_rand(f"sub{k}")
            chans = ["sms", "push", "email"] if r < 0.35 else ["sms", "push"] if r < 0.7 else ["sms"] if r < 0.9 else ["email"]
            name = f"{FIRST[k % len(FIRST)]} {LAST[(k * 7) % len(LAST)]}"
            cur.execute("INSERT INTO subscriber (tenant_id, neighborhood_id, full_name, phone, email, push_token, channels, "
                        "consent_at, is_mock) VALUES (%s,%s,%s,%s,%s,%s,%s, now() - interval '30 days', true)",
                        (tenant, nid, name, f"+90555{k:07d}", f"abone{k}@example.com" if "email" in chans else None,
                         f"demo-device-{k}" if "push" in chans else None, chans))


def seed_poi(cur):
    """Gerçek kurum noktaları: Overture Places (OSM dahil), 1.305 nokta, 8 kategori."""
    points = load_json("poi.geojson")["features"]
    cur.execute("SELECT count(*) FROM poi")
    n = cur.fetchone()[0]
    if n and (n == len(points) or not any(f["properties"].get("o") for f in points)):
        return
    cur.execute("DELETE FROM poi")      # nokta listesi değiştiyse (ör. resmi okul adları) eski veritabanı da yenilenir
    print("Kurum noktaları (okul, sağlık, ibadethane...)...")
    for f in points:
        x, y = f["geometry"]["coordinates"]
        cur.execute("""INSERT INTO poi (category, name, official, geom, neighborhood_id) SELECT %s, %s, %s, g,
                       (SELECT id FROM neighborhood n WHERE ST_Contains(n.geom, g) LIMIT 1)
                       FROM (SELECT ST_SetSRID(ST_MakePoint(%s,%s),4326) AS g) q""",
                    (f["properties"]["c"], f["properties"].get("n"), bool(f["properties"].get("o")), x, y))
    if has_geo("school_grounds.geojson"):
        name_schools(cur)


def name_schools(cur):
    """Okul binasının adı resmi listeden gelir. Aynı okul arazisindeki bütün binalar o okulun adını alır; arazide birkaç okul
    varsa en yakını. Arazisi bilinmeyen binaya 60 m içindeki resmi okul ad verir. İçinde yalnız okul sanılmış bir işletme
    (ör. alışveriş merkezindeki tekvando salonu) bulunan bina okul sayılmaz. Hiçbiri yoksa adsız kalır, ekranda "School" yazar."""
    cur.execute("CREATE TEMP TABLE ground (id serial, name text, geom geometry) ON COMMIT DROP")
    cur.execute("CREATE TEMP TABLE ground_school (ground int, name text, geom geometry) ON COMMIT DROP")
    cur.execute("CREATE TEMP TABLE not_school (geom geometry) ON COMMIT DROP")
    for f in load_json("school_grounds.geojson")["features"]:
        p, g = f["properties"], json.dumps(f["geometry"])
        if "x" in p:
            cur.execute("INSERT INTO not_school VALUES (ST_SetSRID(ST_GeomFromGeoJSON(%s),4326))", (g,))
            continue
        cur.execute("INSERT INTO ground (name, geom) VALUES (%s, ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326))) RETURNING id", (p.get("n"), g))
        gid = cur.fetchone()[0]
        for x in p["s"]:
            cur.execute("INSERT INTO ground_school VALUES (%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326))", (gid, x["n"], x["x"], x["y"]))
    cur.execute("CREATE INDEX ON ground USING gist (geom)")
    cur.execute("""UPDATE building b SET class = 'commercial', name = NULL WHERE class = 'school'
                     AND EXISTS (SELECT 1 FROM not_school x WHERE ST_Contains(b.geom, x.geom))
                     AND NOT EXISTS (SELECT 1 FROM ground g WHERE ST_Intersects(g.geom, b.geom))
                     AND NOT EXISTS (SELECT 1 FROM poi p WHERE p.category = 'okul' AND ST_Contains(b.geom, p.geom))""")
    cur.execute("""UPDATE building b SET name = CASE WHEN EXISTS (SELECT 1 FROM ground g WHERE ST_Intersects(g.geom, ST_PointOnSurface(b.geom)))
                     THEN (SELECT coalesce(s.name, g.name) FROM ground g LEFT JOIN ground_school s ON s.ground = g.id
                           WHERE ST_Intersects(g.geom, ST_PointOnSurface(b.geom)) AND coalesce(s.name, g.name) IS NOT NULL
                           ORDER BY s.geom <-> b.geom LIMIT 1)
                     ELSE (SELECT p.name FROM poi p WHERE p.official AND p.geom && ST_Expand(b.geom, 0.001)
                             AND ST_DWithin(p.geom::geography, b.geom::geography, 60) ORDER BY p.geom <-> b.geom LIMIT 1) END
                   WHERE b.class = 'school'""")


AGE_BANDS = ["0-14", "15-24", "25-44", "45-64", "65-79", "80+"]
MALE_SHARE = [0.515, 0.512, 0.505, 0.498, 0.46, 0.39]   # yaş grubunda erkek payı (TÜİK yapısına yakın)
CONDITIONS = ["Yalnız yaşıyor", "Yatağa bağımlı", "Ağır engelli (%70+)", "Tekerlekli sandalye kullanıyor",
              "Görme engelli", "Demans tanısı"]
NEEDS = ["Haftalık sıcak yemek", "Tahliyede araç ve refakatçi", "Evde sağlık ziyareti", "Isınma ve yakacak desteği",
         "İlaç takibi"]
STREETS = ["Gül", "Lale", "Çınar", "Kayısı", "Fırat", "Pınar", "Bahar", "Yıldız", "Akasya", "Menekşe"]
ADDRESS, ADDRESS_MASKED = "{name} Mah., {street} Sk. No {no}", "{name} Mah., ***** Sk. No **"


def seed_social(cur):
    """TEMSİLİ mahalle nüfus yapısı ve sosyal göstergeler; erişim mesafeleri GERÇEK kurum noktalarından hesaplanır."""
    cur.execute("SELECT count(*) FROM nb_social")
    if cur.fetchone()[0]:
        return
    print("Mahalle nüfus ve sosyal göstergeler (TEMSİLİ)...")
    cur.execute("""SELECT n.id, n.tenant_id, n.name, n.population, ST_X(ST_PointOnSurface(n.geom)), ST_Y(ST_PointOnSurface(n.geom)),
          (SELECT min(ST_Distance(p.geom::geography, ST_PointOnSurface(n.geom)::geography)) / 1000 FROM poi p WHERE p.category='saglik'),
          (SELECT min(ST_Distance(p.geom::geography, ST_PointOnSurface(n.geom)::geography)) / 1000 FROM poi p WHERE p.category='park'),
          (SELECT count(*) FROM poi p WHERE p.category='ibadet' AND ST_DWithin(p.geom::geography, ST_PointOnSurface(n.geom)::geography, 1000)),
          (SELECT count(*) FROM poi p WHERE p.category='park' AND ST_DWithin(p.geom::geography, ST_PointOnSurface(n.geom)::geography, 800))
        FROM neighborhood n WHERE n.population > 0 ORDER BY n.id""")
    k = 0
    for nid, tenant, name, pop, x, y, hkm, pkm, w1, p8 in cur.fetchall():
        h = lambda key: stable_rand(nid + key)  # noqa: E731
        a65 = 6.5 + h("a65") * 9.5                                   # 65+ payı %6,5-16
        o80 = a65 * (0.22 + h("o80") * 0.08)
        child = max(14, min(34, 24 + h("c") * 6 - (a65 - 9) * 0.45))
        young = 15 + h("y") * 2.4
        mid = 29 + h("w") * 3.5
        shares = [child, young, mid, 100 - child - young - mid - a65, a65 - o80, o80]
        for band, sh, ms in zip(AGE_BANDS, shares, MALE_SHARE, strict=True):
            n = pop * sh / 100
            cur.execute("INSERT INTO nb_demography VALUES (%s,%s,%s,%s,%s,true)", (nid, tenant, band, round(n * ms), round(n * (1 - ms))))
        dis_pct = 5.2 + h("e") * 3.6 + (a65 - 9) * 0.12
        disabled = round(pop * dis_pct / 100)
        care = round(pop * (a65 / 100 * 0.07 * (0.7 + h("b") * 0.6) + dis_pct / 100 * 0.05))
        alone = round(pop * a65 / 100 * (0.13 + h("l") * 0.11))
        sat = round(max(38, min(82, 64 + h("m") * 14 - 7 - (a65 - 9) * 0.6)), 1)
        cur.execute("INSERT INTO nb_social VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)",
                    (nid, tenant, disabled, round(disabled * 0.18), care, alone, sat, round(40 + h("n") * 120),
                     hkm, pkm, w1, p8))
        # kişi kayıtları: SENTETİK, gerçek kişi değildir
        for i in range(min(12, max(3, (care + alone) // 40))):
            k += 1
            r = lambda key: stable_rand(f"{nid}{i}{key}")  # noqa: E731
            fn, ln = FIRST[int(r("f") * len(FIRST))], LAST[int(r("l") * len(LAST))]
            street, no = STREETS[int(r("s") * len(STREETS))], 1 + int(r("no") * 60)
            cur.execute("""INSERT INTO social_person VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                           ST_SetSRID(ST_MakePoint(%s,%s),4326), true)""",
                        (f"SH-{4100 + k}", tenant, nid, f"{fn} {ln}", f"{fn[0]}*** {ln[0]}***", 62 + int(r("a") * 30),
                         CONDITIONS[int(r("c") * len(CONDITIONS))], NEEDS[int(r("n") * len(NEEDS))],
                         ADDRESS.format(name=name, street=street, no=no), ADDRESS_MASKED.format(name=name),
                         x + (r("x") - 0.5) * 0.004, y + (r("y") - 0.5) * 0.003))


def road_point(cur, road: str, frac: float):
    """Gerçek yol üzerinde bir nokta: aynı adlı yol parçalarından birinin ortası."""
    cur.execute("""SELECT ST_X(p), ST_Y(p) FROM (SELECT ST_LineInterpolatePoint(ST_GeometryN(ST_Multi(geom),1), 0.5) AS p
                   FROM road WHERE name=%s ORDER BY id OFFSET floor(%s * (SELECT count(*) FROM road WHERE name=%s)) LIMIT 1) q""",
                (road, frac, road))
    return cur.fetchone()


# Kazı izinleri (AYKOME) ve planlı yol çalışmaları: kurum, iş, cadde, başlangıç ve bitiş günü (bugünden), ilerleme
WORKS = [
    ("AYK-118", "malatya-bb", "permit", "Fen İşleri (Büyükşehir)", "Asfalt yenileme", "İnönü Caddesi", 4, 9, 0),
    ("AYK-121", "malatya-bb", "permit", "Doğalgaz dağıtım şirketi", "Polietilen hat yenileme", "İnönü Caddesi", 26, 40, 0),
    ("AYK-124", "malatya-bb", "permit", "MASKİ", "İçme suyu ana hat değişimi", "Kışla Caddesi", 12, 30, 0),
    ("AYK-125", "malatya-bb", "permit", "İnternet altyapı operatörü", "Fiber kanal döşeme", "Kışla Caddesi", 18, 24, 0),
    ("AYK-130", "malatya-bb", "permit", "Fırat EDAŞ", "Yer altı kablo bakımı", "Turgut Özal Bulvarı", 2, 5, 0),
    ("AYK-133", "yesilyurt", "permit", "Yeşilyurt Belediyesi", "Kaldırım düzenleme", "Recai Kutan Caddesi", 7, 15, 0),
    ("YB-201", "malatya-bb", "planned", "Fen İşleri (Büyükşehir)", "Sıcak asfalt serimi", "Turgut Özal Bulvarı", -6, 3, 0.68),
    ("YB-204", "battalgazi", "planned", "Battalgazi Fen İşleri", "Parke taşı yenileme", "Akpınar Caddesi", -10, 6, 0.55),
    ("YB-207", "yesilyurt", "planned", "Yeşilyurt Fen İşleri", "Bordür ve kaldırım onarımı", "Fuar Caddesi", -3, 8, 0.2),
    ("YB-209", "malatya-bb", "planned", "Fen İşleri (Büyükşehir)", "Soğuk asfaltla çukur yaması (kış)", "Sivas Caddesi", -1, 2, 0.4),
    ("ACL-31", "malatya-bb", "urgent", "MASKİ", "Boru patlağı, yol kazısı", "Kışla Caddesi", 0, 1, 0.3),
    ("ACL-32", "malatya-bb", "urgent", "Fen İşleri (Büyükşehir)", "Yol çökmesi, şerit kapalı", "Recai Kutan Caddesi", 0, 2, 0.1),
    ("ACL-33", "battalgazi", "urgent", "Battalgazi Fen İşleri", "Rögar kapağı çökmesi", "Akpınar Caddesi", 0, 1, 0.6),
]

FLEET = [  # tür, kiracı, sayı, ad öneki
    ("zabita", "malatya-bb", 4, "Büyükşehir Zabıta"), ("zabita", "battalgazi", 3, "Battalgazi Zabıta"),
    ("zabita", "yesilyurt", 3, "Yeşilyurt Zabıta"), ("itfaiye", "malatya-bb", 8, "İtfaiye"),
    ("hizmet", "malatya-bb", 4, "Büyükşehir Fen İşleri"), ("hizmet", "battalgazi", 4, "Battalgazi Temizlik"),
    ("hizmet", "yesilyurt", 4, "Yeşilyurt Temizlik"), ("tuzlama", "malatya-bb", 8, "Büyükşehir Tuzlama"),
    ("tuzlama", "battalgazi", 3, "Battalgazi Tuzlama"), ("tuzlama", "yesilyurt", 3, "Yeşilyurt Tuzlama"),
]
DEPOTS = [("TZ-BB", "malatya-bb", "Büyükşehir tuz deposu (Yazıhan yolu)", 3800, 6000, "Turgut Özal Bulvarı"),
          ("TZ-BG", "battalgazi", "Battalgazi tuz deposu", 640, 1200, "Akpınar Caddesi"),
          ("TZ-YS", "yesilyurt", "Yeşilyurt tuz deposu", 520, 1000, "Fuar Caddesi")]
PLANT = ("Büyükşehir asfalt plenti", "Turgut Özal Bulvarı")
PLATE, VEHICLE_NAME = "44 {letters} {no}", {"tram": "Trambüs", "bus": "Otobüs"}
demo.apply("seed", globals())      # başka şehrin TEMSİLİ verisi (app/demo)


def seed_city_ops(cur):
    cur.execute("SELECT count(*) FROM infra_feature")
    if cur.fetchone()[0]:
        return
    print("Altyapı (OSM: enerji hatları, trafo, santral, kule)...")
    for f in load_json("infra.geojson")["features"]:
        cur.execute("INSERT INTO infra_feature (kind, name, geom) VALUES (%s,%s, ST_SetSRID(ST_GeomFromGeoJSON(%s),4326))",
                    (f["properties"]["k"], f["properties"].get("n") or None, json.dumps(f["geometry"])))
    print("Toplu taşıma hatları ve durakları...")
    for ln in load_json("transit.json"):
        wkt = "LINESTRING(" + ",".join(f"{x} {y}" for x, y in ln["c"]) + ")"
        cur.execute("INSERT INTO transit_line VALUES (%s,%s,%s,%s,%s,%s,%s, ST_GeomFromText(%s,4326))",
                    (ln["id"], ln["n"], ln["t"], ln["col"], ln["km"], ln["veh"], ln["t"] != "tram" and not ln.get("real"), wkt))
        for i, st in enumerate(x for x in ln["s"] if x[4]):
            cur.execute("INSERT INTO transit_stop VALUES (%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                        (ln["id"], i, st[3] or None, st[0], st[1], st[2]))
        for v in range(ln["veh"]):
            cur.execute("""INSERT INTO vehicle (id, tenant_id, kind, name, plate, line_id, status, fuel_pct, geom)
                           VALUES (%s,%s,%s,%s,%s,%s,'seferde',%s, ST_SetSRID(ST_MakePoint(%s,%s),4326))""",
                        (f"{'TB' if ln['t'] == 'tram' else 'OT'}-{ln['id']}-{v + 1}", config.METRO, ln["t"],
                         f"{VEHICLE_NAME[ln['t']]} {ln['id']} / {v + 1}", PLATE.format(letters="M", no=1000 + len(ln["id"]) * 100 + v),
                         ln["id"], 40 + stable_rand(ln["id"] + str(v)) * 55, ln["c"][0][0], ln["c"][0][1]))
    print("Araç filosu (TEMSİLİ)...")
    cur.execute("SELECT ST_X(ST_Centroid(ST_Collect(geom))), ST_Y(ST_Centroid(ST_Collect(geom))) FROM district")
    cx, cy = cur.fetchone()
    short = {t: t[:2].upper() for t in city.TENANT_IDS}
    if len(set(short.values())) < len(short):          # aynı harflerle başlayan belediyeler: ilçe kodu
        short = {t: DISTRICT_OF_TENANT.get(t, "co").upper() for t in short}
    for kind, tenant, n, prefix in FLEET:
        for i in range(n):
            vid = f"{kind[:3].upper()}-{short[tenant]}-{i + 1}"
            cur.execute("""INSERT INTO vehicle (id, tenant_id, kind, name, plate, status, fuel_pct, salt_t, geom)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s),4326))""",
                        (vid, tenant, kind, f"{prefix} {i + 1}", PLATE.format(letters=f"{kind[0].upper()}B", no=200 + i), "garajda",
                         35 + stable_rand(vid) * 60, (6 + stable_rand(vid + "s") * 6) if kind == "tuzlama" else None, cx, cy))
    print("Kent işletmesi: tuz, asfalt, yol çalışmaları (TEMSİLİ)...")
    for did, tenant, name, stock, cap, road in DEPOTS:
        x, y = road_point(cur, road, 0.1)
        cur.execute("INSERT INTO salt_depot VALUES (%s,%s,%s,%s,%s,true, ST_SetSRID(ST_MakePoint(%s,%s),4326))",
                    (did, tenant, name, stock, cap, x, y))
    x, y = road_point(cur, PLANT[1], 0.9)
    cur.execute("INSERT INTO asphalt_plant VALUES ('AP-1',%s,%s,160,420,9800,180,0,true,"
                "ST_SetSRID(ST_MakePoint(%s,%s),4326))", (config.METRO, PLANT[0], x, y))
    for wid, tenant, kind, org, work, road, a, b, prog in WORKS:
        x, y = road_point(cur, road, stable_rand(wid))
        cur.execute("""INSERT INTO road_work (id, tenant_id, kind, owner_org, work, road_name, starts_on, ends_on, progress, geom,
                       created_at) VALUES (%s,%s,%s,%s,%s,%s, current_date + %s, current_date + %s, %s,
                       ST_SetSRID(ST_MakePoint(%s,%s),4326), now() - make_interval(mins => %s))""",
                    (wid, tenant, kind, org, work, road, a, b, prog, x, y, int(stable_rand(wid + "m") * 110)))


def reset_mock(cur):
    """Yalnız TEMSİLİ (is_mock) kayıtları ve onlara bağlı satırları siler; gerçek kayıtlara dokunmaz.
    Yalnız elle çalışır: python -m app.seed --reset-mock (normal açılışta asla)."""
    sensor_seed.reset_sensors(cur)
    grid_seed.reset_grid(cur)
    mock_c = "SELECT id FROM complaint WHERE is_mock"
    cur.execute(f"DELETE FROM complaint_photo WHERE complaint_id IN ({mock_c})")
    cur.execute(f"DELETE FROM citizen_notice WHERE complaint_id IN ({mock_c})")
    cur.execute(f"DELETE FROM complaint_event WHERE complaint_id IN ({mock_c})")
    cur.execute("DELETE FROM complaint WHERE is_mock")
    cur.execute("DELETE FROM field_team WHERE is_mock")
    cur.execute("DELETE FROM media_post WHERE is_mock")
    cur.execute("DELETE FROM alert_delivery WHERE subscriber_id IN (SELECT id FROM subscriber WHERE is_mock)")
    cur.execute("DELETE FROM subscriber WHERE is_mock")
    cur.execute("DELETE FROM observation WHERE source = 'mock'")
    cur.execute("DELETE FROM incident WHERE is_mock")
    cur.execute("DELETE FROM traffic_camera_obs WHERE is_mock")
    cur.execute("DELETE FROM traffic_camera WHERE is_mock")
    cur.execute("DELETE FROM asset WHERE is_mock")


def connect_with_retry(url, attempts=30):
    """İlk kurulumda veritabanı birkaç saniye geç açılabilir; bekleyip yeniden dene."""
    import time
    for i in range(attempts):
        try:
            return psycopg.connect(url, autocommit=False)
        except psycopg.OperationalError:
            if i == attempts - 1:
                raise
            print("Veritabanı bekleniyor...", flush=True)
            time.sleep(2)


def main():
    with connect_with_retry(config.ADMIN_DATABASE_URL) as conn:
        with conn.cursor() as cur:
            migrate.run(cur)
            if "--reset-mock" in sys.argv:
                reset_mock(cur)
            seed_tenants(cur)
            seed_geo(cur)
            seed_streets(cur)
            if has_geo("poi.geojson"):
                seed_poi(cur)
            if city.DEMO:      # TEMSİLİ gösterim verisi: Malatya burada, diğer şehirler app/demo
                seed_mock(cur)
                seed_teams(cur)
                seed_social(cur)
                seed_city_ops(cur)
                traffic_feed.seed_cameras(cur)
            grid_seed.seed_grid(cur)
            if city.DEMO:
                sensor_seed.seed_sensors(cur)
        conn.commit()
    print("Seed tamamlandı.")


if __name__ == "__main__":
    main()
