-- 009: altyapı, toplu taşıma, canlı araç filosu, kent işletmesi (tuz, asfalt, yol çalışmaları)

-- ---------- altyapı (gerçek, OpenStreetMap): enerji hatları, direkler, trafo, santral, iletişim kulesi, baraj, istasyon ----------
CREATE TABLE infra_feature (
  id    bigserial PRIMARY KEY,
  kind  text NOT NULL,      -- pl hat | pt direk | ss trafo | pp santral | gen üretim | ct kule | pi boru | dam baraj | rs istasyon | bs otogar | sig sinyal
  name  text,
  geom  geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX ON infra_feature USING gist (geom);

-- ---------- toplu taşıma ----------
CREATE TABLE transit_line (
  id       text PRIMARY KEY,
  name     text NOT NULL,
  mode     text NOT NULL CHECK (mode IN ('tram','bus')),     -- trambüs | otobüs
  color    text NOT NULL,
  km       real NOT NULL,
  vehicles smallint NOT NULL,
  is_mock  boolean NOT NULL,                                 -- trambüs güzergâhı gerçek, otobüs hatları temsili
  geom     geometry(LineString, 4326) NOT NULL
);
CREATE TABLE transit_stop (
  line_id text NOT NULL REFERENCES transit_line(id),
  seq     smallint NOT NULL,
  name    text,
  at_km   real NOT NULL,
  geom    geometry(Point, 4326) NOT NULL,
  PRIMARY KEY (line_id, seq)
);

-- ---------- canlı araçlar: toplu taşıma, zabıta, itfaiye, belediye hizmet, tuzlama ----------
CREATE TABLE vehicle (
  id         text PRIMARY KEY,
  tenant_id  text NOT NULL REFERENCES tenant(id),
  kind       text NOT NULL CHECK (kind IN ('tram','bus','zabita','itfaiye','hizmet','tuzlama')),
  name       text NOT NULL,
  plate      text,
  line_id    text REFERENCES transit_line(id),
  status     text NOT NULL,                 -- seferde | devriyede | görevde | tuzlamada | garajda ...
  speed_kmh  real NOT NULL DEFAULT 0,
  heading    real NOT NULL DEFAULT 0,
  load_pct   real,                          -- toplu taşıma doluluk
  delay_min  real,                          -- toplu taşıma gecikme
  next_stop  text,
  fuel_pct   real,
  km_today   real NOT NULL DEFAULT 0,
  fuel_l_today real NOT NULL DEFAULT 0,
  salt_t     real,                          -- tuzlama aracında kalan tuz
  is_mock    boolean NOT NULL DEFAULT true,
  geom       geometry(Point, 4326) NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- ---------- kent işletmesi ----------
CREATE TABLE salt_depot (
  id text PRIMARY KEY, tenant_id text NOT NULL REFERENCES tenant(id), name text NOT NULL,
  stock_t real NOT NULL, capacity_t real NOT NULL, is_mock boolean NOT NULL DEFAULT true,
  geom geometry(Point, 4326) NOT NULL
);
CREATE TABLE asphalt_plant (
  id text PRIMARY KEY, tenant_id text NOT NULL REFERENCES tenant(id), name text NOT NULL,
  capacity_t_h real NOT NULL, bitumen_t real NOT NULL, aggregate_t real NOT NULL, cold_mix_t real NOT NULL,
  produced_today_t real NOT NULL DEFAULT 0, is_mock boolean NOT NULL DEFAULT true,
  geom geometry(Point, 4326) NOT NULL
);
-- Yol bakım ve onarım: planlı çalışmalar (ilerleme) ve ani gelişen tamiratlar; altyapı kurumlarının kazı izinleri (AYKOME)
CREATE TABLE road_work (
  id         text PRIMARY KEY,
  tenant_id  text NOT NULL REFERENCES tenant(id),
  kind       text NOT NULL CHECK (kind IN ('planned','urgent','permit')),
  owner_org  text NOT NULL,                 -- Fen İşleri, MASKİ, doğalgaz şirketi, Fırat EDAŞ, fiber operatörü...
  work       text NOT NULL,                 -- asfalt yenileme, hat değişimi, yol çökmesi...
  road_name  text NOT NULL,
  starts_on  date NOT NULL,
  ends_on    date NOT NULL,
  progress   real NOT NULL DEFAULT 0,       -- 0-1
  status     text NOT NULL DEFAULT 'active',
  is_mock    boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  geom       geometry(Point, 4326) NOT NULL
);

GRANT SELECT ON infra_feature, transit_line, transit_stop, vehicle, salt_depot, asphalt_plant, road_work TO app_user;
GRANT UPDATE (stock_t) ON salt_depot TO app_user;
ALTER TABLE vehicle ENABLE ROW LEVEL SECURITY;
CREATE POLICY vehicle_read ON vehicle FOR SELECT USING (tenant_can_see(tenant_id) OR kind IN ('tram','bus','itfaiye','tuzlama'));
ALTER TABLE road_work ENABLE ROW LEVEL SECURITY;
CREATE POLICY roadwork_read ON road_work FOR SELECT USING (tenant_can_see(tenant_id) OR kind = 'permit');
