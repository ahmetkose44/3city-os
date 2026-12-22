-- 002: coğrafi katmanlar (gerçek veri: Overture Maps / OpenStreetMap)
CREATE TABLE district (
  code      text PRIMARY KEY,                  -- bg | ys
  tenant_id text NOT NULL REFERENCES tenant(id),
  name      text NOT NULL,
  geom      geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX ON district USING gist (geom);

CREATE TABLE neighborhood (
  id        text PRIMARY KEY,                  -- urn:ngsi-ld:3city:Neighborhood:{ilçe}:{no}
  tenant_id text NOT NULL REFERENCES tenant(id),
  name      text NOT NULL,
  area_km2  double precision,
  population integer,                          -- TEMSİLİ: TÜİK ADNKS ile değişecek
  geom      geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX ON neighborhood USING gist (geom);

CREATE TABLE building (
  id          bigserial PRIMARY KEY,
  tenant_id   text REFERENCES tenant(id),
  neighborhood_id text REFERENCES neighborhood(id),
  class       text,                            -- apartments | school | mosque | ...
  height_m    real NOT NULL,
  height_estimated boolean NOT NULL,           -- true: taban alanından tahmin
  risk_class  char(1),                         -- A..D TEMSİLİ (yapı envanteri ile değişecek)
  geom        geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX ON building USING gist (geom);

CREATE TABLE road (
  id    bigserial PRIMARY KEY,
  class text NOT NULL,
  name  text,
  geom  geometry(LineString, 4326) NOT NULL
);
CREATE INDEX ON road USING gist (geom);

CREATE TABLE water_body (
  id      bigserial PRIMARY KEY,
  subtype text,
  name    text,
  geom    geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX ON water_body USING gist (geom);
