-- 010: kavşak kamera analitiği ve akıllı trafik yönlendirme
-- Kamera başına, kavşak kolu (yaklaşım) başına 30-60 sn'lik sayımlar. Yaklaşım, yol grafındaki kenara (road.id) eşlenir.
-- Trafik Büyükşehir yetkisindedir (5216); yol durumu kamuya açık bilgi olduğundan tüm kiracılar okur, yazma yalnız işçilerde.

CREATE TABLE traffic_camera (
  id          text PRIMARY KEY,                 -- KAM-J1
  junction_id text NOT NULL,                    -- J1 (TrafficFlowObserved varlığıyla aynı kod)
  name        text NOT NULL,
  node_key    text NOT NULL,                    -- yol grafındaki düğüm
  is_mock     boolean NOT NULL DEFAULT true,
  geom        geometry(Point, 4326) NOT NULL
);

CREATE TABLE traffic_camera_obs (
  ts          timestamptz NOT NULL,
  camera_id   text NOT NULL REFERENCES traffic_camera(id),
  road_id     bigint NOT NULL,                  -- yaklaşım kolunun yol kenarı
  heading     text NOT NULL,                    -- giriş yönü: K, KD, D, GD, G, GB, B, KB
  interval_s  smallint NOT NULL,
  cars        smallint NOT NULL,
  heavy       smallint NOT NULL,                -- kamyon, TIR
  buses       smallint NOT NULL,
  motorcycles smallint NOT NULL,
  queue_m     real NOT NULL,                    -- kuyruk uzunluğu
  occupancy   real NOT NULL,                    -- algılama bölgesi doluluk oranı 0-1
  is_mock     boolean NOT NULL DEFAULT true
);
SELECT create_hypertable('traffic_camera_obs', 'ts');
CREATE INDEX ON traffic_camera_obs (camera_id, road_id, ts DESC);

GRANT SELECT ON traffic_camera, traffic_camera_obs TO app_user;
