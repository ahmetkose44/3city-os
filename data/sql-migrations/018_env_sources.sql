-- 018: ücretsiz çevre kaynakları. Hava tahmini (Open-Meteo / ECMWF), hava kirliliği (Sentinel-5P),
-- yüzey sıcaklığı / ısı adası (Landsat 8-9). Göç tekrar çalışsa da bozulmaz.

-- Saatlik tahmin, nokta başına (kent merkezi, ilçe merkezleri, yüksek mahalleler)
CREATE TABLE IF NOT EXISTS weather_forecast (
  point_id    text NOT NULL,
  ts          timestamptz NOT NULL,
  temp_c      real, precip_mm real, snow_cm real, gust_kmh real, wind_kmh real, code smallint,
  fetched_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (point_id, ts)
);

-- Sentinel-5P için bölgeler: 0,1° kareler (uydu pikseli ≈ 5 km; mahalleden küçük kare anlamsız)
CREATE TABLE IF NOT EXISTS air_zone (
  id    text PRIMARY KEY,
  geom  geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS air_zone_geom ON air_zone USING gist (geom);

CREATE TABLE IF NOT EXISTS air_s5p (
  day      date NOT NULL,
  zone_id  text NOT NULL REFERENCES air_zone(id) ON DELETE CASCADE,
  gas      text NOT NULL,             -- NO2 | SO2 (mol/m², troposfer kolonu)
  mean     double precision,
  samples  integer NOT NULL DEFAULT 0,
  nodata   integer NOT NULL DEFAULT 0,
  PRIMARY KEY (day, zone_id, gas)
);

-- Landsat parlaklık sıcaklığı (B10), mahalle hücresi başına, dönem bileşimi (ör. 2026-yaz)
CREATE TABLE IF NOT EXISTS heat_lst (
  period      text NOT NULL,
  cell_id     text NOT NULL REFERENCES grid_cell(id) ON DELETE CASCADE,
  mean_c      double precision,
  max_c       double precision,
  samples     integer NOT NULL DEFAULT 0,
  nodata      integer NOT NULL DEFAULT 0,
  fetched_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (period, cell_id)
);

GRANT SELECT ON weather_forecast, air_zone, air_s5p, heat_lst TO app_user;
